"""Accounts that sign in with an e-mail address or with Google.

What is kept: the account row (with the HMAC of the address and the time it was proved) and the
address itself, **sealed** in the vault. What is protected:

* **No guessing who has an account.** Sign-up, "send the link again" and "I forgot my password"
  answer the same whether the address is known or not.
* **No account without proof.** An address must be proved (a link in an e-mail, or Google) before
  it can sign in. If Google proves an address that an unproved sign-up had claimed, the password
  of that sign-up is removed: whoever typed it must not keep a way in.
* **Single-use, short links.** The verification link lasts 48 hours; the reset link one hour and
  works once (it is bound to the time of the last password change).
* **Limits.** Tries are counted (see ``RateLimiter``); a mailbox cannot be flooded.
* Nothing here logs an address, a password or a token.
"""

import logging
import secrets
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from pydantic import SecretStr

from app.core.addresses import login_hash, normalize
from app.core.exceptions import (
    DatabaseIntegrityError,
    InvalidCredentialsError,
    InvalidLinkError,
    SignupClosedError,
    TooManyAttemptsError,
)
from app.core.ratelimit import RateLimiter
from app.core.security import (
    PasswordHasher,
    make_purpose_token,
    purpose_claims,
    read_purpose_token,
    utc_now,
)
from app.db.repositories import UserRepository
from app.schemas.accounts import UserCreate, UserUpdate
from app.schemas.auth import TokenResponse, check_new_password
from app.services.auth import AuthService
from app.services.identity.google import GoogleVerifier
from app.services.identity.messages import reset_message, verify_message
from app.services.mail import Mailer
from app.services.vault import VaultService

logger = logging.getLogger(__name__)

VERIFY = "verify_email"
RESET = "reset_password"
VERIFY_LIFETIME = timedelta(hours=48)
RESET_LIFETIME = timedelta(hours=1)


class Limits:
    """The counters of the open routes (made once for the process)."""

    def __init__(self, attempts: int, signups: int, mails: int) -> None:
        self.login = RateLimiter(attempts, 15 * 60)
        self.login_place = RateLimiter(
            attempts * 5, 15 * 60
        )  # a school or office shares one address
        self.signup = RateLimiter(signups, 3600)
        self.mail = RateLimiter(mails, 3600)


class IdentityService:
    def __init__(
        self,
        users: UserRepository,
        vault: VaultService,
        auth: AuthService,
        hasher: PasswordHasher,
        mailer: Mailer | None,
        limits: Limits,
        *,
        secret: str,
        key: bytes | None,
        base_url: str | None,
        enabled: bool,
        google: GoogleVerifier | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._users = users
        self._vault = vault
        self._auth = auth
        self._hasher = hasher
        self._mailer = mailer
        self._limits = limits
        self._secret = secret
        self._key = key
        self._base = (base_url or "").rstrip("/")
        self._enabled = enabled
        self._google = google
        self._clock = clock

    def _require_open(self) -> bytes:
        if not (self._enabled and self._key and self._mailer and self._base):
            raise SignupClosedError("Accounts with an e-mail address are not set up here")
        return self._key

    # --- sign up and prove the address --------------------------------------------------------

    async def sign_up(self, address: str, password: SecretStr, client: str) -> None:
        """Open an account (unproved) and e-mail the link. The same answer if the address is known.

        Raises:
            SignupClosedError: Not set up on this installation.
            TooManyAttemptsError: Too many sign-ups from this place, or mails to this address.
            ValueError: The address or the password is not acceptable (said before anything else).
        """
        key = self._require_open()
        email = normalize(address)
        if email is None:
            raise ValueError("not an e-mail address")
        check_new_password(password)
        if not self._limits.signup.allow(client):
            raise TooManyAttemptsError("Too many sign-ups, try later")
        digest = login_hash(key, email)
        existing = await self._users.get_by_login_hash(digest)
        if existing is not None:
            if existing.identity_verified_at is None:
                await self._send_verification(existing.id, email, digest)
            return  # a proved account: say nothing about it
        data = UserCreate(
            username="u" + secrets.token_hex(8),
            password_hash=await self._hasher.hash_async(password.get_secret_value()),
            password_changed_at=self._clock(),
            login_hash=digest,
        )
        try:
            user = await self._users.create(data)
            await self._users.commit()
        except DatabaseIntegrityError:
            return  # someone made it a moment ago
        await self._vault.save_contact(user.id, email)
        await self._send_verification(user.id, email, digest)
        logger.info("identity_signup user_id=%s", user.id)

    async def resend(self, address: str) -> None:
        """Send the verification link again to an address that has not been proved (silently)."""
        key = self._require_open()
        email = normalize(address)
        if email is None:
            return
        digest = login_hash(key, email)
        user = await self._users.get_by_login_hash(digest)
        if user is not None and user.identity_verified_at is None:
            await self._send_verification(user.id, email, digest)

    async def verify(self, token: str) -> bool:
        """Prove the address named by the link. ``False`` if the link is not good."""
        user_id = read_purpose_token(self._secret, VERIFY, token)
        user = await self._users.get(user_id) if user_id else None
        if user is None or not user.is_active:
            return False
        if user.identity_verified_at is None:
            await self._users.update(user.id, UserUpdate(identity_verified_at=self._clock()))
            await self._users.commit()
            logger.info("identity_verified user_id=%s", user.id)
        return True

    # --- a forgotten password -----------------------------------------------------------------

    async def forgot(self, address: str) -> None:
        """E-mail a reset link if the address has an account (the answer never says)."""
        key = self._require_open()
        email = normalize(address)
        if email is None:
            return
        digest = login_hash(key, email)
        if not self._limits.mail.allow("reset:" + digest):
            raise TooManyAttemptsError("Too many mails to this address, try later")
        user = await self._users.get_by_login_hash(digest)
        if user is None or not user.is_active:
            return
        bind = self._bind(user.password_changed_at)
        token = make_purpose_token(
            self._secret, RESET, user.id, RESET_LIFETIME, self._clock(), bind=bind
        )
        subject, body = reset_message(f"{self._base}/panel/?reset={token}")
        await self._send(user.id, subject, body)

    async def reset(self, token: str, new_password: SecretStr) -> TokenResponse:
        """Set a new password with the link (once). Every earlier sign-in stops working.

        Raises:
            InvalidLinkError: The link is forged, expired, or already used.
        """
        claims = purpose_claims(self._secret, RESET, token)
        if claims is None:
            raise InvalidLinkError("This link is not valid")
        user = await self._users.get(uuid.UUID(str(claims["sub"])))
        if (
            user is None
            or not user.is_active
            or claims.get("bind") != self._bind(user.password_changed_at)
        ):
            raise InvalidLinkError("This link is not valid")
        check_new_password(new_password)
        now = self._clock()
        values: dict[str, object] = {
            "password_hash": await self._hasher.hash_async(new_password.get_secret_value()),
            "password_changed_at": now,
        }
        if user.identity_verified_at is None:
            values["identity_verified_at"] = now  # they read the mail: the address is theirs
        if user.username is None:  # an account that came with Google gets a handle for its password
            row = await self._users.get(user.id)
            if row is not None:
                row.username = "u" + secrets.token_hex(8)
        await self._users.update(user.id, UserUpdate(**values))
        await self._users.commit()
        logger.info("identity_password_reset user_id=%s", user.id)
        return self._auth.issue_token(user.id)

    # --- Google -------------------------------------------------------------------------------

    async def google_sign_in(self, credential: str, client: str) -> TokenResponse:
        """A token for the account of the address Google vouches for (made if there is none).

        Raises:
            SignupClosedError: Google sign-in is not set up here.
            GoogleSignInError: The token is not genuine for this application.
        """
        # Google proves the address itself: no e-mail is sent, so only the vault key is needed.
        if self._google is None or not self._key:
            raise SignupClosedError("Google sign-in is not set up here")
        key = self._key
        if not self._limits.login.allow("google:" + client):
            raise TooManyAttemptsError("Too many tries, try later")
        address = normalize(await self._google.verified_address(credential))
        if address is None:
            raise InvalidCredentialsError
        digest = login_hash(key, address)
        user = await self._users.get_by_login_hash(digest)
        now = self._clock()
        if user is None:
            user = await self._users.create(UserCreate(login_hash=digest, identity_verified_at=now))
            await self._users.commit()
            await self._vault.save_contact(user.id, address)
            logger.info("identity_google_account user_id=%s", user.id)
        elif not user.is_active:
            raise InvalidCredentialsError
        elif user.identity_verified_at is None:
            # Google proved an address that an unproved sign-up claimed: that password goes.
            await self._users.clear_credentials(user.id, now)
            await self._users.update(user.id, UserUpdate(identity_verified_at=now))
            await self._users.commit()
            logger.info("identity_google_claimed user_id=%s", user.id)
        return self._auth.issue_token(user.id)

    # --- inside -------------------------------------------------------------------------------

    @staticmethod
    def _bind(changed_at: datetime | None) -> str:
        return changed_at.replace(tzinfo=None).isoformat() if changed_at else "never"

    async def _send_verification(self, user_id: uuid.UUID, email: str, digest: str) -> None:
        if not self._limits.mail.allow("verify:" + digest):
            return  # a mailbox is not flooded; the person can ask again later
        token = make_purpose_token(self._secret, VERIFY, user_id, VERIFY_LIFETIME, self._clock())
        subject, body = verify_message(f"{self._base}/api/v1/auth/verify?token={token}")
        await self._send(user_id, subject, body, to=email)

    async def _send(
        self, user_id: uuid.UUID, subject: str, body: str, *, to: str | None = None
    ) -> None:
        address = to or await self._vault.load_contact(user_id)
        if address is None or self._mailer is None:
            return
        try:
            await self._mailer.send(address, subject, body)
        except Exception as error:  # the address is not logged
            logger.warning("identity_mail_failed type=%s", type(error).__name__)

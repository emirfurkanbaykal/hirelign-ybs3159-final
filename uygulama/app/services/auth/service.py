"""Authentication: who a user is, and what happens to their password and their tokens.

This service holds the rules; the cryptography is ``app.core.security`` and the data is the user
repository. It imports no SQLAlchemy and no web framework.

What it guarantees (and the tests check):

* A password is hashed before anything is stored: the repository is only ever given a bcrypt hash
  (its schema refuses anything else). A plain password is not logged, not kept, not returned.
* A wrong login is one answer, whatever is wrong (no such user, no password set, a switched-off
  account, a wrong password), and every one of them costs the same work as a right one.
* A token is accepted only if it is genuine, unexpired, and its account still exists, is switched
  on, and has not changed its password since the token was made.
* Logs say what happened by code and account id, never a user name, a password or a token.
"""

import logging
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import NoReturn

from app.core.addresses import login_hash, normalize
from app.core.exceptions import (
    CurrentPasswordIncorrectError,
    DatabaseIntegrityError,
    EmailNotVerifiedError,
    InvalidCredentialsError,
    NotAuthenticatedError,
    PolicyVersionMismatchError,
    RegistrationDisabledError,
    UsernameTakenError,
)
from app.core.security import (
    InvalidTokenError,
    PasswordHasher,
    TokenManager,
    utc_now,
)
from app.db.repositories import UserRepository
from app.schemas.accounts import USERNAME_PATTERN, UserCreate, UserRead, UserUpdate
from app.schemas.auth import (
    ConsentStatus,
    CurrentUser,
    PasswordChangeRequest,
    RegisterRequest,
    SignUpRequest,
    TokenResponse,
)
from app.services.crm.outbox import CrmOutboxWriter

logger = logging.getLogger(__name__)

_USERNAME = re.compile(USERNAME_PATTERN)


def _as_utc(moment: datetime) -> datetime:
    """SQLite gives back a time without its zone: it was stored as UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


class AuthService:
    """Open accounts, sign users in, change passwords, and recognize the holder of a token."""

    def __init__(
        self,
        users: UserRepository,
        hasher: PasswordHasher,
        tokens: TokenManager,
        *,
        policy_version: str,
        registration_enabled: bool = False,
        login_key: bytes | None = None,
        clock: Callable[[], datetime] = utc_now,
        outbox: CrmOutboxWriter | None = None,
    ) -> None:
        self._outbox = outbox
        self._users = users
        self._hasher = hasher
        self._tokens = tokens
        self._policy_version = policy_version
        self._registration_enabled = registration_enabled
        self._login_key = login_key
        self._clock = clock

    # --- accounts -----------------------------------------------------------------------------

    async def register(self, request: SignUpRequest) -> UserRead:
        """Open an account (only if the installation allows it), recording the consent given.

        Raises:
            RegistrationDisabledError: Registration is closed.
            PolicyVersionMismatchError: The version accepted is not the one in force.
            UsernameTakenError: The user name is in use.
        """
        if not self._registration_enabled:
            raise RegistrationDisabledError("Registration is closed")
        self._require_current_version(request.consent_policy_version)
        return await self.create_account(
            request, consent_policy_version=request.consent_policy_version
        )

    async def create_account(
        self,
        request: RegisterRequest,
        *,
        plan: str = "free",
        monthly_token_quota: int | None = None,
        consent_policy_version: str | None = None,
    ) -> UserRead:
        """Open an account: hash the password, store the hash. Also the way an operator does it.

        With ``consent_policy_version`` the account starts with that consent, dated now (UTC);
        without it there is none on record and the user is asked at the first sign-in.

        Raises:
            UsernameTakenError: The user name is in use.
        """
        password_hash = await self._hasher.hash_async(request.password.get_secret_value())
        quota = {} if monthly_token_quota is None else {"monthly_token_quota": monthly_token_quota}
        data = UserCreate(
            plan=plan,
            username=request.username,
            password_hash=password_hash,
            password_changed_at=self._clock(),
            consent_policy_version=consent_policy_version,
            consent_timestamp=self._clock() if consent_policy_version else None,
            **quota,
        )
        try:
            user = await self._users.create(data)
            await self._users.commit()
        except DatabaseIntegrityError:
            raise UsernameTakenError("That user name is taken") from None
        logger.info("auth_account_created user_id=%s", user.id)
        return UserRead.model_validate(user)

    # --- signing in ---------------------------------------------------------------------------

    async def login(
        self, username: str, password: str, consent_policy_version: str | None = None
    ) -> TokenResponse:
        """A token for the user, if the user name and the password are right.

        With ``consent_policy_version`` the user also accepts that version at this sign-in (it is
        recorded with the time). It is looked at only after the credentials are right, so it tells
        nothing to someone who does not have them.

        Raises:
            InvalidCredentialsError: Whatever is wrong, the same answer.
            PolicyVersionMismatchError: The version accepted is not the one in force (no token).
        """
        handle = username.strip().lower()
        if "@" in handle:  # an e-mail address: found by its hash, never by the address itself
            email = normalize(handle)
            user = (
                await self._users.get_by_login_hash(login_hash(self._login_key, email))
                if email is not None and self._login_key is not None
                else None
            )
        else:
            # A name that cannot be a user name needs no question to the database.
            user = (
                await self._users.get_by_username(handle) if _USERNAME.fullmatch(handle) else None
            )
        if user is None:
            reason = "unknown_user"
        elif user.password_hash is None:
            reason = "no_password"
        elif not user.is_active:
            reason = "inactive"
        else:
            reason = None
        if user is None or user.password_hash is None or reason is not None:
            await self._hasher.verify_unknown(password)  # the same work as a real check
            self._fail_login(reason or "unknown_user")
        if not await self._hasher.verify_async(password, user.password_hash):
            self._fail_login("bad_password")
        if user.login_hash is not None and user.identity_verified_at is None:
            # Right password, but the address was never proved: said only to who knows the password.
            logger.info("auth_login_unverified user_id=%s", user.id)
            raise EmailNotVerifiedError("Verify your e-mail address first")
        await self._upgrade_hash_if_weak(user.id, user.password_hash, password)
        if consent_policy_version is not None:
            self._require_current_version(consent_policy_version)
            await self._record_consent(user.id, consent_policy_version)
        logger.info("auth_login_succeeded user_id=%s", user.id)
        return self._token_for(user.id)

    async def refresh(self, token: str) -> TokenResponse:
        """A fresh token for the session of ``token``, while the person is working.

        The same checks as any request (the account exists, is active, the password did not
        change since), and the session must be younger than its limit: a stolen token cannot be
        kept alive forever.

        Raises:
            NotAuthenticatedError: For every reason, with the same message.
        """
        await self.resolve_token(token)
        try:
            issued = self._tokens.renew(self._tokens.decode(token))
        except InvalidTokenError as error:
            self._reject(error.reason)
        logger.info("auth_session_renewed")
        return TokenResponse(access_token=issued.token, expires_in=issued.expires_in)

    def issue_token(self, user_id: uuid.UUID) -> TokenResponse:
        """A token for an account that has been recognized by other means (Google, a reset link)."""
        return self._token_for(user_id)

    @staticmethod
    def _fail_login(reason: str) -> NoReturn:
        logger.warning("auth_login_failed reason=%s", reason)
        raise InvalidCredentialsError

    async def _upgrade_hash_if_weak(
        self, user_id: uuid.UUID, current_hash: str, password: str
    ) -> None:
        """A hash made with less work than today's setting is replaced at the next right login."""
        if not self._hasher.needs_rehash(current_hash):
            return
        try:
            stronger = await self._hasher.hash_async(password)
            await self._users.update(user_id, UserUpdate(password_hash=stronger))
            await self._users.commit()
            logger.info("auth_password_rehashed user_id=%s", user_id)
        except Exception as error:  # the login itself succeeded: do not fail it over this
            logger.warning("auth_rehash_failed error_type=%s", type(error).__name__)

    def _token_for(self, user_id: uuid.UUID) -> TokenResponse:
        issued = self._tokens.create(user_id)
        return TokenResponse(access_token=issued.token, expires_in=issued.expires_in)

    # --- consent ------------------------------------------------------------------------------

    def _require_current_version(self, version: str) -> None:
        """Consent is to the text in force: any other version is refused, never recorded."""
        if version != self._policy_version:
            logger.warning("consent_version_mismatch")
            raise PolicyVersionMismatchError("That is not the privacy policy version in force")

    async def _record_consent(self, user_id: uuid.UUID, version: str) -> datetime | None:
        """Store the version accepted and the moment (UTC). Replaces the previous consent."""
        moment = self._clock()
        user = await self._users.update(
            user_id, UserUpdate(consent_policy_version=version, consent_timestamp=moment)
        )
        if user is None:
            raise NotAuthenticatedError
        await self._users.commit()
        logger.info("consent_recorded user_id=%s", user_id)
        return moment

    async def _marketing_now(self, user_id: uuid.UUID) -> bool | None:
        """The marketing choice as it stands (a plain value: the row changes under us), only
        when the CRM is on."""
        if self._outbox is None:
            return None
        user = await self._users.get(user_id)
        return None if user is None else bool(user.marketing_opt_in)

    async def _consent_lapsed(self, user_id: uuid.UUID) -> bool:
        """The consent for the policy in force is missing now (asked only with an outbox)."""
        if self._outbox is None:
            return False
        user = await self._users.get(user_id)
        return user is not None and user.consent_policy_version != self._policy_version

    async def accept_policy(
        self, user_id: uuid.UUID, version: str, marketing_opt_in: bool | None = None
    ) -> ConsentStatus:
        """The signed-in user accepts the policy in force (again, if it changed).

        One transaction: the consent and the marketing box. ``marketing_opt_in=None`` leaves the
        marketing choice as it was; a value that changes it is dated now.

        Raises:
            PolicyVersionMismatchError: ``version`` is not the one in force.
            NotAuthenticatedError: The account is gone.
        """
        self._require_current_version(version)
        moment = self._clock()
        before = await self._marketing_now(user_id)
        lapsed = await self._consent_lapsed(user_id)
        if not await self._users.accept_consent(user_id, version, moment, marketing_opt_in):
            raise NotAuthenticatedError
        if self._outbox is not None and before is not None:
            after = before if marketing_opt_in is None else marketing_opt_in
            # A "yes" given while the consent had lapsed never reached the CRM: say it now.
            if before != after or (lapsed and after):
                await self._outbox.add_consent(user_id, after)
        await self._users.commit()
        logger.info("consent_recorded user_id=%s", user_id)
        return await self._status_of(user_id)

    async def set_marketing(self, user_id: uuid.UUID, allow: bool) -> ConsentStatus:
        """Switch marketing messages; the explicit consent stays as it is."""
        before = await self._marketing_now(user_id)
        if not await self._users.set_marketing(user_id, allow, self._clock()):
            raise NotAuthenticatedError
        if self._outbox is not None and before is not None and before != allow:
            await self._outbox.add_consent(user_id, allow)
        await self._users.commit()
        logger.info("marketing_changed user_id=%s", user_id)
        return await self._status_of(user_id)

    async def withdraw_consent(self, user_id: uuid.UUID) -> ConsentStatus:
        """Take the explicit consent back: the CV data goes, the contact and marketing stay."""
        if not await self._users.withdraw_consent(user_id):
            raise NotAuthenticatedError
        if self._outbox is not None:
            await self._outbox.forget_on_withdrawal(user_id)
        await self._users.commit()
        logger.info("consent_withdrawn user_id=%s", user_id)
        return await self._status_of(user_id)

    async def _status_of(self, user_id: uuid.UUID) -> ConsentStatus:
        user = await self._users.get(user_id)
        if user is None:
            raise NotAuthenticatedError
        accepted = user.consent_policy_version
        return ConsentStatus(
            active_policy_version=self._policy_version,
            accepted_policy_version=accepted,
            accepted_at=_as_utc(user.consent_timestamp) if user.consent_timestamp else None,
            consent_required=accepted != self._policy_version,
            marketing_opt_in=user.marketing_opt_in,
            marketing_changed_at=(
                _as_utc(user.marketing_changed_at) if user.marketing_changed_at else None
            ),
        )

    def consent_status(self, user: CurrentUser) -> ConsentStatus:
        """Where this user stands with the policy in force (nothing is asked of the database)."""
        return ConsentStatus(
            active_policy_version=self._policy_version,
            accepted_policy_version=user.consent_policy_version,
            accepted_at=user.consent_timestamp,
            consent_required=user.consent_required,
        )

    async def consent_status_of(self, user_id: uuid.UUID) -> ConsentStatus:
        """The full status, with the marketing choice (one read of the account)."""
        status = await self._status_of(user_id)
        await self._users.rollback()  # it only read
        return status

    # --- the password -------------------------------------------------------------------------

    async def change_password(
        self, user_id: uuid.UUID, request: PasswordChangeRequest
    ) -> TokenResponse:
        """Replace the password; every token made before is no longer valid. A new token is given.

        Raises:
            NotAuthenticatedError: The account is gone or switched off.
            CurrentPasswordIncorrectError: The current password is wrong.
        """
        user = await self._users.get(user_id)
        if user is None or not user.is_active or user.password_hash is None:
            raise NotAuthenticatedError
        current = request.current_password.get_secret_value()
        if not await self._hasher.verify_async(current, user.password_hash):
            logger.warning("auth_password_change_refused user_id=%s reason=bad_password", user.id)
            raise CurrentPasswordIncorrectError("The current password is not correct")
        new_hash = await self._hasher.hash_async(request.new_password.get_secret_value())
        await self._users.update(
            user_id, UserUpdate(password_hash=new_hash, password_changed_at=self._clock())
        )
        await self._users.commit()
        logger.info("auth_password_changed user_id=%s", user.id)
        return self._token_for(user.id)

    # --- recognizing a token ------------------------------------------------------------------

    async def resolve_token(self, token: str) -> CurrentUser:
        """The account a token belongs to, if the token can still be trusted.

        Raises:
            NotAuthenticatedError: For every reason, with the same message (the log has the reason).
        """
        try:
            claims = self._tokens.decode(token)
        except InvalidTokenError as error:
            self._reject(error.reason)
        user = await self._users.get(claims.subject)
        if user is None:
            self._reject("no_such_user")
        if not user.is_active:
            self._reject("inactive")
        if user.password_changed_at is not None:
            changed = int(_as_utc(user.password_changed_at).timestamp())
            if int(claims.issued_at.timestamp()) < changed:
                self._reject("password_changed")
        current = CurrentUser(
            id=user.id,
            username=user.username,
            plan=user.plan,
            monthly_token_quota=user.monthly_token_quota,
            role="admin" if user.role == "admin" else "user",
            consent_policy_version=user.consent_policy_version,
            consent_timestamp=(
                _as_utc(user.consent_timestamp) if user.consent_timestamp is not None else None
            ),
            # Outdated, or none at all: anything but the exact version in force needs consent.
            consent_required=user.consent_policy_version != self._policy_version,
        )
        # The check only read. Ending its transaction gives the connection back to the pool: a route
        # that now waits seconds for a slow call (the LLM) would otherwise hold one all that time.
        await self._users.rollback()
        return current

    @staticmethod
    def _reject(reason: str) -> NoReturn:
        logger.warning("auth_token_rejected reason=%s", reason)
        raise NotAuthenticatedError

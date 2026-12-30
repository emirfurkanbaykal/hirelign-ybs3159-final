"""Passwords and access tokens: the cryptography of authentication, and nothing else.

No database, no web framework and no user lookup in here: deciding *who* a token or a password
belongs to is the job of the authentication service (which asks the user repository). These are
the pure tools it uses.

Passwords (``PasswordHasher``)
    bcrypt, used directly: ``passlib`` (the library usually paired with it) was last released in
    2020 and no longer works with a current ``bcrypt``. A password is normalized (Unicode NFKC, so
    that the same text typed on two systems is the same password), must be at most 72 bytes (what
    bcrypt reads: a longer one is refused, never silently cut), and is hashed in a worker thread:
    a hash takes about a quarter of a second at the default cost and must not block the event loop.
    A login for an account that does not exist still does the work of a real check, so that the
    time does not tell which user names exist.

Access tokens (``TokenManager``)
    JWTs signed with HMAC (PyJWT). Only the algorithm in the settings is accepted (so ``none`` and
    algorithm-confusion tokens are refused), and the signature, the issuer, the audience and the
    presence of every claim are checked by the library; the times are checked here, against an
    injected clock, so that expiry is testable. A token holds an opaque account id and times:
    no name, no e-mail, nothing personal.

Nothing here logs: a password, a hash or a token must never reach a log line.
"""

import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final

import anyio
import bcrypt
import jwt
from anyio import CapacityLimiter
from pydantic import SecretStr

MAX_PASSWORD_BYTES: Final = 72  # what bcrypt reads
MAX_TOKEN_CHARS: Final = 2048
LEEWAY_SECONDS: Final = 5  # how far two machines' clocks may differ
TOKEN_TYPE: Final = "access"
REQUIRED_CLAIMS: Final = ("exp", "iat", "sub", "iss", "aud", "jti", "typ")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# --- passwords ----------------------------------------------------------------------


class PasswordTooLongError(ValueError):
    """A password longer than bcrypt can use (72 bytes)."""


def _password_bytes(password: str) -> bytes:
    return unicodedata.normalize("NFKC", password).encode("utf-8")


class PasswordHasher:
    """bcrypt hashes of passwords: made and checked in worker threads."""

    def __init__(self, rounds: int, *, max_concurrent: int = 4) -> None:
        if not 4 <= rounds <= 31:
            raise ValueError("bcrypt rounds must be between 4 and 31")
        self.rounds = rounds
        self._limiter = CapacityLimiter(max_concurrent)
        self._dummy: str | None = None

    # synchronous (CPU-bound: call these from a thread) ---------------------------------

    def hash(self, password: str) -> str:
        """The bcrypt hash of ``password`` (with a salt of its own).

        Raises:
            PasswordTooLongError: The password is longer than 72 bytes.
        """
        data = _password_bytes(password)
        if len(data) > MAX_PASSWORD_BYTES:
            raise PasswordTooLongError(f"a password has at most {MAX_PASSWORD_BYTES} bytes")
        return bcrypt.hashpw(data, bcrypt.gensalt(rounds=self.rounds)).decode("ascii")

    def verify(self, password: str, password_hash: str) -> bool:
        """Does ``password`` match ``password_hash``? A malformed hash or password is just no."""
        data = _password_bytes(password)
        if len(data) > MAX_PASSWORD_BYTES:
            return False
        try:
            return bcrypt.checkpw(data, password_hash.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        """True when the hash was made with less work than the settings ask for now."""
        parts = password_hash.split("$")
        try:
            return int(parts[2]) < self.rounds
        except (IndexError, ValueError):
            return True

    # asynchronous ------------------------------------------------------------------------

    async def hash_async(self, password: str) -> str:
        return await anyio.to_thread.run_sync(self.hash, password, limiter=self._limiter)

    async def verify_async(self, password: str, password_hash: str) -> bool:
        return await anyio.to_thread.run_sync(
            self.verify, password, password_hash, limiter=self._limiter
        )

    async def verify_unknown(self, password: str) -> None:
        """Do the work of a check against nothing: a login for a user that does not exist.

        Without it, "no such user" would answer a quarter of a second sooner than "wrong password".
        """
        if self._dummy is None:
            self._dummy = await self.hash_async("a password nobody has")
        await self.verify_async(password, self._dummy)


# --- access tokens ------------------------------------------------------------------


class InvalidTokenError(Exception):
    """A token that cannot be trusted. ``reason`` is for the log; it is never sent to a client."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class TokenConfig:
    """What signs and checks a token (all of it comes from the settings)."""

    secret: SecretStr
    algorithm: str
    expires_minutes: int
    issuer: str
    audience: str
    # A session is renewed while the person works (POST /auth/refresh), but never past this
    # long after the sign-in: then the password (or Google) is asked again.
    session_max_hours: int = 12


@dataclass(frozen=True)
class IssuedToken:
    token: str
    expires_in: int  # seconds
    expires_at: datetime


@dataclass(frozen=True)
class TokenClaims:
    subject: uuid.UUID
    issued_at: datetime
    expires_at: datetime
    token_id: str
    session_started: datetime | None = None  # the sign-in; None in a token made before renewal


class TokenManager:
    """Makes and checks access tokens."""

    def __init__(self, config: TokenConfig, *, clock: Callable[[], datetime] = utc_now) -> None:
        self._config = config
        self._clock = clock

    def create(self, subject: uuid.UUID, *, session_started: datetime | None = None) -> IssuedToken:
        """A signed token for the account ``subject``, valid for the configured time.

        ``session_started`` is the sign-in a renewed token belongs to (now, for a new sign-in).
        A token never outlives its session: its end is the earlier of the two.
        """
        now = self._clock()
        started = session_started or now
        end = min(
            now + timedelta(minutes=self._config.expires_minutes),
            started + timedelta(hours=self._config.session_max_hours),
        )
        lifetime = end - now
        claims = {
            "sub": str(subject),
            "iat": int(now.timestamp()),
            "exp": int(end.timestamp()),
            "iss": self._config.issuer,
            "aud": self._config.audience,
            "jti": uuid.uuid4().hex,
            "typ": TOKEN_TYPE,
            "sst": int(started.timestamp()),
        }
        token = jwt.encode(
            claims, self._config.secret.get_secret_value(), algorithm=self._config.algorithm
        )
        return IssuedToken(token, int(lifetime.total_seconds()), end)

    def renew(self, claims: TokenClaims) -> IssuedToken:
        """A fresh token for the same session, if the session may still go on.

        Raises:
            InvalidTokenError: The session is older than ``session_max_hours`` (``session_ended``).
        """
        started = claims.session_started or claims.issued_at
        if self._clock() >= started + timedelta(hours=self._config.session_max_hours):
            raise InvalidTokenError("session_ended")
        return self.create(claims.subject, session_started=started)

    def decode(self, token: str) -> TokenClaims:
        """The claims of a trustworthy token.

        Raises:
            InvalidTokenError: The token is malformed, forged, for someone else, of the wrong kind,
                expired or not yet valid.
        """
        if not token or len(token) > MAX_TOKEN_CHARS:
            raise InvalidTokenError("malformed")
        try:
            claims = jwt.decode(
                token,
                self._config.secret.get_secret_value(),
                algorithms=[self._config.algorithm],  # nothing but the configured one
                audience=self._config.audience,
                issuer=self._config.issuer,
                options={
                    "require": list(REQUIRED_CLAIMS),
                    "verify_exp": False,  # the times are checked below, against our own clock
                    "verify_iat": False,
                    "verify_nbf": False,
                },
            )
        except jwt.InvalidSignatureError:
            raise InvalidTokenError("bad_signature") from None
        except jwt.InvalidAlgorithmError:
            raise InvalidTokenError("bad_algorithm") from None
        except (jwt.InvalidAudienceError, jwt.InvalidIssuerError, jwt.MissingRequiredClaimError):
            raise InvalidTokenError("bad_claims") from None
        except jwt.PyJWTError:
            raise InvalidTokenError("malformed") from None
        return self._checked(claims)

    def _checked(self, claims: dict[str, object]) -> TokenClaims:
        if claims.get("typ") != TOKEN_TYPE:
            raise InvalidTokenError("wrong_type")
        try:
            subject = uuid.UUID(str(claims["sub"]))
            issued_at = _moment(claims["iat"])
            expires_at = _moment(claims["exp"])
        except (ValueError, TypeError, OverflowError, OSError):
            raise InvalidTokenError("bad_claims") from None
        now = self._clock()
        leeway = timedelta(seconds=LEEWAY_SECONDS)
        if expires_at + leeway <= now:
            raise InvalidTokenError("expired")
        if issued_at - leeway > now:
            raise InvalidTokenError("from_the_future")
        if expires_at <= issued_at:
            raise InvalidTokenError("bad_claims")
        started = None
        if "sst" in claims:
            try:
                started = _moment(claims["sst"])
            except (ValueError, TypeError, OverflowError, OSError):
                raise InvalidTokenError("bad_claims") from None
            if started - leeway > issued_at:
                raise InvalidTokenError("bad_claims")
        return TokenClaims(subject, issued_at, expires_at, str(claims["jti"]), started)


def _moment(value: object) -> datetime:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("a time is a number")
    return datetime.fromtimestamp(value, tz=timezone.utc)


# --- a signed token for one narrow purpose (the link of an e-mail) ----------------------------


def make_purpose_token(
    secret: str,
    purpose: str,
    subject: uuid.UUID,
    lifetime: timedelta,
    now: datetime | None = None,
    *,
    bind: str = "",
) -> str:
    """A signed token that names an account and one purpose, and expires.

    It is not an access token: it carries a ``purpose`` that access tokens never have, so it cannot
    be used to sign in, and an access token cannot be used for it. ``bind`` ties it to a state of
    the account (a password reset is bound to the time of the last password change, so the link
    works once).
    """
    moment = now or utc_now()
    claims = {"sub": str(subject), "purpose": purpose, "exp": moment + lifetime, "bind": bind}
    return jwt.encode(claims, secret, algorithm="HS256")


def read_purpose_token(
    secret: str, purpose: str, token: str, *, bind: str | None = None
) -> uuid.UUID | None:
    """The account the token names, or ``None`` (forged, expired, other purpose, other state)."""
    claims = purpose_claims(secret, purpose, token)
    if claims is None or (bind is not None and claims.get("bind") != bind):
        return None
    return uuid.UUID(str(claims["sub"]))


def purpose_claims(secret: str, purpose: str, token: str) -> dict[str, object] | None:
    """The claims of a purpose token that is genuine, unexpired and for this purpose."""
    try:
        claims: dict[str, object] = jwt.decode(token, secret, algorithms=["HS256"])
        if claims.get("purpose") != purpose:
            return None
        uuid.UUID(str(claims["sub"]))
        return claims
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def verify_google_id_token(
    token: str, client_id: str, signing_key_for: Callable[[str], object]
) -> dict[str, object] | None:
    """The claims of a Google ID token that is genuine for this application, or ``None``.

    ``signing_key_for`` gives the public key that belongs to the token (Google's published keys).
    Checked: the signature (RS256), the audience (our client id), the issuer, the expiry, and that
    Google says the address is verified.
    """
    try:
        key = signing_key_for(token)
        claims: dict[str, object] = jwt.decode(
            token,
            key,  # type: ignore[arg-type]
            algorithms=["RS256"],
            audience=client_id,
            issuer=["https://accounts.google.com", "accounts.google.com"],
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except (jwt.PyJWTError, ValueError):
        return None
    if claims.get("email_verified") not in (True, "true"):
        return None
    return claims


class GoogleKeys:
    """Google's published signing keys (fetched from its address, cached), to check ID tokens."""

    URL = "https://www.googleapis.com/oauth2/v3/certs"

    def __init__(self) -> None:
        self._client = jwt.PyJWKClient(self.URL, cache_keys=True, timeout=10)

    def claims(self, token: str, client_id: str) -> dict[str, object] | None:
        """Blocking (a network call on a cache miss): run it in a thread."""

        def key_for(value: str) -> object:
            return self._client.get_signing_key_from_jwt(value).key

        try:
            return verify_google_id_token(token, client_id, key_for)
        except jwt.PyJWKClientError:
            return None

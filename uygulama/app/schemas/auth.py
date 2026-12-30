"""Data contracts of authentication: what comes in, and what goes out.

A password travels in a ``SecretStr``: it does not appear in a ``repr``, a log line, an error or
a JSON dump by accident. The rules of a *new* password are here (length, bytes, no control
characters); the rules for *checking* one are not: a login must not tell what a good password is.
"""

import unicodedata
import uuid
from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

from app.core.config import POLICY_VERSION_PATTERN
from app.core.security import MAX_PASSWORD_BYTES
from app.schemas.accounts import USERNAME_PATTERN

MIN_PASSWORD_CHARS = 12


def check_new_password(secret: SecretStr) -> SecretStr:
    """The rules of a password that is being chosen. Raises ``ValueError`` with the reason."""
    password = secret.get_secret_value()
    normalized = unicodedata.normalize("NFKC", password)
    if len(normalized) < MIN_PASSWORD_CHARS:
        raise ValueError(f"a password must have at least {MIN_PASSWORD_CHARS} characters")
    if len(normalized.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError(
            f"a password may be at most {MAX_PASSWORD_BYTES} bytes long "
            "(letters like ğ, ş or ü count for two)"
        )
    if any(unicodedata.category(char).startswith("C") for char in normalized):
        raise ValueError("a password must not contain control characters")
    if not normalized.strip():
        raise ValueError("a password must not be only spaces")
    return secret


class RegisterRequest(BaseModel):
    """A new account: a handle and a password."""

    # hide_input_in_errors: the text of a validation error must not repeat what was typed.
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    username: str = Field(pattern=USERNAME_PATTERN, description="3-32 of a-z 0-9 . _ - (no @)")
    password: SecretStr

    @field_validator("username", mode="before")
    @classmethod
    def _tidy(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("password")
    @classmethod
    def _a_good_password(cls, value: SecretStr) -> SecretStr:
        return check_new_password(value)

    @model_validator(mode="after")
    def _the_password_is_not_the_user_name(self) -> "RegisterRequest":
        if self.username in self.password.get_secret_value().lower():
            raise ValueError("a password must not contain the user name")
        return self


class SignUpRequest(RegisterRequest):
    """An account opened through the API: the new user also says which policy they accept.

    Opening an account is consent to the Privacy Policy / Terms of Service, so the version is not
    optional here (an operator who opens an account with ``scripts.create_user`` records none: that
    user is asked at the first sign-in).
    """

    consent_policy_version: str = Field(
        pattern=POLICY_VERSION_PATTERN,
        description="the version of the Privacy Policy / Terms of Service being accepted",
    )


class ConsentRequest(BaseModel):
    """Accept the policy: the version in force and the two mandatory boxes (E7); marketing is apart.

    ``Literal[True]``: a missing or ``false`` box is a 422 and nothing is recorded.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_version: str = Field(pattern=POLICY_VERSION_PATTERN)
    explicit_consent: Literal[True]
    abroad_transfer: Literal[True]
    # Not sent: the choice made before stays (renewing the policy must not switch it).
    marketing_opt_in: bool | None = None


class MarketingRequest(BaseModel):
    """Switch marketing messages on or off (independent of the explicit consent)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    allow: bool


class ConsentStatus(BaseModel):
    """Where a user stands with the policy that is in force."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    active_policy_version: str
    accepted_policy_version: str | None
    accepted_at: datetime | None
    consent_required: bool = Field(
        description="true until the version in force is accepted: CV processing is refused"
    )
    marketing_opt_in: bool = False
    marketing_changed_at: datetime | None = None


class PasswordChangeRequest(BaseModel):
    """The current password (to prove it is the owner), and the new one."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    current_password: SecretStr = Field(max_length=256)
    new_password: SecretStr

    @field_validator("new_password")
    @classmethod
    def _a_good_password(cls, value: SecretStr) -> SecretStr:
        return check_new_password(value)

    @model_validator(mode="after")
    def _it_is_a_new_password(self) -> "PasswordChangeRequest":
        if self.current_password.get_secret_value() == self.new_password.get_secret_value():
            raise ValueError("the new password must differ from the current one")
        return self


class TokenResponse(BaseModel):
    """An access token (OAuth 2.0: RFC 6749, section 5.1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(gt=0, description="seconds until the token expires")


class CurrentUser(BaseModel):
    """Who is asking: what the pipeline knows of the authenticated account."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: uuid.UUID
    username: str | None
    plan: str
    monthly_token_quota: int
    role: Literal["user", "admin"] = "user"
    consent_policy_version: str | None = None
    consent_timestamp: datetime | None = None
    # No default: whoever builds a CurrentUser must decide, a missing answer must not mean "yes".
    consent_required: bool

"""What the open account routes take and give: sign up, prove, forgot, reset, Google."""

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.core.addresses import normalize
from app.schemas.auth import check_new_password


class _Request(BaseModel):
    # hide_input_in_errors: the text of a validation error must not repeat what was typed.
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


def _address(value: str) -> str:
    address = normalize(value)
    if address is None:
        raise ValueError("not an e-mail address")
    return address


class EmailSignUpRequest(_Request):
    email: str = Field(max_length=254)
    password: SecretStr

    _tidy = field_validator("email")(_address)
    _good = field_validator("password")(check_new_password)


class EmailRequest(_Request):
    email: str = Field(max_length=254)


class ResetRequest(_Request):
    token: str = Field(max_length=2000)
    new_password: SecretStr

    _good = field_validator("new_password")(check_new_password)


class GoogleRequest(_Request):
    credential: str = Field(max_length=4000, description="The ID token from Google's button.")


class AuthConfig(BaseModel):
    """What the sign-in screen needs to know about this installation."""

    email_signup: bool
    google_client_id: str | None = None


class Accepted(BaseModel):
    """The same answer whatever the address is (nothing says whether an account exists)."""

    status: str = "check_your_mail"

"""Custom exception hierarchy.

Every error the application raises on purpose derives from
:class:`BaseAppException`. Third-party exceptions (OpenAI SDK, Starlette, ...) are
wrapped into these types at the boundary, so business code and the HTTP layer never
depend on library-specific exception classes.

Messages must be safe to show to a client and to store in logs: never put CV
content, e-mail addresses, phone numbers or other user data into them.
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import ClassVar


class BaseAppException(Exception):
    """Parent of all application-defined exceptions.

    Attributes:
        message: Human-readable description. Must never contain user data.
        code: Stable machine-readable error code (part of the API contract).
        http_status: HTTP status the API layer answers with.
        headers: Response headers the status requires (a 401 must say how to authenticate).
    """

    code: str = "app_error"
    http_status: int = 500
    headers: ClassVar[Mapping[str, str]] = MappingProxyType({})

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if http_status is not None:
            self.http_status = http_status


class ParsingError(BaseAppException):
    """Input (for example an uploaded CV) could not be parsed into structured data."""

    code = "parsing_error"
    http_status = 422


class ValidationAppError(BaseAppException):
    """Data is well-formed but violates a business rule or schema constraint."""

    code = "validation_error"
    http_status = 422


class RecordNotFoundError(BaseAppException):
    """A record that was asked for does not exist (nothing about the record in the message)."""

    code = "not_found"
    http_status = 404


class DatabaseOperationError(BaseAppException):
    """A database operation failed and was rolled back.

    Every failure of the data layer reaches the business code as this type (or a subtype of it), so
    that no SQLAlchemy or driver exception ever leaves a repository. The message is fixed text: the
    statements, the values and the messages of the drivers (which repeat the values) stay out of it.
    """

    code = "database_error"
    http_status = 500


class DatabaseIntegrityError(DatabaseOperationError):
    """The change breaks a rule of the database (a duplicate, a missing parent, a check)."""

    code = "database_conflict"
    http_status = 409


# --- authentication (card S5-3) -----------------------------------------------------


class NotAuthenticatedError(BaseAppException):
    """The request carries no valid proof of who is asking.

    One message for every reason (no header, a malformed or expired token, a deleted or switched-off
    account): what is wrong is the business of the log, not of the caller.
    """

    code = "not_authenticated"
    http_status = 401
    headers: ClassVar[Mapping[str, str]] = MappingProxyType({"WWW-Authenticate": "Bearer"})

    def __init__(self, message: str = "Not authenticated") -> None:
        super().__init__(message)


class InvalidCredentialsError(NotAuthenticatedError):
    """The user name or the password is wrong (the same answer whichever of them it is)."""

    code = "invalid_credentials"

    def __init__(self) -> None:
        super().__init__("Incorrect username or password")


class RegistrationDisabledError(BaseAppException):
    """New accounts cannot be opened through the API on this installation."""

    code = "registration_disabled"
    http_status = 403


class ConsentRequiredError(BaseAppException):
    """The user has not accepted the privacy policy that is in force (or any at all)."""

    code = "consent_required"
    http_status = 403


class PolicyVersionMismatchError(BaseAppException):
    """The version of the policy the client says it shows is not the one in force."""

    code = "policy_version_mismatch"
    http_status = 409


class UsernameTakenError(BaseAppException):
    """The user name is already in use."""

    code = "username_taken"
    http_status = 409


class CurrentPasswordIncorrectError(BaseAppException):
    """A password change was asked for with a wrong current password (the token itself is fine)."""

    code = "current_password_incorrect"
    http_status = 403


class UnknownInterviewCategoryError(BaseAppException):
    """There is no interview question category with that name."""

    code = "interview_category_not_found"
    http_status = 404


class BadUploadError(BaseAppException):
    """The upload is not what the endpoint takes: malformed, no file, several files, an extra field.

    The message is fixed text: nothing the client sent (a file name, a field name) is repeated.
    """

    code = "bad_upload"
    http_status = 400


class UnsupportedMediaTypeError(BaseAppException):
    """The request is not in a form the endpoint reads (it is not ``multipart/form-data``)."""

    code = "unsupported_media_type"
    http_status = 415


# --- the match endpoints (card S5-5) -------------------------------------------------------------


class PayloadTooLargeError(BaseAppException):
    """The request body is larger than this installation accepts (``MAX_REQUEST_BODY_KB``)."""

    code = "payload_too_large"
    http_status = 413


class EmailNotVerifiedError(BaseAppException):
    """The password is right, but the address was never proved (the link in the e-mail)."""

    code = "email_not_verified"
    http_status = 403


class TooManyAttemptsError(BaseAppException):
    """Too many tries in a short time: wait and try again."""

    code = "too_many_attempts"
    http_status = 429


class SignupClosedError(BaseAppException):
    """Opening an account with an e-mail address or Google is not set up on this installation."""

    code = "signup_closed"
    http_status = 403


class InvalidLinkError(BaseAppException):
    """The link of an e-mail is forged, expired, or already used."""

    code = "invalid_link"
    http_status = 400


class GoogleSignInError(NotAuthenticatedError):
    """Google's answer could not be trusted (the token is not genuine, expired or unverified)."""

    code = "google_sign_in_failed"

    def __init__(self) -> None:
        super().__init__("Google sign-in failed")


# --- analyze-mine and the quota (F2) --------------------------------------------------------------


class ContactUnavailableError(BaseAppException):
    """The contact form cannot be delivered now (the CRM is off or unreachable): try later."""

    code = "contact_unavailable"
    http_status = 503


class RateLimitedError(BaseAppException):
    """Too many requests in a short time: ``Retry-After`` says how many seconds to wait."""

    code = "rate_limited"
    http_status = 429

    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many requests. Wait a little and try again.")
        self.retry_after = max(1, retry_after)
        # The wait is known only now, so the header is set on this error, not on the class.
        object.__setattr__(
            self, "headers", MappingProxyType({"Retry-After": str(self.retry_after)})
        )


class QuotaExceededError(BaseAppException):
    """The month's token quota is used up: no model is asked until the next month."""

    code = "quota_exceeded"
    http_status = 429

    def __init__(self) -> None:
        super().__init__("The monthly quota is used up.")

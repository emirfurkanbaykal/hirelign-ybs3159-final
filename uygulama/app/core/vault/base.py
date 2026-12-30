"""Errors of the vault: what a person chose to keep in their account (a CV, one job alert)."""

from app.core.exceptions import BaseAppException


class VaultError(BaseAppException):
    """Base class of the errors of the vault."""

    code = "vault_error"
    http_status = 500


class VaultNotConfiguredError(VaultError):
    """This installation has no (valid) vault key: nothing can be saved or read (a fault to fix)."""

    code = "vault_not_configured"
    http_status = 503


class VaultUnreadableError(VaultError):
    """A saved item cannot be opened (the key changed, or the record is damaged)."""

    code = "vault_unreadable"
    http_status = 500


class SavedCvNotFoundError(VaultError):
    """The account has no saved CV."""

    code = "saved_cv_not_found"
    http_status = 404


class SavedJobNotFoundError(VaultError):
    """The account has no saved posting with this id."""

    code = "saved_job_not_found"
    http_status = 404


class PostingMissingError(VaultError):
    """The saved posting was kept without its requirements: it has to be analyzed first."""

    code = "posting_missing"
    http_status = 409


class AlertNotFoundError(VaultError):
    """The account has no job alert."""

    code = "alert_not_found"
    http_status = 404


class AlertLimitReachedError(VaultError):
    """The plan allows no further search of the alert yet (the next one is at ``next_run_at``)."""

    code = "alert_limit_reached"
    http_status = 429


class AlertHoursError(VaultError):
    """The chosen hours are more than the plan allows."""

    code = "alert_hours_limit"
    http_status = 422


class AlertNeedsEmailError(VaultError):
    """An alert tells its findings by e-mail only: it needs the person's address and consent."""

    code = "alert_needs_email"
    http_status = 422


class MailNotConfiguredError(VaultError):
    """This installation cannot send e-mail (a fault to fix: the alert would never reach anyone)."""

    code = "mail_not_configured"
    http_status = 503

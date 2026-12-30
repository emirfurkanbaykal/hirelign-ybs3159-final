"""The settings of consent and retention: defaults, limits, and what is refused."""

import pytest
from pydantic import ValidationError

from app.core.config import POLICY_VERSION_PATTERN, Settings
from tests.test_db_app import UNREACHABLE


def build(**values: object) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        cors_allowed_origins="http://localhost:8501",
        database_url=UNREACHABLE,
        **values,  # type: ignore[arg-type]
    )


def test_the_defaults_are_90_days_and_a_policy_version_label() -> None:
    settings = build()

    assert settings.max_retention_days == 90
    assert settings.privacy_policy_version == "2026-12-22.2"
    assert settings.retention_purge_batch_size == 5000


@pytest.mark.parametrize("days", [31, 90, 365, 3650])
def test_a_retention_between_31_days_and_ten_years_is_accepted(days: int) -> None:
    assert build(max_retention_days=days).max_retention_days == days


@pytest.mark.parametrize("days", [-1, 0, 1, 30, 3651])
def test_a_retention_shorter_than_a_month_or_longer_than_ten_years_is_refused(days: int) -> None:
    """Under 31 days the monthly quota, which is counted from the logs, would lose some of them."""
    with pytest.raises(ValidationError, match="max_retention_days"):
        build(max_retention_days=days)


@pytest.mark.parametrize("size", [0, 99, 100_001])
def test_a_batch_size_out_of_bounds_is_refused(size: int) -> None:
    with pytest.raises(ValidationError, match="retention_purge_batch_size"):
        build(retention_purge_batch_size=size)


@pytest.mark.parametrize("version", ["2026-11", "v1", "2026.11.21", "tos_2026-1", "A", "x" * 32])
def test_a_policy_version_is_a_short_label(version: str) -> None:
    assert build(privacy_policy_version=version).privacy_policy_version == version


@pytest.mark.parametrize("version", ["", " ", "has space", "-leading", "x" * 33, "a/b", "ğ", "<b>"])
def test_anything_else_is_not_a_policy_version(version: str) -> None:
    with pytest.raises(ValidationError, match="privacy_policy_version"):
        build(privacy_policy_version=version)


def test_the_same_pattern_is_used_for_the_setting_and_for_what_a_client_sends() -> None:
    from app.schemas.auth import ConsentRequest, SignUpRequest

    assert (
        ConsentRequest.model_fields["policy_version"].metadata[0].pattern == POLICY_VERSION_PATTERN
    )
    assert (
        SignUpRequest.model_fields["consent_policy_version"].metadata[0].pattern
        == POLICY_VERSION_PATTERN
    )


def test_the_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_RETENTION_DAYS", "120")
    monkeypatch.setenv("PRIVACY_POLICY_VERSION", "2027-02")
    monkeypatch.setenv("RETENTION_PURGE_BATCH_SIZE", "250")

    settings = Settings(_env_file=None, environment="test", database_url=UNREACHABLE)

    assert (settings.max_retention_days, settings.privacy_policy_version) == (120, "2027-02")
    assert settings.retention_purge_batch_size == 250

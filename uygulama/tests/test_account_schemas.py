"""The Create, Update and Read schemas: values are checked here, before any repository."""

import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.core.usage import USAGE_OPERATIONS
from app.db.models import ApiKey, UsageLog, User
from app.schemas.accounts import (
    ApiKeyCreate,
    ApiKeyRead,
    ApiKeyUpdate,
    NoUpdate,
    UsageLogCreate,
    UsageLogRead,
    UsageSummary,
    UserCreate,
    UserRead,
    UserUpdate,
)
from tests.db_helpers import key_hash

UID = uuid.uuid4()
GOOD_HASH = key_hash("sk-schema")
NOW = datetime(2026, 10, 1, tzinfo=timezone.utc)


# === accounts =========================================================================


def test_a_new_account_defaults_to_the_free_plan_with_the_default_quota() -> None:
    account = UserCreate()

    assert (account.plan, account.monthly_token_quota, account.is_active) == ("free", 100_000, True)


@pytest.mark.parametrize("plan", ["", "Pro", "pro plan", "1pro", "pro-plan", "x" * 33, "ünlü"])
def test_a_plan_is_a_short_lowercase_word(plan: str) -> None:
    with pytest.raises(ValidationError):
        UserCreate(plan=plan)


@pytest.mark.parametrize("quota", [-1, -100_000])
def test_a_quota_cannot_be_negative(quota: int) -> None:
    with pytest.raises(ValidationError):
        UserCreate(monthly_token_quota=quota)
    with pytest.raises(ValidationError):
        UserUpdate(monthly_token_quota=quota)


def test_a_quota_of_zero_is_a_valid_quota() -> None:
    assert UserCreate(monthly_token_quota=0).monthly_token_quota == 0


@pytest.mark.parametrize("field", ["plan", "monthly_token_quota", "is_active"])
def test_a_column_that_cannot_be_null_cannot_be_set_to_null_by_an_update(field: str) -> None:
    with pytest.raises(ValidationError, match="cannot be null"):
        UserUpdate.model_validate({field: None})


def test_an_update_knows_which_fields_were_given() -> None:
    update = UserUpdate(plan="pro")

    assert update.model_fields_set == {"plan"} and update.model_dump(exclude_unset=True) == {
        "plan": "pro"
    }
    assert UserUpdate().model_dump(exclude_unset=True) == {}


@pytest.mark.parametrize("schema", [UserCreate, UserUpdate, ApiKeyUpdate, NoUpdate])
def test_a_field_that_is_not_in_the_schema_is_refused_not_ignored(schema: type) -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        schema(email="someone@example.com")  # an e-mail has no place anywhere


def test_a_schema_cannot_be_changed_after_it_is_made() -> None:
    account = UserCreate()

    with pytest.raises(ValidationError, match="frozen"):
        account.plan = "pro"  # type: ignore[misc]


def test_whitespace_around_a_text_is_stripped() -> None:
    assert UserCreate(plan="  pro  ").plan == "pro"


# === API keys =========================================================================


def test_a_key_is_made_from_its_hash_and_its_prefix() -> None:
    key = ApiKeyCreate(user_id=UID, key_prefix="sk-abcd", key_hash=GOOD_HASH)

    assert key.key_hash == GOOD_HASH and key.label is None and key.expires_at is None


@pytest.mark.parametrize(
    "bad",
    [
        "sk-the-key-itself",
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "g" * 64,
        "",
        GOOD_HASH[:-1] + "-",
    ],
)
def test_only_a_lowercase_sha256_hex_digest_is_accepted_as_a_key_hash(bad: str) -> None:
    with pytest.raises(ValidationError):
        ApiKeyCreate(user_id=UID, key_prefix="sk-", key_hash=bad)


@pytest.mark.parametrize(
    ("field", "value"), [("key_prefix", ""), ("key_prefix", "p" * 13), ("label", "l" * 65)]
)
def test_a_prefix_and_a_label_have_a_length_limit(field: str, value: str) -> None:
    values: dict[str, object] = {
        "user_id": UID,
        "key_prefix": "sk-",
        "key_hash": GOOD_HASH,
        field: value,
    }

    with pytest.raises(ValidationError):
        ApiKeyCreate.model_validate(values)


def test_spaces_around_a_hash_are_stripped_before_it_is_checked() -> None:
    key = ApiKeyCreate(user_id=UID, key_prefix="sk-", key_hash=f"  {GOOD_HASH}\n")

    assert key.key_hash == GOOD_HASH


def test_a_key_update_may_set_a_nullable_field_to_none_on_purpose() -> None:
    update = ApiKeyUpdate(label=None, revoked_at=NOW)

    assert update.model_dump(exclude_unset=True) == {"label": None, "revoked_at": NOW}


# === usage ============================================================================


def test_a_usage_log_has_only_numbers_and_codes_to_say() -> None:
    log = UsageLogCreate(user_id=UID, operation="cv_parse")

    assert (log.input_tokens, log.output_tokens, log.duration_ms, log.success) == (0, 0, 0, True)
    assert set(UsageLogCreate.model_fields) == {
        "user_id", "operation", "api_key_id", "model", "input_tokens", "output_tokens",
        "duration_ms", "success", "error_code",
    }  # fmt: skip


@pytest.mark.parametrize("operation", USAGE_OPERATIONS)
def test_every_known_operation_is_accepted(operation: str) -> None:
    assert (
        UsageLogCreate.model_validate({"user_id": UID, "operation": operation}).operation
        == operation
    )


@pytest.mark.parametrize(
    "operation", ["", "CV_PARSE", "resume_upload", "free text about a candidate"]
)
def test_an_operation_that_is_not_in_the_list_is_refused(operation: str) -> None:
    with pytest.raises(ValidationError):
        UsageLogCreate.model_validate({"user_id": UID, "operation": operation})


@pytest.mark.parametrize("field", ["input_tokens", "output_tokens", "duration_ms"])
def test_a_usage_number_cannot_be_negative(field: str) -> None:
    with pytest.raises(ValidationError):
        UsageLogCreate.model_validate({"user_id": UID, "operation": "cv_parse", field: -1})


@pytest.mark.parametrize("code", ["Not A Code", "x" * 65, "1abc", "has space", "ünlü", "a-b"])
def test_an_error_code_is_a_short_machine_code_not_a_message(code: str) -> None:
    with pytest.raises(ValidationError):
        UsageLogCreate(user_id=UID, operation="cv_parse", error_code=code)


def test_a_machine_error_code_is_accepted() -> None:
    assert (
        UsageLogCreate(user_id=UID, operation="cv_parse", error_code="llm_unavailable").error_code
        == "llm_unavailable"
    )


def test_the_model_name_is_limited() -> None:
    with pytest.raises(ValidationError):
        UsageLogCreate(user_id=UID, operation="cv_parse", model="m" * 65)


# === what is read back ================================================================


def test_a_read_schema_is_built_from_a_database_object_and_holds_plain_data() -> None:
    row = User(
        id=UID,
        plan="pro",
        monthly_token_quota=5,
        is_active=True,
        role="user",
        created_at=NOW,
        updated_at=NOW,
    )

    account = UserRead.model_validate(row)

    assert isinstance(account, UserRead) and not isinstance(account, User) and account.plan == "pro"


def test_a_key_is_read_back_without_its_hash() -> None:
    row = ApiKey(id=UID, user_id=UID, key_prefix="sk-", key_hash=GOOD_HASH, created_at=NOW)

    key = ApiKeyRead.model_validate(row)

    assert "key_hash" not in key.model_dump() and GOOD_HASH not in key.model_dump_json()


def test_a_usage_log_is_read_back_whole() -> None:
    row = UsageLog(
        id=1, user_id=UID, operation="cv_parse", input_tokens=1, output_tokens=2, duration_ms=3,
        success=True, created_at=NOW,
    )  # fmt: skip

    assert UsageLogRead.model_validate(row).output_tokens == 2


def test_a_summary_cannot_say_that_a_negative_number_of_tokens_remain() -> None:
    base: dict[str, object] = {
        "user_id": UID,
        "period_start": NOW,
        "period_end": NOW,
        "input_tokens": 1,
        "output_tokens": 1,
        "tokens_used": 2,
        "monthly_token_quota": 5,
        "tokens_remaining": 3,
        "over_quota": False,
    }
    assert UsageSummary.model_validate(base).tokens_remaining == 3

    with pytest.raises(ValidationError):
        UsageSummary.model_validate(base | {"tokens_remaining": -1})

"""Measuring an operation: the meter, the wrapper around the model, and ``UsageService.track``."""

import logging
import uuid
from typing import Any
from unittest.mock import AsyncMock

import anyio
import pytest

from app.core.exceptions import DatabaseOperationError, ParsingError
from app.core.llm import LLMParsingError, LLMResult, LLMUnavailableError
from app.core.usage import UsageMeter
from app.db.repositories import UsageLogRepository, UserRepository
from app.schemas.accounts import UserCreate
from app.schemas.cv_extraction import CVExtraction
from app.services.llm.metered import MeteredLLMProvider
from app.services.usage import UsageService
from tests.cv_samples import extraction_answer
from tests.db_helpers import fresh_database
from tests.fakes import FakeLLMProvider

pytestmark = pytest.mark.anyio


# === the meter ======================================================================


def test_a_new_meter_has_counted_nothing() -> None:
    meter = UsageMeter()

    assert (meter.input_tokens, meter.output_tokens, meter.calls, meter.model) == (0, 0, 0, None)


def test_the_meter_adds_up_the_calls_and_remembers_the_last_model() -> None:
    meter = UsageMeter()

    meter.add(model="model-a", input_tokens=100, output_tokens=10)
    meter.add(model="model-b", input_tokens=5, output_tokens=1)

    assert (meter.input_tokens, meter.output_tokens, meter.calls, meter.model) == (
        105,
        11,
        2,
        "model-b",
    )


def test_a_provider_that_reports_no_tokens_counts_as_zero_not_as_an_error() -> None:
    meter = UsageMeter()

    meter.add(model="m", input_tokens=None, output_tokens=None)
    meter.add(model="m", input_tokens=7, output_tokens=None)

    assert (meter.input_tokens, meter.output_tokens, meter.calls) == (7, 0, 2)


# === the wrapper around the model ===================================================


class Reporting(FakeLLMProvider):
    async def generate_text(self, *, system: str, user: str) -> LLMResult[str]:
        result = await super().generate_text(system=system, user=user)
        return LLMResult(result.content, "text-model", 1, 5, input_tokens=40, output_tokens=8)


async def test_the_wrapper_counts_both_kinds_of_call_and_changes_nothing_in_the_answers() -> None:
    inner = Reporting("hello", extraction_answer(None, is_cv=False))
    meter = UsageMeter()
    wrapped = MeteredLLMProvider(inner, meter)

    text = await wrapped.generate_text(system="s", user="u")
    structured = await wrapped.generate_structured(system="s", user="u", schema=CVExtraction)

    assert text.content == "hello" and text.model == "text-model" and text.input_tokens == 40
    assert isinstance(structured.content, CVExtraction)
    assert (meter.calls, meter.input_tokens, meter.output_tokens) == (
        2,
        40,
        8,
    )  # (the fake says none for #2)


async def test_the_wrapper_passes_the_arguments_through_untouched() -> None:
    inner = FakeLLMProvider("answer")

    await MeteredLLMProvider(inner, UsageMeter()).generate_text(
        system="the system", user="the user"
    )

    assert inner.calls == [("generate_text", "the system", "the user", None)]


async def test_a_call_without_an_answer_is_not_counted_and_its_error_goes_through() -> None:
    meter = UsageMeter()
    wrapped = MeteredLLMProvider(FakeLLMProvider(LLMUnavailableError("down")), meter)

    with pytest.raises(LLMUnavailableError):
        await wrapped.generate_text(system="s", user="u")

    assert (meter.calls, meter.input_tokens) == (0, 0)


async def test_a_rejected_answer_is_counted_once_and_the_same_error_goes_through() -> None:
    rejected = LLMParsingError("bad", issues=("reply: Field required",)).billed(
        model="gpt-test", input_tokens=30, output_tokens=4
    )
    meter = UsageMeter()

    with pytest.raises(LLMParsingError) as error:
        await MeteredLLMProvider(FakeLLMProvider(rejected), meter).generate_text(
            system="s", user="u"
        )

    assert error.value is rejected and error.value.issues == ("reply: Field required",)
    assert (meter.calls, meter.input_tokens, meter.output_tokens) == (1, 30, 4)
    assert meter.model == "gpt-test"


# === track(): one usage log per operation, whatever happens =========================


class Handles:
    """What must be closed when a test is over: the session, then the database."""

    def __init__(self, database_context: Any, session_context: Any) -> None:
        self._database_context = database_context
        self._session_context = session_context

    async def close(self) -> None:
        await self._session_context.__aexit__(None, None, None)
        await self._database_context.__aexit__(None, None, None)


async def make_service() -> tuple[UsageService, UsageLogRepository, uuid.UUID, Handles]:
    database_context = fresh_database()
    database = await database_context.__aenter__()
    session_context = database.session()
    session = await session_context.__aenter__()
    users, usage = UserRepository(session), UsageLogRepository(session)
    owner = await users.create(UserCreate())
    await users.commit()
    return UsageService(usage, users), usage, owner.id, Handles(database_context, session_context)


async def only_log(usage: UsageLogRepository):  # type: ignore[no-untyped-def]
    [row] = await usage.get_multi()
    return row


async def test_a_block_that_works_writes_one_successful_log_with_what_the_meter_holds() -> None:
    service, usage, owner, handles = await make_service()

    async with service.track("cv_parse", owner) as meter:
        meter.add(model="gpt-test", input_tokens=900, output_tokens=60)

    row = await only_log(usage)
    assert (row.operation, row.user_id, row.success, row.error_code) == (
        "cv_parse",
        owner,
        True,
        None,
    )
    assert (row.input_tokens, row.output_tokens, row.model) == (900, 60, "gpt-test")
    await handles.close()


async def test_a_block_that_does_nothing_still_writes_its_log() -> None:
    service, usage, owner, handles = await make_service()

    async with service.track("pdf_render", owner):
        pass

    row = await only_log(usage)
    assert (row.operation, row.input_tokens, row.model, row.success) == (
        "pdf_render",
        0,
        None,
        True,
    )
    await handles.close()


async def test_a_domain_error_is_logged_by_its_code_and_raised_again() -> None:
    service, usage, owner, handles = await make_service()

    class Odd(ParsingError):
        code = "something_odd"

    with pytest.raises(Odd):
        async with service.track("cv_parse", owner) as meter:
            meter.add(model="m", input_tokens=10, output_tokens=2)
            raise Odd("a message that must never be stored: Ayşe Yılmaz")

    row = await only_log(usage)
    assert (row.success, row.error_code, row.input_tokens) == (False, "something_odd", 10)
    assert "Ayşe" not in repr(row.__dict__)
    await handles.close()


async def test_the_log_of_a_failed_operation_holds_the_tokens_of_its_rejected_answers() -> None:
    service, usage, owner, handles = await make_service()

    def rejected() -> LLMParsingError:
        return LLMParsingError("bad").billed(model="gpt-test", input_tokens=30, output_tokens=4)

    with pytest.raises(LLMParsingError):
        async with service.track("match_analyze", owner) as meter:
            llm = MeteredLLMProvider(FakeLLMProvider(rejected(), rejected()), meter)
            with pytest.raises(LLMParsingError):
                await llm.generate_text(system="s", user="u")
            await llm.generate_text(system="s", user="u")

    row = await only_log(usage)
    assert (row.success, row.error_code) == (False, "llm_parsing_error")
    assert (row.input_tokens, row.output_tokens, row.model) == (60, 8, "gpt-test")
    assert (await service.month_to_date(owner)).tokens_used == 68
    await handles.close()


async def test_any_other_error_is_logged_as_internal_and_raised_again() -> None:
    service, usage, owner, handles = await make_service()

    with pytest.raises(RuntimeError, match="boom"):
        async with service.track("cv_parse", owner):
            raise RuntimeError("boom")

    row = await only_log(usage)
    assert (row.success, row.error_code) == (False, "internal_error")
    await handles.close()


async def test_a_cancelled_operation_still_writes_its_log() -> None:
    service, usage, owner, handles = await make_service()

    with anyio.CancelScope() as scope:
        async with service.track("cv_parse", owner) as meter:
            meter.add(model="m", input_tokens=500, output_tokens=0)
            scope.cancel()
            await anyio.sleep(1)  # cancelled here: the client went away

    row = await only_log(usage)
    assert (row.success, row.error_code, row.input_tokens) == (False, "cancelled", 500)
    await handles.close()


async def test_the_time_it_took_is_in_the_log(monkeypatch: pytest.MonkeyPatch) -> None:
    service, usage, owner, handles = await make_service()
    ticks = iter([100.0, 102.5])
    monkeypatch.setattr("app.services.usage.service.time.perf_counter", lambda: next(ticks))

    async with service.track("cv_parse", owner):
        pass

    assert (await only_log(usage)).duration_ms == 2500
    await handles.close()


async def test_a_model_name_longer_than_the_column_is_cut_not_refused() -> None:
    service, usage, owner, handles = await make_service()

    async with service.track("cv_parse", owner) as meter:
        meter.add(model="m" * 200, input_tokens=1, output_tokens=1)

    assert len((await only_log(usage)).model or "") == 64
    await handles.close()


async def test_a_log_that_cannot_be_written_does_not_hide_the_error_of_the_operation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service, usage, owner, handles = await make_service()
    usage.create = AsyncMock(side_effect=DatabaseOperationError("down"))  # type: ignore[method-assign]

    with caplog.at_level(logging.ERROR), pytest.raises(LLMUnavailableError):
        async with service.track("cv_parse", owner):
            raise LLMUnavailableError("The AI model is unavailable.")

    assert "usage_record_failed operation=cv_parse error_type=DatabaseOperationError" in caplog.text
    await handles.close()


async def test_a_log_that_cannot_be_written_does_not_throw_away_a_result() -> None:
    service, usage, owner, handles = await make_service()
    usage.create = AsyncMock(side_effect=DatabaseOperationError("down"))  # type: ignore[method-assign]

    async with service.track("cv_parse", owner):
        result = "the CV"

    assert result == "the CV"  # the block ended normally: nothing was raised
    await handles.close()


async def test_an_unknown_account_is_a_refused_log_that_is_dropped_not_a_crash(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service, usage, _, handles = await make_service()

    with caplog.at_level(logging.ERROR):
        async with service.track("cv_parse", uuid.uuid4()):
            pass

    assert "usage_record_failed" in caplog.text and await usage.count() == 0
    await handles.close()

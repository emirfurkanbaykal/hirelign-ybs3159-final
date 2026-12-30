"""Tests for the scriptable FakeLLMProvider used by later service tests."""

import pytest
from pydantic import BaseModel

from app.core.llm import LLMParsingError
from tests.fakes import FakeLLMProvider

pytestmark = pytest.mark.anyio


class Pong(BaseModel):
    reply: str


async def test_returns_scripted_text_and_records_the_call() -> None:
    fake = FakeLLMProvider("hello")

    result = await fake.generate_text(system="sys", user="usr")

    assert result.content == "hello"
    assert result.attempts == 1
    assert fake.calls == [("generate_text", "sys", "usr", None)]


async def test_structured_accepts_model_instance_and_dict() -> None:
    fake = FakeLLMProvider(Pong(reply="a"), {"reply": "b"})

    first = await fake.generate_structured(system="s", user="u", schema=Pong)
    second = await fake.generate_structured(system="s", user="u", schema=Pong)

    assert (first.content.reply, second.content.reply) == ("a", "b")


async def test_structured_dict_is_validated_like_the_real_provider() -> None:
    fake = FakeLLMProvider({"wrong": 1, "SECRET-VALUE": "x"})

    with pytest.raises(LLMParsingError) as error:
        await fake.generate_structured(system="s", user="u", schema=Pong)

    assert any(issue.startswith("reply:") for issue in error.value.issues)
    assert "SECRET-VALUE" not in " ".join(error.value.issues)


async def test_scripted_exception_is_raised() -> None:
    fake = FakeLLMProvider(LLMParsingError("bad", issues=("reply: Field required",)))

    with pytest.raises(LLMParsingError):
        await fake.generate_structured(system="s", user="u", schema=Pong)


async def test_exhausted_script_fails_loudly() -> None:
    fake = FakeLLMProvider()

    with pytest.raises(AssertionError, match="exhausted"):
        await fake.generate_text(system="s", user="u")

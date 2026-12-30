"""The tailored CV and the letter are written by their own model; the rest keeps ``LLM_MODEL``.

The real adapter on a scripted transport: no network and no tokens.
"""

import httpx2
import pytest
from openai import AsyncOpenAI
from pydantic import BaseModel, SecretStr, ValidationError

from app.core.config import Settings
from app.core.llm import LLMConfigurationError
from app.core.usage import UsageMeter
from app.services.cover_letter import build_cover_letter_service
from app.services.llm import openai_provider
from app.services.llm.metered import MeteredLLMProvider
from app.services.llm.openai_provider import OpenAIProvider
from app.services.optimization import build_cv_tailor
from tests.fakes import FakeLLMProvider
from tests.openai_mocks import ScriptedTransport, completed_response

pytestmark = pytest.mark.anyio


class Answer(BaseModel):
    count: int


def _provider(
    monkeypatch: pytest.MonkeyPatch, transport: ScriptedTransport, **settings: object
) -> OpenAIProvider:
    def client(**kwargs: object) -> AsyncOpenAI:
        mock = httpx2.AsyncClient(transport=httpx2.MockTransport(transport))
        return AsyncOpenAI(api_key="sk-test-not-real", max_retries=0, http_client=mock)

    monkeypatch.setattr(openai_provider, "AsyncOpenAI", client)
    values = {"openai_api_key": SecretStr("sk-test-not-real"), **settings}
    return OpenAIProvider.from_settings(Settings(_env_file=None, **values))  # type: ignore[arg-type]


async def test_only_the_writing_goes_to_terra(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = ScriptedTransport(
        completed_response('{"count": 1}'), completed_response('{"count": 1}')
    )
    provider = _provider(monkeypatch, transport)
    meter = UsageMeter()
    metered = MeteredLLMProvider(provider, meter)

    await metered.generate_structured(system="s", user="u", schema=Answer)
    result = await metered.for_writing().generate_structured(system="s", user="u", schema=Answer)

    reading, writing = transport.body(0), transport.body(1)
    assert reading["model"] == "gpt-4o-mini"
    assert reading["temperature"] == 0.0
    assert "reasoning" not in reading
    assert writing["model"] == result.model == "gpt-6.1-terra"
    assert writing["reasoning"] == {"effort": "low"}
    assert "temperature" not in writing  # a model that thinks rejects it
    assert writing["store"] is False


async def test_no_effort_sends_the_temperature_again(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = ScriptedTransport(completed_response('{"count": 1}'))
    provider = _provider(
        monkeypatch, transport, cv_writer_model="older", cv_writer_reasoning_effort=""
    )

    await provider.for_writing().generate_structured(system="s", user="u", schema=Answer)

    assert transport.body()["temperature"] == 0.0
    assert "reasoning" not in transport.body()


async def test_a_missing_model_names_its_own_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    missing = httpx2.Response(404, json={"error": {"code": "model_not_found", "message": "x"}})
    provider = _provider(monkeypatch, ScriptedTransport(missing))

    with pytest.raises(LLMConfigurationError, match="CV_WRITER_MODEL"):
        await provider.for_writing().generate_text(system="s", user="u")


def test_an_unknown_effort_is_refused() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cv_writer_reasoning_effort="lots")  # type: ignore[arg-type]


def test_the_cv_and_the_letter_both_ask_for_the_writing_model() -> None:
    class TwoModels(FakeLLMProvider):
        asked = 0

        def for_writing(self) -> FakeLLMProvider:
            self.asked += 1
            return self

    llm = TwoModels()
    settings = Settings(_env_file=None)
    build_cv_tailor(settings, llm)
    build_cover_letter_service(settings, llm)
    assert llm.asked == 2

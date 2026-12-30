"""Every model call asks for temperature 0 by default (S8-1).

Reading a posting and judging a requirement should give the same answer to the same question, so the
default is the lowest temperature the providers allow. It is not a promise of the same answer (the
manual runs showed that a model at temperature 0 still reads one text two ways): that is why the
reading of a posting is also remembered (``tests/test_posting_cache.py``). A model that rejects the
setting is served by leaving it empty (``LLM_TEMPERATURE=``).
"""

import pytest
from pydantic import BaseModel, SecretStr

from app.core.config import Settings
from app.services.llm.openai_provider import OpenAIProvider
from tests.openai_mocks import ScriptedTransport, completed_response, make_provider

pytestmark = pytest.mark.anyio


class Reading(BaseModel):
    count: int


def test_the_default_temperature_is_zero() -> None:
    assert Settings(_env_file=None).llm_temperature == 0.0


def test_the_provider_built_from_default_settings_asks_for_zero() -> None:
    provider = OpenAIProvider.from_settings(
        Settings(_env_file=None, openai_api_key=SecretStr("sk-test-not-real"))
    )

    assert provider._temperature == 0.0  # noqa: SLF001


async def test_a_structured_request_carries_the_temperature() -> None:
    """The reading of the posting, the judge and the normalizer all ask this way."""
    transport = ScriptedTransport(completed_response('{"count": 3}'))
    provider, _ = make_provider(transport)  # the default of the helper, as in the settings

    await provider.generate_structured(system="s", user="u", schema=Reading)

    assert transport.body()["temperature"] == 0.0


async def test_an_empty_setting_leaves_the_temperature_out_for_a_model_that_rejects_it() -> None:
    transport = ScriptedTransport(completed_response('{"count": 3}'))
    provider, _ = make_provider(transport, temperature=None)

    await provider.generate_structured(system="s", user="u", schema=Reading)

    assert "temperature" not in transport.body()

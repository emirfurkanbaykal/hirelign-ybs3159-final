"""Live checks against the real OpenAI API.

Skipped by default. Run with ``pytest --live`` after putting OPENAI_API_KEY in
your local .env file. These tests send a tiny, harmless prompt (no CV data) and
cost a fraction of a cent.
"""

import pytest
from pydantic import BaseModel

from app.core.config import load_settings
from app.services.llm import build_llm_provider

pytestmark = [pytest.mark.live, pytest.mark.anyio]


class Pong(BaseModel):
    reply: str


async def test_real_text_and_structured_calls() -> None:
    provider = build_llm_provider(load_settings())

    text = await provider.generate_text(
        system="You are a connectivity check.", user="Reply with the single word: pong"
    )
    structured = await provider.generate_structured(
        system="You are a connectivity check.",
        user="Set reply to the single word: pong",
        schema=Pong,
    )

    assert "pong" in text.content.lower()
    assert "pong" in structured.content.reply.lower()
    assert text.attempts >= 1

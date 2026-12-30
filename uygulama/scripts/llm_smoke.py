"""Manual check of the real LLM connection.

Usage (from the project root, with OPENAI_API_KEY in your local .env):

    python -m scripts.llm_smoke

Sends two tiny prompts that contain no CV data and prints only metadata and the
model's one-word answers. The API key is never printed.
"""

import asyncio
import sys

from pydantic import BaseModel

from app.core.config import ConfigurationError, load_settings
from app.core.exceptions import BaseAppException
from app.services.llm import build_llm_provider


class Pong(BaseModel):
    reply: str


async def main() -> int:
    try:
        settings = load_settings()
        provider = build_llm_provider(settings)
        text = await provider.generate_text(
            system="You are a connectivity check.", user="Reply with the single word: pong"
        )
        structured = await provider.generate_structured(
            system="You are a connectivity check.",
            user="Set reply to the single word: pong",
            schema=Pong,
        )
    except ConfigurationError as error:
        print(error)
        return 1
    except BaseAppException as error:
        print(f"[{error.code}] {error.message}")
        return 1

    print(f"model:      {text.model}")
    print(f"text call:  {text.content!r}  attempts={text.attempts}  {text.latency_ms} ms")
    tokens = f"{structured.input_tokens}/{structured.output_tokens}"
    print(
        f"struct call: {structured.content.reply!r}  attempts={structured.attempts}  "
        f"{structured.latency_ms} ms  tokens in/out={tokens}"
    )
    print("OK: the LLM connection works.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

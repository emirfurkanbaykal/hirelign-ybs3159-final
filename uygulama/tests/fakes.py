"""Test doubles for the LLM layer.

``FakeLLMProvider`` lets service tests (for example the CV parser in S1-3) run
without network access, API keys or cost. Script the answers up front; every
call consumes the next scripted item.
"""

from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.llm import ILLMProvider, LLMParsingError, LLMResult
from app.core.llm.base import SchemaT

Scripted = str | BaseModel | dict[str, Any] | Exception


class FakeLLMProvider(ILLMProvider):
    """Scriptable in-memory LLM provider.

    Each scripted item is consumed by one call:
    * an ``Exception`` is raised (for example ``LLMParsingError(...)``),
    * a ``str`` is returned by ``generate_text``,
    * a model instance or ``dict`` is returned by ``generate_structured``; a ``dict``
      is validated against the requested schema and, like with the real provider, a
      mismatch raises ``LLMParsingError`` (with ``issues``) instead of a raw Pydantic error.

    Attributes:
        calls: Recorded ``(operation, system, user, schema)`` tuples.
    """

    model_name = "fake-model"

    def __init__(self, *script: Scripted) -> None:
        self._script: list[Scripted] = list(script)
        self.calls: list[tuple[str, str, str, type[BaseModel] | None]] = []

    def _next(self) -> Scripted:
        if not self._script:
            raise AssertionError("FakeLLMProvider script is exhausted: more calls than scripted")
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def generate_text(self, *, system: str, user: str) -> LLMResult[str]:
        self.calls.append(("generate_text", system, user, None))
        item = self._next()
        if not isinstance(item, str):
            raise AssertionError("generate_text expects a scripted str")
        return LLMResult(content=item, model=self.model_name, attempts=1, latency_ms=0)

    async def generate_structured(
        self, *, system: str, user: str, schema: type[SchemaT]
    ) -> LLMResult[SchemaT]:
        self.calls.append(("generate_structured", system, user, schema))
        item = self._next()
        if isinstance(item, schema):
            content = item
        elif isinstance(item, dict):
            try:
                content = schema.model_validate(item)
            except ValidationError as error:
                raise LLMParsingError.from_validation_error(
                    "LLM output did not match the expected schema", error
                ) from None
        else:
            raise AssertionError("generate_structured expects a scripted model or dict")
        return LLMResult(content=content, model=self.model_name, attempts=1, latency_ms=0)

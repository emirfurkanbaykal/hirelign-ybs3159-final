"""An LLM provider that reports what each call used to a :class:`~app.core.usage.UsageMeter`."""

from typing import Any

from app.core.llm import ILLMProvider, LLMError, LLMResult
from app.core.llm.base import SchemaT
from app.core.usage import UsageMeter


class MeteredLLMProvider(ILLMProvider):
    """Wraps a provider and adds the tokens of every answer to a meter, changing nothing else.

    Make one for each operation (it holds that operation's meter) around the provider that the
    whole application shares. It sees the numbers of the answers only, never their content.

    An answer the provider received but rejected (wrong schema, refusal, empty, cut off) was
    billed too: its numbers come with the error, are counted once, and the error goes through
    unchanged. A call that got no answer counts nothing.
    """

    def __init__(self, inner: ILLMProvider, meter: UsageMeter) -> None:
        self._inner = inner
        self._meter = meter

    def for_writing(self) -> ILLMProvider:
        """The writing model, counted by the same meter."""
        return MeteredLLMProvider(self._inner.for_writing(), self._meter)

    async def generate_text(self, *, system: str, user: str) -> LLMResult[str]:
        try:
            result = await self._inner.generate_text(system=system, user=user)
        except LLMError as error:
            self._count_rejected(error)
            raise
        self._count(result)
        return result

    async def generate_structured(
        self, *, system: str, user: str, schema: type[SchemaT]
    ) -> LLMResult[SchemaT]:
        try:
            result = await self._inner.generate_structured(system=system, user=user, schema=schema)
        except LLMError as error:
            self._count_rejected(error)
            raise
        self._count(result)
        return result

    def _count(self, result: LLMResult[Any]) -> None:  # (the content does not matter here)
        self._meter.add(
            model=result.model, input_tokens=result.input_tokens, output_tokens=result.output_tokens
        )

    def _count_rejected(self, error: LLMError) -> None:
        if error.billed_model is None:  # no answer was received
            return
        self._meter.add(
            model=error.billed_model,
            input_tokens=error.input_tokens,
            output_tokens=error.output_tokens,
        )

"""A scripted judge model that points at names by their place in the message it was sent."""

import json
from typing import Any

from app.core.llm import LLMResult
from app.core.llm.base import SchemaT
from tests.fakes import FakeLLMProvider


def sent_lists(user: str) -> tuple[list[str], list[str]]:
    """The requirements and the CV skills of a judge message."""
    lines = user.splitlines()
    return (
        json.loads(lines[lines.index("REQUIREMENTS") + 1]),
        json.loads(lines[lines.index("CV_SKILLS") + 1]),
    )


def _at(names: list[str], place: int) -> str:
    return names[place] if 0 <= place < len(names) else f"not in the list ({place})"


class PointingLLM(FakeLLMProvider):
    """Script items are lists of (place of the requirement, place of the skill)."""

    def __init__(self, *script: Any) -> None:
        super().__init__(*script)

    async def generate_structured(
        self, *, system: str, user: str, schema: type[SchemaT]
    ) -> LLMResult[SchemaT]:
        if self._script and isinstance(self._script[0], list):
            asked, offered = sent_lists(user)
            self._script[0] = {
                "verdicts": [
                    {"requirement": _at(asked, left), "skill": _at(offered, right)}
                    for left, right in self._script[0]
                ]
            }
        return await super().generate_structured(system=system, user=user, schema=schema)

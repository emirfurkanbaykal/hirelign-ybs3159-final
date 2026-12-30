"""What the language model returns when it matches unknown skills to standard names.

LLM-facing schema, kept tiny: the model only lists the skills that *are* a standard skill under
another name, so most answers are an empty list and the call stays fast and cheap.
"""

from pydantic import Field

from app.schemas.base import LLMSchemaModel


class SkillMatch(LLMSchemaModel):
    """One skill that is the same skill as a standard name."""

    id: int = Field(..., description="The id of the skill, as given.")
    standard: str = Field(
        ..., description="The matching name from STANDARD, copied exactly as written there."
    )


class SkillMatchBatch(LLMSchemaModel):
    """The skills that are the same skill as a STANDARD name. Leave out every other skill."""

    matches: list[SkillMatch] = Field(
        default_factory=list,
        description="One entry per skill that is a translation, abbreviation or spelling "
        "variant of a STANDARD name. Empty list if there is none.",
    )

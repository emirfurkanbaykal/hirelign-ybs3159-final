"""What the language model returns when it checks requirements against the skills of a CV.

LLM-facing schema, kept tiny: the model lists only the requirements it found a satisfying CV
skill for, and copies both names. It used to answer with two numbers (the place of the requirement
and the place of the skill); a small model mixed the two lists up and wrote the skill's number for
both, so "writing documentation" was met by "SQL" because both were number 4. A copied name cannot
be mixed up, and a name that is not in the lists is rejected in code.
"""

from pydantic import Field

from app.schemas.base import LLMSchemaModel


class RequirementVerdict(LLMSchemaModel):
    """One requirement that a CV skill satisfies."""

    requirement: str = Field(..., description="The requirement, copied exactly as given.")
    skill: str = Field(..., description="The CV skill that satisfies it, copied exactly as given.")


class RequirementVerdictBatch(LLMSchemaModel):
    """The requirements that a CV skill satisfies. Leave out every other requirement."""

    verdicts: list[RequirementVerdict] = Field(
        default_factory=list,
        description="One entry per requirement that one of the CV skills satisfies. "
        "Empty list if there is none.",
    )

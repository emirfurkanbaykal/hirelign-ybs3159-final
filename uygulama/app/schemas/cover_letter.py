"""The cover letter (S3-5): what the model writes, and the finished letter.

The model writes **three paragraphs and nothing else** (``CoverLetterDraft``): the schema has one
field per paragraph, so the three-paragraph structure cannot be broken. The salutation, the
closing and the signature are added by the system from fixed templates, so the model can neither
invent a name nor leave a placeholder there.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.phrasing import Language
from app.schemas.base import LLMSchemaModel, TextList


class ForbiddenSkill(BaseModel):
    """A skill of the job that the candidate lacks, with every way it can be written."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    requirement: str
    forms: list[str]


class LetterBrief(BaseModel):
    """What the model is told about the job: only what the letter may use.

    Attributes:
        language: The language of the letter.
        company_name: The company, as the user gave it (``None`` if unknown: the letter then says
            "your organization").
        job_title: The job title of the posting (``None`` if the posting has none).
        strongest_skills: Skills of the posting that the candidate really has, strongest first.
        forbidden_terms: Skills of the posting that the candidate lacks: never to be mentioned.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    language: Language
    company_name: str | None
    job_title: str | None
    strongest_skills: list[str]
    forbidden_terms: list[ForbiddenSkill]


class CoverLetterDraft(LLMSchemaModel):
    """The three body paragraphs the model writes (and the skills it names)."""

    hook: str = Field(
        description="Paragraph 1: the position (exact job title) and the company (exact company "
        "name, or 'your organization' if none is given), and why the candidate is a fit, in one to "
        "three sentences. Plain text, one paragraph, no line breaks."
    )
    value_proposition: str = Field(
        description="Paragraph 2: the strongest matched skills, each tied to what the CV shows. "
        "Only facts of the CV. Plain text, one paragraph, no line breaks."
    )
    call_to_action: str = Field(
        description="Paragraph 3: a direct call to action and a professional closing sentence. "
        "No salutation, no sign-off, no name. Plain text, one paragraph, no line breaks."
    )
    skills_highlighted: TextList = Field(
        default_factory=list,
        description="The skills from strongest_skills that the paragraphs name, written as in the "
        "brief. Empty list if none.",
    )

    @field_validator("hook", "value_proposition", "call_to_action")
    @classmethod
    def _one_paragraph(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a paragraph must not be blank")
        if "\n" in value.strip():
            raise ValueError("a paragraph must be one block of text, without line breaks")
        return value

    @property
    def paragraphs(self) -> list[str]:
        """The three paragraphs in order."""
        return [self.hook, self.value_proposition, self.call_to_action]


class CoverLetter(BaseModel):
    """A finished letter: salutation, exactly three paragraphs, closing, signature.

    Attributes:
        content: The whole letter as text, ready to copy.
        salutation: ``Dear Acme Hiring Team,`` or the generic form.
        paragraphs: The three body paragraphs.
        closing: ``Sincerely,``.
        signature: The candidate's name from the CV (``None`` if the CV has none).
        company_name: The company used (``None``: generic phrasing).
        job_title: The job title used (``None``: generic phrasing).
        skills_highlighted: The strongest matched skills the letter names.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    content: str = Field(min_length=1)
    salutation: str = Field(min_length=1)
    paragraphs: list[str]
    closing: str = Field(min_length=1)
    signature: str | None = None
    company_name: str | None = None
    job_title: str | None = None
    skills_highlighted: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _three_paragraphs(self) -> "CoverLetter":
        if len(self.paragraphs) != 3 or not all(p.strip() for p in self.paragraphs):
            raise ValueError("a cover letter has exactly three non-empty paragraphs")
        return self


FallbackReason = Literal["hallucination", "rule_violation", "invalid_output"]


class CoverLetterResult(BaseModel):
    """What the letter service hands back. A letter in it is always safe to show.

    Attributes:
        status: ``generated`` (the model's letter passed every check), ``fallback`` (the model could
            not write a clean letter in the allowed attempts: a plain template letter built only
            from facts of the CV is returned) or ``unavailable`` (not even the template passed).
        letter: The letter, or ``None`` if ``unavailable``.
        attempts: How many times the model was asked.
        warning: For a fallback or an unavailable letter, a message for the user.
        fallback_reason: Why the last answer of the model was rejected.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["generated", "fallback", "unavailable"]
    letter: CoverLetter | None = None
    attempts: int = Field(ge=0)
    warning: str | None = None
    fallback_reason: FallbackReason | None = None

    @model_validator(mode="after")
    def _the_fields_agree(self) -> "CoverLetterResult":
        if self.status == "generated":
            if self.letter is None or self.warning is not None or self.fallback_reason is not None:
                raise ValueError("a generated letter has a letter and no warning")
            if self.attempts < 1:
                raise ValueError("a generated letter means the model was asked at least once")
            return self
        if not self.warning or self.fallback_reason is None or self.attempts < 1:
            raise ValueError("a fallback needs a warning, a reason and at least one attempt")
        if (self.status == "fallback") != (self.letter is not None):
            raise ValueError("a fallback has a letter, an unavailable result has none")
        return self

"""Interview practice: a question pool by category, more questions on request, answer feedback.

The pool is written by hand (``app.services.interview.pool_data``) and is the same for everyone:
it holds nothing about a person. Two calls use the language model, and only when the person asks:
more questions for a category (the request carries the category and a level, no CV), and
feedback on one typed answer. The answer is never stored and never logged.

Two kinds of models: the ``*Draft`` ones are what the language model fills in (strict, small);
the others are what the API takes and gives.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.core.phrasing import Language
from app.schemas.base import LLMSchemaModel, TextList

CategoryId = Literal["python", "sql", "aws", "kubernetes", "data", "excel", "figma", "git"]
Level = Literal["junior", "mid", "senior"]
QuestionKind = Literal["concept", "practical", "scenario"]
LengthHint = Literal["short", "ok", "long"]
MAX_ANSWER_CHARS = 3000
MAX_POINTS = 6


# --- what the model fills in (strict mode: no enum, no length keywords; the service trims) ------


def _kind(value: object) -> object:
    """An unknown kind is read as "concept" (the schema sends no enum: see json_schema_rules)."""
    if isinstance(value, str):
        value = value.strip().lower()
        return value if value in ("concept", "practical", "scenario") else "concept"
    return value


def _level(value: object) -> object:
    """An unknown level is read as "mid"."""
    if isinstance(value, str):
        value = value.strip().lower()
        return value if value in ("junior", "mid", "senior") else "mid"
    return value


class QuestionDraft(LLMSchemaModel):
    kind: Annotated[str, BeforeValidator(_kind)] = Field(
        description='One of "concept", "practical", "scenario".'
    )
    level: Annotated[str, BeforeValidator(_level)] = Field(
        description='One of "junior", "mid", "senior".'
    )
    question: str = Field(description="One interview question, as an interviewer asks it.")
    points: TextList = Field(
        description="Three to five short points a good answer contains. Only facts you are sure of."
    )


class QuestionsDraft(LLMSchemaModel):
    questions: list[QuestionDraft]


class PointDraft(LLMSchemaModel):
    covered: bool = Field(description="True only if the answer itself says this point.")
    note: str = Field(description="One sentence: what the answer says, or what is missing.")


class FeedbackDraft(LLMSchemaModel):
    points: list[PointDraft] = Field(
        description="One item per reference point, in the same order. Empty if none were given."
    )
    strengths: TextList = Field(description="At most 3: what the answer does well.")
    improvements: TextList = Field(
        description="At most 4, the most useful first. Include any statement that is wrong."
    )
    overall: int = Field(description="1 weak, 2, 3 fair, 4, 5 strong.")
    outline: TextList = Field(
        description="At most 5 lines: a better order for the SAME answer. Only facts the answer "
        "gives; a missing fact is a [placeholder in brackets], never invented."
    )


# --- the API ------------------------------------------------------------------------------------


class PoolCategory(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: CategoryId
    title: str
    description: str
    basis: str = Field(description="The public material the questions are based on.")
    aliases: list[str] = Field(description="Skill names that point to this category (lower case).")
    count: int = Field(description="How many questions the pool has for it.")


class PoolCategories(BaseModel):
    model_config = ConfigDict(frozen=True)

    categories: list[PoolCategory]
    notice: str = Field(description="What the pool is and is not (to be shown with it).")


class PoolQuestion(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    category: CategoryId
    level: Level
    kind: QuestionKind
    question: str
    points: list[str] = Field(description="What a good answer contains: a checklist.")
    source: Literal["pool", "ai"] = Field(description="'ai' questions are not checked by a person.")


class SponsorCard(BaseModel):
    """A paid placement. Always labelled; never chosen by who the person is."""

    model_config = ConfigDict(frozen=True)

    label: Literal["Sponsorlu"] = "Sponsorlu"
    title: str
    provider: str
    description: str
    url: str


class PoolQuestions(BaseModel):
    model_config = ConfigDict(frozen=True)

    category: PoolCategory
    questions: list[PoolQuestion]
    sponsor: SponsorCard | None = Field(
        default=None, description="The sponsor of this category, when there is one."
    )


class MoreQuestionsRequest(BaseModel):
    """Ask for more questions in one category. There is no CV in it, nothing about a person."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    category: CategoryId
    level: Level | None = None
    count: int = Field(default=3, ge=1, le=5)
    exclude: list[Annotated[str, Field(max_length=400)]] = Field(
        default_factory=list, max_length=30, description="Questions already on the screen."
    )
    language: Language = "tr"


class MoreQuestions(BaseModel):
    model_config = ConfigDict(frozen=True)

    questions: list[PoolQuestion]
    stored: Literal[False] = Field(default=False, description="Nothing of this is kept.")


class AnswerFeedbackRequest(BaseModel):
    """One question and the person's typed answer (never stored, never logged)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    question: str = Field(min_length=5, max_length=400)
    category: CategoryId
    answer: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)
    points: list[Annotated[str, Field(max_length=300)]] = Field(
        default_factory=list, max_length=MAX_POINTS, description="The question's reference points."
    )
    language: Language = "tr"


class PointCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    point: str
    covered: bool
    note: str


class AnswerFeedback(BaseModel):
    model_config = ConfigDict(frozen=True)

    points: list[PointCheck] = Field(description="Which reference points the answer covers.")
    covered_count: int
    strengths: list[str]
    improvements: list[str]
    overall: int = Field(ge=1, le=5)
    outline: list[str]
    word_count: int
    length_hint: LengthHint = Field(
        description="short under 40 words, long over 400 (about 1.5-3 minutes spoken is ok)."
    )
    stored: Literal[False] = False

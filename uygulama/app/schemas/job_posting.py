"""Job posting schema: what a role asks of the candidate, with the noise removed.

Like the CV schema, the descriptions in this module are instructions for the language model
(they become the ``description`` entries of the JSON schema), so they are short and explicit.
They are also sent with every request, so they stay brief: the long rules are in the system
prompt (``app.services.job_posting.prompts``).

Design rules:

* Only candidate requirements. Company history, marketing, benefits and legal boilerplate
  have no place in the schema, so the model has nowhere to put them.
* Skills stay as written in the posting (no translation, no normalization): matching
  synonyms across Turkish and English is the job of the skill normalization step (S2-3).
* Anti-hallucination by design: everything is optional or an empty list, so the model is
  never forced to make something up. ``minimum_years_of_experience`` is ``null`` unless the
  text names a number of years; ``0`` means the text says that no experience is needed.
  The service additionally checks that every item really occurs in the text.
* Flat and small (lists of short items, a few fields): few output tokens keep the parse fast.
"""

from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

from app.core.text import fold
from app.schemas.base import LLMSchemaModel, OptionalText, TextList
from app.schemas.long_items import cut_to_size, is_sentence

MAX_SKILL_CHARS = 80  # a skill is a short name; a longer item is a sentence copied by mistake
# A sentence gets this far: the parser asks the model again, and moves it if that does not help.
MAX_SENTENCE_CHARS = 400
MAX_SKILLS_PER_LIST = 60  # far above any real posting; bounds the work of the matching engine
MAX_YEARS_OF_EXPERIENCE = 60
MAX_LANGUAGE_NAME_CHARS = 40
MAX_OTHER_REQUIREMENT_CHARS = 120  # a degree or portfolio line is longer than a skill name
MAX_OTHER_REQUIREMENTS = 20
MAX_LANGUAGE_REQUIREMENTS = 10
MAX_ALTERNATIVE_GROUPS = 10
MAX_OPTIONS_PER_GROUP = 10
MAX_FIELDS_OF_STUDY = 10
MAX_FIELD_CHARS = 80

CEFR_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")


def _cefr_or_none(value: object) -> object:
    """A level written as ``b2`` or ``B2`` is ``B2``; anything else is "no level stated"."""
    if isinstance(value, str):
        code = value.strip().upper()
        return code if code in CEFR_LEVELS else None
    return value


def _check_skills(items: list[str]) -> list[str]:
    """Keep each skill once (case-insensitive, first spelling wins) and reject sentences."""
    seen: set[str] = set()
    unique: list[str] = []
    for index, item in enumerate(items):
        limit = MAX_SENTENCE_CHARS if is_sentence(item) else MAX_SKILL_CHARS
        if len(item) > limit:
            raise ValueError(
                f"item {index} is longer than {limit} characters: write a skill "
                "as a short name, not as a sentence"
            )
        key = fold(item)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    if len(unique) > MAX_SKILLS_PER_LIST:
        raise ValueError(f"more than {MAX_SKILLS_PER_LIST} items: list only the real requirements")
    return unique


def _integer_or_none(value: object) -> object:
    """A ``True`` would silently pass as ``1`` year."""
    if isinstance(value, bool):
        raise ValueError("must be an integer or null, not true/false")
    return value


def _check_years(value: int | None) -> int | None:
    if value is not None and not 0 <= value <= MAX_YEARS_OF_EXPERIENCE:
        raise ValueError(f"must be between 0 and {MAX_YEARS_OF_EXPERIENCE}, or null")
    return value


def _check_other(items: list[str]) -> list[str]:
    """Keep each requirement once; they may be short sentences, but not paragraphs."""
    seen: set[str] = set()
    unique: list[str] = []
    for index, item in enumerate(items):
        if len(item) > MAX_OTHER_REQUIREMENT_CHARS:
            raise ValueError(
                f"item {index} is longer than {MAX_OTHER_REQUIREMENT_CHARS} characters: "
                "shorten it to the requirement itself"
            )
        if fold(item) not in seen:
            seen.add(fold(item))
            unique.append(item)
    if len(unique) > MAX_OTHER_REQUIREMENTS:
        raise ValueError(f"more than {MAX_OTHER_REQUIREMENTS} items: list only the real ones")
    return unique


SkillList = Annotated[TextList, AfterValidator(_check_skills)]
OtherList = Annotated[TextList, AfterValidator(_check_other)]
OptionalYears = Annotated[
    int | None, BeforeValidator(_integer_or_none), AfterValidator(_check_years)
]


class LanguageRequirement(LLMSchemaModel):
    """A spoken language the posting asks for, with the level when it states one."""

    name: str = Field(
        ...,
        description="The language as the posting writes it, for example 'English' or "
        "'Almanca'. Only a spoken or written human language, never a programming language.",
    )
    level: Annotated[str | None, BeforeValidator(_cefr_or_none)] = Field(
        default=None,
        description="The level the posting states, as a CEFR code: A1, A2, B1, B2, C1 or C2. "
        "null if it states no level.",
    )
    required: bool = Field(
        ...,
        description="True if the posting requires the language, false if it is only a plus.",
    )


class SkillAlternatives(LLMSchemaModel):
    """Options: one is enough."""

    options: SkillList = Field(..., description="The skills offered, as written.")
    open_ended: bool = Field(..., description="True if a similar skill also counts.")


class FieldOfStudy(LLMSchemaModel):
    """Departments asked for."""

    fields: Annotated[TextList, AfterValidator(_check_other)] = Field(
        ..., description="Each department as written."
    )
    related_accepted: bool = Field(..., description="True if related fields also count.")
    required: bool = Field(..., description="False if only a plus.")


class JobPosting(LLMSchemaModel):
    """What a job posting asks of the candidate. Marketing, benefits and legal text are not
    part of it."""

    job_title: OptionalText = Field(
        default=None,
        description="The role title as the posting states it. null if it states none.",
    )
    mandatory_skills: SkillList = Field(
        default_factory=list,
        description="Skills, tools and knowledge the candidate must have. Short names in the "
        "posting's own words, one per item. Empty list if none.",
    )
    preferred_skills: SkillList = Field(
        default_factory=list,
        description="Only skills the posting marks as nice to have, a plus or an advantage. "
        "Never repeat a mandatory skill. Empty list if none.",
    )
    soft_skills: SkillList = Field(
        default_factory=list,
        description="Personal and interpersonal qualities such as teamwork or leadership, "
        "one per item, as written. Empty list if none.",
    )
    language_requirements: list[LanguageRequirement] = Field(
        default_factory=list,
        description="Spoken languages the posting asks for (English, German, ...), each once, "
        "with its level if stated. Never list a language in the skills lists. Empty if none.",
    )
    other_requirements: OtherList = Field(
        default_factory=list,
        description="Requirements that are not skills or spoken languages: a degree or "
        "field of study, a student status, a portfolio, a hackathon or competition, a "
        "certificate, work authorization. One short item each, as written. Empty if none.",
    )
    minimum_years_of_experience: OptionalYears = Field(
        default=None,
        description="Minimum years of experience the posting states, as an integer (the "
        "lower number of a range). null if it states no number of years: never guess it "
        "from words like senior.",
    )
    skill_alternatives: list[SkillAlternatives] = Field(
        default_factory=list, description="See rule 10. Empty if none."
    )
    field_of_study: FieldOfStudy | None = Field(
        default=None, description="See rule 11. null if none."
    )
    not_counted: SkipJsonSchema[list[str]] = Field(
        default_factory=list,
        description="Set by the parser, never by the model: names in the text that were not "
        "counted as requirements (company text, duties or benefits).",
    )

    @model_validator(mode="before")
    @classmethod
    def _long_items_are_cut(cls, data: Any) -> Any:
        """One sentence among the items does not cost the whole reading."""
        return cut_to_size(data, max_skill=MAX_SKILL_CHARS, max_other=MAX_OTHER_REQUIREMENT_CHARS)

    @model_validator(mode="after")
    def _alternatives_are_listed_skills(self) -> "JobPosting":
        """Keep only options that are listed skills, and only groups that still offer a choice.

        A group is repaired, never refused: an option the lists do not hold (removed by the
        grounding check, or a model slip) is dropped, and a group left with one option is a
        choice only if it is open-ended ("Python vb.").
        """
        listed = {fold(skill) for skill in (*self.mandatory_skills, *self.preferred_skills)}
        kept: list[SkillAlternatives] = []
        taken: set[str] = set()
        for group in self.skill_alternatives[:MAX_ALTERNATIVE_GROUPS]:
            options = [
                option
                for option in group.options[:MAX_OPTIONS_PER_GROUP]
                if fold(option) in listed and fold(option) not in taken
            ]
            if len(options) >= 2 or (options and group.open_ended):
                taken.update(fold(option) for option in options)
                kept.append(SkillAlternatives(options=options, open_ended=group.open_ended))
        if kept != self.skill_alternatives:
            self.skill_alternatives = kept
        return self

    @model_validator(mode="after")
    def _fields_of_study_are_short(self) -> "JobPosting":
        study = self.field_of_study
        if study is None:
            return self
        fields = [item for item in study.fields if len(item) <= MAX_FIELD_CHARS]
        fields = fields[:MAX_FIELDS_OF_STUDY]
        if not fields:
            self.field_of_study = None
        elif fields != study.fields:
            self.field_of_study = FieldOfStudy(
                fields=fields, related_accepted=study.related_accepted, required=study.required
            )
        return self

    @model_validator(mode="after")
    def _each_language_once(self) -> "JobPosting":
        """A language named twice is one requirement: the stricter reading wins."""
        if len(self.language_requirements) > MAX_LANGUAGE_REQUIREMENTS:
            raise ValueError(
                f"more than {MAX_LANGUAGE_REQUIREMENTS} languages: list only real ones"
            )
        for item in self.language_requirements:
            if len(item.name) > MAX_LANGUAGE_NAME_CHARS:
                raise ValueError("a language name is a word, not a sentence")
        seen: dict[str, LanguageRequirement] = {}
        for item in self.language_requirements:
            key = fold(item.name)
            known = seen.get(key)
            if known is None or (item.required and not known.required):
                seen[key] = item
        if len(seen) != len(self.language_requirements):
            self.language_requirements = list(seen.values())
        return self

    @model_validator(mode="after")
    def _mandatory_wins_over_preferred(self) -> "JobPosting":
        """A skill listed as both is required: the stricter reading is the safe one."""
        mandatory = {fold(skill) for skill in self.mandatory_skills}
        kept = [skill for skill in self.preferred_skills if fold(skill) not in mandatory]
        if len(kept) != len(self.preferred_skills):
            self.preferred_skills = kept
        return self

    @property
    def has_requirements(self) -> bool:
        """Whether the posting states anything a candidate can be matched against."""
        return bool(
            self.mandatory_skills
            or self.preferred_skills
            or self.soft_skills
            or self.language_requirements
            or self.other_requirements
            or self.field_of_study is not None
            or self.minimum_years_of_experience is not None
        )

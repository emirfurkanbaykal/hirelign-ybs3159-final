"""What the language model returns when it reads CV text (LLM-facing schema).

Like ``cv.py``, the descriptions here are instructions for the model. The result has
two parts on purpose: the model first states *whether the text is a CV at all*
(``is_cv`` comes first, and structured output keeps the schema order), and only then
fills ``cv``. For a recipe or an empty page the model answers ``is_cv=false`` and
``cv=null``, so there is nothing to invent.
"""

from typing import Any

from pydantic import Field, model_validator

from app.schemas.cv import CV, CVModel


def _merge_category_skills(value: Any) -> Any:
    """Make ``technical_skills`` list every skill that the model put under a heading.

    The scorer reads the flat list, so a skill that the model wrote under a heading only must not
    be lost. Anything that is not the expected shape is left for the normal validation to refuse.
    """
    cv = value.get("cv") if isinstance(value, dict) else None
    skills = cv.get("skills") if isinstance(cv, dict) else None
    if not isinstance(value, dict) or not isinstance(cv, dict) or not isinstance(skills, dict):
        return value
    # Only the person who owns the CV confirms a skill: whatever the model wrote there is dropped.
    mine = ("user_attested", "user_attested_languages")
    skills = {key: item for key, item in skills.items() if key not in mine}
    value = {**value, "cv": {**cv, "skills": skills}}
    cv = value["cv"]
    flat, categories = skills.get("technical_skills"), skills.get("categories")
    if not isinstance(categories, list) or not (flat is None or isinstance(flat, list)):
        return value
    merged = [item for item in (flat or []) if isinstance(item, str)]
    seen = {item.casefold() for item in merged}
    for category in categories:
        listed = category.get("skills") if isinstance(category, dict) else None
        for item in listed if isinstance(listed, list) else []:
            if isinstance(item, str) and item.strip() and item.strip().casefold() not in seen:
                seen.add(item.strip().casefold())
                merged.append(item.strip())
    return {**value, "cv": {**cv, "skills": {**skills, "technical_skills": merged}}}


class CVExtraction(CVModel):
    """The result of reading a text that should be a CV. First decide whether the text
    is a CV at all, then extract it."""

    is_cv: bool = Field(
        ...,
        description="True only if the text is a CV or resume, or a recognizable part of one "
        "(work history, education, skills, ...). False for anything else, for example a "
        "recipe, article, letter, form, invoice, or empty or meaningless text.",
    )
    cv: CV | None = Field(
        default=None,
        description="The extracted CV. Must be null when is_cv is false. Never create CV "
        "data from text that is not a CV.",
    )

    @model_validator(mode="before")
    @classmethod
    def _skills_under_headings_are_listed(cls, value: Any) -> Any:
        return _merge_category_skills(value)

    @model_validator(mode="after")
    def _cv_is_required_for_a_cv(self) -> "CVExtraction":
        if self.is_cv and self.cv is None:
            raise ValueError("cv must be provided when is_cv is true")
        return self

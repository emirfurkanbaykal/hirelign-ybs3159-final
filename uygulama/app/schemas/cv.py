"""CV schema: the target structure for LLM structured output and downstream logic.

The field and class descriptions in this module are not just documentation: they are
sent to the language model as instructions (they become the ``description`` entries of
the JSON schema). They are therefore written for the model: short, explicit, and
repeating the key rules (copy exactly, never invent, ``null`` / empty list when absent).

Design rules (see also the README):

* Flat and explicit: at most three levels (CV -> section -> item). No ``Any``, no
  unions other than "value or null", no recursion; this keeps token usage low and
  stays inside OpenAI Structured Outputs limits (<= 100 properties, <= 5 levels).
* Lenient in what it accepts, strict about types: blank strings become ``None``,
  ``null`` list values become ``[]``, dates are kept as strings and normalized when
  recognizable; but a wrong *type* (a number where text is expected, a string where a
  list is expected) is a ``ValidationError``.
* Anti-hallucination by design: every descriptive field is optional (``null`` when the
  CV does not state it), so the model is never forced to make something up.
* Data minimization: only what is needed to rebuild a CV. No date of birth, gender,
  nationality, marital status, photo or identity numbers. The one place that holds a third
  party's details is ``references`` (name and contact exactly as the CV prints them); they
  are kept apart from the text that is rewritten and are never logged.
"""

from typing import Annotated

from pydantic import (
    AfterValidator,
    BeforeValidator,
    Field,
    model_validator,
)

from app.schemas.base import LLMSchemaModel, OptionalText, TextList
from app.schemas.cv_dates import normalize_date

# --- reusable annotated types ---------------------------------------------------------


def _none_to_empty_list(value: object) -> object:
    """``null`` where a list is expected means "none"."""
    return [] if value is None else value


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be empty")
    return value


OptionalDate = Annotated[str | None, BeforeValidator(normalize_date)]
RequiredText = Annotated[str, AfterValidator(_not_blank)]

_DATE_RULES = (
    "Format: YYYY-MM (or YYYY if only the year is given). Convert month names and other "
    "notations to this format; if a date cannot be converted reliably, copy it exactly as "
    "written."
)
_NEVER_INVENT = "Use only what the CV states; never guess."


# --- base class -----------------------------------------------------------------------


class CVModel(LLMSchemaModel):
    """Base of all CV models: unknown fields are rejected, text is stripped."""


# --- sections -------------------------------------------------------------------------


class ContactInfo(CVModel):
    """The candidate's contact details exactly as printed in the CV. Collect only the
    fields below; never extract date of birth, age, gender, nationality, marital status,
    a photo or identity numbers."""

    full_name: OptionalText = Field(
        default=None,
        description="Candidate's full name exactly as written in the CV. Null if not present.",
    )
    email: OptionalText = Field(
        default=None,
        description="E-mail address exactly as written. Null if not present.",
    )
    phone: OptionalText = Field(
        default=None,
        description="Phone number exactly as written, with country code if shown. "
        "Null if not present.",
    )
    location: OptionalText = Field(
        default=None,
        description="City and/or country of residence as written in the contact details, "
        "for example 'Istanbul, Turkey'. Null if not present.",
    )
    linkedin_url: OptionalText = Field(
        default=None,
        description="LinkedIn profile URL exactly as written. Null if no URL is shown; "
        "do not build a URL from a name.",
    )
    github_url: OptionalText = Field(
        default=None,
        description="GitHub profile URL exactly as written. Null if no URL is shown; "
        "do not build a URL from a name.",
    )
    website_url: OptionalText = Field(
        default=None,
        description="Personal website or portfolio URL exactly as written. "
        "Null if no URL is shown.",
    )


class Education(CVModel):
    """One education entry (degree, school, or course of study)."""

    institution: OptionalText = Field(
        default=None,
        description="Name of the university, school or institution exactly as written. "
        "Null if not stated.",
    )
    degree: OptionalText = Field(
        default=None,
        description="Degree or qualification as written, for example 'BSc', 'Lisans', "
        "'MSc', 'High School Diploma'. Null if not stated.",
    )
    field_of_study: OptionalText = Field(
        default=None,
        description="Major or field of study as written, for example 'Computer Engineering'. "
        "Null if not stated.",
    )
    location: OptionalText = Field(
        default=None,
        description="City and/or country of the institution as written. Null if not stated.",
    )
    start_date: OptionalDate = Field(
        default=None,
        description=f"Start date. {_DATE_RULES} Null if not stated.",
    )
    end_date: OptionalDate = Field(
        default=None,
        description=f"End or graduation date. {_DATE_RULES} Use 'Present' if the education "
        "is ongoing (for example 'Present', 'Devam ediyor'). Null if not stated.",
    )
    gpa: OptionalText = Field(
        default=None,
        description="Grade or GPA exactly as written, for example '3.4/4.0'. Null if not stated.",
    )
    highlights: TextList = Field(
        default_factory=list,
        description="Honors, awards, thesis title, relevant courses or other notes listed "
        "under this entry, one item per line or bullet, exactly as written. "
        "Empty list if none.",
    )

    @model_validator(mode="after")
    def _must_identify_itself(self) -> "Education":
        if not (self.institution or self.degree or self.field_of_study):
            raise ValueError("at least one of institution, degree or field_of_study is required")
        return self


class WorkExperience(CVModel):
    """One position held: an employer and a role, with its description."""

    company: OptionalText = Field(
        default=None,
        description="Employer or organization name exactly as written. Null if not stated.",
    )
    job_title: OptionalText = Field(
        default=None,
        description="Job title exactly as written. Null if not stated.",
    )
    location: OptionalText = Field(
        default=None,
        description="City and/or country of the position as written. Null if not stated.",
    )
    subtitle: OptionalText = Field(
        default=None,
        description="A line printed with the position that is not the title, company or "
        "dates: research area, department, team or supervisor, for example 'AI in "
        "Gynecological Healthcare | Supervisor: Dr. X'. Copy it exactly as written. "
        "Null if there is none.",
    )
    start_date: OptionalDate = Field(
        default=None,
        description=f"Start date. {_DATE_RULES} Null if not stated.",
    )
    end_date: OptionalDate = Field(
        default=None,
        description=f"End date. {_DATE_RULES} Use 'Present' if the person still works there "
        "(for example 'Present', 'Current', 'Devam ediyor'). Null if not stated.",
    )
    bullet_points: TextList = Field(
        default_factory=list,
        description="Responsibilities and achievements listed for this position, one item "
        "per bullet or sentence, copied exactly as written in the original language. "
        "Do not shorten, merge, translate, rewrite or add anything. "
        "Empty list if the position has no description.",
    )

    @model_validator(mode="after")
    def _must_identify_itself(self) -> "WorkExperience":
        if not (self.company or self.job_title):
            raise ValueError("at least one of company or job_title is required")
        return self


class SkillCategory(CVModel):
    """A group of skills under a heading of the CV's skills section."""

    name: RequiredText = Field(
        ...,
        description="The group heading exactly as written, for example 'Languages & Data' or "
        "'ML, DL & AI'.",
    )
    skills: TextList = Field(
        default_factory=list,
        description="The skills listed under this heading, one per item, as written. "
        "Every one of them must also be in technical_skills.",
    )


class SkillSet(CVModel):
    """Skills the CV lists. Include only skills that appear in the CV."""

    technical_skills: TextList = Field(
        default_factory=list,
        description="Technical and professional skills: programming languages, frameworks, "
        "tools, software, platforms, methods and domain skills. One skill per item; split "
        "comma-separated lists into separate items; copy each skill as written. "
        "Empty list if none.",
    )
    soft_skills: TextList = Field(
        default_factory=list,
        description="Interpersonal and personal skills such as 'Teamwork' or 'Takım "
        "çalışması', only if the CV lists them as skills. One skill per item, as written. "
        "Empty list if none.",
    )
    categories: Annotated[list[SkillCategory], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list,
        description="Only if the CV's skills section is split under headings: one item per "
        "heading, in the order they appear, with the skills under it. Leave empty if the "
        "skills are one plain list. Do not put soft skills here. technical_skills must still "
        "list every skill once.",
    )

    user_attested: TextList = Field(
        default_factory=list,
        description="Never fill this in. It is set only by the person who owns the CV, for a "
        "skill they added themselves and confirmed. Leave it empty.",
    )

    user_attested_languages: TextList = Field(
        default_factory=list,
        description="Never fill this in. It is set only by the person who owns the CV, for a "
        "language they added themselves and confirmed. Leave it empty.",
    )

    @model_validator(mode="after")
    def _categories_only_hold_listed_skills(self) -> "SkillSet":
        """``technical_skills`` is the truth: a category never shows a skill that is not in it.

        So removing a skill from the list (a correction, an edit) takes it out of its group too,
        and a group left with no skills disappears. The same holds for ``user_attested``: a
        skill the person took out of the list is no longer confirmed, and each skill is
        confirmed once.
        """
        listed = {skill.casefold() for skill in self.technical_skills}
        seen: set[str] = set()
        attested: list[str] = []
        for skill in self.user_attested:
            key = skill.casefold()
            if key in listed and key not in seen:
                seen.add(key)
                attested.append(skill)
        self.user_attested = attested
        kept: list[SkillCategory] = []
        for category in self.categories:
            skills = [skill for skill in category.skills if skill.casefold() in listed]
            if skills:
                kept.append(category.model_copy(update={"skills": skills}))
        self.categories = kept
        return self


class Project(CVModel):
    """One project (personal, academic, open source, or professional side project)."""

    name: RequiredText = Field(
        ...,
        description="Project name exactly as written.",
    )
    description: OptionalText = Field(
        default=None,
        description="Short description exactly as written, if given as a sentence or "
        "paragraph. Null if not stated.",
    )
    technologies: TextList = Field(
        default_factory=list,
        description="Technologies, tools or languages the CV names for this project, one "
        "per item, as written. Empty list if none.",
    )
    url: OptionalText = Field(
        default=None,
        description="Project link exactly as written. Null if no URL is shown.",
    )
    role: OptionalText = Field(
        default=None,
        description="The candidate's role in the project exactly as written, for example "
        "'Data Engineer'. Null if not stated.",
    )
    organization_or_supervisor: OptionalText = Field(
        default=None,
        description="The organization, team, client or supervisor named for the project, "
        "exactly as written, for example 'Supervisor: Prof. X'. Null if not stated.",
    )
    start_date: OptionalDate = Field(
        default=None,
        description=f"Start date, or the only date given. {_DATE_RULES} Null if not stated.",
    )
    end_date: OptionalDate = Field(
        default=None,
        description=f"End date. {_DATE_RULES} Use 'Present' if the project is ongoing. "
        "Null if not stated or if only one date is given.",
    )
    bullet_points: TextList = Field(
        default_factory=list,
        description="Bullet points listed for this project, one item per bullet, exactly "
        "as written. Empty list if none.",
    )


class Certification(CVModel):
    """One certification, license or professional course."""

    name: RequiredText = Field(
        ...,
        description="Certification name exactly as written.",
    )
    issuer: OptionalText = Field(
        default=None,
        description="Issuing organization as written. Null if not stated.",
    )
    date: OptionalDate = Field(
        default=None,
        description=f"Date obtained. {_DATE_RULES} Null if not stated.",
    )


class Language(CVModel):
    """A spoken or written language the candidate lists."""

    name: RequiredText = Field(
        ...,
        description="Language name as written, for example 'English' or 'Türkçe'.",
    )
    proficiency: OptionalText = Field(
        default=None,
        description="Proficiency level exactly as written, for example 'Native', 'C1', "
        "'Intermediate'. Null if not stated.",
    )


class LeadershipRole(CVModel):
    """One role outside paid work: student club, society, committee, community project or
    volunteering."""

    organization: OptionalText = Field(
        default=None,
        description="The club, society, project or organization exactly as written. "
        "Null if not stated.",
    )
    role: OptionalText = Field(
        default=None,
        description="The role or title exactly as written, for example 'Member' or "
        "'Volunteer Mentor'. Null if not stated.",
    )
    start_date: OptionalDate = Field(
        default=None,
        description=f"Start date, or the only date given. {_DATE_RULES} Null if not stated.",
    )
    end_date: OptionalDate = Field(
        default=None,
        description=f"End date. {_DATE_RULES} Use 'Present' if it is ongoing (for example "
        "'Present', 'Halen'). Null if not stated or if only one date is given.",
    )
    bullet_points: TextList = Field(
        default_factory=list,
        description="Bullet points listed for this role, one item per bullet, exactly as "
        "written. Empty list if none.",
    )

    @model_validator(mode="after")
    def _must_identify_itself(self) -> "LeadershipRole":
        if not (self.organization or self.role):
            raise ValueError("at least one of organization or role is required")
        return self


class Reference(CVModel):
    """A person the CV names as a reference. Only a real person who is printed with a name:
    a line like 'References available on request' is not a reference."""

    name: RequiredText = Field(
        ...,
        description="The person's name exactly as written, with title if printed (for "
        "example 'Dr. Jane Doe').",
    )
    title: OptionalText = Field(
        default=None,
        description="The person's position or relation exactly as written. Null if not stated.",
    )
    organization: OptionalText = Field(
        default=None,
        description="The person's organization exactly as written. Null if not stated.",
    )
    email: OptionalText = Field(
        default=None,
        description="E-mail address exactly as printed. Null if not printed; never build one.",
    )
    phone: OptionalText = Field(
        default=None,
        description="Phone number exactly as printed. Null if not printed.",
    )


# --- the CV ---------------------------------------------------------------------------


class CV(CVModel):
    """A candidate's CV as structured data. Copy information exactly as written in the
    CV, in its original language. Never invent, guess or infer anything: use null (or an
    empty list) for whatever the CV does not state."""

    contact: ContactInfo = Field(
        default_factory=ContactInfo,
        description="Contact details from the CV header or contact section.",
    )
    summary: OptionalText = Field(
        default=None,
        description="Professional summary, profile or objective, in the words of the CV. If "
        "it is a list of bullets, one line per bullet separated by newline characters and "
        "without the bullet symbols; if it is a paragraph, the paragraph (its wrapped lines "
        "joined with single spaces). Null if the CV has none.",
    )
    education: Annotated[list[Education], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list,
        description="Education entries in the order they appear. Empty list if none.",
    )
    work_experience: Annotated[list[WorkExperience], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list,
        description="Work experience entries (jobs, internships) in the order they appear. "
        "Empty list if none.",
    )
    skills: SkillSet = Field(
        default_factory=SkillSet,
        description="Skills listed in the CV.",
    )
    projects: Annotated[list[Project], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list,
        description="Projects listed in the CV in the order they appear. Empty list if none.",
    )
    certifications: Annotated[list[Certification], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list,
        description="Certifications and licenses in the order they appear. Empty list if none.",
    )
    languages: Annotated[list[Language], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list,
        description="Spoken or written languages the candidate lists. Empty list if none.",
    )
    leadership_and_volunteering: Annotated[
        list[LeadershipRole], BeforeValidator(_none_to_empty_list)
    ] = Field(
        default_factory=list,
        description="Roles outside paid work (student clubs, societies, committees, community "
        "projects, volunteering) in the order they appear. Empty list if none.",
    )
    references: Annotated[list[Reference], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list,
        description="People named as references, in the order they appear. Empty list if the "
        "CV names none (a line like 'References available on request' is not a reference).",
    )

    @model_validator(mode="after")
    def _confirmed_languages_are_listed(self) -> "CV":
        """A language the person took out of the list is no longer confirmed; each once."""
        listed = {language.name.casefold() for language in self.languages}
        seen: set[str] = set()
        kept: list[str] = []
        for name in self.skills.user_attested_languages:
            key = name.casefold()
            if key in listed and key not in seen:
                seen.add(key)
                kept.append(name)
        if kept != self.skills.user_attested_languages:
            self.skills = self.skills.model_copy(update={"user_attested_languages": kept})
        return self

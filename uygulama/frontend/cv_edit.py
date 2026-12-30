"""The parsed CV as a form, and the form back as a CV. No Streamlit here, so it is testable alone.

The backend refuses a CV that does not have its exact shape (unknown keys, a text where a list
is expected, an entry with no name: HTTP 422). A person editing a form must not be able to
produce such a CV, so the form never edits the dictionary itself:

* ``draft_from_cv`` reads whatever the parse returned into a plain, fully shaped *draft*: every
  field is there, texts are texts, lists are lists. Unknown keys and wrong types are dropped.
* The page shows the draft and collects what the person typed, in the same shape.
* ``build_cv`` makes a new CV from that: always with every key of the schema, with the right
  type for each, and it refuses (with a message that names the entry) what the backend would
  refuse. A CV that does not pass is never saved.

The rules mirror ``app.schemas.cv`` by hand, because the web page never imports the API's code
(a test checks that the two agree: whatever ``build_cv`` accepts, the real schema accepts).
Nothing here is logged or written to disk.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal

FieldKind = Literal["text", "long", "lines", "date"]

MAX_TEXT_CHARS: Final = 2_000  # one field
MAX_LINE_CHARS: Final = 1_000  # one bullet or one list item
MAX_LINES: Final = 50  # bullets or items in one field
MAX_SKILLS: Final = 100  # in one skill list
MAX_SKILL_CHARS: Final = 100
MAX_ENTRIES: Final = 50  # per section

SKILL_COLUMN: Final = "Skill"
REMOVE: Final = "_remove"

# Some keys of the CV came with the schema v2 and may be missing from a CV that an older parse made
# (a position's subtitle, a project's role and dates, the leadership and references sections, the
# skill groups). The form edits all of them, but it only *writes* such a key back if the CV had it
# or the person filled it in: pressing Save on a CV that has not changed must stay "no changes".
# The draft remembers which keys were there under ``EXTRA`` (of an entry, of the whole draft).
EXTRA: Final = "_extra"
SKILL_GROUPS: Final = "categories"
ATTESTED: Final = "user_attested"  # a skill the person added and confirmed (S7-6)
ATTESTED_LANGUAGES: Final = "user_attested_languages"  # a language the person confirmed (S8-3)
SKILL_GROUPS_DRAFT: Final = "skill_groups"

PRESENT_WORDS: Final = frozenset(
    {"present", "current", "ongoing", "devam ediyor", "halen", "günümüz"}
)
_BULLET_PREFIX = re.compile(r"^\s*(?:[•·▪●◦‣–—]|[-*](?=\s))\s*")
_YEAR = re.compile(r"^(\d{4})$")
_YEAR_MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


@dataclass(frozen=True)
class FieldSpec:
    """One field of an entry: its key in the CV, its label and how it is typed.

    ``optional``: the key came with schema v2; it is written back only if the entry had it or the
    person filled it in (see ``EXTRA``).
    """

    key: str
    label: str
    kind: FieldKind = "text"
    optional: bool = False


@dataclass(frozen=True)
class SectionSpec:
    """A list of entries (education, jobs, ...) and what an entry needs to be valid.

    ``identify_with``: an entry must have at least one of these filled in (the backend refuses an
    entry that names nothing). ``optional``: the whole section came with schema v2; its key is
    written back only if the CV had it or the section has entries.
    """

    key: str
    title: str
    singular: str
    fields: tuple[FieldSpec, ...]
    identify_with: tuple[str, ...]
    optional: bool = False


CONTACT_FIELDS: Final = (
    FieldSpec("full_name", "Full name"),
    FieldSpec("email", "E-mail"),
    FieldSpec("phone", "Phone"),
    FieldSpec("location", "Location"),
    FieldSpec("linkedin_url", "LinkedIn URL"),
    FieldSpec("github_url", "GitHub URL"),
    FieldSpec("website_url", "Website URL"),
)
SKILL_LISTS: Final = (
    ("technical_skills", "Technical skills"),
    ("soft_skills", "Soft skills"),
)
SECTIONS: Final = (
    SectionSpec(
        "work_experience",
        "Work experience",
        "work experience entry",
        (
            FieldSpec("company", "Company"),
            FieldSpec("job_title", "Job title"),
            FieldSpec("subtitle", "Subtitle (team, topic, supervisor)", optional=True),
            FieldSpec("location", "Location"),
            FieldSpec("start_date", "Start date", "date"),
            FieldSpec("end_date", "End date", "date"),
            FieldSpec("bullet_points", "What you did (one point per line)", "lines"),
        ),
        ("company", "job_title"),
    ),
    SectionSpec(
        "education",
        "Education",
        "education entry",
        (
            FieldSpec("institution", "Institution"),
            FieldSpec("degree", "Degree"),
            FieldSpec("field_of_study", "Field of study"),
            FieldSpec("location", "Location"),
            FieldSpec("start_date", "Start date", "date"),
            FieldSpec("end_date", "End date", "date"),
            FieldSpec("gpa", "GPA"),
            FieldSpec("highlights", "Notes (one per line)", "lines"),
        ),
        ("institution", "degree", "field_of_study"),
    ),
    SectionSpec(
        "projects",
        "Projects",
        "project",
        (
            FieldSpec("name", "Name"),
            FieldSpec("role", "Your role", optional=True),
            FieldSpec("organization_or_supervisor", "Organization or supervisor", optional=True),
            FieldSpec("start_date", "Start date", "date", optional=True),
            FieldSpec("end_date", "End date", "date", optional=True),
            FieldSpec("url", "Link"),
            FieldSpec("description", "Description", "long"),
            FieldSpec("technologies", "Technologies (one per line)", "lines"),
            FieldSpec("bullet_points", "What you did (one point per line)", "lines"),
        ),
        ("name",),
    ),
    SectionSpec(
        "certifications",
        "Certifications",
        "certification",
        (
            FieldSpec("name", "Name"),
            FieldSpec("issuer", "Issuer"),
            FieldSpec("date", "Date", "date"),
        ),
        ("name",),
    ),
    SectionSpec(
        "languages",
        "Languages",
        "language",
        (FieldSpec("name", "Language"), FieldSpec("proficiency", "Level")),
        ("name",),
    ),
    SectionSpec(
        "leadership_and_volunteering",
        "Leadership and volunteering",
        "leadership or volunteering role",
        (
            FieldSpec("organization", "Organization"),
            FieldSpec("role", "Role"),
            FieldSpec("start_date", "Start date", "date"),
            FieldSpec("end_date", "End date", "date"),
            FieldSpec("bullet_points", "What you did (one point per line)", "lines"),
        ),
        ("organization", "role"),
        optional=True,
    ),
    SectionSpec(
        "references",
        "References",
        "reference",
        (
            FieldSpec("name", "Name"),
            FieldSpec("title", "Title"),
            FieldSpec("organization", "Organization"),
            FieldSpec("email", "E-mail"),
            FieldSpec("phone", "Phone"),
        ),
        ("name",),
        optional=True,
    ),
)

Draft = dict[str, Any]
Entry = dict[str, Any]


@dataclass(frozen=True)
class BuildResult:
    """A CV made from the form, or the reasons it could not be made."""

    cv: dict[str, Any] | None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# === the CV into a draft ==============================================================


def _text(value: object) -> str:
    """A text for a text box: ``None`` and anything that is not a text become empty."""
    return value if isinstance(value, str) else ""


def _lines(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _entry_from(source: object, spec: SectionSpec) -> Entry:
    data = _mapping(source)
    entry: Entry = {}
    for item in spec.fields:
        entry[item.key] = (
            _lines(data.get(item.key)) if item.kind == "lines" else _text(data.get(item.key))
        )
    entry[EXTRA] = [item.key for item in spec.fields if item.optional and item.key in data]
    return entry


def _group_from(source: object) -> Entry:
    data = _mapping(source)
    return {"name": _text(data.get("name")), "skills": _lines(data.get("skills"))}


def _presence(cv: Mapping[str, Any]) -> dict[str, Any]:
    """Which schema-v2 keys the CV had, and the skills it listed before the form changed them."""
    skills = _mapping(cv.get("skills"))
    return {
        "sections": [spec.key for spec in SECTIONS if spec.optional and spec.key in cv],
        "groups": SKILL_GROUPS in skills,
        "listed": _lines(skills.get("technical_skills")),
        "attested": _lines(skills.get(ATTESTED)),
        "attested_key": ATTESTED in skills,
        "attested_languages": _lines(skills.get(ATTESTED_LANGUAGES)),
        "attested_languages_key": ATTESTED_LANGUAGES in skills,
    }


def draft_from_cv(cv: Mapping[str, Any]) -> Draft:
    """Every field of the schema, as text or list of texts, whatever the parse returned."""
    contact = _mapping(cv.get("contact"))
    skills = _mapping(cv.get("skills"))
    groups = skills.get(SKILL_GROUPS)
    draft: Draft = {
        "contact": {item.key: _text(contact.get(item.key)) for item in CONTACT_FIELDS},
        "summary": _text(cv.get("summary")),
        "skills": {key: _lines(skills.get(key)) for key, _ in SKILL_LISTS},
        SKILL_GROUPS_DRAFT: [
            _group_from(group) for group in (groups if isinstance(groups, list) else [])
        ][:MAX_ENTRIES],
        EXTRA: _presence(cv),
    }
    for spec in SECTIONS:
        raw = cv.get(spec.key)
        entries = raw if isinstance(raw, list) else []
        draft[spec.key] = [_entry_from(entry, spec) for entry in entries[:MAX_ENTRIES]]
    return draft


def lines_to_text(lines: Sequence[str]) -> str:
    return "\n".join(lines)


def skill_rows(skills: Sequence[str]) -> list[dict[str, str]]:
    """The rows a skills table starts from."""
    return [{SKILL_COLUMN: skill} for skill in skills]


def headline(entry: Mapping[str, Any], spec: SectionSpec) -> str:
    """A short title for an entry: its first filled identifying field."""
    for key in spec.identify_with:
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:80]
    return "(no name yet)"


# === the form into a CV ===============================================================


def _one_line(value: str) -> str:
    return " ".join(value.split())


def _clean_text(value: object, kind: FieldKind) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip() if kind == "long" else _one_line(value)
    return cleaned or None


def _clean_lines(value: object) -> list[str]:
    if isinstance(value, str):
        raw: Iterable[object] = value.splitlines()
    elif isinstance(value, list):
        raw = value
    else:
        return []
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        text = _one_line(_BULLET_PREFIX.sub("", item))
        if text:
            cleaned.append(text)
    return cleaned


def skills_from_rows(rows: object) -> list[str]:
    """The skills in a table the person edited: rows (or a table with ``to_dict``), or plain texts.

    Blank rows and rows without a text are dropped; a skill written twice (in any case) is kept
    once, as first written.
    """
    records: Any = rows
    if hasattr(rows, "to_dict"):
        records = rows.to_dict("records")
    if not isinstance(records, list):
        return []
    skills: list[str] = []
    seen: set[str] = set()
    for record in records:
        value = record.get(SKILL_COLUMN) if isinstance(record, Mapping) else record
        if not isinstance(value, str):
            continue
        skill = _one_line(value)
        if skill and skill.casefold() not in seen:
            seen.add(skill.casefold())
            skills.append(skill)
    return skills


def date_problem(text: str) -> str | None:
    """Why a date will not be read as a date (``None``: it will). Never blocks anything."""
    value = text.strip()
    if _YEAR.match(value) or _YEAR_MONTH.match(value) or value.casefold() in PRESENT_WORDS:
        return None
    return (
        "the safest format is YYYY-MM (or YYYY, or Present); "
        "another format may not be read as a date"
    )


def _date_key(text: str | None) -> tuple[int, int] | None:
    if text is None:
        return None
    if match := _YEAR.match(text):
        return int(match.group(1)), 0
    if match := _YEAR_MONTH.match(text):
        return int(match.group(1)), int(match.group(2))
    return None


def _is_blank(entry: Mapping[str, Any], spec: SectionSpec) -> bool:
    for item in spec.fields:
        value = entry.get(item.key)
        if item.kind == "lines":
            if _clean_lines(value):
                return False
        elif _clean_text(value, item.kind) is not None:
            return False
    return True


def _build_entry(
    entry: Mapping[str, Any], spec: SectionSpec, label: str, errors: list[str], warnings: list[str]
) -> Entry:
    built: Entry = {}
    for item in spec.fields:
        where = f"{label}, {item.label.split(' (')[0].lower()}"
        if item.kind == "lines":
            lines = _clean_lines(entry.get(item.key))
            if len(lines) > MAX_LINES:
                errors.append(f"{where}: at most {MAX_LINES} lines.")
            if any(len(line) > MAX_LINE_CHARS for line in lines):
                errors.append(f"{where}: a line is longer than {MAX_LINE_CHARS:,} characters.")
            built[item.key] = lines
            continue
        text = _clean_text(entry.get(item.key), item.kind)
        if text is not None and len(text) > MAX_TEXT_CHARS:
            errors.append(f"{where}: longer than {MAX_TEXT_CHARS:,} characters.")
        if text is not None and item.kind == "date" and (problem := date_problem(text)):
            warnings.append(f"{where} ({text}): {problem}.")
        built[item.key] = text
    if not any(built.get(key) for key in spec.identify_with):
        names = " or ".join(
            next(item.label for item in spec.fields if item.key == key).lower()
            for key in spec.identify_with
        )
        errors.append(f"{label}: fill in the {names}, or remove the entry.")
    start, end = _date_key(built.get("start_date")), _date_key(built.get("end_date"))
    if start is not None and end is not None and start > end:
        warnings.append(f"{label}: it starts after it ends.")
    present = _present_keys(entry.get(EXTRA))
    for item in spec.fields:
        if item.optional and built.get(item.key) is None and item.key not in present:
            del built[item.key]  # a key the CV never had stays out until the person fills it in
    return built


def _present_keys(value: object) -> set[str]:
    """The optional keys an entry (or a section) had, from the draft's memory of it."""
    if not isinstance(value, list):
        return set()
    return {item for item in value if isinstance(item, str)}


def _build_section(
    spec: SectionSpec, entries: object, errors: list[str], warnings: list[str]
) -> list[Entry]:
    if not isinstance(entries, list):
        return []
    built: list[Entry] = []
    for position, entry in enumerate(entries, start=1):
        if not isinstance(entry, Mapping) or entry.get(REMOVE) or _is_blank(entry, spec):
            continue
        label = f"{spec.singular.capitalize()} {position}"
        built.append(_build_entry(entry, spec, label, errors, warnings))
    if len(built) > MAX_ENTRIES:
        errors.append(f"{spec.title}: at most {MAX_ENTRIES} entries.")
    return built


def build_cv(draft: Mapping[str, Any]) -> BuildResult:
    """A CV with the exact shape of the schema, from what the person typed.

    ``draft`` has the shape ``draft_from_cv`` makes; an entry may also say ``_remove: True``.
    Whatever is missing or of the wrong type in ``draft`` counts as empty: the result always has
    every key. If a rule is broken the result has ``errors`` and no CV.
    """
    errors: list[str] = []
    warnings: list[str] = []

    contact_in = _mapping(draft.get("contact"))
    contact: dict[str, str | None] = {}
    for item in CONTACT_FIELDS:
        text = _clean_text(contact_in.get(item.key), "text")
        if text is not None and len(text) > MAX_TEXT_CHARS:
            errors.append(
                f"Contact, {item.label.lower()}: longer than {MAX_TEXT_CHARS:,} characters."
            )
        contact[item.key] = text

    summary = _build_summary(draft.get("summary"), errors)

    skills_in = _mapping(draft.get("skills"))
    skills: dict[str, Any] = {}
    for key, _title in SKILL_LISTS:
        skills[key] = skills_from_rows(skills_in.get(key))
    _check_skill_lists(skills, errors)
    presence = _mapping(draft.get(EXTRA))

    cv: dict[str, Any] = {"contact": contact, "summary": summary}
    for spec in SECTIONS:
        cv[spec.key] = _build_section(spec, draft.get(spec.key), errors, warnings)

    groups = _build_groups(
        draft.get(SKILL_GROUPS_DRAFT), skills, _lines(presence.get("listed")), errors, warnings
    )
    if groups or presence.get("groups") is True:
        skills[SKILL_GROUPS] = groups
    attested = confirmed_still_listed(_lines(presence.get("attested")), skills["technical_skills"])
    if attested or presence.get("attested_key") is True:
        skills[ATTESTED] = attested
    _check_skill_lists(skills, errors)  # skills a group added may have made the list too long
    cv["skills"] = skills
    spoken = confirmed_still_listed(
        _lines(presence.get("attested_languages")),
        [str(item.get("name", "")) for item in cv["languages"] if isinstance(item, dict)],
    )
    if spoken or presence.get("attested_languages_key") is True:
        skills[ATTESTED_LANGUAGES] = spoken

    ordered = {
        key: cv[key]
        for key in (
            "contact",
            "summary",
            "education",
            "work_experience",
            "skills",
            "projects",
            "certifications",
            "languages",
        )
    }
    had = _present_keys(presence.get("sections"))
    for spec in SECTIONS:
        if spec.optional and (cv[spec.key] or spec.key in had):
            ordered[spec.key] = cv[spec.key]
    if errors:
        return BuildResult(None, errors, warnings)
    return BuildResult(ordered, [], warnings)


def confirmed_still_listed(confirmed: Sequence[str], listed: Sequence[str]) -> list[str]:
    """The skills the person confirmed that are still in the technical list (each once).

    The form never confirms a skill: it only keeps a confirmation until the person takes the
    skill out of the list.
    """
    present = {skill.casefold() for skill in listed}
    kept: list[str] = []
    for skill in confirmed:
        key = skill.casefold()
        if key in present and key not in {item.casefold() for item in kept}:
            kept.append(skill)
    return kept


def _check_skill_lists(skills: Mapping[str, Any], errors: list[str]) -> None:
    for key, title in SKILL_LISTS:
        problems = []
        if len(skills[key]) > MAX_SKILLS:
            problems.append(f"{title}: at most {MAX_SKILLS} skills.")
        if any(len(item) > MAX_SKILL_CHARS for item in skills[key]):
            problems.append(f"{title}: a skill is longer than {MAX_SKILL_CHARS} characters.")
        errors.extend(problem for problem in problems if problem not in errors)


def _build_summary(value: object, errors: list[str]) -> str | None:
    """The summary: one point per line (a bulleted summary) or one paragraph.

    Blank lines and bullet symbols go; each line is one point. The line limits apply to a summary
    of several lines only: a single paragraph is only limited in its total length.
    """
    lines = _clean_lines(value)
    if len(lines) > 1:
        if len(lines) > MAX_LINES:
            errors.append(f"Summary: at most {MAX_LINES} lines.")
        if any(len(line) > MAX_LINE_CHARS for line in lines):
            errors.append(f"Summary: a line is longer than {MAX_LINE_CHARS:,} characters.")
    text = "\n".join(lines) or None
    if text is not None and len(text) > MAX_TEXT_CHARS:
        errors.append(f"Summary: longer than {MAX_TEXT_CHARS:,} characters.")
    return text


def _build_groups(
    groups: object,
    skills: dict[str, Any],
    listed_before: Sequence[str],
    errors: list[str],
    warnings: list[str],
) -> list[dict[str, Any]]:
    """The skill groups the person typed, as the schema wants them.

    The technical skills list is the truth: a skill the person took out of it leaves its group.
    A skill typed into a group that was never in the list is new, so it is added to the list
    (and the person is told). Groups with no skills are left out, as the schema does.
    """
    if not isinstance(groups, list):
        return []
    listed = {skill.casefold() for skill in skills["technical_skills"]}
    before = {skill.casefold() for skill in listed_before}
    built: list[dict[str, Any]] = []
    for position, group in enumerate(groups, start=1):
        if not isinstance(group, Mapping) or group.get(REMOVE):
            continue
        name = _clean_text(group.get("name"), "text")
        typed = skills_from_rows(_clean_lines(group.get("skills")))
        if name is None and not typed:
            continue
        label = f"Skill group {position}"
        if name is None:
            errors.append(f"{label}: fill in the name, or remove the group.")
            continue
        if len(name) > MAX_TEXT_CHARS:
            errors.append(f"{label}: the name is longer than {MAX_TEXT_CHARS:,} characters.")
        if len(typed) > MAX_SKILLS:
            errors.append(f"{label}: at most {MAX_SKILLS} skills.")
        kept: list[str] = []
        added: list[str] = []
        for skill in typed:
            if skill.casefold() in listed:
                kept.append(skill)
            elif skill.casefold() not in before:
                skills["technical_skills"].append(skill)
                listed.add(skill.casefold())
                kept.append(skill)
                added.append(skill)
        if added:
            warnings.append(
                f"{label} ({name}): {', '.join(added)} added to your technical skills, "
                "because they were not listed there."
            )
        if kept:
            built.append({"name": name, "skills": kept})
        else:
            warnings.append(f"{label} ({name}): no skills left in it, so it was left out.")
    return built


def changed_sections(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """The names of the sections that differ between two CVs, for a short confirmation."""
    titles = {
        "contact": "Contact",
        "summary": "Summary",
        "skills": "Skills",
        **{spec.key: spec.title for spec in SECTIONS},
    }
    return [title for key, title in titles.items() if before.get(key) != after.get(key)]

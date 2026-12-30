"""A reference reader of CV text: what any ATS or LLM parser must be able to recover.

The round trip proves that the PDF we make can be read back. The reader here plays the part of
the parser: it gets **only the text** that the PDF extractor (S1-1) found, line by line, and has to
rebuild the CV from it: no fonts, no positions, no tags. If the template drops, hides, reorders or
scrambles something, or writes it in a way that cannot be told apart in plain text, this reader
cannot recover it and the round trip fails.

It is written against the documented Harvard format, not against the renderer's code, and it is
deliberately *strict*: when a line cannot be placed, it raises ``UnreadableText`` instead of
guessing. Its limits (what plain text cannot express) are listed at the end of the module.
"""

import re
from typing import Any

BULLET = "\u2022 "
EN_DASH = "\u2013"

# The standard section names an ATS looks for, in both languages (as the PDF prints them).
SECTIONS = {
    "SUMMARY": "summary", "ÖZET": "summary",
    "EDUCATION": "education", "EĞİTİM": "education",
    "PROFESSIONAL EXPERIENCE": "experience", "DENEYİM": "experience",
    "PROJECTS": "projects", "PROJELER": "projects",
    "SKILLS": "skills", "BECERİLER": "skills",
    "CERTIFICATIONS": "certifications", "SERTİFİKALAR": "certifications",
    "LANGUAGES": "languages", "DİLLER": "languages",
}  # fmt: skip
DOCUMENT_TITLES = {"Curriculum Vitae", "Özgeçmiş"}
TECHNICAL_LABELS = ("Technical skills:", "Teknik beceriler:")
SOFT_LABELS = ("Soft skills:", "Kişisel beceriler:")
GPA_LABELS = ("GPA:", "Not ortalaması:")
TECHNOLOGY_LABELS = ("Technologies:", "Teknolojiler:")

_WORD = r"[A-Za-zÇĞİÖŞÜçğıöşü]{3,9}\.?"
_DATE = rf"(?:{_WORD} )?\d{{4}}"
_END = rf"(?:{_DATE}|Present|Devam ediyor)"
DATES = re.compile(rf"^(?:(?P<start>{_DATE}) {EN_DASH}(?: (?P<end>{_END}))?|(?P<only>{_END}))$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE = re.compile(r"^\+?[\d][\d\s().-]{5,}$")
URL = re.compile(r"^(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?$")


class UnreadableText(ValueError):
    """The text cannot be turned into a CV without guessing."""


def _clean(text: str) -> list[str]:
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def read_cv_text(text: str) -> dict[str, Any]:
    """The CV (as data for the CV schema) that ``text`` contains.

    Raises:
        UnreadableText: The text does not follow the format, however it is broken.
    """
    try:
        return _read(text)
    except (IndexError, KeyError, ValueError, AttributeError) as error:
        if isinstance(error, UnreadableText):
            raise
        raise UnreadableText(
            f"the lines do not fit the format ({type(error).__name__}: {error})"
        ) from error


def _read(text: str) -> dict[str, Any]:
    lines = _clean(text)
    if not lines:
        raise UnreadableText("there is no text")
    first = next((i for i, line in enumerate(lines) if line in SECTIONS), len(lines))
    sections: dict[str, list[str]] = {}
    key = ""
    for line in lines[first:]:
        if line in SECTIONS:
            key = SECTIONS[line]
            if key in sections:
                raise UnreadableText(f"the section {line!r} appears twice")
            sections[key] = []
        else:
            sections[key].append(line)

    width = max(len(line) for line in lines)
    cv: dict[str, Any] = {"contact": _contact(lines[:first])}
    if "summary" in sections:
        cv["summary"] = " ".join(sections["summary"])
    if "education" in sections:
        cv["education"] = [_education(e) for e in _entries(sections["education"], width, "plain")]
    if "experience" in sections:
        cv["work_experience"] = [_work(e) for e in _entries(sections["experience"], width, "plain")]
    if "projects" in sections:
        cv["projects"] = [_project(e) for e in _entries(sections["projects"], width, "project")]
    if "skills" in sections:
        cv["skills"] = _skills(sections["skills"], width)
    if "certifications" in sections:
        cv["certifications"] = [_certificate(x) for x in _items(sections["certifications"], width)]
    if "languages" in sections:
        cv["languages"] = [_language(x) for x in _items(sections["languages"], width)]
    return cv


# --- the header ------------------------------------------------------------------------------


def _contact(header: list[str]) -> dict[str, Any]:
    if not header:
        raise UnreadableText("the document has no name line")
    contact: dict[str, Any] = {}
    if header[0] not in DOCUMENT_TITLES:
        contact["full_name"] = header[0]
    for item in " ".join(header[1:]).split(" | ") if len(header) > 1 else []:
        if EMAIL.match(item):
            contact["email"] = item
        elif PHONE.match(item):
            contact["phone"] = item
        elif URL.match(item):
            host = item.lower()
            field = (
                "linkedin_url"
                if "linkedin" in host
                else "github_url" if "github" in host else "website_url"
            )
            contact[field] = item
        else:
            contact["location"] = item
    return contact


# --- lines that belong together --------------------------------------------------------------


def _is_meta(line: str | None) -> bool:
    """A details line: it has a date range or a GPA between ``|`` marks."""
    if not line or " | " not in line and not DATES.match(line):
        return False
    return any(DATES.match(part) or part.startswith(GPA_LABELS) for part in line.split(" | "))


def _starts_entry(line: str, following: str | None) -> bool:
    return line.startswith(BULLET) or line.startswith(TECHNOLOGY_LABELS) or _is_meta(following)


MIN_WRAPPED_CHARS = 70  # a page holds about 110 characters per line: a shorter line did not wrap


def _logical(lines: list[str], width: int) -> list[str]:
    """Join the lines that the page width broke apart (a long line followed by its rest)."""
    merged: list[str] = []
    previous_length = 0
    for index, line in enumerate(lines):
        following = lines[index + 1] if index + 1 < len(lines) else None
        wrapped = (
            bool(merged)
            and previous_length >= max(width - 14, MIN_WRAPPED_CHARS)
            and not _starts_entry(line, following)
        )
        if wrapped and not (URL.match(line) and " " not in line and not line[0].islower()):
            merged[-1] += " " + line
        else:
            merged.append(line)
        previous_length = len(line)
    return merged


def _entries(lines: list[str], width: int, kind: str) -> list[dict[str, Any]]:
    """Split a section into entries: a heading, details lines, a text and bullet points."""
    entries: list[dict[str, Any]] = []
    logical = _logical(lines, width)
    for index, line in enumerate(logical):
        following = logical[index + 1] if index + 1 < len(logical) else None
        current = entries[-1] if entries else None
        if line.startswith(BULLET):
            if current is None:
                raise UnreadableText("a bullet point comes before any heading")
            current["bullets"].append(line[len(BULLET) :])
        elif (
            current is not None
            and not current["bullets"]
            and _continues(current, line, following, kind)
        ):
            current["lines"].append(line)
        else:
            entries.append({"heading": line, "lines": [], "bullets": []})
    return entries


def _is_link(line: str | None) -> bool:
    return bool(line and URL.match(line) and " " not in line)


def _continues(entry: dict[str, Any], line: str, following: str | None, kind: str) -> bool:
    """Is ``line`` a details line of ``entry`` (and not the heading of the next entry)?"""
    if kind == "project":
        if line.startswith(TECHNOLOGY_LABELS) or _is_link(line):
            return True
        heading_of_next = following is not None and (
            following.startswith(TECHNOLOGY_LABELS) or _is_link(following)
        )
        return not heading_of_next
    if _is_meta(line) or following is None or following.startswith(BULLET):
        return not entry["lines"]
    return False


# --- the entries ---------------------------------------------------------------------------


def _split_heading(heading: str) -> tuple[str, str | None]:
    """``Name | Place`` (a comma belongs to the name or to the place, never between them)."""
    name, separator, place = heading.partition(" | ")
    return (name, place) if separator else (heading, None)


def _dates(part: str) -> dict[str, str]:
    match = DATES.match(part)
    if match is None:
        raise UnreadableText(f"not a date: {part!r}")
    if match.group("only"):
        return {"end_date": match.group("only")}
    dates = {"start_date": match.group("start")}
    if match.group("end"):
        dates["end_date"] = match.group("end")
    return dates


def _meta(entry: dict[str, Any]) -> tuple[str | None, dict[str, str], str | None]:
    """The text, the dates and the GPA of the details line of an entry."""
    text, dates, gpa = None, {}, None
    for line in entry["lines"][:1]:
        for part in line.split(" | "):
            if DATES.match(part):
                dates = _dates(part)
            elif part.startswith(GPA_LABELS):
                gpa = part.split(": ", 1)[1]
            elif text is None:
                text = part
            else:
                raise UnreadableText(f"a details line has two texts: {line!r}")
    return text, dates, gpa


def _education(entry: dict[str, Any]) -> dict[str, Any]:
    institution, location = _split_heading(entry["heading"])
    text, dates, gpa = _meta(entry)
    data: dict[str, Any] = {"institution": institution, **dates}
    if location:
        data["location"] = location
    if text:
        degree, _, field = text.partition(", ")
        data["degree"] = degree
        if field:
            data["field_of_study"] = field
    if gpa:
        data["gpa"] = gpa
    if entry["bullets"]:
        data["highlights"] = entry["bullets"]
    return data


def _work(entry: dict[str, Any]) -> dict[str, Any]:
    company, location = _split_heading(entry["heading"])
    title, dates, _ = _meta(entry)
    data: dict[str, Any] = {"company": company, **dates}
    if location:
        data["location"] = location
    if title:
        data["job_title"] = title
    if entry["bullets"]:
        data["bullet_points"] = entry["bullets"]
    return data


def _project(entry: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = {"name": entry["heading"]}
    for line in entry["lines"]:
        if line.startswith(TECHNOLOGY_LABELS):
            data["technologies"] = _split_list(line.split(": ", 1)[1])
        elif URL.match(line) and " " not in line:
            data["url"] = line
        elif "description" in data:
            raise UnreadableText(f"a project has two texts: {line!r}")
        else:
            data["description"] = line
    if entry["bullets"]:
        data["bullet_points"] = entry["bullets"]
    return data


# --- lists -----------------------------------------------------------------------------------


def _items(lines: list[str], width: int) -> list[str]:
    items = _logical(lines, width)
    if not all(item.startswith(BULLET) for item in items):
        raise UnreadableText("a list line is not a bullet point")
    return [item[len(BULLET) :] for item in items]


def _split_list(text: str) -> list[str]:
    """``a, b, c``; or ``a; b; c`` when an item itself contains a comma."""
    return text.split("; ") if "; " in text else text.split(", ")


def _skills(lines: list[str], width: int) -> dict[str, list[str]]:
    skills: dict[str, list[str]] = {}
    for item in _items(lines, width):
        for labels, key in ((TECHNICAL_LABELS, "technical_skills"), (SOFT_LABELS, "soft_skills")):
            if item.startswith(labels):
                skills[key] = _split_list(item.split(": ", 1)[1])
                break
        else:
            raise UnreadableText(f"a skills line has no label: {item!r}")
    return skills


def _certificate(text: str) -> dict[str, str]:
    parts = text.split(" | ")
    data: dict[str, str] = {}
    if len(parts) > 1 and DATES.match(parts[-1]):
        data["date"] = parts.pop()
    data["name"] = parts[0]
    if len(parts) > 1:
        data["issuer"] = parts[1]
    return data


def _language(text: str) -> dict[str, str]:
    match = re.match(r"^(.*?) \((.*)\)$", text)
    return {"name": match.group(1), "proficiency": match.group(2)} if match else {"name": text}


# Limits (what plain text cannot say, and what the test data therefore avoids): a company without a
# title and dates, directly followed by another heading, cannot be told from a details line; two
# projects without technologies, links or bullet points run together; a " | " inside a name.

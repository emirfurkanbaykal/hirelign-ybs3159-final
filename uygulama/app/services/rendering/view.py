"""The CV as the template reads it: ready-made strings, in the order of the CV.

All the text decisions (which parts exist, how they are joined, how dates look) are made here, so
the template stays a plain walk over this structure and cannot reorder or drop anything. Nothing
is invented, translated or shortened: every string comes from the CV or from a fixed label.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.core.phrasing import Language
from app.schemas.cv import CV
from app.services.rendering.formatting import date_range, format_date, safe_href
from app.services.rendering.labels import LABELS, Labels

MAX_UNBROKEN_CHARS = 80
FIELD_SEPARATOR = " | "
_BULLET_SYMBOLS = re.compile(r"\s*[\u2022\u00b7\u25aa\u25cf\u25e6\u2023]\s*")


@dataclass(frozen=True, slots=True)
class Link:
    """A piece of text that may be a link (``href`` is ``None`` for plain text).

    ``unbroken`` keeps a short item (an address, a phone number) on one line: a line that breaks
    inside ``https://github.com/`` hands a text reader half an address.
    """

    text: str
    href: str | None = None
    unbroken: bool = False


@dataclass(frozen=True, slots=True)
class Entry:
    """One position, school or project: a heading, a line of details, a text, bullet points.

    ``note`` is a line under the details (a position's subtitle), ``technologies`` the line of a
    project's tools.
    """

    heading: str
    subtitle: str | None = None
    detail: str | None = None
    note: str | None = None
    technologies: str | None = None
    link: Link | None = None
    description: str | None = None
    bullets: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Section:
    """A heading with entries and/or a plain list."""

    title: str
    entries: tuple[Entry, ...] = ()
    lines: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ResumeView:
    """Everything the template needs."""

    lang: Language
    title: str
    labels: Labels
    contact: tuple[Link, ...]
    summary: str | None
    summary_points: tuple[str, ...]
    sections: tuple[Section, ...]


def _join(parts: Iterable[str | None], separator: str) -> str:
    return separator.join(part.strip() for part in parts if part and part.strip())


def _list(items: Iterable[str]) -> str:
    """``a, b, c``; ``a; b; c`` when an item has a comma in it, so that no item falls apart."""
    values = list(items)
    return ("; " if any("," in value for value in values) else ", ").join(values)


def _entry(heading: str, subtitle: str | None, **rest: Any) -> Entry:
    """An entry that never has an empty heading: without one, the subtitle becomes the heading."""
    if not heading and subtitle:
        return Entry(heading=subtitle, **rest)
    return Entry(heading=heading, subtitle=subtitle, **rest)


def summary_points(summary: str | None) -> tuple[str, ...]:
    """The points of a summary: one per line, and one per bullet symbol inside a line.

    A summary of one point is a paragraph (the template prints it as text); of several, a real
    list. Nothing is rewritten: only the line breaks and the bullet symbols are taken out.
    """
    points: list[str] = []
    for line in (summary or "").splitlines():
        points.extend(part.strip() for part in _BULLET_SYMBOLS.split(line) if part.strip())
    return tuple(points)


def _contact(cv: CV) -> tuple[Link, ...]:
    contact = cv.contact
    links: list[Link] = []
    if contact.email:
        links.append(Link(contact.email, safe_href(contact.email, email=True)))
    if contact.phone:
        links.append(Link(contact.phone))
    if contact.location:
        links.append(Link(contact.location))
    for url in (contact.linkedin_url, contact.github_url, contact.website_url):
        if url:
            links.append(Link(url, safe_href(url)))
    return tuple(
        Link(link.text, link.href, unbroken=len(link.text) <= MAX_UNBROKEN_CHARS) for link in links
    )


def _skill_lines(cv: CV, labels: Labels) -> tuple[str, ...]:
    """The skills: by group when the CV has groups (what no group holds comes last), else flat."""
    skills = cv.skills
    lines: list[str] = []
    if skills.categories:
        grouped = {skill.casefold() for group in skills.categories for skill in group.skills}
        lines.extend(f"{group.name}: {_list(group.skills)}" for group in skills.categories)
        rest = [skill for skill in skills.technical_skills if skill.casefold() not in grouped]
        if rest:
            lines.append(f"{labels.other_skills}: {_list(rest)}")
    elif skills.technical_skills:
        lines.append(f"{labels.technical}: {_list(skills.technical_skills)}")
    if skills.soft_skills:
        lines.append(f"{labels.soft}: {_list(skills.soft_skills)}")
    return tuple(lines)


def build_view(cv: CV, language: Language, *, include_references: bool = True) -> ResumeView:
    """The view of ``cv``: Harvard order (education first), empty sections left out.

    ``include_references=False`` leaves the references out; they are never changed otherwise.
    """
    labels = LABELS[language]
    sections: list[Section] = []

    education = tuple(
        _entry(
            _join([item.institution, item.location], FIELD_SEPARATOR),
            _join([item.degree, item.field_of_study], ", ") or None,
            detail=_join(
                [
                    date_range(item.start_date, item.end_date, language),
                    f"{labels.gpa}: {item.gpa}" if item.gpa else None,
                ],
                " | ",
            )
            or None,
            bullets=tuple(item.highlights),
        )
        for item in cv.education
    )
    if education:
        sections.append(Section(labels.education, education))

    experience = tuple(
        _entry(
            _join([item.company, item.location], FIELD_SEPARATOR),
            item.job_title,
            detail=date_range(item.start_date, item.end_date, language),
            note=item.subtitle,
            bullets=tuple(item.bullet_points),
        )
        for item in cv.work_experience
    )
    if experience:
        sections.append(Section(labels.experience, experience))

    projects = tuple(
        Entry(
            heading=item.name,
            subtitle=_join([item.role, item.organization_or_supervisor], ", ") or None,
            detail=date_range(item.start_date, item.end_date, language, single=True),
            technologies=(
                f"{labels.technologies}: {_list(item.technologies)}" if item.technologies else None
            ),
            link=Link(item.url, safe_href(item.url)) if item.url else None,
            description=item.description,
            bullets=tuple(item.bullet_points),
        )
        for item in cv.projects
    )
    if projects:
        sections.append(Section(labels.projects, projects))

    leadership = tuple(
        _entry(
            item.organization or "",
            item.role,
            detail=date_range(item.start_date, item.end_date, language, single=True),
            bullets=tuple(item.bullet_points),
        )
        for item in cv.leadership_and_volunteering
    )
    if leadership:
        sections.append(Section(labels.leadership, leadership))

    skill_lines = _skill_lines(cv, labels)
    if skill_lines:
        sections.append(Section(labels.skills, lines=skill_lines))

    certificates = tuple(
        _join([item.name, item.issuer, format_date(item.date, language)], FIELD_SEPARATOR)
        for item in cv.certifications
    )
    if certificates:
        sections.append(Section(labels.certifications, lines=certificates))

    spoken = tuple(
        f"{item.name} ({item.proficiency})" if item.proficiency else item.name
        for item in cv.languages
    )
    if spoken:
        sections.append(Section(labels.languages, lines=spoken))

    if include_references and cv.references:
        sections.append(
            Section(
                labels.references,
                tuple(
                    Entry(
                        heading=item.name,
                        subtitle=_join([item.title, item.organization], ", ") or None,
                        detail=_join([item.email, item.phone], FIELD_SEPARATOR) or None,
                    )
                    for item in cv.references
                ),
            )
        )

    points = summary_points(cv.summary)
    return ResumeView(
        lang=language,
        title=cv.contact.full_name or labels.document,
        labels=labels,
        contact=_contact(cv),
        summary=points[0] if len(points) == 1 else None,
        summary_points=points if len(points) > 1 else (),
        sections=tuple(sections),
    )

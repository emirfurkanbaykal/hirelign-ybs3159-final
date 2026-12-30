"""The brief of a letter: the company, the job title, the strongest skills, the forbidden ones."""

import re
from collections.abc import Iterable, Sequence

from app.core.optimization import FabricatedItem
from app.core.phrasing import Language
from app.schemas.cover_letter import ForbiddenSkill, LetterBrief
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.scoring import ScoringResult
from app.services.hallucination.text import original_text, without_attested
from app.services.optimization.guards import forbidden_terms
from app.services.skills import SkillDictionary
from app.services.skills.evidence import surface_forms
from app.services.skills.matching import ascii_fold, contains_term, skill_key

MAX_STRONGEST_SKILLS = 5
MAX_COMPANY_CHARS = 80
_MIN_CAPITALIZED_CHARS = 4  # shorter words ("ve", "of", "and") stay as they are in a probe

# What people type when they have no company name to give.
_NO_COMPANY = re.compile(
    r"^\W*(n/?a|none|null|unknown|unspecified|not\s+(given|provided|known)|"
    r"belirtilmemiş|bilinmiyor|yok|bilinmeyen|şirket(\s+adı)?|company(\s+name)?)\W*$",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(r"[\[\]{}<>]")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def normalize_company(name: str | None) -> str | None:
    """The company name as the letter may use it, or ``None`` if there is no usable name.

    Blank input, "N/A", "unknown", a placeholder in brackets, or something too long to be a name
    all mean "no company": the letter then says "your organization".
    """
    if name is None:
        return None
    cleaned = " ".join(_CONTROL.sub(" ", name).split()).strip(" \"'`")
    if not any(char.isalnum() for char in cleaned) or len(cleaned) > MAX_COMPANY_CHARS:
        return None  # nothing there, or only punctuation, or too long to be a name
    if _NO_COMPANY.match(cleaned) or _PLACEHOLDER.search(cleaned):
        return None
    return cleaned


def strongest_skills(
    job: JobPosting,
    scoring: ScoringResult,
    limit: int = MAX_STRONGEST_SKILLS,
    unshown: Iterable[str] = (),
) -> list[str]:
    """The skills of the posting that the CV has, mandatory ones first, in the posting's words.

    ``unshown`` are skills the CV lists but does not show (the ones the person confirmed, S7-6):
    a letter does not build on them.
    """
    lacking = {
        skill_key(skill) or ascii_fold(skill)
        for skill in (*scoring.missing_critical_skills, *scoring.improvable_points, *unshown)
    }
    ordered = dict.fromkeys([*job.mandatory_skills, *job.preferred_skills])
    return [skill for skill in ordered if (skill_key(skill) or ascii_fold(skill)) not in lacking][
        :limit
    ]


def build_brief(
    truth: CV,
    job: JobPosting,
    scoring: ScoringResult,
    company_name: str | None,
    language: Language,
    dictionary: SkillDictionary,
    limit: int = MAX_STRONGEST_SKILLS,
) -> LetterBrief:
    """The brief for the model: what the letter may use, and what it must not mention.

    ``truth`` is the CV the letter is checked against: a requirement that its own text already
    names is not "lacking" (the scoring step reads the skill lists only).
    """
    forbidden = forbidden_terms(truth, scoring, dictionary)
    return LetterBrief(
        language=language,
        company_name=normalize_company(company_name),
        job_title=" ".join(job.job_title.split()) if job.job_title else None,
        strongest_skills=strongest_skills(
            job,
            scoring,
            limit,
            unshown=[item.requirement for item in forbidden if item.kind == "attested"],
        ),
        forbidden_terms=[
            ForbiddenSkill(requirement=item.requirement, forms=list(item.forms))
            for item in forbidden
        ],
    )


def is_written_in(skill: str, cv: CV, dictionary: SkillDictionary) -> bool:
    """``True`` if the CV's own words (not its confirmed skills) name ``skill``, in any form."""
    shown = without_attested(cv)
    text = original_text(shown)
    if any(contains_term(text, form) for form in surface_forms(skill, dictionary)):
        return True
    entry = dictionary.lookup(skill)
    if entry is None:
        return False
    listed = (*shown.skills.technical_skills, *shown.skills.soft_skills)
    known = (dictionary.lookup(item) for item in listed)  # "problem-solving", "problem solving"
    return any(item is not None and item.canonical == entry.canonical for item in known)


def own_wording(requirement: str, cv: CV) -> str | None:
    """The most specific listed skill of the CV that ``requirement`` names, as the CV writes it.

    ``Advanced SQL Reporting`` gives ``SQL``. A confirmed skill is never offered: the CV does not
    show it.
    """
    skills = without_attested(cv).skills
    named = [
        skill
        for skill in (*skills.technical_skills, *skills.soft_skills)
        if contains_term(requirement, skill)
    ]
    return max(named, key=len, default=None)


def probe_sentence(skill: str) -> str:
    """A sentence that names ``skill`` the strictest way: capitalized, inside the sentence.

    The validator sees an unknown name by its capital letter. Written like this, a skill in plain
    lowercase that the CV never mentions is found too, whichever way the letter writes it later.
    """
    words = [
        word[:1].upper() + word[1:] if len(word) >= _MIN_CAPITALIZED_CHARS else word
        for word in skill.split()
    ]
    return f"experience with {' '.join(words)}"


def target_hints(fabricated: Sequence[FabricatedItem], brief: LetterBrief) -> list[str]:
    """Feedback for words that were blocked because only part of the target was written.

    The bare message ("not in the CV, remove it") contradicts the rule to name the job title and
    the company; this says how to satisfy both.
    """
    blocked = {ascii_fold(item.value) for item in fabricated if item.kind in ("term", "tool")}
    hints: list[str] = []
    for name, target in (("job title", brief.job_title), ("company", brief.company_name)):
        if target and any(contains_term(target, word) for word in blocked):
            hints.append(
                f"write the {name} only in full, exactly '{target}': never a part, a translation "
                "or another form of it, and never as something the candidate has done"
            )
    return hints


def mask_target(text: str, brief: LetterBrief) -> str:
    """``text`` with the company and the job title replaced by neutral words.

    They are facts about the *posting*, not about the candidate: the hallucination validator must
    not take them for things the candidate invented. Only these exact strings are exempt, and only
    from the start of a word (``Nova`` is not masked inside the employer ``SuperNova``); a Turkish
    ending may follow.
    """
    masked = text
    for target, neutral in (
        (brief.company_name, "the company"),
        (brief.job_title, "the role"),
    ):
        if target:
            masked = re.sub(r"(?<!\w)" + re.escape(target), neutral, masked, flags=re.IGNORECASE)
    return masked

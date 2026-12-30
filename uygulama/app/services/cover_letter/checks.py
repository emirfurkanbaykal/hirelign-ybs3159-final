"""The rule checks of a cover letter draft: structure, brevity, tone, targets, skills.

Plain string logic, no model. Each message is sent back to the model as feedback, so it says what
to change. What is *not* here is the check that nothing is invented (tools, numbers, companies,
dates): that is the hallucination validator's job, run on the same draft by the letter service.
"""

import re

from app.schemas.cover_letter import CoverLetterDraft, LetterBrief
from app.services.cover_letter.prompts import CLICHES
from app.services.optimization.prompts import BUZZWORDS
from app.services.skills import SkillDictionary
from app.services.skills.evidence import count_mentions, surface_forms
from app.services.skills.matching import ascii_fold, contains_term, skill_key

MIN_PARAGRAPH_WORDS = 15
MAX_PARAGRAPH_WORDS = 110
MIN_TOTAL_WORDS = 50  # only catches an empty or absurdly thin letter; the prompt asks for 150-220
MAX_TOTAL_WORDS = 260
MIN_SKILLS_NAMED = 2  # of the strongest ones (or all of them, if there are fewer)
MAX_PROBLEMS = 15

PLACEHOLDER = re.compile(
    r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>|\b(?:insert|company\s+name|your\s+name|xyz)\b"
    r"|şirket\s+adı|firma\s+adı|\bxxx+\b",
    re.IGNORECASE,
)
_SALUTATION = re.compile(r"^\s*(dear|sayın|merhaba|to whom)\b", re.IGNORECASE)
_SIGN_OFF = re.compile(
    r"(?:^|\n)\s*(sincerely|best regards|kind regards|yours faithfully|saygılarımla"
    r"|saygılarımızla)\b",
    re.IGNORECASE,
)
_NAMES = ("Paragraph 1 (hook)", "Paragraph 2 (value proposition)", "Paragraph 3 (call to action)")


def _identity(skill: str, dictionary: SkillDictionary) -> str:
    """The standard name of a skill (``k8s`` is ``kubernetes``), or its plain spelling."""
    entry = dictionary.lookup(skill)
    return entry.canonical if entry is not None else (skill_key(skill) or ascii_fold(skill))


def check_draft(
    draft: CoverLetterDraft, brief: LetterBrief, truth_text: str, dictionary: SkillDictionary
) -> list[str]:
    """Why ``draft`` breaks the rules of the prompt (empty if it follows all of them)."""
    problems: list[str] = []
    paragraphs = draft.paragraphs
    text = "\n".join(paragraphs)

    for name, paragraph in zip(_NAMES, paragraphs, strict=True):
        words = len(paragraph.split())
        if not MIN_PARAGRAPH_WORDS <= words <= MAX_PARAGRAPH_WORDS:
            problems.append(
                f"{name} has {words} words; it must have between {MIN_PARAGRAPH_WORDS} and "
                f"{MAX_PARAGRAPH_WORDS}"
            )
        if _SALUTATION.search(paragraph) or _SIGN_OFF.search(paragraph):
            problems.append(f"{name} contains a salutation or a sign-off; the system adds those")
        found = PLACEHOLDER.search(paragraph)
        if found:
            problems.append(
                f"{name} contains the placeholder '{found.group(0)}'; never leave placeholders: "
                "use the given company and job title, or generic words if none is given"
            )
        if "!" in paragraph:
            problems.append(f"{name} contains an exclamation mark")
        for phrase in (*CLICHES, *BUZZWORDS):
            if contains_term(paragraph, phrase) and not contains_term(truth_text, phrase):
                problems.append(f"{name} uses the cliché or buzzword '{phrase}'; write plainly")

    total = len(text.split())
    if total > MAX_TOTAL_WORDS:
        problems.append(f"the letter has {total} words; it must be shorter than {MAX_TOTAL_WORDS}")
    if total < MIN_TOTAL_WORDS:
        problems.append(f"the letter has {total} words; it needs at least {MIN_TOTAL_WORDS}")

    if brief.company_name and not contains_term(draft.hook, brief.company_name):
        problems.append(f"paragraph 1 must name the company exactly: '{brief.company_name}'")
    if brief.job_title and not contains_term(draft.hook, brief.job_title):
        problems.append(f"paragraph 1 must name the job title exactly: '{brief.job_title}'")

    named = [
        s for s in brief.strongest_skills if count_mentions(text, surface_forms(s, dictionary))
    ]
    needed = min(MIN_SKILLS_NAMED, len(brief.strongest_skills))
    if len(named) < needed:
        problems.append(
            f"the letter must name at least {needed} of the strongest skills "
            f"({', '.join(brief.strongest_skills)}); it names {len(named)}"
        )
    allowed = {_identity(skill, dictionary) for skill in brief.strongest_skills}
    for skill in draft.skills_highlighted:
        if _identity(skill, dictionary) not in allowed:
            problems.append(
                f"skills_highlighted lists '{skill}', which is not one of the strongest skills"
            )
    for item in brief.forbidden_terms:
        if any(contains_term(text, form) for form in item.forms):
            problems.append(
                f"the letter mentions '{item.requirement}', a skill the candidate lacks; "
                "remove it and every synonym or hint of it"
            )
    return problems[:MAX_PROBLEMS]

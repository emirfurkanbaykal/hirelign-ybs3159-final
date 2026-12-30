"""Duties are not requirements: a skill named only under "What you will do" is not asked of you.

Postings often have two lists: what the person will do ("Yapacakların", "Sorumluluklar", "What
you'll do") and what the person must bring ("Aranan nitelikler", "Senden beklediklerimiz",
"Requirements"). A tool named only in the first is something the job involves, which the company
may well teach; reading it as a requirement lowered scores for no reason (GitHub issue #8 of the
review). The model is told this, and this module checks it in code, because a model slips.

The rule, applied to the model's reading:

* The text is cut into sections at the lines that are headings of a known kind.
* A mandatory or preferred skill that is stated in a **duties** section and in no other part of
  the text is taken off the requirements when the posting has a **requirements** section: the
  posting said what it requires, and this was not in it.
* When the posting has no requirements section at all, the duties are the only clue: such a skill
  becomes **preferred** (a plus), never mandatory.

A heading is a short line (``MAX_HEADING_CHARS``) that starts with a known phrase; what follows a
colon on the same line belongs to its section ("Yapacakların: Python ile API yazmak").

What a job site writes after the posting ("Report broken link", "Free guides", "Similar jobs") is
the ``page``: no part of the posting. It once kept two duties, "reports" and "user guides", among
the requirements of a real posting. For the same reason a skill counts as named outside the duties
only when one line there names all of it, never when its words are spread over the page.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.core.text import ascii_fold
from app.schemas.job_posting import FieldOfStudy, JobPosting, LanguageRequirement
from app.services.job_posting.grounding import TextIndex, is_stated, years_are_stated
from app.services.languages import language_names

SectionKind = Literal["duties", "requirements", "company", "benefits", "page", "other"]

MAX_HEADING_CHARS = 70
MAX_EXTRA_WORDS = 1  # "Key responsibilities", "Aranan nitelikler ve yetkinlikler" (+1 word)
MAX_EXTRA_WORDS_WITH_COLON = 3

# Folded (lowercase, accents and Turkish letters folded) beginnings of headings.
_DUTIES = (
    "yapacaklarin",
    "neler yapacaksin",
    "ne yapacaksin",
    "yapacagin isler",
    "sorumluluklar",
    "gorev ve sorumluluk",
    "gorevler",
    "gorev tanimi",
    "is tanimi",
    "pozisyon hakkinda",
    "rolun",
    "what you will do",
    "what you'll do",
    "what youll do",
    "what you will be doing",
    "responsibilities",
    "key responsibilities",
    "your responsibilities",
    "your role",
    "the role",
    "duties",
    "day to day",
    "in this role",
    "your contribution to something big",
)
_COMPANY = (
    "hakkimizda",
    "biz kimiz",
    "sirket hakkinda",
    "sirketimiz hakkinda",
    "about us",
    "about the company",
    "who we are",
    "our company",
)
_BENEFITS = (
    "yan haklar",
    "sunduklarimiz",
    "neler sunuyoruz",
    "sana sunduklarimiz",
    "benefits",
    "what we offer",
    "we offer",
    "perks",
    "avantajlarimiz",
)
# Headings of the site around the posting. They end a list of the posting; before the first
# heading of the posting they mean nothing.
_PAGE = (
    "check before you apply",
    "staying safe",
    "about the employer",
    "role details",
    "similar jobs",
    "similar roles",
    "explore similar roles",
    "job alerts",
    "report this job",
    "report broken link",
    "benzer ilanlar",
    "benzer is ilanlari",
    "ilani sikayet et",
)
# The button after a list of requirements: what follows it is the site, up to the next heading.
_APPLY = frozenset(
    {
        "apply", "apply now", "easy apply", "apply for this job", "basvur", "hemen basvur",
        "simdi basvur", "ilana basvur",
    }
)  # fmt: skip
# Phrases that are only a heading when nothing follows them ("We offer mentorship" is a sentence).
_BARE_ONLY = frozenset({"we offer"})
# A duties heading that says what is required ("The role requires:", "Rolün şartları").
_REQUIREMENT_WORDS = (
    "sart", "gereksinim", "nitelik", "kriter", "beklenti", "beklenen", "require", "qualif",
    "expect",
)  # fmt: skip
_REQUIREMENTS = (
    "aday kriter",
    "aday kriterleri",
    "aranan nitelik",
    "aranan nitelikler ve yetkinlikler",
    "genel nitelik",
    "senden beklediklerimiz",
    "senden bekledigimiz",
    "beklentilerimiz",
    "beklenen nitelik",
    "gereksinimler",
    "nitelikler",
    "aradigimiz",
    "tercih sebebi",
    "tercih nedeni",
    "arti olur",
    "avantaj",
    "requirements",
    "qualifications",
    "basic qualifications",
    "minimum qualifications",
    "required qualifications",
    "key qualifications",
    "desired qualifications",
    "basic requirements",
    "minimum requirements",
    "job requirements",
    "key requirements",
    "required skills",
    "what we are looking for",
    "what we're looking for",
    "who we are looking for",
    "who we're looking for",
    "who you are",
    "your profile",
    "what you bring",
    "what distinguishes you",
    "what you will bring",
    "what you'll bring",
    "you have",
    "you should have",
    "must have",
    "nice to have",
    "bonus",
    "preferred",
    "skills",
    "about you",
)
# Pages write "we’re" with a curly mark; the phrases above have the straight one.
_APOSTROPHES = str.maketrans(dict.fromkeys("\u2018\u2019\u02bc", "'"))
_BULLET = re.compile(r"^[\s#*•\-–—>]+")
# "1. Görev ve Sorumluluklar", "3) Yan Haklar": a number before a known heading phrase.
_HEADING_NUMBER = re.compile(r"^\s*\d{1,2}\s*[.)]\s+")
# A note after a heading: "Aranan Nitelikler (Zorunlu)", "Aranan Nitelikler - Zorunlu" (F4 dalga 2).
_HEADING_NOTE = re.compile(r"\s*\([^()]*\)|\s[-–—]\s+\S+(?:\s+\S+)?\s*$")


def _heading_kind(line: str) -> tuple[SectionKind, str] | None:
    """The kind of heading ``line`` is, and what follows its colon; ``None`` if not a heading.

    "Sorumluluklar", "Key responsibilities", "Neler yapacaksın?" are headings, and so is
    "Aranan nitelikler: ..." with its list after the colon. "The role requires Python" is a
    sentence: without a colon a heading may add at most one word to the known phrase.
    """
    head, colon, rest = line.partition(":")
    bulleted = _BULLET.sub("", head.translate(_APOSTROPHES))
    unnumbered = _HEADING_NOTE.sub("", _HEADING_NUMBER.sub("", bulleted))
    numbered = _HEADING_NUMBER.match(bulleted) is not None
    plain = " ".join(ascii_fold(unnumbered).strip(" ?!.*_").split())
    if not plain or len(plain) > MAX_HEADING_CHARS:
        return None
    extra_words = MAX_EXTRA_WORDS_WITH_COLON if colon else MAX_EXTRA_WORDS
    kinds = (
        (_DUTIES, "duties"),
        (_REQUIREMENTS, "requirements"),
        (_COMPANY, "company"),
        (_BENEFITS, "benefits"),
        (_PAGE, "page"),
    )
    best: tuple[int, SectionKind] | None = None
    for prefixes, kind in kinds:
        for prefix in prefixes:
            if not plain.startswith(prefix):
                continue
            words = plain.split()
            extra = words[len(prefix.split()) :]
            # "1. Sorumluluklarını bilmek" is a numbered item, not a heading: with words after it,
            # a numbered line must carry the heading phrase whole (F4 B4).
            if numbered and extra and words[len(prefix.split()) - 1] != prefix.split()[-1]:
                continue
            if len(extra) > extra_words or (prefix in _BARE_ONLY and extra and not colon):
                continue
            found: SectionKind = kind  # type: ignore[assignment]
            if kind == "duties" and any(word.startswith(_REQUIREMENT_WORDS) for word in extra):
                found = "requirements"
            if best is None or len(prefix) > best[0]:
                best = (len(prefix), found)
    return (best[1], rest) if best is not None else None


@dataclass(frozen=True, slots=True)
class Sections:
    """The text split into what is under each kind of heading, and the rest."""

    duties: str
    requirements: str
    other: str
    company: str = ""
    benefits: str = ""
    page: str = ""

    @property
    def has_duties(self) -> bool:
        return bool(self.duties.strip())

    @property
    def has_requirements(self) -> bool:
        return bool(self.requirements.strip())


def split_sections(text: str) -> Sections:
    """Cut ``text`` at its headings. Lines before the first heading are ``other``."""
    parts: dict[SectionKind, list[str]] = {
        "duties": [],
        "requirements": [],
        "other": [],
        "company": [],
        "benefits": [],
        "page": [],
    }
    current: SectionKind = "other"
    for line in text.splitlines():
        found = _heading_kind(line)
        if found is not None and not (found[0] == "page" and current == "other"):
            current, rest = found
            if rest.strip():
                parts[current].append(rest)
            continue
        if current == "requirements" and " ".join(ascii_fold(line).split()) in _APPLY:
            current = "page"
        parts[current].append(line)
    return Sections(
        *(
            "\n".join(parts[kind])
            for kind in ("duties", "requirements", "other", "company", "benefits", "page")
        )
    )


def separate_duties(posting: JobPosting, text: str) -> tuple[JobPosting, int]:
    """The reading without the skills that only the duties name, and how many were moved.

    See the module docstring for the rule. A posting without a duties section is returned as is.
    """
    result, moved, _ = split_duties(posting, text)
    return result, moved


def split_duties(posting: JobPosting, text: str) -> tuple[JobPosting, int, list[str]]:
    """Like :func:`separate_duties`, plus the names of the skills taken off the requirements.

    The names are only those dropped because the posting has a requirements section that does
    not hold them; skills moved to "preferred" (no requirements section) are not dropped.
    """
    sections = split_sections(text)
    if not sections.has_duties:
        return posting, 0, []
    duties = TextIndex(sections.duties)
    elsewhere = [
        TextIndex(line)
        for line in _joined_lines(f"{sections.requirements}\n{sections.other}")
        if line.strip()
    ]

    def only_a_duty(skill: str) -> bool:
        return is_stated(skill, duties) and not any(is_stated(skill, line) for line in elsewhere)

    mandatory = [skill for skill in posting.mandatory_skills if not only_a_duty(skill)]
    preferred = [skill for skill in posting.preferred_skills if not only_a_duty(skill)]
    moved = len(posting.mandatory_skills) - len(mandatory)
    moved += len(posting.preferred_skills) - len(preferred)
    # A personal skill named only in the duties is not a condition either (F4-AC-39); without a
    # requirements section the duties are the only clue and the soft skills stay.
    soft_dropped = (
        [skill for skill in posting.soft_skills if only_a_duty(skill)]
        if sections.has_requirements
        else []
    )
    if not moved and not soft_dropped:
        return posting, 0, []
    soft = [skill for skill in posting.soft_skills if skill not in soft_dropped]
    dropped = [
        skill
        for skill in (*posting.mandatory_skills, *posting.preferred_skills)
        if only_a_duty(skill)
    ]
    if not sections.has_requirements:
        # Nothing says what is required: what the job involves is a plus, never a must.
        demoted = [skill for skill in posting.mandatory_skills if only_a_duty(skill)]
        preferred = [*demoted, *posting.preferred_skills]
        moved = len(demoted)
        dropped = []
    else:
        moved += len(soft_dropped)
        dropped = [*dropped, *soft_dropped]
    data = posting.model_dump()
    data.update(mandatory_skills=mandatory, preferred_skills=preferred, soft_skills=soft)
    return JobPosting.model_validate(data), moved, dropped


# --- context check (S4): a word in the text is not yet a requirement -----------------------

_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")
_WORDS = re.compile(r"\w+")
# Turkish markers are word beginnings (folded), English ones whole words.
_TR_PREFIXES = (
    "mezun", "ogrenci", "okuyan", "bolum", "lisans", "aran", "ariyor", "gerek", "zorunlu",
    "sart", "bekle", "tercih", "sahip", "hakim", "deneyim", "tecrube", "yetkin", "seviye",
    "duzey", "derece", "bilgisi", "avantaj",
)  # fmt: skip
_TR_SUFFIX = "bilen"  # "anlayabilen", "Kotlin bilen"
_EN_WORDS = frozenset(
    {
        "degree", "graduate", "student", "major", "required", "require", "requirement",
        "requirements", "must", "should", "experience", "proficient", "proficiency",
        "fluent", "level", "preferred", "plus", "bonus", "knowledge",
    }
)  # fmt: skip
_PHRASES = (
    " looking for ", " you have ", " arti olur ", " at least ", " en az ", " minimum ", " min ",
)  # fmt: skip
_PLUS_NUMBER = re.compile(r"\d\s*\+")  # "3+ years"
_YEARS = re.compile(r"\d\s*(?:[-–]\s*\d+\s*)?\+?\s*(?:yil|yildan|years?)\b")  # folded
_LEVEL = re.compile(r"\b[abc][12]\b")  # CEFR level: "B2"
_SHORT_MARKERS = frozenset(
    {
        "bs", "bsc", "ba", "ms", "msc", "phd", "bachelor", "bachelors", "master", "masters",
        "onlisans", "doktora", "diploma", "permit", "visa", "authorization", "ehliyet",
    }
)  # fmt: skip
# "we offer students project experience": what the company gives, not what it asks.
_OFFER_WORDS = (
    "sunuyoruz", "sunariz", "sagliyoruz", "veriyoruz", "we offer", "we provide",
    # "sagl" as a word start only in perk forms: "Sağlık Yönetimi" is a field of study (K3-12)
    " saglik sigorta", " saglariz ", " saglar ", " saglanir ", " saglanmaktadir ",
    " saglamaktayiz ",
    "you will get", "you ll get",
)  # fmt: skip


def is_condition_sentence(sentence: str) -> bool:
    """Whether ``sentence`` states a condition for the candidate (not company talk or a perk)."""
    folded = ascii_fold(sentence)
    words = _WORDS.findall(folded)
    if _YEARS.search(folded) or _LEVEL.search(folded) or any(w in _SHORT_MARKERS for w in words):
        return True
    joined_offer = f" {' '.join(words)} "
    if any(word in joined_offer for word in _OFFER_WORDS):
        return False
    if any(word.startswith(_TR_PREFIXES) or word.endswith(_TR_SUFFIX) for word in words):
        return True
    if any(word in _EN_WORDS for word in words):
        return True
    joined = f" {' '.join(words)} "
    return any(phrase in joined for phrase in _PHRASES) or bool(_PLUS_NUMBER.search(sentence))


def _joined_lines(text: str) -> list[str]:
    """Lines of ``text``, a line that stops mid-sentence joined to a lowercase continuation.

    "…Yazılım Mühendisliği" / "bölümlerinden mezun olmak." is one sentence (F4-AC-38). A next
    line that starts with a capital letter or a bullet is a new line, never a continuation.
    """
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        continues = (
            lines
            and stripped[:1].islower()
            and lines[-1].strip()
            and lines[-1].rstrip()[-1] not in ".!?;:"
        )
        if continues:
            lines[-1] = f"{lines[-1].rstrip()} {stripped}"
        else:
            lines.append(line)
    return lines


def _condition_source(sections: Sections) -> TextIndex:
    """The requirements, plus the condition sentences of the text that has no heading."""
    parts = [sections.requirements]
    for line in _joined_lines(sections.other):
        for sentence in _SENTENCE_END.split(_BULLET.sub("", line)):
            if sentence.strip() and is_condition_sentence(sentence):
                parts.append(sentence)
    return TextIndex("\n".join(parts))


_EDUCATION = re.compile(
    r"\b(?:mezun|bolum|lisans|fakulte|universite|egitim|degree|graduat|bachelor|master|major|studied"
    r"|field of study)"
)
_ONLY_YEARS = re.compile(
    r"(?:(?:en az|asgari|minimum|min\.?|at least)\s+)?\d+\s*(?:[-–]\s*\d+\s*)?\+?\s*"
    r"(?:yil(?:lik)?|years?)(?:\s+(?:of\s+)?(?:is\s+)?(?:deneyim\w*|tecrube\w*|experience))?\.?"
)


def drop_repeated(posting: JobPosting, text: str) -> JobPosting:
    """The reading without what it already counts under another heading.

    The model sometimes lists a field of study ("İstatistik mezunu") as a skill too, and the years
    or the degree again among the other requirements: one condition would lower the score twice, or
    be shown as "not scored" while it is. A field stays a skill when a line without a word of
    education names it as well.
    """
    study = posting.field_of_study
    fields = {ascii_fold(name) for name in study.fields} if study is not None else set()
    lines = [ascii_fold(line) for line in text.splitlines()]

    def only_a_field(skill: str) -> bool:
        name = ascii_fold(skill)
        if name not in fields:
            return False
        naming = [line for line in lines if name in line]
        return bool(naming) and all(_EDUCATION.search(line) for line in naming)

    def counted(item: str) -> bool:
        words = ascii_fold(item).strip()
        if posting.minimum_years_of_experience is not None and _ONLY_YEARS.fullmatch(words):
            return True
        return any(name in words for name in fields) and _EDUCATION.search(words) is not None

    return posting.model_copy(
        update={
            "mandatory_skills": [s for s in posting.mandatory_skills if not only_a_field(s)],
            "preferred_skills": [s for s in posting.preferred_skills if not only_a_field(s)],
            "other_requirements": [x for x in posting.other_requirements if not counted(x)],
        }
    )


def drop_out_of_context(posting: JobPosting, text: str) -> tuple[JobPosting, list[str]]:
    """The reading without what only the company text, the benefits or a non-condition names.

    Fields of study, languages, other requirements and years must be stated in a requirements
    section or a condition sentence; skills are dropped when only the company or benefits text
    names them. Returns the names of what was dropped (skills, languages, other requirements,
    fields; years are not listed).
    """
    sections = split_sections(text)
    condition = _condition_source(sections)
    outside = TextIndex(f"{sections.company}\n{sections.benefits}\n{sections.page}")
    anywhere = TextIndex(f"{sections.requirements}\n{sections.duties}\n{sections.other}")
    dropped: list[str] = []

    def keep_skills(skills: list[str]) -> list[str]:
        kept: list[str] = []
        for skill in skills:
            if is_stated(skill, outside) and not is_stated(skill, anywhere):
                dropped.append(skill)
            else:
                kept.append(skill)
        return kept

    mandatory = keep_skills(posting.mandatory_skills)
    preferred = keep_skills(posting.preferred_skills)
    soft = keep_skills(posting.soft_skills)

    languages: list[LanguageRequirement] = []
    for language in posting.language_requirements:
        names = language_names(language.name) or (language.name,)
        if any(is_stated(name, condition) for name in names):
            languages.append(language)
        else:
            dropped.append(language.name)

    other = []
    for item in posting.other_requirements:
        if is_stated(item, condition):
            other.append(item)
        else:
            dropped.append(item)

    study = posting.field_of_study
    if study is not None:
        fields = [name for name in study.fields if is_stated(name, condition)]
        dropped.extend(name for name in study.fields if name not in fields)
        study = (
            FieldOfStudy(
                fields=fields, related_accepted=study.related_accepted, required=study.required
            )
            if fields
            else None
        )

    years = posting.minimum_years_of_experience
    if years is not None and not years_are_stated(years, condition):
        years = None

    data = posting.model_dump()
    data.update(
        mandatory_skills=mandatory,
        preferred_skills=preferred,
        soft_skills=soft,
        language_requirements=[language.model_dump() for language in languages],
        other_requirements=other,
        field_of_study=study.model_dump() if study is not None else None,
        minimum_years_of_experience=years,
    )
    return JobPosting.model_validate(data), dropped

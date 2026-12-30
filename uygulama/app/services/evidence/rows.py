"""Rows of evidence, derived from a CV and the text it was read from (pure).

``derive_rows(cv, raw_text)`` gives the lines the candidate can approve. Only text that the CV
really states becomes a row (E30): a skill must occur in the raw text as a phrase, in a
sentence that is neither negated nor an intent ("Python bilmiyorum", "Power BI öğrenmeyi
hedefliyorum") and not only in the summary, the references or a wish list; a bullet, a
description or a highlight must occur there as one normalized run of words (case, spacing,
bullet marks and Turkish letters do not count). Dates the text does not write are emptied.
Rows with personal data are dropped and counted, on the whole text (nothing is cut first).
No model, no network, no files; the raw text is only read.
"""

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

from app.core.text import ascii_fold
from app.schemas.cv import CV, Education, LeadershipRole, Project, WorkExperience
from app.schemas.evidence import EvidenceRow, EvidenceSection, UnfoundField
from app.services.evidence.privacy import is_personal

MAX_LABEL = 200
MAX_EVIDENCE = 600
SEPARATOR = " · "

_SKIP_HEADS = frozenset(
    {"ozet", "summary", "profil", "profile", "hakkimda", "about me", "objective",
     "professional summary", "career objective", "kariyer hedefi", "referans", "referanslar",
     "referans kisiler", "referans kisileri", "reference", "references", "hedeflerim",
     "hedefler", "goals", "ogrenmek istediklerim", "ogrenmek istediklerimiz",
     "ilgi alanlari", "ilgi alanlarim", "hobiler", "hobilerim", "interests", "hobbies",
     "kisisel bilgiler", "personal information"}
)  # fmt: skip
_SKIP_PREFIXES = (
    "referans", "reference", "hedef", "ogrenmek ist", "hobi", "ilgi alan", "interest", "hobbies",
    "ozet", "summary", "kariyer hedef", "goals",
)  # fmt: skip
_SKILL_HEADS = frozenset(
    {"yetenekler", "skills", "beceriler", "teknik beceriler", "technical skills",
     "bilgisayar becerileri", "yetkinlikler", "teknik yetkinlikler", "core skills",
     "key skills", "araclar", "tools"}
)  # fmt: skip
_OTHER_HEADS = frozenset(
    {"deneyim", "is deneyimi", "experience", "work experience", "is tecrubesi",
     "is tecrubeleri", "is deneyimleri", "kariyer gecmisi", "profesyonel deneyim",
     "calisma gecmisi", "professional experience", "employment history", "work history",
     "egitim", "education",
     "projeler", "projects", "diller", "languages", "sertifikalar", "certifications",
     "liderlik", "leadership", "gonulluluk", "volunteering", "kurslar", "courses",
     "yayinlar", "publications", "oduller", "awards", "staj", "internship",
     "egitim bilgileri", "yabanci diller", "gonullu calismalar"}
)  # fmt: skip
_AMBIGUOUS_HEADS = frozenset({"staj", "internship"})  # a line of text in a summary too

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_BULLET_START = re.compile(r"^\s*[•\-–—*▪●◦·]")
_ITEM_SPLIT = re.compile(r"[,;|/•·●▪◦\t]")
_LIST_SPLIT = re.compile(r"[,;|•·●▪◦\t]|\s/\s")  # "n/a" and "0/5" are one mark
# Intent forms and negations, written for text after ``ascii_fold`` (ı->i, ğ->g, ş->s ...).
_NEGATION = re.compile(
    r"\bbilmiyor|\bbilmem\b|\byok(?:tur|tu|um)?\b|\bdegil"
    r"|\bogrenmeyi\s+(?:hedefliyor|planliyor|surdur)|\bogrenmek\s+istiyor|\bogreniyor"
    r"|\bogrenmeye\b|\bogrenmedi|\bilgileniyor|\bmerak|\bplanliyor|\bhedefliyor|\bistiyor"
    r"|n't\b|\bdont\b|\bdo not\b|\bnot\b|\bno\b[^.!?]{0,40}\b(?:experience|knowledge)\b"
    r"|\bwithout\b|\bnever\b|\bnone\b"
    # "X olmadan / kullanmadan / yerine ...": the skill is the thing done without or replaced
    r"|\b\w*m[ae](?:dan|den)\b|\b\w+m[ae]ksizin\b|\bolmaksizin\b|\byerine\b(?!\s+getir)"
    r"|\bdisinda\b|\bharic\b|\binstead of\b|\brather than\b|\bsifir\b"
    r"|(?:[:(]|\s[-–—])\s*0\s*\)?(?=\s*(?:$|[,;|]|\.(?:\s|$)))"
    r"|\bwant to learn\b|\bplan to\b"
    r"|\b(?:am|currently|still|now)\s+learning\b|\blearning\s+to\b|\binterested in\b"
    r"|\b\w{2,}(?:m[ae]di|m[ae]mis|m[iu]yor|m[ae]z)(?:m|n|k|z|im|in|iz|um|niz|siniz|ler|lar|dir)?\b"
    r"|\b\w+m[ae]makta\w*"
    r"|[|:]\s*(?:hayir|yok|n/?a|none|no|0\s*/\s*\d+|[-–—]+)\s*(?=\||$)"
    # "kullanmayan", theory only, a score of zero, "n/a", "zero", training without use
    r"|\b\w+m[ae]yan\b|\bteorik\b|\bmakale\b|\byetersiz|\bolmamis"
    r"|(?<![\w/])0\s*/\s*\d+\b|\bn/a\b|\bzero\b|\binsufficient\b|\btheoretical"
    r"|\bno\s+hands|\bonly\s+(?:read|theor)|\bjust\s+read\b|\bsadece\b[^.!?]{0,20}\boku"
    r"|\baldim\s+(?:ama|fakat|ancak)\b"
    # YK-7: wish, plan, future, condition, question ("isterdim", "keske", "kullanacagim", "?")
    r"|\bister(?:dim|im|iz|di|dik)\b|\bkeske\b|\b\w+s[ae]ydi[mkn]?\b|\bgelecekte\b|\bileride\w*"
    r"|\bilerde\b|\bgerekecek\b|\bgerekir\b|\bgerekiyor\b"
    r"|\bilgilen(?:iy|mek|ir|me)\w*|\bustalasmak\b|\bkitap\s+okuyor|\bogrenmek\s+istedig\w*"
    r"|\bwould\s+(?:like|love)\b|\bwish(?:es)?\b|\bhope\s+to\b|\bgoing\s+to\b|\bwill\s+use\b"
    # YK-9: qualifiers of a list item ("planlanan", "familiar only", "deneyimsiz")
    r"|\bplanlanmis\b|\bplanned\b|\bfamiliar\s+only\b|\bdeneyimsiz\w*"
    r"|\binexperienced\b|\bbeginner\s+goal\b"
)
# Weak markers ("eğer", "olursa", "-acağım", "planlanan"): they only count if the sentence has no
# finished first-person verb ("... aşarsa ... kurdum" is a done thing). A question counts only
# when the sentence itself ends with "?" (a question before the sentence is not about it).
# "eğer", "olursa", "büyürse": a condition ("borsa" is a noun, not "-rsa")
_CONDITION = re.compile(r"\beger\b|\b(?!borsa\b)\w*rs[ae]\b")
_FUTURE = re.compile(r"\b\w+[ae]c[ae]g(?:im|iz)\b|\b\w+[ae]c[ae]k(?:lar|tir)?\b")
# English future and condition: "We will build ... using Rust", "if needed" (K3-15).
_EN_WEAK = r"\bif\b|\b(?:will|would|could|can|might)\b[^.!?]{0,60}?\b(?:using|with|use)\b"
_WEAK = re.compile(
    _CONDITION.pattern + "|" + _FUTURE.pattern + r"|\bplanlanan\w*|" + _EN_WEAK
)  # "-acağım", "-acak" ("kullanılacak"), "planlanan"
_QUESTION_END = re.compile(r"\?\s*$")
# Where a sentence that holds both a done verb and a future form is cut into clauses (F4-AC-41).
_CLAUSE_SPLIT = re.compile(r"[,;]\s*|\s+(?:ve|ama|fakat|ancak|and|but)\s+", re.IGNORECASE)
# Words that open a line which only says "not": the item above it is not a skill of the candidate.
_MARKER_FIRST = re.compile(
    r"^(?:bilmiyor\w*|bilmem|yok\w*|hayir|hic|deneyimim|deneyimi|bilgim|bilgi|tecrubem|tecrube"
    r"|not|no|n/?a|none|never|zero|sifir|0|i|don|do|have|has|yetersiz|degil|kullanmad\w*"
    r"|kullanmam\w*|ogrenmed\w*|ogrenmek|ogrenmeyi|ogreniyor\w*|experience|knowledge)\b"
    r"|^[-–—]+$"
)
# A skills line written inside another section: "Teknik Beceriler: Python, SQL".
_SKILL_LABEL = re.compile(
    r"^[\w\s/&+-]{0,30}?\b(?:beceri\w*|yetenek\w*|skills?|arac\w*|tools?|teknoloji\w*"
    r"|technologies|yetkinlik\w*|programlama\s+dil\w*)\s*:\s*"
)
# The allow-list of prose (E30): a skill is evidence only inside a positive pattern.
_DO_VERB = (  # a doing verb in the first person, past or present: "kurdum", "yaptım", "ürettim"
    r"(?:kur|yaz|gelistir|hazirla|kullan|yonet|tasarla|uygula|otomatiklestir|olustur|yap|uret"
    r"|kodla|dagit|modelle|raporla|analiz\s+et|test\s+et|entegre\s+et|optimize\s+et)"
    r"\w{0,8}?(?:[dt][iu]m|[iu]yorum|[iu]yoruz)\b"
)
_DONE = re.compile(r"\b" + _DO_VERB)
_POSITIVE_AFTER = (
    r"(?:['’]?(?:[iu]|yi|yu)?(?:\s+\w+)?\s+" + _DO_VERB + r"|['’](?:te|de|ta|da|la|le|yla|yle)\b"
    r"|[^.!?;]{0,40}?\b(?:ile|yla|yle|kullanarak|kullan\w*|uzerinde|uzerine|dilinde|diliyle"
    r"|using|with)\b)"
)
_POSITIVE_BEFORE = (
    r"(?:\b(?:using|with|kullanarak)\b[^.!?;]{0,40}?"
    r"|\b(?:used|built|wrote|developed|implemented|created|designed|deployed|automated)\s+(?:\w+\s+)?)"
)
_SIZ = r"['’]?\s?s[iu]z\b"  # "Docker'sız": without the skill


def row_id(section: str, label: str, evidence: str) -> str:
    """Content-addressed id: the same row is the same id in every run."""
    return hashlib.sha256(f"{section}|{label}|{evidence}".encode()).hexdigest()[:12]


def cap(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip()


def _phrase(text: str) -> re.Pattern[str]:
    """The phrase as whole words; ``+ # & .`` belong to a word (C is not C++)."""
    return re.compile(rf"(?<![\w+#&.])(?<!\w-){re.escape(ascii_fold(text))}(?![\w+#&]|\.\w|-\w)")


def _clauses(sentence: str) -> list[str]:
    """``sentence``, cut into clauses only when it has a future form next to a finished verb.

    "Servisi Docker ile kurdum ve Rust kullanacağım." is two clauses: the second gives no
    evidence, the first does. Any other sentence stays whole (E30 is not loosened).
    """
    folded = ascii_fold(sentence).replace("’", "'")
    if _WEAK.search(folded) is None or _DONE.search(folded) is None:
        return [sentence]
    parts = [part for part in _CLAUSE_SPLIT.split(sentence) if part and part.strip()]
    # A part with no finished verb that is a bare word ("Python" in "Python, SQL ile kurdum") or a
    # condition ("eğer ... olursa, ...") belongs to the part after it, not on its own (E30).
    merged: list[str] = []
    carry = ""
    for index, part in enumerate(parts):
        text = f"{carry}, {part}" if carry else part
        folded_part = ascii_fold(text).replace("’", "'")
        weak = _WEAK.search(folded_part)
        # A condition part that already holds its own future verb ("eğer fırsat olursa Rust
        # kullanacağım") is a clause of its own: it must not take the done clause after it.
        open_part = _DONE.search(folded_part) is None and (
            weak is None
            or (
                _CONDITION.search(folded_part) is not None
                and _FUTURE.search(folded_part) is None
            )
        )
        if open_part and index < len(parts) - 1:
            carry = text
        else:
            merged.append(text)
            carry = ""
    return merged


def _is_negated(sentence: str, *, question: bool = True) -> bool:
    text = sentence.replace("’", "'")
    if _NEGATION.search(text) is not None:
        return True
    if _WEAK.search(text) is not None and _DONE.search(text) is None:
        return True
    return question and _QUESTION_END.search(text) is not None


_NORM_DROP = re.compile(r"[^\w+#&]+")


def normalize(text: str) -> str:
    """Words only: folded, no marks, one space between words (``+ # &`` stay in a word)."""
    return " ".join(_NORM_DROP.sub(" ", ascii_fold(text)).split())


def _heading_kind(line: str, current: str = "other") -> str | None:
    """``skip``, ``skills`` or ``other`` if ``line`` is a section heading, else None.

    ``skip`` sections are no evidence (summary, references, wishes, interests). Inside a
    ``skip`` or ``skills`` section only a known heading ends it: a short line in capitals
    there ("SQL / EXCEL") is text.
    """
    stripped = line.strip().rstrip(":").strip()
    folded = ascii_fold(stripped)
    if folded in _SKIP_HEADS:
        return "skip"
    if folded in _SKILL_HEADS:
        return "skills"
    if folded in _OTHER_HEADS:
        return None if current == "skip" and folded in _AMBIGUOUS_HEADS else "other"
    letters = [char for char in stripped if char.isalpha()]
    if (
        letters
        and stripped.isupper()
        and len(stripped.split()) <= 4
        and len(stripped) < 40
        and not any(char.isdigit() for char in stripped)  # "ISO 27001" is text
    ):
        if folded.startswith(_SKIP_PREFIXES):
            return "skip"
        if current == "other":
            return "other"  # another heading written in capitals
    return None


@dataclass(frozen=True, slots=True)
class _Piece:
    run: int  # counts the headings: lines under one heading share it
    section: str
    lines: list[str]


def _paragraphs(raw_text: str) -> list[_Piece]:
    """Pieces of text: lines are joined until a sentence end, a bullet, a table row or a heading."""
    pieces: list[_Piece] = []
    section = "other"
    run = 0
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            pieces.append(_Piece(run, section, list(buffer)))
            buffer.clear()

    for line in raw_text.splitlines():
        kind = _heading_kind(line, section)
        if kind is not None:
            flush()
            section = kind
            run += 1
            continue
        if not line.strip():
            flush()
            continue
        table_row = "|" in line or "\t" in line
        if _BULLET_START.match(line) or table_row:
            flush()
        buffer.append(line.strip())
        if table_row or section == "skills" or line.rstrip().endswith((".", "!", "?")):
            flush()
    flush()
    return pieces


@dataclass(slots=True)
class _Block:
    """Usable text of one run of lines: the normalized words of its sentences."""

    text: str = " "
    spans: list[tuple[int, int, bool]] = dc_field(default_factory=list)  # start, end, negated

    def add(self, normalized: str, negated: bool) -> None:
        start = len(self.text)
        self.text += normalized + " "
        self.spans.append((start, start + len(normalized), negated))


class Source:
    """The raw CV text prepared once for many lookups.

    Summary, references and wish lists are not evidence: every lookup only sees the other
    sections. ``trusted`` is for the text of the bank itself (its words, one per line): there
    the one- and two-letter names need no skills list.
    """

    def __init__(self, raw_text: str, cv: CV, *, trusted: bool = False) -> None:
        self._trusted = trusted
        summary = ascii_fold(cv.summary or "")
        reference_marks = [
            ascii_fold(value) for ref in cv.references for value in (ref.name, ref.email) if value
        ]
        self._blocks: list[_Block] = []
        self._sentences: list[tuple[str, bool]] = []  # folded sentence, negated
        self._lines: list[str] = []
        self._prose: list[tuple[str, bool]] = []  # sentences outside the skills lists
        self._skill_entries: list[tuple[int, list[str]]] = []  # run, items of one list line
        block: _Block | None = None
        current_run = -1
        for piece in _paragraphs(raw_text):
            folded = ascii_fold(" ".join(piece.lines))
            if (
                piece.section == "skip"
                or not folded
                or (len(folded) >= 15 and folded in summary)
                or any(mark in folded for mark in reference_marks)
            ):
                block = None
                continue
            if block is None or piece.run != current_run:
                block = _Block()
                self._blocks.append(block)
                current_run = piece.run
            sentences = _SENTENCE_END.split(" ".join(piece.lines))
            for part in (clause for sentence in sentences for clause in _clauses(sentence)):
                words = normalize(part)
                if not words:
                    continue
                folded_part = ascii_fold(part)
                negated = _is_negated(folded_part)
                block.add(words, _is_negated(folded_part, question=False))
                self._sentences.append((folded_part, negated))
                if piece.section != "skills":
                    self._prose.append((ascii_fold(part), negated))
            for line in piece.lines:
                folded_line = ascii_fold(line)
                self._lines.append(folded_line)
                label = _SKILL_LABEL.match(folded_line)
                if piece.section == "skills" or label:
                    rest = folded_line[label.end() :] if label else folded_line
                    if _is_negated(folded_line) and not _is_negated(rest):
                        # the label itself says "not yet" ("Öğrenmek istediğim beceriler: Rust")
                        self._skill_entries.append((piece.run, []))
                    else:
                        self._add_list_line(piece.run, rest)
        self._skill_items = {item for _, items in self._skill_entries for item in items}
        self._all = " ".join(b.text for b in self._blocks)
        self._wide = _wide_text(raw_text, summary, reference_marks)

    def _add_list_line(self, run: int, line: str) -> None:
        """One line of a skills list. A negated line gives nothing; a line that only says
        "not" ("bilmiyorum", "(hiç kullanmadım)") takes the item above it away (YK-5)."""
        parts = [part for part in _LIST_SPLIT.split(line) if part.strip()]
        if len(parts) > 1 and not all(_is_negated(part) for part in parts):
            self._skill_entries.append((run, _list_items(parts)))
            return
        first = line.strip(" \t•-–—*▪●◦·([").strip()
        bare = first in {"hayir", "hayir.", "no", "-"} or not first
        if _is_negated(line) or bare:
            if (bare or _MARKER_FIRST.match(first)) and self._skill_entries:
                previous_run, _ = self._skill_entries[-1]
                if previous_run == run and first:
                    self._skill_entries[-1] = (run, [])
            self._skill_entries.append((run, []))
            return
        items = [re.sub(r"\(.*?\)", "", item).strip(" .:-•") for item in parts]
        self._skill_entries.append((run, [item for item in items if item]))

    def contains(self, text: str, *, negation: bool = True) -> bool:
        """``text`` occurs as one run of words in usable text (not in a negated sentence)."""
        words = normalize(text)
        if not words:
            return False
        needle = f" {words} "
        for block in self._blocks:
            start = block.text.find(needle)
            while start != -1:
                end = start + len(needle) - 1
                if not negation or not any(
                    negated and span_start < end and span_end > start + 1
                    for span_start, span_end, negated in block.spans
                ):
                    return True
                start = block.text.find(needle, start + 1)
        return False

    def contains_wide(self, text: str) -> bool:
        """``text`` as words anywhere in usable text, capital lines and hyphenated breaks included.

        For education only (institution, degree, field): a field written on its own line in
        capitals is a heading by shape but text by meaning. Skill rules do not use this (E30).
        """
        words = normalize(text)
        return bool(words) and f" {words} " in self._wide

    def date(self, value: str | None) -> str | None:
        """``value`` if the text writes its year (or it is "Present"), else None."""
        value = clean_date(value)
        if value is None or value == "Present":
            return value
        return value if f" {value[:4]} " in f" {self._all} " else None

    def level_stated(self, name: str, level: str) -> bool:
        """The language level is written next to the language, on the same line."""
        name_part, level_part = re.escape(ascii_fold(name)), re.escape(ascii_fold(level))
        pattern = re.compile(
            rf"(?<!\w){name_part}\W{{0,4}}{level_part}(?!\w)"
            rf"|(?<!\w){level_part}(?:\s+(?:duzey|seviye|level))?\W{{0,3}}{name_part}(?!\w)"
        )
        return any(pattern.search(line) and not _is_negated(line) for line in self._lines)

    def mentions(self, name: str) -> bool:
        """``name`` (a language, a certificate) as a phrase in a clean, usable sentence."""
        pattern = _phrase(name)
        if len(ascii_fold(name).strip()) <= SHORT_NAME and not self._trusted:
            return self._short_name_stated(name, pattern)
        return any(
            pattern.search(sentence) and not neg and not _without(pattern, sentence)
            for sentence, neg in self._sentences
        )

    def _short_name_stated(self, name: str, pattern: re.Pattern[str]) -> bool:
        """One or two letters ("C", "R", "Go") are only a skill in a skills list or as "R ile"."""
        if ascii_fold(name).strip() in self._skill_items:
            return True
        used = re.compile(
            pattern.pattern + r"\s+(?:ile|dilinde|diliyle|programlama|language|programming)\b"
        )
        return any(used.search(sentence) and not neg for sentence, neg in self._sentences)

    def states(self, name: str) -> bool:
        """Strict check (E30): ``name`` is a skills-list item or sits in a positive pattern."""
        pattern = _phrase(name)
        if self._trusted:  # the bank's own words, one per line
            return self.mentions(name)
        if len(ascii_fold(name).strip()) <= SHORT_NAME:
            if ascii_fold(name).strip() in self._skill_items:
                return True
            return self._short_name_stated(name, pattern)
        if any(pattern.search(item) and not _without(pattern, item) for item in self._skill_items):
            return True
        return any(_positive(pattern, sentence) for sentence, neg in self._prose if not neg)


def _list_items(parts: list[str]) -> list[str]:
    """Items of a list line with several items: a qualifier takes only its own item
    ("Rust (planlanan)"), or the item before it ("Rust | Deneyimsiz"), never the whole line."""
    items: list[str] = []
    for part in parts:
        bare = re.sub(r"\(.*?\)", "", part).strip(" \t.:-•–—*▪●◦·")
        if not bare or bare in {"hayir", "no"}:
            if items:
                items.pop()  # "Rust | --": the mark belongs to the item before it
        elif _is_negated(part):
            if bare == part.strip(" \t.:-•–—*▪●◦·"):  # no parenthesis: not just a note on the item
                if len(bare.split()) == 1:
                    if items:
                        items.pop()
                else:
                    items.clear()  # "Rust ogrenmek istiyorum": as before, the line gives nothing
        else:
            items.extend(item.strip() for item in _ITEM_SPLIT.split(bare) if item.strip())
    return items


def _without(pattern: re.Pattern[str], sentence: str) -> bool:
    """The skill carries "-sız" ("Docker'sız"): it is the thing done without."""
    return re.search(pattern.pattern + _SIZ, sentence.replace("’", "'")) is not None


def _positive(pattern: re.Pattern[str], sentence: str) -> bool:
    """The skill sits in "X ile ...", "X kullanarak", "X'te ...", "using X" (no bare mention)."""
    sentence = sentence.replace("’", "'")
    if _without(pattern, sentence):
        return False
    return (
        re.search(pattern.pattern + _POSITIVE_AFTER, sentence) is not None
        or re.search(_POSITIVE_BEFORE + pattern.pattern, sentence) is not None
    )


SHORT_NAME = 2
MIN_SUMMARY_PARAGRAPH = 15
MAX_SUMMARY_LINES = 8
_KNOWN_HEADS = _SKILL_HEADS | _OTHER_HEADS

_LINE_HYPHEN = re.compile(
    r"(?<=\w)-[ \t]*\r?\n[ \t]*(?=[a-zçğıöşü])"
    r"|(?<=[A-ZÇĞİÖŞÜ])-[ \t]*\r?\n[ \t]*(?=[A-ZÇĞİÖŞÜ])"  # "SİS-" / "TEMLERİ" in capitals
)


def _wide_text(raw_text: str, summary: str, reference_marks: Sequence[str]) -> str:
    """Normalized words of all usable lines, headings in capitals included (education lookup)."""
    section = "other"
    kept: list[str] = []
    lines = _LINE_HYPHEN.sub("", raw_text).splitlines()
    in_summary = _summary_lines(lines, summary)
    for number, line in enumerate(lines):
        kind = _heading_kind(line, section)
        if kind is not None:
            section = kind
            if kind == "skip" or ascii_fold(line.strip().rstrip(":").strip()) in _KNOWN_HEADS:
                continue  # a known heading ("Bilgisayar Becerileri") is no text of the CV
        folded = ascii_fold(line)
        if (
            section == "skip"
            or not folded.strip()
            or number in in_summary
            or (len(folded.strip()) >= 15 and folded.strip() in summary)
            or any(mark in folded for mark in reference_marks)
        ):
            continue
        kept.append(normalize(line))
    return " " + " ".join(part for part in kept if part) + " "


def _summary_lines(lines: list[str], summary: str) -> set[int]:
    """Lines that together (2 to 8 in a row) are a piece of the summary, each one short or not."""
    found: set[int] = set()
    folded = [ascii_fold(line.strip()) for line in lines]
    for start in range(len(lines)):
        if not folded[start]:
            continue
        for end in range(start + 2, min(start + MAX_SUMMARY_LINES, len(lines)) + 1):
            if not folded[end - 1]:
                break
            joined = " ".join(folded[start:end])
            if len(joined) >= MIN_SUMMARY_PARAGRAPH and joined in summary:
                found.update(range(start, end))
    return found


@dataclass(frozen=True, slots=True)
class DerivedRows:
    """The rows of one CV and how many lines were left out (and why).

    ``cv`` is the CV reduced to what the text states: the one the rows and the approval are
    made from (``apply_approval(derived.cv, ids)``).
    """

    rows: list[EvidenceRow]
    dropped_unverified: int
    dropped_personal: int
    cv: CV
    unfound_fields: list[UnfoundField] = dc_field(default_factory=list)  # F3-AC-69


# --- labels and evidence: shared with ``apply_approval`` -------------------------------


_VALID_DATE = re.compile(r"\d{4}(?:-\d{2})?|Present")


def clean_date(value: str | None) -> str | None:
    """A date only if it has the form the CV schema produces (YYYY, YYYY-MM, Present)."""
    return value if value and _VALID_DATE.fullmatch(value) else None


def _dates(start: str | None, end: str | None) -> str:
    return " – ".join(part for part in (clean_date(start), clean_date(end)) if part)


def _with_dates(label: str, start: str | None, end: str | None) -> str:
    dates = _dates(start, end)
    return f"{label}{SEPARATOR}{dates}" if dates else label


def _join(*parts: str | None) -> str:
    return SEPARATOR.join(part for part in parts if part)


def work_heading(job: WorkExperience) -> tuple[str, str]:
    label = _join(job.job_title, job.company)
    return label, _with_dates(label, job.start_date, job.end_date)


def project_heading(project: Project) -> tuple[str, str]:
    return project.name, _with_dates(project.name, project.start_date, project.end_date)


def education_heading(edu: Education, degree: str | None, field: str | None) -> tuple[str, str]:
    label = _join(edu.institution, degree, field)
    return label, _with_dates(label, edu.start_date, edu.end_date)


def leadership_heading(role: LeadershipRole) -> tuple[str, str]:
    label = _join(role.role, role.organization)
    return label, _with_dates(label, role.start_date, role.end_date)


def language_evidence(name: str, proficiency: str | None) -> str:
    return f"{name} ({proficiency})" if proficiency else name


def bullet_pool(cv: CV) -> list[str]:
    """Bullets that can serve as the sentence of a skill (work, project, leadership)."""
    bullets = [b for job in cv.work_experience for b in job.bullet_points]
    bullets += [b for project in cv.projects for b in project.bullet_points]
    bullets += [b for role in cv.leadership_and_volunteering for b in role.bullet_points]
    return [bullet for bullet in bullets if not is_personal(bullet)]


def evidence_for(name: str, bullets: Iterable[str]) -> str:
    """The first clean bullet (never a negation or an intent) naming ``name``, else the name."""
    pattern = _phrase(name)
    for bullet in bullets:
        if len(bullet) > MAX_EVIDENCE:
            continue  # a text is never cut to fit (E30): too long to be shown whole
        folded = ascii_fold(bullet)
        clean = [
            clause for clause in _clauses(folded)
            if pattern.search(clause) and not _is_negated(clause) and not _without(pattern, clause)
        ]
        if pattern.search(folded) and not _is_negated(folded) and clean:
            return bullet
    return name


def education_variants(edu: Education) -> list[tuple[str | None, str | None]]:
    """(degree, field) combinations, most complete first; the ones without any identity left out."""
    options = [
        (edu.degree, edu.field_of_study),
        (edu.degree, None),
        (None, edu.field_of_study),
        (None, None),
    ]
    seen: set[tuple[str | None, str | None]] = set()
    variants: list[tuple[str | None, str | None]] = []
    for degree, field in options:
        if (degree, field) in seen or not (edu.institution or degree or field):
            continue
        seen.add((degree, field))
        variants.append((degree, field))
    return variants


# --- derivation --------------------------------------------------------------------------


class _Counts:
    def __init__(self) -> None:
        self.unverified = 0
        self.personal = 0
        # Fields of study the text does not state (F3-AC-69): shown to the candidate, never kept.
        self.unfound: list[UnfoundField] = []


def _texts(texts: Iterable[str], source: Source, counts: _Counts) -> list[str]:
    """The texts that are clean, whole and stated; the others are counted and left out."""
    kept: list[str] = []
    for text in texts:
        if is_personal(text):
            counts.personal += 1
        elif len(text) > MAX_EVIDENCE or not source.contains(text):
            counts.unverified += 1
        else:
            kept.append(text)
    return kept


def _heading_ok(label: str, evidence: str, parts: Sequence[str], source: Source, counts: _Counts,
                children: int) -> bool:  # fmt: skip
    """Whether a heading (job, project, role...) is clean and its words are in the text."""
    if not label:
        return False
    if is_personal(label) or is_personal(evidence):
        counts.personal += 1
        return False
    if (
        len(label) > MAX_LABEL
        or len(evidence) > MAX_EVIDENCE
        or not all(source.contains(part, negation=False) for part in parts)
    ):
        counts.unverified += 1 + children
        return False
    return True


def _strict(
    names: Iterable[str], source: Source, counts: _Counts, *, skill: bool = False
) -> list[str]:
    kept: list[str] = []
    for name in names:
        if is_personal(name):
            counts.personal += 1
        elif len(name) > MAX_LABEL or not (source.states(name) if skill else source.mentions(name)):
            counts.unverified += 1
        else:
            kept.append(name)
    return kept


def _dated(entry: Any, source: Source) -> dict[str, str | None]:
    return {"start_date": source.date(entry.start_date), "end_date": source.date(entry.end_date)}


def verified_cv(cv: CV, source: Source, counts: _Counts) -> CV:
    """``cv`` reduced to what the text states, whole and clean (counts what was left out)."""
    data: dict[str, Any] = {
        "skills": {
            "technical_skills": _strict(cv.skills.technical_skills, source, counts, skill=True),
            "soft_skills": _strict(cv.skills.soft_skills, source, counts, skill=True),
            "categories": [],  # a category name is nothing the text states
        },
        "languages": [],
        "work_experience": [],
        "projects": [],
        "education": [],
        "certifications": [],
        "leadership_and_volunteering": [],
    }

    for language in cv.languages:
        if not _strict([language.name], source, counts):
            continue
        entry: dict[str, Any] = {"name": language.name}
        if language.proficiency:
            level = language.proficiency
            if not is_personal(level) and source.level_stated(language.name, level):
                entry["proficiency"] = level
            else:
                counts.unverified += 1  # a level the text does not write there is not kept
        data["languages"].append(entry)

    for job in cv.work_experience:
        label, evidence = work_heading(job)
        parts = [part for part in (job.job_title, job.company) if part]
        dated = _dated(job, source)
        evidence = _with_dates(label, dated["start_date"], dated["end_date"])
        if _heading_ok(label, evidence, parts, source, counts, len(job.bullet_points)):
            data["work_experience"].append(
                job.model_dump(include={"company", "job_title"})
                | dated
                | {"bullet_points": _texts(job.bullet_points, source, counts)}
            )

    for project in cv.projects:
        dated = _dated(project, source)
        label, evidence = (
            project.name,
            _with_dates(project.name, dated["start_date"], dated["end_date"]),
        )
        texts = ([project.description] if project.description else []) + project.bullet_points
        if _heading_ok(label, evidence, [project.name], source, counts, len(texts)):
            entry = {"name": project.name} | dated
            if project.description and _texts([project.description], source, counts):
                entry["description"] = project.description
            entry["bullet_points"] = _texts(project.bullet_points, source, counts)
            entry["technologies"] = _strict(project.technologies, source, counts, skill=True)
            data["projects"].append(entry)
        else:
            counts.unverified += len(project.technologies)

    for edu in cv.education:
        _verified_education(data, edu, source, counts)

    for cert in cv.certifications:
        if _strict([cert.name], source, counts):
            data["certifications"].append({"name": cert.name, "date": source.date(cert.date)})

    for role in cv.leadership_and_volunteering:
        label, evidence = leadership_heading(role)
        parts = [part for part in (role.role, role.organization) if part]
        dated = _dated(role, source)
        evidence = _with_dates(label, dated["start_date"], dated["end_date"])
        if _heading_ok(label, evidence, parts, source, counts, len(role.bullet_points)):
            data["leadership_and_volunteering"].append(
                role.model_dump(include={"organization", "role"})
                | dated
                | {"bullet_points": _texts(role.bullet_points, source, counts)}
            )

    return CV.model_validate(data)


def _verified_education(
    data: dict[str, Any], edu: Education, source: Source, counts: _Counts
) -> None:
    def stated(text: str) -> bool:
        return source.contains(text, negation=False) or source.contains_wide(text)

    def reportable(text: str | None) -> bool:
        return bool(text) and len(text or "") <= MAX_LABEL and not is_personal(text or "")

    if edu.institution and not stated(edu.institution):
        counts.unverified += 1 + len(edu.highlights)
        field = edu.field_of_study
        if field and not stated(field) and reportable(field):
            counts.unfound.append(UnfoundField(name=field, education_row_id=None))
        return
    degree, field_of_study = edu.degree, edu.field_of_study
    if degree and not stated(degree):
        counts.unverified += 1
        degree = None
    unfound = None
    if field_of_study and not stated(field_of_study):
        counts.unverified += 1
        if len(field_of_study) <= MAX_LABEL and not is_personal(field_of_study):
            unfound = field_of_study
        field_of_study = None
    if not (edu.institution or degree or field_of_study):
        counts.unverified += len(edu.highlights)
        if unfound:
            counts.unfound.append(UnfoundField(name=unfound, education_row_id=None))
        return
    dated = _dated(edu, source)
    label = _join(edu.institution, degree, field_of_study)
    evidence = _with_dates(label, dated["start_date"], dated["end_date"])
    kept = _heading_ok(label, evidence, [], source, counts, len(edu.highlights))
    if unfound:
        counts.unfound.append(
            UnfoundField(
                name=unfound,
                education_row_id=row_id("education", label, evidence) if kept else None,
            )
        )
    if not kept:
        return
    data["education"].append(
        {"institution": edu.institution, "degree": degree, "field_of_study": field_of_study}
        | dated
        | {"highlights": _texts(edu.highlights, source, counts)}
    )


def _rows(cv: CV) -> list[EvidenceRow]:
    """The rows of a CV that is already verified and clean."""
    rows: list[EvidenceRow] = []
    seen: set[str] = set()

    def add(section: EvidenceSection, label: str, evidence: str, parent: str | None = None) -> str:
        rid = row_id(section, label, evidence)
        if rid not in seen:
            seen.add(rid)
            rows.append(
                EvidenceRow(id=rid, section=section, label=label, evidence=evidence, parent=parent)
            )
        return rid

    pool = bullet_pool(cv)
    for name in cv.skills.technical_skills:
        add("skill", name, evidence_for(name, pool))
    for name in cv.skills.soft_skills:
        add("soft_skill", name, evidence_for(name, pool))
    for language in cv.languages:
        add("language", language.name, language_evidence(language.name, language.proficiency))

    for job in cv.work_experience:
        label, evidence = work_heading(job)
        hid = add("work", label, evidence)
        for text in job.bullet_points:
            add("work_bullet", label, text, hid)

    for project in cv.projects:
        label, evidence = project_heading(project)
        hid = add("project", label, evidence)
        for text in ([project.description] if project.description else []) + project.bullet_points:
            add("project_bullet", label, text, hid)
        for technology in project.technologies:
            add("technology", technology, evidence_for(technology, project.bullet_points), hid)

    for edu in cv.education:
        label, evidence = education_heading(edu, edu.degree, edu.field_of_study)
        hid = add("education", label, evidence)
        for text in edu.highlights:
            add("education_highlight", label, text, hid)

    for cert in cv.certifications:
        add("certification", cert.name, cert.name)

    for role in cv.leadership_and_volunteering:
        label, evidence = leadership_heading(role)
        hid = add("leadership", label, evidence)
        for text in role.bullet_points:
            add("leadership_bullet", label, text, hid)
    return rows


def derive_rows(cv: CV, raw_text: str, *, trusted: bool = False) -> DerivedRows:
    """The rows the candidate can approve; ``raw_text`` is what the CV was read from."""
    counts = _Counts()
    clean = verified_cv(cv, Source(raw_text, cv, trusted=trusted), counts)
    return DerivedRows(_rows(clean), counts.unverified, counts.personal, clean, counts.unfound)

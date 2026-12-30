"""The departments of "... bölümlerinden mezun" are one condition, met by any of them.

"Üniversitelerin Endüstri, Bilgisayar veya Yazılım Mühendisliği, İşletme vb. bölümlerinden mezun"
was read as the mandatory skill "Bilgisayar Mühendisliği": the other departments were lost, and a
graduate of one of them lost points. When the reading names a department of such a line, the whole
list of the line becomes the field of study, and none of its departments stays a skill (unless a
line that is not about education asks for it too).

Only a reading that already names one of the departments is touched: nothing is added to a posting
because of a sentence alone. Deterministic: no model and no network.
"""

import re

from app.core.text import ascii_fold
from app.schemas.job_posting import FieldOfStudy, JobPosting
from app.services.job_posting.sections import split_sections

_END = re.compile(r"\b(?:bolum\w*|fakulte\w*|lisans\w*|mezun\w*)")
_OPEN = re.compile(r"\b(?:vb|vs|benzer\w*|ilgili|gibi)\b\.?")
_START = re.compile(r"^.*\b(?:universite\w*|fakulte\w*)\s+")
_SPLIT = re.compile(r",|/|\s(?:veya|ya da|ve)\s")
_PLUS = re.compile(r"\btercih")
_ENGINEERING = "muhendisligi"
# Names that are half of "... Mühendisliği" in a list. "Matematik" is a department by itself.
_ENGINEERING_KINDS = frozenset(
    {
        "bilgisayar", "yazilim", "endustri", "elektrik", "elektronik", "elektrik-elektronik",
        "makine", "insaat", "mekatronik", "haberlesme", "otomotiv", "biyomedikal", "cevre",
    }
)  # fmt: skip
_MAX_WORDS = 4


def _departments(line: str) -> tuple[list[tuple[str, str]], bool]:
    """The departments a line lists before "bölümlerinden mezun", as (written, whole name), and
    whether others count."""
    plain = ascii_fold(line)
    if len(plain) != len(line):  # the places below would not be those of the line
        return [], False
    end = _END.search(plain, (_START.match(plain) or re.match("", plain)).end())  # type: ignore[union-attr]
    if end is None or "mezun" not in plain:
        return [], False
    begin = _START.match(plain[: end.start()])
    start = begin.end() if begin else 0
    part, listed = line[start : end.start()], plain[start : end.start()]
    is_open = False
    opening = _OPEN.search(listed)
    if opening is not None:
        is_open, part, listed = True, part[: opening.start()], listed[: opening.start()]
    names: list[str] = []
    place = 0
    for cut in [*_SPLIT.finditer(listed), None]:
        name = part[place : cut.start() if cut else len(part)].strip(" \t-*•.;:")
        place = cut.end() if cut else place
        if name:
            names.append(name)
    if any(len(name.split()) > _MAX_WORDS for name in names):
        return [], False  # a sentence, not a list of names
    folded = [ascii_fold(name) for name in names]
    full: list[tuple[str, str]] = []
    for index, name in enumerate(names):
        later = next((i for i in range(index + 1, len(names)) if _ENGINEERING in folded[i]), None)
        if folded[index] in _ENGINEERING_KINDS and later is not None:
            full.append((name, f"{name} {names[later].split()[-1]}"))
        else:
            full.append((name, name))
    return full, is_open


def join_departments(posting: JobPosting, text: str) -> JobPosting:
    """The posting with the departments of an education line as its field of study."""
    sections = split_sections(text)
    lines = f"{sections.requirements}\n{sections.other}".splitlines()
    study = posting.field_of_study
    skills = [*posting.mandatory_skills, *posting.preferred_skills]
    read = {ascii_fold(name) for name in (*skills, *(study.fields if study else ()))}
    for number, line in enumerate(lines):
        names, is_open = _departments(line)
        keys = {ascii_fold(form) for pair in names for form in pair}
        if not keys & read:
            continue
        elsewhere = [ascii_fold(other) for i, other in enumerate(lines) if i != number]

        def only_here(skill: str, keys: set[str] = keys, rest: list[str] = elsewhere) -> bool:
            key = ascii_fold(skill)
            return key in keys and not any(key in other for other in rest)

        fields = list(study.fields) if study else []
        have = {ascii_fold(name) for name in fields}
        fields += [name for raw, name in names if not {ascii_fold(raw), ascii_fold(name)} & have]
        joined = FieldOfStudy(
            fields=fields,
            related_accepted=is_open or (study is not None and study.related_accepted),
            required=study.required if study else _PLUS.search(ascii_fold(line)) is None,
        )
        return JobPosting.model_validate(
            posting.model_dump()
            | {
                "mandatory_skills": [s for s in posting.mandatory_skills if not only_here(s)],
                "preferred_skills": [s for s in posting.preferred_skills if not only_here(s)],
                "field_of_study": joined.model_dump(),
            }
        )
    return posting

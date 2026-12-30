"""Two headings that stand over each other's list are put right before the posting is read.

A real posting had what the person will do under "Genel Nitelikler" and what the person must be
under "Görev ve Sorumluluklar". Read as written, every real requirement is "only a duty". The
headings change places only when both lists clearly say so: most lines under the requirements end
like a task ("... hazırlamak,") and most lines under the duties end like a condition ("... mezun,").
Turkish only: the endings are what tells the two apart. No model and no network.
"""

import re

from app.core.text import ascii_fold
from app.services.job_posting.sections import SectionKind, _heading_kind

_TASK = re.compile(r"(?:mek|mak)$")
# "bilgi sahibi olmak", "Python bilmek": how a condition is written with the same ending.
_BEING = re.compile(r"\b(?:olmak|olmamak|bilmek|tasimak|bulunmamak)$")
_CONDITION = re.compile(
    r"(?:\b(?:sahip|sahibi|mezunu?|guclu|yuksek|gelismis|yatkin|hakim|deneyimli|tecrubeli|ogrencisi"
    r"|olan|bilen|seven)|\w{3,}[ae]bilen)$"
)
_LINES = 10  # what follows a list on the page (menus, the footer) is not asked


def _share(lines: list[str], kind: str) -> float:
    plain = [ascii_fold(line).strip(" .,;:•*-–\t") for line in lines if line.strip()][:_LINES]
    if len(plain) < 3:
        return 0.0
    if kind == "task":
        hits = sum(bool(_TASK.search(line)) and not _BEING.search(line) for line in plain)
    else:
        hits = sum(bool(_CONDITION.search(line)) for line in plain)
    return hits / len(plain)


def put_headings_right(text: str) -> str:
    """The text with its two headings exchanged when each stands over the other's list."""
    lines = text.splitlines()
    headings: list[tuple[int, SectionKind, str]] = []
    for index, line in enumerate(lines):
        found = _heading_kind(line)
        if found is not None:
            headings.append((index, *found))
    duties = [index for index, kind, rest in headings if kind == "duties" and not rest.strip()]
    asked = [index for index, kind, rest in headings if kind == "requirements" and not rest.strip()]
    if len(duties) != 1 or len(asked) != 1:
        return text

    def body(start: int) -> list[str]:
        end = next((index for index, _, _ in headings if index > start), len(lines))
        return lines[start + 1 : end]

    if _share(body(asked[0]), "task") < 0.7 or _share(body(duties[0]), "condition") < 0.7:
        return text
    lines[asked[0]], lines[duties[0]] = lines[duties[0]], lines[asked[0]]
    return "\n".join(lines)

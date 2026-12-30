"""The evidence lines of a saved CV without its raw text (pure).

The rows are derived from the CV alone: the text that stands in for the raw CV is made of the
CV's own words (each on a line of its own), so a part that is in the CV is "stated". Nothing is
added: a row the CV does not hold cannot appear, and the privacy filter keeps contact details out.
"""

from typing import Any

from app.schemas.cv import CV
from app.schemas.evidence import EvidenceRow
from app.services.evidence.rows import derive_rows


def _words(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _words(item)]
    if isinstance(value, list):
        return [text for item in value for text in _words(item)]
    return []


def _own_text(cv: CV) -> str:
    # "ok" keeps a line of capitals ("SQL") from being taken for a heading. A text is one line
    # (a line break inside it would read as a heading); a language and its level share one.
    texts = [f"{lang.name} ({lang.proficiency})" for lang in cv.languages if lang.proficiency]
    texts += _words(cv.model_dump())
    flat = (" ".join(text.split()) for text in texts)
    return "\n".join(f"• ok {text}." for text in flat if text)


def bank_rows(cv: CV) -> list[EvidenceRow]:
    """The evidence rows of the CV, in the order of its sections."""
    return derive_rows(cv, _own_text(cv), trusted=True).rows

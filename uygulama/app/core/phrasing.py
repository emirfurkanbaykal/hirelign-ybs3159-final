"""Small helpers for sentences shown to people, in Turkish or English.

Light on purpose (no model, no numpy): the scoring rationale and the traffic-light messages both
use it.
"""

from collections.abc import Sequence
from typing import Literal

Language = Literal["tr", "en"]

DEFAULT_NAME_LIMIT = 5  # a longer list of names would bury the sentence it is in


def join_names(items: Sequence[str], language: Language, limit: int = DEFAULT_NAME_LIMIT) -> str:
    """``items`` as a comma separated list, shortened after ``limit`` names ("... and 3 more")."""
    shown = ", ".join(items[:limit])
    extra = len(items) - limit
    if extra <= 0:
        return shown
    more = f"ve {extra} tane daha" if language == "tr" else f"and {extra} more"
    return f"{shown} {more}"


def format_number(value: float, language: Language) -> str:
    """A number with at most one decimal; Turkish uses the decimal comma."""
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") if language == "tr" else text

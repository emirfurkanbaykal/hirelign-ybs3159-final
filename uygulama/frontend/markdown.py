"""Text that came from a job posting is shown as text, never as markup.

A skill name is extracted from a posting somebody else wrote. Put into Streamlit's markdown as it
is, it could draw an image (a request to another site), a link, a color directive or a formula.
``escape`` puts a backslash before every character markdown gives a meaning to, so what is shown is
what was written.
"""

import re

MAX_ITEM_CHARS = 200
_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~$:&^@=%\"'/])")
_SPACES = re.compile(r"\s+")


def escape(text: str, *, limit: int = MAX_ITEM_CHARS) -> str:
    """One line of plain text, cut at ``limit`` characters, safe to put in markdown."""
    flat = _SPACES.sub(" ", text).strip()
    if len(flat) > limit:
        flat = flat[: limit - 1].rstrip() + "…"
    return _SPECIAL.sub(r"\\\1", flat)


def bullets(items: list[str]) -> str:
    """A markdown list of plain-text items."""
    return "\n".join(f"- {escape(item)}" for item in items)

"""Text normalization for extracted PDF text.

Pure functions, no PDF library. The goal is *consistent* text, never different
content: wording, numbers, names and Turkish letters are left exactly as written.
"""

import re
import unicodedata

BULLET = "•"

_LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
}

# Zero-width characters, byte order mark and the soft hyphen carry no text.
_INVISIBLE = {"\u200b", "\u200c", "\u200d", "\u200e", "\u200f", "\u2060", "\ufeff", "\u00ad"}

_PRIVATE_USE = re.compile("[\ue000-\uf8ff]")
_MULTI_SPACE = re.compile(r" {2,}")

# Bullet glyphs that may be glued to the text that follows them.
_GLYPH_BULLETS = "•▪●◦‣∙·■□▫○◆◇➢➤►▶▸▹"
_LEADING_GLYPH_BULLET = re.compile(rf"^(?:[{_GLYPH_BULLETS}]|[\ue000-\uf8ff])\s*(?=\S)")
# Dashes and hyphens are only bullets when a space follows ("- text", not "-5").
_LEADING_DASH_BULLET = re.compile(r"^[–—-]\s+(?=\S)")

_CID = re.compile(r"\(cid:\d+\)")


def normalize_text(text: str) -> str:
    """Normalize Unicode and remove characters that carry no text.

    * Unicode NFC (so ``I`` + combining dot becomes ``İ``).
    * Typographic ligatures (``ﬁ``) become plain letters (``fi``).
    * Unusual spaces become a normal space; zero-width characters, the soft hyphen
      and control characters are removed; private-use icon glyphs become a space.
    """
    text = unicodedata.normalize("NFC", text)
    text = "".join(_LIGATURES.get(char, char) for char in text)

    cleaned: list[str] = []
    for char in text:
        if char in _INVISIBLE:
            continue
        category = unicodedata.category(char)
        if category == "Zs" or char == "\t":
            cleaned.append(" ")
        elif char == "\n":
            cleaned.append("\n")
        elif category in {"Cc", "Cs"}:
            continue
        else:
            cleaned.append(char)
    return _PRIVATE_USE.sub(" ", "".join(cleaned))


def normalize_line(line: str) -> str:
    """Normalize one text line: characters, spacing and the leading bullet marker."""
    text = normalize_text(line)
    text = _MULTI_SPACE.sub(" ", text).strip()

    # Private-use glyphs were turned into spaces above; look at the raw line for a
    # leading icon-font bullet (for example Word's Symbol bullet).
    raw_start = unicodedata.normalize("NFC", line).lstrip()
    if raw_start and _PRIVATE_USE.match(raw_start[0]) and text:
        return f"{BULLET} {text}"

    glyph = _LEADING_GLYPH_BULLET.match(text)
    if glyph:
        return f"{BULLET} {text[glyph.end():]}"
    dash = _LEADING_DASH_BULLET.match(text)
    if dash:
        return f"{BULLET} {text[dash.end():]}"
    return text


def readable_char_count(text: str) -> int:
    """Count non-whitespace characters, ignoring unmapped-glyph markers like ``(cid:12)``."""
    return sum(1 for char in _CID.sub("", text) if not char.isspace())


def has_unmapped_glyphs(text: str) -> bool:
    """Return ``True`` if the text contains ``(cid:N)`` markers (glyphs without Unicode mapping)."""
    return _CID.search(text) is not None

"""Tests for the style sheet: A4, serif, no tricks that reorder content, print pagination rules."""

import re
from pathlib import Path

from app.services.rendering.harvard import STYLE_NAME, TEMPLATE_DIR, TEMPLATE_NAME

CSS = (TEMPLATE_DIR / STYLE_NAME).read_text("utf-8")
RULES = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)  # without comments
ROOT = Path(__file__).resolve().parent.parent


def block(selector: str) -> str:
    """The declarations of the first rule whose selector is exactly ``selector``."""
    match = re.search(r"(?:^|\n)" + re.escape(selector) + r"\s*\{([^}]*)\}", RULES)
    assert match, selector
    return match.group(1)


# === isolation ========================================================================


def test_the_template_and_the_style_sheet_live_together_in_the_templates_directory() -> None:
    assert TEMPLATE_DIR == ROOT / "app" / "templates"
    assert sorted(path.name for path in TEMPLATE_DIR.iterdir()) == sorted(
        [STYLE_NAME, TEMPLATE_NAME]
    )


def test_the_style_sheet_is_minimal_vanilla_css() -> None:
    lines = [line for line in RULES.splitlines() if line.strip()]

    assert len(lines) < 120
    for framework in ("tailwind", "bootstrap", "@apply", "var(--"):
        assert framework not in CSS.lower()


# === A4 ===============================================================================


def test_the_page_is_a4_with_margins() -> None:
    page = re.search(r"@page\s*\{([^}]*)\}", RULES)

    assert page and re.search(r"size:\s*A4\s*;", page.group(1))
    assert re.search(r"margin:\s*[\d.]+mm", page.group(1))
    assert len(re.findall(r"@page", RULES)) == 1 and "letter" not in CSS.lower()


# === type =============================================================================


def test_the_type_is_a_web_safe_serif_stack_without_web_fonts() -> None:
    family = re.search(r"font-family:\s*([^;]+);", block("body"))

    assert family
    names = [name.strip().strip('"').lower() for name in family.group(1).split(",")]
    assert {"times new roman", "georgia"} <= set(names) and names[-1] == "serif"
    assert "garamond" not in names  # installed on Windows: text read back from the PDF loses lines
    assert "sans-serif" not in names and "monospace" not in names
    for web_font in ("@font-face", "@import", "url(", "http", "fonts.googleapis"):
        assert web_font not in CSS


# === print pagination =================================================================


def test_an_entry_is_not_split_across_pages() -> None:
    entry = block(".entry")

    assert "break-inside: avoid" in entry and "page-break-inside: avoid" in entry


def test_a_heading_stays_with_what_follows_it() -> None:
    for selector in ("h2", "h3"):
        declarations = block(selector)
        assert "break-after: avoid" in declarations and "page-break-after: avoid" in declarations


def test_a_bullet_point_is_not_split_across_pages() -> None:
    assert "break-inside: avoid" in block("li") and "page-break-inside: avoid" in block("li")


# === what must never be here: tricks that make the picture differ from the text =======


FORBIDDEN = [
    r"(?<![\w-])float\s*:",
    r"(?<![\w-])position\s*:",
    r"display\s*:\s*(grid|flex|inline-flex|inline-grid|table|table-cell|table-row|none)",
    r"(?<![\w-])grid[\w-]*\s*:",
    r"(?<![\w-])flex[\w-]*\s*:",
    r"(?<![\w-])columns?\s*:",
    r"(?<![\w-])column-[\w-]+\s*:",
    r"(?<![\w-])order\s*:",
    r"(row|column)-reverse",
    r"(?<![\w-])transform\s*:",
    r"(?<![\w-])direction\s*:",
    r"(?<![\w-])writing-mode\s*:",
    r"background(-image)?\s*:[^;]*(url|gradient)",
    r"::?(before|after)",
    r"(?<![\w-])content\s*:",
    r"(?<![\w-])visibility\s*:\s*hidden",
    r"@media\s+print",
]


def test_nothing_reorders_hides_or_decorates_the_content() -> None:
    for pattern in FORBIDDEN:
        assert not re.search(pattern, RULES, flags=re.I), pattern


def test_the_only_media_rule_centres_the_page_on_a_screen() -> None:
    media = re.findall(r"@media\s+([^{]+)\{", RULES)

    assert [m.strip() for m in media] == ["screen"]

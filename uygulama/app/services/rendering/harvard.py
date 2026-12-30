"""Renders a CV as a Harvard-style, ATS-friendly HTML document with Jinja2.

The template (``app/templates/harvard.html``) and its style sheet (``style.css``) are the whole
design. What they guarantee, and what the tests check:

* **One column**, in the order of the CV: no tables, no grid, no flex, no floats, no columns, no
  positioning, nothing that makes the picture differ from the order of the text in the document.
* **Semantic tags only**: one ``<h1>`` (the name), ``<h2>`` for sections, ``<h3>`` for entries,
  ``<ul>``/``<li>`` for bullet points (also a summary of several points), so a PDF made from it
  has a logical text layer.
* **No graphics**: no images, icons, rating bars or pictures; **no web fonts**, no external file
  of any kind: the style sheet is inlined and the type is a web-safe serif stack.
* **A4 print rules**: ``@page`` is A4 and an entry is not split across pages.
* **Safe**: every value is HTML-escaped (a CV is untrusted text); only ``http(s)`` and ``mailto``
  links are made.
"""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError

from app.core.phrasing import Language
from app.core.rendering import RenderingError
from app.schemas.cv import CV
from app.services.rendering.view import build_view

TEMPLATE_DIR = Path(__file__).resolve().parent.parent.parent / "templates"
TEMPLATE_NAME = "harvard.html"
STYLE_NAME = "style.css"


class HarvardHtmlRenderer:
    """Turns a :class:`CV` into one self-contained HTML document."""

    def __init__(self, template_dir: Path = TEMPLATE_DIR) -> None:
        """Load the template and the style sheet.

        Raises:
            RenderingError: A file is missing, or the style sheet could close its own tag.
        """
        try:
            self._css = (template_dir / STYLE_NAME).read_text(encoding="utf-8")
            self._environment = Environment(
                loader=FileSystemLoader(template_dir),
                autoescape=True,  # a CV is untrusted text: everything is escaped
                undefined=StrictUndefined,  # a misspelled variable is an error, not an empty string
                trim_blocks=True,
                lstrip_blocks=True,
            )
            self._template = self._environment.get_template(TEMPLATE_NAME)
        except (OSError, TemplateError) as error:
            raise RenderingError(f"The CV template could not be loaded: {error}") from error
        if "</style" in self._css.lower():
            raise RenderingError("The style sheet must not contain a closing style tag")

    def render_html(
        self, cv: CV, *, language: Language = "en", include_references: bool = True
    ) -> str:
        """The CV as an HTML document. See :class:`app.core.rendering.CVRenderer`."""
        try:
            view = build_view(cv, language, include_references=include_references)
            return self._template.render(cv=view, css=self._css)
        except TemplateError as error:
            raise RenderingError(f"The CV could not be rendered: {error}") from error

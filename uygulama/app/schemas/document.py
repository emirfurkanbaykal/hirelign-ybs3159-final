"""Result of reading a document (PDF) into plain text."""

from pydantic import BaseModel, ConfigDict


class ExtractedDocument(BaseModel):
    """Text and metadata extracted from one uploaded PDF.

    Attributes:
        pages: Text of every page, in page order (a page without text is ``""``).
        full_text: All pages joined with a blank line between them.
        page_count: Number of pages in the file.
        has_text_layer: ``True`` when the file contains selectable text. Extractors
            that cannot read text (scans) raise an error instead of returning ``False``;
            the field exists so that a future OCR extractor can report it.
        links: URLs found in link annotations (``http``, ``https``, ``mailto``, ``tel``),
            in order of appearance, without duplicates.
        warnings: Human-readable notes about uncertain results (for example an unclear
            column layout or an empty page). Never contains document content.
    """

    model_config = ConfigDict(frozen=True)

    pages: list[str]
    full_text: str
    page_count: int
    has_text_layer: bool
    links: list[str]
    warnings: list[str]

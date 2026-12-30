"""Domain errors of CV rendering."""

from app.core.exceptions import BaseAppException


class RenderingError(BaseAppException):
    """The CV could not be turned into a document (a template or a style sheet is broken)."""

    code = "rendering_error"
    http_status = 500


class PdfEngineUnavailableError(RenderingError):
    """The PDF engine (WeasyPrint and the system libraries it needs) cannot be loaded."""

    code = "pdf_engine_unavailable"
    http_status = 503

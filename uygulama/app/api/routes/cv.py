"""CV routes: upload a PDF, get the structured CV back. Nothing of the CV is stored."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from app.api.dependencies import (
    ConsentedUserDep,
    get_app_settings,
    get_llm_provider,
    get_pdf_extractor,
    get_pdf_renderer,
    get_usage_service,
)
from app.api.quota import require_quota
from app.api.uploads import PartInfo, read_upload
from app.core.config import Settings
from app.core.llm import ILLMProvider
from app.core.pdf import PdfTextExtractor, PdfTooLargeError, PdfUnsupportedTypeError
from app.core.rendering import CVPdfRenderer
from app.schemas.cv import CV
from app.schemas.error import ErrorResponse
from app.schemas.render import RenderRequest
from app.services.cv import build_cv_document_parser
from app.services.usage import UsageService

router = APIRouter(prefix="/api/v1/cv", tags=["cv"])

# A part may say it is a PDF, or say nothing useful (some clients send octet-stream, or no type):
# the content decides then (the ``%PDF-`` signature is checked on the bytes). Anything else it can
# claim to be (an image, a Word file, text) is refused at once.
PDF_MEDIA_TYPES = frozenset({"application/pdf", "application/x-pdf", "application/octet-stream"})

_DESCRIBED_ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Malformed upload, no file, or more than one"},
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    413: {"model": ErrorResponse, "description": "The file is too large, or has too many pages"},
    415: {"model": ErrorResponse, "description": "Not a PDF, or not multipart/form-data"},
    422: {"model": ErrorResponse, "description": "A PDF that cannot be read, or not a CV"},
    502: {"model": ErrorResponse, "description": "The AI model gave no usable answer"},
    503: {"model": ErrorResponse, "description": "The AI model is unavailable"},
}

# The body is read by hand (see app/api/uploads.py), so FastAPI cannot see a file parameter: this
# is what the documentation page needs to offer a file chooser.
_UPLOAD_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {
                            "type": "string",
                            "format": "binary",
                            "description": "The CV, as a PDF.",
                        }
                    },
                }
            }
        },
    }
}


def check_pdf_part(part: PartInfo) -> None:
    """Refuse a file that is not declared as a PDF, before its first byte is read."""
    if not part.filename.lower().endswith(".pdf"):
        raise PdfUnsupportedTypeError(
            "Only PDF files are accepted (the file name must end in .pdf)."
        )
    if part.content_type is not None and part.content_type not in PDF_MEDIA_TYPES:
        raise PdfUnsupportedTypeError("Only PDF files are accepted.")


@router.post(
    "/parse",
    response_model=CV,
    summary="Parse a CV (PDF) into structured data",
    responses=_DESCRIBED_ERRORS,
    openapi_extra=_UPLOAD_BODY,
    dependencies=[Depends(require_quota)],
)
async def parse_cv(
    request: Request,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    extractor: Annotated[PdfTextExtractor, Depends(get_pdf_extractor)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
) -> CV:
    """Upload a CV as a PDF (``multipart/form-data``, field ``file``) and get it back as JSON.

    The file is read into memory and never written anywhere: not to a disk, not to the database.
    Only the cost of the call (the tokens, the time, whether it worked) is recorded for the account.
    """
    limit = int(settings.max_pdf_size_mb * 1024 * 1024)
    upload = await read_upload(
        request,
        max_bytes=limit,
        check_part=check_pdf_part,
        too_large=lambda: PdfTooLargeError(
            f"The PDF is larger than the allowed size of {settings.max_pdf_size_mb:g} MB."
        ),
    )
    async with usage.track("cv_parse", user.id, crm_source="web") as meter:
        parser = build_cv_document_parser(settings, extractor, llm, meter)
        cv = await parser.parse_pdf(upload.data)
    response.headers["Cache-Control"] = "no-store"  # it is a person's CV: no cache keeps it
    return cv


@router.post(
    "/render",
    response_class=Response,
    summary="Render a CV as an ATS-friendly PDF (Harvard template)",
    responses={
        200: {"content": {"application/pdf": {}}, "description": "The CV, as a PDF."},
        401: {"model": ErrorResponse, "description": "Not authenticated"},
        422: {"model": ErrorResponse, "description": "The CV cannot be used"},
        503: {"model": ErrorResponse, "description": "The PDF engine is unavailable"},
    },
)
async def render_cv(
    body: RenderRequest,
    user: ConsentedUserDep,
    renderer: Annotated[CVPdfRenderer, Depends(get_pdf_renderer)],
) -> Response:
    """Turn a CV (JSON) into a PDF. Nothing is stored: the PDF exists only in this answer.

    No model is asked and nothing is metered: it is a template and a converter. The references
    of the CV are printed (as they are) unless ``include_references`` is false.
    """
    del user  # who asks matters only to the guard (a signed-in person who accepted the policy)
    stream = await renderer.render_pdf(
        body.cv, language=body.language, include_references=body.include_references
    )
    return Response(
        content=stream.getvalue(),
        media_type="application/pdf",
        headers={
            "Cache-Control": "no-store",  # it is a person's CV
            "Content-Disposition": 'attachment; filename="cv.pdf"',
        },
    )

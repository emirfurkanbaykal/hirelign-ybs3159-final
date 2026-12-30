"""From the bytes of a PDF to a validated CV: read the PDF (S1-1), parse its text (S1-3).

Everything stays in memory: the PDF is a ``bytes`` object, the text a ``str``, the CV a model.
Nothing here writes a file, opens a database or logs what it reads (a candidate's CV is not
stored anywhere by this application).
"""

from app.core.cv import CVParser
from app.core.pdf import PdfTextExtractor
from app.schemas.cv import CV


class CVDocumentParser:
    """Turns an uploaded PDF into a :class:`~app.schemas.cv.CV`."""

    def __init__(self, extractor: PdfTextExtractor, parser: CVParser) -> None:
        self._extractor = extractor
        self._parser = parser

    async def parse_pdf(self, data: bytes) -> CV:
        """Read ``data`` and extract the CV in it.

        Raises:
            PdfError: The file is not a usable PDF (not a PDF, too large, too many pages,
                encrypted, damaged, or scanned with no text). See :class:`PdfTextExtractor`.
            CVParseError: The text is not a CV, or the model never gave a usable answer.
            LLMError: The model could not be used. See :class:`CVParser`.
        """
        document = await self._extractor.extract(data)
        return await self._parser.parse(document.full_text)

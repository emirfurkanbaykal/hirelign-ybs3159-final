"""Shared pieces of the CV upload tests: an application with an account, a token, a scripted LLM."""

import dataclasses
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI

from app.api.dependencies import get_llm_provider, get_pdf_extractor
from app.core.config import Settings
from app.core.llm import LLMResult
from app.core.llm.base import SchemaT
from app.core.pdf import PdfTextExtractor
from app.main import create_app
from app.schemas.document import ExtractedDocument
from tests.cv_samples import MIXED_LANGUAGE_CV_TEXT, extraction_answer, mixed_language_cv_payload
from tests.fakes import FakeLLMProvider
from tests.pdf_factory import text_pdf
from tests.test_auth_api import auth_settings, seed, token_for

URL = "/api/v1/cv/parse"
INPUT_TOKENS, OUTPUT_TOKENS = 1200, 300  # what every answer of the scripted model says it used
MARKER = "Marker-Secret-Cv-Line-4417"  # a line of the CV that must never be repeated anywhere


class CountingLLM(FakeLLMProvider):
    """The scripted model, now reporting the tokens it used (as the real one does)."""

    async def generate_structured(
        self, *, system: str, user: str, schema: type[SchemaT]
    ) -> LLMResult[SchemaT]:
        result = await super().generate_structured(system=system, user=user, schema=schema)
        return dataclasses.replace(result, input_tokens=INPUT_TOKENS, output_tokens=OUTPUT_TOKENS)


class SpyExtractor:
    """The real PDF reader, which remembers how many times it was asked to read."""

    def __init__(self, inner: PdfTextExtractor) -> None:
        self._inner = inner
        self.reads = 0

    async def extract(self, data: bytes) -> ExtractedDocument:
        self.reads += 1
        return await self._inner.extract(data)


def cv_pdf(extra_line: str | None = None) -> bytes:
    """A real PDF of the sample CV (and, if asked, one more line: a marker to look for)."""
    lines = MIXED_LANGUAGE_CV_TEXT.splitlines()
    return text_pdf([lines + [extra_line] if extra_line else lines])


def good_answer() -> dict[str, object]:
    return extraction_answer(mixed_language_cv_payload())


@dataclasses.dataclass
class Upload:
    app: FastAPI
    settings: Settings
    user_id: uuid.UUID
    token: str
    llm: CountingLLM
    extractor: SpyExtractor

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def make_upload_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *script: object,
    consent: bool = True,
    **settings_update: object,
) -> Upload:
    """An application with a migrated database, one account, a scripted model and a real reader."""
    from app.services.pdf import build_pdf_extractor

    settings = auth_settings(tmp_path, monkeypatch)
    if settings_update:
        settings = settings.model_copy(update=settings_update)
    user_id = seed(settings, "ayse", consent=consent)
    llm = CountingLLM(*(script or (good_answer(),)))  # type: ignore[arg-type]
    extractor = SpyExtractor(build_pdf_extractor(settings))
    app = create_app(settings)
    app.dependency_overrides[get_llm_provider] = lambda: llm
    app.dependency_overrides[get_pdf_extractor] = lambda: extractor
    return Upload(app, settings, user_id, token_for(user_id), llm, extractor)

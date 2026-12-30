"""Shared pieces of the match tests: a model that answers by the kind of question, and an app."""

import asyncio
import dataclasses
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.api.dependencies import get_embedding_provider, get_llm_provider
from app.core.config import Settings
from app.core.llm import ILLMProvider, LLMResult
from app.core.llm.base import SchemaT
from app.main import create_app
from app.schemas.cover_letter import CoverLetterDraft
from app.schemas.job_posting_extraction import JobPostingExtraction
from app.schemas.optimization import OptimizedCV
from app.schemas.requirement_judgment import RequirementVerdictBatch
from app.schemas.skill_normalization import SkillMatchBatch
from tests.cover_letter_samples import draft
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.job_samples import (
    ENGLISH_POSTING_WITH_BOILERPLATE,
    english_posting_answer,
    posting_answer,
)
from tests.optimization_samples import answer_dict, good_answer, sample_cv
from tests.test_auth_api import auth_settings, seed, token_for

ANALYZE = "/api/v1/match/analyze"
OPTIMIZE = "/api/v1/match/optimize"
TOKENS = {
    "JobPostingExtraction": (900, 150),
    "OptimizedCV": (2000, 700),
    "CoverLetterDraft": (1200, 300),
}
COMPANY = "Acme Corp"  # the company of the cover letter the scripted model writes
JOB_TITLE = "Senior Backend Developer"  # the title in the scripted reading of the posting
MARKER = "Marker-Match-Secret-Line-7702"  # a line of the CV or the posting that must never leak

# A posting for the sample CV (Python, FastAPI, PostgreSQL, Docker...): it should score well.
GOOD_JOB_TEXT = ENGLISH_POSTING_WITH_BOILERPLATE
# A posting for something the sample CV is not: React, TypeScript... (grounded in its own text).
FRONTEND_JOB_TEXT = (
    "Frontend Engineer\n\nRequirements\n- Strong React and TypeScript skills\n"
    "- Solid knowledge of CSS and GraphQL\n- At least 5 years of frontend experience\n\n"
    "Nice to have\n- Next.js\n- Figma\n\nWe build the interfaces of a logistics platform and we "
    "are looking for people who care about accessibility, performance and a tidy codebase."
)


# Yellow needs a score of 65-79 without a missing critical skill, and a missing skill always drops
# the score below 65. What does it: a posting that asks for more years than the CV has (5.7).
YELLOW_JOB_TEXT = GOOD_JOB_TEXT.replace("At least 3 years", "At least 7 years")


def yellow_answer() -> dict[str, Any]:
    """The good posting, asking for 7 years of experience: the score falls to 72, yellow."""
    return posting_answer(
        title=JOB_TITLE,
        mandatory=["Python", "FastAPI", "PostgreSQL", "Docker"],
        preferred=["Kubernetes", "AWS"],
        years=7,
    )


def frontend_answer() -> dict[str, Any]:
    return posting_answer(
        title="Frontend Engineer",
        mandatory=["React", "TypeScript", "CSS", "GraphQL"],
        preferred=["Next.js", "Figma"],
        years=5,
    )


class RoutedLLM(ILLMProvider):
    """A model that answers by the schema it is asked for, so the order of calls does not matter.

    ``answers`` maps a schema class to a list of answers (a model, a dict, or an exception); the
    last one is repeated. Every answer reports the tokens of ``TOKENS`` (as a real provider does),
    and ``delay`` makes a call slow.
    """

    def __init__(self, answers: dict[type[BaseModel], list[Any]], *, delay: float = 0.0) -> None:
        self._answers = {schema: list(items) for schema, items in answers.items()}
        self.calls: list[str] = []
        self.prompts: list[tuple[str, str]] = []  # (what was asked for, what was said)
        self._delay = delay

    async def generate_text(self, *, system: str, user: str) -> LLMResult[str]:
        raise AssertionError("no free text is asked for")

    async def generate_structured(
        self, *, system: str, user: str, schema: type[SchemaT]
    ) -> LLMResult[SchemaT]:
        self.calls.append(schema.__name__)
        self.prompts.append((schema.__name__, user))
        if self._delay:
            await asyncio.sleep(self._delay)
        items = self._answers.get(schema)
        if not items:
            raise AssertionError(f"the model was asked for {schema.__name__}: no answer scripted")
        item = items.pop(0) if len(items) > 1 else items[0]
        if isinstance(item, Exception):
            raise item
        content = item if isinstance(item, schema) else schema.model_validate(item)
        tokens = TOKENS.get(schema.__name__, (50, 10))
        return LLMResult(
            content, "fake-model", 1, 5, input_tokens=tokens[0], output_tokens=tokens[1]
        )


def model_answers(
    *,
    job: dict[str, Any] | Exception | None = None,
    tailor: list[Any] | None = None,
    letter: list[Any] | None = None,
) -> dict[type[BaseModel], list[Any]]:
    """The answers of a model that works: a job reading, a tailored CV, a letter.

    Give ``job`` (an answer or an exception), ``tailor`` or ``letter`` (lists) to change one.
    """
    cv = sample_cv()
    return {
        JobPostingExtraction: [job or english_posting_answer()],
        OptimizedCV: tailor or [answer_dict(good_answer(cv))],
        CoverLetterDraft: letter or [draft(company=COMPANY, title=JOB_TITLE).model_dump()],
        SkillMatchBatch: [{"matches": []}],
        RequirementVerdictBatch: [{"verdicts": []}],
    }


def failing_at(stage: str, error: Exception) -> dict[type[BaseModel], list[Any]]:
    """A model that works, except at ``stage`` ("job", "tailor" or "letter"), where it fails."""
    if stage == "job":
        return model_answers(job=error)
    return model_answers(**{stage: [error]})  # type: ignore[arg-type]


@dataclasses.dataclass
class MatchApp:
    app: FastAPI
    settings: Settings
    user_id: uuid.UUID
    token: str
    llm: RoutedLLM
    embeddings: ToyMultilingualEmbedder

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def make_match_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    answers: dict[type[BaseModel], list[Any]] | None = None,
    *,
    delay: float = 0.0,
    consent: bool = True,
    **settings_update: object,
) -> MatchApp:
    """The real application and the real services; only the model and the embeddings are fakes."""
    settings = auth_settings(tmp_path, monkeypatch)
    if settings_update:
        settings = settings.model_copy(update=settings_update)
    user_id = seed(settings, "ayse", consent=consent)
    llm = RoutedLLM(answers if answers is not None else model_answers(), delay=delay)
    embeddings = ToyMultilingualEmbedder()
    app = create_app(settings)
    app.dependency_overrides[get_llm_provider] = lambda: llm
    app.dependency_overrides[get_embedding_provider] = lambda: embeddings
    return MatchApp(app, settings, user_id, token_for(user_id), llm, embeddings)


def cv_json(**changes: Any) -> dict[str, Any]:
    return sample_cv(**changes).model_dump(mode="json")


def analyze_body(job_text: str = GOOD_JOB_TEXT, **changes: Any) -> dict[str, Any]:
    return {"cv": cv_json(), "job_text": job_text} | changes


def failing(error: Exception) -> Callable[[], Exception]:
    return lambda: error

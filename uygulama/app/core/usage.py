"""What a usage log can be counted as: one fixed list, shared by model, schemas and service."""

from dataclasses import dataclass
from typing import Literal, get_args


@dataclass(frozen=True)
class AnalysisSummary:
    """The part of an analysis the CRM gets: the score and standard skill names only (F5, C7)."""

    score: int
    target_position: str | None
    required: tuple[str, ...]
    missing: tuple[str, ...]


UsageOperation = Literal[
    "cv_parse",
    "job_parse",
    "embedding",
    "skill_normalization",
    "optimization",
    "cover_letter",
    "pdf_render",
    "match_analyze",
    "match_optimize",
    "interview_questions",
    "interview_feedback",
]

USAGE_OPERATIONS: tuple[str, ...] = get_args(UsageOperation)


@dataclass
class UsageMeter:
    """What an operation used, as the LLM calls inside it report it (filled in as they finish).

    An answer that was received but rejected counts like a good one, because it was billed. A call
    that got no answer (a timeout, a lost connection, an error status) reports no tokens: the
    meter holds what the provider *said*, never an estimate.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    model: str | None = None
    # What the CRM gets of a finished analysis (score and standard skill names only, F5).
    crm_summary: AnalysisSummary | None = None

    def add(self, *, model: str, input_tokens: int | None, output_tokens: int | None) -> None:
        self.calls += 1
        self.model = model
        self.input_tokens += input_tokens or 0
        self.output_tokens += output_tokens or 0

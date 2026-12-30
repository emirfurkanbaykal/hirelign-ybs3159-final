"""Builds the two match workflows, **for one request**.

The model passed in is the one that counts the tokens of this request (``MeteredLLMProvider``), so
the whole graph is made for the request, and so is the memory of its skill normalizer and its
embedding cache: nothing a candidate's CV contributed stays in the process for the next request.
The one exception is the memory of posting readings (S8-1): it holds what a posting text states and
nothing of any CV. A ``memory`` of the model's decisions is made by the caller for one CV and one
posting (see :mod:`app.services.match.decisions`).
"""

from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.core.skills import SkillNormalizer
from app.services.decision import build_decision_engine
from app.services.job_posting import ReadingCache, build_job_posting_parser
from app.services.judge.memory import DecisionMemory
from app.services.match.analyzer import MatchAnalyzer
from app.services.match.decisions import RememberingNormalizer
from app.services.match.optimizer import MatchOptimizer
from app.services.scoring import build_scoring_service
from app.services.skills import build_skill_normalizer
from app.services.uplift import build_optimization_pipeline


def _normalizer(
    settings: Settings, llm: ILLMProvider, memory: DecisionMemory | None
) -> SkillNormalizer:
    inner = build_skill_normalizer(settings, llm)
    return inner if memory is None else RememberingNormalizer(inner, memory)


def build_match_analyzer(
    settings: Settings,
    llm: ILLMProvider,
    embedding_provider: EmbeddingProvider,
    *,
    posting_cache: ReadingCache | None = None,
    memory: DecisionMemory | None = None,
) -> MatchAnalyzer:
    """Job parser, normalizer, scoring engine and decision engine, around ``llm``.

    ``posting_cache`` is the one thing shared between requests: how a posting text was read (it
    holds no CV). ``memory`` is filled with what the model decides.
    """
    return MatchAnalyzer(
        build_job_posting_parser(settings, llm, cache=posting_cache),
        _normalizer(settings, llm, memory),
        build_scoring_service(settings, embedding_provider, llm, memory=memory),
        build_decision_engine(settings),
    )


def build_match_optimizer(
    settings: Settings,
    llm: ILLMProvider,
    embedding_provider: EmbeddingProvider,
    *,
    memory: DecisionMemory | None = None,
) -> MatchOptimizer:
    """The gate and the optimization pipeline, sharing one normalizer and one scoring engine.

    ``memory`` holds what the model decided when the same CV and posting were analyzed.
    """
    normalizer = _normalizer(settings, llm, memory)
    scoring = build_scoring_service(settings, embedding_provider, llm, memory=memory)
    pipeline = build_optimization_pipeline(
        settings, llm, embedding_provider=embedding_provider, normalizer=normalizer, scoring=scoring
    )
    return MatchOptimizer(normalizer, scoring, build_decision_engine(settings), pipeline)

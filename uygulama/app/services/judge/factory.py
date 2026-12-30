"""Builds the requirement judge from application settings."""

from app.core.config import Settings
from app.core.llm import ILLMProvider
from app.core.matching import RequirementJudge
from app.services.judge.judge import LLMRequirementJudge
from app.services.judge.memory import DecisionMemory


def build_requirement_judge(
    settings: Settings, llm: ILLMProvider, memory: DecisionMemory | None = None
) -> RequirementJudge | None:
    """The judge around ``llm``, or ``None`` when ``MATCH_JUDGE_ENABLED`` is off."""
    if not settings.match_judge_enabled:
        return None
    return LLMRequirementJudge(
        llm,
        max_requirements=settings.match_judge_max_requirements,
        max_skills=settings.match_judge_max_skills,
        memory=memory,
    )

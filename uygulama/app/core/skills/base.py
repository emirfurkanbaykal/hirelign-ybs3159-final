"""Interfaces of the skill normalization domain."""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.skill import Skill


@runtime_checkable
class SkillNormalizer(Protocol):
    """Turns skills as written into skills with a canonical form."""

    async def normalize(self, skills: Sequence[str]) -> list[Skill]:
        """Normalize ``skills``; the result has one :class:`Skill` per input, in order.

        Equal canonical forms mean the same skill (translations, abbreviations and spelling
        variants resolve to one form); similar but different skills stay apart; a skill that
        is not recognized is kept as it is (lowercased), never dropped or replaced.

        Raises:
            ValueError: A skill is blank (the parsers never produce one).
        """
        ...


@runtime_checkable
class NormalizedCVParser(Protocol):
    """Parses CV text and normalizes the skills of the result."""

    async def parse(self, text: str) -> NormalizedCV:
        """Parse like :class:`~app.core.cv.CVParser` and add the canonical skills.

        Raises:
            CVParseError: Like the CV parser it wraps.
            LLMError: Like the CV parser it wraps. A failure of the normalization step itself
                never raises: the skills are then kept as written.
        """
        ...


@runtime_checkable
class NormalizedJobPostingParser(Protocol):
    """Parses job posting text and normalizes the skills of the result."""

    async def parse(self, text: str) -> NormalizedJobPosting:
        """Parse like :class:`~app.core.job_posting.JobPostingParser` and add canonical skills.

        Raises:
            JobPostingParseError: Like the job posting parser it wraps.
            LLMError: Like the job posting parser it wraps.
        """
        ...

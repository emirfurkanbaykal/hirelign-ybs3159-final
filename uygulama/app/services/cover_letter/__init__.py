"""Cover letters: ``build_cover_letter_service`` (generate, validate, retry, fall back)."""

from app.services.cover_letter.checks import check_draft
from app.services.cover_letter.context import build_brief, normalize_company, strongest_skills
from app.services.cover_letter.factory import build_cover_letter_service
from app.services.cover_letter.generator import LLMCoverLetterGenerator
from app.services.cover_letter.prompts import LETTER_SYSTEM_PROMPT, PROMPT_VERSION
from app.services.cover_letter.service import CoverLetterService
from app.services.cover_letter.template import assemble, fallback_paragraphs

__all__ = [
    "LETTER_SYSTEM_PROMPT",
    "PROMPT_VERSION",
    "CoverLetterService",
    "LLMCoverLetterGenerator",
    "assemble",
    "build_brief",
    "build_cover_letter_service",
    "check_draft",
    "fallback_paragraphs",
    "normalize_company",
    "strongest_skills",
]

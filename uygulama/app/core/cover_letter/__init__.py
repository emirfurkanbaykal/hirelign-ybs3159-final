"""Cover letter domain contract: interfaces only. No LLM or provider code here."""

from app.core.cover_letter.base import CoverLetterGenerator, CoverLetterWriter

__all__ = ["CoverLetterGenerator", "CoverLetterWriter"]

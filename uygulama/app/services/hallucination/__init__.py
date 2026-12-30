"""The hallucination validator (``build_hallucination_validator``)."""

from app.services.hallucination.claims import claimed_cv
from app.services.hallucination.factory import build_hallucination_validator
from app.services.hallucination.validator import HallucinationValidator

__all__ = ["HallucinationValidator", "build_hallucination_validator", "claimed_cv"]

"""Decision domain contract: interface and errors. Pure, no I/O."""

from app.core.decision.base import DecisionMaker
from app.core.decision.errors import DecisionError, InvalidScoreError

__all__ = ["DecisionError", "DecisionMaker", "InvalidScoreError"]

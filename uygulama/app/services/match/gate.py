"""May a CV be tailored to a posting? Yes, in every band: the person decides (R8)."""

from app.schemas.decision import DecisionResult


def optimization_allowed(decision: DecisionResult) -> bool:
    """Always true: the bands are labels, none of them locks the tailored CV.

    The field stays in the answers because the clients read it. (The flag
    ``DecisionResult.optimization_unlocked`` is true for green alone: it says "highlighted", not
    "allowed".)
    """
    return True

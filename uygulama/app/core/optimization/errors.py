"""Domain errors of CV optimization."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.core.exceptions import BaseAppException


class OptimizationError(BaseAppException):
    """Base class: the CV could not be tailored to the job posting."""

    code = "optimization_error"
    http_status = 500


class RuleViolationError(OptimizationError):
    """The model's answer breaks a rule of the optimization prompt (structure, tone, numbers...).

    ``problems`` lists every broken rule for the retry message to the model. They can name content
    of the CV, so the message itself only counts them.
    """

    code = "optimization_rule_violation"
    http_status = 502

    def __init__(self, problems: Sequence[str]) -> None:
        if not problems:
            raise ValueError("a RuleViolationError needs at least one problem")
        self.problems = tuple(problems)
        super().__init__(f"The model's answer breaks {len(self.problems)} rule(s) of the prompt.")


FabricationKind = Literal[
    "skill",
    "tool",
    "term",
    "company",
    "job_title",
    "date",
    "number",
    "location",
    "contact",
    "education",
    "certification",
    "language",
    "project",
]

MAX_LISTED_IN_MESSAGE = 20


def kind_counts(items: Sequence["FabricatedItem"]) -> str:
    """How many items of each kind, for a log line: ``number=2,tool=1`` (sorted by kind).

    A log line says what kind of thing the model made up and how many, never what it was: the
    words are the person's own (or the model's guess about them) and stay out of the logs.
    """
    counts: dict[str, int] = {}
    for item in items:
        counts[item.kind] = counts.get(item.kind, 0) + 1
    return ",".join(f"{kind}={counts[kind]}" for kind in sorted(counts))


MAX_FEEDBACK_LINES = 15


@dataclass(frozen=True, slots=True)
class FabricatedItem:
    """One thing the optimized CV states that the original CV does not.

    Attributes:
        kind: What it is: a ``skill`` of a skill list, a ``tool`` or ``term`` named in a
            sentence, a ``company``, a ``job_title``, a ``date``, a ``number``...
        value: The exact word or phrase, as the optimized CV writes it.
        where: Where it is (``work_experience[1].bullet_points[0]``, ``skills.soft_skills``).
        expected: For a changed value, what the original CV says (never shown in the error
            message, only in the feedback for the model).
    """

    kind: FabricationKind
    value: str
    where: str
    expected: str | None = None

    def describe(self) -> str:
        """``tool 'Kafka' (work_experience[0].bullet_points[1])``."""
        return f"{self.kind} '{self.value}' ({self.where})"

    def instruction(self) -> str:
        """What to tell the model to fix (it is told exactly what it made up)."""
        if self.expected is not None:
            return (
                f"{self.where}: you changed the {self.kind} '{self.value}'; the original is "
                f"'{self.expected}'. Use the original."
            )
        return (
            f"{self.where}: you hallucinated the {self.kind} '{self.value}', which is not in the "
            "original CV. Remove it, or use only wording the original CV already contains."
        )


class HallucinationError(OptimizationError):
    """The optimized CV states something the original CV does not.

    ``fabricated`` lists every item; the message names the exact words and phrases so a retry can
    tell the model what to fix. The message holds only what the model made up (by definition not
    in the original CV), never the original's own content.
    """

    code = "hallucination_detected"
    http_status = 502

    def __init__(self, fabricated: Sequence[FabricatedItem]) -> None:
        if not fabricated:
            raise ValueError("a HallucinationError needs at least one fabricated item")
        self.fabricated = tuple(fabricated)
        shown = [item.describe() for item in self.fabricated[:MAX_LISTED_IN_MESSAGE]]
        extra = len(self.fabricated) - MAX_LISTED_IN_MESSAGE
        if extra > 0:
            shown.append(f"and {extra} more")
        super().__init__(
            "The optimized CV contains information that is not in the original CV: "
            + "; ".join(shown)
            + "."
        )

    def feedback(self) -> list[str]:
        """One instruction per fabricated item, for the retry message to the model."""
        return [item.instruction() for item in self.fabricated[:MAX_FEEDBACK_LINES]]

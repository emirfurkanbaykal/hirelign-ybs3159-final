"""What the model decided when a CV was scored against a posting, kept with the saved posting.

Asked again, a model answers a little differently, so the same CV and posting had one score when
they were analyzed and another when the tailored CV was made. These decisions hold names of the
CV's skills: they live only in the sealed body of the saved postings and in the short memory of
analyses, and are never shown by the lists or logged. Dataclasses, not models: they are no part
of the API contract.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class ComparedNames:
    """Requirements the judge was asked about, all with the same skills of the CV."""

    requirements: list[str]
    skills: list[str]


@dataclass(frozen=True, slots=True)
class SavedDecisions:
    """The model's decisions, and what they are valid for.

    Attributes:
        cv_version: The version of the exact CV that was scored (``bank_version``).
        basis: A digest of the posting, the models, the prompts and the limits.
        standard_names: Skill as written -> the standard name the model gave it, or ``None``.
        met: Requirement -> the CV skill that meets it.
        compared: What the judge was asked about (a requirement not in ``met`` was left open).
    """

    cv_version: str
    basis: str
    standard_names: dict[str, str | None] = field(default_factory=dict)
    met: dict[str, str] = field(default_factory=dict)
    compared: list[ComparedNames] = field(default_factory=list)

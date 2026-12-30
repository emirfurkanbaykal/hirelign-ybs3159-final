"""What the model decided while one CV is scored, and its form for keeping (names, never logged)."""

from collections import defaultdict
from dataclasses import dataclass, field

from app.schemas.decisions import ComparedNames, SavedDecisions


@dataclass(slots=True)
class DecisionMemory:
    """The decisions of one request. It starts empty, or from those of an earlier analysis."""

    met: dict[str, str] = field(default_factory=dict)  # requirement -> the CV skill's canonical
    compared: dict[str, set[str]] = field(default_factory=dict)  # requirement -> skills asked about
    standard_names: dict[str, str | None] = field(default_factory=dict)  # as written -> standard

    @classmethod
    def of(cls, saved: SavedDecisions) -> "DecisionMemory":
        """A new memory that starts with what was kept."""
        return cls(
            met=dict(saved.met),
            compared={
                name: set(group.skills) for group in saved.compared for name in group.requirements
            },
            standard_names=dict(saved.standard_names),
        )

    def keep(self, *, cv_version: str, basis: str) -> SavedDecisions:
        """What is known now, valid for this CV and this basis only."""
        groups: defaultdict[frozenset[str], list[str]] = defaultdict(list)
        for requirement, skills in self.compared.items():
            groups[frozenset(skills)].append(requirement)
        return SavedDecisions(
            cv_version=cv_version,
            basis=basis,
            standard_names=dict(self.standard_names),
            met=dict(self.met),
            compared=[
                ComparedNames(requirements=requirements, skills=sorted(skills))
                for skills, requirements in groups.items()
            ],
        )

"""The result of matching one job requirement against the CV (S2-4).

This is the similarity of *one pair*: a requirement and its best counterpart in the CV. Turning
many such pairs into an overall score is the job of the scoring engine (S2-5), not of this
module.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.skill import Skill

MatchStatus = Literal["matched", "missing"]
MatchMethod = Literal["exact", "phrase", "semantic", "judge", "none"]


class RequirementMatch(BaseModel):
    """A job requirement and its highest-scoring CV counterpart.

    Attributes:
        requirement: The requirement from the job posting.
        candidate: The best counterpart in the CV, even when it is not similar enough to
            count (so a report can say "closest: X"). ``None`` if the CV has nothing that
            could be compared (empty, or only skills known to be different).
        similarity: Cosine similarity of the pair, 0.0 to 1.0 (negative values count as 0.0).
        status: ``matched`` if the similarity reaches the threshold, else ``missing``.
        method: ``exact`` (same canonical form, no embedding needed), ``phrase`` (the
            requirement's wording contains the CV skill's distinctive words), ``semantic``
            (embeddings), ``judge`` (the embeddings found no match, but a model named a CV skill
            that meets the requirement and the code verified the choice) or ``none`` (nothing to
            compare).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    requirement: Skill
    candidate: Skill | None = None
    similarity: float = Field(ge=0.0, le=1.0)
    status: MatchStatus
    method: MatchMethod

    @model_validator(mode="after")
    def _the_fields_agree(self) -> "RequirementMatch":
        if self.method == "none" and (
            self.candidate is not None or self.similarity != 0.0 or self.status != "missing"
        ):
            raise ValueError("method 'none' means no candidate, similarity 0.0 and status missing")
        if self.method == "exact" and (
            self.candidate is None or self.similarity != 1.0 or self.status != "matched"
        ):
            raise ValueError("method 'exact' means a candidate, similarity 1.0 and status matched")
        if self.method == "phrase" and (
            self.candidate is None or self.similarity != 1.0 or self.status != "matched"
        ):
            raise ValueError("method 'phrase' means a candidate, similarity 1.0 and status matched")
        if self.method == "semantic" and self.candidate is None:
            raise ValueError("method 'semantic' needs a candidate")
        if self.method == "judge" and (self.candidate is None or self.status != "matched"):
            raise ValueError("method 'judge' means a candidate and status matched")
        if self.status == "matched" and self.candidate is None:
            raise ValueError("a matched requirement needs a candidate")
        return self

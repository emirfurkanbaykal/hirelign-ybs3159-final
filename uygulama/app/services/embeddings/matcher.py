"""Semantic matching: for each job requirement, its most similar item in the CV.

For a requirement and a CV item the module computes one number: the cosine similarity of their
embeddings (0.0 to 1.0). It never builds an overall score; that is the scoring engine's job.

How one requirement is matched, in this order:

1. **Exact.** A CV item with the same canonical form (see skill normalization, S2-3) *is* the
   requirement: similarity 1.0, no embedding needed. If every requirement is found this way,
   no embedding call is made at all.
2. **Phrase.** A requirement written as a longer phrase that contains the CV skill's distinctive
   words ("CLTV modellerinde gelişim" for "CLTV Modelleme") is matched by those words, see
   :mod:`.phrases`: similarity 1.0, no embedding needed.
3. **Semantic.** The remaining requirements and all CV items are embedded **together in one
   call** (cached vectors cost nothing), and one matrix product gives every pair's similarity.
   Each requirement takes its highest-scoring CV item (the first one on a tie). Because
   multilingual embeddings place a Turkish and an English phrase with the same meaning close
   together, ``veri ön işleme`` finds ``data preprocessing``.
4. **Threshold.** The requirement is ``matched`` if that similarity reaches the threshold,
   otherwise ``missing``; the closest CV item is still reported.

Two *different* skills of the synonym dictionary never match each other, whatever their
embeddings say. ``python`` and ``java`` are both programming languages, so their vectors are
close; they are still not the same skill (the normalization step keeps them apart for the same
reason). Their similarity is set to 0.0, unless they are tools of one kind
(``_ALIKE``: Power BI and Tableau): then it is a fixed near miss, so the requirement is still open
but costs less than one the CV has nothing like. Names the dictionary does not know are
decided by the threshold alone.

Privacy: skill names are never logged.
"""

import logging
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from app.schemas.matching import RequirementMatch
from app.schemas.skill import Skill
from app.services.embeddings.phrases import PhraseIndex
from app.services.embeddings.service import EmbeddingService
from app.services.embeddings.similarity import cosine_similarity_matrix
from app.services.skills.dictionary import SkillDictionary

logger = logging.getLogger(__name__)

# Tools that do the same job: knowing one makes the other quick to learn. Short on purpose, and only
# names of the dictionary; two languages or two unrelated tools are never here.
_ALIKE: tuple[frozenset[str], ...] = (
    frozenset({"power bi", "tableau"}),
    frozenset({"aws", "azure", "gcp"}),
    frozenset({"postgresql", "mysql", "mariadb", "sql server", "oracle database"}),
)
ALIKE_SIMILARITY = 0.8  # inside the near-miss band: never enough for a match
SIMILARITY_DIGITS = 6  # hides float32 noise: identical meaning is 1.0, not 0.99999994


class SemanticMatcher:
    """Matches job requirements to CV items by embedding similarity."""

    def __init__(
        self,
        embeddings: EmbeddingService,
        *,
        threshold: float,
        dictionary: SkillDictionary | None = None,
        keep_known_skills_apart: bool = True,
    ) -> None:
        """Create the matcher.

        Args:
            embeddings: Where the vectors come from.
            threshold: Similarity from which a requirement counts as matched (0.0 to 1.0).
            dictionary: The synonym dictionary used to tell known skills apart (the bundled
                one by default).
            keep_known_skills_apart: Never match two different skills of the dictionary.

        Raises:
            ValueError: ``threshold`` is outside 0.0 to 1.0.
        """
        self._embeddings = embeddings
        self._threshold = _checked(threshold)
        self._dictionary = dictionary if dictionary is not None else SkillDictionary.bundled()
        self._keep_apart = keep_known_skills_apart

    async def match(
        self,
        requirements: Sequence[Skill],
        candidates: Sequence[Skill],
        *,
        threshold: float | None = None,
    ) -> list[RequirementMatch]:
        """Map every requirement to its highest-scoring candidate (see the module docstring)."""
        limit = self._threshold if threshold is None else _checked(threshold)
        if not requirements:
            return []

        first_by_form: dict[str, Skill] = {}
        for candidate in candidates:
            first_by_form.setdefault(candidate.canonical, candidate)
        phrases = PhraseIndex(candidates, self._dictionary)
        results: list[RequirementMatch | None] = [None] * len(requirements)
        open_positions: list[int] = []
        for position, requirement in enumerate(requirements):
            same = first_by_form.get(requirement.canonical)
            if same is not None:
                results[position] = RequirementMatch(
                    requirement=requirement,
                    candidate=same,
                    similarity=1.0,
                    status="matched",
                    method="exact",
                )
                continue
            containing = phrases.contained(requirement)
            if containing is not None:
                results[position] = RequirementMatch(
                    requirement=requirement,
                    candidate=containing,
                    similarity=1.0,
                    status="matched",
                    method="phrase",
                )
            else:
                open_positions.append(position)

        if open_positions and candidates:
            asked = [requirements[position] for position in open_positions]
            for position, match in zip(
                open_positions, await self._semantic(asked, candidates, limit), strict=True
            ):
                results[position] = match
        else:
            for position in open_positions:
                results[position] = RequirementMatch(
                    requirement=requirements[position],
                    similarity=0.0,
                    status="missing",
                    method="none",
                )

        matches = [match for match in results if match is not None]
        logger.info(
            "semantic_match requirements=%d candidates=%d exact=%d phrase=%d matched=%d missing=%d",
            len(matches),
            len(candidates),
            sum(match.method == "exact" for match in matches),
            sum(match.method == "phrase" for match in matches),
            sum(match.status == "matched" for match in matches),
            sum(match.status == "missing" for match in matches),
        )
        return matches

    async def _semantic(
        self, requirements: Sequence[Skill], candidates: Sequence[Skill], limit: float
    ) -> list[RequirementMatch]:
        texts = [skill.canonical for skill in requirements] + [
            skill.canonical for skill in candidates
        ]
        vectors = await self._embeddings.embed(texts)
        similarity = cosine_similarity_matrix(
            vectors[: len(requirements)], vectors[len(requirements) :]
        )
        if self._keep_apart:
            similarity = np.where(self._both_known(requirements, candidates), 0.0, similarity)
            near = min(ALIKE_SIMILARITY, limit - 0.01)
            similarity = np.where(self._alike(requirements, candidates), near, similarity)

        best = np.argmax(similarity, axis=1)  # the first one on a tie
        picked = similarity[np.arange(len(requirements)), best].astype(np.float64)
        scores = np.round(picked, SIMILARITY_DIGITS)  # in float64: 0.6 stays 0.6, not 0.60000002
        matches: list[RequirementMatch] = []
        for requirement, index, score in zip(requirements, best, scores, strict=True):
            value = float(score)
            if value <= 0.0:
                matches.append(
                    RequirementMatch(
                        requirement=requirement, similarity=0.0, status="missing", method="none"
                    )
                )
            else:
                matches.append(
                    RequirementMatch(
                        requirement=requirement,
                        candidate=candidates[int(index)],
                        similarity=value,
                        status="matched" if value >= limit else "missing",
                        method="semantic",
                    )
                )
        return matches

    def _alike(
        self, requirements: Sequence[Skill], candidates: Sequence[Skill]
    ) -> NDArray[np.bool_]:
        """``True`` where both are tools of the same kind."""

        def kinds(skills: Sequence[Skill]) -> list[int]:
            names = [self._dictionary.lookup(skill.canonical) for skill in skills]
            return [
                next((n for n, kind in enumerate(_ALIKE) if e and e.canonical in kind), -1)
                for e in names
            ]

        left, right = np.array(kinds(requirements)), np.array(kinds(candidates))
        alike: NDArray[np.bool_] = (left[:, None] == right[None, :]) & (left[:, None] >= 0)
        return alike

    def _both_known(
        self, requirements: Sequence[Skill], candidates: Sequence[Skill]
    ) -> NDArray[np.bool_]:
        """``True`` where the requirement and the candidate are both skills of the dictionary.

        A requirement that reaches this point has no candidate with the same standard form (that
        case was settled as an exact match), so two known skills here are always *different* ones.
        """
        left = np.array(
            [self._dictionary.lookup(skill.canonical) is not None for skill in requirements]
        )
        right = np.array(
            [self._dictionary.lookup(skill.canonical) is not None for skill in candidates]
        )
        known: NDArray[np.bool_] = left[:, None] & right[None, :]
        return known


def _checked(threshold: float) -> float:
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0.0 and 1.0")
    return threshold

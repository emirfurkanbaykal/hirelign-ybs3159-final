"""The model's decisions carried from the analysis of a posting to the tailoring for it.

They are used again only for the identical CV, posting, models, prompts and limits. Anything else
is judged from the start.
"""

import hashlib
import json
import uuid
from collections.abc import Sequence

from app.core.config import Settings
from app.core.skills import SkillNormalizer
from app.core.text import fold
from app.schemas.cv import CV
from app.schemas.decisions import SavedDecisions
from app.schemas.job_posting import JobPosting
from app.schemas.skill import Skill
from app.services.evidence.approval import bank_version
from app.services.judge.memory import DecisionMemory
from app.services.match.analysis_cache import AnalysisCache, model_basis


def decisions_basis(posting: JobPosting, settings: Settings) -> str:
    """A digest of everything but the CV that a decision depends on.

    ``not_counted`` is left out: it is no requirement, and a saved posting does not keep it.
    """
    parts = [posting.model_dump(mode="json", exclude={"not_counted"}), *model_basis(settings)]
    encoded = json.dumps(parts, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def recall_decisions(
    user_id: uuid.UUID,
    cv: CV,
    posting: JobPosting,
    settings: Settings,
    analyses: AnalysisCache | None,
    *,
    saved: SavedDecisions | None = None,
) -> DecisionMemory:
    """What was decided for exactly this CV and posting: ``saved`` with the posting, else in a
    recent analysis of the same person, else nothing."""
    version, basis = bank_version(cv), decisions_basis(posting, settings)
    if saved is not None and (saved.cv_version, saved.basis) == (version, basis):
        return DecisionMemory.of(saved)
    recent = analyses.decisions(str(user_id), basis, version) if analyses is not None else None
    return DecisionMemory.of(recent) if recent is not None else DecisionMemory()


class RememberingNormalizer:
    """A normalizer that gives a name the dictionary does not know the same form every time."""

    def __init__(self, inner: SkillNormalizer, memory: DecisionMemory) -> None:
        self._inner = inner
        self._names = memory.standard_names

    async def normalize(self, skills: Sequence[str]) -> list[Skill]:
        """See :class:`app.core.skills.SkillNormalizer`. Only names not seen yet are asked."""
        new = [skill for skill in skills if skill.strip() not in self._names]
        fresh = {
            skill.original: skill for skill in (await self._inner.normalize(new) if new else [])
        }
        for name, skill in fresh.items():
            if skill.resolution != "dictionary":  # the dictionary always answers the same
                standard = skill.canonical if skill.resolution == "model" else None
                self._names.setdefault(name, standard)
        return [
            self._remembered(name) if name in self._names else fresh[name]
            for name in (skill.strip() for skill in skills)
        ]

    def _remembered(self, name: str) -> Skill:
        standard = self._names[name]
        if standard is None:
            return Skill(original=name, canonical=fold(name), resolution="unchanged")
        return Skill(original=name, canonical=standard, resolution="model")

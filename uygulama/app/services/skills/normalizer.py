"""The hybrid skill normalizer: a local dictionary first, one batched model call for the rest.

For each skill, in this order:

1. **Dictionary.** Known names (synonyms, abbreviations, translations, spelling variants) are
   resolved locally: instant, free, and the same answer every time.
2. **Model (optional).** Names the dictionary does not know are sent together, in **one**
   call, to a model that may only match them to a *general* standard skill (a method, a
   business or soft skill; never a technology) and only if it is the same skill. Whatever the
   model answers is checked in code (:func:`~.matching.is_safe_match`) before it is accepted.
3. **Unchanged.** Everything else keeps its original wording: the canonical form is the
   original, lowercased. A skill nobody knows (an in-house tool) is never dropped and never
   turned into something else.

Normalization is an enhancement, not a requirement: if the model call fails for any reason,
the affected skills simply stay unchanged and nothing is raised. Answers (including "no
match") are remembered in a small in-memory cache, so a term is asked only once.

Privacy: skill names are never logged; log lines hold counts only.
"""

import logging
from collections import OrderedDict
from collections.abc import Sequence

from app.core.llm import ILLMProvider, LLMError
from app.core.text import fold
from app.schemas.skill import Skill
from app.schemas.skill_normalization import SkillMatchBatch
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.matching import is_safe_match, skill_key
from app.services.skills.prompts import SKILL_MATCHING_SYSTEM_PROMPT, build_user_message

logger = logging.getLogger(__name__)

DEFAULT_CACHE_SIZE = 2000


class HybridSkillNormalizer:
    """Normalizes skills with the synonym dictionary and, optionally, one model call."""

    def __init__(
        self,
        dictionary: SkillDictionary,
        llm: ILLMProvider | None = None,
        *,
        max_model_terms: int = 40,
        cache_size: int = DEFAULT_CACHE_SIZE,
    ) -> None:
        """Create the normalizer.

        Args:
            dictionary: The synonym dictionary.
            llm: The model for names the dictionary does not know. ``None`` means dictionary
                only: no model call, ever.
            max_model_terms: At most this many unknown names go into one call; the rest stay
                unchanged (bounds the latency and cost of one request).
            cache_size: How many model answers are remembered.
        """
        self._dictionary = dictionary
        self._llm = llm
        self._max_model_terms = max_model_terms
        self._cache_size = cache_size
        self._cache: OrderedDict[str, str | None] = OrderedDict()
        general = dictionary.general_entries()
        self._standard_names = tuple(entry.canonical for entry in general)
        self._standard_by_key = {skill_key(entry.canonical): entry.canonical for entry in general}

    async def normalize(self, skills: Sequence[str]) -> list[Skill]:
        """Normalize ``skills`` (see :class:`app.core.skills.SkillNormalizer`)."""
        originals = [skill.strip() for skill in skills]
        if not all(originals):
            raise ValueError("skills must not be blank")

        results: list[Skill | None] = [None] * len(originals)
        unknown: dict[str, str] = {}  # key -> first wording; one question per distinct name
        for position, original in enumerate(originals):
            entry = self._dictionary.lookup(original)
            if entry is not None:
                results[position] = Skill(
                    original=original, canonical=entry.canonical, resolution="dictionary"
                )
            elif key := skill_key(original):
                unknown.setdefault(key, original)

        matched = await self._match_with_model(unknown) if unknown and self._llm else {}

        normalized: list[Skill] = []
        for original, known in zip(originals, results, strict=True):
            if known is not None:
                normalized.append(known)
            elif (standard := matched.get(skill_key(original))) is not None:
                normalized.append(Skill(original=original, canonical=standard, resolution="model"))
            else:
                normalized.append(
                    Skill(original=original, canonical=fold(original), resolution="unchanged")
                )

        logger.info(
            "skills_normalized skills=%d dictionary=%d model=%d unchanged=%d",
            len(normalized),
            sum(skill.resolution == "dictionary" for skill in normalized),
            sum(skill.resolution == "model" for skill in normalized),
            sum(skill.resolution == "unchanged" for skill in normalized),
        )
        return normalized

    async def _match_with_model(self, unknown: dict[str, str]) -> dict[str, str]:
        """Standard names for those unknown names the model matched (key -> standard name)."""
        assert self._llm is not None  # the caller checked
        matched: dict[str, str] = {}
        to_ask: list[tuple[str, str]] = []
        for key, original in unknown.items():
            if key in self._cache:
                self._cache.move_to_end(key)
                if (standard := self._cache[key]) is not None:
                    matched[key] = standard
            else:
                to_ask.append((key, original))
        if not to_ask:
            return matched

        skipped = max(0, len(to_ask) - self._max_model_terms)
        to_ask = to_ask[: self._max_model_terms]
        try:
            answer = await self._llm.generate_structured(
                system=SKILL_MATCHING_SYSTEM_PROMPT,
                user=build_user_message([original for _, original in to_ask], self._standard_names),
                schema=SkillMatchBatch,
            )
        except LLMError:
            # Normalization must never break the pipeline; the skills stay as written and
            # nothing is cached, so the next request tries again.
            logger.warning("skills_model_failed terms=%d", len(to_ask))
            return matched

        accepted: dict[int, str] = {}
        rejected = 0
        for match in answer.content.matches:
            standard = self._standard_by_key.get(skill_key(match.standard))
            valid_id = 0 <= match.id < len(to_ask) and match.id not in accepted
            if (
                standard is not None
                and valid_id
                and is_safe_match(to_ask[match.id][1], standard)
                # "Reports with Power BI" is not "reporting": a technology is never generalized.
                and not self._dictionary.technologies_named(to_ask[match.id][1])
            ):
                accepted[match.id] = standard
            else:
                rejected += 1
        for position, (key, _) in enumerate(to_ask):
            standard_name = accepted.get(position)
            self._remember(key, standard_name)
            if standard_name is not None:
                matched[key] = standard_name

        logger.info(
            "skills_model terms=%d accepted=%d rejected=%d skipped=%d",
            len(to_ask),
            len(accepted),
            rejected,
            skipped,
        )
        return matched

    def _remember(self, key: str, standard: str | None) -> None:
        self._cache[key] = standard
        self._cache.move_to_end(key)
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)

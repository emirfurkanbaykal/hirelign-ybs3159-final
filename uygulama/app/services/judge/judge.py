"""The requirement judge: one batched model call for the requirements the embeddings left open.

What it does, in this order:

1. **Filter in code.** A requirement that names a technology of the synonym dictionary (a
   language, framework, database, tool) is never judged: only the same technology meets it, and
   the dictionary already decided that. Everything else (methods, fields, concepts, names the
   dictionary does not know) may be judged.
2. **One call.** The remaining requirements and the skills of the CV go to the model together.
   It names, for each requirement it can, one CV skill, copying both names.
3. **Check in code.** A requirement that names a technology inside a phrase ("reports with
   Power BI") is met only by a CV skill that names the same one. A name that is not in the lists, a
   requirement answered twice, or an answer for a requirement that was not asked is dropped. The
   model cannot add a skill to the CV: it can only point at one that is there.

The judge is an enhancement, never a requirement: if the model call fails, the requirements
stay open and nothing is raised. Every answer is remembered for the rest of the request: a
requirement that was met stays met (as long as the CV skill is still there), so re-scoring the
optimized CV can never lose a match the original CV had; and one that was left open is asked again
only about skills it was not compared with. Asking the same question again found a little more each
time: one CV scored 43, 69 and 100 in one request, and the answer was refused as contradictory.
A later request starts from the same answers when it is given the ``memory`` of the earlier one.

Privacy: skill names are never logged; log lines hold counts only.
"""

import logging
from collections.abc import Sequence

from app.core.llm import ILLMProvider, LLMError
from app.core.text import fold
from app.schemas.requirement_judgment import RequirementVerdictBatch
from app.schemas.skill import Skill
from app.services.judge.memory import DecisionMemory
from app.services.judge.prompts import REQUIREMENT_JUDGE_SYSTEM_PROMPT, build_user_message
from app.services.judge.questions import question_key
from app.services.skills.dictionary import SkillDictionary

logger = logging.getLogger(__name__)


def _key(name: str) -> str:
    """A copied name, whatever its case and spaces."""
    return " ".join(fold(name).split())


class LLMRequirementJudge:
    """Asks a model which open requirements a CV skill meets, and verifies the answer."""

    def __init__(
        self,
        llm: ILLMProvider,
        *,
        dictionary: SkillDictionary | None = None,
        max_requirements: int = 40,
        max_skills: int = 150,
        memory: DecisionMemory | None = None,
    ) -> None:
        """Create the judge.

        Args:
            llm: The model.
            dictionary: The synonym dictionary (the bundled one by default).
            max_requirements: At most this many requirements go into one call; the rest stay
                open (bounds the latency and cost of one request).
            max_skills: At most this many distinct CV skills are offered to the model.
            memory: What was decided before for the same CV and posting (empty by default).
        """
        self._llm = llm
        self._dictionary = dictionary if dictionary is not None else SkillDictionary.bundled()
        self._max_requirements = max_requirements
        self._max_skills = max_skills
        memory = memory if memory is not None else DecisionMemory()
        self._met = memory.met  # requirement -> the CV skill's canonical form
        self._compared = memory.compared  # requirement -> the CV skills it was asked about

    async def judge(
        self, requirements: Sequence[Skill], candidates: Sequence[Skill]
    ) -> list[Skill | None]:
        """See :class:`app.core.matching.RequirementJudge`."""
        results: list[Skill | None] = [None] * len(requirements)
        offered: dict[str, Skill] = {}
        for candidate in candidates:
            offered.setdefault(candidate.canonical, candidate)
        if not requirements or not offered:
            return results

        to_ask: list[int] = []
        fresh: dict[int, set[str]] = {}  # position -> the skills it was not compared with yet
        for position, requirement in enumerate(requirements):
            if self._is_technology(requirement):
                continue
            question = question_key(requirement.canonical)
            remembered = offered.get(self._met.get(question, ""))
            if remembered is not None:
                results[position] = remembered
                continue
            compared = self._compared.setdefault(question, set())
            new = offered.keys() - compared
            if new:
                to_ask.append(position)
                fresh[position] = new
                # Also what the limits below leave out, and a call that fails: the scores of one
                # request are compared with each other, so one question has one answer.
                compared.update(new)
        reused = sum(item is not None for item in results)
        skipped = max(0, len(to_ask) - self._max_requirements)
        to_ask = to_ask[: self._max_requirements]
        if not to_ask:
            return results
        wanted = set().union(*(fresh[position] for position in to_ask))
        skills = [skill for name, skill in offered.items() if name in wanted][: self._max_skills]

        try:
            answer = await self._llm.generate_structured(
                system=REQUIREMENT_JUDGE_SYSTEM_PROMPT,
                user=build_user_message(
                    [requirements[position].original for position in to_ask],
                    [skill.original for skill in skills],
                ),
                schema=RequirementVerdictBatch,
            )
        except LLMError:
            logger.warning("judge_model_failed requirements=%d", len(to_ask))
            return results

        asked = {_key(requirements[position].original): position for position in reversed(to_ask)}
        named = {_key(skill.original): skill for skill in reversed(skills)}
        accepted = 0
        rejected = 0
        for verdict in answer.content.verdicts:
            place = asked.get(_key(verdict.requirement))
            skill = named.get(_key(verdict.skill))
            if (
                place is None
                or skill is None
                or results[place] is not None
                or skill.canonical not in fresh[place]
            ):
                rejected += 1
                continue
            position = place
            proof = self._proof(requirements[position], skill, skills)
            if proof is None:
                rejected += 1
                continue
            results[position] = proof
            self._met[question_key(requirements[position].canonical)] = proof.canonical
            accepted += 1

        logger.info(
            "judge requirements=%d reused=%d accepted=%d rejected=%d skipped=%d",
            len(to_ask),
            reused,
            accepted,
            rejected,
            skipped,
        )
        return results

    def _proof(self, requirement: Skill, named: Skill, skills: Sequence[Skill]) -> Skill | None:
        """The CV skill that proves a requirement the model calls met: the one it named, or, when
        the requirement names a technology and the model pointed at another skill, the skill of the
        CV that is that technology. ``None`` if the CV does not have it."""
        for skill in (named, *skills):
            if self._same_technology(requirement, skill):
                return skill
        return None

    def _same_technology(self, requirement: Skill, skill: Skill) -> bool:
        """A requirement that names technologies in a phrase is met by one of those only.

        "Reports with Power BI" is not met by "reporting"; "test scripts in Python" is by Python.
        """
        asked = self._dictionary.technologies_named(requirement.original)
        if not asked:
            return True
        known = self._dictionary.lookup(skill.canonical)
        has = self._dictionary.technologies_named(skill.original)
        return bool(asked & (has | ({known.canonical} if known is not None else set())))

    def _is_technology(self, requirement: Skill) -> bool:
        entry = self._dictionary.lookup(requirement.canonical)
        return entry is not None and entry.scope == "technology"

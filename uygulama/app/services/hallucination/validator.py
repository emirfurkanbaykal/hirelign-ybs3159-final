"""The hallucination validator: nothing in the optimized CV that the original CV does not state.

It compares the **core entities** of two CVs with plain set and string logic (no model, so it
cannot be talked out of a decision and costs nothing):

* **Companies, job titles, locations, dates** of every position: each position of the optimized
  CV must be a position of the original (same company and title), with the same dates.
* **Contact, education, certifications, languages, projects**: every entry and every value must
  be the original's.
* **Skills** (technical, soft, project technologies, languages): after normalization with the
  ``SkillNormalizer`` (``Kubernetes`` is ``k8s``, ``JS`` is ``JavaScript``), the optimized set minus
  the original set must be empty.
* **Sentences** (summary, bullet points, descriptions): no technology the original CV does not
  have (the exact ones, see ``terms.py``), no name-like word the original never uses (best
  effort), no number and no year that the original does not contain.

A fact is "in the original" if the candidate wrote it anywhere in the CV, in a skill list or in
a sentence, in any of its known names. Rephrasing passes: reordering, other verbs, ``managed a
team`` as ``team leadership``, ``k8s`` as ``Kubernetes``.

What is **not** checked: whether a sentence is true. Only the presence of new facts is checked.
A skill the normalizer does not know, written in another language than the original, looks like
a new skill: give the validator a normalizer with model fallback if that matters more to you than
determinism. The *absence* of something is never a hallucination: dropped bullets or dates are not
reported (the optimizer checks them separately).

``validate`` never fails silently: it returns only when nothing was found, and otherwise raises
a :class:`HallucinationError` that lists every fabricated item with its exact words.

Privacy: no CV content is logged; log lines hold counts only.
"""

import logging
from collections.abc import Iterable, Sequence

from app.core.optimization import FabricatedItem, HallucinationError, kind_counts
from app.core.skills import SkillNormalizer
from app.schemas.cv import CV
from app.schemas.optimization import OptimizedCV
from app.services.hallucination.claims import claimed_cv
from app.services.hallucination.terms import (
    ALWAYS_FINE,
    Token,
    covered_tokens,
    looks_like_a_name,
    spellings,
    tokenize,
    tool_mentions,
    vocabulary,
)
from app.services.hallucination.text import (
    attested_languages,
    attested_skills,
    free_texts,
    original_text,
    without_attested,
)
from app.services.skills import SkillDictionary, normalize_cv
from app.services.skills.matching import ascii_fold, numbers_in, skill_key

logger = logging.getLogger(__name__)

_YEAR_LENGTH = 4


def _norm(value: object) -> str:
    """A value for comparison: no case, accents or extra spaces; ``None`` is empty."""
    return " ".join(ascii_fold(str(value)).split()) if value is not None else ""


class _Original:
    """What the original CV states: its words, numbers and (normalized) skills."""

    def __init__(
        self,
        cv: CV,
        dictionary: SkillDictionary,
        canonicals: set[str],
        shown: set[str],
        ignored: set[str],
    ) -> None:
        """``canonicals``: every skill of the CV, confirmed ones too. ``shown``: those the CV's
        own words show (its listed skills minus the confirmed ones, and the tools its text names).

        The words, numbers and tools of the CV are read from the CV without its confirmed skills
        (``without_attested``): a confirmed skill may be listed, but no sentence may rest on it.
        """
        text = original_text(without_attested(cv))
        strings = [text, *[line for line in text.split("\n") if line]]
        self.words = vocabulary(strings)
        self.keys = {skill_key(word) for word in self.words}
        self.numbers = numbers_in(text)
        self.ignored = ignored
        self.skills = set(canonicals)
        self.shown = set(shown)
        for token_list in (tokenize(line) for line in text.split("\n")):
            for size in (1, 2, 3):
                for start in range(len(token_list) - size + 1):
                    window = " ".join(token.base for token in token_list[start : start + size])
                    entry = dictionary.lookup(window)
                    if entry is not None:
                        self.skills.add(entry.canonical)
                        self.shown.add(entry.canonical)

    def uses(self, token: Token) -> bool:
        """``True`` if the original CV already uses this word (in any simple spelling)."""
        folded = ascii_fold(token.base)
        return (
            bool(spellings(token.base) & self.words)
            or skill_key(token.base) in self.keys
            or folded in ALWAYS_FINE
            or folded in self.ignored
        )


class HallucinationValidator:
    """Finds and blocks anything an optimized CV states that the original CV does not."""

    def __init__(
        self,
        normalizer: SkillNormalizer,
        *,
        dictionary: SkillDictionary | None = None,
        ignored_terms: Iterable[str] = (),
    ) -> None:
        """Create the validator.

        Args:
            normalizer: Puts skills in their canonical form. A dictionary-only normalizer keeps
                the check deterministic and free.
            dictionary: The synonym dictionary used to find tools in sentences (the bundled one
                by default).
            ignored_terms: Name-like words that are always fine (for example an acronym of your
                domain that is not a tool).
        """
        self._normalizer = normalizer
        self._dictionary = dictionary if dictionary is not None else SkillDictionary.bundled()
        self._ignored = {ascii_fold(term) for term in ignored_terms}

    # --- the public interface ------------------------------------------------------------

    async def validate(self, original: CV, optimized: CV) -> None:
        """Raise :class:`HallucinationError` if ``optimized`` adds anything to ``original``."""
        items = await self.find(original, optimized)
        if items:
            logger.warning(
                "hallucination_detected items=%d kinds=%s", len(items), kind_counts(items)
            )
            raise HallucinationError(items)
        logger.info("hallucination_check_passed")

    async def validate_optimized(self, original: CV, optimized: OptimizedCV) -> None:
        """The same check for a model's :class:`OptimizedCV` (see :func:`claimed_cv`)."""
        items = await self.find_optimized(original, optimized)
        if items:
            logger.warning(
                "hallucination_detected items=%d kinds=%s", len(items), kind_counts(items)
            )
            raise HallucinationError(items)
        logger.info("hallucination_check_passed")

    async def find(self, original: CV, optimized: CV) -> list[FabricatedItem]:
        """Everything ``optimized`` states that ``original`` does not (empty if nothing)."""
        context = await self._context(original)
        items: list[FabricatedItem] = []
        items += self._contact(original, optimized)
        items += self._positions(original, optimized)
        items += self._other_sections(original, optimized)
        items += await self._skills(optimized, context)
        items += self._attested(original, optimized)
        items += self._sentences(optimized, context)
        return _unique(items)

    async def find_optimized(self, original: CV, optimized: OptimizedCV) -> list[FabricatedItem]:
        """Everything ``optimized`` claims that ``original`` does not state."""
        items = await self.find(original, claimed_cv(original, optimized))
        keywords = [
            (f"work_experience[{index}].bullet_points[{number}].keywords_used", word)
            for index, position in enumerate(optimized.work_experience)
            for number, bullet in enumerate(position.bullet_points)
            for word in bullet.keywords_used
        ]
        keywords += [
            (f"projects[{project.source_index}].bullet_points[{number}].keywords_used", word)
            for project in optimized.projects
            for number, bullet in enumerate(project.bullet_points)
            for word in bullet.keywords_used
        ]
        if keywords:
            context = await self._context(original)
            normalized = await self._normalizer.normalize([word for _, word in keywords])
            for (where, word), skill in zip(keywords, normalized, strict=True):
                if skill.canonical not in context.shown:  # a confirmed skill is no keyword used
                    items.append(FabricatedItem("skill", word, where))
        return _unique(items)

    async def _context(self, original: CV) -> _Original:
        """What the original states, and which of its skills its own words show (S7-6)."""
        base = await normalize_cv(original, self._normalizer)
        every = {skill.canonical for skill in base.all_skills()}
        plain = without_attested(original)
        if plain is original:
            shown = set(every)
        else:
            shown_base = await normalize_cv(plain, self._normalizer)
            shown = {skill.canonical for skill in shown_base.all_skills()}
        return _Original(original, self._dictionary, every, shown, self._ignored)

    # --- entities ---------------------------------------------------------------------------

    @staticmethod
    def _contact(original: CV, optimized: CV) -> list[FabricatedItem]:
        items: list[FabricatedItem] = []
        for field in type(optimized.contact).model_fields:
            value = getattr(optimized.contact, field)
            wanted = getattr(original.contact, field)
            if value is not None and _norm(value) != _norm(wanted):
                items.append(
                    FabricatedItem("contact", str(value), f"contact.{field}", _expected(wanted))
                )
        return items

    @staticmethod
    def _positions(original: CV, optimized: CV) -> list[FabricatedItem]:
        items: list[FabricatedItem] = []
        positions = original.work_experience
        unused = list(range(len(positions)))
        companies = {_norm(position.company) for position in positions if position.company}
        for index, position in enumerate(optimized.work_experience):
            where = f"work_experience[{index}]"
            company, title = _norm(position.company), _norm(position.job_title)
            match = next(
                (
                    i
                    for i in unused
                    if _norm(positions[i].company) == company
                    and _norm(positions[i].job_title) == title
                ),
                None,
            )
            if match is None:
                if position.company and company not in companies:
                    items.append(FabricatedItem("company", position.company, f"{where}.company"))
                    continue
                titles = [p.job_title for p in positions if _norm(p.company) == company]
                if position.job_title and _norm(position.job_title) not in {
                    _norm(t) for t in titles
                }:
                    expected = next((t for t in titles if t), None)
                    items.append(
                        FabricatedItem(
                            "job_title", position.job_title, f"{where}.job_title", expected
                        )
                    )
                else:  # a real position listed once too often
                    items.append(
                        FabricatedItem(
                            "company", position.company or position.job_title or "?", f"{where}"
                        )
                    )
                continue
            unused.remove(match)
            wanted = positions[match]
            for field, kind in (
                ("start_date", "date"),
                ("end_date", "date"),
                ("location", "location"),
            ):
                value = getattr(position, field)
                if value is not None and _norm(value) != _norm(getattr(wanted, field)):
                    items.append(
                        FabricatedItem(
                            kind,  # type: ignore[arg-type]
                            str(value),
                            f"{where}.{field}",
                            _expected(getattr(wanted, field)),
                        )
                    )
        return items

    @staticmethod
    def _entries(
        section: str,
        kind: str,
        name_field: str,
        compare: Sequence[str],
        originals: Sequence[object],
        optimized: Sequence[object],
    ) -> list[FabricatedItem]:
        items: list[FabricatedItem] = []
        unused = list(range(len(originals)))
        for index, entry in enumerate(optimized):
            name = getattr(entry, name_field)
            where = f"{section}[{index}]"
            match = next(
                (i for i in unused if _norm(getattr(originals[i], name_field)) == _norm(name)), None
            )
            if match is None:
                items.append(FabricatedItem(kind, str(name or "?"), f"{where}.{name_field}"))  # type: ignore[arg-type]
                continue
            unused.remove(match)
            for field in compare:
                value = getattr(entry, field)
                wanted = getattr(originals[match], field)
                if value is not None and _norm(value) != _norm(wanted):
                    field_kind = "date" if field.endswith("date") else kind
                    items.append(
                        FabricatedItem(
                            field_kind,  # type: ignore[arg-type]
                            str(value),
                            f"{where}.{field}",
                            _expected(wanted),
                        )
                    )
        return items

    def _other_sections(self, original: CV, optimized: CV) -> list[FabricatedItem]:
        return [
            *self._entries(
                "education", "education", "institution",
                ("degree", "field_of_study", "location", "start_date", "end_date", "gpa"),
                original.education, optimized.education,
            ),
            *self._entries(
                "certifications", "certification", "name", ("issuer", "date"),
                original.certifications, optimized.certifications,
            ),
            *self._entries(
                "languages", "language", "name", ("proficiency",),
                original.languages, optimized.languages,
            ),
            *self._entries(
                "projects", "project", "name", ("url",), original.projects, optimized.projects
            ),
        ]  # fmt: skip

    # --- skills -------------------------------------------------------------------------------

    async def _skills(self, optimized: CV, context: _Original) -> list[FabricatedItem]:
        claimed = await normalize_cv(optimized, self._normalizer)
        items: list[FabricatedItem] = []
        for where, skills in (
            ("skills.technical_skills", claimed.technical_skills),
            ("skills.soft_skills", claimed.soft_skills),
            ("languages / projects.technologies", claimed.additional_skills),
        ):
            for skill in skills:
                if skill.canonical not in context.skills:
                    items.append(FabricatedItem("skill", skill.original, where))
        return items

    @staticmethod
    def _attested(original: CV, optimized: CV) -> list[FabricatedItem]:
        """Only the person confirms a skill: ``optimized`` may not confirm a new one."""
        confirmed = {skill.casefold() for skill in attested_skills(original)}
        spoken = {name.casefold() for name in attested_languages(original)}
        return [
            *(
                FabricatedItem("skill", skill, "skills.user_attested")
                for skill in attested_skills(optimized)
                if skill.casefold() not in confirmed
            ),
            *(
                FabricatedItem("language", name, "user_attested_languages")
                for name in attested_languages(optimized)
                if name.casefold() not in spoken
            ),
        ]

    # --- sentences ------------------------------------------------------------------------------

    def _sentences(self, optimized: CV, context: _Original) -> list[FabricatedItem]:
        items: list[FabricatedItem] = []
        for where, text in free_texts(optimized):
            tokens = tokenize(text)
            for mention in tool_mentions(tokens, self._dictionary):
                if mention.canonical not in context.shown:
                    items.append(FabricatedItem("tool", mention.written, where))
            covered = covered_tokens(tokens, self._dictionary)
            for index, token in enumerate(tokens):
                if (
                    index not in covered
                    and looks_like_a_name(token)
                    and self._dictionary.lookup(token.base) is None
                    and not context.uses(token)
                ):
                    items.append(FabricatedItem("term", token.base, where))
            for number in sorted(numbers_in(text) - context.numbers):
                is_year = len(number) == _YEAR_LENGTH and number[:2] in {"19", "20"}
                items.append(FabricatedItem("date" if is_year else "number", number, where))
        return items


def _expected(value: object) -> str | None:
    return str(value) if value is not None else None


def _unique(items: list[FabricatedItem]) -> list[FabricatedItem]:
    """Each (kind, value) once, in the order found."""
    seen: set[tuple[str, str]] = set()
    unique: list[FabricatedItem] = []
    for item in items:
        key = (item.kind, _norm(item.value))
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique

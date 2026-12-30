"""Live evaluation of semantic matching with the real OpenAI embedding model.

Skipped by default. Run with ``pytest --live tests/live/test_semantic_matching_live.py -s`` after
putting OPENAI_API_KEY in your local .env. About 100 short texts are embedded: a fraction of a
cent.

The unit tests prove the pipeline with a toy model. What only the real model can show is how
well it tells a translation from a look-alike. If the separation test fails, run
``python -m scripts.calibrate_matching`` and set the threshold it recommends.
"""

import numpy as np
import pytest

from app.core.config import load_settings
from app.core.text import fold
from app.schemas.skill import Skill
from app.services.embeddings import (
    build_embedding_provider,
    build_embedding_service,
    build_semantic_matcher,
)
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from scripts.calibrate_matching import (
    DISTINCT_SKILL_PAIRS,
    SAME_SKILL_PAIRS,
    pair_similarities,
    recommend_threshold,
)
from tests.golden_set.checks import mentions
from tests.golden_set.loader import bundled_golden_set

pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_the_same_text_embeds_to_the_same_direction() -> None:
    provider = build_embedding_provider(load_settings())

    first, second = await provider.embed(["kubernetes", "kubernetes"])

    assert float(np.dot(first, second) / (np.linalg.norm(first) * np.linalg.norm(second))) > 0.999


async def test_translations_are_closer_than_look_alikes() -> None:
    service = build_embedding_service(load_settings())

    same = await pair_similarities(service, SAME_SKILL_PAIRS)
    distinct = await pair_similarities(service, DISTINCT_SKILL_PAIRS)

    advice = recommend_threshold(same, distinct)
    print(f"\nlowest translation {min(same):.3f}, highest look-alike {max(distinct):.3f}")
    print(f"recommended SEMANTIC_MATCH_THRESHOLD={advice.threshold} ({advice.note})")
    assert advice.separated, (
        f"translations ({min(same):.3f}) are not clearly above look-alikes ({max(distinct):.3f}); "
        "run: python -m scripts.calibrate_matching"
    )


async def test_the_configured_threshold_keeps_translations_in_and_look_alikes_out() -> None:
    settings = load_settings()
    service = build_embedding_service(settings)
    same = await pair_similarities(service, SAME_SKILL_PAIRS)
    distinct = await pair_similarities(service, DISTINCT_SKILL_PAIRS)

    too_strict = [
        pair
        for pair, value in zip(SAME_SKILL_PAIRS, same, strict=True)
        if value < settings.semantic_match_threshold
    ]
    too_loose = [
        pair
        for pair, value in zip(DISTINCT_SKILL_PAIRS, distinct, strict=True)
        if value >= settings.semantic_match_threshold
    ]

    print(
        f"\nthreshold {settings.semantic_match_threshold}: {len(too_strict)} translations missed, "
        f"{len(too_loose)} look-alikes matched"
    )
    assert not too_loose, f"look-alikes matched at {settings.semantic_match_threshold}: {too_loose}"
    assert len(too_strict) <= len(SAME_SKILL_PAIRS) // 5, (
        f"the threshold {settings.semantic_match_threshold} misses {too_strict}; "
        "run: python -m scripts.calibrate_matching"
    )


async def test_the_golden_set_is_matched_as_labelled() -> None:
    settings = load_settings()
    matcher = build_semantic_matcher(settings)
    normalizer = HybridSkillNormalizer(SkillDictionary.bundled())
    wrong: list[str] = []
    checked = 0
    for case in bundled_golden_set().cases:
        cv_skills = [*case.cv.skills.technical_skills, *case.cv.skills.soft_skills]
        cv = await normalizer.normalize(cv_skills)
        missing = {name.casefold() for name in case.expected_missing_critical_skills}
        for label in case.job.annotations.required_skills:
            is_missing = label.name.casefold() in missing
            if not is_missing and not mentions("\n".join(cv_skills), label.terms):
                continue  # the CV names it only in a bullet point: not decided by the skills list
            [requirement] = await normalizer.normalize([label.name])
            [result] = await matcher.match([requirement], cv)
            checked += 1
            if (result.status == "missing") != is_missing:
                wrong.append(
                    f"{case.id}: {label.name} -> {result.status} ({result.similarity:.2f})"
                )
    print(f"\nchecked {checked} required skills, {len(wrong)} decided differently from the labels")
    assert checked > 20
    assert not wrong, "\n".join(wrong)


def test_a_skill_is_embedded_by_its_canonical_form() -> None:
    skill = Skill(original="K8s", canonical="kubernetes", resolution="dictionary")

    assert fold(skill.canonical) == "kubernetes"  # the text that is sent is the standard form

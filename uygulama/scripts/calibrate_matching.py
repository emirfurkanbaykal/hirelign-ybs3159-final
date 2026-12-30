"""Measure how the real embedding model separates synonyms from look-alikes, and pick a threshold.

Usage (from the project root, with OPENAI_API_KEY in your local .env):

    python -m scripts.calibrate_matching

The similarity threshold decides when a requirement counts as matched. The right value depends
on the embedding model: some models give 0.9 for a translation, others 0.7. This script embeds
two lists of skill pairs with the model from your settings:

* SAME: the same skill written in Turkish and English (should match);
* DISTINCT: different skills that only share a category (must NOT match).

It prints every similarity, the gap between the two groups, and a recommended
``SEMANTIC_MATCH_THRESHOLD``. If the groups overlap, it says so and gives the threshold with
the fewest mistakes. Only skill names are sent to the OpenAI API (about 70 short texts: a
fraction of a cent). The pairs are measured on the raw embeddings, without the guard that keeps
two known, different skills apart: that guard protects the pairs the dictionary knows, the
threshold decides for every other name.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from app.core.config import ConfigurationError, load_settings
from app.core.exceptions import BaseAppException
from app.core.logging_config import configure_logging
from app.services.embeddings import EmbeddingService, build_embedding_service, normalize_rows

# The same skill in Turkish and English: names the synonym dictionary does not list.
SAME_SKILL_PAIRS: tuple[tuple[str, str], ...] = (
    ("yapay zeka uygulamaları", "artificial intelligence applications"),
    ("veri ön işleme", "data preprocessing"),
    ("model değerlendirme", "model evaluation"),
    ("müşteri memnuniyeti analizi", "customer satisfaction analysis"),
    ("tedarik zinciri optimizasyonu", "supply chain optimization"),
    ("ekip yönetimi", "team management"),
    ("veri tabanı tasarımı", "database design"),
    ("bulut altyapısı yönetimi", "cloud infrastructure management"),
    ("kullanıcı arayüzü geliştirme", "user interface development"),
    ("risk değerlendirmesi", "risk assessment"),
    ("sunum hazırlama", "presentation preparation"),
    ("müzakere becerileri", "negotiation skills"),
    ("doğal dil işleme modelleri", "natural language processing models"),
    ("sosyal medya reklamcılığı", "social media advertising"),
    ("stratejik karar alma", "strategic decision making"),
    ("iş süreçleri iyileştirme", "business process improvement"),
    ("bütçe planlama ve takip", "budget planning and tracking"),
    ("yazılım test otomasyonu", "software test automation"),
    ("kod gözden geçirme", "code review"),
    ("finansal raporlama", "financial reporting"),
)

# Different skills that share a category, as a careless model could confuse them.
DISTINCT_SKILL_PAIRS: tuple[tuple[str, str], ...] = (
    ("python", "java"),
    ("java", "javascript"),
    ("c", "c++"),
    ("react", "angular"),
    ("docker", "kubernetes"),
    ("sql", "mongodb"),
    ("aws", "azure"),
    ("pandas", "numpy"),
    ("scrum", "kanban"),
    ("excel", "power bi"),
    ("takım çalışması", "liderlik"),
    ("muhasebe", "bordro"),
    ("seo", "e-posta pazarlaması"),
    ("veri tabanı tasarımı", "veri görselleştirme"),
    ("bütçe planlama", "stok yönetimi"),
    ("react native", "angular material"),
    ("müşteri hizmetleri", "tedarikçi yönetimi"),
    ("python pandas", "java spring"),
    ("ekip yönetimi", "bütçe yönetimi"),
    ("kod gözden geçirme", "kod yazma"),
)

SWEEP = tuple(round(0.50 + 0.05 * step, 2) for step in range(10))  # 0.50 ... 0.95


@dataclass(frozen=True, slots=True)
class ThresholdRow:
    """What a threshold would do with the measured pairs."""

    threshold: float
    matched_synonyms: int
    missed_synonyms: int
    false_matches: int
    precision: float
    recall: float


@dataclass(frozen=True, slots=True)
class Recommendation:
    """A suggested threshold and how sure we are about it."""

    threshold: float
    separated: bool
    lowest_synonym: float
    highest_look_alike: float
    note: str


def evaluate_thresholds(
    synonyms: Sequence[float], look_alikes: Sequence[float], thresholds: Sequence[float] = SWEEP
) -> list[ThresholdRow]:
    """For each threshold: how many synonyms match, are missed, and how many look-alikes match."""
    same, distinct = np.asarray(synonyms), np.asarray(look_alikes)
    rows: list[ThresholdRow] = []
    for threshold in thresholds:
        matched = int((same >= threshold).sum())
        false = int((distinct >= threshold).sum())
        rows.append(
            ThresholdRow(
                threshold=threshold,
                matched_synonyms=matched,
                missed_synonyms=len(same) - matched,
                false_matches=false,
                precision=matched / (matched + false) if matched + false else 1.0,
                recall=matched / len(same) if len(same) else 0.0,
            )
        )
    return rows


def recommend_threshold(synonyms: Sequence[float], look_alikes: Sequence[float]) -> Recommendation:
    """The threshold in the gap between the groups, or the one with the fewest mistakes.

    Raises:
        ValueError: One of the lists is empty.
    """
    if not synonyms or not look_alikes:
        raise ValueError("both lists need at least one similarity")
    lowest, highest = min(synonyms), max(look_alikes)
    if lowest > highest:
        middle = round((lowest + highest) / 2, 3)
        return Recommendation(
            middle,
            True,
            lowest,
            highest,
            "The groups are cleanly separated: the threshold sits in the gap.",
        )
    candidates = sorted({round(value, 3) for value in (*synonyms, *look_alikes)})
    best = max(
        candidates,
        key=lambda value: (_mistakes_score(synonyms, look_alikes, value), value),
    )
    return Recommendation(
        best,
        False,
        lowest,
        highest,
        "The groups OVERLAP: no threshold is perfect. This one makes the fewest mistakes; "
        "review the pairs above before trusting it.",
    )


def _mistakes_score(
    synonyms: Sequence[float], look_alikes: Sequence[float], threshold: float
) -> int:
    """Higher is better: correctly matched synonyms plus correctly rejected look-alikes."""
    return sum(value >= threshold for value in synonyms) + sum(
        value < threshold for value in look_alikes
    )


async def pair_similarities(
    service: EmbeddingService, pairs: Sequence[tuple[str, str]]
) -> list[float]:
    """The cosine similarity of every pair, from one batched, vectorized computation."""
    vectors = await service.embed([text for pair in pairs for text in pair])
    unit = normalize_rows(vectors)
    similarity = np.sum(unit[0::2] * unit[1::2], axis=1)
    return [round(float(value), 4) for value in np.clip(similarity, 0.0, 1.0)]


def render(
    same: Sequence[tuple[str, str]],
    same_scores: Sequence[float],
    distinct: Sequence[tuple[str, str]],
    distinct_scores: Sequence[float],
    configured: float,
) -> list[str]:
    """The report as plain text."""
    lines = ["SAME skill, Turkish and English (should match):"]
    for (first, second), score in sorted(zip(same, same_scores, strict=True), key=lambda x: x[1]):
        lines.append(f"  {score:.3f}  {first}  =  {second}")
    lines += ["", "DIFFERENT skills (must not match):"]
    for (first, second), score in sorted(
        zip(distinct, distinct_scores, strict=True), key=lambda x: -x[1]
    ):
        lines.append(f"  {score:.3f}  {first}  !=  {second}")

    advice = recommend_threshold(same_scores, distinct_scores)
    lines += [
        "",
        f"Lowest synonym pair:        {advice.lowest_synonym:.3f}",
        f"Highest look-alike pair:    {advice.highest_look_alike:.3f}",
        f"Gap:                        {advice.lowest_synonym - advice.highest_look_alike:+.3f}",
        "",
        "Threshold sweep:",
        "  threshold  synonyms matched  synonyms missed  false matches  precision  recall",
    ]
    for row in evaluate_thresholds(same_scores, distinct_scores):
        lines.append(
            f"  {row.threshold:>9.2f}  {row.matched_synonyms:>16}  {row.missed_synonyms:>15}  "
            f"{row.false_matches:>13}  {row.precision:>9.2f}  {row.recall:>6.2f}"
        )
    lines += [
        "",
        advice.note,
        f"Recommended: SEMANTIC_MATCH_THRESHOLD={advice.threshold}   (now: {configured})",
        "Put the value in your local .env file, then run the live tests again.",
    ]
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    """Run the calibration. Returns the process exit code."""
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles can't print every character
        sys.stdout.reconfigure(errors="replace")
    argparse.ArgumentParser(
        prog="python -m scripts.calibrate_matching", description=__doc__.split("\n")[0]
    ).parse_args(argv)
    try:
        settings = load_settings()
        configure_logging("INFO")  # counts only, never the texts
        service = build_embedding_service(settings)
        print(f"\nModel: {settings.embedding_model} (only skill names are sent)\n")
        same_scores = asyncio.run(pair_similarities(service, SAME_SKILL_PAIRS))
        distinct_scores = asyncio.run(pair_similarities(service, DISTINCT_SKILL_PAIRS))
    except ConfigurationError as error:
        print(error)
        return 1
    except BaseAppException as error:
        print(f"\nHATA [{error.code}]: {error.message}")
        return 1
    for line in render(
        SAME_SKILL_PAIRS,
        same_scores,
        DISTINCT_SKILL_PAIRS,
        distinct_scores,
        settings.semantic_match_threshold,
    ):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())

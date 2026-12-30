"""The question pool as the API serves it: categories, questions, and the skill-name routing.

The data is in ``pool_data``; this module only shapes it. Nothing here reads a person, calls a
model or touches the database: the same pool goes to everyone.
"""

from functools import cache
from typing import cast

from app.core.exceptions import UnknownInterviewCategoryError
from app.schemas.interview import CategoryId, Level, PoolCategory, PoolQuestion, QuestionKind
from app.services.interview.pool_data import CATEGORIES, QUESTIONS, CategorySpec

NOTICE = (
    "Bu sorular gerçek mülakat soruları değildir: her biri burada özgün olarak yazılmış çalışma "
    "örneğidir ve kategorinin dayandığı kamuya açık kaynaklara göre hazırlanmıştır. "
    "Hiçbir şirketin bu soruyu sorduğunu iddia etmiyoruz."
)


def category_ids() -> tuple[str, ...]:
    return tuple(spec.id for spec in CATEGORIES)


def _spec(category: str) -> CategorySpec:
    for spec in CATEGORIES:
        if spec.id == category:
            return spec
    raise UnknownInterviewCategoryError("There is no such interview category")


def title_of(category: str) -> str:
    return _spec(category).title


@cache
def _questions(category: str) -> tuple[PoolQuestion, ...]:
    _spec(category)
    return tuple(
        PoolQuestion(
            id=f"{category}-{number:02d}",
            category=cast(CategoryId, category),
            level=cast(Level, item.level),
            kind=cast(QuestionKind, item.kind),
            question=item.question,
            points=list(item.points),
            source="pool",
        )
        for number, item in enumerate(QUESTIONS[category], start=1)
    )


def questions_of(category: str) -> list[PoolQuestion]:
    return list(_questions(category))


def category_of(category: str) -> PoolCategory:
    spec = _spec(category)
    return PoolCategory(
        id=cast(CategoryId, spec.id),
        title=spec.title,
        description=spec.description,
        basis=spec.basis,
        aliases=list(spec.aliases),
        count=len(_questions(category)),
    )


def categories() -> list[PoolCategory]:
    return [category_of(spec.id) for spec in CATEGORIES]

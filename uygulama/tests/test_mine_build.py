"""F2-T2: the response builder of analyze-mine (AC-4 ... AC-9, AC-40, AC-41), no HTTP."""

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import CV
from app.schemas.evidence import EvidenceRow
from app.schemas.job_posting import JobPosting, LanguageRequirement
from app.schemas.matching import RequirementMatch
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.skill import Skill
from app.services.skills import (
    HybridSkillNormalizer,
    SkillDictionary,
    normalize_cv,
    normalize_job_posting,
)
from tests.test_scoring_service import toy_matcher

pytestmark = pytest.mark.anyio

NORMALIZER = HybridSkillNormalizer(SkillDictionary.bundled())
AS_OF = date(2026, 10, 1)
VERSION = "3f9a0c1d2e4b5a6f"
POSTING = JobPosting(job_title="Veri Analisti Stajyeri", mandatory_skills=["Python"])


def row(label: str, evidence: str, section: str = "skill", n: int = 0) -> EvidenceRow:
    return EvidenceRow.model_validate(
        {"id": f"{n:012x}", "section": section, "label": label, "evidence": evidence}
    )


ROWS = [
    row("Python", "Python ile haftalık satış raporları hazırladım.", n=1),
    row("SQL", "SQL", n=2),
    row("İngilizce", "İngilizce (iyi)", "language", n=3),
]


async def prepare(job: JobPosting, cv: CV) -> tuple[NormalizedJobPosting, NormalizedCV]:
    return await normalize_job_posting(job, NORMALIZER), await normalize_cv(cv, NORMALIZER)


def cv_of(**fields: Any) -> CV:
    return CV.model_validate(fields)


def build(scored: Any, rows: list[EvidenceRow] | None = None, **kw: Any) -> Any:
    from app.services.match.mine import build_mine_response

    return build_mine_response(
        scored, rows if rows is not None else ROWS, title="Veri Analisti Stajyeri",
        posting=POSTING, evidence_version=VERSION, **kw,
    )  # fmt: skip


async def scored_for(job: JobPosting, cv: CV) -> Any:
    from app.services.scoring import ScoringService

    return await ScoringService(toy_matcher()).score_with_matches(
        *await prepare(job, cv), as_of=AS_OF
    )


async def test_score_with_matches_gives_the_same_score_as_score() -> None:
    from app.services.scoring import ScoringService

    job = JobPosting(mandatory_skills=["Python", "Power BI"], preferred_skills=["SQL"])
    cv = cv_of(skills={"technical_skills": ["Python", "SQL"]})
    prepared = await prepare(job, cv)
    service = ScoringService(toy_matcher())

    scored = await service.score_with_matches(*prepared, as_of=AS_OF)
    plain = await service.score(*prepared, as_of=AS_OF)

    assert scored.result == plain
    assert [m.requirement.original for m in scored.mandatory] == ["Python", "Power BI"]
    assert [m.requirement.original for m in scored.preferred] == ["SQL"]


async def test_matched_evidence_is_the_bank_line_and_losses_are_ordered() -> None:
    job = JobPosting(
        mandatory_skills=["Python", "Power BI"], preferred_skills=["SQL", "Docker"],
    )  # fmt: skip
    cv = cv_of(skills={"technical_skills": ["Python", "SQL"]})
    scored = await scored_for(job, cv)

    answer = build(scored)

    items = answer.requirements
    assert [i.requirement for i in items] == ["Power BI", "Docker", "Python", "SQL"]
    assert items[0].loss > items[1].loss > 0 and items[0].kind == "mandatory"
    assert items[0].status == "missing" and items[0].evidence is None
    assert items[2].evidence == ROWS[0].evidence and items[3].evidence == "SQL"
    assert [i.loss for i in items[2:]] == [0, 0]
    assert answer.score == scored.result.score and answer.band in {"red", "yellow", "green"}
    assert answer.schema_version == 2 and answer.cache_hit is False
    assert answer.posting == POSTING
    assert answer.evidence_version == VERSION and answer.job.title == "Veri Analisti Stajyeri"


async def test_ties_in_loss_put_mandatory_first_then_posting_order() -> None:
    job = JobPosting(mandatory_skills=[], preferred_skills=["Docker", "Kafka", "Python"])
    cv = cv_of(skills={"technical_skills": ["Python"]})

    answer = build(await scored_for(job, cv))

    names = [i.requirement for i in answer.requirements]
    assert names == ["Docker", "Kafka", "Python"]


async def test_a_match_without_a_line_shows_the_name_in_the_cv() -> None:
    """A skill added by hand has no line of its own: the answer never fails for it."""
    job = JobPosting(mandatory_skills=["Python"])
    cv = cv_of(skills={"technical_skills": ["Python"]})
    scored = await scored_for(job, cv)

    item = build(scored, [row("Java", "Java")]).requirements[0]

    assert (item.status, item.evidence, item.loss) == ("matched", "Python", 0)


def test_a_match_without_a_candidate_is_still_refused() -> None:
    from app.services.match.mine import EvidenceLineNotFoundError, evidence_line

    skill = Skill(original="Python", canonical="python", resolution="unchanged")
    broken = RequirementMatch.model_construct(
        requirement=skill, candidate=None, similarity=1.0, status="matched", method="exact"
    )
    with pytest.raises(EvidenceLineNotFoundError):
        evidence_line(broken, ROWS)


BANDS = [(64, "red"), (65, "yellow"), (79, "yellow"), (80, "green")]


@pytest.mark.parametrize(("score", "band"), BANDS)
def test_band_thresholds(score: int, band: str) -> None:
    from app.services.match.mine import band_of

    assert band_of(score, locked=65, approved=80) == band


async def test_experience_loss_shows_when_everything_else_is_met() -> None:
    job = JobPosting(mandatory_skills=["Python"], minimum_years_of_experience=3)
    cv = cv_of(
        skills={"technical_skills": ["Python"]},
        work_experience=[
            {"company": "Örnek Veri A.Ş.", "job_title": "Stajyer",
             "start_date": "2026-04", "end_date": "2026-10"}
        ],
    )  # fmt: skip
    scored = await scored_for(job, cv)

    answer = build(scored)

    assert answer.score < 100
    assert answer.experience.required_years == 3 and answer.experience.multiplier < 1
    assert answer.experience.loss > 0
    assert answer.experience.loss <= 100 - answer.score
    assert answer.requirements[0].status == "matched"


async def test_full_experience_has_no_loss() -> None:
    job = JobPosting(mandatory_skills=["Python"], minimum_years_of_experience=1)
    cv = cv_of(
        skills={"technical_skills": ["Python"]},
        work_experience=[
            {"company": "Örnek Veri A.Ş.", "job_title": "Analist",
             "start_date": "2020-01", "end_date": "2024-01"}
        ],
    )  # fmt: skip

    answer = build(await scored_for(job, cv))

    assert answer.experience.loss == 0 and answer.score == 100


async def test_language_with_unreadable_level_is_level_unknown_not_near_miss() -> None:
    job = JobPosting(
        mandatory_skills=["Python"],
        language_requirements=[LanguageRequirement(name="İngilizce", level="B2", required=True)],
    )
    cv = cv_of(
        skills={"technical_skills": ["Python"]},
        languages=[{"name": "İngilizce", "proficiency": "iyi"}],
    )
    scored = await scored_for(job, cv)
    answer = build(scored)

    item = next(i for i in answer.requirements if i.type == "language")
    assert item.status == "level_unknown" and item.closest == "İngilizce (iyi)"

    absent = await scored_for(job, cv_of(skills={"technical_skills": ["Python"]}))
    item_missing = next(i for i in build(absent).requirements if i.type == "language")
    assert item_missing.status == "missing" and item_missing.closest is None
    assert item.loss == item_missing.loss and answer.score == build(absent).score

    no_level = JobPosting(
        mandatory_skills=["Python"],
        language_requirements=[LanguageRequirement(name="İngilizce", required=True)],
    )
    items = build(await scored_for(no_level, cv)).requirements
    assert next(i for i in items if i.type == "language").status == "matched"


def test_response_rules_are_enforced_by_the_schema() -> None:
    from app.schemas.mine import AnalyzeMineResponse

    base: dict[str, Any] = {
        "schema_version": 2, "score": 70, "band": "yellow", "job": {"title": None},
        "posting": POSTING.model_dump(mode="json"),
        "requirements": [], "experience": {"required_years": None, "found_years": None,
        "verified": True, "multiplier": 1.0, "loss": 0},
        "evidence_version": VERSION, "cache_hit": False,
    }  # fmt: skip
    item = {"requirement": "Power BI", "kind": "mandatory", "type": "skill",
            "status": "missing", "closest": None, "similarity": 0.1,
            "evidence": None, "loss": 20}  # fmt: skip
    AnalyzeMineResponse.model_validate({**base, "requirements": [item]})
    for change in (
        {"status": "belirsiz"},
        {"status": "near_miss"},  # no closest
        {"status": "matched", "loss": 0},  # no evidence
        {"loss": -1},
        {"evidence": "x"},  # evidence on a missing one
        {"extra": 1},
    ):
        with pytest.raises(ValidationError):
            AnalyzeMineResponse.model_validate({**base, "requirements": [{**item, **change}]})
    with pytest.raises(ValidationError):
        AnalyzeMineResponse.model_validate({**base, "schema_version": 1})


def test_request_rules() -> None:
    from app.schemas.mine import AnalyzeMineRequest

    text = "Python ve SQL bilen analist. " * 20
    ok = AnalyzeMineRequest.model_validate(
        {"job_text": text, "source_domain": "kariyer.net"}
    )
    assert ok.language == "tr"
    for domain in ("web", "unknown", "tr.linkedin.com", "isyeri.com.tr"):
        AnalyzeMineRequest.model_validate({"job_text": text, "source_domain": domain})
    bad_domains = ["https://x.com/a", "x.com/a", "x.com:8080", "a@b.com", "localhost", "X.com"]
    for domain in bad_domains:
        with pytest.raises(ValidationError):
            AnalyzeMineRequest.model_validate({"job_text": text, "source_domain": domain})
    short = ("a " * 149 + "a")[:299]
    padded_short = short.replace(" ", " " * 20)
    assert len(" ".join(short.split())) == 299
    assert len(" ".join(padded_short.split())) == 299
    for bad in (short, padded_short, "a" * 15_001, "a" * 60_001):
        with pytest.raises(ValidationError):
            AnalyzeMineRequest.model_validate({"job_text": bad, "source_domain": "web"})
    padded = " ".join(["abcd"] * 2900).replace(" ", " " * 2)  # 14 499 squeezed, 17 398 raw
    AnalyzeMineRequest.model_validate({"job_text": padded, "source_domain": "web"})
    extras: list[dict[str, Any]] = [{"url": "https://x.com/a"}, {"cv": {}}]
    for extra in extras:
        with pytest.raises(ValidationError):
            AnalyzeMineRequest.model_validate(
                {"job_text": text, "source_domain": "web", **extra}
            )


# === review round 1 ==================================================================


async def test_long_title_is_cut_at_a_word_and_blank_title_is_null() -> None:
    job = JobPosting(mandatory_skills=["Python"])
    scored = await scored_for(job, cv_of(skills={"technical_skills": ["Python"]}))
    long_title = "Kıdemli Kurumsal Veri Analitiği " * 6

    from app.services.match.mine import build_mine_response

    def title_of(title: str | None) -> str | None:
        return build_mine_response(
            scored, ROWS, title=title, posting=POSTING, evidence_version=VERSION
        ).job.title

    cut = title_of(long_title)
    assert cut is not None and len(cut) <= 120 and long_title.startswith(cut)
    assert not cut.endswith(" ") and long_title[len(cut)] == " "  # cut between words
    assert title_of("   ") is None and title_of(None) is None


def test_status_and_type_must_agree_and_experience_is_bounded() -> None:
    from app.schemas.mine import MineExperience, MineRequirement

    item: dict[str, Any] = {
        "requirement": "X", "kind": "mandatory", "type": "skill", "status": "missing",
        "closest": None, "similarity": 0.1, "evidence": None, "loss": 5,
    }  # fmt: skip
    bad_items: list[dict[str, Any]] = [
        {"type": "language", "status": "near_miss", "closest": "Y"},
        {"type": "field_of_study", "status": "near_miss", "closest": "Y"},
        {"type": "skill", "status": "level_unknown", "closest": "Y"},
        {"status": "matched", "evidence": "  ", "loss": 0},
        {"requirement": "   "},
    ]
    for change in bad_items:
        with pytest.raises(ValidationError):
            MineRequirement.model_validate({**item, **change})
    MineRequirement.model_validate({**item, "status": "near_miss", "closest": "Y"})
    MineRequirement.model_validate(
        {**item, "type": "language", "status": "level_unknown", "closest": "Y"}
    )

    ok_exp: dict[str, Any] = {
        "required_years": 3, "found_years": 0.5, "verified": True, "multiplier": 0.5, "loss": 4,
    }  # fmt: skip
    MineExperience.model_validate(ok_exp)
    for change in (
        {"required_years": -1}, {"found_years": -2.0}, {"multiplier": 0.0},
        {"multiplier": 1.0, "loss": 5},
    ):  # fmt: skip
        with pytest.raises(ValidationError):
            MineExperience.model_validate({**ok_exp, **change})


async def test_near_miss_band_follows_the_config_of_the_score() -> None:
    from app.services.match.mine import build_mine_response
    from app.services.scoring import ScoringConfig, ScoringService

    job = JobPosting(mandatory_skills=["alpha topic"])
    cv = cv_of(skills={"technical_skills": ["beta topic"]})
    prepared = await prepare(job, cv)
    from tests.embedding_fakes import FakeEmbeddingProvider

    provider = FakeEmbeddingProvider({"alpha topic": [1.0, 0.0], "beta topic": [0.62, 0.7846]})
    service = ScoringService(
        toy_matcher(provider), config=ScoringConfig(partial_credit_floor=0.6)
    )
    scored = await service.score_with_matches(*prepared, as_of=AS_OF)

    answer = build_mine_response(
        scored, ROWS, title=None, posting=POSTING, evidence_version=VERSION
    )

    assert answer.requirements[0].status == "near_miss"  # 0.62 is under the default floor 0.65


async def test_field_of_study_evidence_prefers_the_education_row() -> None:
    from app.services.match.mine import evidence_line

    rows = [
        row("Rapor", "Bilgisayar Mühendisliği ekibine rapor hazırladım.", "work_bullet", 5),
        row("Örnek Üniversitesi · Lisans · Bilgisayar Mühendisliği",
            "Örnek Üniversitesi · Lisans · Bilgisayar Mühendisliği · 2020 – 2024",
            "education", 6),
    ]  # fmt: skip
    candidate = Skill(
        original="Bilgisayar Mühendisliği", canonical="bilgisayar mühendisliği",
        resolution="unchanged",
    )  # fmt: skip
    requirement = Skill(
        original="Bölüm: Bilgisayar Mühendisliği", canonical="field_of_study:bölüm",
        resolution="unchanged",
    )  # fmt: skip
    match = RequirementMatch(
        requirement=requirement, candidate=candidate, similarity=1.0, status="matched",
        method="exact",
    )  # fmt: skip

    assert evidence_line(match, rows) == rows[1].evidence


def test_ok_example_numbers_come_from_the_formula() -> None:
    import json
    from pathlib import Path

    from app.services.scoring import ExperienceEstimate, score_matches
    from app.services.scoring.loss import requirement_losses

    example = json.loads(
        (Path(__file__).resolve().parent.parent / "contracts" / "examples"
         / "analyze-mine.ok.json").read_text(encoding="utf-8")
    )  # fmt: skip
    groups: dict[str, list[RequirementMatch]] = {"mandatory": [], "preferred": []}
    for item in example["requirements"]:
        prefix = "language:" if item["type"] == "language" else ""
        wanted = Skill(
            original=item["requirement"], canonical=prefix + item["requirement"].casefold(),
            resolution="unchanged",
        )  # fmt: skip
        if item["status"] == "matched":
            match = RequirementMatch(
                requirement=wanted, candidate=wanted, similarity=1.0, status="matched",
                method="exact",
            )  # fmt: skip
        else:
            closest = item["closest"]
            have = None if closest is None else Skill(
                original=closest, canonical=closest.casefold(), resolution="unchanged"
            )  # fmt: skip
            match = RequirementMatch(
                requirement=wanted, candidate=have, similarity=item["similarity"],
                status="missing", method="none" if have is None else "semantic",
            )  # fmt: skip
        groups[item["kind"]].append(match)
    exp = example["experience"]
    estimate = ExperienceEstimate(years=exp["found_years"] or 0.0, verifiable=exp["verified"])
    mandatory, preferred = groups["mandatory"], groups["preferred"]
    result = score_matches(
        mandatory, preferred, required_years=exp["required_years"], experience=estimate
    )
    mandatory_losses, preferred_losses = requirement_losses(
        mandatory, preferred, required_years=exp["required_years"], experience=estimate
    )

    assert example["score"] == result.score
    by_name = {
        m.requirement.original: loss
        for m, loss in zip([*mandatory, *preferred], [*mandatory_losses, *preferred_losses],
                           strict=True)
    }  # fmt: skip
    assert {i["requirement"]: i["loss"] for i in example["requirements"]} == by_name

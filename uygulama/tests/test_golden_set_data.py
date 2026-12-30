"""Tests for the golden set file (S2-1): acceptance criteria, label consistency and privacy.

The second half proves the integrity checks themselves work: each one is shown a case that
was deliberately broken and must complain.
"""

import copy
import json
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.text import fold
from tests.golden_set.checks import (
    REFERENCE_DATE,
    case_consistency_problems,
    coverage_problems,
    cv_experience_years,
    dataset_problems,
    guess_language,
    mentions,
    privacy_problems,
    scenario_problems,
)
from tests.golden_set.loader import DEFAULT_DATASET_PATH, bundled_golden_set, load_golden_set
from tests.golden_set.schema import (
    MAX_RANGE_WIDTH,
    STATUS_BANDS,
    GoldenCase,
    GoldenSet,
    MatchStatus,
    Scenario,
    SkillLabel,
    status_for_score,
)

GOLDEN = bundled_golden_set()
CASES = GOLDEN.cases
CASE_IDS = [case.id for case in CASES]
RAW: dict[str, Any] = json.loads(DEFAULT_DATASET_PATH.read_text(encoding="utf-8"))


def raw_case(case_id: str) -> dict[str, Any]:
    """A deep copy of one case as it is written in the file, ready to be broken."""
    return copy.deepcopy(next(case for case in RAW["cases"] if case["id"] == case_id))


def build(raw: dict[str, Any]) -> GoldenCase:
    return GoldenCase.model_validate(raw)


def golden_of(*raw_cases: dict[str, Any]) -> GoldenSet:
    return GoldenSet.model_validate({**RAW, "cases": list(raw_cases)})


def compact(value: Any) -> Any:
    """Drop None, empty lists and empty dicts, as the file does."""
    if isinstance(value, dict):
        cleaned = {key: compact(item) for key, item in value.items()}
        return {key: item for key, item in cleaned.items() if item not in (None, [], {})}
    if isinstance(value, list):
        return [compact(item) for item in value]
    return value


def of_scenario(scenario: Scenario) -> list[GoldenCase]:
    return [case for case in CASES if case.scenario is scenario]


# === acceptance criteria ===========================================================


def test_the_golden_set_has_at_least_ten_pairs() -> None:
    assert len(CASES) >= 10
    assert len(set(CASE_IDS)) == len(CASE_IDS)


def test_the_cases_are_diverse() -> None:
    assert len({case.job.title for case in CASES}) >= 10
    assert {case.scenario for case in CASES} >= {
        Scenario.PERFECT_MATCH,
        Scenario.COMPLETE_MISMATCH,
        Scenario.PARTIAL_MISSING_CRITICAL,
        Scenario.TITLE_DIFFERS_SKILLS_MATCH,
    }
    assert {case.cv_language for case in CASES} == {"tr", "en"}
    assert {case.job_language for case in CASES} == {"tr", "en"}
    assert any(case.cv_language != case.job_language for case in CASES)


def test_there_is_a_perfect_match_above_90() -> None:
    perfect = of_scenario(Scenario.PERFECT_MATCH)

    assert perfect
    for case in perfect:
        assert case.expected_score_range[0] > 90
        assert case.expected_status is MatchStatus.APPROVED
        assert case.expected_missing_critical_skills == ()


def test_there_is_a_complete_mismatch_below_40() -> None:
    mismatches = of_scenario(Scenario.COMPLETE_MISMATCH)

    assert mismatches
    for case in mismatches:
        assert case.expected_score_range[1] < 40
        assert case.expected_status is MatchStatus.LOCKED
        assert len(case.expected_missing_critical_skills) == len(
            case.job.annotations.required_skills
        )


def test_there_is_a_partial_match_missing_a_critical_skill_between_65_and_79() -> None:
    partial = of_scenario(Scenario.PARTIAL_MISSING_CRITICAL)

    assert partial
    for case in partial:
        low, high = case.expected_score_range
        assert low >= 65 and high <= 79
        assert case.expected_status is MatchStatus.WARNING_ACTIVE
        assert len(case.expected_missing_critical_skills) == 1


def test_there_are_roles_whose_titles_differ_but_core_skills_match() -> None:
    different_titles = of_scenario(Scenario.TITLE_DIFFERS_SKILLS_MATCH)

    assert different_titles
    for case in different_titles:
        cv_titles = {fold(job.job_title or "") for job in case.cv.work_experience}
        assert fold(case.job.title) not in cv_titles
        assert case.expected_missing_critical_skills == ()
        assert case.expected_status is MatchStatus.APPROVED


@pytest.mark.parametrize("raw", RAW["cases"], ids=CASE_IDS)
def test_every_pair_states_its_three_expected_outputs_explicitly(raw: dict[str, Any]) -> None:
    assert (
        isinstance(raw["expected_score_range"], list)
        and len(raw["expected_score_range"]) == 2
        and all(isinstance(bound, int) for bound in raw["expected_score_range"])
    )
    assert isinstance(raw["expected_missing_critical_skills"], list)
    assert all(isinstance(name, str) for name in raw["expected_missing_critical_skills"])
    assert raw["expected_status"] in {status.value for status in MatchStatus}


# === the file ======================================================================


def test_the_file_is_clean_utf8_json_with_unix_line_endings() -> None:
    data = DEFAULT_DATASET_PATH.read_bytes()

    assert b"\r" not in data
    assert data.endswith(b"\n")
    data.decode("utf-8")  # raises if invalid
    assert set(RAW) == {"schema_version", "description", "synthetic", "cases"}
    assert RAW["synthetic"] is True


def test_the_bundled_file_loads_and_matches_the_cached_copy() -> None:
    assert load_golden_set() == bundled_golden_set()


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_cvs_in_the_file_are_already_in_canonical_form(case: GoldenCase) -> None:
    """The production schema must not change anything: values are written as it stores them."""
    raw = next(item for item in RAW["cases"] if item["id"] == case.id)["cv"]

    assert compact(case.cv.model_dump(mode="json")) == compact(raw)


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_labels_agree_with_the_job_text_and_the_cv(case: GoldenCase) -> None:
    assert case_consistency_problems(case) == []


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_each_case_lives_up_to_its_scenario(case: GoldenCase) -> None:
    assert scenario_problems(case) == []


def test_the_whole_file_passes_every_check() -> None:
    assert coverage_problems(GOLDEN) == []
    assert privacy_problems(GOLDEN) == []
    assert dataset_problems(GOLDEN) == []


# === privacy: nothing real ===========================================================


def test_all_contact_data_is_fictional() -> None:
    for case in CASES:
        contact = case.cv.contact
        assert contact.email is not None and contact.email.endswith("@example.com")
        assert contact.phone is None
        assert contact.linkedin_url is None and contact.github_url is None
        assert contact.website_url is None


def test_the_file_contains_no_web_addresses_or_phone_like_numbers() -> None:
    text = DEFAULT_DATASET_PATH.read_text(encoding="utf-8")

    assert "http" not in text and "www." not in text and "linkedin" not in text.lower()
    assert "+90" not in text


# === schema rules ==================================================================


def test_score_bands_cover_0_to_100_without_gaps_or_overlaps() -> None:
    bands = sorted(STATUS_BANDS.values())

    assert bands[0][0] == 0 and bands[-1][1] == 100
    for (_, previous_end), (next_start, _) in zip(bands, bands[1:], strict=False):
        assert next_start == previous_end + 1


@pytest.mark.parametrize(
    ("score", "status"),
    [
        (0, MatchStatus.LOCKED),
        (64, MatchStatus.LOCKED),
        (64.9, MatchStatus.LOCKED),
        (65, MatchStatus.WARNING_ACTIVE),
        (79, MatchStatus.WARNING_ACTIVE),
        (79.9, MatchStatus.WARNING_ACTIVE),
        (80, MatchStatus.APPROVED),
        (100, MatchStatus.APPROVED),
    ],
)
def test_status_for_score_follows_the_thresholds(score: float, status: MatchStatus) -> None:
    assert status_for_score(score) is status


def test_every_expected_range_is_narrow_and_inside_its_status_band() -> None:
    for case in CASES:
        low, high = case.expected_score_range
        band_low, band_high = STATUS_BANDS[case.expected_status]
        assert 0 <= low <= high <= 100
        assert high - low <= MAX_RANGE_WIDTH
        assert band_low <= low and high <= band_high


def _change(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def apply(raw: dict[str, Any]) -> None:
        target: Any = raw
        *parents, last = path.split(".")
        for part in parents:
            target = target[int(part)] if part.isdigit() else target[part]
        target[last] = value

    return apply


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_change("expected_score_range", [50, 70]), "wider than"),
        (_change("expected_score_range", [90, 80]), "0 <= min <= max <= 100"),
        (_change("expected_score_range", [95, 101]), "0 <= min <= max <= 100"),
        (_change("expected_score_range", [75, 85]), "does not lie inside"),
        (_change("expected_status", "LOCKED"), "does not lie inside"),
        (_change("expected_missing_critical_skills", ["Rust"]), "not among the required skills"),
        (_change("expected_missing_critical_skills", ["Python", "python"]), "must not repeat"),
        (_change("id", "Not Kebab"), "kebab-case"),
        (_change("scenario", "something_else"), "scenario"),
        (_change("cv_language", "de"), "cv_language"),
        (_change("rationale", "too short"), "rationale"),
        (_change("unexpected_field", 1), "unexpected_field"),
    ],
    ids=[
        "range-too-wide",
        "range-reversed",
        "range-over-100",
        "range-crosses-bands",
        "status-contradicts-range",
        "missing-skill-not-required",
        "missing-skill-repeated",
        "id-not-kebab",
        "unknown-scenario",
        "unknown-language",
        "rationale-too-short",
        "extra-field",
    ],
)
def test_the_schema_rejects_incoherent_cases(
    change: Callable[[dict[str, Any]], None], message: str
) -> None:
    raw = raw_case("perfect-backend-python-en")
    change(raw)

    with pytest.raises(ValidationError, match=message):
        build(raw)


def test_duplicate_case_ids_and_wrong_headers_are_rejected() -> None:
    first = raw_case("perfect-backend-python-en")

    with pytest.raises(ValidationError, match="duplicate case ids"):
        golden_of(first, copy.deepcopy(first))
    with pytest.raises(ValidationError, match="schema_version"):
        GoldenSet.model_validate({**RAW, "schema_version": 2})
    with pytest.raises(ValidationError, match="synthetic"):
        GoldenSet.model_validate({**RAW, "synthetic": False})


def test_shorthands_in_the_file_are_expanded() -> None:
    raw = raw_case("perfect-backend-python-en")
    raw["job"]["description"] = [
        "First line of the posting, long enough to be valid on its own.",
        "Second.",
    ]
    raw["job"]["description"] += ["Third line, so that the text passes the minimum length check."]
    raw["job"]["annotations"]["required_skills"] = [
        "Python",
        {"name": "FastAPI", "aliases": ["fast api"]},
    ]
    raw["expected_missing_critical_skills"] = []

    case = build(raw)

    assert case.job.description.count("\n") == 2
    assert case.job.annotations.required_skills[0] == SkillLabel(name="Python")
    assert case.job.annotations.required_skills[1].terms == ("FastAPI", "fast api")


def test_the_engine_input_leaves_out_the_labels() -> None:
    job = CASES[0].job.to_input()

    assert type(job).__name__ == "JobInput"
    assert not hasattr(job, "annotations")
    assert job.description == CASES[0].job.description


# === helpers =======================================================================


def test_fold_and_mentions_work_on_whole_words_in_both_languages() -> None:
    assert fold("  İŞ  Hukuku\n") == "iş hukuku"
    assert fold("ISPARTA ılık") == fold("Isparta ILIK") == "isparta ilik"
    assert mentions("Python'da ve C++ ile", ["python"])
    assert mentions("Kullandığım araçlar: C++, Go", ["C++"])
    assert not mentions("Typescript experience", ["Script"])
    assert not mentions("Javascript", ["Java"])
    assert mentions("Experience with Machine Learning.", ["machine learning"])
    assert mentions("Makine Öğrenmesi modelleri", ["Makine ÖĞRENMESİ"])


def test_guess_language_reads_common_words() -> None:
    assert guess_language("Aranan nitelikler ve tercih sebebi için bir şey") == "tr"
    assert guess_language("Experience with the tools and years of work") == "en"
    assert guess_language("Python SQL") is None


def test_experience_years_are_computed_against_a_fixed_reference_date() -> None:
    cv = build(raw_case("experience-gap-junior-vs-senior-en")).cv

    assert REFERENCE_DATE == (2026, 10)
    assert cv_experience_years(cv) == pytest.approx(23 / 12)  # 18 months at one job, 5 at the other


# === the checks catch broken data (each case below is deliberately wrong) ==========


def add_to_cv_skills(raw: dict[str, Any], skill: str) -> None:
    raw["cv"]["skills"]["technical_skills"].append(skill)


@pytest.mark.parametrize(
    ("case_id", "break_it", "expected_fragment"),
    [
        (
            "partial-backend-missing-kubernetes-en",
            lambda raw: add_to_cv_skills(raw, "Kubernetes"),
            "expected to be missing, but the CV mentions it",
        ),
        (
            "partial-backend-missing-kubernetes-en",
            lambda raw: add_to_cv_skills(raw, "k8s"),
            "expected to be missing, but the CV mentions it",
        ),
        (
            "partial-backend-missing-kubernetes-en",
            lambda raw: raw.update(expected_missing_critical_skills=[]),
            "absent from the CV, but not listed as missing",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw["job"]["annotations"]["required_skills"].append("Rust"),
            "labelled but the job description never mentions it",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw["job"]["annotations"].update(preferred_skills=["Terraform"]),
            "labelled but the job description never mentions it",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw["job"]["annotations"].update(min_years_experience=20),
            "approved, but the CV has",
        ),
        (
            "perfect-digital-marketing-tr",
            lambda raw: raw.update(cv_language="en"),
            "cv_language is 'en'",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw.update(job_language="tr"),
            "job_language is 'tr'",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw["cv"]["work_experience"][0].update(start_date="last spring"),
            "needs a start and end date",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw["cv"].update(work_experience=[]),
            "the CV has no work experience",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw["cv"]["skills"].update(technical_skills=[]),
            "lists no technical skills",
        ),
    ],
    ids=[
        "missing-skill-is-in-cv",
        "missing-skill-alias-is-in-cv",
        "absent-skill-not-listed-as-missing",
        "required-skill-not-in-posting",
        "preferred-skill-not-in-posting",
        "approved-without-enough-experience",
        "cv-language-mislabelled",
        "job-language-mislabelled",
        "unreadable-date",
        "no-experience",
        "no-technical-skills",
    ],
)
def test_the_consistency_check_catches(
    case_id: str, break_it: Callable[[dict[str, Any]], None], expected_fragment: str
) -> None:
    raw = raw_case(case_id)
    break_it(raw)

    problems = case_consistency_problems(build(raw))

    assert any(expected_fragment in problem for problem in problems), problems


@pytest.mark.parametrize(
    ("case_id", "break_it", "expected_fragment"),
    [
        (
            "perfect-backend-python-en",
            lambda raw: raw.update(expected_score_range=[84, 92]),
            "must be above 90",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw.update(expected_missing_critical_skills=["Docker"]),
            "approved with nothing missing",
        ),
        (
            "perfect-backend-python-en",
            lambda raw: raw["job"]["annotations"].update(preferred_skills=["Redis", "Terraform"]),
            "every preferred skill must be in the CV",
        ),
        (
            "strong-match-supply-chain-tr",
            lambda raw: raw.update(expected_score_range=[90, 100]),
            "must be in [80, 92]",
        ),
        (
            "strong-match-supply-chain-tr",
            lambda raw: add_to_cv_skills(raw, "Lojistik planlama"),
            "a preferred skill must be missing",
        ),
        (
            "mismatch-chef-vs-data-scientist",
            lambda raw: raw.update(
                expected_score_range=[0, 12], expected_missing_critical_skills=["SQL"]
            ),
            "every required skill must be missing",
        ),
        (
            "partial-backend-missing-kubernetes-en",
            lambda raw: raw.update(expected_score_range=[80, 88], expected_status="APPROVED"),
            "must be in [65, 79]",
        ),
        (
            "partial-backend-missing-kubernetes-en",
            lambda raw: raw.update(expected_missing_critical_skills=["Kubernetes", "Docker"]),
            "exactly one critical skill",
        ),
        (
            "title-differs-software-engineer-vs-backend-en",
            lambda raw: raw["job"].update(title="Software Engineer"),
            "too close to",
        ),
        (
            "title-differs-software-engineer-vs-backend-en",
            lambda raw: raw.update(expected_missing_critical_skills=["Git"]),
            "approved with nothing missing",
        ),
        (
            "cross-language-ml-engineer-tr-en",
            lambda raw: raw.update(job_language="tr"),
            "must differ in language",
        ),
        (
            "cross-language-ml-engineer-tr-en",
            lambda raw: [
                label.pop("aliases", None)
                for label in raw["job"]["annotations"]["required_skills"]
                if isinstance(label, dict)
            ],
            "need aliases",
        ),
        (
            "boundary-below-warning-frontend-en",
            lambda raw: raw.update(expected_score_range=[70, 78], expected_status="WARNING_ACTIVE"),
            "must be locked",
        ),
        (
            "boundary-below-warning-frontend-en",
            lambda raw: raw.update(expected_missing_critical_skills=["Jest"]),
            "two or more critical skills",
        ),
        (
            "boundary-above-approved-devops-en-tr",
            lambda raw: raw.update(expected_score_range=[88, 96]),
            "touching the 80 threshold",
        ),
        (
            "experience-gap-junior-vs-senior-en",
            lambda raw: raw["job"]["annotations"].update(min_years_experience=3),
            "at least 5 years",
        ),
        (
            "experience-gap-junior-vs-senior-en",
            lambda raw: raw.update(expected_score_range=[80, 88], expected_status="APPROVED"),
            "must not be approved",
        ),
        (
            "experience-gap-junior-vs-senior-en",
            lambda raw: raw["cv"]["work_experience"][0].update(start_date="2018-01"),
            "3 years less experience",
        ),
        (
            "adjacent-field-qa-vs-backend-en-tr",
            lambda raw: raw.update(expected_missing_critical_skills=[]),
            "some, but not all",
        ),
        (
            "adjacent-field-qa-vs-backend-en-tr",
            lambda raw: raw.update(expected_score_range=[70, 78], expected_status="WARNING_ACTIVE"),
            "must be locked",
        ),
    ],
    ids=[
        "perfect-below-91",
        "perfect-with-a-gap",
        "perfect-without-all-preferred-skills",
        "strong-too-high",
        "strong-without-a-gap",
        "mismatch-with-overlap",
        "partial-in-the-wrong-band",
        "partial-with-two-gaps",
        "titles-not-different",
        "title-differs-with-a-gap",
        "cross-language-same-language",
        "cross-language-without-aliases",
        "boundary-below-not-locked",
        "boundary-below-one-gap",
        "boundary-above-far-from-threshold",
        "gap-not-a-senior-role",
        "gap-but-approved",
        "gap-without-a-gap",
        "adjacent-without-overlap",
        "adjacent-not-locked",
    ],
)
def test_the_scenario_check_catches(
    case_id: str, break_it: Callable[[dict[str, Any]], None], expected_fragment: str
) -> None:
    raw = raw_case(case_id)
    break_it(raw)

    problems = scenario_problems(build(raw))

    assert any(expected_fragment in problem for problem in problems), problems


def test_the_coverage_check_catches_a_thin_file() -> None:
    thin = golden_of(
        raw_case("perfect-backend-python-en"),
        raw_case("mismatch-accountant-vs-devops-en"),
        raw_case("boundary-below-warning-frontend-en"),
    )

    problems = "\n".join(coverage_problems(thin))

    assert "at least 10 cases" in problems
    assert "'partial_missing_critical'" in problems
    assert "'title_differs_skills_match'" in problems
    assert "status WARNING_ACTIVE" in problems
    assert "different languages" in problems
    assert "different job titles" in problems


def test_the_coverage_check_catches_a_missing_language() -> None:
    english_only = golden_of(
        *[raw for raw in map(raw_case, CASE_IDS) if raw["cv_language"] == "en"]
    )

    assert any("cv_language must cover" in problem for problem in coverage_problems(english_only))


def with_summary(text: str) -> Callable[[dict[str, Any]], None]:
    return lambda raw: raw["cv"].update(summary=text)


@pytest.mark.parametrize(
    ("break_it", "expected_fragment"),
    [
        (
            lambda raw: raw["cv"]["contact"].update(email="john.doe@gmail.com"),
            "e-mail address outside",
        ),
        (
            lambda raw: raw["cv"]["contact"].update(email="john.doe@company.com.tr"),
            "e-mail address outside",
        ),
        (
            lambda raw: raw["cv"]["contact"].update(phone="+90 532 123 45 67"),
            "contact.phone must stay empty",
        ),
        (
            lambda raw: raw["cv"]["contact"].update(full_name="John Smith"),
            "reserved fictional surname",
        ),
        (
            lambda raw: raw["cv"]["contact"].update(full_name="Ayşe Yılmaz"),
            "reserved fictional surname",
        ),
        (
            lambda raw: raw["cv"]["contact"].update(linkedin_url="https://example.com/in/john"),
            "linkedin_url must stay empty",
        ),
        (
            lambda raw: raw["cv"]["work_experience"][0].update(company="Real Bank A.Ş."),
            "reserved fictional prefix",
        ),
        (
            lambda raw: raw["cv"]["education"][0].update(institution="Boğaziçi Üniversitesi"),
            "reserved fictional prefix",
        ),
        (lambda raw: raw["job"].update(company="Real Corp"), "reserved fictional prefix"),
        (with_summary("Reach me at 0532 123 45 67 any time."), "phone number, ID or IBAN"),
        (with_summary("Call +44 20 7946 0958 for references."), "phone number, ID or IBAN"),
        (with_summary("Identity number 12345678901 is on file."), "phone number, ID or IBAN"),
        (
            with_summary("Pay to TR33 0006 1005 1978 6457 8413 26 please."),
            "phone number, ID or IBAN",
        ),
        (with_summary("Portfolio at https://my-real-site.dev/me"), "contains a web address"),
        (with_summary("See www.my-real-site.dev for details"), "contains a web address"),
        (with_summary("Mail jane@example.com or jane@gmail.com"), "e-mail address outside"),
    ],
    ids=[
        "real-mail-provider",
        "company-mail-domain",
        "phone-in-contact",
        "real-surname",
        "real-turkish-name",
        "profile-url-in-contact",
        "real-looking-employer",
        "real-university",
        "real-looking-job-company",
        "turkish-phone-in-text",
        "international-phone-in-text",
        "national-id-in-text",
        "iban-in-text",
        "url-in-text",
        "www-in-text",
        "second-mail-outside",
    ],
)
def test_the_privacy_check_catches(
    break_it: Callable[[dict[str, Any]], None], expected_fragment: str
) -> None:
    raw = raw_case("perfect-backend-python-en")
    break_it(raw)

    problems = privacy_problems(golden_of(raw))

    assert any(expected_fragment in problem for problem in problems), problems


def test_the_privacy_check_accepts_all_reserved_example_domains() -> None:
    for domain in ("example.com", "example.org", "example.net", "EXAMPLE.COM"):
        raw = raw_case("perfect-backend-python-en")
        raw["cv"]["contact"]["email"] = f"someone@{domain}"

        assert privacy_problems(golden_of(raw)) == []


def test_dataset_problems_names_the_case_it_found_them_in() -> None:
    broken = raw_case("partial-backend-missing-kubernetes-en")
    add_to_cv_skills(broken, "Kubernetes")

    problems = dataset_problems(golden_of(broken))

    assert any(problem.startswith("partial-backend-missing-kubernetes-en:") for problem in problems)

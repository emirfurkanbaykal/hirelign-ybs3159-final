"""Tests for the golden set evaluation harness and its command line (S2-1).

The real matching engine does not exist yet. These tests use stand-in engines (an *oracle*
that answers with exactly the labels, and deliberately wrong ones) to prove that the
infrastructure iterates over the file, compares correctly and reports clearly.
"""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.core.cv import CVNotACVError
from app.schemas.cv import CV
from tests.golden_set import __main__ as cli
from tests.golden_set.evaluation import (
    CaseResult,
    EvaluationReport,
    GoldenMatcher,
    ObservedMatch,
    canonical_skill,
    evaluate_case,
    evaluate_golden_set,
    judge,
    render_report,
)
from tests.golden_set.loader import DEFAULT_DATASET_PATH, bundled_golden_set
from tests.golden_set.schema import GoldenCase, JobInput, MatchStatus, Scenario

GOLDEN = bundled_golden_set()
PARTIAL = GOLDEN.case("partial-backend-missing-kubernetes-en")  # range [68, 78], missing Kubernetes
MISMATCH = GOLDEN.case("mismatch-chef-vs-data-scientist")  # range [0, 15], four missing skills


class OracleMatcher:
    """Answers with exactly what the labels expect: the harness must pass it on every case."""

    def __init__(self) -> None:
        self._by_posting = {case.job.description: case for case in GOLDEN.cases}
        self.received: list[tuple[CV, JobInput]] = []

    async def match(self, cv: CV, job: JobInput) -> ObservedMatch:
        self.received.append((cv, job))
        case = self._by_posting[job.description]
        low, high = case.expected_score_range
        return ObservedMatch(
            (low + high) / 2, case.expected_status, case.expected_missing_critical_skills
        )


class ConstantMatcher:
    """Gives the same answer for everything."""

    def __init__(self, score: float, status: MatchStatus, missing: tuple[str, ...] = ()) -> None:
        self._answer = ObservedMatch(score, status, missing)

    async def match(self, cv: CV, job: JobInput) -> ObservedMatch:
        return self._answer


def make_oracle() -> GoldenMatcher:
    return OracleMatcher()


def make_always_wrong() -> GoldenMatcher:
    return ConstantMatcher(50, MatchStatus.LOCKED)


ORACLE_INSTANCE = OracleMatcher()
NOT_AN_ENGINE = 42


def observed(score: float, status: MatchStatus, *missing: str) -> ObservedMatch:
    return ObservedMatch(score, status, tuple(missing))


# === the oracle passes everything ====================================================


@pytest.mark.anyio
async def test_an_engine_that_knows_the_labels_passes_every_case() -> None:
    report = await evaluate_golden_set(GOLDEN, OracleMatcher())

    assert report.total == len(GOLDEN.cases) >= 10
    assert report.failed == 0 and report.passed == report.total
    assert report.pass_rate == report.score_in_range_rate == report.status_accuracy == 1.0
    assert report.missing_skill_precision == report.missing_skill_recall == 1.0
    assert [result.case_id for result in report.results] == [case.id for case in GOLDEN.cases]


@pytest.mark.anyio
async def test_the_engine_receives_the_cv_and_the_posting_but_never_the_labels() -> None:
    oracle = OracleMatcher()

    await evaluate_golden_set(GOLDEN, oracle)

    assert len(oracle.received) == len(GOLDEN.cases)
    for (cv, job), case in zip(oracle.received, GOLDEN.cases, strict=True):
        assert cv == case.cv
        assert type(job) is JobInput  # not GoldenJob: no annotations, no expected values
        assert not hasattr(job, "annotations")
        assert job.title == case.job.title and job.description == case.job.description


# === judging one observation =========================================================


def test_a_score_at_either_edge_of_the_range_passes_and_just_outside_fails() -> None:
    low, high = PARTIAL.expected_score_range

    for score in (low, high, (low + high) / 2):
        assert judge(PARTIAL, observed(score, MatchStatus.WARNING_ACTIVE, "Kubernetes")).passed
    for score in (low - 0.5, high + 0.5):
        result = judge(PARTIAL, observed(score, MatchStatus.WARNING_ACTIVE, "Kubernetes"))
        assert not result.passed and not result.score_ok
        assert any("outside the expected range [68, 78]" in problem for problem in result.problems)


def test_a_wrong_status_fails_even_with_the_right_score() -> None:
    result = judge(PARTIAL, observed(73, MatchStatus.APPROVED, "Kubernetes"))

    assert result.score_ok and not result.status_ok
    assert any("differs from the expected WARNING_ACTIVE" in problem for problem in result.problems)


def test_a_status_that_contradicts_the_engines_own_score_is_reported() -> None:
    perfect = GOLDEN.case("perfect-backend-python-en")

    assert judge(perfect, observed(95, MatchStatus.APPROVED)).passed

    contradictory = judge(perfect, observed(70, MatchStatus.APPROVED))
    assert any("does not fit the score 70" in problem for problem in contradictory.problems)


def test_missing_skills_must_match_exactly() -> None:
    assert judge(PARTIAL, observed(73, MatchStatus.WARNING_ACTIVE, "Kubernetes")).missing_ok

    overlooked = judge(PARTIAL, observed(73, MatchStatus.WARNING_ACTIVE))
    assert not overlooked.missing_ok and overlooked.skills_overlooked == 1
    assert any("not reported: ['Kubernetes']" in problem for problem in overlooked.problems)

    extra = judge(PARTIAL, observed(73, MatchStatus.WARNING_ACTIVE, "Kubernetes", "Docker"))
    assert not extra.missing_ok and extra.skills_unexpected == 1
    assert any("not expected: ['Docker']" in problem for problem in extra.problems)


def test_skills_are_recognised_by_alias_and_regardless_of_case() -> None:
    for wording in ("k8s", "K8S", "kubernetes", "  Kubernetes "):
        assert judge(PARTIAL, observed(73, MatchStatus.WARNING_ACTIVE, wording)).passed, wording


def test_a_skill_that_is_not_required_counts_as_unexpected() -> None:
    for wrong in ("Rust", "AWS"):  # AWS is only preferred, not a critical skill
        result = judge(PARTIAL, observed(73, MatchStatus.WARNING_ACTIVE, "Kubernetes", wrong))
        assert result.skills_unexpected == 1 and not result.missing_ok


def test_reporting_the_same_skill_twice_is_not_a_second_error() -> None:
    assert judge(PARTIAL, observed(73, MatchStatus.WARNING_ACTIVE, "Kubernetes", "k8s")).passed


def test_a_case_with_nothing_missing_fails_if_the_engine_reports_something() -> None:
    perfect = GOLDEN.case("perfect-backend-python-en")

    result = judge(perfect, observed(96, MatchStatus.APPROVED, "Docker"))

    assert result.skills_unexpected == 1 and not result.passed


def test_canonical_skill_maps_wordings_to_the_label_name() -> None:
    labels = GOLDEN.case("cross-language-ml-engineer-tr-en").job.annotations.required_skills

    assert canonical_skill("makine öğrenmesi", labels) == "Machine Learning"
    assert canonical_skill("DERİN ÖĞRENME", labels) == "Deep Learning"
    assert canonical_skill("python", labels) == "Python"
    assert canonical_skill("MLOps", labels) is None  # preferred, not required


# === engine failures =================================================================


class FailingMatcher:
    """Raises for one posting and answers with the labels for all others."""

    def __init__(self, failing_case: GoldenCase, error: Exception) -> None:
        self._failing = failing_case.job.description
        self._error = error
        self._oracle = OracleMatcher()

    async def match(self, cv: CV, job: JobInput) -> ObservedMatch:
        if job.description == self._failing:
            raise self._error
        return await self._oracle.match(cv, job)


@pytest.mark.anyio
async def test_an_engine_failure_fails_that_case_and_the_run_goes_on() -> None:
    secret = "john.doe@example.com worked at Acme Corp"
    matcher = FailingMatcher(PARTIAL, RuntimeError(secret))

    report = await evaluate_golden_set(GOLDEN, matcher)

    assert report.failed == 1 and report.passed == report.total - 1
    failed = next(result for result in report.results if not result.passed)
    assert failed.case_id == PARTIAL.id and failed.observed is None
    assert failed.problems == ("the engine failed: RuntimeError",)
    assert failed.skills_overlooked == 1  # the engine could not find the expected gap
    assert secret not in "\n".join(render_report(report))  # the error message is never repeated


@pytest.mark.anyio
async def test_application_errors_are_reported_with_their_code() -> None:
    matcher = FailingMatcher(PARTIAL, CVNotACVError("not a cv"))

    result = await evaluate_case(PARTIAL, matcher)

    assert result.problems == ("the engine failed: CVNotACVError [cv_not_a_cv]",)


# === running a selection ============================================================


@pytest.mark.anyio
async def test_only_the_selected_cases_run_in_file_order() -> None:
    chosen = [GOLDEN.cases[5].id, GOLDEN.cases[1].id]

    report = await evaluate_golden_set(GOLDEN, OracleMatcher(), only=chosen)

    assert [result.case_id for result in report.results] == [GOLDEN.cases[1].id, GOLDEN.cases[5].id]


@pytest.mark.anyio
async def test_an_unknown_case_id_is_an_error() -> None:
    with pytest.raises(ValueError, match="unknown case ids: \\['nope'\\]"):
        await evaluate_golden_set(GOLDEN, OracleMatcher(), only=["nope", GOLDEN.cases[0].id])


@pytest.mark.anyio
async def test_a_poor_engine_is_scored_case_by_case() -> None:
    """An engine that says "50, locked, nothing missing" about everything."""
    report = await evaluate_golden_set(GOLDEN, ConstantMatcher(50, MatchStatus.LOCKED))

    locked = sum(case.expected_status is MatchStatus.LOCKED for case in GOLDEN.cases)
    in_range = [
        case.id
        for case in GOLDEN.cases
        if case.expected_score_range[0] <= 50 <= case.expected_score_range[1]
    ]
    assert report.passed == 0  # it never reports a missing skill, so no case with a gap can pass
    assert report.status_accuracy == locked / report.total
    assert report.score_in_range_rate == len(in_range) / report.total
    assert report.missing_skill_precision is None  # it reported nothing
    assert report.missing_skill_recall == 0.0  # and found none of the real gaps


# === report arithmetic ===============================================================


def result(
    case_id: str = "c",
    scenario: Scenario = Scenario.PERFECT_MATCH,
    *,
    passed: bool = True,
    score_ok: bool = True,
    status_ok: bool = True,
    found: int = 0,
    unexpected: int = 0,
    overlooked: int = 0,
) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        scenario=scenario,
        observed=None,
        score_ok=score_ok,
        status_ok=status_ok,
        missing_ok=not unexpected and not overlooked,
        problems=() if passed else ("something went wrong",),
        skills_found=found,
        skills_unexpected=unexpected,
        skills_overlooked=overlooked,
    )


def test_report_rates_and_precision_recall_are_computed_over_all_cases() -> None:
    report = EvaluationReport(
        (
            result("a", found=2),
            result("b", passed=False, score_ok=False, found=1, overlooked=1),
            result("c", passed=False, status_ok=False, unexpected=2),
            result("d"),
        )
    )

    assert (report.total, report.passed, report.failed) == (4, 2, 2)
    assert report.pass_rate == 0.5
    assert report.score_in_range_rate == 0.75
    assert report.status_accuracy == 0.75
    assert report.missing_skill_precision == pytest.approx(3 / 5)  # 3 correct of 5 reported
    assert report.missing_skill_recall == pytest.approx(3 / 4)  # 3 found of 4 expected


def test_report_figures_are_none_when_there_is_nothing_to_divide_by() -> None:
    nothing = EvaluationReport(())
    assert nothing.total == 0 and nothing.pass_rate is None and nothing.status_accuracy is None

    no_skills = EvaluationReport((result("a"),))
    assert no_skills.missing_skill_precision is None and no_skills.missing_skill_recall is None


def test_results_are_grouped_by_scenario_in_first_seen_order() -> None:
    report = EvaluationReport(
        (
            result("a", Scenario.COMPLETE_MISMATCH),
            result("b", Scenario.PERFECT_MATCH, passed=False),
            result("c", Scenario.COMPLETE_MISMATCH, passed=False),
            result("d", Scenario.PERFECT_MATCH),
        )
    )

    assert list(report.by_scenario().items()) == [
        ("complete_mismatch", (1, 2)),
        ("perfect_match", (1, 2)),
    ]


@pytest.mark.anyio
async def test_the_rendered_report_lists_totals_scenarios_and_every_problem() -> None:
    report = await evaluate_golden_set(GOLDEN, ConstantMatcher(50, MatchStatus.LOCKED))

    text = "\n".join(render_report(report))

    assert f"Cases: {report.total}" in text and "pass rate:" in text
    assert "By scenario:" in text and "perfect_match" in text
    assert "Problems:" in text
    assert "perfect-backend-python-en:" in text and "outside the expected range [92, 100]" in text


@pytest.mark.anyio
async def test_a_clean_report_has_no_problem_section() -> None:
    text = "\n".join(render_report(await evaluate_golden_set(GOLDEN, OracleMatcher())))

    assert "Problems:" not in text and "pass rate: 100%" in text and "n/a" not in text


def test_a_report_without_figures_prints_n_a() -> None:
    text = "\n".join(render_report(EvaluationReport(())))

    assert "pass rate: n/a" in text and "precision n/a" in text


# === command line ====================================================================


def test_without_arguments_the_file_is_checked_and_summarised(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = cli.main([])

    output = capsys.readouterr().out
    assert code == 0
    assert f"Golden set: {len(GOLDEN.cases)} cases" in output
    for case in GOLDEN.cases:
        assert case.id in output
    assert "[ 92, 100] APPROVED" in output and "Checks passed" in output
    assert "pass rate" not in output  # no engine was given


def test_an_engine_can_be_given_as_a_function_or_an_object(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for spec in (
        "tests.test_golden_set_evaluation:make_oracle",
        "tests.test_golden_set_evaluation:ORACLE_INSTANCE",
    ):
        code = cli.main(["--matcher", spec])

        output = capsys.readouterr().out
        assert code == 0, spec
        assert f"Cases: {len(GOLDEN.cases)} · passed: {len(GOLDEN.cases)}" in output


def test_failing_cases_give_exit_code_1_and_are_listed(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--matcher", "tests.test_golden_set_evaluation:make_always_wrong"])

    output = capsys.readouterr().out
    assert code == 1
    assert "Problems:" in output and "perfect-backend-python-en:" in output


def test_a_single_case_can_be_selected(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        [
            "--matcher",
            "tests.test_golden_set_evaluation:make_oracle",
            "--case",
            "perfect-backend-python-en",
        ]
    )

    assert code == 0
    assert "Cases: 1 · passed: 1" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--matcher", "no_colon_here"], "package.module:attribute"),
        (["--matcher", "tests.does_not_exist:thing"], "cannot import"),
        (["--matcher", "tests.test_golden_set_evaluation:missing_attribute"], "cannot import"),
        (["--matcher", "tests.test_golden_set_evaluation:NOT_AN_ENGINE"], "neither an engine"),
        (
            ["--matcher", "tests.test_golden_set_evaluation:make_oracle", "--case", "nope"],
            "unknown case ids",
        ),
    ],
    ids=["no-colon", "no-module", "no-attribute", "not-an-engine", "unknown-case"],
)
def test_a_wrong_command_line_gives_exit_code_2(
    arguments: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(arguments)

    assert code == 2
    assert message in capsys.readouterr().out


def write_variant(tmp_path: Path, change: Callable[[dict[str, Any]], None]) -> Path:
    data = copy.deepcopy(json.loads(DEFAULT_DATASET_PATH.read_text(encoding="utf-8")))
    change(data)
    path = tmp_path / "variant.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_a_file_with_inconsistent_labels_stops_before_any_evaluation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def break_it(data: dict[str, Any]) -> None:
        case = next(c for c in data["cases"] if c["id"] == "partial-backend-missing-kubernetes-en")
        case["cv"]["skills"]["technical_skills"].append("Kubernetes")

    code = cli.main(
        [
            "--path",
            str(write_variant(tmp_path, break_it)),
            "--matcher",
            "tests.test_golden_set_evaluation:make_oracle",
        ]
    )

    output = capsys.readouterr().out
    assert code == 1
    assert "has 1 problem" in output and "the CV mentions it" in output
    assert "Cases:" not in output  # the evaluation did not start


def test_a_file_that_breaks_the_schema_lists_where(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def break_it(data: dict[str, Any]) -> None:
        data["cases"][0]["expected_score_range"] = [10, 90]

    code = cli.main(["--path", str(write_variant(tmp_path, break_it))])

    output = capsys.readouterr().out
    assert code == 1
    assert "does not match its schema" in output and "cases.0" in output and "wider than" in output


def test_an_unreadable_or_invalid_file_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["--path", str(tmp_path / "missing.json")]) == 1
    assert "Cannot read the golden set: FileNotFoundError" in capsys.readouterr().out

    broken = tmp_path / "broken.json"
    broken.write_text("{ not json", encoding="utf-8")
    assert cli.main(["--path", str(broken)]) == 1
    assert "does not match its schema" in capsys.readouterr().out

"""F2-T2: the contract files of analyze-mine are current and the examples behave (AC-8, AC-39)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.mine import AnalyzeMineResponse

CONTRACTS = Path(__file__).resolve().parent.parent / "contracts"
EXAMPLES = CONTRACTS / "examples"


def load(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def test_schema_file_is_current() -> None:
    expected = AnalyzeMineResponse.model_json_schema()
    assert load(CONTRACTS / "analyze-mine.v2.schema.json") == expected


def test_ok_example_is_valid_and_labelled_per_e11() -> None:
    answer = AnalyzeMineResponse.model_validate(load(EXAMPLES / "analyze-mine.ok.json"))
    statuses = {item.status for item in answer.requirements}
    assert "matched" in statuses and "missing" in statuses
    assert answer.experience.loss >= 0


@pytest.mark.parametrize("name", ["missing-field", "unknown-status", "near-miss-no-closest"])
def test_bad_examples_are_invalid(name: str) -> None:
    with pytest.raises(ValidationError):
        AnalyzeMineResponse.model_validate(load(EXAMPLES / f"analyze-mine.bad-{name}.json"))


def test_examples_use_the_new_score_wording_and_no_banned_words() -> None:
    for path in [*EXAMPLES.glob("*.json"), CONTRACTS / "analyze-mine.v2.schema.json"]:
        text = path.read_text(encoding="utf-8").casefold()
        for word in ("kanıtlanan oranı", "belirsiz", "başvur", "işe alın"):
            assert word not in text, (path.name, word)


def test_schema_version_is_required_in_the_contract() -> None:
    schema = AnalyzeMineResponse.model_json_schema()
    assert "schema_version" in schema["required"]

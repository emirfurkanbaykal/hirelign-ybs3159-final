"""F3 (kırmızı iskelet): the saved-job contract between the engine and the extension (F3-AC-10)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

pytestmark = pytest.mark.usefixtures("documented_formula")

ROOT = Path(__file__).resolve().parents[1] / "contracts"
EXAMPLES = ROOT / "examples"
SNAPSHOT_FIELDS = ("requirement", "kind", "type", "status", "closest", "loss")


def _load(name: str) -> dict[str, object]:
    return dict(json.loads((EXAMPLES / name).read_text(encoding="utf-8")))


def test_f3_ac10_the_schema_file_is_the_model_schema() -> None:
    from app.schemas.vault import SavedJobWrite

    written = json.loads((ROOT / "saved-job-write.v2.schema.json").read_text(encoding="utf-8"))
    assert written == SavedJobWrite.model_json_schema()


def test_f3_ac10_the_good_example_is_valid_and_the_bad_ones_are_not() -> None:
    from app.schemas.vault import SavedJobWrite

    SavedJobWrite.model_validate(_load("saved-job-write.ok.json"))
    for name in ("saved-job-write.bad-evidence.json", "saved-job-write.bad-matched-loss.json"):
        with pytest.raises(ValidationError):
            SavedJobWrite.model_validate(_load(name))


def test_f3_ac10_the_good_example_is_the_analyze_mine_example_without_evidence() -> None:
    saved = _load("saved-job-write.ok.json")
    answer = _load("analyze-mine.ok.json")
    analysis = saved["analysis"]
    assert isinstance(analysis, dict)
    assert analysis["score"] == answer["score"]
    expected = [
        {field: row[field] for field in SNAPSHOT_FIELDS}
        for row in answer["requirements"]  # type: ignore[attr-defined]
    ]
    assert analysis["requirements"] == expected
    experience = answer["experience"]
    assert isinstance(experience, dict)
    assert analysis["experience"] == {
        "required_years": experience["required_years"],
        "found_years": experience["found_years"],
        "loss": experience["loss"],
    }
    assert "status" not in saved  # the panel never sets a label

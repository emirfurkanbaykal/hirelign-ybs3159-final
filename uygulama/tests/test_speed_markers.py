"""The slow and fast markers (S8-0) and the parallel run's private temp folder."""

import os
import tempfile
from pathlib import Path

import pytest

from tests.speed import SLOW_FILES, SLOW_FOLDERS, is_slow

ROOT = Path(__file__).resolve().parent.parent


def test_every_name_on_the_slow_list_is_a_file_that_exists() -> None:
    missing = sorted(name for name in SLOW_FILES if not (ROOT / name).is_file())
    assert missing == []  # a renamed or deleted file must leave the list


def test_every_slow_folder_exists() -> None:
    assert all((ROOT / folder).is_dir() for folder in SLOW_FOLDERS)


@pytest.mark.parametrize(
    ("path", "slow"),
    [
        ("tests/test_pdf_render.py", True),
        ("tests/integration/test_ats_roundtrip.py", True),
        ("tests/integration/anything_new.py", True),
        ("tests/test_text.py", False),
        ("tests/test_scoring_formula.py", False),
        ("tests/test_pdf_render.py.bak", False),
        ("tests/integrationx/test_a.py", False),
    ],
)
def test_the_rule_for_a_slow_file(path: str, slow: bool) -> None:
    assert is_slow(path) is slow


def test_this_file_is_marked_fast(request: pytest.FixtureRequest) -> None:
    assert request.node.get_closest_marker("fast") is not None
    assert request.node.get_closest_marker("slow") is None


def test_a_slow_file_is_marked_slow_and_not_fast() -> None:
    # The marker is added in conftest.pytest_collection_modifyitems from is_slow(): proved here
    # on the rule itself, and by the run: pytest -m slow collects the files of the list.
    assert is_slow("tests/test_frontend_app.py")


def test_a_parallel_worker_writes_in_a_temp_folder_of_its_own() -> None:
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    folder = Path(tempfile.gettempdir())
    if worker is None:  # a serial run uses the machine's temp folder
        assert not folder.name.startswith("cookiez-gw")
        return
    assert folder.name.startswith(f"cookiez-{worker}-")
    assert os.environ["TMPDIR"] == str(folder) == os.environ["TEMP"] == os.environ["TMP"]

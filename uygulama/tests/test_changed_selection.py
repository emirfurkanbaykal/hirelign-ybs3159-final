"""``pytest --changed``: the tests that belong to the files git reports as changed (S8-0)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.changed import (
    Selection,
    changed_paths,
    module_name,
    read_tests,
    select,
)

TESTS = {
    "tests/test_analyzer.py": "from app.services.match.analyzer import MatchAnalyzer\n",
    "tests/test_package.py": "from app.services.match import MatchAnalyzer\n",
    "tests/test_wrapped.py": "from app.services.match import (\n    Other,\n)\n",
    "tests/test_other_package.py": "from app.services.skills import normalize\n",
    "tests/test_dotted.py": "import app.services.match.analyzer as analyzer\n",
    "tests/test_helper_user.py": "from tests.match_helpers import make_match_app\n",
    "tests/test_template.py": "TEMPLATE = 'harvard.html'\n",
    "tests/test_unrelated.py": "from app.core.text import clean\n",
    "tests/integration/test_deep.py": "from app.services.match.analyzer import MatchAnalyzer\n",
}


def chosen(*changed: str) -> Selection:
    return select(changed, TESTS)


def test_a_module_name_comes_from_its_path() -> None:
    assert module_name("app/services/match/analyzer.py") == "app.services.match.analyzer"
    assert module_name("app/services/match/__init__.py") == "app.services.match"
    assert module_name("tests/match_helpers.py") == "tests.match_helpers"
    assert module_name("app/templates/harvard.html") is None
    assert module_name("README.md") is None


def test_a_changed_module_runs_the_tests_that_name_it_or_import_its_package() -> None:
    found = chosen("app/services/match/analyzer.py").files
    assert found == {
        "tests/test_analyzer.py",
        "tests/test_package.py",
        "tests/test_wrapped.py",
        "tests/test_dotted.py",
        "tests/integration/test_deep.py",
    }


def test_a_module_that_only_looks_alike_runs_nothing_it_should_not() -> None:
    assert "tests/test_other_package.py" not in chosen("app/services/match/analyzer.py").files
    assert chosen("app/services/matching/analyzer.py").files == set()  # not the package "match"
    assert chosen("app/services/match/analyzer_extra.py").files == {
        "tests/test_package.py",
        "tests/test_wrapped.py",
    }  # a longer module name is not the changed one; only the package imports count


def test_a_changed_package_init_runs_the_tests_that_name_the_package() -> None:
    found = chosen("app/services/match/__init__.py").files
    assert {"tests/test_analyzer.py", "tests/test_dotted.py"} <= found


def test_a_changed_test_file_runs_itself_only() -> None:
    assert chosen("tests/test_unrelated.py").files == {"tests/test_unrelated.py"}


def test_a_changed_test_helper_runs_the_tests_that_import_it() -> None:
    assert chosen("tests/match_helpers.py").files == {"tests/test_helper_user.py"}


def test_a_changed_file_that_is_not_python_runs_the_tests_that_name_it() -> None:
    assert chosen("app/templates/harvard.html").files == {"tests/test_template.py"}


def test_text_files_run_nothing() -> None:
    assert chosen("README.md", "notes.txt", "pyproject.toml.bak.md").files == set()


@pytest.mark.parametrize(
    "path", ["tests/conftest.py", "pyproject.toml", "requirements-dev.txt", "requirements.txt"]
)
def test_a_shared_file_runs_everything(path: str) -> None:
    result = chosen("app/core/text.py", path)
    assert result.everything is True
    assert result.files == set(TESTS)


def test_several_changed_files_add_up() -> None:
    found = chosen("tests/test_unrelated.py", "app/templates/harvard.html").files
    assert found == {"tests/test_unrelated.py", "tests/test_template.py"}


def test_nothing_changed_runs_nothing() -> None:
    assert chosen() == Selection(frozenset())


def test_the_texts_of_the_real_tests_are_read_by_their_path() -> None:
    root = Path(__file__).resolve().parent.parent
    texts = read_tests(root)
    assert "tests/test_changed_selection.py" in texts
    assert all(name.startswith("tests/") and name.endswith(".py") for name in texts)
    assert "tests/integration/test_ats_roundtrip.py" in texts


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(folder: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *arguments],
        cwd=folder,
        check=True,
        capture_output=True,
    )


@needs_git
def test_git_status_gives_the_changed_new_and_renamed_files(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    (tmp_path / "kept.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "old_name.py").write_text("b = 2\n", encoding="utf-8")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "first")
    (tmp_path / "kept.py").write_text("a = 2\n", encoding="utf-8")
    git(tmp_path, "mv", "old_name.py", "new_name.py")
    (tmp_path / "brand new.py").write_text("c = 3\n", encoding="utf-8")
    folder = tmp_path / "sub"
    folder.mkdir()
    (folder / "inside.py").write_text("d = 4\n", encoding="utf-8")
    assert sorted(changed_paths(tmp_path)) == [
        "brand new.py",
        "kept.py",
        "new_name.py",
        "sub/inside.py",
    ]


@needs_git
def test_a_clean_git_folder_has_no_changed_files(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    assert changed_paths(tmp_path) == []


def test_a_folder_that_is_not_a_git_folder_is_an_error_without_a_path_or_a_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(RuntimeError, match="--changed needs git"):
        changed_paths(tmp_path)

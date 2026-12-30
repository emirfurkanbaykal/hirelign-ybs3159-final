"""F5 (kırmızı): the engine ZIP for the teammate, and where the engine key must never be.

spec/F5-SPEC.md §7 · F5-AC-38 to F5-AC-41. The ZIP is only built here, never sent (E34). The
planted secrets are put together at run time, so this file itself holds none.
"""

import ast
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")

FAKE_OPENAI = "s" + "k-" + "Q" * 32
FAKE_ENGINE_LINE = "ENGINE" + "_KEY=" + "Z9" * 12


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@ornek.com", *args],
        cwd=folder,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def small_repo(folder: Path, files: dict[str, str]) -> Path:
    """A git repository with ``files`` committed (paths relative to it)."""
    folder.mkdir(parents=True, exist_ok=True)
    git(folder, "init", "-q")
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(folder, "add", "--force", *files)
    git(folder, "commit", "-q", "-m", "seed")
    return folder


# === F5-AC-38: the ZIP of the real repository =========================================


@needs_git
def test_the_zip_holds_the_engine_and_none_of_what_must_stay_home(tmp_path: Path) -> None:
    from scripts.package_engine import build_engine_zip

    made = build_engine_zip(ROOT, tmp_path)

    with zipfile.ZipFile(made) as archive:
        names = archive.namelist()
        manifest = archive.read("MANIFEST.txt").decode("utf-8").splitlines()
    head = git(ROOT, "rev-parse", "HEAD")
    assert made.parent == tmp_path and made.suffix == ".zip"
    for needed in ("app/main.py", "migrations/versions/010_career_status.py", ".env.example"):
        assert needed in names, needed
    assert manifest[0] == f"commit {head}"
    assert any(line.endswith("  app/main.py") for line in manifest[1:])
    for name in names:
        assert not name.startswith(("crm/", ".git/", "local_data/", "dist/", "reports/")), name
        assert "node_modules/" not in name and "/.output" not in name, name
        assert not name.startswith("tests/test_crm_"), name
        assert name != "scripts/demo_server.py", name
        assert not name.endswith((".db", ".sqlite", ".sqlite3")), name
        assert not re.search(r"(^|/)\.env($|\.)", name) or name.endswith(".env.example"), name
        assert "__pycache__/" not in name, name


@needs_git
def test_the_engine_in_the_zip_is_whole_and_loads(tmp_path: Path) -> None:
    """The old demo ``crm/`` stays home; ``app/services/crm`` is the engine and must not."""
    from scripts.package_engine import build_engine_zip

    made = build_engine_zip(ROOT, tmp_path)
    tracked = git(ROOT, "ls-tree", "-r", "--name-only", "HEAD", "app", "migrations").splitlines()
    unpacked = tmp_path / "unpacked"
    with zipfile.ZipFile(made) as archive:
        assert set(tracked) - set(archive.namelist()) == set()
        archive.extractall(unpacked)

    loaded = subprocess.run(
        [sys.executable, "-c", "import app.main, app.services.crm.sender as s; print(s.__file__)"],
        cwd=unpacked,
        capture_output=True,
        text=True,
    )
    assert loaded.returncode == 0, loaded.stderr[-800:]
    assert Path(loaded.stdout.strip()).is_relative_to(unpacked)


# === F5-AC-39: a planted secret stops the package; excluded files are not even read ===


@needs_git
def test_a_secret_in_a_tracked_file_stops_the_package_without_repeating_it(
    tmp_path: Path,
) -> None:
    from scripts.package_engine import PackageSecretError, build_engine_zip

    repo = small_repo(
        tmp_path / "repo",
        {"app/main.py": "print('ok')\n", "app/settings.py": f"KEY = '{FAKE_OPENAI}'\n"},
    )
    out = tmp_path / "out"
    out.mkdir()

    with pytest.raises(PackageSecretError) as error:
        build_engine_zip(repo, out)

    assert "app/settings.py" in str(error.value)
    assert FAKE_OPENAI not in str(error.value)
    assert list(out.glob("*.zip")) == []


@needs_git
def test_a_long_engine_key_in_an_env_like_file_stops_the_package(tmp_path: Path) -> None:
    from scripts.package_engine import PackageSecretError, build_engine_zip

    repo = small_repo(
        tmp_path / "repo",
        {"app/main.py": "print('ok')\n", "deploy/prod.env": FAKE_ENGINE_LINE + "\n"},
    )

    with pytest.raises(PackageSecretError) as error:
        build_engine_zip(repo, tmp_path)

    assert "Z9Z9Z9" not in str(error.value)


@needs_git
def test_the_files_that_stay_home_are_left_out_before_the_scan(tmp_path: Path) -> None:
    from scripts.package_engine import build_engine_zip

    repo = small_repo(
        tmp_path / "repo",
        {
            "app/main.py": "print('ok')\n",
            ".env.example": "ENGINE_KEY=\nOPENAI_API_KEY=\n",
            ".env": FAKE_ENGINE_LINE + "\nOPENAI_API_KEY=" + FAKE_OPENAI + "\n",
            "crm/routes.py": "# the old demo CRM\n",
            "tests/test_crm_api.py": "# the old demo CRM tests\n",
            "scripts/demo_server.py": "# the old demo server\n",
            "app/data.db": "not a database\n",
        },
    )
    out = tmp_path / "out"
    out.mkdir()

    made = build_engine_zip(repo, out)

    with zipfile.ZipFile(made) as archive:
        names = set(archive.namelist())
        everything = b"".join(archive.read(name) for name in archive.namelist())
    assert {"app/main.py", ".env.example", "MANIFEST.txt"} <= names
    for absent in (".env", "crm/routes.py", "tests/test_crm_api.py", "scripts/demo_server.py"):
        assert absent not in names, absent
    assert "app/data.db" not in names
    assert FAKE_OPENAI.encode() not in everything


@needs_git
def test_the_package_is_made_from_the_commit_not_from_the_working_tree(tmp_path: Path) -> None:
    from scripts.package_engine import build_engine_zip

    repo = small_repo(tmp_path / "repo", {"app/main.py": "print('committed')\n"})
    (repo / "app" / "main.py").write_text("print('changed, not committed')\n", encoding="utf-8")
    (repo / "app" / "untracked.py").write_text("print('never added')\n", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()

    with zipfile.ZipFile(build_engine_zip(repo, out)) as archive:
        assert archive.read("app/main.py").decode("utf-8") == "print('committed')\n"
        assert "app/untracked.py" not in archive.namelist()
        assert not any(name.startswith(".git") for name in archive.namelist())


# === F5-AC-40 (koruma): the engine key never reaches the extension ====================


def test_the_extension_has_no_engine_key_and_no_engine_endpoint() -> None:
    extension = ROOT / "extension"
    sources = [
        path
        for folder in ("src", "entrypoints", "components")
        for path in (extension / folder).rglob("*")
        if path.is_file() and path.suffix in {".ts", ".tsx", ".js", ".mjs", ".json", ".html"}
    ] + [extension / "wxt.config.ts"]
    pattern = re.compile(r"engine[_-]?key|/api/v1/engine", re.IGNORECASE)

    assert len(sources) > 10
    found = [str(path) for path in sources if pattern.search(path.read_text("utf-8"))]
    assert found == []


# === F5-AC-41: building the package never opens a connection ==========================


def test_the_package_script_imports_no_network_module() -> None:
    source = (ROOT / "scripts" / "package_engine.py").read_text("utf-8")
    tree = ast.parse(source)
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }

    assert not imported & {"urllib", "http", "socket", "smtplib", "requests", "httpx", "ftplib"}

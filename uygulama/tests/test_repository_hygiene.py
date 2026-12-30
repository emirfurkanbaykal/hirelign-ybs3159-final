"""Tests for repository layout and secret hygiene (run from the project root)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.config import Settings

ROOT = Path(__file__).resolve().parent.parent
LAYER_PACKAGES = ["api", "core", "services", "schemas"]


@pytest.mark.parametrize("layer", LAYER_PACKAGES)
def test_layer_packages_exist(layer: str) -> None:
    assert (ROOT / "app" / layer / "__init__.py").is_file()


def test_env_example_lists_every_setting() -> None:
    content = (ROOT / ".env.example").read_text()

    for field_name in Settings.model_fields:
        assert field_name.upper() in content, f"{field_name.upper()} missing in .env.example"


def test_env_example_is_a_valid_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    # Real environment variables win over the file, so clear them first.
    for field_name in Settings.model_fields:
        monkeypatch.delenv(field_name.upper(), raising=False)

    settings = Settings(_env_file=ROOT / ".env.example")

    assert settings.environment == "development"


def test_env_example_contains_no_real_looking_secret() -> None:
    content = (ROOT / ".env.example").read_text()

    for marker in ("sk-", "AKIA", "BEGIN PRIVATE KEY"):
        assert marker not in content


def test_env_example_has_empty_api_key_placeholder() -> None:
    lines = (ROOT / ".env.example").read_text().splitlines()

    assert "OPENAI_API_KEY=" in lines


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_gitignore_ignores_env_but_tracks_env_example(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    shutil.copy(ROOT / ".gitignore", tmp_path / ".gitignore")
    (tmp_path / ".env").write_text("X=1")
    (tmp_path / ".env.example").write_text("X=")
    (tmp_path / "local_data").mkdir()
    (tmp_path / "local_data" / "my_cv.pdf").write_text("x")

    def is_ignored(path: str) -> bool:
        return subprocess.run(["git", "check-ignore", "-q", path], cwd=tmp_path).returncode == 0

    assert is_ignored(".env"), ".env must be ignored"
    assert not is_ignored(".env.example"), ".env.example must not be ignored"
    assert is_ignored("local_data/my_cv.pdf"), "local_data/ must be ignored"

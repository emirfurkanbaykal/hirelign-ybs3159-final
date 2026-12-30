"""The handoff to the people who build an interface: generated contract, demo, theme helpers."""

import os
import subprocess
import sys
from pathlib import Path

from frontend import theme

ROOT = Path(__file__).resolve().parent.parent
HANDOFF = ROOT / "docs" / "frontend"


def test_the_api_contract_in_the_docs_is_the_one_of_the_code() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "scripts.export_api_contract", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stdout + done.stderr


def test_the_handoff_has_its_guide_its_prompt_and_its_demo_material() -> None:
    for name in (
        "README.md",
        "gpt-baglam.md",
        "openapi.json",
        "hata-kodlari.md",
        "demo/ornek-cv.pdf",
        "demo/ilan-yesil.txt",
        "demo/ilan-sari.txt",
        "demo/ilan-kirmizi.txt",
    ):
        assert (HANDOFF / name).is_file(), name


def test_the_guide_names_every_route_of_the_contract() -> None:
    import json

    paths = json.loads((HANDOFF / "openapi.json").read_text("utf-8"))["paths"]
    guide = (HANDOFF / "README.md").read_text("utf-8") + (HANDOFF / "api.md").read_text("utf-8")

    missing = [path for path in paths if path not in guide]
    assert not missing, f"routes the guide does not mention: {missing}"


def test_the_demo_server_refuses_production(monkeypatch: object) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "scripts.demo_server", "--port", "1"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env={
            "ENVIRONMENT": "production",
            "PATH": "",
            "PYTHONPATH": str(ROOT),
            # Windows cannot start Python without its system root.
            **{k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "SystemRoot")},
        },
    )

    assert done.returncode != 0 and "refuses ENVIRONMENT=production" in done.stderr


def test_the_step_bar_marks_done_steps_and_the_current_one() -> None:
    html = theme.steps(
        [theme.Step("Sign in", True), theme.Step("Upload", False), theme.Step("Review", False)]
    )

    assert html.count('class="hl-step done"') == 1
    assert html.count('aria-current="step"') == 1 and '<span class="hl-n">2</span>Upload' in html
    assert 'class="hl-step todo"' in html


def test_the_step_bar_escapes_its_labels_and_the_brand_loads_nothing_from_outside() -> None:
    assert "&lt;b&gt;" in theme.steps([theme.Step("<b>", False)])
    page = theme.STYLE + theme.brand("MVP") + theme.features()
    assert "http://" not in page.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in page and "<script" not in page

"""The renderer is plain Python around Jinja2; only the PDF module knows WeasyPrint."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RENDERING = ROOT / "app" / "services" / "rendering"
FORBIDDEN = {"openai", "httpx", "httpx2", "streamlit", "requests", "numpy", "fastapi", "starlette"}


def imports_of(path: Path) -> set[str]:
    found: set[str] = set()
    files = [path] if path.is_file() else list(path.rglob("*.py"))
    for file in files:
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module)
    return found


def top_level(names: set[str]) -> set[str]:
    return {name.split(".")[0] for name in names}


def test_the_html_renderer_uses_jinja2_and_nothing_heavier() -> None:
    for name in ("harvard.py", "view.py", "formatting.py", "labels.py"):
        names = top_level(imports_of(RENDERING / name))
        assert not names & (FORBIDDEN | {"weasyprint", "anyio"}), name
    assert "jinja2" in top_level(imports_of(RENDERING / "harvard.py"))


def test_only_the_pdf_module_knows_weasyprint() -> None:
    owners = [
        path.name
        for path in (ROOT / "app").rglob("*.py")
        if "weasyprint" in top_level(imports_of(path))
        or "import weasyprint" in path.read_text("utf-8")
    ]

    assert owners == ["pdf.py"]


def test_the_pdf_module_uses_the_threadpool_and_no_other_web_framework_part() -> None:
    names = imports_of(RENDERING / "pdf.py")

    assert "fastapi.concurrency" in names and "anyio" in names
    assert not top_level(names) & (FORBIDDEN - {"fastapi"})
    assert {n for n in names if n.split(".")[0] == "fastapi"} == {"fastapi.concurrency"}


def test_rendering_code_reads_no_pdf() -> None:
    names = top_level(imports_of(RENDERING))

    assert not names & {"pdfplumber", "pdfminer"}  # inspecting a PDF is the job of app.services.pdf


def test_the_core_contract_has_no_template_or_pdf_engine() -> None:
    names = top_level(imports_of(ROOT / "app" / "core" / "rendering"))

    assert not names & (FORBIDDEN | {"jinja2", "weasyprint", "anyio"})


def test_the_dependencies_are_pinned() -> None:
    requirements = (ROOT / "requirements.txt").read_text("utf-8").lower().splitlines()

    assert any(line.startswith("jinja2==") for line in requirements)
    assert any(line.startswith("weasyprint==") for line in requirements)


def test_the_template_hardcodes_no_font_file_or_address() -> None:
    template = (ROOT / "app" / "templates" / "harvard.html").read_text("utf-8")

    assert "http" not in template and "src=" not in template and "<link" not in template

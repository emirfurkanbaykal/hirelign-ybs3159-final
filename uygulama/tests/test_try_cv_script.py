"""Tests for scripts/try_cv.py: fidelity check, summaries, the run, and the command line."""

import builtins
import json
from pathlib import Path
from typing import Any

import pytest

from app.core.config import ConfigurationError, Settings
from app.core.cv import CVNotACVError, CVParser
from app.core.exceptions import BaseAppException
from app.core.pdf import PdfScannedError, PdfTextExtractor
from app.schemas.cv import CV
from app.services.cv import CVCorrectionService, LLMCVParser
from app.services.pdf import build_pdf_extractor
from scripts import try_cv
from scripts.try_cv import (
    FidelityGroup,
    FidelityItem,
    check_fidelity,
    render_fidelity,
    run,
    squash,
    summarize,
)
from tests import pdf_factory as pf
from tests.cv_samples import extraction_answer
from tests.fakes import FakeLLMProvider

SOURCE_TEXT = """\
Ayşe Yılmaz
ayse.yilmaz@example.com
Örnek Teknoloji A.Ş. - Kıdemli Yazılım Mühendisi
• Mikroservis mimarisine geçişi yönetti.
• Led the migration of the payment gateway to an
  event-driven architecture.
Örnek Üniversitesi Bilgisayar Mühendisliği Lisans
Python, FastAPI, PostgreSQL
Türkçe, English
"""

CV_PAYLOAD: dict[str, Any] = {
    "contact": {"full_name": "Ayşe Yılmaz", "email": "ayse.yilmaz@example.com"},
    "work_experience": [
        {
            "company": "Örnek Teknoloji A.Ş.",
            "job_title": "Kıdemli Yazılım Mühendisi",
            "bullet_points": [
                "Mikroservis mimarisine geçişi yönetti.",
                "Led the migration of the payment gateway to an event-driven architecture.",
            ],
        }
    ],
    "education": [
        {
            "institution": "Örnek Üniversitesi",
            "degree": "Lisans",
            "field_of_study": "Bilgisayar Mühendisliği",
        }
    ],
    "skills": {"technical_skills": ["Python", "FastAPI", "PostgreSQL"]},
    "languages": [{"name": "Türkçe"}, {"name": "English"}],
}


def make_cv(**changes: Any) -> CV:
    return CV.model_validate({**CV_PAYLOAD, **changes})


def group(report: list[FidelityGroup], name: str) -> FidelityGroup:
    return next(item for item in report if item.name == name)


def pdf_bytes() -> bytes:
    """A real PDF whose text is the sample CV (plus filler so that it is long enough)."""
    lines = [line for line in SOURCE_TEXT.splitlines() if line.strip()]
    return pf.text_pdf([lines + pf.body_lines("Filler", 6)])


# === fold and squash ===============================================================


def test_squash_keeps_only_letters_and_digits() -> None:
    assert squash("e-Fatura (dahil)!") == "efaturadahil"
    assert squash("Ürün – 2. sürüm") == "ürün2sürüm"


# === check_fidelity ================================================================


def test_everything_in_the_source_is_found() -> None:
    report = check_fidelity(make_cv(), SOURCE_TEXT)

    assert report, "groups expected"
    assert all(not item.missing for item in report)
    assert all(item.exact == item.total for item in report)


def test_a_line_wrapped_bullet_matches_after_joining_its_lines() -> None:
    report = check_fidelity(make_cv(), SOURCE_TEXT)

    bullets = group(report, "Maddeler (iş deneyimi)")
    assert (bullets.total, bullets.exact, bullets.missing) == (2, 2, ())


def test_a_heading_written_in_capitals_still_matches() -> None:
    cv = make_cv(work_experience=[{"company": "Örnek Teknoloji A.Ş.", "job_title": "Mühendis"}])

    report = check_fidelity(cv, "ÖRNEK TEKNOLOJİ A.Ş. — MÜHENDİS")

    assert group(report, "Şirket ve unvan").missing == ()


def test_a_translated_or_reworded_bullet_is_reported_with_its_path() -> None:
    cv = make_cv(
        work_experience=[
            {
                "company": "Örnek Teknoloji A.Ş.",
                "bullet_points": [
                    "Mikroservis mimarisine geçişi yönetti.",
                    "Yönetti the migration of the payment gateway.",  # reworded
                ],
            }
        ]
    )

    report = check_fidelity(cv, SOURCE_TEXT)

    missing = group(report, "Maddeler (iş deneyimi)").missing
    assert [item.path for item in missing] == ["/work_experience/0/bullet_points/1"]


def test_an_invented_skill_company_and_school_are_reported() -> None:
    cv = make_cv(
        work_experience=[{"company": "Invented Corp", "job_title": "Kıdemli Yazılım Mühendisi"}],
        education=[{"institution": "Hayali Üniversitesi"}],
        skills={"technical_skills": ["Python", "Kubernetes"]},
    )

    report = check_fidelity(cv, SOURCE_TEXT)

    assert [i.text for i in group(report, "Şirket ve unvan").missing] == ["Invented Corp"]
    assert [i.text for i in group(report, "Okul, derece, bölüm").missing] == ["Hayali Üniversitesi"]
    assert [i.path for i in group(report, "Beceriler").missing] == ["/skills/technical_skills/1"]


def test_punctuation_and_spacing_differences_count_as_loose_matches() -> None:
    cv = make_cv(
        work_experience=[
            {"company": "Örnek Teknoloji A.Ş.", "bullet_points": ["Built the e Fatura module"]}
        ]
    )

    report = check_fidelity(cv, "Built the e-Fatura module for invoices")

    bullets = group(report, "Maddeler (iş deneyimi)")
    assert (bullets.exact, bullets.loose, bullets.missing) == (0, 1, ())


def test_values_that_are_empty_are_not_checked() -> None:
    assert check_fidelity(CV(), SOURCE_TEXT) == []
    cv = CV.model_validate({"summary": "only a summary", "contact": {"phone": "+90 000"}})
    assert check_fidelity(cv, "") == []


def test_groups_are_named_by_what_they_check() -> None:
    names = [item.name for item in check_fidelity(make_cv(), SOURCE_TEXT)]

    assert names == [
        "Ad ve e-posta",
        "Maddeler (iş deneyimi)",
        "Şirket ve unvan",
        "Okul, derece, bölüm",
        "Beceriler",
        "Sertifika ve diller",
    ]


# === render_fidelity ===============================================================


def test_a_clean_report_says_so_and_lists_no_problems() -> None:
    lines = render_fidelity(check_fidelity(make_cv(), SOURCE_TEXT))

    text = "\n".join(lines)
    assert "tamam" in text and "KONTROL ET" not in text and "bulunamayan" not in text
    assert "2/2 kaynak metinde bulundu" in text


def test_a_report_with_problems_lists_path_and_a_shortened_text() -> None:
    long_text = "x" * 200
    report = [
        FidelityGroup(
            "Beceriler", 1, 0, 0, (FidelityItem("/skills/technical_skills/0", long_text),)
        )
    ]

    text = "\n".join(render_fidelity(report))

    assert "KONTROL ET" in text and "bulunamayan 1 değer" in text
    assert "/skills/technical_skills/0" in text
    assert long_text not in text and "…" in text


def test_long_problem_lists_are_capped() -> None:
    items = tuple(FidelityItem(f"/skills/technical_skills/{n}", f"skill {n}") for n in range(20))
    report = [FidelityGroup("Beceriler", 20, 0, 0, items)]

    text = "\n".join(render_fidelity(report))

    assert "/skills/technical_skills/14" in text and "/skills/technical_skills/15" not in text
    assert "ve 5 tane daha" in text


# === summarize =====================================================================


def test_summary_shows_counts_and_the_main_facts() -> None:
    text = "\n".join(summarize(make_cv()))

    assert "Ayşe Yılmaz" in text and "e-posta: var" in text and "telefon: yok" in text
    assert "İş deneyimi: 1" in text
    assert "Kıdemli Yazılım Mühendisi @ Örnek Teknoloji A.Ş." in text and "2 madde" in text
    assert "Eğitim: 1" in text and "Lisans, Bilgisayar Mühendisliği" in text
    assert "Beceriler: teknik 3, kişisel 0" in text and "Python, FastAPI, PostgreSQL" in text
    assert "Diller: Türkçe, English" in text


def test_summary_of_an_empty_cv_does_not_fail() -> None:
    text = "\n".join(summarize(CV()))

    assert "(yok)" in text and "İş deneyimi: 0" in text and "Diller: yok" in text


# === run ===========================================================================


def services(fake: FakeLLMProvider, settings: Settings) -> tuple[PdfTextExtractor, CVParser]:
    parser = LLMCVParser(fake, max_retries=1, min_chars=50, max_chars=30_000)
    return build_pdf_extractor(settings), parser


@pytest.mark.anyio
async def test_run_reads_the_pdf_parses_it_and_checks_fidelity(settings: Settings) -> None:
    extractor, parser = services(FakeLLMProvider(extraction_answer(CV_PAYLOAD)), settings)

    result = await run(pdf_bytes(), extractor=extractor, parser=parser)

    assert result.document.page_count == 1
    assert result.cv.contact.full_name == "Ayşe Yılmaz"
    assert all(not item.missing for item in result.fidelity)
    assert result.corrected is None
    assert set(result.seconds) == {"pdf", "parse"}


@pytest.mark.anyio
async def test_run_flags_what_the_model_changed(settings: Settings) -> None:
    altered = {**CV_PAYLOAD, "skills": {"technical_skills": ["Python", "Terraform"]}}
    extractor, parser = services(FakeLLMProvider(extraction_answer(altered)), settings)

    result = await run(pdf_bytes(), extractor=extractor, parser=parser)

    assert [i.text for i in group(result.fidelity, "Beceriler").missing] == ["Terraform"]


@pytest.mark.anyio
async def test_run_applies_corrections_without_touching_the_parsed_cv(settings: Settings) -> None:
    extractor, parser = services(FakeLLMProvider(extraction_answer(CV_PAYLOAD)), settings)

    result = await run(
        pdf_bytes(),
        extractor=extractor,
        parser=parser,
        corrector=CVCorrectionService(),
        operations=[{"op": "set", "path": "/contact/full_name", "value": "Ayşe Y."}],
    )

    assert result.corrected is not None
    assert result.corrected.cv.contact.full_name == "Ayşe Y."
    assert result.cv.contact.full_name == "Ayşe Yılmaz"
    assert [change.operation for change in result.corrected.changes] == ["set"]


@pytest.mark.anyio
async def test_run_lets_domain_errors_through(settings: Settings) -> None:
    fake = FakeLLMProvider()
    extractor, parser = services(fake, settings)

    with pytest.raises(PdfScannedError):
        await run(pf.image_only_pdf(), extractor=extractor, parser=parser)

    assert fake.calls == []  # a scanned PDF never reaches the LLM

    not_a_cv = FakeLLMProvider(extraction_answer(None, is_cv=False))
    extractor, parser = services(not_a_cv, settings)
    with pytest.raises(CVNotACVError):
        await run(pdf_bytes(), extractor=extractor, parser=parser)


# === command line ==================================================================


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def install_services(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, fake: FakeLLMProvider
) -> None:
    def build(_: Settings) -> tuple[PdfTextExtractor, CVParser, CVCorrectionService]:
        extractor, parser = services(fake, settings)
        return extractor, parser, CVCorrectionService()

    monkeypatch.setattr(try_cv, "_build_services", build)


@pytest.fixture
def cv_file(workdir: Path) -> Path:
    path = workdir / "my_cv.pdf"
    path.write_bytes(pdf_bytes())
    return path


def test_main_prints_the_report_and_writes_the_output_files(
    cv_file: Path,
    workdir: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_services(monkeypatch, settings, FakeLLMProvider(extraction_answer(CV_PAYLOAD)))

    code = try_cv.main([str(cv_file), "--yes", "--out-dir", str(workdir / "out")])

    output = capsys.readouterr().out
    assert code == 0
    assert "[PDF] 1 sayfa" in output and "[CV] ayrıştırıldı" in output
    assert "[Sadakat]" in output and "kaynak metinde bulundu" in output
    assert "Ayşe Yılmaz" in output  # the preview of what was parsed
    parsed = json.loads((workdir / "out" / "my_cv.cv.json").read_text(encoding="utf-8"))
    assert parsed["contact"]["full_name"] == "Ayşe Yılmaz"
    assert "Mikroservis" in (workdir / "out" / "my_cv.text.txt").read_text(encoding="utf-8")
    assert not (workdir / "out" / "my_cv.corrected.json").exists()


def test_main_writes_nothing_outside_the_output_folder(
    cv_file: Path,
    workdir: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_services(monkeypatch, settings, FakeLLMProvider(extraction_answer(CV_PAYLOAD)))
    before = {path.name for path in workdir.iterdir()}

    try_cv.main([str(cv_file), "--yes", "--out-dir", str(workdir / "out")])

    assert {path.name for path in workdir.iterdir()} == before | {"out"}


def test_main_can_show_the_extracted_text(
    cv_file: Path,
    workdir: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_services(monkeypatch, settings, FakeLLMProvider(extraction_answer(CV_PAYLOAD)))

    try_cv.main([str(cv_file), "--yes", "--show-text", "--out-dir", str(workdir / "out")])

    output = capsys.readouterr().out
    assert "--- okunan metin ---" in output and "Mikroservis mimarisine" in output


def test_main_applies_a_corrections_file_and_writes_the_results(
    cv_file: Path,
    workdir: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_services(monkeypatch, settings, FakeLLMProvider(extraction_answer(CV_PAYLOAD)))
    fixes = workdir / "fixes.json"
    fixes.write_text(
        json.dumps(
            [
                {"op": "set", "path": "/contact/full_name", "value": "Ayşe Y."},
                {"op": "remove", "path": "/skills/technical_skills/2"},
            ]
        ),
        encoding="utf-8",
    )

    code = try_cv.main(
        [str(cv_file), "--yes", "--fix", str(fixes), "--out-dir", str(workdir / "out")]
    )

    output = capsys.readouterr().out
    assert code == 0
    assert "2 işlem uygulandı" in output and "/skills/technical_skills/2" in output
    corrected = json.loads((workdir / "out" / "my_cv.corrected.json").read_text(encoding="utf-8"))
    assert corrected["contact"]["full_name"] == "Ayşe Y."
    assert corrected["skills"]["technical_skills"] == ["Python", "FastAPI"]
    original = json.loads((workdir / "out" / "my_cv.cv.json").read_text(encoding="utf-8"))
    assert original["contact"]["full_name"] == "Ayşe Yılmaz"
    changes = json.loads((workdir / "out" / "my_cv.changes.json").read_text(encoding="utf-8"))
    assert [change["operation"] for change in changes] == ["set", "remove"]


@pytest.mark.parametrize(
    "content",
    ["not json at all", '{"op": "set"}', "42"],
    ids=["invalid-json", "object-not-list", "number"],
)
def test_main_rejects_a_bad_corrections_file_before_calling_anything(
    cv_file: Path,
    workdir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    content: str,
) -> None:
    fixes = workdir / "fixes.json"
    fixes.write_text(content, encoding="utf-8")
    monkeypatch.setattr(try_cv, "_build_services", lambda _: pytest.fail("must not be built"))

    code = try_cv.main([str(cv_file), "--yes", "--fix", str(fixes)])

    assert code == 1
    assert "Düzeltme dosyası" in capsys.readouterr().out


def test_main_reports_a_missing_pdf(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = try_cv.main([str(workdir / "nope.pdf"), "--yes"])

    assert code == 1
    assert "Dosya bulunamadı" in capsys.readouterr().out


def test_main_reports_domain_errors_with_their_code(
    workdir: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    scanned = workdir / "scan.pdf"
    scanned.write_bytes(pf.image_only_pdf())
    install_services(monkeypatch, settings, FakeLLMProvider())

    code = try_cv.main([str(scanned), "--yes", "--out-dir", str(workdir / "out")])

    assert code == 1
    assert "HATA [pdf_scanned]" in capsys.readouterr().out
    assert not (workdir / "out").exists()  # nothing is written when the run fails


def test_main_reports_configuration_errors(
    cv_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken() -> Settings:
        raise ConfigurationError("Invalid or missing configuration: OPENAI_API_KEY")

    monkeypatch.setattr(try_cv, "load_settings", broken)

    code = try_cv.main([str(cv_file), "--yes"])

    assert code == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().out


def test_main_reports_a_missing_api_key_through_the_domain_error(
    cv_file: Path, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = try_cv.main([str(cv_file), "--yes"])  # no OPENAI_API_KEY in the test environment

    assert code == 1
    assert "HATA [llm_configuration_error]" in capsys.readouterr().out


@pytest.mark.parametrize("answer", ["", "h", "hayır", "n", "x"])
def test_without_yes_anything_but_yes_cancels_before_any_work(
    cv_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: str,
) -> None:
    monkeypatch.setattr(builtins, "input", lambda _: answer)
    monkeypatch.setattr(try_cv, "_build_services", lambda _: pytest.fail("must not be built"))

    code = try_cv.main([str(cv_file)])

    output = capsys.readouterr().out
    assert code == 0 and "İptal edildi" in output
    assert "OpenAI API'sine gönderir" in output  # the privacy notice was shown first


def test_confirming_with_yes_continues(
    cv_file: Path,
    workdir: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_services(monkeypatch, settings, FakeLLMProvider(extraction_answer(CV_PAYLOAD)))
    monkeypatch.setattr(builtins, "input", lambda _: "e")

    code = try_cv.main([str(cv_file), "--out-dir", str(workdir / "local_data")])

    assert code == 0
    assert (workdir / "local_data" / "my_cv.cv.json").exists()


def test_a_non_default_output_folder_gets_a_gitignore_warning(
    cv_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(builtins, "input", lambda _: "h")

    try_cv.main([str(cv_file), "--out-dir", "somewhere_else"])

    assert "yok sayılan bir klasör olmayabilir" in capsys.readouterr().out


def test_the_script_is_a_thin_layer_over_the_application() -> None:
    """It only wires existing services together: no domain errors are swallowed."""
    source = (Path(try_cv.__file__)).read_text(encoding="utf-8")

    assert "except Exception" not in source
    assert issubclass(PdfScannedError, BaseAppException)

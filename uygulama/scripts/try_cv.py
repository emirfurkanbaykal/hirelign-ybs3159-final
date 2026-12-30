"""Try everything built so far on a real PDF CV (your own).

Usage (from the project root, with OPENAI_API_KEY in your local .env):

    python -m scripts.try_cv "C:\\path\\to\\my_cv.pdf"
    python -m scripts.try_cv my_cv.pdf --show-text
    python -m scripts.try_cv my_cv.pdf --fix local_data/my_fixes.json

What it does, step by step:

1. Reads the PDF (S1-1) and reports pages, characters, links and warnings.
2. Sends the text to the LLM and parses it into the CV schema (S1-3).
3. Checks *fidelity*: does every extracted bullet point, skill, company, school and name
   really occur in the PDF text? Anything the model changed or invented shows up here.
4. Optionally applies a file of corrections (S1-4, ``--fix``) and prints the change log.

Privacy: the CV text is sent to the OpenAI API with your own key. The application writes
nothing to its logs; the results go to ``local_data/`` (ignored by git) and to your
terminal. Never commit those files.
"""

import argparse
import asyncio
import json
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import ConfigurationError, Settings, load_settings
from app.core.cv import CVCorrector, CVParser
from app.core.exceptions import BaseAppException
from app.core.logging_config import configure_logging
from app.core.pdf import PdfTextExtractor
from app.core.text import fold
from app.schemas.cv import CV
from app.schemas.cv_corrections import CorrectionResult
from app.schemas.document import ExtractedDocument
from app.services.cv import build_cv_correction_service, build_cv_parser
from app.services.llm import build_llm_provider
from app.services.pdf import build_pdf_extractor

DEFAULT_OUT_DIR = "local_data"
MAX_SHOWN_PROBLEMS = 15
PREVIEW_CHARS = 90


# --- fidelity: is everything the model returned really in the PDF text? ---------------


def squash(text: str) -> str:
    """Letters and digits only: forgives different quotes, dashes and spacing."""
    return "".join(char for char in fold(text) if char.isalnum())


@dataclass(frozen=True, slots=True)
class FidelityItem:
    """One value of the parsed CV that is looked for in the source text."""

    path: str
    text: str


@dataclass(frozen=True, slots=True)
class FidelityGroup:
    """Result for one kind of value.

    Attributes:
        name: What was checked (for example "Maddeler (iş deneyimi)").
        total: How many values were checked.
        exact: Found word for word (case and whitespace aside).
        loose: Found only after ignoring punctuation and spacing.
        missing: Not found in the source text: changed, translated or invented.
    """

    name: str
    total: int
    exact: int
    loose: int
    missing: tuple[FidelityItem, ...]


def _collect(cv: CV) -> dict[str, list[FidelityItem]]:
    """The values worth checking, grouped by kind, each with the path where it sits."""
    groups: dict[str, list[FidelityItem]] = {
        "Ad ve e-posta": [],
        "Maddeler (iş deneyimi)": [],
        "Şirket ve unvan": [],
        "Okul, derece, bölüm": [],
        "Beceriler": [],
        "Projeler": [],
        "Sertifika ve diller": [],
    }

    def add(group: str, path: str, value: str | None) -> None:
        if value and value.strip():
            groups[group].append(FidelityItem(path, value))

    add("Ad ve e-posta", "/contact/full_name", cv.contact.full_name)
    add("Ad ve e-posta", "/contact/email", cv.contact.email)
    for index, job in enumerate(cv.work_experience):
        add("Şirket ve unvan", f"/work_experience/{index}/company", job.company)
        add("Şirket ve unvan", f"/work_experience/{index}/job_title", job.job_title)
        for number, bullet in enumerate(job.bullet_points):
            add(
                "Maddeler (iş deneyimi)", f"/work_experience/{index}/bullet_points/{number}", bullet
            )
    for index, education in enumerate(cv.education):
        add("Okul, derece, bölüm", f"/education/{index}/institution", education.institution)
        add("Okul, derece, bölüm", f"/education/{index}/degree", education.degree)
        add("Okul, derece, bölüm", f"/education/{index}/field_of_study", education.field_of_study)
    for number, skill in enumerate(cv.skills.technical_skills):
        add("Beceriler", f"/skills/technical_skills/{number}", skill)
    for number, skill in enumerate(cv.skills.soft_skills):
        add("Beceriler", f"/skills/soft_skills/{number}", skill)
    for index, project in enumerate(cv.projects):
        add("Projeler", f"/projects/{index}/name", project.name)
        for number, bullet in enumerate(project.bullet_points):
            add("Projeler", f"/projects/{index}/bullet_points/{number}", bullet)
    for index, certification in enumerate(cv.certifications):
        add("Sertifika ve diller", f"/certifications/{index}/name", certification.name)
    for index, language in enumerate(cv.languages):
        add("Sertifika ve diller", f"/languages/{index}/name", language.name)
    return {name: items for name, items in groups.items() if items}


def check_fidelity(cv: CV, source_text: str) -> list[FidelityGroup]:
    """Look for every extracted value in ``source_text``.

    Substring matching: a very short value (a skill such as ``R``) can match inside another
    word, so a *found* result is strong evidence only for longer values; a *missing* result
    is always worth a look.
    """
    folded_source = fold(source_text)
    squashed_source = squash(source_text)
    report: list[FidelityGroup] = []
    for name, items in _collect(cv).items():
        exact = loose = 0
        missing: list[FidelityItem] = []
        for item in items:
            if fold(item.text) in folded_source:
                exact += 1
            elif squash(item.text) in squashed_source:
                loose += 1
            else:
                missing.append(item)
        report.append(FidelityGroup(name, len(items), exact, loose, tuple(missing)))
    return report


def render_fidelity(report: Sequence[FidelityGroup]) -> list[str]:
    """Human-readable lines for the fidelity report."""
    lines: list[str] = []
    missing_all: list[FidelityItem] = []
    for group in report:
        found = group.exact + group.loose
        mark = "tamam" if not group.missing else "KONTROL ET"
        loose = f" ({group.loose} tanesi noktalama/boşluk farkıyla)" if group.loose else ""
        lines.append(
            f"  {group.name}: {found}/{group.total} kaynak metinde bulundu{loose} [{mark}]"
        )
        missing_all.extend(group.missing)
    if missing_all:
        lines.append("")
        lines.append(
            f"  Kaynak metinde bulunamayan {len(missing_all)} değer (değiştirilmiş, çevrilmiş "
            "ya da uydurulmuş olabilir):"
        )
        for item in missing_all[:MAX_SHOWN_PROBLEMS]:
            preview = (
                item.text if len(item.text) <= PREVIEW_CHARS else item.text[:PREVIEW_CHARS] + "…"
            )
            lines.append(f"    {item.path}: {preview}")
        if len(missing_all) > MAX_SHOWN_PROBLEMS:
            lines.append(f"    … ve {len(missing_all) - MAX_SHOWN_PROBLEMS} tane daha")
    return lines


# --- summaries ------------------------------------------------------------------------


def _period(start: str | None, end: str | None) -> str:
    return f"[{start or '?'} → {end or '?'}]" if start or end else ""


def summarize(cv: CV) -> list[str]:
    """A compact, readable view of what was parsed."""
    contact = cv.contact
    lines = [
        f"  Kişi: {contact.full_name or '(yok)'} | e-posta: {'var' if contact.email else 'yok'} | "
        f"telefon: {'var' if contact.phone else 'yok'} | konum: {contact.location or 'yok'}",
        f"  Özet: {'var' if cv.summary else 'yok'}",
        f"  İş deneyimi: {len(cv.work_experience)}",
    ]
    for index, job in enumerate(cv.work_experience, start=1):
        lines.append(
            f"    {index}. {job.job_title or '(unvan yok)'} @ {job.company or '(şirket yok)'} "
            f"{_period(job.start_date, job.end_date)} · {len(job.bullet_points)} madde"
        )
    lines.append(f"  Eğitim: {len(cv.education)}")
    for index, education in enumerate(cv.education, start=1):
        what = ", ".join(part for part in (education.degree, education.field_of_study) if part)
        lines.append(
            f"    {index}. {what or '(derece yok)'} · {education.institution or '(okul yok)'} "
            f"{_period(education.start_date, education.end_date)}"
        )
    skills = cv.skills.technical_skills + cv.skills.soft_skills
    shown = ", ".join(skills[:12]) + (" …" if len(skills) > 12 else "")
    lines.append(
        f"  Beceriler: teknik {len(cv.skills.technical_skills)}, kişisel "
        f"{len(cv.skills.soft_skills)}" + (f" → {shown}" if skills else "")
    )
    lines.append(
        f"  Projeler: {len(cv.projects)} · Sertifikalar: {len(cv.certifications)} · "
        f"Diller: {', '.join(language.name for language in cv.languages) or 'yok'}"
    )
    return lines


# --- the run --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TryResult:
    """Everything one run produced."""

    document: ExtractedDocument
    cv: CV
    fidelity: list[FidelityGroup]
    corrected: CorrectionResult | None
    seconds: dict[str, float]


async def run(
    pdf_bytes: bytes,
    *,
    extractor: PdfTextExtractor,
    parser: CVParser,
    corrector: CVCorrector | None = None,
    operations: Sequence[Mapping[str, Any]] | None = None,
) -> TryResult:
    """Read the PDF, parse the CV, check fidelity and optionally apply corrections.

    Raises:
        BaseAppException: Any domain error of the steps (scanned PDF, not a CV, LLM problem,
            invalid correction); nothing is caught here.
    """
    seconds: dict[str, float] = {}

    started = time.perf_counter()
    document = await extractor.extract(pdf_bytes)
    seconds["pdf"] = time.perf_counter() - started

    started = time.perf_counter()
    cv = await parser.parse(document.full_text)
    seconds["parse"] = time.perf_counter() - started

    fidelity = check_fidelity(cv, document.full_text)

    corrected: CorrectionResult | None = None
    if operations is not None and corrector is not None:
        corrected = corrector.apply(cv, operations)
    return TryResult(document, cv, fidelity, corrected, seconds)


# --- command line ---------------------------------------------------------------------


def _build_services(settings: Settings) -> tuple[PdfTextExtractor, CVParser, CVCorrector]:
    return (
        build_pdf_extractor(settings),
        build_cv_parser(settings, build_llm_provider(settings)),
        build_cv_correction_service(settings),
    )


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.try_cv",
        description="CookiEZ.ai: kendi PDF CV'nle şu ana kadar yapılan her adımı dene.",
    )
    parser.add_argument("pdf", help="PDF CV dosyasının yolu")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="çıktıların yazılacağı klasör")
    parser.add_argument("--fix", metavar="JSON", help="uygulanacak düzeltmeler (JSON dosyası)")
    parser.add_argument("--show-text", action="store_true", help="okunan metni ekrana yaz")
    parser.add_argument("--yes", action="store_true", help="onay sormadan devam et")
    return parser.parse_args(argv)


def _confirm(out_dir: Path) -> bool:
    print(
        "\nBİLGİ: Bu betik CV'nin metnini OpenAI API'sine gönderir (kendi anahtarınla, hesabının\n"
        "standart veri politikasıyla). Uygulama CV'yi diske ya da loglara yazmaz; çıktılar\n"
        f"yalnızca '{out_dir}' klasörüne yazılır."
    )
    if out_dir.name != DEFAULT_OUT_DIR:
        print(f"UYARI: '{out_dir.name}' git tarafından yok sayılan bir klasör olmayabilir.")
    answer = input("Devam edilsin mi? [e/H]: ").strip().lower()
    return answer in {"e", "evet", "y", "yes"}


def _write(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    print(f"    yazıldı: {path}")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the trial. Returns the process exit code."""
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles can't print every character
        sys.stdout.reconfigure(errors="replace")
    args = _parse_arguments(argv)
    pdf_path = Path(args.pdf)
    out_dir = Path(args.out_dir)
    if not pdf_path.is_file():
        print(f"Dosya bulunamadı: {pdf_path}")
        return 1

    operations: list[dict[str, Any]] | None = None
    if args.fix:
        try:
            loaded = json.loads(Path(args.fix).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            print(f"Düzeltme dosyası okunamadı: {type(error).__name__}")
            return 1
        if not isinstance(loaded, list):
            print('Düzeltme dosyası bir JSON listesi olmalı: [{"op": ...}, ...]')
            return 1
        operations = loaded

    if not args.yes and not _confirm(out_dir):
        print("İptal edildi.")
        return 0

    try:
        settings = load_settings()
        configure_logging("INFO")  # shows counts and durations only, never CV content
        extractor, parser, corrector = _build_services(settings)
        print("\n[1/3] PDF okunuyor ve CV ayrıştırılıyor (birkaç saniye sürebilir)…")
        result = asyncio.run(
            run(
                pdf_path.read_bytes(),
                extractor=extractor,
                parser=parser,
                corrector=corrector,
                operations=operations,
            )
        )
    except ConfigurationError as error:
        print(error)
        return 1
    except BaseAppException as error:
        print(f"\nHATA [{error.code}]: {error.message}")
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = pdf_path.stem
    document = result.document
    print(
        f"\n[PDF] {document.page_count} sayfa, {len(document.full_text)} karakter, "
        f"{len(document.links)} bağlantı · {result.seconds['pdf']:.1f} sn"
    )
    for warning in document.warnings:
        print(f"  uyarı: {warning}")
    if args.show_text:
        print("\n--- okunan metin ---\n" + document.full_text + "\n--- metin sonu ---")
    print(f"\n[CV] ayrıştırıldı · {result.seconds['parse']:.1f} sn")
    for line in summarize(result.cv):
        print(line)
    print("\n[Sadakat] Çıkarılan değerler PDF metninde gerçekten geçiyor mu?")
    for line in render_fidelity(result.fidelity):
        print(line)

    print("\nDosyalar:")
    _write(out_dir / f"{stem}.text.txt", document.full_text)
    _write(out_dir / f"{stem}.cv.json", result.cv.model_dump_json(indent=2))
    if result.corrected is not None:
        print(f"\n[Düzeltme] {len(result.corrected.changes)} işlem uygulandı:")
        for change in result.corrected.changes:
            origin = f" (kaynak {change.from_path})" if change.from_path else ""
            print(f"  {change.operation:6s} {change.path}{origin}")
        _write(out_dir / f"{stem}.corrected.json", result.corrected.cv.model_dump_json(indent=2))
        _write(
            out_dir / f"{stem}.changes.json",
            json.dumps(
                [entry.model_dump(mode="json") for entry in result.corrected.changes],
                indent=2,
                ensure_ascii=False,
            ),
        )
    print("\nBu dosyalar kişisel veri içerir: git'e eklemeyin, paylaşmayın.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

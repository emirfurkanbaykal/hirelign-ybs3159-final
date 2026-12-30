"""Render a CV as a PDF with WeasyPrint, and look at what is inside it.

Usage (from the project root):

    python -m scripts.render_pdf --check            # is the PDF engine ready? Turkish letters?
    python -m scripts.render_pdf                    # the mock CV -> local_data/harvard_sample.pdf
    python -m scripts.render_pdf --turkish          # a Turkish mock CV (Turkish headings)
    python -m scripts.render_pdf --long             # a long CV: check the page breaks by eye
    python -m scripts.render_pdf --input my_cv.json --output cv.pdf --language tr

After writing the file it prints what is inside: pages, fonts (embedded or not), selectable
text, images, and whether the PDF is tagged. This script writes the file because you ask it to,
for you to open; the application itself (``app.services.rendering.pdf``) never writes a PDF to
disk.
"""

import argparse
import asyncio
import copy
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import BaseAppException
from app.core.phrasing import Language
from app.core.rendering import PdfEngineUnavailableError, RenderingError
from app.schemas.cv import CV
from app.services.pdf.inspector import PdfReport, inspect_pdf
from app.services.rendering import PdfResumeRenderer, WeasyPrintConverter, build_harvard_renderer
from scripts.render_cv import SAMPLE_CV

DEFAULT_OUTPUT = Path("local_data") / "harvard_sample.pdf"
TURKISH_LETTERS = "ĞÜŞİÖÇ ğüşıöç"

TURKISH_CV: dict[str, Any] = {
    "contact": {
        "full_name": "Çağrı Öztürk-Şahin",
        "email": "cagri.ozturk@example.com",
        "phone": "+90 532 000 00 00",
        "location": "İstanbul, Türkiye",
        "linkedin_url": "linkedin.com/in/cagri-ozturk-example",
    },
    "summary": (
        "Altı yıllık deneyime sahip, güvenilir ve ölçeklenebilir arka uç sistemleri geliştiren "
        "yazılım mühendisi. Veri tutarlılığına, ölçülebilir sonuçlara ve ekip içi bilgi "
        "paylaşımına önem verir."
    ),
    "education": [
        {
            "institution": "İstanbul Teknik Üniversitesi",
            "location": "İstanbul",
            "degree": "Lisans",
            "field_of_study": "Bilgisayar Mühendisliği",
            "start_date": "2013-09",
            "end_date": "2017-06",
            "gpa": "3,42 / 4,00",
            "highlights": ["Bitirme projesi: Işık ve enerji tüketimi izleme sistemi (AA)."],
        }
    ],
    "work_experience": [
        {
            "company": "Güneş Yazılım A.Ş.",
            "location": "Ankara",
            "job_title": "Kıdemli Yazılım Geliştirici",
            "start_date": "2021-03",
            "end_date": "Present",
            "bullet_points": [
                "Müşteri portalı için ölçeklenebilir REST API'leri tasarladım; günlük 1,2 milyon "
                "isteği işleyen servisler geliştirdim.",
                "Rapor üretim süresini 12 dakikadan 3 dakikaya düşürdüm.",
                "ISO 27001 ÜRÜN GÜVENLİĞİ denetimine hazırlık çalışmalarını yürüttüm.",
                "Üç yeni mühendisin işe alım ve oryantasyon sürecini yönettim.",
            ],
        },
        {
            "company": "Ömür Lojistik Ltd. Şti.",
            "location": "İzmir",
            "job_title": "Yazılım Geliştirici",
            "start_date": "2017-08",
            "end_date": "2021-02",
            "bullet_points": [
                "Sevkiyat takip uygulamasının arka ucunu Python ile geliştirdim.",
                "Çözüm ortaklarıyla ortak API sözleşmeleri hazırladım.",
            ],
        },
    ],
    "projects": [
        {
            "name": "Ağrı Dağı Hava İzleme",
            "technologies": ["Python", "FastAPI", "PostgreSQL"],
            "description": "Dağ evleri için hava durumu ve güvenlik uyarı servisi.",
            "bullet_points": ["Uyarı gecikmesini ortalama 9 saniyeden 2 saniyeye indirdim."],
        }
    ],
    "skills": {
        "technical_skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Git"],
        "soft_skills": ["Takım çalışması", "İletişim", "Zaman yönetimi", "Çözüm odaklılık"],
    },
    "certifications": [
        {"name": "Profesyonel Scrum Master", "issuer": "Scrum.org", "date": "2020-05"}
    ],
    "languages": [
        {"name": "Türkçe", "proficiency": "Ana dil"},
        {"name": "İngilizce", "proficiency": "İleri"},
    ],
}


def long_cv(positions: int = 14) -> dict[str, Any]:
    """The mock CV with ``positions`` jobs of five bullet points each: it must flow over pages."""
    data = copy.deepcopy(SAMPLE_CV)
    data["work_experience"] = [
        {
            "company": f"Company {number:02d}",
            "location": "Ankara",
            "job_title": f"Role {number:02d}",
            "start_date": "2010-01",
            "end_date": "2012-01",
            "bullet_points": [
                f"Entry {number:02d} bullet {bullet} "
                + "describes some work and what came out of it " * 3
                + f"END{number:02d}X{bullet}"
                for bullet in range(1, 6)
            ],
        }
        for number in range(1, positions + 1)
    ]
    return data


def mock_cv(*, turkish: bool = False, long: bool = False) -> dict[str, Any]:
    """The mock CV to render: Turkish, long, or the default."""
    if turkish:
        return TURKISH_CV
    return long_cv() if long else SAMPLE_CV


def _structure(report: PdfReport) -> str:
    wanted = ("H1", "H2", "H3", "P", "LI")
    return ", ".join(f"{role} x{report.roles[role]}" for role in wanted if role in report.roles)


def describe(report: PdfReport) -> list[str]:
    """What the checker prints about a PDF, line by line."""
    width, height = report.page_size
    return [
        f"  pages          : {report.pages} (page {width:.0f} x {height:.0f} pt; A4 = 595 x 842)",
        f"  selectable text: {report.chars:,} characters on the pages (vector text, not a picture)",
        f"  images         : {report.images}",
        f"  tagged PDF     : {'yes' if report.tagged else 'NO'} ({_structure(report)})",
        f"  language/title : {report.language or '-'} / {report.title or '-'}",
        *(
            f"  font           : {font.name} ({'embedded' if font.embedded else 'NOT EMBEDDED'})"
            for font in report.fonts
        ),
    ]


async def _render(cv: CV, language: Language) -> bytes:
    """The PDF of ``cv`` as bytes. No application settings are needed to look at a PDF."""
    renderer = PdfResumeRenderer(build_harvard_renderer(), WeasyPrintConverter())
    return (await renderer.render_pdf(cv, language=language)).getvalue()


def check_engine() -> int:
    """Render a Turkish test page and report whether everything is in order."""
    cv = CV.model_validate({"contact": {"full_name": TURKISH_LETTERS}, "summary": TURKISH_LETTERS})
    try:
        report = inspect_pdf(asyncio.run(_render(cv, "tr")))
    except PdfEngineUnavailableError as error:
        print(f"HATA: PDF motoru yüklenemedi.\n{error.message}")
        return 1
    print("PDF motoru çalışıyor.")
    print("\n".join(describe(report)))
    missing = [char for char in TURKISH_LETTERS if char != " " and char not in report.text]
    if missing or not report.all_fonts_embedded:
        embedded = report.all_fonts_embedded
        print(f"HATA: eksik Türkçe karakterler: {missing}; yazı tipleri gömülü mü: {embedded}")
        print("Bir serif yazı tipi kurun (Debian/Ubuntu: apt install fonts-liberation).")
        return 1
    print(f"Türkçe karakterler PDF'te doğru okunuyor: {TURKISH_LETTERS}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the script. Returns the process exit code."""
    parser = argparse.ArgumentParser(
        prog="python -m scripts.render_pdf", description=(__doc__ or "").split("\n")[0]
    )
    parser.add_argument(
        "--check", action="store_true", help="test the PDF engine and Turkish letters"
    )
    parser.add_argument("--input", type=Path, help="a CV as JSON (the CV schema)")
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT, help="where to write the PDF"
    )
    parser.add_argument("--language", choices=["en", "tr"], help="headings and months")
    parser.add_argument("--turkish", action="store_true", help="use the Turkish mock CV")
    parser.add_argument("--long", action="store_true", help="use a long mock CV (many pages)")
    args = parser.parse_args(argv)

    if args.check:
        return check_engine()

    language: Language = args.language or ("tr" if args.turkish else "en")
    try:
        if args.input is not None:
            cv = CV.model_validate_json(args.input.read_text(encoding="utf-8"))
        else:
            cv = CV.model_validate(mock_cv(turkish=args.turkish, long=args.long))
        data = asyncio.run(_render(cv, language))
    except OSError as error:
        print(f"HATA: dosya okunamadı: {error}")
        return 1
    except ValidationError as error:
        print(f"HATA: CV şemaya uymuyor ({error.error_count()} sorun):\n{error}")
        return 1
    except PdfEngineUnavailableError as error:
        print(f"HATA: PDF motoru yüklenemedi.\n{error.message}")
        return 1
    except (RenderingError, BaseAppException) as error:
        print(f"HATA: {error.message}")
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(data)
    print(f"PDF yazıldı: {args.output} ({len(data):,} bayt)")
    print("\n".join(describe(inspect_pdf(data))))
    print("Dosyayı açıp sayfa geçişlerini gözle kontrol edin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

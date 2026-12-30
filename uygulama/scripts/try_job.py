"""Try the job posting parser on a real posting (one you copied yourself).

Usage (from the project root, with OPENAI_API_KEY in your local .env):

    python -m scripts.try_job local_data\\ilan.txt
    python -m scripts.try_job ilan.txt --show-text

Put the posting text into a plain text file first: open the posting in your browser, select
the text, copy it and paste it into Notepad (File > Save As, Encoding: UTF-8). Nothing is
fetched from any website: the parser only reads the text you give it.

What it prints: the job title, the minimum years of experience, and the mandatory, preferred
and soft skills the model found. Check three things: (1) mandatory and preferred skills are in
the right lists, (2) nothing from the company description or the benefits shows up, (3) no
skill is there that the posting does not mention. The log lines show how many items the
grounding check removed (``removed=``): anything above 0 means the model invented something and
the code dropped it.

Privacy: the posting text is sent to the OpenAI API with your own key. The application writes
nothing to its logs; the result goes to ``local_data/`` (ignored by git) and to your terminal.
"""

import argparse
import asyncio
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from app.core.config import ConfigurationError, Settings, load_settings
from app.core.exceptions import BaseAppException
from app.core.job_posting import JobPostingParser
from app.core.logging_config import configure_logging
from app.schemas.job_posting import JobPosting
from app.services.job_posting import build_job_posting_parser
from app.services.llm import build_llm_provider

DEFAULT_OUT_DIR = "local_data"


def _build_parser(settings: Settings) -> JobPostingParser:
    return build_job_posting_parser(settings, build_llm_provider(settings))


def summarize(posting: JobPosting) -> list[str]:
    """A compact, readable view of what was extracted."""

    def skills(label: str, items: list[str]) -> str:
        return f"  {label} ({len(items)}): " + (", ".join(items) if items else "yok")

    years = posting.minimum_years_of_experience
    return [
        f"  İlan unvanı: {posting.job_title or 'belirtilmemiş'}",
        f"  En az deneyim: {'belirtilmemiş' if years is None else f'{years} yıl'}",
        skills("Zorunlu beceriler", posting.mandatory_skills),
        skills("Tercih edilen beceriler", posting.preferred_skills),
        skills("Kişisel beceriler", posting.soft_skills),
    ]


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.try_job",
        description="CookiEZ.ai: kopyaladığın bir iş ilanıyla ilan ayrıştırıcıyı dene.",
    )
    parser.add_argument("posting", help="ilan metnini içeren metin dosyasının yolu")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="çıktının yazılacağı klasör")
    parser.add_argument("--show-text", action="store_true", help="okunan metni ekrana yaz")
    parser.add_argument("--yes", action="store_true", help="onay sormadan devam et")
    return parser.parse_args(argv)


def _confirm(out_dir: Path) -> bool:
    print(
        "\nBİLGİ: Bu betik ilan metnini OpenAI API'sine gönderir (kendi anahtarınla, hesabının\n"
        "standart veri politikasıyla). Uygulama metni diske ya da loglara yazmaz; çıktı\n"
        f"yalnızca '{out_dir}' klasörüne yazılır."
    )
    if out_dir.name != DEFAULT_OUT_DIR:
        print(f"UYARI: '{out_dir.name}' git tarafından yok sayılan bir klasör olmayabilir.")
    answer = input("Devam edilsin mi? [e/H]: ").strip().lower()
    return answer in {"e", "evet", "y", "yes"}


def main(argv: Sequence[str] | None = None) -> int:
    """Run the trial. Returns the process exit code."""
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles can't print every character
        sys.stdout.reconfigure(errors="replace")
    args = _parse_arguments(argv)
    path = Path(args.posting)
    out_dir = Path(args.out_dir)
    if not path.is_file():
        print(f"Dosya bulunamadı: {path}")
        return 1
    try:
        text = path.read_text(encoding="utf-8-sig")  # Notepad may add a byte order mark
    except UnicodeDecodeError:
        print("Dosya UTF-8 olarak okunamadı. Not Defteri'nde 'Farklı Kaydet' ile UTF-8 seçin.")
        return 1

    if not args.yes and not _confirm(out_dir):
        print("İptal edildi.")
        return 0

    try:
        settings = load_settings()
        configure_logging("INFO")  # shows counts and durations only, never the text
        parser = _build_parser(settings)
        print("\nİlan ayrıştırılıyor (birkaç saniye sürebilir)…")
        started = time.perf_counter()
        posting = asyncio.run(parser.parse(text))
        seconds = time.perf_counter() - started
    except ConfigurationError as error:
        print(error)
        return 1
    except BaseAppException as error:
        print(f"\nHATA [{error.code}]: {error.message}")
        return 1

    if args.show_text:
        print("\n--- okunan metin ---\n" + text + "\n--- metin sonu ---")
    print(f"\n[İlan] ayrıştırıldı · {seconds:.1f} sn")
    for line in summarize(posting):
        print(line)

    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{path.stem}.job.json"
    target.write_text(posting.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nDosya yazıldı: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

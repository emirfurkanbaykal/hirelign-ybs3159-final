"""Try skill normalization on skills you type.

Usage (from the project root):

    python -m scripts.try_skills "K8s" "Yapay Zeka" "Java Script" "Acme Internal Tool"
    python -m scripts.try_skills --file local_data/beceriler.txt
    python -m scripts.try_skills --model "Çevik Metodolojiler"

By default only the local synonym dictionary is used: no API key, no cost, the same answer
every time. With ``--model`` a model may also match names the dictionary does not know (needs
OPENAI_API_KEY in your local .env; the names you type are sent to the OpenAI API).

For each skill it prints the canonical form and how it was found, then lists the skills that
merged into one. Check three things: the synonyms you expect do merge, similar but different
skills (Java and JavaScript, C and C++) do not, and an unknown tool is kept as you wrote it.
"""

import argparse
import asyncio
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from app.core.config import ConfigurationError, load_settings
from app.core.exceptions import BaseAppException
from app.core.logging_config import configure_logging
from app.core.skills import SkillNormalizer
from app.services.llm import build_llm_provider
from app.services.skills import HybridSkillNormalizer, SkillDictionary

_HOW = {"dictionary": "sözlük", "model": "model", "unchanged": "değişmedi"}


def _build_normalizer(use_model: bool) -> SkillNormalizer:
    """The dictionary-only normalizer, or one that may also ask the model."""
    dictionary = SkillDictionary.bundled()
    if not use_model:
        return HybridSkillNormalizer(dictionary)
    settings = load_settings()
    configure_logging("INFO")  # shows counts only, never the skill names
    return HybridSkillNormalizer(
        dictionary, build_llm_provider(settings), max_model_terms=settings.skill_llm_max_terms
    )


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.try_skills",
        description="CookiEZ.ai: yazdığın becerilerin standart (canonical) hâlini gör.",
    )
    parser.add_argument("skills", nargs="*", help="beceriler (her biri ayrı bir argüman)")
    parser.add_argument("--file", help="her satırda bir beceri olan metin dosyası")
    parser.add_argument("--model", action="store_true", help="sözlükte olmayanları modele de sor")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the trial. Returns the process exit code."""
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles can't print every character
        sys.stdout.reconfigure(errors="replace")
    args = _parse_arguments(argv)
    skills = [skill.strip() for skill in args.skills if skill.strip()]
    if args.file:
        path = Path(args.file)
        if not path.is_file():
            print(f"Dosya bulunamadı: {path}")
            return 1
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except UnicodeDecodeError:
            print("Dosya UTF-8 olarak okunamadı. Not Defteri'nde 'Farklı Kaydet' ile UTF-8 seçin.")
            return 1
        skills += [line.strip() for line in lines if line.strip()]
    if not skills:
        print('Beceri verilmedi. Örnek: python -m scripts.try_skills "K8s" "Yapay Zeka"')
        return 2

    try:
        normalizer = _build_normalizer(args.model)
        results = asyncio.run(normalizer.normalize(skills))
    except ConfigurationError as error:
        print(error)
        return 1
    except BaseAppException as error:
        print(f"\nHATA [{error.code}]: {error.message}")
        return 1

    width = max(len(skill.original) for skill in results)
    print()
    for skill in results:
        print(f"  {skill.original:<{width}}  →  {skill.canonical}  [{_HOW[skill.resolution]}]")

    groups: dict[str, list[str]] = defaultdict(list)
    for skill in results:
        if skill.original not in groups[skill.canonical]:
            groups[skill.canonical].append(skill.original)
    merged = {canonical: names for canonical, names in groups.items() if len(names) > 1}
    print(f"\n{len(results)} beceri, {len(groups)} farklı standart hâl.")
    if merged:
        print("Aynı beceri olarak birleşenler:")
        for canonical, names in merged.items():
            print(f"  {canonical}: {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

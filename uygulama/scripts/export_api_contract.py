"""Write the API contract for the people who build an interface: OpenAPI and the error codes.

Usage (from the project root)::

    python -m scripts.export_api_contract           # writes docs/frontend/openapi.json and
                                                    # docs/frontend/hata-kodlari.md
    python -m scripts.export_api_contract --check   # exit 1 if the files are out of date

The files are generated from the code, so they cannot drift from it: a test runs ``--check``.
"""

import argparse
import importlib
import json
import os
import pkgutil
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPENAPI = ROOT / "docs" / "frontend" / "openapi.json"
ERRORS = ROOT / "docs" / "frontend" / "hata-kodlari.md"

ERRORS_HEAD = """# Hata kodları (API sözleşmesi)

Bu dosya koddan üretilir (`python -m scripts.export_api_contract`): elle düzenleme.

Her hata cevabı aynı gövdeyle gelir:

```json
{"error": "İnsanın okuyacağı açıklama", "code": "makinenin_okuyacagi_kod", "request_id": "..."}
```

Arayüz **`code`** alanına göre karar verir, `error` metnine göre değil (metin değişebilir, kod
değişmez). `request_id`'yi kullanıcıya "destek kodu" olarak gösterebilirsin; başka bir şey
gösterme (yığın izi, sunucu adı vb. zaten gönderilmez).

| Kod | HTTP | Ne zaman |
|-----|------|----------|
"""


def _settings_for_export() -> None:
    """The settings a documentation build needs (no database is opened, nothing is called)."""
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ.setdefault("CORS_ALLOWED_ORIGINS", "http://localhost:5173")


def openapi_text() -> str:
    _settings_for_export()
    from app.core.config import Settings
    from app.main import create_app

    app = create_app(Settings(_env_file=None))
    return json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _first_line(text: str | None) -> str:
    line = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    return line.replace("|", "\\|")


def errors_text() -> str:
    _settings_for_export()
    import app as package
    from app.core.exceptions import BaseAppException

    for module in pkgutil.walk_packages(package.__path__, "app."):
        if module.name.startswith("app.core"):
            importlib.import_module(module.name)
    seen: dict[str, tuple[int, str]] = {}
    pending = list(BaseAppException.__subclasses__())
    while pending:
        cls = pending.pop()
        pending.extend(cls.__subclasses__())
        code = cls.__dict__.get("code")
        if isinstance(code, str) and code not in seen:
            seen[code] = (int(getattr(cls, "http_status", 500)), _first_line(cls.__doc__))
    rows = [f"| `{code}` | {status} | {why} |" for code, (status, why) in sorted(seen.items())]
    return ERRORS_HEAD + "\n".join(rows) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="export_api_contract", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--check", action="store_true", help="fail if the files are out of date")
    arguments = parser.parse_args(argv)
    wanted = {OPENAPI: openapi_text(), ERRORS: errors_text()}
    stale = [
        path
        for path, text in wanted.items()
        if not path.exists() or path.read_text("utf-8") != text
    ]
    if arguments.check:
        for path in stale:
            print(
                f"out of date: {path.relative_to(ROOT)} (run python -m scripts.export_api_contract)"
            )  # noqa: T201
        return 1 if stale else 0
    for path, text in wanted.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
        print(f"wrote {path.relative_to(ROOT)}")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())

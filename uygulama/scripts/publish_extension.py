"""Build the extension and put its ZIP where the panel offers it.

    python -m scripts.publish_extension            # build, then copy
    python -m scripts.publish_extension --no-build # copy the ZIP that is already there

The addresses (WXT_ENGINE_URL, WXT_WEB_URL) are written into the package when it is built, so a
package built for localhost works on this computer only. The public key in ``extension/.env`` keeps
the id that the engine lets in (CORS); without it nothing is published.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "extension"
TARGET = ROOT / "web" / "downloads" / "hirelign-eklenti.zip"


def newest_zip(folder: Path) -> Path:
    """The Chrome package ``wxt zip`` wrote last."""
    found = sorted(folder.glob("*-chrome.zip"), key=lambda p: p.stat().st_mtime)
    if not found:
        raise SystemExit("no extension ZIP was found: run without --no-build")
    return found[-1]


def check(package: Path) -> dict[str, object]:
    """The manifest inside the package; refuses one without a fixed id or with test permissions."""
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    if not manifest.get("key"):
        raise SystemExit("no public key in the package (WXT_EXTENSION_PUBLIC_KEY)")
    if manifest.get("host_permissions"):
        raise SystemExit("this is a test build (host_permissions): it is not published")
    return dict(manifest)


def main(arguments: list[str]) -> int:
    if "--no-build" not in arguments:
        npm = shutil.which("npm.cmd") or shutil.which("npm")
        if npm is None:
            raise SystemExit("npm was not found")
        subprocess.run([npm, "run", "zip"], cwd=EXTENSION, check=True, stdin=subprocess.DEVNULL)
    package = newest_zip(EXTENSION / ".output")
    manifest = check(package)
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(package, TARGET)
    print(f"{TARGET.relative_to(ROOT)} (version {manifest.get('version')})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

"""Build the engine ZIP for the teammate from a git ref (F5 §7, E125).

The source is the committed tree, never the working tree. Blacklisted paths are dropped, then
every remaining file is scanned for secrets; a hit stops the package and the message names only
the file and the rule, never the value. Nothing is sent anywhere (E34): this only writes a file.

Usage: python -m scripts.package_engine --out dist
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import re
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

_BLOCKED_FOLDERS = frozenset({".git", "node_modules", "__pycache__"})
# Only at the top of the repository: ``app/services/crm`` is the engine, ``crm/`` the old demo.
_BLOCKED_TOP_FOLDERS = frozenset({"crm", "local_data", "dist", "reports"})
_BLOCKED_FILES = frozenset({"scripts/demo_server.py"})
_BLOCKED_PATTERNS = ("*.db", "*.sqlite*", "*.pyc")

_SK_KEY = re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_ENV_VALUE = re.compile(
    r"^[ \t]*(?:export[ \t]+)?(?:ENGINE_KEY|OPENAI_API_KEY|VAULT_KEY|AUTH_SECRET_KEY"
    r"|SMTP_PASSWORD)[ \t]*[=:][ \t]*[\"']?[^\s\"']{16,}",
    re.MULTILINE,
)
_URL_PASSWORD = re.compile(r"://[^/\s:@]+:(?!password@|pass@|sifre@|\*+@)[^/\s@]{8,}@")
_CODE_SUFFIXES = frozenset({".py", ".ts", ".tsx", ".js", ".mjs"})
_FIXED_TIME = (2026, 1, 1, 0, 0, 0)


class PackageSecretError(Exception):
    """A tracked file looks like it holds a secret; the message never repeats the value."""


def is_blocked(path: str) -> bool:
    """True for paths that must never go in the package (checked on tracked files too)."""
    parts = PurePosixPath(path).parts
    name = parts[-1]
    if path in _BLOCKED_FILES or name.startswith("test_crm_") and parts[0] == "tests":
        return True
    if len(parts) > 1 and parts[0] in _BLOCKED_TOP_FOLDERS:
        return True
    if any(part in _BLOCKED_FOLDERS or part.startswith(".output") for part in parts[:-1]):
        return True
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return True
    if name.endswith(".env") and name != ".env.example":
        return False  # a file like deploy/prod.env is scanned, not silently dropped
    return any(fnmatch.fnmatch(name, pattern) for pattern in _BLOCKED_PATTERNS)


def scan_for_secrets(path: str, content: bytes) -> str | None:
    """Return the name of the rule that matched, or None. Never returns the matched text."""
    text = content.decode("utf-8", errors="replace")
    if _SK_KEY.search(text):
        return "sk-key"
    if _PRIVATE_KEY.search(text):
        return "private-key"
    if PurePosixPath(path).suffix not in _CODE_SUFFIXES and _ENV_VALUE.search(text):
        return "key-assignment"
    if PurePosixPath(path).suffix not in _CODE_SUFFIXES and _URL_PASSWORD.search(text):
        return "url-password"
    return None


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(  # noqa: S603
        ["git", *args], cwd=repo, check=True, capture_output=True
    ).stdout


def _tracked_blobs(repo: Path, ref: str) -> list[tuple[str, str]]:
    """(path, blob sha) for every file in the ref's tree."""
    raw = _git(repo, "ls-tree", "-r", "-z", ref)
    blobs: list[tuple[str, str]] = []
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        meta, _, path = entry.partition(b"\t")
        _mode, kind, sha = meta.decode("ascii").split()
        if kind == "blob":
            blobs.append((path.decode("utf-8"), sha))
    return blobs


def _read_blob(repo: Path, sha: str) -> bytes:
    return _git(repo, "cat-file", "blob", sha)


def build_engine_zip(repo: Path, out_dir: Path, ref: str = "HEAD") -> Path:
    """Write ``hirelign-motor-<sha7>.zip`` into ``out_dir`` from ``ref`` and return its path."""
    commit = _git(repo, "rev-parse", ref).decode("ascii").strip()
    files: dict[str, bytes] = {}
    for path, sha in _tracked_blobs(repo, commit):
        if is_blocked(path):
            continue
        content = _read_blob(repo, sha)
        rule = scan_for_secrets(path, content)
        if rule is not None:
            raise PackageSecretError(f"possible secret in {path} (rule: {rule}); no ZIP written")
        files[path] = content

    manifest = [f"commit {commit}"]
    manifest += [f"{hashlib.sha256(files[p]).hexdigest()}  {p}" for p in sorted(files)]
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"hirelign-motor-{commit[:7]}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo("MANIFEST.txt", _FIXED_TIME), "\n".join(manifest) + "\n")
        for path in sorted(files):
            archive.writestr(zipfile.ZipInfo(path, _FIXED_TIME), files[path])
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the engine ZIP from a git ref.")
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument("--ref", default="HEAD")
    args = parser.parse_args()
    print(build_engine_zip(Path.cwd(), args.out, args.ref))


if __name__ == "__main__":
    main()

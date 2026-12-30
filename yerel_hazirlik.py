"""Windows localhost hazırlığı. Paket kurmaz, anahtarları ekrana yazmaz."""
from pathlib import Path
import argparse
import base64
import secrets
import sys
import shutil
import os

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / "uygulama"
CRM = ROOT / "crm"
EXT = ENGINE / "extension"


def settings():
    key = secrets.token_hex(32)
    vault = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    extension = (EXT / ".env.example").read_text(encoding="utf8")
    if not any(l.startswith("WXT_EXTENSION_PUBLIC_KEY=") and len(l)>60 for l in extension.splitlines()):
        raise SystemExit("Missing public extension key")
    return {
        ENGINE / ".env": (
            "ENVIRONMENT=development\n"
            "LLM_PROVIDER=openai\nOPENAI_API_KEY=\nJOBS_SOURCE=web_search\n"
            "CORS_ALLOWED_ORIGINS=http://localhost:8000,chrome-extension://ccjielhifjhffkejjghkljcofelkdehg\n"
            "PUBLIC_BASE_URL=http://localhost:8000\n"
            "EMAIL_SIGNUP_ENABLED=true\nMAIL_TO_CONSOLE=true\nALERTS_SCHEDULER_ENABLED=false\n"
            f"VAULT_KEY={vault}\nAUTH_SECRET_KEY={secrets.token_urlsafe(64)}\n"
            "CRM_BASE_URL=http://127.0.0.1:8020\n"
            f"ENGINE_KEY={key}\nCRM_SEND_OCCURRED_AT=false\nCRM_POLL_SECONDS=1\n"
        ),
        CRM / ".env": f"CRM_SEED=1\nCRM_DATABASE_URL=\nENGINE_KEY={key}\nSMTP_HOST=\n",
        EXT / ".env": extension.rstrip()+"\nWXT_WEB_URL=http://localhost:8000/panel\n",
    }


def initialize():
    files = settings()
    if any(p.is_symlink() or not p.resolve().is_relative_to(ROOT) for p in files):
        raise SystemExit("Unexpected settings path")
    if any(p.exists() for p in files):
        if all(p.is_file() for p in files):
            print("Settings already exist. No files modified. Check existing settings separately.")
            return
        raise SystemExit("Partial .env setup found. Nothing overwritten. Preserve existing keys.")
    for base in (ENGINE, CRM):
        data = base / "local_data"
        if data.exists() and any(data.iterdir()):
            raise SystemExit("Existing data found. Preserve its keys, no files modified.")
    for p, body in files.items():
        with p.open("x", encoding="utf8", newline="\n") as f:
            f.write(body)
    print("Created three local .env files. Keep them private.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", action="store_true", help="Create private settings for a fresh local copy")
    args = parser.parse_args()
    print("Python", sys.version.split()[0])
    for name in ["git", "node", "npm"]:
        print(name, shutil.which(name) or "not found on PATH")
    for env in ("OPENAI_API_KEY","ENGINE_KEY","VAULT_KEY","CRM_BASE_URL","CRM_DATABASE_URL",
                "DATABASE_URL","SMTP_HOST","ENVIRONMENT","AUTH_SECRET_KEY","CRM_DATA"):
        if env in os.environ:
            print("Check external setting before launching:",env)
    if args.init:
        initialize()

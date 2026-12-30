"""One live web search, printed raw: why does the job search find nothing?

Run it from the project folder, with the virtual environment on::

    python -m scripts.jobs_diag "veri bilimi" Bursa
    python -m scripts.jobs_diag "data scientist" Istanbul gpt-4.1

It reads ``OPENAI_API_KEY`` from the environment or the local ``.env`` and never prints it.
Only the words you type are sent. One call costs a few cents at most.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ENDPOINT = "https://api.openai.com/v1/responses"


def _key() -> str:
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    env = Path(".env")
    if not key and env.is_file():
        for line in env.read_text("utf-8").splitlines():
            if line.startswith("OPENAI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    return key


def main(argv: list[str]) -> int:
    role = argv[1] if len(argv) > 1 else "data scientist"
    place = argv[2] if len(argv) > 2 else ""
    model = argv[3] if len(argv) > 3 else "gpt-4o-mini"
    key = _key()
    if not key:
        print("OPENAI_API_KEY was not found (environment or .env).")
        return 1
    where = f" in {place}" if place else ""
    body: dict[str, Any] = {
        "model": model,
        "store": False,
        "tools": [{"type": "web_search"}],
        "input": (
            f"Find current open job postings for: {role}{where}. Give at most 5, each with title, "
            "company and the address of the posting page. Search in Turkish and English."
        ),
    }
    request = urllib.request.Request(  # noqa: S310 - fixed https endpoint
        ENDPOINT,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            data = json.loads(response.read())
    except urllib.error.HTTPError as error:
        print(f"HTTP {error.code}: {error.read().decode('utf-8', 'replace')[:800]}")
        return 2
    except OSError as error:
        print(f"No answer: {type(error).__name__}")
        return 2
    print(f"model: {model}  status: ok")
    searches = 0
    for item in data.get("output") or []:
        kind = item.get("type")
        if kind == "web_search_call":
            searches += 1
        if kind == "message":
            for part in item.get("content") or []:
                print("\n--- answer ---\n" + str(part.get("text", ""))[:2500])
                notes = [
                    a for a in part.get("annotations") or [] if a.get("type") == "url_citation"
                ]
                print(f"\n--- {len(notes)} cited address(es) ---")
                for note in notes[:10]:
                    print(" ", note.get("url"))
    print(f"\nsearch calls made: {searches}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

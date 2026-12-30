"""Demo mode: the real application with a scripted model. No OpenAI key, no cost, no network.

For the people building an interface, and for a presentation without Wi-Fi. Everything is the real
server (accounts, consent, scoring, the traffic light, the PDF, the saved CV, the alert screens):
only the language model and the embeddings are replaced by the fakes of the test suite, so the
answers have exactly the shapes of production.

Usage (from the project root)::

    python -m scripts.demo_server            # http://localhost:8000, user "demo", password below
    python -m scripts.demo_server --port 8010

What the scripted model reads, whatever you upload or paste:

* every CV is read as the sample CV (upload ``docs/frontend/demo/ornek-cv.pdf``, which is that
  CV, so the check that the answer is grounded in the PDF passes);
* a job posting is read by its words: one that mentions **React** is the frontend role (RED),
  one that asks for **7 years** is the senior role (YELLOW), one that writes **vb.** is the
  Turkish role with a group of options and a field of study, any other is the backend role
  (GREEN). The postings are in ``docs/frontend/demo/``;
* the interview pool (8 categories, hand-written) is real; "more questions" and the feedback on an
  answer are scripted, and one sponsor card (a made-up one, labelled "Sponsorlu") shows on the
  Python, SQL and AWS pages;
* the Jobs page finds the same four postings (on ``example.com`` addresses) whatever the filters,
  so liking, hiding and "I applied" can be shown without a network.

One account: ``demo``, with the password below.

Never use it with real people: it is a stage set. It refuses ``ENVIRONMENT=production``.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEMO_USER = "demo"
DEMO_PASSWORD = "Hirelign-Sunum-2026"  # a demo account on a throwaway database, nothing more
DEMO_VAULT_KEY = "_BHXQVih13E0qlcbjtfAwYUBUw8OYUll9kK5kEwuM9s="  # demo only: never reuse it


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="demo_server", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    return parser.parse_args(argv)


_DEMO_SPONSORS = [  # made-up sponsors: example.com is reserved for examples
    {
        "category": category,
        "title": f"{name} kursu (örnek reklam)",
        "provider": "Örnek Eğitim Platformu",
        "description": "Bu kart bir demodur: gerçek bir sponsor veya kurs değildir.",
        "url": f"https://example.com/kurslar/{category}",
    }
    for category, name in (("python", "Python"), ("sql", "SQL"), ("aws", "AWS"))
]


def _write_sponsors(folder: Path) -> Path:
    """The sponsor file of the demo: three made-up cards, to show the slot."""
    path = folder / "sponsors.json"
    path.write_text(json.dumps(_DEMO_SPONSORS, ensure_ascii=False), "utf-8")
    return path


def _prepare_environment(database: Path) -> None:
    """A throwaway database and the settings of a development server (never production)."""
    if os.environ.get("ENVIRONMENT") == "production":
        raise SystemExit("demo_server refuses ENVIRONMENT=production")
    os.environ.update(
        {
            "ENVIRONMENT": "development",
            "DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}",
            "OPENAI_API_KEY": "demo-not-a-real-key",
            "VAULT_KEY": DEMO_VAULT_KEY,
            "CORS_ALLOWED_ORIGINS": os.environ.get(
                "CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000"
            ),
            "DATA_CONTROLLER_NAME": "Hirelign demo (not a real service)",
            "DATA_CONTROLLER_CONTACT": "demo@example.invalid",
            "ALERTS_SCHEDULER_ENABLED": "false",
            "SPONSORS_FILE": str(_write_sponsors(database.parent)),
        }
    )
    os.environ.pop("SMTP_HOST", None)  # a demo never sends e-mail
    os.environ["PUBLIC_BASE_URL"] = "http://localhost:8000"
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [sys.executable, "-m", "scripts.create_user", "--username", DEMO_USER, "--password-stdin"],
        cwd=ROOT,
        input=f"{DEMO_PASSWORD}\n",
        text=True,
        check=True,
        capture_output=True,
    )
    _seed_contact()


def _seed_contact() -> None:
    """Give the demo account an address, so the job alert of the demo can be saved.

    The address is made up and nothing is ever sent to it: the demo mailer below only swallows.
    """
    import asyncio

    from app.core.config import get_settings
    from app.core.database import Database
    from app.db.repositories import UserRepository, VaultRepository
    from app.services.alerts.scheduler import vault_for

    async def go() -> None:
        settings = get_settings()
        database = Database(settings)
        try:
            async with database.session() as session:
                user = await UserRepository(session).get_by_username(DEMO_USER)
                if user is not None:
                    await vault_for(VaultRepository(session), settings).save_contact(
                        user.id, "demo@example.invalid"
                    )
        finally:
            await database.dispose()

    asyncio.run(go())


class DemoMailer:
    """Swallows every message: a demo never sends e-mail."""

    async def send(
        self, to: str, subject: str, body: str, *, unsubscribe_url: str | None = None
    ) -> None:
        return None


_DEMO_JOBS = (  # (title, company, place, work mode, file of the posting text)
    ("Backend Developer", "Demo Lojistik", "İstanbul", "hybrid", "ilan-yesil.txt"),
    ("Backend Geliştirici", "Demo Fintek", "Ankara", "onsite", "ilan-secenekli.txt"),
    ("Senior Backend Developer", "Demo Bulut", "Uzaktan", "remote", "ilan-sari.txt"),
    ("Frontend Engineer", "Demo Arayüz", "İzmir", "remote", "ilan-kirmizi.txt"),
)


class DemoHttp:
    """The web search of the Jobs page, scripted: the same four postings, every page reachable."""

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Any = None,
        json_body: object | None = None,
        timeout: float,
        read_body: bool = True,
        max_bytes: int = 2_000_000,
    ) -> Any:
        import json

        from app.services.jobs.http import HttpResponse

        if "openai.com" not in url:
            return HttpResponse(200, b"")
        items = [
            {
                "title": title,
                "company": company,
                "url": f"https://jobs.example.com/demo-{n}",
                "snippet": (ROOT / "docs" / "frontend" / "demo" / name).read_text("utf-8"),
                "published": "2026-12-01",
                "place": place,
                "work_mode": mode,
            }
            for n, (title, company, place, mode, name) in enumerate(_DEMO_JOBS, start=1)
        ]
        notes = [{"type": "url_citation", "url": item["url"], "title": "t"} for item in items]
        message = {"type": "output_text", "text": json.dumps(items), "annotations": notes}
        body = {"output": [{"type": "web_search_call"}, {"type": "message", "content": [message]}]}
        return HttpResponse(200, json.dumps(body).encode())

    async def is_public_url(self, url: str) -> bool:
        return url.startswith("https://")


def build_demo_app() -> Any:
    """The real application, with the scripted model and the toy embeddings of the tests."""
    from app.api.dependencies import (
        get_embedding_provider,
        get_http_client,
        get_llm_provider,
        get_mailer,
    )
    from app.core.llm import LLMResult
    from app.main import create_app
    from app.schemas.cv_extraction import CVExtraction
    from app.schemas.interview import FeedbackDraft, QuestionsDraft
    from app.schemas.job_posting_extraction import JobPostingExtraction
    from tests.cv_samples import extraction_answer
    from tests.embedding_fakes import ToyMultilingualEmbedder
    from tests.interview_samples import feedback_answer, questions_answer, reference_points
    from tests.job_samples import posting_answer
    from tests.match_helpers import RoutedLLM, frontend_answer, model_answers, yellow_answer
    from tests.optimization_samples import sample_payload

    def options_answer() -> dict[str, Any]:
        """The Turkish posting: "Python, Java vb." and "... veya ilgili bölümler"."""
        answer = posting_answer(
            title="Backend Geliştirici",
            mandatory=["Python", "Java", "PostgreSQL", "Docker"],
            preferred=["Kubernetes"],
            years=3,
            other=["Computer Engineering veya ilgili bölümlerden mezun"],
        )
        answer["job_posting"]["skill_alternatives"] = [
            {"options": ["Python", "Java"], "open_ended": True}
        ]
        answer["job_posting"]["field_of_study"] = {
            "fields": ["Computer Engineering"],
            "related_accepted": True,
            "required": True,
        }
        return answer

    class DemoLLM(RoutedLLM):
        """Reads every CV as the sample CV and a posting by its words (see the module text)."""

        async def generate_structured(
            self, *, system: str, user: str, schema: Any
        ) -> LLMResult[Any]:
            if schema is QuestionsDraft:  # "more questions", in the language asked for
                answer = questions_answer("en" if "in English" in system else "tr")
                return LLMResult(schema.model_validate(answer), "demo-model", 1, 5, 700, 300)
            if schema is FeedbackDraft:
                answer = feedback_answer(len(reference_points(user)))
                return LLMResult(schema.model_validate(answer), "demo-model", 1, 5, 500, 250)
            if schema is JobPostingExtraction:
                text = user.lower()
                if "react" in text:
                    answer = frontend_answer()
                elif "vb." in text:
                    answer = options_answer()
                elif "7 years" in text or "7 yıl" in text:
                    answer = yellow_answer()
                else:
                    answer = model_answers()[JobPostingExtraction][0]
                return LLMResult(schema.model_validate(answer), "demo-model", 1, 5, 900, 150)
            return await super().generate_structured(system=system, user=user, schema=schema)

    answers = model_answers()
    answers[CVExtraction] = [extraction_answer(sample_payload())]
    llm = DemoLLM(answers)
    embeddings = ToyMultilingualEmbedder()
    app = create_app()
    app.dependency_overrides[get_llm_provider] = lambda: llm
    app.dependency_overrides[get_embedding_provider] = lambda: embeddings
    http = DemoHttp()
    app.dependency_overrides[get_http_client] = lambda: http
    mailer = DemoMailer()
    app.dependency_overrides[get_mailer] = lambda: mailer
    return app


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _arguments(argv)
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="hirelign-demo-", ignore_cleanup_errors=True) as folder:
        _prepare_environment(Path(folder) / "demo.db")
        import uvicorn

        print(  # noqa: T201 - a command-line tool talks to its user
            f"\nHirelign DEMO: http://{arguments.host}:{arguments.port}\n"
            f"  user: {DEMO_USER}   password: {DEMO_PASSWORD}\n"
            "  scripted model: no OpenAI key, no cost. Never use it with real people.\n"
        )
        uvicorn.run(build_demo_app(), host=arguments.host, port=arguments.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""The job search: the query holds no personal data, every source is checked, a dead link is
dropped, a listing the search did not cite is thrown away, and the whole route works (no network).
"""

import asyncio
import json
import sqlite3
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.dependencies import get_http_client
from app.core.config import Settings
from app.core.job_posting import JobPostingParseError
from app.core.jobs import (
    JobHit,
    JobQuery,
    JobSearchNoKeywordsError,
    JobSourceNotConfiguredError,
    JobSourceUnavailableError,
)
from app.services.jobs.cache import SearchCache, search_key
from app.services.jobs.freshness import drop_stale, posted_on
from app.services.jobs.hits import canonical_url, tidy
from app.services.jobs.http import HttpError, HttpResponse
from app.services.jobs.links import LinkChecker
from app.services.jobs.query import build_query, keywords_of
from app.services.jobs.query_builder import (
    is_valid_corporate_job_url,
    scrub_contacts,
    search_plan,
)
from app.services.jobs.web_search import WebSearchSource
from tests.match_helpers import GOOD_JOB_TEXT, MatchApp, cv_json, make_match_app
from tests.optimization_samples import sample_cv

pytestmark = pytest.mark.anyio

SEARCH = "/api/v1/jobs/search"
RECENT = (date.today() - timedelta(days=5)).isoformat()
KEY = "sk-key-for-tests-0001"


class FakeHttp:
    """No network: answers by a part of the address, and remembers what was asked."""

    def __init__(
        self, answers: Mapping[str, HttpResponse | Exception], *, public: bool = True
    ) -> None:
        self.answers = dict(answers)
        self.public = public
        self.requests: list[dict[str, Any]] = []

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        json_body: object | None = None,
        timeout: float,
        read_body: bool = True,
        max_bytes: int = 2_000_000,
    ) -> HttpResponse:
        self.requests.append({"method": method, "url": url, "headers": headers, "body": json_body})
        for part, answer in self.answers.items():
            if part in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        return HttpResponse(status=404, body=b"")

    async def is_public_url(self, url: str) -> bool:
        return self.public and url.startswith("https://") and "localhost" not in url


def ok(data: object) -> HttpResponse:
    return HttpResponse(status=200, body=json.dumps(data).encode())


def job(n: int, snippet: str | None = GOOD_JOB_TEXT) -> dict[str, Any]:
    return {
        "title": f"Backend Developer {n}",
        "company": f"Firma {n}",
        "url": f"https://jobs.example.com/{n}",
        "snippet": snippet,
        "published": RECENT,
    }


def listed(*jobs: dict[str, Any]) -> HttpResponse:
    """The web search found these listings and cited every one of them."""
    return cited_answer(list(jobs), [j["url"] for j in jobs])


def query(**changes: Any) -> JobQuery:
    base = {
        "titles": ("Backend Developer",),
        "skills": ("Python", "FastAPI"),
        "location": None,
        "limit": 3,
    }
    return JobQuery(**(base | changes))


# === the search is made of titles and skills only ====================================


def test_the_query_has_job_titles_and_skills_and_nothing_that_names_a_person() -> None:
    cv = sample_cv()

    built = build_query(cv, location="İstanbul", limit=5)

    words = keywords_of(built)
    assert words[:2] == ["Backend Developer", "Junior Developer"]
    assert {"Python", "FastAPI"} <= set(words) and built.location == "İstanbul"
    private = [cv.contact.full_name, cv.contact.email, cv.contact.phone, "Globex", "Acme"]
    assert not [p for p in private if p and any(p in w for w in words)]


def test_words_that_look_personal_are_left_out() -> None:
    cv = sample_cv(
        skills={"technical_skills": ["ada@example.com", "https://x.dev", "Python"]},
        work_experience=[{"job_title": "0555 123 45 67 89", "company": "X"}],
    )

    built = build_query(cv, location="ada@example.com", limit=3)

    assert keywords_of(built) == ["Python"] and built.location is None


def test_a_cv_with_no_title_and_no_skill_cannot_be_searched() -> None:
    cv = sample_cv(skills={"technical_skills": []}, work_experience=[])

    with pytest.raises(JobSearchNoKeywordsError):
        build_query(cv, location=None, limit=3)


# === tidy ============================================================================


def test_only_https_listings_with_a_title_and_each_once() -> None:
    hits = [
        JobHit(
            title="<b>Dev</b> A",
            url="https://x.com/1?utm_source=a&id=7#top",
            snippet="<p>Hi &amp; bye</p>",
        ),
        JobHit(title="Dev A again", url="https://X.com/1/?id=7&utm_medium=b"),  # the same listing
        JobHit(title="Plain http", url="http://x.com/2"),
        JobHit(title="", url="https://x.com/3"),
        JobHit(title="No address", url=""),
    ]

    kept, dropped = tidy(hits)

    assert [(h.title, h.url, h.snippet) for h in kept] == [
        ("Dev A", "https://x.com/1?id=7", "Hi & bye")
    ]
    assert dropped == 4
    assert canonical_url("https://A.com/p/?utm_x=1&k=2") == "https://a.com/p?k=2"


# === the sources ======================================================================


def cited_answer(
    items: list[dict[str, Any]], cited: list[str], *, fence: bool = False
) -> HttpResponse:
    text = json.dumps(items)
    text = f"```json\n{text}\n```" if fence else text
    notes = [{"type": "url_citation", "url": url, "title": "t"} for url in cited]
    return ok(
        {
            "output": [
                {"type": "web_search_call"},
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": text, "annotations": notes}],
                },
            ]
        }
    )


def found(n: int) -> dict[str, Any]:
    return {
        "title": f"Veri Analisti {n}",
        "company": f"Şirket {n}",
        "url": f"https://careers.example.com/{n}",
        "snippet": "Duties and requirements.",
        "published": RECENT,
    }


async def test_web_search_keeps_only_listings_whose_address_the_search_cited() -> None:
    http = FakeHttp(
        {
            "openai.com": cited_answer(
                [found(1), found(2)],
                ["https://careers.example.com/1?utm_source=openai"],  # only the first was cited
                fence=True,
            )
        }
    )
    source = WebSearchSource(http, SecretStr("k-test"), model="m", timeout=5)

    hits = await source.search(query(location="İzmir"))

    assert [h.title for h in hits] == ["Veri Analisti 1"] and hits[0].source == "web_search"
    asks = [r for r in http.requests if "openai.com" in r["url"]]
    assert len(asks) == 2  # one listing kept, fewer than 3: one fallback search
    main, fallback = (r["body"] for r in asks)
    for sent, body in zip(asks, (main, fallback), strict=True):
        assert sent["headers"] == {"Authorization": "Bearer k-test"}
        assert body["store"] is False
        assert "filters" not in body["tools"][0]  # no domain filter of the API
        assert body["tools"][0]["user_location"] == {
            "type": "approximate",
            "country": "TR",
            "city": "İzmir",
        }
        assert "Backend Developer" in body["input"] and "İzmir" in body["input"]
        assert "site:" not in body["input"]  # plain searches, no operator chains
        assert "Kariyer.net" in body["instructions"] and "Kariyer.net" in body["input"]
    year = date.today().year
    assert f'"Backend Developer" iş ilanı İzmir {year} başvuru' in main["input"]
    assert '"Backend Developer" job opening İzmir apply' in fallback["input"]
    assert "closely related roles" in fallback["instructions"]


async def test_web_search_gives_no_listings_when_the_model_did_not_give_a_list() -> None:
    for text in ("I could not find anything.", '{"a": 1}'):
        http = FakeHttp(
            {
                "openai.com": ok(
                    {
                        "output": [
                            {
                                "type": "message",
                                "content": [
                                    {"type": "output_text", "text": text, "annotations": []}
                                ],
                            }
                        ]
                    }
                )
            }
        )
        assert (
            await WebSearchSource(http, SecretStr("k"), model="m", timeout=5).search(query()) == []
        )


async def test_web_search_errors_are_clean() -> None:
    with pytest.raises(JobSourceNotConfiguredError):
        await WebSearchSource(FakeHttp({}), None, model="m", timeout=5).search(query())
    http = FakeHttp({"openai.com": HttpResponse(status=429, body=b"rate limited sk-secret")})
    with pytest.raises(JobSourceUnavailableError) as caught:
        await WebSearchSource(http, SecretStr("sk-secret"), model="m", timeout=5).search(query())
    assert "sk-secret" not in caught.value.message


# === the links =========================================================================


async def test_link_states_dead_unknown_ok_and_inside_addresses_are_never_touched() -> None:
    http = FakeHttp(
        {
            "/gone": HttpResponse(404, b""),
            "/refuses": HttpResponse(403, b""),
            "/fine": HttpResponse(200, b""),
            "/moved": HttpResponse(301, b""),
            "/slow": HttpError("t"),
        }
    )
    checker = LinkChecker(http)

    states = [
        await checker.check(f"https://a.example.com{p}")
        for p in ("/gone", "/refuses", "/fine", "/moved", "/slow")
    ]
    inside = await checker.check("https://localhost/fine")

    assert states == ["dead", "unknown", "ok", "dead", "unknown"]  # a closed posting is redirected
    assert inside == "dead" and all("localhost" not in r["url"] for r in http.requests)


# === the route ==========================================================================


def job_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, http: FakeHttp, **settings: object
) -> MatchApp:
    wanted: dict[str, object] = {
        "jobs_source": "web_search",
        "openai_api_key": SecretStr(KEY),
        "jobs_search_cache_minutes": 0,  # every test asks the source
        "jobs_linkedin_search": False,  # its own tests: test_jobs_linkedin.py
    }
    match = make_match_app(tmp_path, monkeypatch, None, **(wanted | settings))  # type: ignore[arg-type]
    match.app.dependency_overrides[get_http_client] = lambda: http
    return match


def search(match: MatchApp, **body: Any) -> Any:
    with TestClient(match.app, raise_server_exceptions=False) as client:
        return client.post(SEARCH, json={"cv": cv_json()} | body, headers=match.headers)


def test_the_route_gives_labelled_listings_with_their_links_and_what_was_searched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp(
        {
            "openai.com": listed(job(1), job(2, snippet=None), job(3), job(4)),
            "jobs.example.com/4": HttpResponse(404, b""),  # a posting that is gone
            "jobs.example.com": HttpResponse(200, b""),
        }
    )
    match = job_app(tmp_path, monkeypatch, http)

    response = search(match, location="İstanbul", limit=4)

    body = response.json()
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert body["source"] == "web_search" and body["location"] == "İstanbul"
    assert body["keywords"][:2] == ["Backend Developer", "Junior Developer"]
    listings = body["listings"]
    # 2 has no text: it is still shown, never as "not scored"
    assert sorted(i["url"][-1] for i in listings) == ["1", "2", "3"]
    best = listings[0]
    assert best["compatibility_label"] == "Çok Uyumlu" and best["compatibility_level"] == "high"
    assert best["score_available"] is True and best["manual_extension_required"] is False
    assert best["score"] is None and best["color_code"] is None and best["score_basis"] is None
    assert best["link_status"] == "ok" and best["source"] == "web_search"
    thin = next(i for i in listings if i["url"].endswith("/2"))
    assert thin["compatibility_label"] == "Orta Uyumlu"  # only its title speaks, and softly
    assert all(i["compatibility_label"] for i in listings)
    assert body["dropped"] == 1 and body["unscored"] == 0


def test_no_listing_is_analysed_in_the_web_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.match.analyzer import MatchAnalyzer

    async def never(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the deep pipeline must not run in the web search")

    monkeypatch.setattr(MatchAnalyzer, "analyze_normalized", never)
    monkeypatch.setattr(MatchAnalyzer, "normalize_cv", never)
    http = FakeHttp(
        {"openai.com": listed(job(1), job(2)), "jobs.example.com": HttpResponse(200, b"")}
    )

    response = search(job_app(tmp_path, monkeypatch, http))

    assert response.status_code == 200 and len(response.json()["listings"]) == 2


def test_up_to_fifteen_listings_and_no_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp(
        {
            "openai.com": listed(*(job(n) for n in range(1, 21))),
            "jobs.example.com": HttpResponse(200, b""),
        }
    )
    match = job_app(tmp_path, monkeypatch, http)

    assert len(search(match).json()["listings"]) == 15  # the default is the maximum
    assert search(match, limit=16).status_code == 422
    assert len(search(match, limit=3).json()["listings"]) == 3


def test_kariyer_net_is_labelled_like_any_other_and_keeps_a_place_in_a_full_pool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kariyer = job(9) | {
        "url": "https://www.kariyer.net/is-ilani/firma-yazilim-uzmani-4123456",
        "published": None,
    }
    http = FakeHttp(
        {
            "openai.com": listed(*(job(n) for n in range(1, 21)), kariyer),
            "jobs.example.com": HttpResponse(200, b""),
            "kariyer.net": HttpResponse(403, b"px-captcha"),
        }
    )

    listings = search(job_app(tmp_path, monkeypatch, http)).json()["listings"]

    assert len(listings) == 15
    item = listings[-1]  # its page refuses the check, so it comes last, but it is there
    assert item["url"].endswith("4123456") and item["link_status"] == "unknown"
    assert item["compatibility_label"] and item["snippet"]
    assert item["score_available"] is True and item["manual_extension_required"] is False


def test_only_the_search_words_leave_the_server_never_the_cv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp({"openai.com": listed(job(1)), "jobs.example.com": HttpResponse(200, b"")})
    match = job_app(tmp_path, monkeypatch, http)
    cv = sample_cv()

    search(match)

    sent = json.dumps([r for r in http.requests if "openai.com" in r["url"]], ensure_ascii=False)
    for private in (
        cv.contact.full_name,
        cv.contact.email,
        cv.contact.phone,
        "Globex",
        "Acme",
        cv.summary,
    ):
        assert not private or private not in sent


def test_the_links_are_not_checked_when_the_setting_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp({"openai.com": listed(job(1))})
    match = job_app(tmp_path, monkeypatch, http, jobs_check_links=False)

    body = search(match).json()

    assert body["listings"][0]["link_status"] == "unknown"
    assert {r["method"] for r in http.requests} == {"POST"}  # the searches only, no link check


def test_the_search_is_counted_and_needs_a_signed_in_person(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp({"openai.com": listed(job(1)), "jobs.example.com": HttpResponse(200, b"")})
    match = job_app(tmp_path, monkeypatch, http)

    search(match)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        anonymous = client.post(SEARCH, json={"cv": cv_json()})

    assert anonymous.status_code == 401
    with sqlite3.connect(tmp_path / "app.db") as connection:
        rows = connection.execute("SELECT operation, success FROM usage_logs").fetchall()
    assert rows == [("match_analyze", 1)]


@pytest.mark.parametrize(
    ("answers", "settings", "status", "code"),
    [
        ({"openai.com": HttpError("down")}, {}, 503, "job_source_unavailable"),
        ({}, {"openai_api_key": None}, 500, "job_source_not_configured"),
    ],
)
def test_a_source_that_fails_or_is_not_set_up_says_so_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    answers: dict[str, Any],
    settings: dict[str, Any],
    status: int,
    code: str,
) -> None:
    match = job_app(tmp_path, monkeypatch, FakeHttp(answers), **settings)

    response = search(match)

    assert response.status_code == status and response.json()["code"] == code
    assert KEY not in response.text


def test_a_cv_with_nothing_to_search_with_is_a_422(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = job_app(tmp_path, monkeypatch, FakeHttp({}))
    empty = cv_json(skills={"technical_skills": []}, work_experience=[])

    response = search(match, cv=empty)

    assert response.status_code == 422 and response.json()["code"] == "job_search_no_keywords"


class StepHttp(FakeHttp):
    """Answers the main search and the fallback search apart (the fallback has no skills)."""

    def __init__(
        self,
        main: HttpResponse | Exception,
        fallback: HttpResponse | Exception,
        *,
        pages: Mapping[str, HttpResponse | Exception] | None = None,
    ) -> None:
        super().__init__(pages or {})
        self.steps = {"main": main, "fallback": fallback}

    async def request(self, method: str, url: str, **kwargs: Any) -> HttpResponse:
        if "openai.com" not in url:
            return await super().request(method, url, **kwargs)
        body = kwargs.get("json_body") or {}
        self.requests.append({"method": method, "url": url, "headers": None, "body": body})
        step = "main" if "iş ilanı" in body["input"] else "fallback"
        answer = self.steps[step]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _listing_on(n: int, url: str) -> dict[str, Any]:
    return found(n) | {"url": url}


def _answer(*items: dict[str, Any]) -> HttpResponse:
    return cited_answer(list(items), [item["url"] for item in items])


EMPTY = ok({"output": [{"type": "message", "content": [{"type": "output_text", "text": "[]"}]}]})


async def test_enough_postings_from_the_one_search_need_no_fallback() -> None:
    three = [
        _listing_on(n, f"https://boards.greenhouse.io/firma/jobs/{n}000000") for n in (1, 2, 3)
    ]
    http = StepHttp(_answer(*three), EMPTY)
    source = WebSearchSource(http, SecretStr("k"), model="m", timeout=5)

    hits = await source.search(query(limit=5))

    assert len(hits) == 3
    assert len(http.requests) == 1  # one web search paid for


async def test_too_few_postings_ask_one_fallback_and_both_are_merged() -> None:
    shared = _listing_on(1, "https://boards.greenhouse.io/firma/jobs/1000000")
    http = StepHttp(
        _answer(shared),
        _answer(shared, _listing_on(2, "https://www.firma.com.tr/kariyer/backend-gelistirici")),
    )
    source = WebSearchSource(http, SecretStr("k"), model="m", timeout=5)

    hits = await source.search(query(limit=5))

    assert [h.title for h in hits] == ["Veri Analisti 1", "Veri Analisti 2"]
    assert len(http.requests) == 2  # never a third


async def test_a_failing_fallback_keeps_what_the_first_search_found() -> None:
    one = _answer(_listing_on(4, "https://careers.example.com/jobs/4"))
    down = JobSourceUnavailableError("down")

    kept = WebSearchSource(StepHttp(one, down), SecretStr("k"), model="m", timeout=5)
    assert [h.title for h in await kept.search(query())] == ["Veri Analisti 4"]

    none = WebSearchSource(StepHttp(EMPTY, down), SecretStr("k"), model="m", timeout=5)
    with pytest.raises(JobSourceUnavailableError):
        await none.search(query())


async def test_the_same_search_within_the_minutes_is_answered_from_memory() -> None:
    now = [0.0]
    cache = SearchCache(45 * 60, clock=lambda: now[0])
    three = [_listing_on(n, f"https://careers.example.com/jobs/{n}") for n in (1, 2, 3)]
    http = StepHttp(_answer(*three), EMPTY)
    source = WebSearchSource(http, SecretStr("k"), model="m", timeout=5, cache=cache)

    first = await source.search(query(location="Ankara"))
    again = await source.search(query(location="ankara"))
    asked = len(http.requests)
    now[0] = 46 * 60  # the time to live is over
    await source.search(query(location="Ankara"))

    assert first == again and asked == 1  # the second search asked nobody
    assert len(http.requests) == 2
    assert search_key(query(skills=("python", "fastapi"))) == search_key(
        query(skills=("FastAPI", "Python"))
    )


async def test_an_empty_answer_is_not_remembered() -> None:
    cache = SearchCache(45 * 60)
    http = StepHttp(EMPTY, EMPTY)
    source = WebSearchSource(http, SecretStr("k"), model="m", timeout=5, cache=cache)

    await source.search(query())
    await source.search(query())

    assert len(http.requests) == 4  # main + fallback, twice


async def test_the_link_check_gives_up_on_slow_pages_within_its_budget() -> None:
    class SlowHttp(FakeHttp):
        async def request(self, method: str, url: str, **kwargs: Any) -> HttpResponse:
            self.requests.append({"method": method, "url": url, "headers": kwargs.get("headers")})
            await asyncio.sleep(5.0 if "slow" in url else 0.0)
            return HttpResponse(206, b"<h1>Backend</h1>")

    http = SlowHttp({})
    checker = LinkChecker(http, timeout=3.0, budget=0.2)

    started = asyncio.get_running_loop().time()
    states = await checker.check_all(
        ["https://fast.example.com/jobs/1", "https://slow.example.com/jobs/2"]
    )

    assert asyncio.get_running_loop().time() - started < 0.5
    assert states == ["ok", "unknown"]
    assert http.requests[0]["headers"] == {"Range": "bytes=0-262143"}  # a part of the page


def test_the_link_check_has_the_times_of_the_spec() -> None:
    from app.services.jobs.factory import build_link_checker

    checker = build_link_checker(Settings(_env_file=None), FakeHttp({}))

    assert checker._timeout == 3.0 and checker._budget == 4.0


def test_what_the_person_asks_for_leads_the_search_and_the_cv_adds_hints() -> None:
    cv = sample_cv()

    asked = build_query(cv, location="Bursa", limit=3, focus="veri bilimi")
    plain = build_query(cv, location="Bursa", limit=3)
    private = build_query(cv, location=None, limit=3, focus="ali@example.com")

    assert asked.titles == ("veri bilimi",) and asked.skills == plain.skills
    assert private.titles == plain.titles  # an address in the box is never sent


async def test_a_list_inside_a_sentence_is_still_read() -> None:
    text = "Here are the postings: " + json.dumps([found(1)]) + " Good luck."
    answer = ok(
        {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": text,
                            "annotations": [
                                {"type": "url_citation", "url": found(1)["url"], "title": "t"}
                            ],
                        }
                    ],
                }
            ]
        }
    )
    source = WebSearchSource(FakeHttp({"openai.com": answer}), SecretStr("k"), model="m", timeout=5)

    assert [h.title for h in await source.search(query())] == ["Veri Analisti 1"]


async def test_an_uncited_address_is_kept_only_when_its_page_answers() -> None:
    alive, refuses, gone = found(1), found(2), found(3)
    http = FakeHttp(
        {
            "openai.com": cited_answer([alive, refuses, gone], []),
            "careers.example.com/1": HttpResponse(200, b""),
            "careers.example.com/2": HttpResponse(403, b""),
        }
    )
    source = WebSearchSource(http, SecretStr("k"), model="m", timeout=5)

    hits = await source.search(query())

    assert [h.title for h in hits] == ["Veri Analisti 1"]  # 403 is unknown, 404 is gone


async def test_every_platform_is_shown_and_a_refusing_one_is_kept_only_as_one_posting() -> None:
    def at(n: int, url: str) -> dict[str, Any]:
        return found(n) | {"url": url}

    http = FakeHttp(
        {
            "openai.com": cited_answer(  # none of them was cited
                [
                    at(1, "https://tr.indeed.com/viewjob?jk=a1b2c3d4e5f6"),
                    at(2, "https://www.kariyer.net/is-ilani/firma-yazilim-uzmani-4123456"),
                    at(3, "https://www.kariyer.net/is-ilanlari/is+analisti"),  # a list page
                    at(4, "https://tr.linkedin.com/jobs/view/backend-at-firma-4012345678"),
                    at(5, "https://tr.linkedin.com/jobs/view/backend-at-firma-4012345679"),
                ],
                [],
            ),
            "indeed.com": HttpResponse(403, b""),
            "kariyer.net": HttpResponse(403, b""),
            "jobPosting/4012345678": HttpResponse(200, b"<h1>Backend</h1>"),
            "jobPosting/4012345679": HttpResponse(404, b""),
        }
    )
    source = WebSearchSource(http, SecretStr("k"), model="m", timeout=5)

    hits = await source.search(query(limit=3))

    assert sorted(h.title[-1] for h in hits) == ["1", "2", "4"]


async def test_the_link_check_reads_the_public_page_of_a_linkedin_posting() -> None:
    http = FakeHttp({"jobs-guest": HttpResponse(200, b"No longer accepting applications")})

    state = await LinkChecker(http).check("https://tr.linkedin.com/jobs/view/x-at-y-4012345678")

    assert state == "dead"
    assert http.requests[0]["url"].endswith("/jobs-guest/jobs/api/jobPosting/4012345678")


@pytest.mark.parametrize(
    ("url", "valid"),
    [
        ("https://boards.greenhouse.io/firma/jobs/7654321", True),
        ("https://job-boards.greenhouse.io/firma/jobs/7654321", True),
        ("https://jobs.lever.co/firma/0f1e2d3c-4b5a-6978-8a9b-0c1d2e3f4a5b", True),
        ("https://apply.workable.com/firma/j/ABC123/", True),
        ("https://www.firma.com.tr/kariyer/backend-gelistirici", True),
        ("https://kariyer.firma.com.tr/ilan/12345", True),
        ("https://www.firma.com/careers?gh_jid=4567890", True),
        ("https://www.firma.com.tr/backend-developer-ilani", True),
        ("https://esube.iskur.gov.tr/Istihdam/AcikIsIlanDetay.aspx?uiID=123456", True),
        ("https://tr.linkedin.com/jobs/view/backend-developer-at-firma-4012345678", True),
        ("https://www.kariyer.net/is-ilani/firma-uzman-4123456", True),
        ("https://www.techcareer.net/jobs/backend-developer-12345", True),
        ("https://www.coderspace.io/etkinlikler/veri-bilimi-staj", True),
        ("https://www.youthall.com/tr/firma/talent-programs/veri-stajyeri", True),
        ("https://www.firma.com/", False),  # a home page
        ("https://www.firma.com/careers", False),  # only a careers home page
        ("https://www.firma.com/en/careers", False),
        ("https://www.firma.com/kariyer/acik-pozisyonlar", False),  # a list page
        ("https://www.linkedin.com/jobs/search?keywords=python", False),  # LinkedIn: posts only
        ("https://www.linkedin.com/in/ayse-yilmaz", False),  # a person's profile, never
        ("https://tr.indeed.com/viewjob?jk=a1b2c3d4", True),
        ("https://www.kariyer.net/is-ilanlari/is+analisti", False),  # list pages
        ("https://www.kariyer.net/is-ilanlari/istanbul+asya-is+analisti", False),
        ("https://tr.indeed.com/jobs?q=analist&l=istanbul", False),
        ("https://www.glassdoor.com/Job/istanbul-analyst-jobs-SRCH_IL.0,8_IC123456.htm", False),
        ("https://www.kariyer.net/is-ilani/executive-search-uzmani-4123456", True),
        ("https://tr.jooble.org/desc/123456789", True),
        ("https://tr.talent.com/view?id=123456", True),
        ("https://neuvoo.com.tr/view/?id=123456", True),
        ("https://www.ziprecruiter.com/c/firma/Job/Backend/-in-Istanbul?jid=123456", True),
        ("http://careers.firma.com/jobs/backend", False),  # not https
    ],
)
def test_only_deep_links_from_employers_are_valid(url: str, valid: bool) -> None:
    assert is_valid_corporate_job_url(url) is valid


def test_contact_details_of_recruiters_are_taken_out() -> None:
    text = (
        "Python ve SQL bilen. Başvuru: ayse.yilmaz@firma.com.tr ya da 0532 123 45 67, "
        "+90 (212) 555 12 34. Maaş 30.000 - 45.000 TL, 2020-2024 deneyim. "
        "İletişim: Ayşe Yılmaz. İK Uzmanı - Mehmet Kaya. Recruiter: John Smith. "
        "Contact: our team. Ankara Ofisi"
    )

    clean = scrub_contacts(text) or ""

    assert "@" not in clean and "532" not in clean and "555 12 34" not in clean
    assert "Ayşe" not in clean and "Mehmet" not in clean and "John" not in clean
    assert "30.000 - 45.000" in clean and "2020-2024" in clean and "Python ve SQL" in clean
    assert "Contact: our team" in clean and "Ankara Ofisi" in clean


def test_the_queries_are_natural_and_the_fallback_is_in_english() -> None:
    q = query(titles=("Backend Developer", "Python Developer"), location="İstanbul")
    today = date(2026, 12, 15)

    assert search_plan(q, today=today) == ['"Backend Developer" iş ilanı İstanbul 2026 başvuru']
    assert search_plan(q, "fallback", today=today) == [
        '"Python Developer" job opening İstanbul apply'
    ]
    staj = query(titles=("Veri Analisti",), skills=("Power BI", "Excel"), level="intern")
    assert search_plan(staj, today=today) == ['"Veri Analisti stajyer" iş ilanı 2026 başvuru']
    assert search_plan(staj, "fallback", today=today) == [
        '"Veri Analisti intern" job opening apply'
    ]
    assert search_plan(query(titles=(), location=None), today=today)[0].startswith('"Python"')


async def test_a_place_outside_turkey_is_not_sent_as_a_turkish_city() -> None:
    http = StepHttp(EMPTY, EMPTY)
    source = WebSearchSource(http, SecretStr("k"), model="m", timeout=5)

    await source.search(query(location="Berlin"))

    assert all("user_location" not in r["body"]["tools"][0] for r in http.requests)


async def test_a_page_that_says_the_posting_is_closed_is_dead() -> None:
    http = FakeHttp(
        {
            "/en": HttpResponse(200, b"<h1>Sorry, this job is no longer available.</h1>"),
            "/tr": HttpResponse(200, "<p>Bu İlan yayından kaldırılmıştır</p>".encode()),
            "/open": HttpResponse(200, b"<h1>Backend Developer</h1><p>Apply now</p>"),
        }
    )
    checker = LinkChecker(http)

    states = [await checker.check(f"https://a.example.com{p}") for p in ("/en", "/tr", "/open")]

    assert states == ["dead", "dead", "ok"]


def test_old_postings_are_dropped_and_a_board_listing_needs_a_date() -> None:
    today = date(2026, 12, 15)

    def hit(url: str, published: str | None) -> JobHit:
        return JobHit(title="t", url=url, published=published, source="s")

    hits = [
        hit("https://firma.example.com/1", "2026-12-01"),
        hit("https://firma.example.com/2", "2026-09-01"),  # older than 30 days
        hit("https://firma.example.com/3", None),  # its page is checked: kept
        hit("https://firma.example.com/4", "2027-03-01"),  # a date in the future: not believed
        hit("https://firma.example.com/6", "10.12.2026"),
    ]

    kept = drop_stale(hits, 30, today)

    assert [h.url[-1] for h in kept] == ["1", "3", "6"]
    assert posted_on("2026-12") == date(2026, 12, 1) and posted_on("yesterday") is None


async def test_the_scored_path_leaves_out_what_cannot_be_scored_not_the_whole_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.scoring.errors import NoScorableRequirementsError
    from app.schemas.jobs import JobSearchRequest
    from app.services.jobs.searcher import JobSearchService

    class Source:
        name = "stub"

        async def search(self, q: JobQuery) -> list[JobHit]:
            return [
                JobHit(
                    title=f"Backend {n}",
                    url=f"https://careers.example.com/jobs/{n}",
                    snippet=GOOD_JOB_TEXT,
                    source="stub",
                )
                for n in (1, 2)
            ] + [
                JobHit(
                    title="Kariyer",
                    url="https://www.kariyer.net/is-ilani/firma-uzman-4123456",
                    snippet=GOOD_JOB_TEXT,
                    source="stub",
                )
            ]

    class Analyzer:
        calls = 0
        texts: list[str] = []

        async def normalize_cv(self, cv: Any) -> str:
            return "cv"

        async def analyze_normalized(self, normalized: Any, text: str, **_: Any) -> Any:
            Analyzer.calls += 1
            Analyzer.texts.append(text)
            raise NoScorableRequirementsError("nothing to score")

    service = JobSearchService(Source(), Analyzer(), None, min_snippet_chars=50)  # type: ignore[arg-type]
    request = JobSearchRequest.model_validate({"cv": cv_json(), "limit": 5})

    result = await service.search_scored(request)

    assert result.listings == [] and result.unscored == 3
    assert Analyzer.calls == 3  # Kariyer.net is scored like any other


async def test_the_search_is_required_and_the_pages_it_read_count_as_cited() -> None:
    seen = found(1)
    answer = ok(
        {
            "output": [
                {
                    "type": "web_search_call",
                    "action": {"type": "search", "sources": [{"type": "url", "url": seen["url"]}]},
                },
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps([seen, found(2)])}],
                },
            ]
        }
    )
    http = FakeHttp({"openai.com": answer, "careers.example.com/2": HttpResponse(403, b"")})
    source = WebSearchSource(http, SecretStr("k"), model="m", timeout=5)

    hits = await source.search(query())

    body = http.requests[0]["body"]
    assert body["tool_choice"] == "required"
    assert body["include"] == ["web_search_call.action.sources"]
    assert [h.title for h in hits] == ["Veri Analisti 1"]  # read by the search; 2 was not
    assert not any("careers.example.com/1" in r["url"] for r in http.requests)


async def test_the_cv_is_normalized_once_for_the_whole_scored_search() -> None:
    from app.schemas.jobs import JobSearchRequest
    from app.services.jobs.searcher import JobSearchService

    class Source:
        name = "stub"

        async def search(self, q: JobQuery) -> list[JobHit]:
            return [
                JobHit(
                    title=f"Backend {n}",
                    url=f"https://careers.example.com/jobs/{n}",
                    snippet=GOOD_JOB_TEXT,
                    source="stub",
                )
                for n in range(1, 6)
            ]

    class Analyzer:
        normalized = 0
        scored: list[object] = []

        async def normalize_cv(self, cv: Any) -> str:
            await asyncio.sleep(0.01)
            Analyzer.normalized += 1
            return "the normalized cv"

        async def analyze_normalized(self, normalized: Any, text: str, **_: Any) -> Any:
            Analyzer.scored.append(normalized)
            raise JobPostingParseError("not needed here")

    service = JobSearchService(Source(), Analyzer(), None, min_snippet_chars=50)  # type: ignore[arg-type]
    request = JobSearchRequest.model_validate({"cv": cv_json(), "limit": 5})

    await service.search_scored(request)

    assert Analyzer.normalized == 1
    assert Analyzer.scored and set(Analyzer.scored) == {"the normalized cv"}


def test_the_date_filter_reaches_back_two_or_three_months() -> None:
    from pydantic import ValidationError

    from app.schemas.jobs import JobSearchRequest

    for days in (60, 90):
        request = JobSearchRequest.model_validate({"cv": cv_json(), "posted_within_days": days})
        assert request.posted_within_days == days
    with pytest.raises(ValidationError):
        JobSearchRequest.model_validate({"cv": cv_json(), "posted_within_days": 120})
    old = JobHit(
        title="t", url="https://firma.example.com/jobs/1", published="2026-09-25", source="s"
    )
    assert drop_stale([old], 90, date(2026, 12, 15)) == [old]
    assert drop_stale([old], 30, date(2026, 12, 15)) == []


# === the quick label: no number, no model, never "not scored" =========================


def _terms(**changes: Any) -> Any:
    from app.schemas.cv import CV
    from app.services.jobs.precheck import cv_terms

    return cv_terms(CV.model_validate(cv_json(**changes)))


def _hit(title: str, snippet: str | None) -> JobHit:
    return JobHit(title=title, url="https://careers.example.com/jobs/1", snippet=snippet)


def test_the_label_has_three_steps_from_the_title_and_the_skills() -> None:
    from app.services.jobs.precheck import precheck

    terms = _terms()
    strong = precheck(
        terms,
        _hit("Backend Developer", "We need Python, FastAPI, PostgreSQL and Docker. " * 2),
    )
    middle = precheck(
        terms, _hit("Data Analyst", "You know Python, PostgreSQL and Docker daily. " * 2)
    )
    weak = precheck(terms, _hit("Nurse", "Care for patients on the ward and keep records. " * 2))

    assert (strong.level, strong.label) == ("high", "Çok Uyumlu")
    assert (middle.level, middle.label) == ("medium", "Orta Uyumlu")
    assert (weak.level, weak.label) == ("low", "Az Uyumlu")
    assert strong.rank > middle.rank > weak.rank


def test_a_skill_is_a_whole_word_and_turkish_letters_fold() -> None:
    from app.services.jobs.precheck import _has, fold

    assert _has("we use javascript", "java") is False
    assert _has("we use c++ and c#", "c++") and _has("we use c++ and c#", "c#")
    assert fold("İSTANBUL ışık") == "istanbul isik"


def test_when_nothing_can_be_compared_the_label_is_the_default_low_interest() -> None:
    from app.services.jobs.precheck import FALLBACK, CvTerms, precheck

    nothing = precheck(CvTerms((), ()), _hit("Backend Developer", "Python " * 20))
    silent = precheck(_terms(), _hit("Nurse", None))  # no text, and a title that says nothing

    assert nothing == silent == FALLBACK
    assert FALLBACK.label == "Düşük İlgi" and FALLBACK.level == "low"


def test_the_label_never_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import jobs
    from app.services.jobs import precheck as module

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("a bug")

    monkeypatch.setattr(module, "_precheck", broken)

    assert module.precheck(_terms(), _hit("Backend", "Python " * 20)) == module.FALLBACK
    assert jobs is not None


def test_an_undated_linkedin_posting_is_shown_marked_and_after_the_checked_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dropping them emptied the search: LinkedIn often refuses, and rarely shows a date."""
    linkedin = job(9) | {
        "url": "https://tr.linkedin.com/jobs/view/veri-analisti-at-firma-4012345678",
        "published": None,
    }
    http = FakeHttp(
        {
            "openai.com": listed(linkedin, job(1)),
            "jobs.example.com": HttpResponse(200, b""),
            "linkedin.com": HttpResponse(429, b""),
        }
    )
    listings = search(job_app(tmp_path, monkeypatch, http)).json()["listings"]
    assert [item["link_status"] for item in listings] == ["ok", "unknown"]
    assert "linkedin.com" in listings[1]["url"]

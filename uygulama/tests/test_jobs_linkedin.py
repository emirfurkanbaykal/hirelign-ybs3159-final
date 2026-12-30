"""LinkedIn's public search as a source, and the at-least-five rule (no network)."""

from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr

from app.core.jobs import JobHit, JobSourceNotConfiguredError, JobSourceUnavailableError
from app.services.jobs.cache import SearchCache
from app.services.jobs.combined import CombinedSource
from app.services.jobs.hits import tidy
from app.services.jobs.http import HttpError, HttpResponse
from app.services.jobs.linkedin import LinkedInSource, parse_page, posting_text
from app.services.jobs.web_search import WebSearchSource
from tests.test_jobs import EMPTY, KEY, RECENT, FakeHttp, job, job_app, listed, query, search

pytestmark = pytest.mark.anyio

OLD = (date.today() - timedelta(days=60)).isoformat()
TEXT = "Python ve FastAPI bilen backend gelistirici ariyoruz. " * 3


def card(n: int, place: str = "Istanbul, Türkiye", published: str = RECENT) -> str:
    link = f"https://tr.linkedin.com/jobs/view/backend-at-firma-{4000000000 + n}?position=1&amp;x=2"
    return f"""<li><div class="base-card"><a class="base-card__full-link" href="{link}"></a>
      <h3 class="base-search-card__title"> Backend &amp; API {n} </h3>
      <h4 class="base-search-card__subtitle"><a href="https://tr.linkedin.com/company/f">Firma</a>
      </h4><span class="job-search-card__location"> {place} </span>
      <time class="job-search-card__listdate" datetime="{published}">1 week ago</time></div></li>"""


def page(*cards: str) -> HttpResponse:
    return HttpResponse(200, "".join(cards).encode())


def posting(text: str = TEXT) -> HttpResponse:
    body = f'<div class="show-more-less-html__markup x"><p>{text}</p></div>'
    return HttpResponse(200, body.encode())


def source(http: FakeHttp) -> LinkedInSource:
    return LinkedInSource(http, timeout=5, pause=0)


async def test_a_page_of_postings_is_read_with_the_text_of_each() -> None:
    http = FakeHttp({"seeMoreJobPostings": page(card(1), card(2)), "jobPosting/": posting()})

    hits = await source(http).search(query(location="İstanbul", level="junior", work_mode="hybrid"))

    first = hits[0]
    assert len(hits) == 2 and first.title == "Backend & API 1" and first.company == "Firma"
    assert first.url == "https://tr.linkedin.com/jobs/view/backend-at-firma-4000000001"
    assert first.place == "Istanbul, Türkiye" and first.published == RECENT
    assert first.source == "linkedin" and "FastAPI" in (first.snippet or "")
    sent = parse_qs(urlsplit(http.requests[0]["url"]).query)
    assert sent["keywords"] == ["Backend Developer"] and sent["location"] == ["İstanbul, Türkiye"]
    assert sent["f_E"] == ["2,3"] and sent["f_WT"] == ["3"] and sent["f_TPR"] == ["r2592000"]


async def test_postings_from_elsewhere_are_left_out() -> None:
    http = FakeHttp(
        {"seeMoreJobPostings": page(card(1, "Dallas, TX"), card(2)), "jobPosting/": posting()}
    )

    assert [h.title[-1] for h in await source(http).search(query(location="İstanbul"))] == ["2"]
    assert [h.title[-1] for h in await source(http).search(query(location=None))] == ["2"]


async def test_a_refusal_stops_the_requests_and_keeps_what_was_found() -> None:
    many = page(*(card(n) for n in range(1, 11)))
    http = FakeHttp({"seeMoreJobPostings": many, "jobPosting/": HttpResponse(429, b"")})

    hits = await source(http).search(query())

    assert len(hits) == 10 and all(h.snippet is None for h in hits)
    assert len(http.requests) == 1 + 1  # the search, and the one that was refused
    for answer in (HttpResponse(999, b""), HttpError("t")):
        assert await source(FakeHttp({"seeMoreJobPostings": answer})).search(query()) == []


async def test_the_same_search_is_answered_from_memory() -> None:
    http = FakeHttp({"seeMoreJobPostings": page(card(1)), "jobPosting/": posting()})
    linkedin = LinkedInSource(http, timeout=5, pause=0, cache=SearchCache(60))

    assert await linkedin.search(query()) == await linkedin.search(query())
    assert len(http.requests) == 2


async def test_a_closed_posting_is_left_out() -> None:
    http = FakeHttp(
        {
            "seeMoreJobPostings": page(card(1), card(2), card(3)),
            "jobPosting/4000000001": HttpResponse(200, b"No longer accepting applications"),
            "jobPosting/4000000002": HttpResponse(404, b""),
            "jobPosting/": posting(),
        }
    )

    assert [h.title[-1] for h in await source(http).search(query())] == ["3"]


def test_a_long_text_starts_at_its_requirements_and_broken_cards_are_skipped() -> None:
    long = posting("Biz kimiz? " * 200 + "Aranan nitelikler: SQL").body.decode()

    assert posting_text(long) == "Aranan nitelikler: SQL"
    assert posting_text("<p>nothing</p>") is None
    assert parse_page("<li>no link</li>") == []


def test_the_same_linkedin_posting_on_two_hosts_is_one_listing() -> None:
    hits = [
        JobHit(title="A", url="https://tr.linkedin.com/jobs/view/a-at-b-4000000001"),
        JobHit(title="A", url="https://www.linkedin.com/jobs/view/4000000001"),
    ]

    assert len(tidy(hits)[0]) == 1


async def test_a_failing_web_search_is_said_unless_linkedin_found_something() -> None:
    def both(http: FakeHttp, key: str | None = "k") -> CombinedSource:
        secret = SecretStr(key) if key else None
        return CombinedSource(WebSearchSource(http, secret, model="m", timeout=5), source(http))

    down = {"openai.com": HttpError("t")}
    with pytest.raises(JobSourceUnavailableError):
        await both(FakeHttp(down)).search(query())
    linkedin = {"seeMoreJobPostings": page(card(1)), "jobPosting/": posting()}
    assert len(await both(FakeHttp(down | linkedin)).search(query())) == 1
    with pytest.raises(JobSourceNotConfiguredError):  # never hidden: a fault of the installation
        await both(FakeHttp(linkedin), None).search(query())


def test_fewer_than_five_are_filled_from_older_postings_without_a_paid_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(LinkedInSource.__init__, "__kwdefaults__", {"cache": None, "pause": 0})
    http = FakeHttp(
        {
            "openai.com": EMPTY,
            "f_TPR=r2592000&start=0": page(card(1), card(2)),
            "f_TPR=r2592000&start=10": page(card(3)),
            "f_TPR=r7776000": page(card(1), card(4, published=OLD), card(5, published=OLD)),
            "jobPosting/": posting(),
        }
    )
    match = job_app(tmp_path, monkeypatch, http, jobs_linkedin_search=True)

    listings = search(match, location="İstanbul").json()["listings"]

    assert sorted(i["title"][-1] for i in listings) == ["1", "2", "3", "4", "5"]
    assert all(i["link_status"] == "ok" and i["compatibility_label"] for i in listings)
    assert sum("openai.com" in r["url"] for r in http.requests) == 2  # main and its fallback


def test_five_listings_are_not_widened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    http = FakeHttp(
        {
            "openai.com": listed(*(job(n) for n in range(1, 6))),
            "jobs.example.com": HttpResponse(200, b""),
        }
    )
    match = job_app(tmp_path, monkeypatch, http, jobs_linkedin_search=True)

    assert KEY and len(search(match).json()["listings"]) == 5
    assert sum("seeMoreJobPostings" in r["url"] for r in http.requests) == 1

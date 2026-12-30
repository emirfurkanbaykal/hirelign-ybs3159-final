"""Where postings may come from, how they are searched for, and which addresses are accepted.

* **Every site** may be shown and asked: LinkedIn, Kariyer.net, Indeed and the other job platforms,
  employers' careers pages, applicant-tracking boards, public portals and any other posting page.
  LinkedIn's public search is also asked directly (``linkedin.py``). A site that refuses a robot
  (Kariyer.net and Indeed answer with a CAPTCHA) is not worked around: its postings come from the
  web search and carry "link not checked".
* **Only a deep link is given**: company, position, place, requirements, score and the address of
  the posting. The posting text is never stored (it lives in the request).
* **No contact details of recruiters**: e-mail addresses, phone numbers and the name after
  "İletişim:", "İK Uzmanı:", "Contact:" and the like are taken out (``scrub_contacts``), and the
  model is told never to copy them.

**Searches** (``search_plan``) are plain, natural queries: ``"<position>" iş ilanı <city> <year>
başvuru`` first, and only when it gives fewer than ``FALLBACK_BELOW`` postings ``"<position>" job
opening <city> apply``. One query per request: the model runs one search per request, so each query
gets its own. Only job titles, a few skills and a place reach the search: nothing that identifies
the person (``query.py``).
"""

import re
from datetime import date
from urllib.parse import parse_qsl, urlsplit

from app.core.jobs import JobQuery
from app.services.jobs.boards import looks_like_posting, on_board

APPROVED_ATS_DOMAINS: tuple[str, ...] = (
    "greenhouse.io",
    "lever.co",
    "workable.com",
    "ashbyhq.com",
    "smartrecruiters.com",
)
# Open job portals of public bodies: their postings are published for everyone.
APPROVED_PUBLIC_PORTALS: tuple[str, ...] = (
    "iskur.gov.tr",
    "kariyerkapisi.cbiko.gov.tr",
    "tubitak.gov.tr",
)
KARIYER_NET = "kariyer.net"
FALLBACK_BELOW = 3  # fewer postings than this from the first query: one fallback query
# One part of an address that is only a list of postings (a careers home page), not one posting.
_LIST_PAGES = frozenset(
    {
        "careers",
        "career",
        "kariyer",
        "jobs",
        "job",
        "ilanlar",
        "is-ilanlari",
        "acik-pozisyonlar",
        "pozisyonlar",
        "openings",
        "open-positions",
        "positions",
        "search",
        "arama",
    }
)
_ID_PARAM = re.compile(r"(job|id|jid|req|posting)", re.IGNORECASE)
_LINKEDIN_POSTING = re.compile(r"^/jobs/view/(?:[^/]*-)?(\d{6,})/?$")

SEARCH_SYSTEM_PROMPT = (
    "You find CURRENT, OPEN job postings with a web search. Use the search tool with the query you "
    "are given. Reply with ONLY a JSON list (no other text) of at most {limit} objects with the "
    "keys title, company, url, snippet, published, deadline, place, work_mode.\n"
    "Where postings may come from:\n"
    "- Any site with real postings. Good sources: Kariyer.net, LinkedIn job postings, Indeed, the "
    "employer's own careers pages, open applicant-tracking boards "
    "(Greenhouse, Lever, Workable, Ashby, SmartRecruiters), "
    "Techcareer, Coderspace, Youthall, and the job portals of public bodies (İŞKUR, TÜBİTAK, "
    "Kariyer Kapısı).\n"
    "- url is a DEEP LINK to one posting page, exactly as it appears in the search results: "
    "never a home page, never a list or search page, never invented.\n"
    "What to write:\n"
    "- snippet: the requirements of the posting in your own words, listing EVERY concrete "
    "technical skill, tool, language, degree and experience it asks for (at least 4-5 items when "
    "the posting lists them), in 3-6 sentences. Do not copy the posting's text.\n"
    "- NEVER include the name, e-mail address or phone number of a person (recruiter, HR, "
    "hiring manager) in any field.\n"
    "- published is the date on the posting (YYYY-MM-DD) or null; deadline is the last day to "
    "apply (YYYY-MM-DD) or null; company is null when unknown; "
    "place is the city or country of the job, or null; work_mode is remote, hybrid or onsite as "
    "the posting says, or null.\n"
    "- Only postings from the last {days} days that are still open. When the date is not "
    "visible, keep the posting with published null: it is checked later.\n"
    "- The skills are hints, NOT requirements: a posting for the same kind of role is a good "
    "answer even if it asks for different tools. {broaden}If you find none, reply with []."
)
BROADEN = "Also accept closely related roles, and junior, trainee or internship positions. "


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _within(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def is_kariyer_net(url: str) -> bool:
    """True for an address on Kariyer.net (it keeps a few places in the results)."""
    return _within(_host(url), (KARIYER_NET,))


def linkedin_posting_id(url: str) -> str | None:
    """The number of a LinkedIn posting, or None for any other address."""
    parts = urlsplit(url)
    if not _within((parts.hostname or "").lower(), ("linkedin.com",)):
        return None
    found = _LINKEDIN_POSTING.match(parts.path)
    return found.group(1) if found else None


def linkedin_public_page(url: str) -> str | None:
    """The page of a LinkedIn posting that needs no account (its ordinary page often refuses)."""
    number = linkedin_posting_id(url)
    return f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{number}" if number else None


def is_ats(url: str) -> bool:
    """True for an address on an approved open applicant-tracking board."""
    return _within(_host(url), APPROVED_ATS_DOMAINS)


def is_public_portal(url: str) -> bool:
    """True for an address on the open job portal of a public body (İŞKUR, TÜBİTAK, ...)."""
    return _within(_host(url), APPROVED_PUBLIC_PORTALS)


def is_valid_corporate_job_url(url: str) -> bool:
    """Is this a deep link the person may be given?

    1. Not https: no.
    2. LinkedIn: only a posting page (``/jobs/view/<number>``).
    3. Another job platform (``boards.py``): only an address with a posting number.
    4. Anything else: not a home page (at least one part in the path, or a posting number in the
       query), and not only a careers home page or list (``/careers``, ``/kariyer``,
       ``/jobs/search``) without a posting number.
    """
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname:
        return False
    host = parts.hostname.lower()
    if _within(host, ("linkedin.com",)):
        return linkedin_posting_id(url.strip()) is not None
    if on_board(url):
        return looks_like_posting(url)
    if _has_posting_id(parts.query):
        return True
    segments = [segment for segment in parts.path.lower().split("/") if segment]
    if not segments:
        return False  # a home page
    return not all(_list_part(segment) for segment in segments)


def _list_part(segment: str) -> bool:
    """A part that only names a list page or a language (``careers``, ``kariyer``, ``tr``)."""
    return segment in _LIST_PAGES or (len(segment) == 2 and segment.isalpha())


def _has_posting_id(query: str) -> bool:
    return any(
        _ID_PARAM.search(key) and any(c.isdigit() for c in value) for key, value in parse_qsl(query)
    )


_LEVEL_WORDS = {
    "intern": ("stajyer", "intern"),
    "new_grad": ("yeni mezun", "graduate"),
    "junior": ("junior", "junior"),
    "senior": ("kıdemli", "senior"),
}


def search_plan(query: JobQuery, step: str = "main", *, today: date | None = None) -> list[str]:
    """The natural query of a request (one per request: the model runs one search each time).

    ``main``: ``"<position>" iş ilanı <city> <year> başvuru``. ``fallback``: ``"<position>" job
    opening <city> apply``, with the second title when there is one. The level the person chose is
    part of the position ("stajyer" / "intern"); the CV's skills never are.
    """
    roles = [title for title in query.titles if title] or list(query.skills[:1])
    role = roles[0] if roles else "job"
    city = f" {query.location}" if query.location else ""
    year = (today or date.today()).year
    tr, en = _LEVEL_WORDS.get(query.level, ("", ""))
    if step == "main":
        position = f"{role} {tr}".strip()
        return [f'"{position}" iş ilanı{city} {year} başvuru']
    second = roles[1] if len(roles) > 1 else role
    position = f"{second} {en}".strip()
    return [f'"{position}" job opening{city} apply']


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(
    r"(?:(?:\+|00)\d{1,3}[\s.-]?)?\(?0?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}(?!\d)"
)
_UPPER = "A-ZÇĞİÖŞÜ"
_LOWER = "a-zçğıöşü"
# A person's name after a contact word: "İletişim: Ayşe Yılmaz", "İK Uzmanı - Mehmet Kaya".
_NAMED = re.compile(
    r"((?i:iletişim|i̇letişim|irtibat|ik uzmanı|i̇k uzmanı|insan kaynakları uzmanı|işe alım uzmanı"
    r"|contact|recruiter|hiring manager|hr contact|talent partner)"
    r"\s*(?i:kişisi|person)?\s*[:\-–]\s*)"
    rf"[{_UPPER}][{_LOWER}]+(?:\s+[{_UPPER}][{_LOWER}]+){{1,2}}"
)
REMOVED = "[…]"


def scrub_contacts(text: str | None) -> str | None:
    """The text without a recruiter's contact details: e-mail, phone, and a name after a contact
    word. The name rule is narrow on purpose (a name alone cannot be told from a word); the model is
    also told never to copy one."""
    if not text:
        return text
    text = _NAMED.sub(lambda found: found.group(1) + REMOVED, text)
    return _PHONE.sub(REMOVED, _EMAIL.sub(REMOVED, text))

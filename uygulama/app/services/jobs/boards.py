"""Job platforms, and how the address of one posting on them looks.

Many of them answer a robot with 403, 429 or a CAPTCHA, so the link check cannot always say "ok".
A listing on one of them is kept only when its address is **one posting** (it carries a posting
number), never a list or search page; when its page refuses, it is marked "link not checked".
"""

import re
from urllib.parse import urlsplit

BOARDS = (
    "linkedin.com",
    "kariyer.net",
    "indeed.com",
    "myworkdayjobs.com",
    "greenhouse.io",
    "lever.co",
    "smartrecruiters.com",
    "secretcv.com",
    "yenibiris.com",
    "eleman.net",
    "glassdoor.com",
    "glassdoor.com.tr",
    "ziprecruiter.com",
    "jooble.org",
    "talent.com",
    "neuvoo.com",
    "neuvoo.com.tr",
)
_POSTING_ID = re.compile(
    r"\d{4,}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}|jk=[0-9a-f]{8,}", re.IGNORECASE
)
_SEARCH_PAGE = re.compile(
    r"/(search|arama|ara|results|jobs-search|is-ilanlari)(/|$)|[/_-]SRCH[/_-]", re.IGNORECASE
)


def on_board(url: str) -> bool:
    """True when the address is on a known job board (the host or a part of it)."""
    host = (urlsplit(url).hostname or "").lower()
    return any(host == board or host.endswith("." + board) for board in BOARDS)


def looks_like_posting(url: str) -> bool:
    """A known board, and an address of one posting: a posting number, not a search page."""
    if not on_board(url):
        return False
    parts = urlsplit(url)
    where = parts.path + ("?" + parts.query if parts.query else "")
    return bool(_POSTING_ID.search(where)) and not _SEARCH_PAGE.search(parts.path)

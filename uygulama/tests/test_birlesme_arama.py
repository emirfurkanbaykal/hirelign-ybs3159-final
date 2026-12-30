"""Birleşme: ekibin yeni araması ile bizim bozuk adres korumamız (K3-21) birlikte. Kurgusal veri."""

import json

import pytest
from pydantic import SecretStr

from app.services.jobs.web_search import WebSearchSource
from tests.test_jobs import FakeHttp, found, ok, query

pytestmark = pytest.mark.anyio

BROKEN = "https://[::1/is-ilani/1"


async def test_a_broken_address_never_stops_the_search() -> None:
    good = found(1)
    answer = ok(
        {
            "output": [
                {
                    "type": "web_search_call",
                    "action": {"sources": [{"url": BROKEN}, {"url": good["url"]}]},
                },
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps([found(2) | {"url": BROKEN}, good]),
                            "annotations": [{"type": "url_citation", "url": BROKEN}],
                        }
                    ],
                },
            ]
        }
    )
    source = WebSearchSource(
        FakeHttp({"openai.com": answer}), SecretStr("k"), model="m", timeout=5
    )

    hits = await source.search(query())

    assert [hit.title for hit in hits] == ["Veri Analisti 1"]

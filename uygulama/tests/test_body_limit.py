"""The limit on the size of a request body: in front of the application, before it reads."""

import asyncio
from typing import Any

import pytest
from fastapi import FastAPI, Request

from app.core.body_limit import BodyLimitMiddleware
from app.core.errors import register_exception_handlers
from app.core.request_id import RequestIdMiddleware
from tests.asgi_harness import Reply, post, split
from tests.match_helpers import ANALYZE, make_match_app

LIMIT = 1000


def tiny_app(limit: int = LIMIT) -> FastAPI:
    app = FastAPI()
    app.add_middleware(BodyLimitMiddleware, max_bytes=limit, exempt_paths={"/exempt"})
    app.add_middleware(RequestIdMiddleware)
    register_exception_handlers(app)

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    @app.post("/exempt")
    async def exempt(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    @app.post("/ignores-the-body")
    async def ignores() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/get")
    async def get() -> dict[str, bool]:
        return {"ok": True}

    return app


def send(app: Any, path: str, body: bytes, *, piece: int = 0, **options: Any) -> Reply:
    chunks = split(body, piece) if piece else [body]
    return asyncio.run(
        post(
            app,
            path,
            headers={"content-type": "application/octet-stream"},
            chunks=chunks,
            **options,
        )
    )


# === a body that says it is too big is not read =====================================


def test_a_body_that_declares_more_than_the_limit_is_a_413_and_not_one_piece_is_read() -> None:
    reply = send(tiny_app(), "/echo", b"x" * (LIMIT + 1), piece=100)

    assert reply.status == 413 and reply.receives == 0
    assert reply.json["code"] == "payload_too_large"
    assert set(reply.json) == {"error", "code", "request_id"}
    assert reply.headers["x-request-id"] == reply.json["request_id"]


def test_a_body_of_exactly_the_limit_is_let_through_and_one_byte_more_is_not() -> None:
    app = tiny_app()

    exact = send(app, "/echo", b"x" * LIMIT)
    over = send(app, "/echo", b"x" * (LIMIT + 1))

    assert exact.status == 200 and exact.json == {"size": LIMIT}
    assert over.status == 413


def test_a_small_body_and_an_empty_one_are_let_through() -> None:
    app = tiny_app()

    assert send(app, "/echo", b"hello").json == {"size": 5}
    assert send(app, "/echo", b"").json == {"size": 0}


# === a body that does not say its size, or lies, is cut off =========================


def test_a_chunked_body_over_the_limit_is_cut_off_as_it_passes_it() -> None:
    reply = send(tiny_app(), "/echo", b"x" * 1_000_000, piece=500, declare_length=False)

    assert reply.status == 413 and reply.json["code"] == "payload_too_large"
    assert reply.receives <= 4  # the third piece took it over 1,000: the other 1,997 were not read


def test_a_chunked_body_within_the_limit_is_let_through_whole() -> None:
    reply = send(tiny_app(), "/echo", b"x" * 900, piece=100, declare_length=False)

    assert reply.status == 200 and reply.json == {"size": 900} and reply.receives == 9


def test_a_body_that_lies_about_its_size_is_cut_off_like_one_that_says_nothing() -> None:
    app = tiny_app()
    body = b"x" * 50_000

    reply = asyncio.run(
        post(
            app,
            "/echo",
            headers={"content-type": "text/plain", "content-length": "10"},
            chunks=split(body, 1000),
            declare_length=False,
        )
    )

    assert reply.status == 413 and reply.receives <= 3


def test_a_handler_that_never_reads_the_body_is_not_blamed_for_it() -> None:
    assert (
        send(tiny_app(), "/ignores-the-body", b"x" * 900, piece=100, declare_length=False).status
        == 200
    )


# === what is not limited ============================================================


def test_a_get_is_not_limited() -> None:
    reply = asyncio.run(
        post(
            tiny_app(),
            "/get",
            headers={"content-type": "text/plain"},
            chunks=[b"x" * 50_000],
            method="GET",
        )
    )

    assert reply.status == 200 and reply.json == {
        "ok": True
    }  # the limit is for bodies that are read


def test_a_path_with_a_limit_of_its_own_is_exempt() -> None:
    reply = send(tiny_app(), "/exempt", b"x" * 50_000, piece=10_000)

    assert reply.status == 200 and reply.json == {"size": 50_000}


# === in the real application ========================================================


def test_the_limit_is_a_setting_and_a_body_over_it_is_refused_even_without_a_token(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, max_request_body_kb=16)
    big = b'{"cv": {}, "job_text": "' + b"x" * 5_000_000 + b'"}'

    reply = asyncio.run(
        post(
            match.app,
            ANALYZE,
            headers={"content-type": "application/json"},
            chunks=split(big, 65536),
        )
    )

    assert (
        reply.status == 413 and reply.receives == 0
    )  # not 401: nothing was read to look for a token
    assert "16 KB" in reply.json["error"]


def test_the_refusal_carries_the_cors_headers_so_a_browser_can_read_it(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, max_request_body_kb=16)

    reply = asyncio.run(
        post(
            match.app,
            ANALYZE,
            headers={"content-type": "application/json", "origin": "http://localhost:8501"},
            chunks=[b"x" * 40_000],
        )
    )

    assert (
        reply.status == 413
        and reply.headers["access-control-allow-origin"] == "http://localhost:8501"
    )


def test_a_chunked_json_body_over_the_limit_is_a_413_in_the_real_application_too(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, max_request_body_kb=16)
    big = b'{"cv": {}, "job_text": "' + b"x" * 2_000_000 + b'"}'
    pieces = split(big, 4096)

    reply = asyncio.run(
        post(
            match.app,
            ANALYZE,
            headers={"content-type": "application/json"},
            chunks=pieces,
            declare_length=False,
        )
    )

    assert (reply.status, reply.json["code"]) == (413, "payload_too_large")
    assert reply.receives <= 6 and reply.receives < len(pieces)  # cut off, not read to the end


def test_the_default_limit_is_roomy_enough_for_a_real_request(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from tests.match_helpers import analyze_body

    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        answer = client.post(ANALYZE, json=analyze_body(), headers=match.headers)

    assert answer.status_code == 200

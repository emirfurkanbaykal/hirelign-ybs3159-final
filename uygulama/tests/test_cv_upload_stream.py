"""The upload reader: after the user is known, in bounds, a chunk at a time, one file."""

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, Request

from app.api.uploads import FRAMING_ALLOWANCE, PartInfo, UploadedFile, read_upload
from app.core.exceptions import BaseAppException
from app.core.pdf import PdfTooLargeError, PdfUnsupportedTypeError
from tests.asgi_harness import Reply, multipart, post, split
from tests.cv_upload_helpers import URL, Upload, make_upload_app
from tests.cv_upload_helpers import cv_pdf as sample_pdf

pytestmark = pytest.mark.anyio

LIMIT = 10_000


class Echo:
    """A tiny application around the reader: it answers what the reader found."""

    def __init__(self, max_bytes: int = LIMIT) -> None:
        self.max_bytes = max_bytes
        self.parts: list[PartInfo] = []
        self.events: list[str] = []
        self.app = FastAPI()

        @self.app.exception_handler(BaseAppException)
        async def domain(_: Request, error: Exception) -> Any:
            from fastapi.responses import JSONResponse

            assert isinstance(error, BaseAppException)
            return JSONResponse({"code": error.code}, status_code=error.http_status)

        @self.app.post("/echo")
        async def echo(request: Request) -> dict[str, Any]:
            def check(part: PartInfo) -> None:
                self.parts.append(part)
                self.events.append("headers")
                if not part.filename.endswith(".pdf"):
                    raise PdfUnsupportedTypeError("not a pdf")

            found: UploadedFile = await read_upload(
                request,
                max_bytes=self.max_bytes,
                check_part=check,
                too_large=lambda: PdfTooLargeError("too large"),
            )
            self.events.append("body")
            return {
                "size": len(found.data),
                "head": found.data[:20].hex(),
                "tail": found.data[-20:].hex(),
            }


async def upload(echo: Echo, data: bytes, *, chunk: int = 0, **options: Any) -> Reply:
    content_type, head, body, tail = multipart(data=data, **options)
    whole = head + body + tail
    chunks = split(whole, chunk) if chunk else [whole]
    return await post(echo.app, "/echo", headers={"content-type": content_type}, chunks=chunks)


# === the file comes out exactly as it went in, however the body is cut ==============


@pytest.mark.parametrize("size", [0, 1, 17, 4096, 9_999, 10_000])
@pytest.mark.parametrize("chunk", [1, 3, 64, 1000, 0])
async def test_the_bytes_that_come_out_are_the_bytes_that_went_in(size: int, chunk: int) -> None:
    echo = Echo()
    data = os.urandom(size)

    reply = await upload(echo, data, chunk=chunk)

    assert reply.status == 200 and reply.json["size"] == size, (size, chunk)
    if size:
        assert reply.json["head"] == data[:20].hex() and reply.json["tail"] == data[-20:].hex()


@pytest.mark.parametrize("chunk", [1, 2, 5, 13, 0])
async def test_a_file_that_contains_what_looks_like_a_boundary_is_not_cut(chunk: int) -> None:
    """Near misses of the delimiter (measured: the whole of it would end the part, see below)."""
    echo = Echo()
    data = (
        b"\r\n--BOUNDARY-7d8" * 3  # the start of it, again and again
        + b"\r\n--"  # CRLF and two dashes, and nothing after
        + b"x--BOUNDARY-7d8f"  # the boundary, with no CRLF in front
        + b"\r\n--BOUNDARY-7d8fX tail"  # the boundary, followed by something else
    )

    reply = await upload(echo, data, chunk=chunk)

    assert reply.status == 200 and reply.json["size"] == len(data)


@pytest.mark.parametrize("chunk", [1, 7, 0])
async def test_the_whole_delimiter_inside_the_file_ends_the_part_as_it_must(chunk: int) -> None:
    """A client chooses a boundary that is not in its data: if it is, the upload is malformed."""
    echo = Echo()

    reply = await upload(echo, b"a\r\n--BOUNDARY-7d8f\r\nb", chunk=chunk)

    assert reply.status == 400 and reply.json["code"] == "bad_upload"


async def test_a_file_made_of_every_byte_value_comes_out_whole() -> None:
    echo = Echo()
    data = bytes(range(256)) * 20

    reply = await upload(echo, data, chunk=7)

    assert reply.status == 200 and reply.json["size"] == len(data)


# === the headers of the part are judged before its bytes are read ===================


async def test_the_route_is_told_the_name_and_the_media_type_without_parameters() -> None:
    echo = Echo()

    await upload(
        echo, b"x", filename="Ayşe Yılmaz.pdf", content_type="Application/PDF; charset=utf-8"
    )

    assert echo.parts == [PartInfo(filename="Ayşe Yılmaz.pdf", content_type="application/pdf")]


async def test_a_part_without_a_media_type_is_reported_as_none() -> None:
    echo = Echo()

    await upload(echo, b"x", content_type=None)

    assert echo.parts[0].content_type is None


async def test_a_file_name_that_is_not_utf8_does_not_break_the_reader() -> None:
    echo = Echo()
    content_type, head, body, tail = multipart(data=b"x")
    head = head.replace(b"cv.pdf", "çv.pdf".encode("latin-1"))

    reply = await post(
        echo.app, "/echo", headers={"content-type": content_type}, chunks=[head + body + tail]
    )

    assert reply.status == 200 and echo.parts[0].filename == "çv.pdf"


async def test_the_headers_are_judged_before_the_first_byte_of_the_file_is_read() -> None:
    echo = Echo()

    reply = await upload(echo, b"x" * 5000, chunk=0, filename="cv.docx")

    assert reply.status == 415 and echo.events == ["headers"]  # "body" never happened


async def test_a_refused_file_leaves_the_rest_of_the_body_unread() -> None:
    """The body is given in pieces: after the headers were refused, no piece more was asked for."""
    echo = Echo()
    content_type, head, body, tail = multipart(data=os.urandom(5000), filename="cv.docx")

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": content_type},
        chunks=[head, *split(body, 100), tail],  # 52 pieces in all
    )

    assert reply.status == 415
    assert reply.receives == 1  # the first piece held the headers, and that was enough


# === size: refused as early as it is known ==========================================


async def test_a_file_of_exactly_the_limit_is_taken_and_one_byte_more_is_not() -> None:
    echo = Echo(max_bytes=1000)

    exact = await upload(echo, b"a" * 1000, chunk=100)
    over = await upload(echo, b"a" * 1001, chunk=100)

    assert exact.status == 200 and exact.json["size"] == 1000
    assert over.status == 413 and over.json["code"] == "pdf_too_large"


async def test_a_body_that_says_it_is_too_big_is_refused_before_any_of_it_is_read() -> None:
    echo = Echo(max_bytes=1000)

    reply = await upload(echo, b"a" * (1000 + FRAMING_ALLOWANCE + 1), chunk=500)

    assert reply.status == 413 and reply.receives == 0


async def test_a_body_that_does_not_say_its_size_is_cut_off_when_it_goes_over() -> None:
    echo = Echo(max_bytes=1000)
    content_type, head, body, tail = multipart(data=b"a" * 5_000_000)
    pieces = [head, *split(body, 4096), tail]  # about 1,200 pieces

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": content_type},
        chunks=pieces,
        declare_length=False,
    )

    assert reply.status == 413
    assert reply.receives <= 5  # it stopped after the first 1,000 bytes, not after 5 MB


async def test_a_body_that_lies_about_its_size_is_cut_off_the_same_way() -> None:
    echo = Echo(max_bytes=1000)
    content_type, head, body, tail = multipart(data=b"a" * 3_000_000)
    pieces = [head, *split(body, 4096), tail]

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": content_type, "content-length": "500"},
        chunks=pieces,
        declare_length=False,
    )

    assert reply.status == 413 and reply.receives <= 5


async def test_a_body_full_of_other_parts_cannot_make_the_server_read_for_ever() -> None:
    echo = Echo(max_bytes=1000)
    content_type, head, body, tail = multipart(data=b"x")
    junk = [
        b'--BOUNDARY-7d8f\r\nContent-Disposition: form-data; name="n"\r\n\r\n'
        + b"j" * 4096
        + b"\r\n"
    ] * 400

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": content_type},
        chunks=[head + body + b"\r\n", *junk, tail],
        declare_length=False,
    )

    assert reply.status in {400, 413} and reply.receives < 40


async def test_bytes_before_the_first_boundary_are_refused_at_once() -> None:
    """The parser (python-multipart, pinned) does not accept a preamble: nothing more is read."""
    echo = Echo(max_bytes=1000)

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": "multipart/form-data; boundary=B"},
        chunks=[b"j" * 4096] * 400,
        declare_length=False,
    )

    assert reply.status == 400 and reply.receives == 1


async def test_endless_bytes_after_the_closing_boundary_are_cut_off() -> None:
    echo = Echo(max_bytes=1000)
    content_type, head, body, tail = multipart(data=b"x" * 100)
    pieces = [head + body + tail, *([b"j" * 4096] * 400)]

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": content_type},
        chunks=pieces,
        declare_length=False,
    )

    assert reply.status == 413 and reply.receives < 40


# === what is not an upload ==========================================================


@pytest.mark.parametrize("length", ["abc", "-5", "1.5", "", " 12", "1e3"])
async def test_a_content_length_that_is_not_a_number_is_a_400(length: str) -> None:
    echo = Echo()
    content_type, head, body, tail = multipart(data=b"x")

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": content_type, "content-length": length},
        chunks=[head + body + tail],
        declare_length=False,
    )

    assert reply.status == 400 and reply.json["code"] == "bad_upload"


async def test_a_boundary_that_is_absurdly_long_is_a_400() -> None:
    echo = Echo()

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": f"multipart/form-data; boundary={'b' * 500}"},
        chunks=[b"x"],
    )

    assert reply.status == 400


async def test_a_part_with_too_many_headers_is_a_400() -> None:
    """Enforced by python-multipart (pinned): if an upgrade drops the limit, this test says so."""
    echo = Echo()
    crowd = "".join(f"X-Header-{n}: v\r\n" for n in range(100))
    disposition = 'form-data; name="file"; filename="cv.pdf"'
    body = f"--B\r\nContent-Disposition: {disposition}\r\n{crowd}\r\nx\r\n--B--\r\n"

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": "multipart/form-data; boundary=B"},
        chunks=[body.encode()],
    )

    assert reply.status == 400 and echo.events == []


async def test_a_header_that_is_enormous_is_a_400() -> None:
    """Enforced by python-multipart (pinned): if an upgrade drops the limit, this test says so."""
    echo = Echo()
    body = (
        '--B\r\nContent-Disposition: form-data; name="file"; filename="cv.pdf"\r\n'
        f"X-Big: {'v' * 9000}\r\n\r\nx\r\n--B--\r\n"
    )

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": "multipart/form-data; boundary=B"},
        chunks=[body.encode()],
    )

    assert reply.status == 400


@pytest.mark.parametrize(
    "disposition",
    [
        'attachment; filename="cv.pdf"',
        "form-data",
        'inline; name="file"',
        'inline; name="file"; filename="cv.pdf"',  # the right name and file name, the wrong kind
        'attachment; name="file"; filename="cv.pdf"',
    ],
)
async def test_a_part_that_is_not_form_data_for_the_file_field_is_a_400(disposition: str) -> None:
    echo = Echo()
    body = f"--B\r\nContent-Disposition: {disposition}\r\n\r\nx\r\n--B--\r\n"

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": "multipart/form-data; boundary=B"},
        chunks=[body.encode()],
    )

    assert reply.status == 400


async def test_a_part_with_no_content_disposition_is_a_400() -> None:
    echo = Echo()

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": "multipart/form-data; boundary=B"},
        chunks=[b"--B\r\nContent-Type: application/pdf\r\n\r\nx\r\n--B--\r\n"],
    )

    assert reply.status == 400


async def test_a_client_that_leaves_in_the_middle_is_a_400_not_a_crash() -> None:
    echo = Echo()
    content_type, head, body, _ = multipart(data=b"a" * 3000)

    reply = await post(
        echo.app,
        "/echo",
        headers={"content-type": content_type},
        chunks=[head, body[:1000]],
        disconnect_at_end=True,
    )

    assert reply.status == 400 and reply.json["code"] == "bad_upload"


async def signed_post(
    upload_app: Upload,
    content_type: str,
    chunks: list[bytes],
    *,
    authorization: str | None = None,
    declare_length: bool = True,
) -> Reply:
    """POST to the real endpoint inside the application's lifespan (its database is then open)."""
    token = authorization if authorization is not None else upload_app.headers["Authorization"]
    headers = {"content-type": content_type, "authorization": token}
    async with upload_app.app.router.lifespan_context(upload_app.app):
        return await post(
            upload_app.app, URL, headers=headers, chunks=chunks, declare_length=declare_length
        )


# === the real endpoint: nothing is read until we know who is asking =================
# (These build the application, which opens an event loop of its own: they are not async.)


def test_a_request_with_no_token_has_not_one_byte_of_its_body_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload_app = make_upload_app(tmp_path, monkeypatch)
    content_type, head, body, tail = multipart(data=sample_pdf())
    pieces = [head, *split(body, 1000), tail]

    reply = asyncio.run(
        post(upload_app.app, URL, headers={"content-type": content_type}, chunks=pieces)
    )

    assert reply.status == 401 and reply.receives == 0  # the framework did not read it first either


def test_a_wrong_token_has_not_one_byte_of_its_body_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload_app = make_upload_app(tmp_path, monkeypatch)
    content_type, head, body, tail = multipart(data=sample_pdf())
    pieces = [head, *split(body, 1000), tail]

    reply = asyncio.run(
        signed_post(upload_app, content_type, pieces, authorization="Bearer forged.token.value")
    )

    assert reply.status == 401 and reply.receives == 0


def test_an_authenticated_request_that_is_too_big_is_refused_before_its_body_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload_app = make_upload_app(tmp_path, monkeypatch, max_pdf_size_mb=0.05)
    content_type, head, body, tail = multipart(data=b"%PDF-" + os.urandom(2_000_000))

    reply = asyncio.run(signed_post(upload_app, content_type, [head, *split(body, 4096), tail]))

    assert reply.status == 413 and reply.receives == 0


def test_an_authenticated_request_for_the_wrong_kind_of_file_stops_at_its_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload_app = make_upload_app(tmp_path, monkeypatch)
    content_type, head, body, tail = multipart(filename="cv.docx", data=os.urandom(200_000))
    pieces = [head, *split(body, 4096), tail]

    reply = asyncio.run(signed_post(upload_app, content_type, pieces, declare_length=False))

    assert reply.status == 415 and reply.receives == 1
    assert upload_app.llm.calls == [] and upload_app.extractor.reads == 0

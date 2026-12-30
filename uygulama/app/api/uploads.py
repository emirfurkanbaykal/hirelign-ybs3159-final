"""Reading an uploaded file: into memory, within bounds, after authentication, never on disk.

Why not ``UploadFile``? Measured, with the Starlette and FastAPI of this project:

* Starlette keeps an uploaded part in a ``SpooledTemporaryFile`` of 1 MiB. A larger file (a CV
  with a photo is easily 3 MB) is **written to a temporary file on disk** by the framework, before
  any code of ours runs.
* FastAPI reads and parses the whole body **before** it resolves the dependencies, so a request
  without a token is refused only *after* its body has been received and parsed.

Both are wrong here: a candidate's CV must never reach the disk, and a stranger must not be able
to make the server read an arbitrary amount of data. So a route that takes a file declares **no**
file parameter (FastAPI then leaves the body alone), asks for the user first, and calls
:func:`read_upload`, which reads the body from the stream, a chunk at a time, into a ``BytesIO``:

* the body is rejected as soon as it is known to be too big (``Content-Length``, then what is
  really counted while reading), before the rest of it is read;
* the headers of the file part are looked at when they arrive: a file of the wrong kind is refused
  before its first byte is read;
* exactly one part is taken, named ``file``; anything else is a 400.

No file name, field name or byte of the file is put into an error message or a log line (this
module logs nothing): they can hold a person's name or their CV.
"""

import io
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from python_multipart import MultipartParser
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import parse_options_header
from starlette.requests import ClientDisconnect, Request

from app.core.exceptions import BadUploadError, BaseAppException, UnsupportedMediaTypeError

if TYPE_CHECKING:  # (a type that exists for the checker only)
    from python_multipart.multipart import MultipartCallbacks

# What the multipart framing and the headers of one part may add to the file itself.
FRAMING_ALLOWANCE: Final = 64 * 1024
MAX_BOUNDARY_BYTES: Final = 200
# python-multipart itself limits the headers of a part (8 of them, 4 KiB). Its version is pinned,
# and a test fails if an upgrade drops the limit.


@dataclass(frozen=True)
class PartInfo:
    """What the headers of the file part say about it, for the route to judge at once."""

    filename: str
    content_type: str | None  # the media type, lowercase, without parameters


@dataclass(frozen=True)
class UploadedFile:
    """An uploaded file, held in memory. The file name is not kept: nothing needs it."""

    data: bytes


class _Collector:
    """Receives the pieces of the body from the parser and keeps the one file part."""

    def __init__(
        self,
        field: str,
        max_bytes: int,
        check_part: Callable[[PartInfo], None],
        too_large: Callable[[], BaseAppException],
    ) -> None:
        self._field = field
        self._max_bytes = max_bytes
        self._check_part = check_part
        self._too_large = too_large
        self._buffer = io.BytesIO()
        self._parts = 0
        self._headers: dict[bytes, bytes] = {}
        self._name = bytearray()
        self._value = bytearray()
        self._accepting = False
        self._finished = False

    def callbacks(self) -> "MultipartCallbacks":
        return {
            "on_part_begin": self._part_begin,
            "on_header_field": self._header_field,
            "on_header_value": self._header_value,
            "on_header_end": self._header_end,
            "on_headers_finished": self._headers_finished,
            "on_part_data": self._part_data,
            "on_part_end": self._part_end,
        }

    def result(self) -> UploadedFile:
        if not self._finished:
            raise BadUploadError("Send exactly one file, in the field 'file'.")
        return UploadedFile(self._buffer.getvalue())

    # --- the callbacks of the parser -------------------------------------------------------

    def _part_begin(self) -> None:
        self._parts += 1
        if self._parts > 1:
            raise BadUploadError("Send exactly one file, in the field 'file'.")
        self._headers = {}
        self._name.clear()
        self._value.clear()

    def _header_field(self, data: bytes, start: int, end: int) -> None:
        self._name += data[start:end]

    def _header_value(self, data: bytes, start: int, end: int) -> None:
        self._value += data[start:end]

    def _header_end(self) -> None:
        self._headers[bytes(self._name).lower()] = bytes(self._value)
        self._name.clear()
        self._value.clear()

    def _headers_finished(self) -> None:
        part = self._describe_part()
        self._check_part(part)  # a file of the wrong kind stops here, before its first byte
        self._accepting = True

    def _part_data(self, data: bytes, start: int, end: int) -> None:
        if not self._accepting:
            return
        if self._buffer.tell() + (end - start) > self._max_bytes:
            raise self._too_large()
        self._buffer.write(data[start:end])

    def _part_end(self) -> None:
        if self._accepting:
            self._accepting = False
            self._finished = True

    # --- reading the headers of the part -------------------------------------------------

    def _describe_part(self) -> PartInfo:
        disposition = self._headers.get(b"content-disposition")
        if disposition is None:
            raise BadUploadError("The upload is not valid.")
        kind, params = parse_options_header(disposition)
        name = params.get(b"name")
        if kind.lower() != b"form-data" or name is None or _text(name) != self._field:
            raise BadUploadError("Send exactly one file, in the field 'file'.")
        filename = params.get(b"filename")
        if not filename:  # no file chosen, or a plain field with the right name
            raise BadUploadError("Send exactly one file, in the field 'file'.")
        raw_type = self._headers.get(b"content-type")
        media_type = (
            raw_type.decode("latin-1").split(";")[0].strip().lower() or None if raw_type else None
        )
        return PartInfo(filename=_text(filename), content_type=media_type)


def _text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


async def read_upload(
    request: Request,
    *,
    max_bytes: int,
    check_part: Callable[[PartInfo], None],
    too_large: Callable[[], BaseAppException],
    field: str = "file",
) -> UploadedFile:
    """Read the one file of a ``multipart/form-data`` request into memory.

    Args:
        request: The request. Its body must not have been read (a route that takes a file
            declares no file parameter).
        max_bytes: The most the file itself may have.
        check_part: Called with what the headers of the file part say, before any of its bytes
            are read; raises a domain error to refuse the file.
        too_large: Makes the error to raise when the upload is over the limit.
        field: The name of the form field that holds the file.

    Raises:
        UnsupportedMediaTypeError: The request is not ``multipart/form-data`` (415).
        BadUploadError: Malformed, no file, several files or another field (400).
        BaseAppException: Whatever ``check_part`` and ``too_large`` raise.
    """
    media_type, params = parse_options_header(request.headers.get("content-type", ""))
    if media_type.lower() != b"multipart/form-data":
        raise UnsupportedMediaTypeError(
            "Send the file as multipart/form-data, in the field 'file'."
        )
    boundary = params.get(b"boundary")
    if not boundary or len(boundary) > MAX_BOUNDARY_BYTES:
        raise BadUploadError("The upload is not valid.")

    limit = max_bytes + FRAMING_ALLOWANCE
    declared = request.headers.get("content-length")
    if declared is not None:
        if not declared.isdigit():
            raise BadUploadError("The upload is not valid.")
        if int(declared) > limit:
            raise too_large()  # refused before the first byte of the body is read

    collector = _Collector(field, max_bytes, check_part, too_large)
    parser = MultipartParser(boundary, collector.callbacks())
    received = 0
    try:
        async for chunk in request.stream():
            received += len(chunk)
            if received > limit:  # a body that did not say its size, or lied about it
                raise too_large()
            parser.write(chunk)
        parser.finalize()
    except FormParserError:
        raise BadUploadError("The upload is not valid.") from None
    except ClientDisconnect:
        raise BadUploadError("The upload was interrupted.") from None
    return collector.result()

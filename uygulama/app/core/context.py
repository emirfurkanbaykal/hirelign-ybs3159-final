"""Per-request context shared across layers.

The request id middleware (card S0-3) sets ``request_id_ctx``; until then the
value is simply ``None``. Logging code can already read it.
"""

from contextvars import ContextVar

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

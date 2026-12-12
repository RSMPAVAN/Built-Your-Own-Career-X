"""Per-request correlation ID (spec §21.6): every request and job carries one."""

from __future__ import annotations

from contextvars import ContextVar

from ulid import ULID

_cid: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def correlation_id() -> str | None:
    return _cid.get()


def set_correlation_id(value: str | None = None) -> str:
    v = value or str(ULID())
    _cid.set(v)
    return v

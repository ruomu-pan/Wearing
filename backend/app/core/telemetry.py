from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TraceCollector:
    trace_id: str
    spans: list[dict[str, Any]] = field(default_factory=list)


_ACTIVE_TRACE: ContextVar[TraceCollector | None] = ContextVar(
    "active_agent_trace",
    default=None,
)
_REQUEST_ID: ContextVar[str | None] = ContextVar(
    "request_id",
    default=None,
)


def set_request_id(request_id: str | None) -> Any:
    return _REQUEST_ID.set(request_id)


def reset_request_id(token: Any) -> None:
    _REQUEST_ID.reset(token)


def current_request_id() -> str | None:
    return _REQUEST_ID.get()


def current_trace_id() -> str | None:
    collector = _ACTIVE_TRACE.get()
    return collector.trace_id if collector else None


def begin_trace(trace_id: str | None = None) -> tuple[str, Any]:
    resolved = trace_id or uuid.uuid4().hex
    token = _ACTIVE_TRACE.set(TraceCollector(trace_id=resolved))
    return resolved, token


def end_trace(token: Any) -> list[dict[str, Any]]:
    collector = _ACTIVE_TRACE.get()
    spans = list(collector.spans) if collector else []
    _ACTIVE_TRACE.reset(token)
    return spans


@asynccontextmanager
async def observe_span(name: str, **attributes: Any):
    started = time.perf_counter()
    error: str | None = None
    try:
        yield
    except Exception as exc:
        error = type(exc).__name__
        raise
    finally:
        collector = _ACTIVE_TRACE.get()
        if collector is not None:
            collector.spans.append(
                {
                    "name": name,
                    "duration_ms": round(
                        (time.perf_counter() - started) * 1000,
                        2,
                    ),
                    "status": "error" if error else "ok",
                    "error": error,
                    "attributes": attributes,
                }
            )

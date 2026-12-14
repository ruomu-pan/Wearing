from __future__ import annotations

import json
import logging
import time
import traceback
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.core.telemetry import (
    reset_request_id,
    set_request_id,
)


logger = logging.getLogger("uvicorn.error")


def configure_logging() -> None:
    level = getattr(logging, get_settings().log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request_token = set_request_id(request_id)
        user_id = None
        settings = get_settings()
        token = request.cookies.get(settings.auth_cookie_name)
        if token:
            try:
                user_id = decode_access_token(token)
            except Exception:
                user_id = None
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        except BaseException:
            logger.exception(
                "unhandled_request_exception request_id=%s path=%s",
                request_id,
                request.url.path,
            )
            traceback.print_exc()
            raise
        finally:
            payload = {
                "event": "http_request",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": status_code,
                "user_id": user_id,
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            }
            message = json.dumps(payload, ensure_ascii=False)
            logger.info(message)
            print(message, flush=True)
            reset_request_id(request_token)

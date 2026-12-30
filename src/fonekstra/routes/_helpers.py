"""Shared query parsing, JSON reading, and error response helpers for REST routes."""

from __future__ import annotations

import json
import logging
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)


def parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "evet", "on"}


def opt_bool(raw: str | None) -> bool | None:
    if raw is None or raw.strip() == "":
        return None
    low = raw.strip().lower()
    if low in {"1", "true", "yes", "evet", "on"}:
        return True
    if low in {"0", "false", "no", "hayir", "hayır", "off"}:
        return False
    return None


def opt_str(raw: str | None) -> str | None:
    if raw is None:
        return None
    val = raw.strip()
    return val if val and val.lower() not in {"all", "tumu"} else None


def opt_float(raw: str | None) -> float | None:
    if raw is None or raw.strip() == "":
        return None
    return float(raw)


def opt_int(raw: str | None) -> int | None:
    if raw is None or raw.strip() == "":
        return None
    return int(float(raw))


def opt_int_list(raw: str | None) -> list[int] | None:
    if raw is None or not raw.strip():
        return None
    out: list[int] = []
    for part in raw.split(","):
        p = part.strip()
        if p.isdigit():
            out.append(int(p))
    return out or None


def opt_str_list(raw: str | None) -> list[str] | None:
    if raw is None or not raw.strip():
        return None
    out = [p.strip() for p in raw.split(",") if p.strip()]
    return out or None


async def read_json(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if not raw.strip():
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("JSON object expected")
    return parsed


def error_response(exc: Exception) -> JSONResponse:
    if isinstance(exc, ValueError):
        msg = str(exc)
        status = 404 if "bulunamadı" in msg.lower() else 400
        return JSONResponse({"error": msg}, status_code=status)
    logger.exception("Web API error: %s", exc)
    return JSONResponse({"error": str(exc)}, status_code=500)

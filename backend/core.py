import asyncio
import logging
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx

from .config import cfg

log = logging.getLogger("intellirag")
for name in (
    "httpx",
    "httpcore",
    "google_genai",
    "google.genai",
    "langchain_google_genai",
    "botocore",
    "cohere",
):
    logging.getLogger(name).setLevel(logging.CRITICAL)


class Problem(Exception):
    def __init__(self, message: str, status: int = 400, retry: int = 0):
        super().__init__(message)
        self.message, self.status, self.retry = message, status, retry


def now() -> int:
    return time.time_ns() // 1_000_000


def uid() -> str:
    return uuid.uuid4().hex


http = httpx.AsyncClient(timeout=cfg.request_timeout_seconds)
circuits: dict[str, tuple[int, float]] = {}
T = TypeVar("T")


async def external(
    name: str, call: Callable[[], Awaitable[T]], retries: int | None = None
) -> T:
    failures, until = circuits.get(name, (0, 0))
    if time.monotonic() < until:
        raise Problem(f"{name} is temporarily unavailable. Try again shortly.", 503, 30)
    attempts = cfg.max_retries if retries is None else retries
    for attempt in range(attempts + 1):
        try:
            result = await asyncio.wait_for(call(), cfg.request_timeout_seconds + 2)
            circuits.pop(name, None)
            return result
        except Problem:
            raise
        except Exception as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            if isinstance(getattr(exc, "response", None), dict):
                code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            log.warning("provider=%s error=%s code=%s", name, type(exc).__name__, code)
            if code and code < 500 and code not in (408, 429):
                break
            if attempt < attempts:
                await asyncio.sleep(0.4 * 2**attempt + random.random() * 0.3)
    failures += 1
    circuits[name] = (failures, time.monotonic() + 30 if failures >= 3 else 0)
    raise Problem(
        f"{name} request failed. Check service configuration or retry later.", 503, 30
    )

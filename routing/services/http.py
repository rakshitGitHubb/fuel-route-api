"""One shared HTTP client + a per-request counter of outbound calls, so the
API can report (and tests can assert) how many map-API calls a request cost."""

from contextvars import ContextVar

import httpx
from django.conf import settings

from .errors import UpstreamError

_client: httpx.Client | None = None
calls: ContextVar[int] = ContextVar("external_calls", default=0)


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            timeout=settings.HTTP_TIMEOUT_SECONDS,
            headers={"User-Agent": settings.HTTP_USER_AGENT},
        )
    return _client


def get_json(url: str, params: dict | None = None, *, service: str) -> dict | list:
    calls.set(calls.get() + 1)
    try:
        resp = client().get(url, params=params)
    except httpx.HTTPError as exc:
        raise UpstreamError(f"{service} is unreachable: {exc.__class__.__name__}") from exc
    if resp.status_code >= 500 or resp.status_code == 429:
        raise UpstreamError(f"{service} returned HTTP {resp.status_code}")
    try:
        return resp.json()
    except ValueError as exc:
        raise UpstreamError(f"{service} returned a non-JSON response") from exc

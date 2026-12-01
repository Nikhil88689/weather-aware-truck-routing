"""One pooled HTTP session for all upstream calls, with retries on transient failures."""

from __future__ import annotations

import threading

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class UpstreamError(Exception):
    """An upstream provider (routing, weather, geocoding) failed or returned unusable data."""

    def __init__(self, service: str, message: str):
        super().__init__(f"{service}: {message}")
        self.service = service
        self.message = message


_local = threading.local()


def session() -> requests.Session:
    """Thread-local session: connection pooling without sharing a Session across threads."""
    sess = getattr(_local, "session", None)
    if sess is None:
        sess = requests.Session()
        retry = Retry(
            total=2,
            backoff_factor=0.6,
            status_forcelist=(429, 502, 503, 504),
            allowed_methods=frozenset({"GET", "POST"}),
            # Rate-limit replies ask clients to wait ~60 s; surface the error instead of hanging the request.
            respect_retry_after_header=False,
            raise_on_status=False,  # hand the final response to _parse for a clear error message
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=16)
        sess.mount("https://", adapter)
        sess.mount("http://", adapter)
        sess.headers["User-Agent"] = settings.HTTP_USER_AGENT
        _local.session = sess
    return sess


def get_json(service: str, url: str, *, params: dict | None = None, timeout: float | None = None) -> dict | list:
    try:
        response = session().get(url, params=params, timeout=timeout or settings.HTTP_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise UpstreamError(service, f"request failed ({exc.__class__.__name__})") from exc
    return _parse(service, response)


def post_json(service: str, url: str, payload: dict, *, timeout: float | None = None) -> dict:
    try:
        response = session().post(url, json=payload, timeout=timeout or settings.HTTP_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise UpstreamError(service, f"request failed ({exc.__class__.__name__})") from exc
    return _parse(service, response)


def _parse(service: str, response: requests.Response):
    try:
        body = response.json()
    except ValueError as exc:
        raise UpstreamError(service, f"non-JSON response (HTTP {response.status_code})") from exc
    if response.status_code == 429:
        raise UpstreamError(service, "rate limit reached — please retry in a minute")
    if response.status_code >= 400:
        detail = body.get("error") or body.get("message") or body.get("reason") if isinstance(body, dict) else None
        raise UpstreamError(service, f"HTTP {response.status_code}: {detail or 'error'}")
    return body

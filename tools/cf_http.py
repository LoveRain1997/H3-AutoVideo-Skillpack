"""ComfyUI HTTP compatibility: ``/api`` prefix with legacy unprefixed fallback.

ComfyUI 0.50 marks unprefixed REST routes deprecated and exposes every RouteDef
under ``/api`` as well (``/ws`` stays unprefixed).  Older builds only have the
bare routes.  Callers try ``/api<path>`` first, fall back to ``<path>`` on
404/405, and remember which style the server speaks so later requests do not
keep probing.  The legacy flag is stored in a caller-owned dict, so each client
(and each base URL) negotiates independently.

This module is stdlib-only and does not import any runner/tool code.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

API_PREFIX = "/api"
_FALLBACK_STATUS = (404, 405)


def url_candidates(base: str, path: str) -> list[str]:
    """Candidate URLs: ``/api``-prefixed first, then the bare route."""
    base = str(base or "").rstrip("/")
    path = str(path or "")
    if not path.startswith("/"):
        path = "/" + path
    if path == API_PREFIX or path.startswith(API_PREFIX + "/"):
        return [base + path]
    return [base + API_PREFIX + path, base + path]


def _prefixed(base: str, url: str, path: str) -> bool:
    head = url.split("?", 1)[0]
    return head.startswith(base + API_PREFIX + "/") and not path.startswith(API_PREFIX + "/")


def request_bytes(base: str, path: str, *, params: dict | None = None,
                  data: bytes | None = None, method: str = "GET",
                  headers: dict | None = None, timeout: float = 60,
                  opener=None, state: dict | None = None) -> bytes:
    """Perform one HTTP request with sticky /api <-> bare fallback.

    ``opener(request, timeout=...)`` may be provided (for gen_image's local-only
    transport); defaults to :func:`urllib.request.urlopen`.
    """
    base = str(base or "").rstrip("/")
    path = str(path or "")
    if not path.startswith("/"):
        path = "/" + path
    if not isinstance(state, dict):
        state = {}
    cands = url_candidates(base, path)
    if state.get("legacy") and len(cands) == 2:
        cands = [cands[1], cands[0]]
    last: Exception | None = None
    for idx, url in enumerate(cands):
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, data=data, method=method,
                                     headers=dict(headers or {}))
        try:
            if opener is not None:
                with opener(req, timeout=timeout) as resp:
                    raw = resp.read()
            else:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in _FALLBACK_STATUS and idx < len(cands) - 1:
                continue
            raise
        if len(cands) == 2:
            state["legacy"] = not _prefixed(base, url, path)
        return raw
    assert last is not None
    raise last


def request_json(base: str, path: str, **kwargs) -> dict:
    raw = request_bytes(base, path, **kwargs)
    return json.loads(raw.decode("utf-8"))


def split_url(url: str) -> tuple[str, str]:
    parts = urllib.parse.urlsplit(str(url))
    base = f"{parts.scheme}://{parts.netloc}"
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return base, path


def request_url(url: str, **kwargs) -> bytes:
    base, path = split_url(url)
    return request_bytes(base, path, **kwargs)


def json_url(url: str, **kwargs) -> dict:
    return json.loads(request_url(url, **kwargs).decode("utf-8"))

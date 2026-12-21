"""Silkline: live data from 35 platforms (Xiaohongshu, Douyin, Weibo, Taobao, TikTok, ...) through one API.

    from silkline import Silkline
    sl = Silkline()                      # reads SILKLINE_API_KEY
    page = sl.call("weibo/hot")
    for note in sl.records("xiaohongshu/search", {"keyword": "防晒霜"}, max_records=200, max_usd=0.5):
        print(note["title"])

Standard library only. https://silklinedata.com/docs
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterator

__all__ = ["Silkline", "Page", "SilklineError"]
__version__ = "0.1.0"

API = "https://api.silklinedata.com"


class SilklineError(Exception):
    """An answer that is not a success. `code` is the API's error code (invalid_key, insufficient_balance, not_found,
    ...); `charged_usd` is what that answer cost (most errors cost nothing; not_found can)."""

    def __init__(self, status: int, code: str, message: str, retryable: bool = False, request_id: str | None = None,
                 charged_usd: float = 0.0, retry_after: float | None = None):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message, self.retryable = status, code, message, retryable
        self.request_id, self.charged_usd, self.retry_after = request_id, charged_usd, retry_after


@dataclass
class Page:
    """One answer: its records, the cursor of the next page (None at the end), what it was charged, and the rest of
    `meta` as the API sent it."""
    data: list[dict[str, Any]]
    cursor: str | None
    charged_usd: float
    request_id: str | None
    meta: dict[str, Any] = field(default_factory=dict)


class Silkline:
    """A client for https://api.silklinedata.com. `api_key` defaults to $SILKLINE_API_KEY; get one at
    https://silklinedata.com/keys. Calls that fail in a way worth retrying (409 still running, 429, 5xx) are retried
    up to `retries` times with the same Idempotency-Key, so a retried call is charged once."""

    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout: float = 120, retries: int = 3):
        self.api_key = api_key or os.environ.get("SILKLINE_API_KEY")
        self.base_url = (base_url or os.environ.get("SILKLINE_API_BASE") or API).rstrip("/")
        self.timeout, self.retries = timeout, retries

    # -- free routes ---------------------------------------------------------------------------------------------

    def endpoints(self) -> list[dict[str, Any]]:
        """Every endpoint with its price per record, by platform tool (no key needed)."""
        return self._send("GET", "/v1/endpoints", auth=False)["data"]

    def platforms(self) -> list[dict[str, Any]]:
        """Every platform with its number of endpoints and its page (no key needed)."""
        return self._send("GET", "/v1/platforms", auth=False)["data"]

    def balance(self) -> dict[str, Any]:
        """This key's balance: paid, trial, held by running requests. Free."""
        return self._send("GET", "/v1/balance")["data"]

    # -- paid calls ----------------------------------------------------------------------------------------------

    def call(self, endpoint: str, params: dict[str, Any] | None = None, *, cursor: str | None = None,
             limit: int | None = None) -> Page:
        """One call of `endpoint` ("platform/mode", e.g. "douyin/comments") with its parameters. Charged per record
        returned; see each endpoint's page on silklinedata.com for its parameters and price."""
        body = dict(params or {})
        if cursor:
            body["cursor"] = cursor
        if limit is not None:
            body["limit"] = limit
        answer = self._send("POST", f"/v1/{endpoint.strip('/')}", body, idempotency=str(uuid.uuid4()))
        meta = answer.get("meta") or {}
        return Page(answer.get("data") or [], answer.get("cursor"), float(meta.get("charged_usd") or 0), meta.get("request_id"), meta)

    def records(self, endpoint: str, params: dict[str, Any] | None = None, *, max_records: int = 100,
                max_usd: float | None = None, page_size: int = 100) -> Iterator[dict[str, Any]]:
        """Every record of `endpoint`, page after page, until `max_records`, the end of the listing, or (with
        `max_usd`) once the total charged reaches it. The cap is checked after each page, so the last page can pass
        it by at most one page's charge."""
        got, spent, cursor = 0, 0.0, None
        while got < max_records and (max_usd is None or spent < max_usd):
            page = self.call(endpoint, params, cursor=cursor, limit=min(page_size, max_records - got))
            spent += page.charged_usd
            for r in page.data[: max_records - got]:
                got += 1
                yield r
            cursor = page.cursor
            if not cursor or not page.data:
                return

    # -- transport -----------------------------------------------------------------------------------------------

    def _send(self, method: str, path: str, body: dict | None = None, *, auth: bool = True, idempotency: str | None = None) -> dict:
        headers = {"User-Agent": f"silkline-python/{__version__}", "Accept": "application/json"}
        if auth:
            if not self.api_key:
                raise SilklineError(401, "missing_key", "No API key: pass api_key= or set SILKLINE_API_KEY (https://silklinedata.com/keys).")
            headers["Authorization"] = f"Bearer {self.api_key}"
        if idempotency:
            headers["Idempotency-Key"] = idempotency
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        for attempt in range(self.retries + 1):
            try:
                req = urllib.request.Request(self.base_url + path, data=data, method=method, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                err = _error(e)
                if attempt < self.retries and (err.status in (409, 429) or err.status >= 500 or err.retryable):
                    time.sleep(err.retry_after if err.retry_after is not None else 2 ** attempt)
                    continue
                raise err from None
        raise AssertionError("unreachable")


def _error(e: urllib.error.HTTPError) -> SilklineError:
    try:
        payload = json.load(e)
    except (ValueError, OSError):
        payload = {}
    err, meta = payload.get("error") or {}, payload.get("meta") or {}
    after = e.headers.get("Retry-After") if e.headers else None
    return SilklineError(e.code, err.get("code") or "http_error", err.get("message") or str(e.reason), bool(err.get("retryable")),
                         meta.get("request_id"), float(meta.get("charged_usd") or 0), float(after) if after and after.isdigit() else None)

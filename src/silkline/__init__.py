"""Silkline Data: live data from 35 platforms (Xiaohongshu, Douyin, Weibo, Taobao, TikTok, ...) through one API.

    from silkline import Silkline
    print(Silkline().demo().data)        # a stored real answer: no key, no charge
    sl = Silkline()                      # reads SILKLINE_API_KEY
    page = sl.call("weibo/hot")
    for note in sl.records("xiaohongshu/search", {"keyword": "防晒霜"}, max_records=200, max_usd=0.5):
        print(note["title"])

Standard library only. https://silklinedata.com/docs
"""
from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterator

__all__ = ["Silkline", "Page", "Job", "SilklineError"]
__version__ = "0.2.1"

API = "https://api.silklinedata.com"
MAX_WAIT = 60  # seconds; a longer Retry-After (a daily cap, say) is raised to the caller instead of slept through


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


@dataclass
class Job:
    """A finished job: its records and what it was charged. `status` is "succeeded", "partial" or "cancelled", and
    `reason` says why it ended early."""
    id: str
    status: str
    reason: str | None
    data: list[dict[str, Any]]
    charged_usd: float


class Silkline:
    """A client for https://api.silklinedata.com. `api_key` defaults to $SILKLINE_API_KEY; get one at
    https://silklinedata.com/keys. A dropped connection, and any error the API marks as retryable, is retried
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

    def demo(self, endpoint: str = "weibo/hot") -> Page:
        """A stored real answer, to see the shape of the data (no key needed, never charged)."""
        return _page(self._send("GET", f"/v1/demo/{endpoint.strip('/')}", auth=False))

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
        return _page(self._send("POST", f"/v1/{endpoint.strip('/')}", body, idempotency=str(uuid.uuid4())))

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

    def run_job(self, endpoint: str, params: dict[str, Any] | None = None, *, limit: int = 100, poll_seconds: float = 5) -> Job:
        """Submit a job, wait for it and return its records. For more than 100 records in one go (up to 10,000), and for
        the endpoints that run only as a job (a plain call answers `use_jobs`). Charged like single calls; `limit` caps it."""
        job = self._send("POST", f"/v1/{endpoint.strip('/')}/jobs", {**(params or {}), "limit": limit}, idempotency=str(uuid.uuid4()))["data"]
        path = f"/v1/jobs/{job['id']}"
        while job["status"] in ("queued", "running", "cancelling"):
            time.sleep(poll_seconds)
            job = self._send("GET", path)["data"]
        charged = float(job.get("charged_usd") or 0)
        if job["status"] in ("failed", "not_found"):
            code = job.get("reason") or job["status"]
            raise SilklineError(200, code, f"job {job['id']} ended {job['status']}", charged_usd=charged)
        records: list[dict[str, Any]] = []
        offset = 0 if job.get("items") else None
        while offset is not None:
            batch = self._send("GET", f"{path}/results?offset={offset}&limit=1000")
            records += batch["data"]
            offset = batch.get("next_offset")
        return Job(job["id"], job["status"], job.get("reason"), records, charged)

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
                with e:
                    err = _error(e)
                wait = err.retry_after if err.retry_after is not None else 2 ** attempt
                if attempt == self.retries or not err.retryable or wait > MAX_WAIT:
                    raise err from None
            except (OSError, http.client.HTTPException, ValueError) as e:  # dropped, timed out, or cut off part-way
                wait = 2 ** attempt
                if attempt == self.retries:
                    raise SilklineError(0, "connection_error", f"No answer from {self.base_url}: {e}", retryable=True) from e
            time.sleep(wait)
        raise AssertionError("unreachable")


def _page(answer: dict[str, Any]) -> Page:
    meta = answer.get("meta") or {}
    return Page(answer.get("data") or [], answer.get("cursor"), float(meta.get("charged_usd") or 0), meta.get("request_id"), meta)


def _error(e: urllib.error.HTTPError) -> SilklineError:
    try:
        payload = json.load(e)
    except (ValueError, OSError):
        payload = {}
    err, meta = payload.get("error") or {}, payload.get("meta") or {}
    after = e.headers.get("Retry-After") if e.headers else None
    return SilklineError(e.code, err.get("code") or "http_error", err.get("message") or str(e.reason),
                         bool(err.get("retryable", e.code == 429 or e.code >= 500)),
                         meta.get("request_id"), float(meta.get("charged_usd") or 0), float(after) if after and after.isdigit() else None)

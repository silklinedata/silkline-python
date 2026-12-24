"""Offline: a local server stands in for the API. Run: python3 -m unittest discover tests"""
import json
import sys
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from silkline import Silkline, SilklineError  # noqa: E402

SEEN: list[dict] = []
PLAN: list[tuple[int, dict, dict]] = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _answer(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        SEEN.append({"path": self.path, "headers": dict(self.headers), "body": json.loads(body) if body else None})
        status, payload, headers = PLAN.pop(0)
        if not status:  # hang up without an answer
            self.close_connection = True
            return
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())

    do_GET = do_POST = _answer


class ClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.sl = Silkline("slk_test", base_url=f"http://127.0.0.1:{cls.server.server_port}", retries=2)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        SEEN.clear()
        PLAN.clear()

    def test_a_retried_call_keeps_its_idempotency_key(self):
        PLAN.extend([(409, {"error": {"code": "request_in_progress", "message": "wait", "retryable": True}}, {"Retry-After": "0"}),
                     (200, {"data": [{"id": 1}], "cursor": None, "meta": {"charged_usd": "0.002", "request_id": "req_1"}}, {})])
        page = self.sl.call("weibo/hot")
        self.assertEqual(page.data, [{"id": 1}])
        self.assertEqual(page.charged_usd, 0.002)
        self.assertEqual(SEEN[0]["headers"]["Idempotency-Key"], SEEN[1]["headers"]["Idempotency-Key"])
        self.assertEqual(SEEN[0]["headers"]["Authorization"], "Bearer slk_test")

    def test_records_pages_with_the_cursor_and_stops_at_max_records(self):
        PLAN.extend([(200, {"data": [{"id": 1}, {"id": 2}], "cursor": "c2", "meta": {"charged_usd": "0.01"}}, {}),
                     (200, {"data": [{"id": 3}, {"id": 4}], "cursor": "c3", "meta": {"charged_usd": "0.01"}}, {})])
        got = list(self.sl.records("xiaohongshu/search", {"keyword": "x"}, max_records=3, page_size=2))
        self.assertEqual([r["id"] for r in got], [1, 2, 3])
        self.assertEqual(SEEN[1]["body"], {"keyword": "x", "cursor": "c2", "limit": 1})

    def test_records_stops_once_the_charge_reaches_max_usd(self):
        PLAN.append((200, {"data": [{"id": 1}], "cursor": "c2", "meta": {"charged_usd": "0.5"}}, {}))
        self.assertEqual(len(list(self.sl.records("a/b", max_records=10, max_usd=0.5))), 1)
        self.assertEqual(len(SEEN), 1)

    def test_an_error_is_raised_with_its_code_and_not_retried(self):
        PLAN.append((401, {"error": {"code": "invalid_key", "message": "bad", "retryable": False}, "meta": {"request_id": "req_2"}}, {}))
        with self.assertRaises(SilklineError) as e:
            self.sl.balance()
        self.assertEqual((e.exception.status, e.exception.code, e.exception.request_id), (401, "invalid_key", "req_2"))
        self.assertEqual(len(SEEN), 1)

    def test_the_comments_example_gives_every_platform_the_same_columns(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "examples"))
        from comments_to_csv import comments
        PLAN.append((200, {"data": [{"commentId": "1", "text": "a", "likeCount": 0, "replyCount": 2, "createdAt": "2026-12-01"}],
                           "cursor": None, "meta": {"charged_usd": "0.0008"}}, {}))
        PLAN.append((200, {"data": [{"commentId": "2", "text": "b", "likes": 5, "publishedAt": "2026-12-02"}],
                           "cursor": None, "meta": {"charged_usd": "0.006"}}, {}))
        d = list(comments(self.sl, "douyin", "v1", replies=True))
        x = list(comments(self.sl, "xiaohongshu", "n1"))
        self.assertEqual((d[0]["likes"], d[0]["publishedAt"], x[0]["likes"], x[0]["publishedAt"]), (0, "2026-12-01", 5, "2026-12-02"))
        self.assertEqual((SEEN[0]["body"]["videos"], SEEN[0]["body"]["includeReplies"], SEEN[1]["body"]["notes"]), (["v1"], True, ["n1"]))

    def test_a_409_that_cannot_succeed_later_is_not_retried(self):
        PLAN.append((409, {"error": {"code": "use_jobs", "message": "job only", "retryable": False}}, {}))
        with self.assertRaises(SilklineError):
            self.sl.call("jd/reviews")
        self.assertEqual(len(SEEN), 1)

    def test_a_long_wait_is_raised_and_not_slept_through(self):
        PLAN.append((429, {"error": {"code": "daily_cap", "message": "tomorrow", "retryable": True}}, {"Retry-After": "7200"}))
        with self.assertRaises(SilklineError) as e:
            self.sl.call("weibo/hot")
        self.assertEqual((e.exception.code, e.exception.retry_after, len(SEEN)), ("daily_cap", 7200, 1))

    def test_a_dropped_connection_is_retried_with_the_same_key(self):
        PLAN.extend([(0, {}, {}), (200, {"data": [{"id": 1}], "meta": {"charged_usd": "0.002"}}, {})])
        with mock.patch("silkline.time.sleep"):
            self.assertEqual(self.sl.call("weibo/hot").data, [{"id": 1}])
        self.assertEqual(SEEN[0]["headers"]["Idempotency-Key"], SEEN[1]["headers"]["Idempotency-Key"])

    def test_the_demo_needs_no_key(self):
        PLAN.append((200, {"data": [{"rank": 1}], "meta": {"charged_usd": "0.000000"}}, {}))
        self.assertEqual(self.sl.demo().data, [{"rank": 1}])
        self.assertEqual(SEEN[0]["path"], "/v1/demo/weibo/hot")
        self.assertNotIn("Authorization", SEEN[0]["headers"])

    def test_a_job_is_followed_and_its_results_are_paged(self):
        PLAN.extend([(202, {"data": {"id": "job_1", "status": "queued", "items": 0}}, {}),
                     (200, {"data": {"id": "job_1", "status": "partial", "reason": "budget_reached", "items": 3, "charged_usd": "0.03"}}, {}),
                     (200, {"data": [{"id": 1}, {"id": 2}], "next_offset": 2}, {}),
                     (200, {"data": [{"id": 3}], "next_offset": None}, {})])
        job = self.sl.run_job("jd/reviews", {"items": ["1"]}, limit=7, poll_seconds=0)
        self.assertEqual((job.status, job.reason, job.charged_usd, len(job.data)), ("partial", "budget_reached", 0.03, 3))
        self.assertEqual(SEEN[0]["body"], {"items": ["1"], "limit": 7})
        self.assertEqual(SEEN[3]["path"], "/v1/jobs/job_1/results?offset=2&limit=1000")

    def test_a_failed_job_raises_with_its_reason(self):
        PLAN.append((202, {"data": {"id": "job_1", "status": "failed", "reason": "not_collected", "items": 0, "charged_usd": "0"}}, {}))
        with self.assertRaises(SilklineError) as e:
            self.sl.run_job("jd/reviews")
        self.assertEqual(e.exception.code, "not_collected")


if __name__ == "__main__":
    unittest.main()

"""Save the comments of one post or video to a CSV file, with a spending cap.

    python3 examples/comments_to_csv.py douyin 7652213670639231729 --max-records 200 --max-usd 0.05
    python3 examples/comments_to_csv.py xiaohongshu 6a9effd100000000260140a4 --replies

The ID can also be a link. Platforms: douyin, xiaohongshu, weibo, bilibili.
"""
from __future__ import annotations

import argparse
import csv
import sys
from typing import Any, Iterator

from silkline import Silkline

# platform -> the parameter its comments endpoint takes the post or video in
INPUT = {"douyin": "videos", "xiaohongshu": "notes", "weibo": "posts", "bilibili": "videos"}
COLUMNS = ["commentId", "parentCommentId", "publishedAt", "likes", "replyCount", "text"]


def row(comment: dict[str, Any]) -> dict[str, Any]:
    """One comment with the same column names on every platform (Douyin says likeCount and createdAt)."""
    names = {"likes": "likeCount", "publishedAt": "createdAt"}
    return {c: comment.get(c, comment.get(names.get(c, c))) for c in COLUMNS}


def comments(sl: Silkline, platform: str, target: str, *, replies: bool = False, max_records: int = 100,
             max_usd: float | None = None) -> Iterator[dict[str, Any]]:
    params: dict[str, Any] = {INPUT[platform]: [target]}
    if replies:
        params["includeReplies"] = True
    for comment in sl.records(f"{platform}/comments", params, max_records=max_records, max_usd=max_usd):
        yield row(comment)


def main() -> None:
    p = argparse.ArgumentParser(description="Save the comments of one post or video to a CSV file.")
    p.add_argument("platform", choices=INPUT)
    p.add_argument("target", help="ID or link of the post or video")
    p.add_argument("--replies", action="store_true", help="also return replies")
    p.add_argument("--max-records", type=int, default=100)
    p.add_argument("--max-usd", type=float, default=0.10, help="stop once this much is charged (checked after each request)")
    p.add_argument("--out", default="comments.csv")
    a = p.parse_args()
    n = 0
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel opens Chinese correctly
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        for r in comments(Silkline(), a.platform, a.target, replies=a.replies, max_records=a.max_records, max_usd=a.max_usd):
            w.writerow(r)
            n += 1
    print(f"{n} comments in {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()

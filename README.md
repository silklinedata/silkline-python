# silkline

**Live data from Xiaohongshu (RedNote), Douyin, Weibo, Taobao, TikTok and 30 more platforms, in three lines of Python.**

The Python client for Silkline Data (silklinedata.com): 300+ endpoints on 35 platforms behind one API key: notes, videos, comments, profiles, products, reviews, hot lists. Clean JSON, paid per record, no subscription, no browser, no login of yours. Standard library only.

```bash
pip install silkline
python3 -c "from silkline import Silkline; print(Silkline().demo().data)"   # stored Weibo hot search rows: no key, no charge
```

For live data, [create a key](https://silklinedata.com/keys) and `export SILKLINE_API_KEY=slk_...`. A new account gets $0.10 of trial balance for 30 days, no card needed (some connect a GitHub account first, or get it with the first top-up).

```python
from silkline import Silkline

sl = Silkline()

# what Weibo is searching for right now
for row in sl.call("weibo/hot").data[:10]:
    print(row)

# Xiaohongshu notes about sunscreen, page after page, stopping at 40 records or $0.05
for note in sl.records("xiaohongshu/search", {"keyword": "防晒霜"}, max_records=40, max_usd=0.05):
    print(note)
```

## What you get

| | |
|---|---|
| `sl.call(endpoint, params)` | One call. Returns a `Page`: `.data` (records), `.cursor` (next page, `None` at the end), `.charged_usd` |
| `sl.records(endpoint, params, max_records=, max_usd=)` | Every record across pages, with a record cap and a spending cap |
| `sl.run_job(endpoint, params, limit=)` | Up to 10,000 records in one go, and the endpoints that run only as a job (JD reviews, for one). Waits, then returns a `Job`: `.data`, `.status`, `.reason`, `.charged_usd` |
| `sl.demo()` | A stored real answer, to see the shape (free, no key) |
| `sl.endpoints()` | Every endpoint and its price per record (free, no key) |
| `sl.platforms()` | Every platform and its endpoint count (free, no key) |
| `sl.balance()` | Your balance (free) |

Errors raise `SilklineError` with `.status`, `.code` (`invalid_key`, `insufficient_balance`, `not_found`, ...), `.message` and `.charged_usd`. A dropped connection, and any error the API marks as retryable, is retried with the same `Idempotency-Key`, so a retried call is charged once. Failed calls are not charged.

Endpoint names are `platform/mode`. Each one's parameters, fields and price are on its page: [all platforms](https://silklinedata.com/platforms) · [Xiaohongshu](https://silklinedata.com/platforms/xiaohongshu) · [Douyin](https://silklinedata.com/platforms/douyin) · [Weibo](https://silklinedata.com/platforms/weibo) · [Taobao](https://silklinedata.com/platforms/taobao).

## Example: comments of a video or post to CSV

[`examples/comments_to_csv.py`](examples/comments_to_csv.py) takes an ID or a link, pages through the comments and stops at your record cap or spending cap:

```bash
python3 examples/comments_to_csv.py douyin 7652213670639231729 --max-records 200 --max-usd 0.05
```

| Platform | Endpoint | Per 1,000 comments | Minimum per page | Comments per page |
|---|---|---|---|---|
| Douyin | [`douyin/comments`](https://silklinedata.com/endpoints/douyin/comments) | $0.12 | $0.0008 | 10 |
| Weibo | [`weibo/comments`](https://silklinedata.com/endpoints/weibo/comments) | $0.40 | $0.0025 | 10 |
| Bilibili | [`bilibili/comments`](https://silklinedata.com/endpoints/bilibili/comments) | $0.50 | $0.0030 | 10 |
| Xiaohongshu | [`xiaohongshu/comments`](https://silklinedata.com/endpoints/xiaohongshu/comments) | $1.20 | $0.0080 | 10 |

Prices as listed on 2026-12-31; the live ones are in [pricing.json](https://silklinedata.com/pricing.json). You pay for the comments returned or the page minimum, whichever is more: 200 Douyin comments in full pages cost $0.024, and a video with 3 comments costs $0.0008. All four run on trial credit.

Douyin's own open platform has a comment API too, but it only reads videos of accounts that have authorised your app ([what it gives](https://silklinedata.com/platforms/douyin/official-api)). If the videos are your own, start there.

### 用 Python 获取抖音、小红书、微博、B 站评论

抖音开放平台的评论接口只能读已授权账号自己的视频。要读任意一条公开视频的评论，传视频链接或 ID 给 `douyin/comments`，按条计费，每 1,000 条 0.12 美元；上面的脚本自动翻页，存成 Excel 能直接打开的 CSV，到条数或花费上限就停。小红书、微博、B 站换第一个参数就行：`xiaohongshu`、`weibo`、`bilibili`。加 `--replies` 会连回复一起取。

## Also

- **AI agents**: the same endpoints as an MCP server for Claude, Cursor and VS Code: [setup](https://silklinedata.com/docs/mcp) · [plugins and skills](https://silklinedata.com/docs/install)
- **Node.js**: [`npm i https://silklinedata.com/downloads/silkline-node-0.2.0.tgz`](https://silklinedata.com/docs/install)
- **Free data**: China's five hot lists in English, one CSV a day: [china-trending-daily on Kaggle](https://www.kaggle.com/datasets/datasilkline/china-trending-daily)
- [Docs](https://silklinedata.com/docs) · [Pricing](https://silklinedata.com/pricing) · [Status](https://silklinedata.com/status)

MIT licensed.

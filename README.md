# silkline

**Live data from Xiaohongshu (RedNote), Douyin, Weibo, Taobao, TikTok and 30 more platforms, in three lines of Python.**

327 endpoints on 35 platforms behind one API key: notes, videos, comments, profiles, products, reviews, hot lists. Clean JSON, paid per record, no subscription, no browser, no login of yours. Standard library only.

```bash
pip install silkline
export SILKLINE_API_KEY=slk_...   # https://silklinedata.com/keys
```

```python
from silkline import Silkline

sl = Silkline()

# what Weibo is searching for right now
for row in sl.call("weibo/hot").data[:10]:
    print(row)

# Xiaohongshu notes about sunscreen, page after page, stopping at 200 records or $0.50
for note in sl.records("xiaohongshu/search", {"keyword": "防晒霜"}, max_records=200, max_usd=0.50):
    print(note)
```

## What you get

| | |
|---|---|
| `sl.call(endpoint, params)` | One call. Returns a `Page`: `.data` (records), `.cursor` (next page, `None` at the end), `.charged_usd` |
| `sl.records(endpoint, params, max_records=, max_usd=)` | Every record across pages, with a record cap and a spending cap |
| `sl.endpoints()` | Every endpoint and its price per record (free, no key) |
| `sl.platforms()` | Every platform and its endpoint count (free, no key) |
| `sl.balance()` | Your balance (free) |

Errors raise `SilklineError` with `.status`, `.code` (`invalid_key`, `insufficient_balance`, `not_found`, ...), `.message` and `.charged_usd`. Calls that are still running (409), rate limited (429) or hit a server error are retried with the same `Idempotency-Key`, so a retried call is charged once. Failed calls are not charged.

Endpoint names are `platform/mode`. Each one's parameters, fields and price are on its page: [all platforms](https://silklinedata.com/platforms) · [Xiaohongshu](https://silklinedata.com/platforms/xiaohongshu) · [Douyin](https://silklinedata.com/platforms/douyin) · [Weibo](https://silklinedata.com/platforms/weibo) · [Taobao](https://silklinedata.com/platforms/taobao).

## Also

- **AI agents**: the same endpoints as an MCP server for Claude, Cursor and VS Code: [silklinedata/silkline-mcp](https://github.com/silklinedata/silkline-mcp)
- **Node.js**: [`npm i github:silklinedata/silkline-node`](https://github.com/silklinedata/silkline-node)
- **Free data**: China's five hot lists in English, one CSV a day: [silklinedata/china-trending-daily](https://github.com/silklinedata/china-trending-daily)
- [Docs](https://silklinedata.com/docs) · [Pricing](https://silklinedata.com/pricing) · [Status](https://silklinedata.com/status)

MIT licensed.

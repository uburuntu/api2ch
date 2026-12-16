# api2ch

[![Python Tests](https://github.com/uburuntu/api2ch/actions/workflows/tests.yml/badge.svg)](https://github.com/uburuntu/api2ch/actions/workflows/tests.yml)
[![PyPI](https://img.shields.io/pypi/v/api2ch.svg)](https://pypi.org/project/api2ch/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Read public 2ch boards, threads, posts and attachments with Python 3.11+. No login or API key. Version 2 uses HTTPX and typed Pydantic 2 models. The sync and async clients expose the same operations.

[Agent guide](llms.txt) · [1.x migration](docs/migration-2.md) · [Observed API contract](docs/api-contract.md)

## Start here

Install with `python -m pip install "api2ch>=2.1,<3"` or run `python -m pip install .` from a checkout.

```python
from api2ch import Api2ch

with Api2ch() as api:
    for summary in api.threads("pr").sorted_by_views()[:3]:
        print(summary.num, summary.display_title, summary.views)
```

Use the lightweight listing to discover a thread. Fetch the full thread once, then request only changes. The cursor is **inclusive**. Pass the last board post number plus one to avoid repeating it.

```python
import asyncio

from api2ch import Api2chAsync


async def main() -> None:
    async with Api2chAsync(timeout=15) as api:
        listing = await api.threads("hw")
        if not listing.threads:
            return
        num = listing.threads[0].num
        thread = await api.thread("hw", num)
        print(thread.op.body_text)
        cursor = thread.posts[-1].num + 1
        batch = await api.posts_after("hw", num, cursor)
        for reply in batch.posts:
            print(reply.num, reply.body_text)


asyncio.run(main())
```

## One post from a browser link

In 2.1, `api.resolve_post(url)` fetches the opener or the exact numeric anchor in one mobile GET. It accepts a string or a `ThreadLink`. A missing reply raises an API error. A post from another thread raises `Api2chValidationError`. Neither case falls back to the opener.

```python
from html import escape

from api2ch import Api2chAsync, parse_link


async def preview(api: Api2chAsync, url: str) -> tuple[str, str] | None:
    link = parse_link(url, base_url=api.api_base)
    if link is None:
        return None
    post = await api.resolve_post(link)
    return api.url_for(post), escape(post.body_text)
```

`parse_link` does no I/O. It returns `None` for an invalid link. A parsed link has `board`, `thread_id`, optional `post_id`, `target_id` (the selected post) and `is_reply`. `parse_url` still returns the 2.0 tuple without the anchor. Historical domains such as `2ch.pm` are accepted as identifiers. All reads use the configured client origin.

For a known board and post number, use `api.post(board, num)`. For an already loaded thread, use `thread.op` or `thread.get_post(num)`. The latter returns `None` for a missing post and never makes a request.

## Choose a read

| Call | Return type | Where to look |
|---|---|---|
| `boards()` | `list[Board]` | `id`, `name`, `category` and settings |
| `boards_by_types()` | `dict[str, list[Board]]` | Grouped locally by category |
| `threads(board)` | `ResponseThreads` | `.threads` contains lightweight `ThreadSummary` objects |
| `catalog(board)` | `ResponseCatalog` | `.threads` contains opening `Post` objects in activity order |
| `catalog_by_date(board)` | `ResponseCatalog` | Same shape, in creation order |
| `page(board, page=0)` | `ResponsePage` | `.threads[i].posts` contains a preview. `0` and `"index"` select the first page |
| `thread(board, thread)` | `ResponseThread` | `.posts` includes the opener and all replies |
| `thread_info(board, thread)` | `ThreadInfo` | `.num`, `.timestamp`, `.posts` (reply count) |
| `posts_after(board, thread, num)` | `ResponseThreadPostsByNum` | `.posts` for board post numbers ≥ `num` |
| `post(board, num)` | `Post` | A single post by board-wide number |
| `resolve_post(link)` | `Post` | A single opener or reply, checked against its thread |
| `download(file, destination, ...)` | `DownloadResult` | `.path`, `.bytes_written` and `.skipped` |

Board IDs use lowercase letters, digits and underscores. IDs accept positive integers or ASCII decimal strings. `Post.num` is the board-wide ID. `Post.number` is the optional position within the thread. `post.parent_id` resolves the thread ID even for an opening post.

`post.comment` can contain untrusted HTML. Use `post.body_text` for plain text. Escape user content when rendering. `post.files` is always a list. Models retain unknown fields in `model_extra` and `model_dump()`. Use `api.raw.catalog("pr")` or another named raw read for the original JSON, including nulls and envelope fields.

## Mirrors and downloads

The default origin is `https://2ch.su`. Select a mirror explicitly with `base_url`. A context manager closes its own HTTPX client. Pass `client=` to borrow an existing `httpx.Client` or `httpx.AsyncClient`. Explicit headers and timeouts apply per request, leaving the borrowed client open and its defaults intact.

```python
from pathlib import Path

from api2ch import Api2ch, File


def save_preview(file: File, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    with Api2ch(base_url="https://2ch.hk", timeout=15) as api:
        saved = api.download(file, directory, thumbnail=True, max_bytes=256 * 1024)
        return saved.path
```

Use `api.url_for(file)` or `api.url_for(file, thumbnail=True)` for validated media URLs. Invalid paths raise `ValueError` before any I/O. `post.has_files`, `file.is_image`, `file.is_video` and `file.mime_type` are metadata hints. Unknown types may have no MIME value.

Downloads stream to a temporary file alongside the destination. Existing files are skipped by default. Set `skip_if_exists=False` to replace after success. Use a trusted destination directory and set a byte limit when processing untrusted media. A mirror may redirect media to another 2ch origin.

## Errors and migration

Catch `Api2chError` for all request failures. `Api2chHTTPError.code` is an HTTP status such as 404. `Api2chUpstreamError.code` is an application code such as −31 for a missing mobile post, even on HTTP 200. `Api2chTimeoutError`, `Api2chTransportError`, `Api2chDecodeError`, `Api2chValidationError` and `Api2chDownloadError` distinguish other failures. Errors carry `.url` and `.message`.

**Breaking changes from 1.x** include the Python 3.11 minimum, HTTPX client injection, a flat list from `boards()`, nested board metadata, and explicit `api.raw` access. The old `/boards.json` and `/makaba/mobile.fcgi` operations are gone. Use `posts_after` with a board post number. The ordinal-based `thread_posts_by_post` has no v2 equivalent. See the [migration table](docs/migration-2.md).

## Development

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy api2ch
uv run pytest
uv run pytest -m integration -v
uv run python -m build
```

Plain `pytest` runs offline. The integration command makes anonymous requests and downloads temporary thumbnails. If the default host is unavailable, run `API2CH_LIVE_BASE_URL=https://2ch.hk uv run pytest -m integration -v`. The [live workflow](.github/workflows/live.yml) runs only on manual dispatch. See [release instructions](RELEASING.md).

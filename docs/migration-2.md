# Migrating from api2ch 1.x to 2.0

Use Python 3.11 or newer. Install the checkout with `python -m pip install .`. Version 2 replaces Requests, aiohttp, aiofiles and generated models with HTTPX, AnyIO and hand-written Pydantic 2 models.

| 1.x usage | 2.0 equivalent |
|---|---|
| `Api2ch(raw_results=True)` | `Api2ch()`, then `api.raw.boards()` or the corresponding named read |
| `api.session` | `api.client`, an HTTPX client. To share a pool, pass `client=` to the constructor |
| `boards()` response wrapper from `/boards.json` | Iterate `for board in api.boards()` over the mobile v2 list |
| Fixed `boards_by_types()` attributes | Iterate `api.boards_by_types().items()`, keyed by live category text |
| Flat board metadata | `api.catalog("pr").board.name`, also on pages and full threads. `threads("pr").board` remains a string |
| `thread_posts_by_num(board, thread, num)` | `posts_after(board, thread, num)`, inclusive. Old name retained as an alias |
| `single_post(board, num)` | `post(board, num)` returns a `Post` directly. Old name retained as an alias |
| `thread_posts_by_post(board, thread, ordinal)` | Removed. Fetch `thread(...).posts` and select a position locally if required |
| `Request*` objects, `api.request(...)` and `response.request` | Call the client method directly. Response models hold data only |
| `.parse_obj()` and `.dict()` | `.model_validate()` and `.model_dump()` |
| Model download methods | `api.download(file, directory)` or `await api.download(file, directory)` |
| One error type for every failure | Catch `Api2chError` or a [specific subclass](../llms.txt) |

## Incremental reads

`/makaba/mobile.fcgi` is retired. The current cursor is a board-wide post number. A full thread's `Post.number` is its one-based position and can be absent on other routes. Keep the last processed `Post.num` only after successful processing.

```python
from api2ch import Api2ch, Post


def read_updates(api: Api2ch, board: str, thread: int, last_seen: int) -> list[Post]:
    return api.posts_after(board, thread, last_seen + 1).posts
```

`thread_info(...).posts` counts replies. `thread(...).posts` is a list including the opening post. Do not use a reply count as a cursor.

## Ownership and files

Use `with Api2ch()` or `async with Api2chAsync()`. Client injection keeps caller ownership. Closing the wrapper prevents further calls even if the injected pool stays open. Async clients support both `await api.close()` and `await api.aclose()`.

The standalone `download_file` and `download_file_async` helpers also accept `client=` and `base_url=`. Use an existing directory, a new suffixless directory, or an explicit output filename with a suffix. Downloaded filenames are reduced to safe basenames. Set `thumbnail=True` to save the preview and `max_bytes=` to bound the transfer. The returned `DownloadResult` includes the final path, byte size and skip flag.

The obsolete `Response`, `NewsAbu`, `Top` and `Tag` exports and the model generation scripts have been removed. Use the public imports from `api2ch` or `api2ch.models`. Unrecognized response fields remain accessible through `model_extra`.

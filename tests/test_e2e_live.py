"""Anonymous GETs only. Run with uv run pytest -m integration -v."""

import asyncio
import inspect
import os
from pathlib import Path

import pytest
import pytest_asyncio

from api2ch import (
    API_BASE,
    Api2ch,
    Api2chAsync,
    Api2chHTTPError,
    Api2chTransportError,
    Api2chUpstreamError,
    Board,
    File,
    Post,
    ThreadLink,
    ThreadSummary,
    parse_link,
)

pytestmark = [pytest.mark.integration, pytest.mark.e2e, pytest.mark.asyncio]
ORIGIN = os.environ.get("API2CH_LIVE_BASE_URL", API_BASE).rstrip("/")
BOARDS = ("pr", "hw", "sci")
ABSENT = 2_147_483_647
THUMB_LIMIT = 256 * 1024


@pytest_asyncio.fixture(params=["sync", "async"])
async def live(request):
    if request.param == "sync":
        with Api2ch(base_url=ORIGIN) as api:
            yield api
    else:
        async with Api2chAsync(base_url=ORIGIN) as api_async:
            yield api_async


async def call(method, *args, **kwargs):
    """Run the same assertions against both real transports. Retry one gateway failure."""
    try:
        result = method(*args, **kwargs)
        return await result if inspect.isawaitable(result) else result
    except Api2chHTTPError as exc:
        if exc.code not in {502, 503, 504, 522, 524}:
            raise
        await asyncio.sleep(2)
        result = method(*args, **kwargs)
        return await result if inspect.isawaitable(result) else result


async def test_all_boards(live):
    boards = await call(live.boards)
    assert boards and all(isinstance(b, Board) and b.id and b.name for b in boards)
    assert set(BOARDS) <= {b.id for b in boards}


@pytest.mark.parametrize("board", BOARDS)
async def test_board_views(live, board):
    listing = await call(live.threads, board)
    assert listing.board == board and listing.threads
    assert all(isinstance(t, ThreadSummary) and t.num > 0 for t in listing.threads)
    for method, order in ((live.catalog, "standart"), (live.catalog_by_date, "num")):
        catalog = await call(method, board)
        assert catalog.board.id == board and catalog.filter == order
        assert catalog.threads and all(p.board == board and p.is_op for p in catalog.threads)
    for index in (0, 1):
        page = await call(live.page, board, index)
        assert page.board.id == board and page.current_page == index
        assert page.threads and all(t.posts and t.posts[0].is_op for t in page.threads)
        assert all(isinstance(p.files, list) for t in page.threads for p in t.posts)


async def discover(live, board, *, longest=False):
    summaries = (await call(live.threads, board)).threads
    # Keep incremental checks small. Longer test-board threads give more media choices.
    candidates = sorted(
        (t for t in summaries if t.posts_count >= 4),
        key=lambda t: -t.posts_count if longest else abs(t.posts_count - 25),
    )
    for item in candidates[:4]:
        try:
            thread = await call(live.thread, board, item.num)
        except Api2chHTTPError as exc:
            if exc.code == 404:  # dropped between listing and retrieval
                continue
            raise
        if len(thread.posts) >= 4:
            assert thread.current_thread == thread.posts[0].num == item.num
            assert thread.board.id == board and thread.posts[0].is_op
            return thread
    pytest.fail(f"No active multi-post thread on /{board}/")


@pytest.mark.parametrize("board", ["pr", "sci"])
async def test_thread_and_mobile_reads(live, board):
    thread = await discover(live, board)
    op = thread.posts[0]
    middle = thread.posts[len(thread.posts) // 2]
    info = await call(live.thread_info, board, op.num)
    assert info.num == op.num and info.posts >= 1
    for cursor in (op.num, middle.num):
        batch = await call(live.posts_after, board, op.num, cursor)
        assert batch.posts and batch.posts[0].num == cursor
        assert all(
            p.board == board and p.parent_id == op.num and p.num >= cursor for p in batch.posts
        )
    post = await call(live.post, board, middle.num)
    assert isinstance(post, Post) and post.num == middle.num and post.parent == op.num
    assert (await call(live.posts_after, board, op.num, ABSENT)).posts == []


async def test_resolve_live_op_and_reply(live):
    thread = await discover(live, "hw")
    op = thread.op
    reply = thread.posts[len(thread.posts) // 2]
    assert thread.get_post(reply.num) is reply
    # Historical domains are identifiers only. All reads stay on the selected mirror.
    opener = await call(live.resolve_post, f"https://2ch.pm/hw/res/{op.num}.html")
    assert opener.is_op and opener.num == op.num and opener.board == "hw"
    link = parse_link(live.url_for(reply), base_url=ORIGIN)
    assert link == ThreadLink("hw", op.num, reply.num) and link.is_reply
    resolved = await call(live.resolve_post, link)
    assert resolved.num == reply.num and resolved.parent_id == op.num
    assert live.url_for(resolved) == f"{ORIGIN}/hw/res/{op.num}.html#{reply.num}"


@pytest.mark.parametrize(
    ("name", "args", "error", "code"),
    [
        ("threads", ("noexistzzz",), Api2chHTTPError, 404),
        ("thread", ("pr", ABSENT), Api2chHTTPError, 404),
        ("thread_info", ("noexistzzz", ABSENT), Api2chUpstreamError, -2),
        ("thread_info", ("pr", ABSENT), Api2chUpstreamError, -3),
        ("post", ("pr", ABSENT), Api2chUpstreamError, -31),
        ("posts_after", ("pr", ABSENT, 1), Api2chUpstreamError, -31),
    ],
)
async def test_missing_resources(live, name, args, error, code):
    with pytest.raises(error) as caught:
        await call(getattr(live, name), *args)
    assert type(caught.value) is error
    assert caught.value.code == code and caught.value.message


def thumbnails(posts: list[Post]) -> list[File]:
    return sorted(
        (
            f
            for p in posts
            for f in p.files
            if f.nsfw is None
            and f.thumbnail.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp"))
            and (f.tn_size is None or f.tn_size <= THUMB_LIMIT)
        ),
        key=lambda f: (not f.thumbnail.startswith("/stickers/"), f.tn_size or THUMB_LIMIT),
    )


async def test_thumbnail(live, tmp_path: Path):
    thread = await discover(live, "test", longest=True)
    candidates = thumbnails(thread.posts)
    if not candidates:
        candidates = thumbnails((await call(live.catalog, "pr")).threads)
    for file in candidates[:4]:
        assert live.url_for(file, thumbnail=True) == ORIGIN + "/" + file.thumbnail.lstrip("/")
        try:
            saved = await call(live.download, file, tmp_path, thumbnail=True, max_bytes=THUMB_LIMIT)
        except Api2chHTTPError as exc:
            if exc.code == 404:
                continue
            raise
        data = saved.path.read_bytes()
        assert 0 < saved.bytes_written == len(data) <= THUMB_LIMIT
        assert data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")) or (
            data.startswith(b"RIFF") and data[8:12] == b"WEBP"
        )
        return
    pytest.fail("No downloadable thumbnail discovered")


@pytest.mark.parametrize(
    "mirror", [m for m in ("https://2ch.hk", "https://2ch.org", API_BASE) if m != ORIGIN]
)
async def test_alternate_mirror(mirror):
    try:
        async with Api2chAsync(base_url=mirror) as api:
            boards = await call(api.boards)
    except Api2chTransportError as exc:
        pytest.skip(f"{mirror} unreachable: {exc}")
    except Api2chHTTPError as exc:
        if exc.code not in {403, 451}:
            raise
        pytest.skip(f"{mirror} blocked with HTTP {exc.code}")
    assert boards and "pr" in {b.id for b in boards}

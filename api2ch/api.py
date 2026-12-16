from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Self, TypeVar

import httpx
from pydantic import JsonValue, TypeAdapter, ValidationError

from api2ch._http import Api2chValidationError, decode, origin, transport_errors
from api2ch._routes import Id, Routes, paths
from api2ch.config import API_BASE, DEFAULT_TIMEOUT, USER_AGENT
from api2ch.downloads import DownloadResult, download_file, download_file_async
from api2ch.links import ThreadLink, parse_link
from api2ch.models import (
    Board,
    File,
    Post,
    ResponseCatalog,
    ResponsePage,
    ResponseSinglePost,
    ResponseThread,
    ResponseThreadInfo,
    ResponseThreadPostsByNum,
    ResponseThreads,
    ThreadInfo,
)

T = TypeVar("T")
_boards = TypeAdapter(list[Board])


def _matches(result: object, board: str, number: int | None) -> bool:
    """Detect well-formed responses for the wrong resource without trusting a URL in JSON."""
    if isinstance(result, ResponseThreads):
        return result.board == board
    if isinstance(result, ResponseSinglePost):
        post = result.post
        return post.board == board and post.num == number and post.parent != post.num
    if isinstance(result, ResponseThreadInfo):
        return result.thread.num == number
    if isinstance(result, ResponseThreadPostsByNum):
        return all(p.board == board and p.parent_id == number for p in result.posts)
    if isinstance(result, ResponseThread):
        return (
            result.board.id == board
            and result.current_thread == number
            and bool(result.posts)
            and result.op.board == board
            and result.op.is_op
            and result.op.num == number
            and all(p.board == board and p.parent == number for p in result.posts[1:])
        )
    if isinstance(result, ResponseCatalog):
        return result.board.id == board and all(
            p.board == board and p.is_op for p in result.threads
        )
    if isinstance(result, ResponsePage):
        return result.board.id == board and all(
            p.board == board and (t.thread_num is None or p.parent_id == t.thread_num)
            for t in result.threads
            for p in t.posts
        )
    return True


def _validate(
    data: JsonValue,
    validate: Callable[[JsonValue], T],
    url: str,
    board: str | None,
    number: Id | None,
) -> T:
    try:
        result = validate(data)
    except ValidationError as error:
        raise Api2chValidationError(
            "upstream response did not match the expected schema", url=url
        ) from error
    if board is not None and not _matches(
        result, board, int(number) if number is not None else None
    ):
        raise Api2chValidationError("response does not match the requested resource", url=url)
    return result


def _group(boards: list[Board]) -> dict[str, list[Board]]:
    result: dict[str, list[Board]] = {}
    for board in boards:
        result.setdefault(board.category, []).append(board)
    return result


class _Base:
    def __init__(
        self,
        base_url: str,
        timeout: float | httpx.Timeout | None,
        headers: Mapping[str, str] | None,
        client: httpx.Client | httpx.AsyncClient | None,
    ) -> None:
        self.api_base = origin(base_url)
        self._closed = False
        self._owns_client = client is None
        self._headers = httpx.Headers({"User-Agent": USER_AGENT} if client is None else {})
        if headers:
            self._headers.update(headers)
        if timeout is None:
            timeout = client.timeout if client is not None else DEFAULT_TIMEOUT
        self._timeout = timeout

    def set_api_base(self, api_base: str) -> Self:
        self.api_base = origin(api_base)
        return self

    def reset_api_base(self) -> Self:
        return self.set_api_base(API_BASE)

    def url_for(self, resource: ThreadLink | Post | File, *, thumbnail: bool = False) -> str:
        """Build a browser or media URL on this client's current mirror without fetching it."""
        if thumbnail:
            if not isinstance(resource, File):
                raise ValueError("only files have thumbnails")
            return resource.url_thumbnail(self.api_base)
        return resource.url(self.api_base)

    def _link(self, link: str | ThreadLink) -> ThreadLink:
        if isinstance(link, ThreadLink):
            return link
        parsed = parse_link(link, base_url=self.api_base)
        if parsed is None:
            raise ValueError("expected a 2ch thread or post link")
        return parsed

    def _resolved(self, link: ThreadLink, post: Post) -> Post:
        if post.parent_id != link.thread_id:
            raise Api2chValidationError(
                "post does not belong to the linked thread",
                url=self._url(paths.post(link.board, link.target_id)),
            )
        return post

    def _url(self, path: str) -> str:
        if not path or path.startswith("//") or "://" in path or "\\" in path:
            raise ValueError("expected a relative API path")
        return f"{self.api_base}/{path.lstrip('/')}"


class Api2ch(_Base):
    """Read-only 2ch client. A supplied HTTPX client stays caller-owned."""

    def __init__(
        self,
        *,
        base_url: str = API_BASE,
        timeout: float | httpx.Timeout | None = None,
        headers: Mapping[str, str] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        super().__init__(base_url, timeout, headers, client)
        self._client = client
        self.raw = Routes(self._get_json)

    @property
    def client(self) -> httpx.Client:
        if self._closed:
            raise RuntimeError("client is closed")
        if self._client is None:
            self._client = httpx.Client(timeout=self._timeout, headers=self._headers)
        return self._client

    def close(self) -> None:
        if not self._closed and self._owns_client and self._client is not None:
            self._client.close()
        self._closed = True

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _get_json(self, path: str) -> JsonValue:
        url = self._url(path)
        with transport_errors(url):
            return decode(self.client.get(url, headers=self._headers, timeout=self._timeout))

    def _get(
        self,
        path: str,
        validate: Callable[[JsonValue], T],
        board: str | None = None,
        number: Id | None = None,
    ) -> T:
        return _validate(self._get_json(path), validate, self._url(path), board, number)

    def boards(self) -> list[Board]:
        """Return every board, including its settings and optional tags and icons."""
        return self._get(paths.boards(), _boards.validate_python)

    def boards_by_types(self) -> dict[str, list[Board]]:
        """Group boards by the server's category text."""
        return _group(self.boards())

    def threads(self, board: str) -> ResponseThreads:
        """Fetch lightweight thread summaries for discovery and sorting."""
        return self._get(paths.threads(board), ResponseThreads.model_validate, board)

    def catalog(self, board: str) -> ResponseCatalog:
        """Fetch opening posts in activity order."""
        return self._get(paths.catalog(board), ResponseCatalog.model_validate, board)

    def catalog_by_date(self, board: str) -> ResponseCatalog:
        """Fetch opening posts in creation order."""
        return self._get(paths.catalog_by_date(board), ResponseCatalog.model_validate, board)

    def page(self, board: str, page: Id = 0) -> ResponsePage:
        """Fetch thread previews. Both 0 and 'index' select the first page."""
        return self._get(paths.page(board, page), ResponsePage.model_validate, board)

    def thread(self, board: str, thread: Id) -> ResponseThread:
        """Fetch a full thread, including the opening post at .posts[0]."""
        return self._get(paths.thread(board, thread), ResponseThread.model_validate, board, thread)

    def thread_info(self, board: str, thread: Id) -> ThreadInfo:
        """Fetch the thread number, timestamp and reply count."""
        result = self._get(
            paths.thread_info(board, thread), ResponseThreadInfo.model_validate, board, thread
        )
        return result.thread

    def posts_after(self, board: str, thread: Id, num: Id) -> ResponseThreadPostsByNum:
        """Fetch posts with board post number >= num. Poll from last.num + 1."""
        return self._get(
            paths.posts_after(board, thread, num),
            ResponseThreadPostsByNum.model_validate,
            board,
            thread,
        )

    def post(self, board: str, num: Id) -> Post:
        """Fetch one post by its board-wide number."""
        result = self._get(paths.post(board, num), ResponseSinglePost.model_validate, board, num)
        return result.post

    def resolve_post(self, link: str | ThreadLink) -> Post:
        """Fetch the exact linked post or opener with one mobile GET, using this mirror."""
        target = self._link(link)
        return self._resolved(target, self.post(target.board, target.target_id))

    def download(
        self,
        file: File,
        destination: str | Path | None = None,
        *,
        thumbnail: bool = False,
        max_bytes: int | None = None,
        skip_if_exists: bool = True,
    ) -> DownloadResult:
        """Stream an attachment using this client's mirror, headers and timeout."""
        return download_file(
            file,
            destination,
            base_url=self.api_base,
            client=self.client,
            thumbnail=thumbnail,
            max_bytes=max_bytes,
            skip_if_exists=skip_if_exists,
            headers=self._headers,
            timeout=self._timeout,
        )

    thread_posts_by_num = posts_after
    single_post = post


class Api2chAsync(_Base):
    """Read-only 2ch client. A supplied HTTPX client stays caller-owned."""

    def __init__(
        self,
        *,
        base_url: str = API_BASE,
        timeout: float | httpx.Timeout | None = None,
        headers: Mapping[str, str] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(base_url, timeout, headers, client)
        self._client = client
        self.raw = Routes(self._get_json)

    @property
    def client(self) -> httpx.AsyncClient:
        if self._closed:
            raise RuntimeError("client is closed")
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout, headers=self._headers)
        return self._client

    async def close(self) -> None:
        if not self._closed and self._owns_client and self._client is not None:
            await self._client.aclose()
        self._closed = True

    aclose = close

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def _get_json(self, path: str) -> JsonValue:
        url = self._url(path)
        with transport_errors(url):
            return decode(await self.client.get(url, headers=self._headers, timeout=self._timeout))

    async def _get(
        self,
        path: str,
        validate: Callable[[JsonValue], T],
        board: str | None = None,
        number: Id | None = None,
    ) -> T:
        return _validate(await self._get_json(path), validate, self._url(path), board, number)

    async def boards(self) -> list[Board]:
        """Return every board, including its settings and optional tags and icons."""
        return await self._get(paths.boards(), _boards.validate_python)

    async def boards_by_types(self) -> dict[str, list[Board]]:
        """Group boards by the server's category text."""
        return _group(await self.boards())

    async def threads(self, board: str) -> ResponseThreads:
        """Fetch lightweight thread summaries for discovery and sorting."""
        return await self._get(paths.threads(board), ResponseThreads.model_validate, board)

    async def catalog(self, board: str) -> ResponseCatalog:
        """Fetch opening posts in activity order."""
        return await self._get(paths.catalog(board), ResponseCatalog.model_validate, board)

    async def catalog_by_date(self, board: str) -> ResponseCatalog:
        """Fetch opening posts in creation order."""
        return await self._get(paths.catalog_by_date(board), ResponseCatalog.model_validate, board)

    async def page(self, board: str, page: Id = 0) -> ResponsePage:
        """Fetch thread previews. Both 0 and 'index' select the first page."""
        return await self._get(paths.page(board, page), ResponsePage.model_validate, board)

    async def thread(self, board: str, thread: Id) -> ResponseThread:
        """Fetch a full thread, including the opening post at .posts[0]."""
        return await self._get(
            paths.thread(board, thread), ResponseThread.model_validate, board, thread
        )

    async def thread_info(self, board: str, thread: Id) -> ThreadInfo:
        """Fetch the thread number, timestamp and reply count."""
        result = await self._get(
            paths.thread_info(board, thread), ResponseThreadInfo.model_validate, board, thread
        )
        return result.thread

    async def posts_after(self, board: str, thread: Id, num: Id) -> ResponseThreadPostsByNum:
        """Fetch posts with board post number >= num. Poll from last.num + 1."""
        return await self._get(
            paths.posts_after(board, thread, num),
            ResponseThreadPostsByNum.model_validate,
            board,
            thread,
        )

    async def post(self, board: str, num: Id) -> Post:
        """Fetch one post by its board-wide number."""
        result = await self._get(
            paths.post(board, num), ResponseSinglePost.model_validate, board, num
        )
        return result.post

    async def resolve_post(self, link: str | ThreadLink) -> Post:
        """Fetch the exact linked post or opener with one mobile GET, using this mirror."""
        target = self._link(link)
        return self._resolved(target, await self.post(target.board, target.target_id))

    async def download(
        self,
        file: File,
        destination: str | Path | None = None,
        *,
        thumbnail: bool = False,
        max_bytes: int | None = None,
        skip_if_exists: bool = True,
    ) -> DownloadResult:
        """Stream an attachment using this client's mirror, headers and timeout."""
        return await download_file_async(
            file,
            destination,
            base_url=self.api_base,
            client=self.client,
            thumbnail=thumbnail,
            max_bytes=max_bytes,
            skip_if_exists=skip_if_exists,
            headers=self._headers,
            timeout=self._timeout,
        )

    thread_posts_by_num = posts_after
    single_post = post

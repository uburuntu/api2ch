from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Self, TypeVar

import httpx
from pydantic import JsonValue, TypeAdapter, ValidationError

from api2ch._http import Api2chValidationError, decode, origin, transport_errors
from api2ch._routes import Id, Routes, paths
from api2ch.config import API_BASE, DEFAULT_TIMEOUT, USER_AGENT
from api2ch.downloads import DownloadResult, download_file, download_file_async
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


def _validate(data: JsonValue, validate: Callable[[JsonValue], T], url: str) -> T:
    try:
        return validate(data)
    except ValidationError as error:
        raise Api2chValidationError(
            "upstream response did not match the expected schema", url=url
        ) from error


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

    def _get(self, path: str, validate: Callable[[JsonValue], T]) -> T:
        return _validate(self._get_json(path), validate, self._url(path))

    def boards(self) -> list[Board]:
        """Return every board, including its settings and optional tags and icons."""
        return self._get(paths.boards(), _boards.validate_python)

    def boards_by_types(self) -> dict[str, list[Board]]:
        """Group boards by the server's category text."""
        return _group(self.boards())

    def threads(self, board: str) -> ResponseThreads:
        """Fetch lightweight thread summaries for discovery and sorting."""
        return self._get(paths.threads(board), ResponseThreads.model_validate)

    def catalog(self, board: str) -> ResponseCatalog:
        """Fetch opening posts in activity order."""
        return self._get(paths.catalog(board), ResponseCatalog.model_validate)

    def catalog_by_date(self, board: str) -> ResponseCatalog:
        """Fetch opening posts in creation order."""
        return self._get(paths.catalog_by_date(board), ResponseCatalog.model_validate)

    def page(self, board: str, page: Id = 0) -> ResponsePage:
        """Fetch thread previews. Both 0 and 'index' select the first page."""
        return self._get(paths.page(board, page), ResponsePage.model_validate)

    def thread(self, board: str, thread: Id) -> ResponseThread:
        """Fetch a full thread, including the opening post at .posts[0]."""
        return self._get(paths.thread(board, thread), ResponseThread.model_validate)

    def thread_info(self, board: str, thread: Id) -> ThreadInfo:
        """Fetch the thread number, timestamp and reply count."""
        result = self._get(paths.thread_info(board, thread), ResponseThreadInfo.model_validate)
        return result.thread

    def posts_after(self, board: str, thread: Id, num: Id) -> ResponseThreadPostsByNum:
        """Fetch posts with board post number >= num. Poll from last.num + 1."""
        return self._get(
            paths.posts_after(board, thread, num), ResponseThreadPostsByNum.model_validate
        )

    def post(self, board: str, num: Id) -> Post:
        """Fetch one post by its board-wide number."""
        result = self._get(paths.post(board, num), ResponseSinglePost.model_validate)
        return result.post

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

    async def _get(self, path: str, validate: Callable[[JsonValue], T]) -> T:
        return _validate(await self._get_json(path), validate, self._url(path))

    async def boards(self) -> list[Board]:
        """Return every board, including its settings and optional tags and icons."""
        return await self._get(paths.boards(), _boards.validate_python)

    async def boards_by_types(self) -> dict[str, list[Board]]:
        """Group boards by the server's category text."""
        return _group(await self.boards())

    async def threads(self, board: str) -> ResponseThreads:
        """Fetch lightweight thread summaries for discovery and sorting."""
        return await self._get(paths.threads(board), ResponseThreads.model_validate)

    async def catalog(self, board: str) -> ResponseCatalog:
        """Fetch opening posts in activity order."""
        return await self._get(paths.catalog(board), ResponseCatalog.model_validate)

    async def catalog_by_date(self, board: str) -> ResponseCatalog:
        """Fetch opening posts in creation order."""
        return await self._get(paths.catalog_by_date(board), ResponseCatalog.model_validate)

    async def page(self, board: str, page: Id = 0) -> ResponsePage:
        """Fetch thread previews. Both 0 and 'index' select the first page."""
        return await self._get(paths.page(board, page), ResponsePage.model_validate)

    async def thread(self, board: str, thread: Id) -> ResponseThread:
        """Fetch a full thread, including the opening post at .posts[0]."""
        return await self._get(paths.thread(board, thread), ResponseThread.model_validate)

    async def thread_info(self, board: str, thread: Id) -> ThreadInfo:
        """Fetch the thread number, timestamp and reply count."""
        result = await self._get(
            paths.thread_info(board, thread), ResponseThreadInfo.model_validate
        )
        return result.thread

    async def posts_after(self, board: str, thread: Id, num: Id) -> ResponseThreadPostsByNum:
        """Fetch posts with board post number >= num. Poll from last.num + 1."""
        return await self._get(
            paths.posts_after(board, thread, num), ResponseThreadPostsByNum.model_validate
        )

    async def post(self, board: str, num: Id) -> Post:
        """Fetch one post by its board-wide number."""
        result = await self._get(paths.post(board, num), ResponseSinglePost.model_validate)
        return result.post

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

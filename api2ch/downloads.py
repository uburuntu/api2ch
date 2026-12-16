import os
import re
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO

import anyio
import httpx

from api2ch._http import Api2chDownloadError, check_status, origin, transport_errors
from api2ch.config import API_BASE, DEFAULT_TIMEOUT, USER_AGENT, api_mirrors, downloads_dir
from api2ch.models.file import File


@dataclass(frozen=True, slots=True)
class DownloadResult:
    path: Path
    bytes_written: int
    skipped: bool = False


def _safe_name(value: str) -> str:
    name = PurePosixPath(value.replace("\\", "/")).name
    if (
        not name.strip(" .")
        or name.endswith((" ", "."))
        or re.search(r'[\x00-\x1f<>:"|?*]', name)
        or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", name.split(".")[0], re.I)
    ):
        raise ValueError("remote file has no safe filename")
    return name


def _prepare(
    file: File,
    destination: str | Path | None,
    base_url: str,
    thumbnail: bool,
    max_bytes: int | None,
) -> tuple[str, Path]:
    if max_bytes is not None and (type(max_bytes) is not int or max_bytes <= 0):
        raise ValueError("max_bytes must be a positive integer")
    path = file.thumbnail if thumbnail else file.path
    if not re.fullmatch(r"/?[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", path) or any(
        segment in {".", ".."} for segment in path.split("/")
    ):
        raise ValueError("unsafe remote file path")
    url = f"{origin(base_url)}/{path.lstrip('/')}"
    target = Path(destination) if destination is not None else downloads_dir
    if target.is_symlink():
        raise ValueError("refusing a symlink destination")
    if target.is_dir() or (not target.exists() and not target.suffix):
        target /= _safe_name(path if thumbnail else file.original_name)
    if target.is_symlink():
        raise ValueError("refusing a symlink destination")
    target.parent.mkdir(parents=True, exist_ok=True)
    return url, target


def _existing(target: Path) -> DownloadResult:
    if target.is_symlink() or not target.is_file():
        raise ValueError("destination must be a regular file")
    return DownloadResult(target, target.stat().st_size, skipped=True)


@contextmanager
def _temporary(target: Path) -> Iterator[tuple[Path, BinaryIO]]:
    descriptor, name = tempfile.mkstemp(suffix=".part", dir=target.parent)
    path = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            yield path, stream
    finally:
        path.unlink(missing_ok=True)


def _publish(path: Path, target: Path, size: int, skip_if_exists: bool) -> DownloadResult:
    if skip_if_exists:
        # Another download may have completed since the initial existence check.
        try:
            os.link(path, target)
        except FileExistsError:
            return _existing(target)
    else:
        path.replace(target)
    return DownloadResult(target, size)


def _check_size(size: int, limit: int | None, url: httpx.URL) -> None:
    if limit is not None and size > limit:
        raise Api2chDownloadError(f"download exceeds {limit} bytes", url=str(url))


def _redirect(response: httpx.Response) -> httpx.Request | None:
    """Allow a single mirror redirect without forwarding client credentials."""
    following = response.next_request
    if following is None:
        check_status(response)
        return None
    url = following.url
    new_origin = str(url.copy_with(path="/", query=None, fragment=None)).rstrip("/")
    if (
        str(response.url.copy_with(path="/")).rstrip("/") not in api_mirrors
        or new_origin not in api_mirrors
        or url == response.url
        or url.raw_path != response.url.raw_path
    ):
        raise Api2chDownloadError("unexpected media redirect", url=str(response.url))
    return httpx.Request("GET", url, extensions={"timeout": response.request.extensions["timeout"]})


def download_file(
    file: File,
    destination: str | Path | None = None,
    *,
    base_url: str = API_BASE,
    thumbnail: bool = False,
    max_bytes: int | None = None,
    skip_if_exists: bool = True,
    client: httpx.Client | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float | httpx.Timeout | None = None,
) -> DownloadResult:
    """Atomically save a file or thumbnail, optionally bounding the decoded bytes."""
    url, target = _prepare(file, destination, base_url, thumbnail, max_bytes)
    if skip_if_exists and target.exists():
        return _existing(target)
    context = (
        nullcontext(client)
        if client is not None
        else httpx.Client(timeout=DEFAULT_TIMEOUT, headers={"User-Agent": USER_AGENT})
    )
    with context as active, transport_errors(url), _temporary(target) as (path, stream):
        request = active.build_request(
            "GET", url, headers=headers, timeout=active.timeout if timeout is None else timeout
        )
        size = 0
        for attempt in range(2):
            response = active.send(
                request,
                stream=True,
                follow_redirects=False,
                auth=None if attempt else httpx.USE_CLIENT_DEFAULT,
            )
            try:
                following = _redirect(response)
                if following is not None:
                    request = following
                    continue
                for chunk in response.iter_bytes(chunk_size=min(65536, max_bytes or 65536)):
                    _check_size(size + len(chunk), max_bytes, response.url)
                    size += stream.write(chunk)
                break
            finally:
                response.close()
        else:
            raise Api2chDownloadError("too many redirects", url=url)
        stream.close()
        return _publish(path, target, size, skip_if_exists)


async def download_file_async(
    file: File,
    destination: str | Path | None = None,
    *,
    base_url: str = API_BASE,
    thumbnail: bool = False,
    max_bytes: int | None = None,
    skip_if_exists: bool = True,
    client: httpx.AsyncClient | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float | httpx.Timeout | None = None,
) -> DownloadResult:
    """Atomically save a file or thumbnail, optionally bounding the decoded bytes."""
    url, target = _prepare(file, destination, base_url, thumbnail, max_bytes)
    if skip_if_exists and target.exists():
        return _existing(target)
    context = (
        nullcontext(client)
        if client is not None
        else httpx.AsyncClient(timeout=DEFAULT_TIMEOUT, headers={"User-Agent": USER_AGENT})
    )
    async with context as active:
        with transport_errors(url), _temporary(target) as (path, stream):
            request = active.build_request(
                "GET", url, headers=headers, timeout=active.timeout if timeout is None else timeout
            )
            size = 0
            for attempt in range(2):
                response = await active.send(
                    request,
                    stream=True,
                    follow_redirects=False,
                    auth=None if attempt else httpx.USE_CLIENT_DEFAULT,
                )
                try:
                    following = _redirect(response)
                    if following is not None:
                        request = following
                        continue
                    async for chunk in response.aiter_bytes(
                        chunk_size=min(65536, max_bytes or 65536)
                    ):
                        _check_size(size + len(chunk), max_bytes, response.url)
                        size += await anyio.to_thread.run_sync(stream.write, chunk)
                    break
                finally:
                    await response.aclose()
            else:
                raise Api2chDownloadError("too many redirects", url=url)
            await anyio.to_thread.run_sync(stream.close)
            return await anyio.to_thread.run_sync(_publish, path, target, size, skip_if_exists)

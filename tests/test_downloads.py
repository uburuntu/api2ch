from pathlib import Path

import httpx
import pytest

from api2ch import (
    Api2ch,
    Api2chAsync,
    Api2chDownloadError,
    Api2chHTTPError,
    Api2chTransportError,
    download_file,
    download_file_async,
    download_thread_media,
)
from api2ch.models.file import File


def _file() -> File:
    return File(
        name="100.png",
        fullname="../safe.png",
        path="/pr/src/100.png",
        thumbnail="/pr/thumb/100s.png",
        type=1,
        size=1,
        width=1,
        height=1,
        tn_width=1,
        tn_height=1,
    )


def test_sync_download_is_atomic_and_skippable(tmp_path: Path) -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"data"))
    )
    with client:
        first = download_file(_file(), tmp_path, client=client)
        second = download_file(_file(), tmp_path, client=client)
    assert first.path == tmp_path / "safe.png"
    assert first.path.read_bytes() == b"data"
    assert second.skipped is True
    assert not list(tmp_path.glob("*.part"))


@pytest.mark.asyncio
async def test_async_download(tmp_path: Path) -> None:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"async"))
    )
    async with client:
        result = await download_file_async(_file(), tmp_path / "named.bin", client=client)
    assert result.path.read_bytes() == b"async"


@pytest.mark.parametrize("name", ["..", ".", "/", "NUL.txt", r"dir\..", "name:stream", "bad\0.png"])
def test_unsafe_filename(name, tmp_path):
    with pytest.raises(ValueError, match="filename"):
        download_file(_file().model_copy(update={"fullname": name}), tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "path",
    [
        "../bad",
        "/%2e%2e/secret",
        "/a/../b",
        "//other/a",
        "https://other/a",
        "/a?x=1",
        r"foo\bar",
        "",
    ],
)
def test_unsafe_remote_path(path, tmp_path):
    with pytest.raises(ValueError, match="path"):
        download_file(_file().model_copy(update={"path": path}), tmp_path)
    assert not list(tmp_path.iterdir())


def test_symlink_is_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.write_bytes(b"untouched")
    try:
        (tmp_path / "safe.png").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="symlink"):
        download_file(_file(), tmp_path, skip_if_exists=False)
    assert outside.read_bytes() == b"untouched"


@pytest.mark.asyncio
async def test_mirror_redirect_and_headers(tmp_path):
    def redirect(request):
        assert request.url.path == "/pr/thumb/100s.png"
        assert request.extensions["timeout"]["read"] == 7
        if request.url.host == "2ch.hk":
            assert request.headers["X-Custom"] == "secret"
            return httpx.Response(301, headers={"Location": "https://2ch.su/pr/thumb/100s.png"})
        assert request.url.host == "2ch.su"
        assert "X-Custom" not in request.headers and "Authorization" not in request.headers
        return httpx.Response(200, content=b"image")

    options = dict(base_url="https://2ch.hk", timeout=7, headers={"X-Custom": "secret"})
    with httpx.Client(transport=httpx.MockTransport(redirect), auth=("a", "b")) as client:
        with Api2ch(client=client, **options) as api:
            result = api.download(_file(), tmp_path, thumbnail=True, max_bytes=5)
        assert result.path == tmp_path / "100s.png" and result.bytes_written == 5
        assert not client.is_closed
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(redirect), auth=("a", "b")
    ) as client:
        async with Api2chAsync(client=client, **options) as api:
            assert (await api.download(_file(), tmp_path, thumbnail=True)).skipped
            saved = await api.download(_file(), tmp_path, thumbnail=True, skip_if_exists=False)
        assert saved.path.read_bytes() == b"image" and not client.is_closed


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/pr/src/100.png",
        "http://2ch.hk/pr/src/100.png",
        "https://2ch.hk/another.png",
    ],
)
def test_unsafe_redirect(url, tmp_path):
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(302, headers={"Location": url})),
        follow_redirects=True,
    ) as client:
        with pytest.raises(Api2chDownloadError):
            download_file(_file(), tmp_path, client=client)
    assert not list(tmp_path.iterdir())


class BrokenStream(httpx.SyncByteStream, httpx.AsyncByteStream):
    def __iter__(self):
        yield b"x" * 65536
        raise httpx.ReadError("interrupted")

    async def __aiter__(self):
        for chunk in self:
            yield chunk


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "error"),
    [
        ("oversize", Api2chDownloadError),
        ("missing", Api2chHTTPError),
        ("interrupted", Api2chTransportError),
    ],
)
async def test_failure_preserves_target(mode, error, tmp_path):
    def respond(request):
        if mode == "oversize":
            return httpx.Response(200, content=b"x" * 65537)
        if mode == "missing":
            return httpx.Response(404)
        return httpx.Response(200, stream=BrokenStream())

    target = tmp_path / "existing.bin"
    target.write_bytes(b"old")
    options = dict(skip_if_exists=False, max_bytes=65536)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(error):
            download_file(_file(), target, client=client, **options)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(error):
            await download_file_async(_file(), target, client=client, **options)
    assert list(tmp_path.iterdir()) == [target] and target.read_bytes() == b"old"


def test_concurrent_writer_wins_when_skipping(tmp_path):
    def respond(request):
        (tmp_path / "safe.png").write_bytes(b"other writer")
        return httpx.Response(200, content=b"ours")

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = download_file(_file(), tmp_path, client=client)
    assert result.skipped and result.path.read_bytes() == b"other writer"


def test_thread_download_uses_selected_mirror(handler, tmp_path, monkeypatch):
    def respond(request):
        assert request.url.host == "2ch.org"
        if request.url.path.endswith(".webp"):
            return httpx.Response(200, content=b"media")
        return handler(request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr("api2ch.helpers.Api2ch", lambda **kw: Api2ch(client=client, **kw))
        result = download_thread_media("https://2ch.org/pr/res/100.html", tmp_path)
    assert result.bytes_written == 5 and len(result.files) == 1
    with pytest.raises(ValueError):
        download_thread_media("https://other.org/pr/res/100.html", tmp_path)


@pytest.mark.parametrize("limit", [0, -1, True])
def test_invalid_size_limit(tmp_path, limit):
    with pytest.raises(ValueError, match="max_bytes"):
        download_file(_file(), tmp_path, max_bytes=limit)


@pytest.mark.asyncio
async def test_repeated_redirect_is_blocked(tmp_path):
    def respond(request):
        host = "2ch.hk" if request.url.host == "2ch.su" else "2ch.su"
        return httpx.Response(301, headers={"Location": f"https://{host}/pr/src/100.png"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(Api2chDownloadError):
            download_file(_file(), tmp_path, client=client)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(Api2chDownloadError):
            await download_file_async(_file(), tmp_path, client=client)
    assert not list(tmp_path.iterdir())

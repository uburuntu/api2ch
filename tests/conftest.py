import json
import socket
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from api2ch import Api2ch, Api2chAsync


@pytest.fixture(autouse=True)
def offline_by_default(request, monkeypatch):
    if request.node.get_closest_marker("integration") is not None:
        return

    connect = socket.socket.connect

    def local_only(sock, address):
        # The Windows asyncio event loop builds its wakeup socket pair over TCP.
        if isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}:
            return connect(sock, address)
        pytest.fail("network access from an offline test")

    monkeypatch.setattr(socket.socket, "connect", local_only)


@pytest.fixture
def wire() -> dict:
    path = Path(__file__).parent / "fixtures" / "current_api.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def routes(wire):
    board = {**wire["board"], "future_setting": True}
    op = {**wire["post"], "files": [wire["file"]]}
    posts = [
        op,
        {**wire["post"], "num": 110, "number": 2, "parent": 100},
        {**wire["post"], "num": 122, "number": 3, "parent": 100},
    ]
    mobile = [{k: v for k, v in p.items() if k != "number"} for p in posts]
    preview = {**mobile[0], "files_count": 1, "posts_count": 2}
    catalog = {**wire["catalog"], "board": board, "threads": [preview]}
    page = {
        **wire["page"],
        "board": board,
        "threads": [
            {"thread_num": 100, "files_count": 1, "posts_count": 2, "posts": [preview, *mobile[1:]]}
        ],
    }
    return {
        "/api/mobile/v2/boards": [board],
        "/pr/threads.json": {"board": "pr", "threads": [wire["summary"]]},
        "/pr/catalog.json": catalog,
        "/pr/catalog_num.json": {**catalog, "filter": "num"},
        "/pr/index.json": page,
        "/pr/1.json": {**page, "current_page": 1},
        "/pr/res/100.json": {**wire["thread"], "board": board, "threads": [{"posts": posts}]},
        "/api/mobile/v2/info/pr/100": {
            "result": 1,
            "thread": {"num": 100, "timestamp": 1700000000, "posts": 2},
        },
        "/api/mobile/v2/after/pr/100/100": {"result": 1, "unique_posters": 2, "posts": mobile},
        "/api/mobile/v2/after/pr/100/110": {"result": 1, "unique_posters": 2, "posts": mobile[1:]},
        "/api/mobile/v2/after/pr/100/123": {"result": 1, "unique_posters": 2, "posts": []},
        "/api/mobile/v2/post/pr/100": {"result": 1, "post": mobile[0]},
        "/api/mobile/v2/post/pr/110": {"result": 1, "post": mobile[1]},
        "/api/mobile/v2/info/missing/1": wire["no_board"],
        "/api/mobile/v2/info/pr/1": wire["no_thread"],
        "/api/mobile/v2/post/pr/1": wire["no_post"],
        "/api/mobile/v2/after/pr/1/1": wire["no_post"],
    }


@pytest.fixture
def handler(routes):
    def response(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        path = request.url.path
        if path not in routes:
            return httpx.Response(404, text="<html>Not found</html>")
        return httpx.Response(200, json=routes[path])

    return response


@pytest.fixture
def api(handler):
    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        Api2ch(client=client) as api,
    ):
        yield api


@pytest_asyncio.fixture
async def api_async(handler):
    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client,
        Api2chAsync(client=client) as api,
    ):
        yield api

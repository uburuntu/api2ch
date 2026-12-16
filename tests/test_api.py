import httpx
import pytest
from pydantic import ValidationError

from api2ch import (
    API_BASE,
    Api2ch,
    Api2chAsync,
    Api2chDecodeError,
    Api2chHTTPError,
    Api2chTimeoutError,
    Api2chTransportError,
    Api2chUpstreamError,
    Api2chValidationError,
    FileType,
)


def test_current_endpoints(api: Api2ch):
    board = api.boards()[0]
    assert board.id == "pr" and board.icons[0].num == 1
    assert api.boards_by_types() == {"Technology": [board]}
    assert api.threads("pr").sorted_by_views()[0].num == 100
    catalog = api.catalog("pr")
    assert catalog.board.id == "pr" and catalog.filter == "standart"
    assert catalog.threads[0].files[0].type == FileType.webp
    assert api.catalog_by_date("pr").filter == "num"
    assert api.page("pr").threads[0].posts[1].files == []
    assert api.page("pr", 1).current_page == 1
    thread = api.thread("pr", "100")
    assert thread.posts[0].body_text == "Fixture\nbody"
    assert thread.posts[0].is_op and not thread.posts[1].is_op
    assert thread.posts[1].parent_id == 100 and thread.posts[1].number == 2
    assert api.thread_info("pr", 100).posts == 2
    assert [p.num for p in api.posts_after("pr", 100, 110).posts] == [110, 122]
    assert api.thread_posts_by_num("pr", 100, 123).posts == []
    assert api.single_post("pr", 110).parent == 100
    assert api.post("pr", 100).num == 100


@pytest.mark.parametrize("page", ["index", 0, "0", "00"])
def test_zero_is_index(api, page):
    assert api.page("pr", page).current_page == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "args", "path"),
    [
        ("boards", (), "/api/mobile/v2/boards"),
        ("threads", ("pr",), "/pr/threads.json"),
        ("catalog", ("pr",), "/pr/catalog.json"),
        ("catalog_by_date", ("pr",), "/pr/catalog_num.json"),
        ("page", ("pr", 0), "/pr/index.json"),
        ("page", ("pr", "1"), "/pr/1.json"),
        ("thread", ("pr", 100), "/pr/res/100.json"),
        ("thread_info", ("pr", "100"), "/api/mobile/v2/info/pr/100"),
        ("posts_after", ("pr", 100, 110), "/api/mobile/v2/after/pr/100/110"),
        ("post", ("pr", 110), "/api/mobile/v2/post/pr/110"),
    ],
)
async def test_raw_parity(api, api_async, routes, method, args, path):
    assert getattr(api.raw, method)(*args) == routes[path]
    assert await getattr(api_async.raw, method)(*args) == routes[path]
    assert api.raw.get(path) == await api_async.raw.get(path.lstrip("/"))
    assert getattr(api, method)(*args) == await getattr(api_async, method)(*args)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "args", "error", "code"),
    [
        ("threads", ("missing",), Api2chHTTPError, 404),
        ("thread", ("pr", 1), Api2chHTTPError, 404),
        ("thread_info", ("missing", 1), Api2chUpstreamError, -2),
        ("thread_info", ("pr", 1), Api2chUpstreamError, -3),
        ("post", ("pr", 1), Api2chUpstreamError, -31),
        ("posts_after", ("pr", 1, 1), Api2chUpstreamError, -31),
    ],
)
async def test_errors(api, api_async, method, args, error, code):
    for sync, asynchronous in ((api, api_async), (api.raw, api_async.raw)):
        with pytest.raises(error) as a:
            getattr(sync, method)(*args)
        with pytest.raises(error) as b:
            await getattr(asynchronous, method)(*args)
        assert type(a.value) is type(b.value) is error
        assert a.value.code == b.value.code == code
        assert a.value.url == b.value.url and a.value.url.startswith(API_BASE)
        assert a.value.message == b.value.reason == str(a.value)


@pytest.mark.parametrize(
    ("payload", "error", "code"),
    [
        (b"<html>", Api2chDecodeError, None),
        (b'{"result":0,"error":{"message":"gone","code":"-3"}}', Api2chUpstreamError, -3),
        (b'{"result":"0","error":"missing"}', Api2chUpstreamError, None),
        (b'{"result":0}', Api2chUpstreamError, None),
        (b'{"result":1,"post":null}', Api2chValidationError, None),
        (b'{"result":1}', Api2chValidationError, None),
        (b'{"result":1,"post":{"num":"abc"}}', Api2chValidationError, None),
        (httpx.ConnectError("offline"), Api2chTransportError, None),
        (httpx.ReadTimeout("timeout"), Api2chTimeoutError, None),
    ],
)
@pytest.mark.asyncio
async def test_error_translation(payload, error, code):
    def respond(request):
        if isinstance(payload, Exception):
            raise payload
        return httpx.Response(200, content=payload)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(error) as sync:
            Api2ch(client=client).post("pr", 1)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(error) as asynchronous:
            await Api2chAsync(client=client).post("pr", 1)
    for exc in (sync.value, asynchronous.value):
        assert type(exc) is error and exc.code == code
        assert exc.url == API_BASE + "/api/mobile/v2/post/pr/1"
        if error is Api2chValidationError:
            assert isinstance(exc.__cause__, ValidationError)


@pytest.mark.parametrize(
    "bad", [True, False, -1, 1.5, None, "", " 3", "1_2", "+1", "1/2", "\uff13"]
)
def test_invalid_numbers(api, bad):
    for fn, args in [
        (api.page, ("pr", bad)),
        (api.raw.post, ("pr", bad)),
        (api.posts_after, ("pr", 1, bad)),
        (api.thread_info, ("pr", bad)),
    ]:
        with pytest.raises(ValueError):
            fn(*args)
    with pytest.raises(ValueError):
        api.thread("pr", 0)


@pytest.mark.parametrize("bad", ["", "../pr", "pr/", "a b", "pr?x", "pr#1", "PR", None])
def test_invalid_board(api, bad):
    with pytest.raises(ValueError):
        api.threads(bad)


@pytest.mark.parametrize(
    "url",
    [
        "2ch.su",
        "file:///tmp",
        "https://user:pass@2ch.hk",
        "https://example.org/path",
        "https://2ch.hk?x=1",
        "https://2ch.hk#bad",
        "https://2ch.hk:bad",
    ],
)
def test_invalid_base(url):
    with pytest.raises(ValueError):
        Api2ch(base_url=url)


@pytest.mark.parametrize("path", ["", "https://example.com", "//elsewhere", r"\bad"])
def test_invalid_raw(api, path):
    with pytest.raises(ValueError):
        api.raw.get(path)


def test_injection_and_overrides(handler):
    def respond(request):
        assert request.headers["X-Caller"] == "one" and request.headers["X-Extra"] == "two"
        assert request.url.host == "2ch.org"
        assert request.extensions["timeout"]["read"] == 7
        return handler(request)

    with httpx.Client(
        transport=httpx.MockTransport(respond), headers={"X-Caller": "one"}
    ) as client:
        with Api2ch(client=client, timeout=7, headers={"X-Extra": "two"}) as api:
            assert api.set_api_base("https://2ch.org/").boards()
            assert api.reset_api_base().api_base == API_BASE
        api.close()
        assert not client.is_closed and "X-Extra" not in client.headers
        with pytest.raises(RuntimeError):
            api.boards()


def test_owned_lifecycle():
    api = Api2ch()
    api.close()
    assert api._client is None
    with Api2ch() as api:
        client = api.client
    assert client.is_closed

import httpx
import pytest

from api2ch import (
    Api2ch,
    Api2chAsync,
    Api2chUpstreamError,
    Api2chValidationError,
    File,
    FileType,
    ThreadLink,
    parse_link,
    parse_url,
)


@pytest.mark.parametrize(
    "host",
    [
        "2ch.su",
        "2ch.hk",
        "2ch.org",
        "beta.2ch.hk",
        "2ch.pm",
        "2ch.re",
        "2ch.tf",
        "2ch.wf",
        "2ch.yt",
        "2-ch.so",
    ],
)
def test_thread_and_reply_urls(host):
    url = f"http://{host}/new_board/res/100.html"
    op = parse_link(url)
    assert op == ThreadLink("new_board", 100)
    assert op.target_id == 100 and op.post_id is None and not op.is_reply
    explicit = parse_link(url + "#100")
    assert explicit.post_id == 100 and not explicit.is_reply
    reply = parse_link(url + "/?ref=test#110")
    assert reply == ThreadLink("new_board", 100, 110)
    assert reply.target_id == 110 and reply.is_reply
    assert parse_url(url + "#anything") == (True, "new_board", 100)


@pytest.mark.parametrize(
    "url",
    [
        "https://2ch.hk.evil.invalid/pr/res/100.html",
        "https://user@2ch.hk/pr/res/100.html",
        "https://2ch.hk:123/pr/res/100.html",
        "https://[",
        "ftp://2ch.hk/pr/res/100.html",
        "https://2ch.hk/pr/res/0.html",
        "https://2ch.hk/../pr/res/100.html",
        "https://2ch.hk/pr/res/100.html#0",
        "https://2ch.hk/pr/res/100.html#bad",
        "https://2ch.hk/pr/res/100.html#\uff11\uff12\uff13",
        "https://2ch.hk/pr/res/100.html#110#111",
        "https://2ch.hk/pr/res/100.html\n",
        "https://2ch.hk/pr/res/100.html#-1",
        "https://2ch.hk/pr/res/100.html?x=\\",
    ],
)
@pytest.mark.asyncio
async def test_reject_invalid_links_before_io(url, api, api_async):
    assert parse_link(url) is None
    with pytest.raises(ValueError):
        api.resolve_post(url)
    with pytest.raises(ValueError):
        await api_async.resolve_post(url)


@pytest.mark.parametrize("args", [("a/b", 1), ("b", -1), ("b", True), ("b", 7, 0), ("b", 7, "8")])
def test_invalid_typed_links(args):
    with pytest.raises(ValueError):
        ThreadLink(*args)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("link", "num"),
    [
        ("https://2ch.yt/pr/res/100.html", 100),
        ("https://2ch.org/pr/res/100.html#110", 110),
        (ThreadLink("pr", 100, 110), 110),
        ("https://custom.invalid:8080/pr/res/100.html#110", 110),
    ],
)
async def test_exactly_one_request_on_configured_mirror(handler, link, num):
    calls = []
    base = "https://custom.invalid:8080"

    def respond(request):
        calls.append(str(request.url))
        return handler(request)

    transport = httpx.MockTransport(respond)
    with httpx.Client(transport=transport) as client:
        api = Api2ch(base_url=base, client=client)
        post = api.resolve_post(link)
        assert post.num == num and post.parent_id == 100
        assert api.url_for(post) == f"{base}/pr/res/100.html#{num}"
        assert api.url_for(ThreadLink("pr", 100)) == f"{base}/pr/res/100.html"
    async with httpx.AsyncClient(transport=transport) as client:
        other = Api2chAsync(base_url=base, client=client)
        assert await other.resolve_post(link) == post
        assert other.url_for(post) == api.url_for(post)
    assert calls == [f"{base}/api/mobile/v2/post/pr/{num}"] * 2


@pytest.mark.asyncio
async def test_deleted_or_unrelated_reply_never_falls_back_to_op(api, api_async):
    missing = ThreadLink("pr", 100, 1)
    with pytest.raises(Api2chUpstreamError) as sync:
        api.resolve_post(missing)
    with pytest.raises(Api2chUpstreamError) as asynchronous:
        await api_async.resolve_post(missing)
    assert sync.value.code == asynchronous.value.code == -31
    wrong = ThreadLink("pr", 101, 110)
    with pytest.raises(Api2chValidationError) as a:
        api.resolve_post(wrong)
    with pytest.raises(Api2chValidationError) as b:
        await api_async.resolve_post(wrong)
    assert a.value.url == b.value.url == api.api_base + "/api/mobile/v2/post/pr/110"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "args", "keys", "value"),
    [
        ("threads", ("pr",), ("board",), "other"),
        ("catalog", ("pr",), ("board", "id"), "hw"),
        ("catalog_by_date", ("pr",), ("threads", 0, "board"), "hw"),
        ("page", ("pr",), ("threads", 0, "posts", 1, "parent"), 3),
        ("thread", ("pr", 100), ("current_thread",), 9),
        ("thread", ("pr", 100), ("threads", 0, "posts"), []),
        ("thread", ("pr", 100), ("threads", 0, "posts", 0, "board"), "hw"),
        ("thread", ("pr", 100), ("threads", 0, "posts", 0, "parent"), 100),
        ("thread", ("pr", 100), ("threads", 0, "posts", 1, "board"), "hw"),
        ("thread", ("pr", 100), ("threads", 0, "posts", 1, "parent"), 123),
        ("thread_info", ("pr", 100), ("thread", "num"), 102),
        ("posts_after", ("pr", 100, 110), ("posts", 0, "parent"), 90),
        ("post", ("pr", 110), ("post", "num"), 113),
        ("post", ("pr", 110), ("post", "board"), "other"),
    ],
)
async def test_identity_checks_preserve_raw_escape_hatch(
    api, api_async, routes, method, args, keys, value
):
    from api2ch._routes import paths

    path = getattr(paths, method)(*args)
    target = routes[path]
    for key in keys[:-1]:
        target = target[key]
    target[keys[-1]] = value
    with pytest.raises(Api2chValidationError) as a:
        getattr(api, method)(*args)
    with pytest.raises(Api2chValidationError) as b:
        await getattr(api_async, method)(*args)
    assert a.value.url == b.value.url == api.api_base + path
    assert getattr(api.raw, method)(*args) == routes[path]


def test_loaded_thread_and_summary(api):
    thread = api.thread("pr", 100)
    assert thread.op is thread.get_post("100") and thread.op.has_files
    assert thread.get_post(110) is thread.posts[1] and not thread.posts[1].has_files
    assert thread.get_post(111) is None
    summary = api.threads("pr").threads[0]
    assert summary.display_title == "Fixture subject"
    assert summary.model_copy(update={"subject": "  "}).display_title == "Fixture body"
    assert summary.model_copy(update={"subject": "", "comment": "<br>"}).display_title == "№100"


@pytest.mark.parametrize(
    ("kind", "mime", "image", "video"),
    [
        (FileType.webp, "image/webp", True, False),
        (FileType.jpeg, "image/jpeg", True, False),
        (FileType.sticker, "image/webp", True, False),
        (FileType.webm, "video/webm", False, True),
        (FileType.mp4, "video/mp4", False, True),
        (FileType.ogg, "audio/ogg", False, False),
        (999, None, False, False),
    ],
)
def test_attachment_metadata(wire, kind, mime, image, video):
    file = File.model_validate({**wire["file"], "type": kind})
    assert (file.mime_type, file.is_image, file.is_video) == (mime, image, video)


def test_url_for_tracks_client_mirror(api, wire):
    file = File.model_validate(wire["file"])
    post = api.post("pr", 100)
    api.set_api_base("https://2ch.hk")
    assert api.url_for(file) == "https://2ch.hk/pr/src/100/100.webp"
    assert api.url_for(file, thumbnail=True) == "https://2ch.hk/pr/thumb/100/100s.jpg"
    assert api.url_for(post) == "https://2ch.hk/pr/res/100.html#100"
    with pytest.raises(ValueError):
        api.url_for(post, thumbnail=True)


@pytest.mark.parametrize(
    "path",
    [
        "../media",
        "/a/./b",
        "//other.invalid/x",
        "https://x/y",
        'x"><b>',
        "pr/%2e%2e/x",
        "pr\\other",
        "/pr/y?q",
    ],
)
def test_url_helpers_and_downloads_share_validation(api, wire, tmp_path, path):
    file = File.model_validate({**wire["file"], "path": path, "thumbnail": path})
    for thumb in (False, True):
        with pytest.raises(ValueError, match="unsafe remote"):
            api.url_for(file, thumbnail=thumb)
        with pytest.raises(ValueError, match="unsafe remote"):
            api.download(file, tmp_path, thumbnail=thumb)
    assert not list(tmp_path.iterdir())

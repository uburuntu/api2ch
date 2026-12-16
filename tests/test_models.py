from datetime import UTC

import pytest
from pydantic import ValidationError

from api2ch import (
    Api2chValidationError,
    Board,
    File,
    Post,
    ResponseThreadPostsByNum,
    ThreadSummary,
    parse_url,
    prettify_bytes,
)


def test_nullable_and_absent_collections(wire):
    board = Board.model_validate({**wire["board"], "icons": None, "tags": None, "info": None})
    assert board.icons == board.tags == [] and board.info == ""
    post = {k: v for k, v in wire["post"].items() if k not in ("files", "subject", "email")}
    a = Post.model_validate({**post, "name": None, "trip": None})
    b = Post.model_validate(post)
    a.files.append(File.model_validate(wire["file"]))
    assert a.name == a.trip == a.header == a.email == ""
    assert b.files == []
    assert ResponseThreadPostsByNum.model_validate({"result": 1, "posts": None}).posts == []
    with pytest.raises(ValidationError):
        Post.model_validate({**post, "files": False})


def test_extras_and_numeric_strings_survive(wire):
    file = {**wire["file"], "future": {"x": 2}, "type": "999", "tn_size": "321"}
    post = Post.model_validate(
        {
            **wire["post"],
            "num": "100",
            "future": 1,
            "banned": 7,
            "files": [file],
            "likes": "3",
            "trip_style": "bold",
        }
    )
    assert post.num == 100 and post.banned == 7 and post.likes == 3
    assert post.model_extra == {"future": 1}
    assert post.files[0].type == 999 and post.files[0].tn_size == 321
    assert post.model_dump()["files"][0]["future"] == {"x": 2}


def test_model_helpers(api):
    thread = api.thread("pr", 100)
    post = thread.posts[1]
    assert api.boards()[0].model_extra == {"future_setting": True}
    assert post.dt(UTC).year == 2023 and post.dt_last_post(UTC) > post.dt(UTC)
    assert post.post_id == 110 and post.url() == "https://2ch.su/pr/res/100.html#110"
    assert post.body == "Fixture\nbody" and post.header == "Fixture subject"
    assert parse_url(post.url("https://2ch.org")) == (True, "pr", 100)
    file = thread.posts[0].files[0]
    assert file.extension == "webp" and file.original_name == "example.webp"
    assert file.size_bytes == 2048 and file.size_string == "2 KiB"
    assert file.url().endswith("/pr/src/100/100.webp")
    assert file.url_thumbnail("https://2ch.hk/") == "https://2ch.hk/pr/thumb/100/100s.jpg"
    assert prettify_bytes(1024**2) == "1.00 MiB"


def test_summary_helpers(api):
    listing = api.threads("pr")
    a = listing.threads[0]
    b = ThreadSummary.model_validate(
        {
            **a.model_dump(),
            "num": 101,
            "score": 1,
            "views": 0,
            "posts_count": 5,
            "timestamp": 1699999000,
        }
    )
    listing.threads.append(b)
    assert listing.sorted_by_views() == listing.sorted_by_creation() == [a, b]
    assert listing.sorted_by_posts_count() == listing.sorted_by_score() == [b, a]
    assert listing.sorted_by_score(reverse=False) == listing.threads
    assert a.thread_id == 100 and a.url("pr").endswith("/pr/res/100.html")
    assert a.body_text == a.body == "Fixture body" and a.header == "Fixture subject"
    assert a.dt(UTC) < a.dt_last_post(UTC)


def test_validation_checks_every_entry(api, routes):
    routes["/api/mobile/v2/boards"].append({"id": "broken"})
    with pytest.raises(Api2chValidationError) as error:
        api.boards()
    assert error.value.__cause__.errors()[0]["loc"][0] == 1
    assert api.raw.boards()[1] == {"id": "broken"}


def test_missing_success_data_is_invalid(api, routes):
    del routes["/api/mobile/v2/info/pr/100"]["thread"]
    with pytest.raises(Api2chValidationError):
        api.thread_info("pr", 100)
    del routes["/api/mobile/v2/after/pr/100/110"]["posts"]
    with pytest.raises(Api2chValidationError):
        api.posts_after("pr", 100, 110)


@pytest.mark.parametrize(("raw", "expected"), [("12", 12), ("unknown", "unknown"), (None, None)])
def test_wire_counts(raw, expected):
    data = {"result": 1, "unique_posters": raw, "posts": []}
    assert ResponseThreadPostsByNum.model_validate(data).unique_posters == expected

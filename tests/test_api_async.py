import httpx
import pytest

from api2ch import Api2chAsync


@pytest.mark.asyncio
async def test_async_ownership_and_override(handler):
    def respond(request):
        assert request.url.host == "2ch.hk"
        assert request.headers["X-Extra"] == "async"
        assert request.extensions["timeout"]["read"] == 3
        return handler(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond), timeout=3) as client:
        async with Api2chAsync(
            client=client, base_url="https://2ch.hk", headers={"X-Extra": "async"}
        ) as api:
            assert (await api.boards_by_types())["Technology"][0].id == "pr"
            assert (await api.single_post("pr", 110)).parent_id == 100
            assert (await api.thread_posts_by_num("pr", 100, 100)).posts[0].is_op
            with pytest.raises(ValueError):
                await api.raw.page("pr", -1)
        assert not client.is_closed
        with pytest.raises(RuntimeError):
            await api.boards()


@pytest.mark.asyncio
async def test_async_owned_client():
    async with Api2chAsync() as api:
        client = api.client
    assert client.is_closed
    await api.aclose()

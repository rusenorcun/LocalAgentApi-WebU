import json

import httpx
import pytest

from server.services.comfy_client import ComfyClient, ComfyError, ComfyOOM


def make(handler):
    return ComfyClient("http://comfy.test", transport=httpx.MockTransport(handler),
                       poll_interval=0.01, use_ws=False)


async def test_health_true_and_false():
    assert await make(lambda r: httpx.Response(200, json={})).health() is True
    assert await make(lambda r: httpx.Response(500)).health() is False


async def test_submit_returns_prompt_id_and_sends_client_id():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"prompt_id": "p1", "number": 0})

    assert await make(h).submit({"1": {}}, "cid") == "p1"
    assert seen == {"prompt": {"1": {}}, "client_id": "cid"}


async def test_submit_rejected_raises_with_node_errors():
    c = make(lambda r: httpx.Response(400, json={"node_errors": {"3": "bad"}}))
    with pytest.raises(ComfyError, match="reddetti"):
        await c.submit({}, "cid")


async def test_wait_polls_until_history_has_outputs():
    calls = {"n": 0}

    def h(req):
        assert req.url.path == "/history/p1"
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"p1": {
            "status": {"status_str": "success", "completed": True, "messages": []},
            "outputs": {"9": {"images": [
                {"filename": "img_0001.png", "subfolder": "localagent", "type": "output"},
                {"filename": "prev.png", "subfolder": "", "type": "temp"},
            ]}},
        }})

    refs = await make(h).wait("p1", "cid", timeout_s=5)
    assert refs == [{"filename": "img_0001.png", "subfolder": "localagent", "type": "output"}]
    assert calls["n"] == 3


async def test_wait_raises_oom_on_execution_error():
    body = {"p1": {"status": {"status_str": "error", "completed": False, "messages": [
        ["execution_error", {"exception_type": "torch.OutOfMemoryError",
                             "exception_message": "CUDA out of memory. Tried to allocate"}],
    ]}, "outputs": {}}}
    with pytest.raises(ComfyOOM):
        await make(lambda r: httpx.Response(200, json=body)).wait("p1", "cid", timeout_s=5)


async def test_wait_raises_generic_error():
    body = {"p1": {"status": {"status_str": "error", "messages": [
        ["execution_error", {"exception_type": "ValueError", "exception_message": "boom"}],
    ]}, "outputs": {}}}
    with pytest.raises(ComfyError, match="boom") as ei:
        await make(lambda r: httpx.Response(200, json=body)).wait("p1", "cid", timeout_s=5)
    assert not isinstance(ei.value, ComfyOOM)


async def test_wait_times_out():
    with pytest.raises(TimeoutError):
        await make(lambda r: httpx.Response(200, json={})).wait("p1", "cid", timeout_s=0.05)


async def test_fetch_image_passes_view_params():
    def h(req):
        assert req.url.path == "/view"
        assert dict(req.url.params) == {"filename": "a.png", "subfolder": "s", "type": "output"}
        return httpx.Response(200, content=b"PNG")

    assert await make(h).fetch_image({"filename": "a.png", "subfolder": "s", "type": "output"}) == b"PNG"


async def test_free_and_interrupt_swallow_errors():
    def h(req):
        raise httpx.ConnectError("x")
    c = make(h)
    await c.free()
    await c.interrupt()


async def test_list_models_returns_empty_on_404():
    assert await make(lambda r: httpx.Response(404)).list_models("loras") == []
    assert await make(lambda r: httpx.Response(200, json=["a.safetensors"])).list_models("loras") == ["a.safetensors"]


async def test_poll_survives_transient_errors_and_retries():
    """poll survives 2 ConnectErrors then succeeds"""
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise httpx.ConnectError("transient")
        return httpx.Response(200, json={"p1": {
            "status": {"status_str": "success", "completed": True, "messages": []},
            "outputs": {"9": {"images": [
                {"filename": "img.png", "subfolder": "", "type": "output"},
            ]}},
        }})

    refs = await make(h).wait("p1", "cid", timeout_s=5)
    assert refs == [{"filename": "img.png", "subfolder": "", "type": "output"}]
    assert calls["n"] == 3


async def test_poll_raises_after_six_consecutive_failures():
    """poll raises ComfyError after 6 consecutive failures"""
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        raise httpx.ConnectError("persistent")

    with pytest.raises(ComfyError, match="koptu"):
        await make(h).wait("p1", "cid", timeout_s=10)
    assert calls["n"] == 6


async def test_submit_with_transport_error_raises_comfy_error():
    """submit with ConnectError raises ComfyError"""
    def h(req):
        raise httpx.ConnectError("network down")

    c = make(h)
    with pytest.raises(ComfyError, match="baglanilamadi"):
        await c.submit({}, "cid")


async def test_fetch_image_with_transport_error_raises_comfy_error():
    """fetch_image with ConnectError raises ComfyError"""
    def h(req):
        raise httpx.TimeoutException("timeout")

    c = make(h)
    with pytest.raises(ComfyError, match="baglanilamadi"):
        await c.fetch_image({"filename": "a.png", "subfolder": "", "type": "output"})


async def test_upload_image_posts_multipart_and_returns_loadimage_name():
    seen = {}

    def h(req):
        seen["path"] = req.url.path
        seen["body"] = req.content
        return httpx.Response(200, json={"name": "src_1.png", "subfolder": "localagent", "type": "input"})

    assert await make(h).upload_image(b"PNGDATA", "src_1.png") == "localagent/src_1.png"
    assert seen["path"] == "/upload/image"
    assert b"PNGDATA" in seen["body"] and b'name="subfolder"' in seen["body"]


async def test_upload_image_rejected_raises():
    with pytest.raises(ComfyError, match="kabul etmedi"):
        await make(lambda r: httpx.Response(400, text="bad")).upload_image(b"x", "a.png")


async def test_wait_returns_both_video_and_poster_refs():
    from server.services.comfy_client import is_video_ref

    def h(req):
        return httpx.Response(200, json={"p1": {"status": {"status_str": "success"}, "outputs": {
            "40": {"images": [{"filename": "vid_00001_.mp4", "subfolder": "localagent", "type": "output"}],
                   "animated": [True]},
            "42": {"images": [{"filename": "vid_poster_00001_.png", "subfolder": "localagent",
                               "type": "output"}]}}}})

    refs = await make(h).wait("p1", "cid", 2)
    assert [is_video_ref(r) for r in refs] == [True, False]


async def test_video_fetch_waits_longer_than_image_fetch():
    seen = []

    def h(req):
        seen.append(req.extensions["timeout"]["read"])
        return httpx.Response(200, content=b"x")

    c = make(h)
    await c.fetch_image({"filename": "a.png"})
    await c.fetch_image({"filename": "a.MP4"})
    assert seen[1] > seen[0]

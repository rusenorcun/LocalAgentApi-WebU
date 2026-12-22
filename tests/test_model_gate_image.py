import asyncio

import pytest

from server import config
from server.services import model_gate


@pytest.fixture(autouse=True)
def _clean_gate():
    model_gate._reset_for_tests()
    yield
    model_gate._reset_for_tests()


async def test_image_evicts_all_big_models_and_holds_the_gate(monkeypatch):
    unloaded = []
    loaded = ["qwen3.6:35b", "bge-m3:latest"]

    async def fake_loaded(client):
        return [n for n in loaded if n not in unloaded]

    async def fake_size(client, name):
        return 22e9 if name.startswith("qwen") else 1e9

    async def fake_unload(client, name):
        unloaded.append(name)

    monkeypatch.setattr(model_gate, "_loaded_models", fake_loaded)
    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_unload", fake_unload)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)

    async with model_gate.image():
        assert model_gate.stats()["busy"] is True
    assert unloaded == ["qwen3.6:35b"]
    assert model_gate.stats()["busy"] is False


async def test_image_waits_for_api_request_then_unloads_its_model_when_gate_disabled(monkeypatch):
    # Kapi kapaliyken (SEQUENTIAL_MODEL_LOADING=false) API istegi sirada beklemez ama model
    # "API'de aktif" sayilir: istek ortasinda bosaltilmaz. Gorsel isi istegin bitmesini
    # bekler, sonra modeli bosaltir — ComfyUI ile buyuk model ust uste binmez.
    unloaded = []

    async def fake_loaded(client):
        return [n for n in ["qwen3.6:35b"] if n not in unloaded]

    async def fake_size(client, name):
        return 22e9

    async def fake_unload(client, name):
        unloaded.append(name)

    monkeypatch.setattr(model_gate, "_loaded_models", fake_loaded)
    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_unload", fake_unload)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    api_done = asyncio.Event()
    seen = []

    async def api_call():
        async with model_gate.api_use("qwen3.6:35b"):
            await api_done.wait()

    async def image_job():
        async with model_gate.image():
            seen.append(list(unloaded))

    api = asyncio.create_task(api_call())
    await asyncio.sleep(0.05)
    img = asyncio.create_task(image_job())
    await asyncio.sleep(0.7)
    assert unloaded == [] and seen == []             # API istegi suruyor: dokunulmaz
    api_done.set()
    await asyncio.wait_for(asyncio.gather(api, img), 5.0)
    assert unloaded == ["qwen3.6:35b"]
    assert seen == [["qwen3.6:35b"]]                 # gorsel, model ciktiktan sonra basladi


async def test_image_job_waits_for_a_running_api_model_and_api_waits_for_the_image(monkeypatch):
    async def fake_size(client, name):
        return 22e9

    async def no_evict(client, model, keep):
        pass

    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_evict_other_big", no_evict)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", True)
    order = []
    api_done, img_done = asyncio.Event(), asyncio.Event()

    async def api_call(name, ev):
        async with model_gate.api_use("qwen3.6:35b"):
            order.append(f"api-start:{name}")
            await ev.wait()
            order.append(f"api-end:{name}")

    async def image_job():
        async with model_gate.image():
            order.append("img-start")
            await img_done.wait()
            order.append("img-end")

    t_api = asyncio.create_task(api_call("1", api_done))
    await asyncio.sleep(0.05)
    t_img = asyncio.create_task(image_job())
    await asyncio.sleep(0.05)
    assert order == ["api-start:1"]                       # gorsel, API modeli bitene kadar bekler
    assert model_gate.stats()["waiting"][0]["kind"] == "image"
    api_done.set()
    await asyncio.sleep(0.05)
    assert order == ["api-start:1", "api-end:1", "img-start"]
    api2_done = asyncio.Event()
    t_api2 = asyncio.create_task(api_call("2", api2_done))
    await asyncio.sleep(0.05)
    assert order[-1] == "img-start"                       # yeni API istegi gorselin arkasinda bekler
    img_done.set()
    await asyncio.sleep(0.05)
    assert order[-2:] == ["img-end", "api-start:2"]
    api2_done.set()
    await asyncio.gather(t_api, t_img, t_api2)
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}


async def test_video_also_evicts_small_models(monkeypatch):
    # LTX kartin tamamini ister: 10 GB altindaki sohbet modeli de VRAM'de kalmamali.
    unloaded = []
    loaded = ["gemma4:12b", "bge-m3:latest"]

    async def fake_loaded(client):
        return [n for n in loaded if n not in unloaded]

    async def fake_size(client, name):
        return 1e9

    async def fake_unload(client, name):
        unloaded.append(name)

    monkeypatch.setattr(model_gate, "_loaded_models", fake_loaded)
    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_unload", fake_unload)

    async with model_gate.video():
        assert sorted(unloaded) == ["bge-m3:latest", "gemma4:12b"]
        assert model_gate.stats()["busy"] is True
    assert model_gate.stats()["busy"] is False


async def test_video_survives_failed_eviction(monkeypatch):
    async def nothing(client):
        return []

    async def boom(*a, **kw):
        raise model_gate.UnloadTimeout("x")

    monkeypatch.setattr(model_gate, "_loaded_models", nothing)
    async with model_gate.image():
        pass
    real = model_gate._evict_other_big

    async def only_all(client, model, keep, all_models=False):
        return await (boom() if all_models else real(client, model, keep))

    monkeypatch.setattr(model_gate, "_evict_other_big", only_all)
    async with model_gate.video():
        assert model_gate.stats()["busy"] is True

"""Model kapisi: eski buyuk model /api/ps'ten dusmeden yenisi yuklenmez."""
import asyncio

import pytest

from server import config
from server.services import model_gate as g


class FakeOllama:
    """/api/ps durumu: unload istegi gelen model `drop_after` yoklama sonra duser."""

    def __init__(self, loaded, drop_after=0, never=()):
        self.loaded = list(loaded)
        self.drop_after = drop_after
        self.never = set(never)
        self.unloads = []
        self._pending = {}

    async def loaded_models(self, client):
        for n in list(self._pending):
            self._pending[n] -= 1
            if self._pending[n] <= 0 and n in self.loaded:
                self.loaded.remove(n)
                del self._pending[n]
        return list(self.loaded)

    async def unload(self, client, name):
        self.unloads.append(name)
        if name not in self.never:
            self._pending.setdefault(name, self.drop_after)


@pytest.fixture(autouse=True)
def _gate(monkeypatch):
    g._reset_for_tests()
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", True)
    monkeypatch.setattr(config, "STRATA_ENABLED", False)
    monkeypatch.setattr(config, "MODEL_UNLOAD_TIMEOUT", 0.6)
    monkeypatch.setattr(config, "MODEL_UNLOAD_MAX_WAIT", 30.0)

    async def size(client, name):
        return 20e9 if name.startswith("big") else 1e9
    monkeypatch.setattr(g, "_model_size", size)

    real_sleep = asyncio.sleep

    async def fast_sleep(s):                  # yoklama araligi 0.5 sn -> 0.01 sn
        await real_sleep(min(s, 0.01))
    monkeypatch.setattr(g.asyncio, "sleep", fast_sleep)
    yield
    g._reset_for_tests()


def install(monkeypatch, fake):
    monkeypatch.setattr(g, "_loaded_models", fake.loaded_models)
    monkeypatch.setattr(g, "_unload", fake.unload)


async def test_waits_past_unload_timeout_until_old_model_is_gone(monkeypatch):
    # Eski model ancak birkac yuz yoklama sonra cikar (UNLOAD_TIMEOUT asilir)
    fake = FakeOllama(["big-a:latest", "small:latest"], drop_after=200)
    install(monkeypatch, fake)
    monkeypatch.setattr(config, "MODEL_UNLOAD_TIMEOUT", 0.0)
    monkeypatch.setattr(g, "_RESEND_UNLOAD_S", 0.0)
    await g._evict_other_big(None, "big-b", None)
    assert "big-a:latest" not in fake.loaded          # eskisi cikmadan donmedi
    assert fake.loaded == ["small:latest"]           # kucuk model dokunulmadi
    assert fake.unloads.count("big-a:latest") >= 2    # bosaltma istegi yinelendi


async def test_unload_max_wait_raises_instead_of_overlapping(monkeypatch):
    fake = FakeOllama(["big-a:latest"], never={"big-a:latest"})
    install(monkeypatch, fake)
    monkeypatch.setattr(config, "MODEL_UNLOAD_TIMEOUT", 0.0)
    monkeypatch.setattr(config, "MODEL_UNLOAD_MAX_WAIT", 0.05)
    with pytest.raises(g.UnloadTimeout):
        await g._evict_other_big(None, "big-b", None)


async def test_leader_unload_timeout_fails_the_whole_period_and_frees_the_gate(monkeypatch):
    fake = FakeOllama(["big-a:latest"], never={"big-a:latest"})
    install(monkeypatch, fake)
    monkeypatch.setattr(config, "MODEL_UNLOAD_TIMEOUT", 0.0)
    monkeypatch.setattr(config, "MODEL_UNLOAD_MAX_WAIT", 0.1)
    loaded_new = []

    async def use(name):
        async with g.claim("big-b"):
            loaded_new.append(name)

    res = await asyncio.gather(use("leader"), use("joiner"), return_exceptions=True)
    assert all(isinstance(r, g.UnloadTimeout) for r in res)
    assert loaded_new == []                           # yeni model hic yuklenmedi
    assert g.stats()["active"] == [] and g.stats()["waiting"] == []
    # UnloadTimeout bir GateTimeout'tur (API uclari 503 doner)
    assert issubclass(g.UnloadTimeout, g.GateTimeout)


async def test_api_active_model_is_unloaded_after_its_request_ends(monkeypatch):
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)   # API talebi kapisiz
    fake = FakeOllama(["big-a:latest"], drop_after=1)
    install(monkeypatch, fake)
    api = await g.acquire("big-a", api=True)
    assert g.stats()["api_models"] == {"big-a:latest": 1}
    t = asyncio.create_task(g._evict_other_big(None, "", None, all_models=True))
    await asyncio.sleep(0.05)
    assert not t.done() and fake.unloads == []        # istek suruyor: bosaltma yok
    api.release()
    await asyncio.wait_for(t, 2.0)
    assert fake.unloads == ["big-a:latest"] and fake.loaded == []


async def test_spared_and_target_models_are_kept(monkeypatch):
    fake = FakeOllama(["big-a:latest", "big-orch:latest", "big-old:latest"])
    install(monkeypatch, fake)
    await g._evict_other_big(None, "big-a", "big-orch")
    assert fake.unloads == ["big-old:latest"]
    assert fake.loaded == ["big-a:latest", "big-orch:latest"]


async def test_new_big_model_starts_only_after_old_one_left_ps(monkeypatch):
    fake = FakeOllama(["big-a:latest"], drop_after=5)
    install(monkeypatch, fake)
    seen = []
    async with g.claim("big-b"):
        seen.append(list(fake.loaded))
    assert seen == [[]]                               # govde calisirken eski model yoktu

# GPU İstek Kuyruğu (Model-Benzeşimli Kapı) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Web sohbet, OpenAI uyumlu API, Ollama proxy, MCP `derin_analiz`, görsel işleri ve dahili çağrıların tek GPU'yu çakışmadan, geliş sırasıyla (FIFO) kullanması.

**Architecture:** `server/services/model_gate.py` tek bir FIFO bekleme listesi ve aktif talepler kümesine dönüşür: aynı büyük model birlikte çalışır, farklı büyük model ya da görsel işi sırayla bekler. Bugünkü "API istisnası" (`ApiLease`) kalkar; API/proxy/MCP istekleri aynı kapıya girer (yalnız yerel Ollama ve büyük modeller için), bekleme süresi `GATE_QUEUE_TIMEOUT_S` ile sınırlıdır. `derin_analiz` doğrudan Ollama yerine uygulamanın OpenAI uyumlu ucundan geçer.

**Tech Stack:** Python 3.12 (venv) / 3.11 (Docker), FastAPI + StreamingResponse (SSE), asyncio (Future/Event/wait_for), httpx (`MockTransport` ile testler), FastMCP (`mcp` 1.14), pytest (`asyncio_mode = auto`).

**Spec:** `docs/superpowers/specs/2026-10-04-gpu-request-queue-design.md`

## Global Constraints

- **COMMIT YOK.** Çalışma ağacında bu işle ilgisiz, commit'lenmemiş çok sayıda değişiklik var. Hiçbir görevde `git add` / `git commit` çalıştırma; commit'i kullanıcı yapacak. Her görevin sonunda yalnızca testleri çalıştır.
- Testler: `.venv/Scripts/python.exe -m pytest ...` (proje kökünden). Başlangıç: `312 passed`. Bu planın sonunda beklenen toplam: **376 passed** (Görev 1 sonrası 347, Görev 2 sonrası 360, Görev 3 sonrası 376).
- `GATE_QUEUE_TIMEOUT_S` varsayılan **`300`** sn; `GATE_KEEPALIVE_S` varsayılan **`15`** sn. Bekleme süresi yalnız **sıra beklemeyi** sınırlar; üretimin süresi sınırsız kalır.
- Kapı yalnızca **yerel** Ollama (`conn.is_local`) ve **büyük** modeller (`BIG_MODEL_MIN_GB`, bilinmeyen boyut = büyük) içindir. Küçük modeller, uzak bağlantılar ve `SEQUENTIAL_MODEL_LOADING=false` iken model talepleri talepsiz geçer; görsel talebi her zaman uygulanır.
- Sıra **FIFO**, öncelik sınıfı yok. Aynı büyük modelin talepleri birlikte çalışır; farklı büyük model ya da görsel sırayla bekler. Yeni talep ancak önünde bekleyen yoksa ve aktif taleplerle uyumluysa hemen verilir (aç kalma yok).
- Süre aşımı: akışsız istek `503` + `Retry-After: 30` + gövde `{"error": {"message": "...", "type": "queue_timeout"}}`; akışlı istek SSE hata olayı + `data: [DONE]`. Beklerken akışlı isteklere her `GATE_KEEPALIVE_S` sn'de bir SSE yorum satırı `: sirada` gider.
- API/MCP istekleri süre sınırıyla bekler; web sohbet, dahili çağrılar (`internal`) ve görsel işleri (`image`) süresiz bekler.
- Talep her çıkış yolunda (`finally`, iptal, istisna) bırakılır; bekleyen iptal olunca/zaman aşımına uğrayınca sıradan çıkar ve sıradakiler ilerler.
- `derin_analiz` uygulamanın `/api/v2/openai/v1/chat/completions` ucuna gider (`LOCALAGENT_API_BASE` vars. `http://127.0.0.1:9000`, `LOCALAGENT_API_KEY`); anahtar yoksa "yapılandırılmamış" metni; **doğrudan Ollama'ya sessiz geri dönüş yok**. `modelleri_listele` doğrudan kalır.
- `stats()["api_models"]` anahtarı korunur (`server/routers/models.py` kullanıyor).
- Python yorumları kod tabanındaki gibi ASCII Türkçe ("Gorsel uretim kuyrugu"); kullanıcıya görünen metinler Türkçe karakterli.
- **Satır sonları:** depodaki dosyalar karışık (bazıları LF, bazıları CRLF). Dosyaları yalnızca `Edit`/`Write` araçlarıyla ya da `git apply --ignore-whitespace` ile değiştir; Python'da `open(...).write(...)` ile yeniden yazma (Windows'ta tüm dosyayı CRLF'ye çevirir).
- Diff'ler bu planın yazıldığı andaki depo durumuna göre üretildi ve gerçek depoya karşı `git apply --check --ignore-whitespace` ile **doğrulandı**. Uygularken her diff için önce aynı `--check`'i çalıştır; temiz uygulanmazsa hunk'ları `Edit` ile elle uygula.

## File Structure

| Dosya | Sorumluluk |
|---|---|
| `server/services/model_gate.py` (yeniden yazılır) | FIFO kapı: `acquire`/`claim`/`acquire_ticks`/`api_use`/`internal`/`image`/`stats`, `GateTimeout`, `Lease` |
| `server/config.py` (değişir) | `GATE_QUEUE_TIMEOUT_S`, `GATE_KEEPALIVE_S` |
| `server/routers/ollama_proxy.py` (değişir) | `ApiLease` yerine `await model_gate.acquire(...)`, süre aşımında 503 |
| `server/routers/ollama_openai.py` (değişir) | Sohbet (akışlı/akışsız) ve `/completions` kapıdan geçer; keepalive ve 503/SSE hata olayı |
| `mcp/api_chat.py` (yeni) | `derin_analiz` için uygulama API'sine istemci |
| `mcp/ollama_mcp.py` (değişir) | `derin_analiz` API'den geçer; `_chat`/`MCP_KEEP_ALIVE` kalkar |
| `scripts/gate_smoke.py` (yeni) | Canlı kontrol betiği (iki büyük model eşzamanlı) |
| `tests/test_model_gate_queue.py` (yeni), `tests/test_model_gate_image.py` (yeniden yazılır) | Kapı çekirdeği ve görsel sırası |
| `tests/test_ollama_proxy_gate.py` (yeni), `tests/test_api_queue.py` (yeni) | Proxy ve OpenAI uçları entegrasyonu |
| `tests/test_mcp_api_chat.py` (yeni), `tests/test_mcp_tools.py` (değişir) | MCP istemcisi ve `derin_analiz` |
| `README.md`, `mcp/README.md`, `mcp/claude_desktop_config.example.json`, `set_env.example.bat` | Belgeler ve ayar örneği |

---

### Task 1: Kapı çekirdeği (FIFO, model-benzeşimli) + Ollama proxy

**Files:**
- Modify: `server/config.py`
- Replace: `server/services/model_gate.py`
- Modify: `server/routers/ollama_proxy.py` (`ApiLease`'in tek dış kullanıcısı)
- Create: `tests/test_model_gate_queue.py`, `tests/test_ollama_proxy_gate.py`
- Replace: `tests/test_model_gate_image.py`

**Interfaces:**
- Produces (`server/services/model_gate.py`):
  - `class GateTimeout(Exception)`
  - `class Lease` — `release()` idempotent
  - `async acquire(model: str | None, *, kind: str = "model", timeout: float | None = None, keep: str | None = None, local: bool = True, api: bool = False) -> Lease` (`timeout=None` süresiz; süre aşımında `GateTimeout`)
  - `claim(model, *, kind="model", timeout=None, keep=None, local=True, api=False)` — async context manager
  - `acquire_ticks(model, *, local=True, timeout=None, tick=None)` — async generator: beklerken `None`, sonunda `Lease` yield eder (timeout/tick `None` ise `config.GATE_QUEUE_TIMEOUT_S` / `config.GATE_KEEPALIVE_S`)
  - `api_use(model, *, local=True, timeout=None)` — async context manager (timeout `None` ise `config.GATE_QUEUE_TIMEOUT_S`)
  - `internal(model, keep=None)`, `image()` — imzalar değişmez (süresiz bekler)
  - `stats() -> {"busy", "api_models", "active": [{kind, model, since_s}], "waiting": [{kind, model, waited_s}]}`
  - `_reset_for_tests()` — modül durumunu sıfırlar
  - `ApiLease` **kaldırılır**.
- Consumes: `config.SEQUENTIAL_MODEL_LOADING`, `config.GATE_QUEUE_TIMEOUT_S`, `config.GATE_KEEPALIVE_S`, `config.MODEL_NAME`, `config.BIG_MODEL_MIN_GB`.

> Not: Eski `tests/test_model_gate_image.py::test_image_spares_models_in_active_api_use` yeni kuralda **kilitlenir** (aynı görev içinde `api_use` açıkken `image()` beklemeye girer). Bu yüzden dosya yeniden yazılıyor.

- [ ] **Step 1: Testleri yaz (kapı çekirdeği)**

`tests/test_model_gate_queue.py`:

```python
"""Model-benzesimli GPU kapisi: FIFO sirasi, ayni modelin birlikte calismasi, zaman asimi, iptal."""
import asyncio
from types import SimpleNamespace

import pytest

from server import config
from server.services import model_gate as g


@pytest.fixture(autouse=True)
def gate(monkeypatch):
    g._reset_for_tests()
    ns = SimpleNamespace(evicts=[])

    async def fake_size(client, name):
        return 20e9 if name.startswith("big") else 1e9

    async def fake_evict(client, model, keep):
        ns.evicts.append((model, keep))

    monkeypatch.setattr(g, "_model_size", fake_size)
    monkeypatch.setattr(g, "_evict_other_big", fake_evict)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", True)
    yield ns
    g._reset_for_tests()


async def hold(model, order, name, ev, **kw):
    async with g.claim(model, **kw):
        order.append(f"start:{name}")
        await ev.wait()
        order.append(f"end:{name}")


async def settle():
    await asyncio.sleep(0.05)


async def test_same_big_model_runs_concurrently():
    order, ev = [], asyncio.Event()
    tasks = [asyncio.create_task(hold("big-a", order, n, ev)) for n in ("1", "2", "3")]
    await settle()
    assert order == ["start:1", "start:2", "start:3"]
    assert [c["model"] for c in g.stats()["active"]] == ["big-a:latest"] * 3
    ev.set()
    await asyncio.gather(*tasks)
    assert g.stats()["active"] == [] and g.stats()["busy"] is False


async def test_different_big_model_waits_in_fifo_order():
    order = []
    ea, eb, ec = asyncio.Event(), asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    tb = asyncio.create_task(hold("big-b", order, "b", eb))
    await settle()
    tc = asyncio.create_task(hold("big-c", order, "c", ec))
    await settle()
    assert order == ["start:a"]
    assert [w["model"] for w in g.stats()["waiting"]] == ["big-b:latest", "big-c:latest"]
    ea.set()
    await settle()
    assert order == ["start:a", "end:a", "start:b"]
    eb.set()
    await settle()
    ec.set()
    await asyncio.gather(ta, tb, tc)
    assert order == ["start:a", "end:a", "start:b", "end:b", "start:c", "end:c"]


async def test_no_starvation_new_same_model_request_queues_behind_the_waiter():
    order = []
    ea, eb, ea2 = asyncio.Event(), asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    tb = asyncio.create_task(hold("big-b", order, "b", eb))
    await settle()
    ta2 = asyncio.create_task(hold("big-a", order, "a2", ea2))      # b'nin ARKASINA girmeli
    await settle()
    assert order == ["start:a"]
    ea.set()
    await settle()
    assert order == ["start:a", "end:a", "start:b"]                  # a2 hala bekliyor
    eb.set()
    await settle()
    assert order[-1] == "start:a2"
    ea2.set()
    await asyncio.gather(ta, tb, ta2)


async def test_consecutive_same_model_waiters_start_together_after_release():
    order = []
    ea, eb = asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    tb1 = asyncio.create_task(hold("big-b", order, "b1", eb))
    tb2 = asyncio.create_task(hold("big-b", order, "b2", eb))
    await settle()
    ea.set()
    await settle()
    assert order[-2:] == ["start:b1", "start:b2"] or order[-2:] == ["start:b2", "start:b1"]
    eb.set()
    await asyncio.gather(ta, tb1, tb2)


async def test_image_is_exclusive_both_ways():
    order = []
    ea, ei = asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    ti = asyncio.create_task(hold("", order, "img", ei, kind="image"))
    await settle()
    assert order == ["start:a"]                                      # gorsel model bitmeden baslamaz
    ea.set()
    await settle()
    assert order == ["start:a", "end:a", "start:img"]
    ea2 = asyncio.Event()
    ta2 = asyncio.create_task(hold("big-a", order, "a2", ea2))
    await settle()
    assert order[-1] == "start:img"                                  # model gorsel bitmeden baslamaz
    ei.set()
    await settle()
    assert order[-2:] == ["end:img", "start:a2"]
    ea2.set()
    await asyncio.gather(ta, ti, ta2)


async def test_small_models_remote_connections_and_empty_names_bypass_the_gate():
    order, ev = [], asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ev))
    await settle()
    async with g.claim("small-x"):                                    # kucuk model: aninda
        async with g.claim("big-b", local=False):                     # uzak baglanti: aninda
            async with g.claim(None):                                 # model adi yok: aninda
                assert [c["model"] for c in g.stats()["active"]] == ["big-a:latest"]
    assert g.stats()["waiting"] == []
    ev.set()
    await ta


async def test_unknown_size_counts_as_big(monkeypatch):
    async def no_size(client, name):
        return None

    monkeypatch.setattr(g, "_model_size", no_size)
    async with g.claim("mystery"):
        assert [c["model"] for c in g.stats()["active"]] == ["mystery:latest"]


async def test_gate_disabled_model_claims_bypass_but_image_still_applies(monkeypatch):
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    order, ev = [], asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ev))
    tb = asyncio.create_task(hold("big-b", order, "b", ev))
    await settle()
    assert order == ["start:a", "start:b"] and g.stats()["active"] == []
    ev.set()
    await asyncio.gather(ta, tb)
    async with g.claim("", kind="image"):
        assert g.stats()["active"][0]["kind"] == "image"


async def test_cancelled_waiter_leaves_the_queue_and_next_one_proceeds():
    order = []
    ea, ec = asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    tb = asyncio.create_task(hold("big-b", order, "b", asyncio.Event()))
    await settle()
    tc = asyncio.create_task(hold("big-c", order, "c", ec))
    await settle()
    tb.cancel()
    await asyncio.gather(tb, return_exceptions=True)
    assert [w["model"] for w in g.stats()["waiting"]] == ["big-c:latest"]
    ea.set()
    await settle()
    assert order == ["start:a", "end:a", "start:c"]
    ec.set()
    await asyncio.gather(ta, tc)


async def test_timeout_raises_gate_timeout_and_cleans_the_queue():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    with pytest.raises(g.GateTimeout):
        await g.acquire("big-b", timeout=0.05)
    assert g.stats()["waiting"] == []
    ev.set()
    await ta
    async with g.claim("big-b"):                                      # kapi tikanmadi
        pass


async def test_timeout_none_waits_without_limit():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    tb = asyncio.create_task(g.acquire("big-b", timeout=None))
    await asyncio.sleep(0.15)
    assert not tb.done()
    ev.set()
    lease = await tb
    lease.release()
    await ta


async def test_body_exception_releases_the_claim():
    with pytest.raises(RuntimeError):
        async with g.claim("big-a"):
            raise RuntimeError("boom")
    assert g.stats()["active"] == [] and g.stats()["busy"] is False


async def test_release_is_idempotent():
    lease = await g.acquire("big-a", api=True)
    lease.release()
    lease.release()
    assert g.stats()["active"] == [] and g.stats()["api_models"] == {}


async def test_eviction_runs_once_per_period_with_keep(gate):
    ev = asyncio.Event()
    tasks = [asyncio.create_task(hold("big-a", [], str(i), ev, keep="orch")) for i in range(3)]
    await settle()
    assert gate.evicts == [("big-a:latest", "orch:latest")]
    ev.set()
    await asyncio.gather(*tasks)
    async with g.claim("big-a"):                                      # yeni donem: tekrar boşaltma
        pass
    assert len(gate.evicts) == 2


async def test_image_period_evicts_everything(gate):
    async with g.claim("", kind="image"):
        pass
    assert gate.evicts == [("", None)]


async def test_joiners_wait_for_the_leaders_eviction_to_finish(monkeypatch, gate):
    release_evict = asyncio.Event()

    async def slow_evict(client, model, keep):
        await release_evict.wait()

    monkeypatch.setattr(g, "_evict_other_big", slow_evict)
    order = []
    ev = asyncio.Event()
    t1 = asyncio.create_task(hold("big-a", order, "1", ev))
    await settle()
    t2 = asyncio.create_task(hold("big-a", order, "2", ev))
    await settle()
    assert order == []                                                # ikisi de bosaltma bitmesini bekler
    release_evict.set()
    await settle()
    assert sorted(order) == ["start:1", "start:2"]
    ev.set()
    await asyncio.gather(t1, t2)


async def test_leader_cancelled_during_eviction_releases_and_joiners_proceed(monkeypatch):
    started = asyncio.Event()

    async def hanging_evict(client, model, keep):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(g, "_evict_other_big", hanging_evict)
    order = []
    ev = asyncio.Event()
    leader = asyncio.create_task(hold("big-a", order, "leader", ev))
    await started.wait()
    joiner = asyncio.create_task(hold("big-a", order, "joiner", ev))
    await settle()
    leader.cancel()
    await asyncio.gather(leader, return_exceptions=True)
    await settle()
    assert order == ["start:joiner"]                                  # lider iptal: joiner devam eder
    assert len(g.stats()["active"]) == 1
    ev.set()
    await joiner
    assert g.stats()["active"] == []


async def test_cancel_right_after_grant_does_not_leak_the_claim():
    lease_a = await g.acquire("big-a")
    tb = asyncio.create_task(g.acquire("big-b"))
    await settle()
    assert [w["model"] for w in g.stats()["waiting"]] == ["big-b:latest"]
    lease_a.release()                 # b'ye verilir (future sonuclanir)...
    tb.cancel()                       # ...ama gorev calismadan iptal edilir
    await asyncio.gather(tb, return_exceptions=True)
    await settle()
    assert g.stats()["active"] == [] and g.stats()["waiting"] == []
    async with g.claim("big-c"):      # kapi tikanmadi
        pass


async def test_api_use_registers_api_models_and_times_out():
    async with g.api_use("big-a"):
        assert g.stats()["api_models"] == {"big-a:latest": 1}
        with pytest.raises(g.GateTimeout):
            async with g.api_use("big-b", timeout=0.05):
                pass
    assert g.stats()["api_models"] == {}


async def test_api_use_default_timeout_comes_from_config(monkeypatch):
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.05)
    async with g.api_use("big-a"):
        with pytest.raises(g.GateTimeout):
            async with g.api_use("big-b"):
                pass


async def test_api_remote_connection_is_counted_but_never_queued():
    async with g.api_use("big-a"):
        async with g.api_use("big-b", local=False):
            assert g.stats()["api_models"] == {"big-a:latest": 1, "big-b:latest": 1}
            assert g.stats()["waiting"] == []


async def test_internal_wraps_claim_and_passes_keep(gate):
    async with g.internal("big-a", keep="orch"):
        assert g.stats()["busy"] is True
    assert gate.evicts == [("big-a:latest", "orch:latest")]
    async with g.internal("small-x"):
        assert g.stats()["busy"] is False


async def test_internal_is_a_noop_when_gate_disabled(monkeypatch, gate):
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    async with g.internal("big-a"):
        assert g.stats()["busy"] is False
    assert gate.evicts == []


async def test_acquire_ticks_yields_none_while_waiting_then_the_lease():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    asyncio.get_running_loop().call_later(0.2, ev.set)
    items = [item async for item in g.acquire_ticks("big-b", timeout=5, tick=0.05)]
    assert items[-1] is not None and items[0] is None
    assert items.count(None) >= 2
    items[-1].release()
    await ta
    assert g.stats()["active"] == []


async def test_acquire_ticks_timeout_propagates():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    with pytest.raises(g.GateTimeout):
        async for _ in g.acquire_ticks("big-b", timeout=0.1, tick=0.03):
            pass
    assert g.stats()["waiting"] == []
    ev.set()
    await ta


async def test_closing_acquire_ticks_early_removes_the_waiter():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    gen = g.acquire_ticks("big-b", timeout=5, tick=0.03)
    assert await gen.__anext__() is None
    assert len(g.stats()["waiting"]) == 1
    await gen.aclose()
    assert g.stats()["waiting"] == []
    ev.set()
    await ta


async def test_acquire_ticks_lease_closed_before_delivery_is_released():
    gen = g.acquire_ticks("big-a", timeout=5, tick=0.5)
    lease = await gen.__anext__()                                     # bos kapi: aninda lease
    assert g.stats()["api_models"] == {"big-a:latest": 1}
    lease.release()
    await gen.aclose()
    assert g.stats()["active"] == [] and g.stats()["api_models"] == {}


async def test_stats_shape():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    tb = asyncio.create_task(hold("big-b", [], "b", ev))
    await settle()
    s = g.stats()
    assert s["busy"] is True and set(s) == {"busy", "api_models", "active", "waiting"}
    assert s["active"][0].keys() == {"kind", "model", "since_s"}
    assert s["waiting"][0].keys() == {"kind", "model", "waited_s"}
    ev.set()
    await asyncio.gather(ta, tb)
```

- [ ] **Step 2: Testleri yaz (görsel sırası; dosyanın tamamı değişir)**

`tests/test_model_gate_image.py`:

```python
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


async def test_image_spares_api_models_when_the_gate_is_disabled(monkeypatch):
    # Kapi kapaliyken (SEQUENTIAL_MODEL_LOADING=false) API istegi sirada beklemez ama model
    # yine de "API'de aktif" sayilir ve gorsel oncesi bosaltma onu atlar (eski davranis).
    unloaded = []

    async def fake_loaded(client):
        return ["qwen3.6:35b"]

    async def fake_size(client, name):
        return 22e9

    async def fake_unload(client, name):
        unloaded.append(name)

    monkeypatch.setattr(model_gate, "_loaded_models", fake_loaded)
    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_unload", fake_unload)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    async with model_gate.api_use("qwen3.6:35b"):
        async with model_gate.image():
            pass
    assert unloaded == []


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
```

- [ ] **Step 3: Testleri yaz (Ollama proxy)**

`tests/test_ollama_proxy_gate.py`:

```python
"""Ollama proxy (/api/v2/ollama/proxy/{id}/...) GPU kapisi: yerel baglanti sirali, uzak baglanti serbest."""
import asyncio
import json

import httpx
import pytest

from server import auth_v2, config
from server.database import User
from server.main import app
from server.routers import ollama_proxy
from server.services import model_gate

REAL = httpx.AsyncClient
LOCAL = {"id": "yerel", "is_local": True, "enabled": True, "api_key": "k-yerel",
         "base_url": "http://fake-ollama:11434"}
REMOTE = {"id": "uzak", "is_local": False, "enabled": True, "api_key": "k-uzak",
          "base_url": "http://remote-ollama:11434"}


def stream_json(payload: dict) -> httpx.Response:
    """Proxy yaniti aiter_raw() ile okur: hazir icerikli degil, akis tipi yanit gerekir."""
    return httpx.Response(200, headers={"content-type": "application/json"},
                          stream=httpx.ByteStream(json.dumps(payload).encode()))


class FakeOllama:
    def __init__(self):
        self.started, self.gates = [], {}

    def hold(self, model):
        self.gates[model] = asyncio.Event()

    def release(self, model):
        self.gates[model].set()

    async def __call__(self, request: httpx.Request):
        if request.method == "GET":
            return stream_json({"models": []})
        model = json.loads(request.content)["model"]
        self.started.append(model)
        ev = self.gates.get(model)
        if ev is not None:
            await ev.wait()
        return stream_json({"message": {"content": "merhaba"}, "done": True})


@pytest.fixture
async def env(monkeypatch):
    model_gate._reset_for_tests()
    fake = FakeOllama()

    async def fake_size(client, name):
        return 20e9 if name.startswith("big") else 1e9

    async def no_evict(client, model, keep):
        pass

    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_evict_other_big", no_evict)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", True)
    monkeypatch.setattr(ollama_proxy, "_load_connections", lambda: [LOCAL, REMOTE])
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: REAL(transport=httpx.MockTransport(fake), **kw))
    app.dependency_overrides[auth_v2.require_admin] = lambda: User(id=1, username="a", pass_hash="x", role="admin")
    client = REAL(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield fake, client
    await client.aclose()
    app.dependency_overrides.clear()
    model_gate._reset_for_tests()


def call(c, conn, model, path="api/chat"):
    key = {"yerel": "k-yerel", "uzak": "k-uzak"}[conn]
    return c.post(f"/api/v2/ollama/proxy/{conn}/{path}", headers={"Authorization": f"Bearer {key}"},
                  json={"model": model, "messages": []})


async def wait_until(cond, timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if cond():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("beklenen durum olusmadi")


async def test_local_connection_second_big_model_waits(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(call(c, "yerel", "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(call(c, "yerel", "big-b"))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    assert fake.started == ["big-a"]
    fake.release("big-a")
    r1, r2 = await asyncio.gather(t1, t2)
    assert (r1.status_code, r2.status_code) == (200, 200)
    assert fake.started == ["big-a", "big-b"]
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}


async def test_remote_connection_is_never_queued(env):
    fake, c = env
    fake.hold("big-a")
    fake.hold("big-b")
    t1 = asyncio.create_task(call(c, "uzak", "big-a"))
    t2 = asyncio.create_task(call(c, "uzak", "big-b"))
    await wait_until(lambda: sorted(fake.started) == ["big-a", "big-b"])
    assert model_gate.stats()["waiting"] == []
    fake.release("big-a")
    fake.release("big-b")
    assert [r.status_code for r in await asyncio.gather(t1, t2)] == [200, 200]


async def test_queue_timeout_is_a_503_before_anything_is_sent(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.2)
    fake.hold("big-a")
    t1 = asyncio.create_task(call(c, "yerel", "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await call(c, "yerel", "big-b")
    assert r.status_code == 503 and r.headers["retry-after"] == "30"
    assert "Sırada bekleme süresi doldu" in r.json()["detail"]
    assert fake.started == ["big-a"] and model_gate.stats()["waiting"] == []
    fake.release("big-a")
    await t1


async def test_non_model_paths_do_not_touch_the_gate(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(call(c, "yerel", "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await asyncio.wait_for(
        c.get("/api/v2/ollama/proxy/yerel/api/tags", headers={"Authorization": "Bearer k-yerel"}), 3)
    assert r.status_code == 200 and model_gate.stats()["waiting"] == []
    fake.release("big-a")
    await t1


async def test_client_that_gives_up_while_waiting_frees_its_place(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(call(c, "yerel", "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(call(c, "yerel", "big-b"))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    t2.cancel()
    await asyncio.gather(t2, return_exceptions=True)
    await wait_until(lambda: model_gate.stats()["waiting"] == [])
    fake.release("big-a")
    await t1
    r = await asyncio.wait_for(call(c, "yerel", "big-c"), 3)
    assert r.status_code == 200 and "big-b" not in fake.started


async def test_lease_is_released_when_the_upstream_fails(env, monkeypatch):
    fake, c = env

    async def boom(request):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: REAL(transport=httpx.MockTransport(boom), **kw))
    r = await call(c, "yerel", "big-a")
    assert r.status_code == 502
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}
```

- [ ] **Step 4: Testlerin başarısız olduğunu doğrula**

Run: `.venv/Scripts/python.exe -m pytest tests/test_model_gate_queue.py tests/test_model_gate_image.py tests/test_ollama_proxy_gate.py -q -p no:cacheprovider -x`
Expected: FAIL — `AttributeError: module 'server.services.model_gate' has no attribute '_reset_for_tests'` (fixture'larda).

- [ ] **Step 5: Ayarları ekle (`server/config.py`)**

Diff'i kaydedip uygula (`git apply --check --ignore-whitespace <dosya>` sonra `git apply --ignore-whitespace <dosya>`) ya da hunk'ı `Edit` ile uygula:

```diff
--- a/server/config.py
+++ b/server/config.py
@@ -55,9 +55,13 @@
 SUB_MODEL_KEEP_ALIVE = os.getenv("SUB_MODEL_KEEP_ALIVE", "0")
 # Bosaltmanin /api/ps'te gorulmesi icin azami bekleme (sn). Asilirsa devam edilir.
 MODEL_UNLOAD_TIMEOUT = float(os.getenv("MODEL_UNLOAD_TIMEOUT", "30"))
-# API baglantisi (/v1, Ollama proxy, MCP relay) istisnasi: sirayi beklemez ama
+# API baglantisi (/v1, Ollama proxy, MCP relay): GPU kapisindan gecer (yerel Ollama);
 # keep_alive bu tavani asamaz — is bitince model en gec bu sure icinde bosalir.
 API_KEEP_ALIVE = os.getenv("API_KEEP_ALIVE", "2m")
+# GPU kapisi (services/model_gate.py): API/MCP istegi sirada en cok bu kadar saniye bekler
+# (sonra 503 + Retry-After); akisli isteklerde beklerken bu aralikta SSE yorum satiri gider.
+GATE_QUEUE_TIMEOUT_S = float(os.getenv("GATE_QUEUE_TIMEOUT_S", "300"))
+GATE_KEEPALIVE_S = float(os.getenv("GATE_KEEPALIVE_S", "15"))
 # /v1 (OpenAI uyumlu) uclari icin varsayilan baglam penceresi. Oncelik:
 # istekteki num_ctx > baglantinin num_ctx'i (panel) > API_NUM_CTX > model katalogu.
 API_NUM_CTX = int(os.getenv("API_NUM_CTX", "32768"))
```

- [ ] **Step 6: `server/services/model_gate.py` dosyasının tamamını şununla değiştir**

(Dosya hâlâ `_DUR_PART`, `_seconds`, `api_keep_alive`, `_model_size`, `_is_big`, `_loaded_models`, `_unload`, `_evict_other_big` yardımcılarını **aynen** içerir; yeni olan baştaki durum/sınıflar ve sondaki `acquire`…`stats` bölümüdür.)

```python
"""Buyuk model sirasi (tek GPU + sistem RAM'i tasmasin) — model-benzesimli kapi.

Kapi, tek bir FIFO bekleme listesi ve "aktif talepler" kumesiyle calisir.
Talep turleri: model(ad) = buyuk, yerel Ollama modeli; image = ComfyUI isi.

Verme kurali: yeni talep yalniz (1) onunde bekleyen yoksa ve (2) aktif taleplerle
uyumluysa hemen verilir; degilse listenin sonuna girer. Uyumluluk: ayni buyuk
model = uyumlu (birlikte calisir); farkli buyuk model ya da image = uyumsuz.
Bir talep birakilinca liste bastan taranir, uyumlu oldugu surece sirayla verilir.

Yeni bir "donem" baslarken (aktif talep yokken) donemin lideri bellekteki BOSTAKI
diger buyuk modelleri bosaltir (keep_alive=0) ve /api/ps'ten dustukleri gorulene
kadar bekler; ayni doneme katilan talepler bu adimin bitmesini bekler.

Talepsiz gecenler: KUCUK modeller (boyut < BIG_MODEL_MIN_GB; orn. bge-m3, 7B
yardimcilar), uzak Ollama baglantilari (baska makinenin GPU'su) ve
SEQUENTIAL_MODEL_LOADING kapaliyken model talepleri. Gorsel talebi her zaman uygulanir
(16 GB'ta Ollama'nin buyuk modeli ile ComfyUI birlikte sigmaz).

API baglantilari (/v1, Ollama proxy, MCP): ayni kapidan gecer ama bekleme suresi
config.GATE_QUEUE_TIMEOUT_S ile sinirlidir (GateTimeout). keep_alive en fazla
config.API_KEEP_ALIVE olur. API'de aktif modeller (stats()["api_models"]) bosaltilmaz.
"""
import asyncio
import logging
import re
import time
from collections import Counter, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx

from .. import config

log = logging.getLogger(__name__)

_api_active: Counter = Counter()     # API'de aktif modeller (normalize ad -> istek sayisi)

_sizes: dict[str, int] = {}          # /api/tags boyut onbellegi (normalize ad -> bayt)
_sizes_at = 0.0
_SIZES_TTL = 300.0


def _norm(name: str | None) -> str:
    """Etiketsiz adlari Ollama'nin /api/ps bicimine getirir (bge-m3 -> bge-m3:latest)."""
    name = (name or "").strip()
    if name and ":" not in name.rsplit("/", 1)[-1]:
        name += ":latest"
    return name


# -- Kapi durumu --------------------------------------------------------------

class GateTimeout(Exception):
    """Sirada beklerken zaman asimi (API/MCP istekleri)."""


@dataclass(eq=False)
class _Claim:
    kind: str                        # "model" | "image"
    model: str                       # normalize ad ("" = image)
    keep: str | None = None
    since: float = field(default_factory=time.monotonic)


@dataclass(eq=False)
class _Period:
    ready: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass(eq=False)
class _Waiter:
    claim: _Claim
    fut: asyncio.Future
    enqueued: float = field(default_factory=time.monotonic)
    granted: bool = False
    leader: bool = False
    period: "_Period | None" = None


_active: list[_Claim] = []
_waiters: deque[_Waiter] = deque()
_period: "_Period | None" = None


def _reset_for_tests() -> None:
    global _period
    _active.clear()
    _waiters.clear()
    _api_active.clear()
    _period = None


def _compatible(claim: _Claim) -> bool:
    return all(a.kind == "model" and claim.kind == "model" and a.model == claim.model
               for a in _active)


def _dispatch() -> None:
    """Bekleme listesini bastan tarar; uyumlu oldugu surece talepleri verir (FIFO)."""
    global _period
    while _waiters:
        w = _waiters[0]
        if w.fut.done():                      # iptal / zaman asimi: listeden dus
            _waiters.popleft()
            continue
        if not _compatible(w.claim):
            return
        _waiters.popleft()
        w.leader = not _active                # aktif talep yoksa yeni donem baslar
        if w.leader:
            _period = _Period()
        w.period = _period
        _active.append(w.claim)
        w.granted = True
        w.fut.set_result(None)


def _remove_waiter(w: _Waiter) -> None:
    try:
        _waiters.remove(w)
    except ValueError:
        pass
    _dispatch()                               # bastaki kalktiysa arkadakiler ilerleyebilir


def _release_claim(claim: _Claim) -> None:
    global _period
    try:
        _active.remove(claim)
    except ValueError:
        return
    if not _active:
        _period = None
    _dispatch()


class Lease:
    """Kapi talebi. release() tekrar cagrilabilir (idempotent)."""

    __slots__ = ("_claim", "_api_key", "_open")

    def __init__(self, claim: "_Claim | None", api_key: str = ""):
        self._claim = claim
        self._api_key = api_key
        self._open = claim is not None or bool(api_key)
        if api_key:
            _api_active[api_key] += 1

    def release(self) -> None:
        if not self._open:
            return
        self._open = False
        if self._api_key:
            _api_active[self._api_key] -= 1
            if _api_active[self._api_key] <= 0:
                del _api_active[self._api_key]
        if self._claim is not None:
            _release_claim(self._claim)


_DUR_PART = re.compile(r"(-?\d+(?:\.\d+)?)(ns|us|µs|ms|s|m|h)")
_DUR_UNIT = {"ns": 1e-9, "us": 1e-6, "µs": 1e-6, "ms": 1e-3, "s": 1.0, "m": 60.0, "h": 3600.0}


def _seconds(value) -> float | None:
    """Ollama keep_alive degerini saniyeye cevirir ("2m", "1h30m", 300, "-1")."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace(" ", "")
    try:
        return float(s)
    except ValueError:
        pass
    parts = _DUR_PART.findall(s)
    if not parts or "".join(a + b for a, b in parts) != s:
        return None
    return sum(float(a) * _DUR_UNIT[b] for a, b in parts)


def api_keep_alive(requested=None):
    """API istekleri icin keep_alive: istemci daha KISA istediyse o, degilse tavan.

    Suresiz ("-1"), tavandan uzun veya okunamayan degerler tavana cekilir.
    """
    cap = _seconds(config.API_KEEP_ALIVE)
    req = _seconds(requested)
    if cap is not None and req is not None and 0 <= req <= cap:
        return requested
    return config.API_KEEP_ALIVE


# ── Dahili buyuk model sirasi ─────────────────────────────────────────────────

async def _model_size(client: httpx.AsyncClient, name: str) -> int | None:
    global _sizes_at
    key = _norm(name)
    if key not in _sizes or time.monotonic() - _sizes_at > _SIZES_TTL:
        try:
            r = await client.get(f"{config.OLLAMA_HOST}/api/tags")
            r.raise_for_status()
            fresh = {}
            for m in r.json().get("models", []):
                n = m.get("name") or m.get("model")
                if n:
                    fresh[_norm(n)] = int(m.get("size") or 0)
            _sizes.clear()
            _sizes.update(fresh)
            _sizes_at = time.monotonic()
        except Exception:
            pass
    return _sizes.get(key)


def _is_big(size: int | None) -> bool:
    # Boyutu bilinmeyen model guvenli tarafta kalsin: buyuk say.
    return size is None or size >= config.BIG_MODEL_MIN_GB * 1e9


async def _loaded_models(client: httpx.AsyncClient) -> list[str] | None:
    try:
        r = await client.get(f"{config.OLLAMA_HOST}/api/ps")
        r.raise_for_status()
        return [n for m in r.json().get("models", []) if (n := m.get("name") or m.get("model"))]
    except Exception:
        return None


async def _unload(client: httpx.AsyncClient, name: str) -> None:
    body = {"model": name, "prompt": "", "keep_alive": 0, "stream": False}
    try:
        r = await client.post(f"{config.OLLAMA_HOST}/api/generate", json=body)
        if r.status_code != 200:
            # Yalniz-embedding modelleri generate'i reddedebilir
            await client.post(f"{config.OLLAMA_HOST}/api/embed", json={"model": name, "input": [], "keep_alive": 0})
    except Exception:
        log.warning("Model bosaltilamadi: %s", name, exc_info=True)


async def _evict_other_big(client: httpx.AsyncClient, model: str, keep: str | None) -> None:
    spare = {_norm(model), _norm(keep)}
    loaded = await _loaded_models(client)
    if not loaded:
        return
    victims = {}
    for n in loaded:
        k = _norm(n)
        if k in spare or k in _api_active:
            continue
        if _is_big(await _model_size(client, n)):
            victims[k] = n
    if not victims:
        return
    log.info("Buyuk model sirasi: %s oncesi bosaltiliyor: %s", _norm(model), list(victims.values()))
    for name in victims.values():
        await _unload(client, name)

    deadline = time.monotonic() + config.MODEL_UNLOAD_TIMEOUT
    remaining = list(victims.values())
    while time.monotonic() < deadline:
        await asyncio.sleep(0.5)
        loaded = await _loaded_models(client)
        if loaded is None:
            return
        remaining = [n for n in loaded if _norm(n) in victims and _norm(n) not in _api_active]
        if not remaining:
            return
    # Ollama, istegi suren modeli istek bitene kadar bosaltmaz (orn. MCP
    # relay'in dogrudan cagrisi). Sonsuza dek beklemek yerine devam et.
    log.warning("Buyuk model sirasi: %s %.0f sn icinde bosalmadi; devam ediliyor",
                remaining, config.MODEL_UNLOAD_TIMEOUT)


async def _is_big_model(model: str) -> bool:
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            return _is_big(await _model_size(client, model))
    except Exception:
        return True


async def _prepare(claim: _Claim) -> None:
    """Yeni donemin lideri: bellekte bostaki diger buyuk modelleri bosaltir."""
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if claim.kind == "image":
                await _evict_other_big(client, "", None)
            else:
                await _evict_other_big(client, claim.model, claim.keep)
    except Exception:
        log.warning("Buyuk model sirasi kontrolu basarisiz", exc_info=True)


async def acquire(model: str | None, *, kind: str = "model", timeout: float | None = None,
                  keep: str | None = None, local: bool = True, api: bool = False) -> Lease:
    """Kapidan talep alir (gerekirse FIFO bekler). timeout=None: suresiz bekler.

    Talepsiz gecen durumlarda (kucuk model, uzak baglanti, kapi kapali) bos bir Lease doner;
    api=True ise model yine de "API'de aktif" sayilir (bosaltilmaz).
    """
    key = _norm(model) if kind == "model" else ""
    api_key = key if (api and kind == "model") else ""
    if kind == "model":
        if not key or not local or not config.SEQUENTIAL_MODEL_LOADING:
            return Lease(None, api_key)
        if not await _is_big_model(model):
            return Lease(None, api_key)
    claim = _Claim(kind=kind, model=key, keep=_norm(keep) if keep else None)
    waiter = _Waiter(claim=claim, fut=asyncio.get_running_loop().create_future())
    _waiters.append(waiter)
    _dispatch()
    try:
        await asyncio.wait_for(waiter.fut, timeout)
        if waiter.leader:
            try:
                await _prepare(claim)
            finally:
                waiter.period.ready.set()
        else:
            await waiter.period.ready.wait()
    except asyncio.TimeoutError:
        _remove_waiter(waiter)
        raise GateTimeout(f"{timeout:g} sn: {key or kind}") from None
    except BaseException:
        if waiter.granted:
            _release_claim(claim)
        else:
            _remove_waiter(waiter)
        raise
    return Lease(claim, api_key)


@asynccontextmanager
async def claim(model: str | None, *, kind: str = "model", timeout: float | None = None,
                keep: str | None = None, local: bool = True, api: bool = False):
    lease = await acquire(model, kind=kind, timeout=timeout, keep=keep, local=local, api=api)
    try:
        yield lease
    finally:
        lease.release()


async def acquire_ticks(model: str | None, *, local: bool = True, timeout: float | None = None,
                        tick: float | None = None):
    """API akislari icin: beklerken None (keepalive zamani), sonunda Lease yield eder.

    Zaman asiminda GateTimeout. Tuketici kapatirsa/iptal olursa bekleyen talep sirasindan cikar.
    """
    timeout = config.GATE_QUEUE_TIMEOUT_S if timeout is None else timeout
    tick = config.GATE_KEEPALIVE_S if tick is None else tick
    task = asyncio.ensure_future(acquire(model, local=local, timeout=timeout, api=True))
    delivered = False
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=tick)
            if done:
                lease = task.result()
                delivered = True
                yield lease
                return
            yield None
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        elif not delivered and not task.cancelled() and task.exception() is None:
            task.result().release()


@asynccontextmanager
async def api_use(model: str | None, *, local: bool = True, timeout: float | None = None):
    """API/MCP istegi: kapidan gecer, model istek suresince "API'de aktif" sayilir."""
    t = config.GATE_QUEUE_TIMEOUT_S if timeout is None else timeout
    async with claim(model, timeout=t, local=local, api=True):
        yield


@asynccontextmanager
async def internal(model: str | None, keep: str | None = None):
    """Dahili Ollama islemi. Buyuk modelse kapidan gecer (suresiz bekler); kucukse dogrudan calisir.

    keep: bosaltilmayacak orkestrator model (companion cagrilar icin).
    """
    if not config.SEQUENTIAL_MODEL_LOADING:
        yield
        return
    async with claim(model or config.MODEL_NAME, keep=keep):
        yield


@asynccontextmanager
async def image():
    """ComfyUI gorsel isi: kapida tek basina calisir ve baska buyuk model aktif degilken
    Ollama'daki TUM buyuk modelleri bosaltir (VRAM ComfyUI'ya kalir).
    SEQUENTIAL_MODEL_LOADING kapali olsa bile uygulanir: 16 GB'ta ikisi sigmaz."""
    async with claim("", kind="image"):
        yield


def stats() -> dict:
    now = time.monotonic()
    return {
        "busy": bool(_active),
        "api_models": dict(_api_active),
        "active": [{"kind": c.kind, "model": c.model, "since_s": round(now - c.since, 1)}
                   for c in _active],
        "waiting": [{"kind": w.claim.kind, "model": w.claim.model,
                     "waited_s": round(now - w.enqueued, 1)}
                    for w in _waiters if not w.fut.done()],
    }
```

- [ ] **Step 7: Ollama proxy'yi değiştir (`server/routers/ollama_proxy.py`)**

```diff
--- a/server/routers/ollama_proxy.py
+++ b/server/routers/ollama_proxy.py
@@ -108,8 +108,8 @@
     method = request.method
     body, ct = await _read_request_body(request)
 
-    # API istisnasi: sirali yukleme kapisini beklemez; keep_alive API tavanina
-    # kirpilir ve model istek suresince "API'de aktif" sayilir (bosaltilmaz).
+    # API baglantisi: yerel baglantida GPU kapisindan gecer (sira beklenir); keep_alive API
+    # tavanina kirpilir ve model istek suresince "API'de aktif" sayilir (bosaltilmaz).
     model = None
     if method == "POST" and body and path.strip("/") in _MODEL_RUN_PATHS:
         try:
@@ -126,7 +126,15 @@
                 if ctx > 0 and not opts.get("num_ctx"):
                     data["options"] = opts | {"num_ctx": ctx}
             body = json.dumps(data, ensure_ascii=False).encode("utf-8")
-    lease = model_gate.ApiLease(model)
+    try:
+        lease = await model_gate.acquire(model, local=bool(conn.get("is_local")), api=True,
+                                         timeout=config.GATE_QUEUE_TIMEOUT_S)
+    except model_gate.GateTimeout as e:
+        raise HTTPException(
+            status_code=503,
+            detail=f"Sırada bekleme süresi doldu ({e}). Daha sonra tekrar deneyin.",
+            headers={"Retry-After": "30"},
+        )
 
     # Client, yanit akisi bitene kadar ACIK kalmali; akis sonunda kapatilir.
     client = httpx.AsyncClient(timeout=_PROXY_TIMEOUT, follow_redirects=False)
```

- [ ] **Step 8: Testlerin geçtiğini doğrula**

Run: `.venv/Scripts/python.exe -m pytest tests/test_model_gate_queue.py tests/test_model_gate_image.py tests/test_ollama_proxy_gate.py -q -p no:cacheprovider`
Expected: PASS (`37 passed`: 28 + 3 + 6; ~30 sn sürer).

- [ ] **Step 9: Tam paketin yeşil kaldığını doğrula**

Run: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider -W error::pytest.PytestUnhandledThreadExceptionWarning`
Expected: `347 passed`. (`server/chat.py`, `routers/models.py`, `routers/rag.py`, görsel hattı ve `ollama_openai.py` `internal()`/`image()`/`api_use(model)` imzalarını değiştirmeden kullanmaya devam eder; `ollama_openai.py` bu görevde henüz eski haliyle çalışır, yalnızca keepalive ve 503 yoktur.)

---

### Task 2: OpenAI uyumlu uçlar (sohbet + completions) kapıdan geçer

**Files:**
- Modify: `server/routers/ollama_openai.py`
- Create: `tests/test_api_queue.py`

**Interfaces:**
- Consumes: `model_gate.acquire_ticks(model, *, local=True, timeout=None, tick=None)`, `model_gate.api_use(model, *, local=True, timeout=None)`, `model_gate.GateTimeout`, `config.GATE_QUEUE_TIMEOUT_S`, `config.GATE_KEEPALIVE_S` (Görev 1).
- Produces: `/api/v2/openai/v1/chat/completions` ve `/completions` yerel bağlantıda kapıdan geçer; akışlı yanıtlarda bekleme sırasında `: sirada` satırları; süre aşımında akışsız `503` + `Retry-After: 30` + `{"error": {"type": "queue_timeout", ...}}`, akışlı hata olayı + `[DONE]`.

- [ ] **Step 1: Testleri yaz**

`tests/test_api_queue.py`:

```python
"""API (/v1/chat/completions, /v1/completions) GPU kapisi: farkli buyuk model sirayla, ayni model birlikte."""
import asyncio
import json
import secrets

import httpx
import pytest

from server import config, database
from server.database import ApiKey, User
from server.main import app
from server.routers import ollama_openai
from server.routers.api_keys import _hash_key
from server.services import model_gate

REAL = httpx.AsyncClient
CHAT = "/api/v2/openai/v1/chat/completions"
COMP = "/api/v2/openai/v1/completions"
LOCAL = {"id": "__local_default__", "name": "Yerel", "is_local": True, "is_default": True,
         "enabled": True, "base_url": "http://fake-ollama:11434"}
REMOTE = {"id": "uzak1", "name": "Uzak", "is_local": False, "is_default": True,
          "enabled": True, "base_url": "http://remote-ollama:11434"}


class FakeOllama:
    """Ollama taklidi: hold(model) ile yanit tutulur, release(model) ile birakilir."""

    def __init__(self):
        self.started, self.finished, self.gates = [], [], {}

    def hold(self, model):
        self.gates[model] = asyncio.Event()

    def release(self, model):
        self.gates[model].set()

    async def __call__(self, request: httpx.Request):
        body = json.loads(request.content)
        model = body["model"]
        self.started.append(model)
        ev = self.gates.get(model)
        if ev is not None:
            await ev.wait()
        self.finished.append(model)
        if request.url.path.endswith("/api/generate"):
            if body.get("stream"):
                lines = [{"response": "mer", "done": False}, {"response": "", "done": True}]
                return httpx.Response(200, content=("\n".join(json.dumps(x) for x in lines) + "\n").encode())
            return httpx.Response(200, json={"response": "merhaba", "done": True,
                                             "prompt_eval_count": 1, "eval_count": 1})
        if body.get("stream"):
            lines = [{"message": {"content": "merhaba"}, "done": False},
                     {"message": {"content": ""}, "done": True, "prompt_eval_count": 1, "eval_count": 1}]
            return httpx.Response(200, content=("\n".join(json.dumps(x) for x in lines) + "\n").encode())
        return httpx.Response(200, json={"message": {"content": "merhaba"},
                                         "prompt_eval_count": 1, "eval_count": 1})


@pytest.fixture
async def env(monkeypatch):
    model_gate._reset_for_tests()
    fake = FakeOllama()

    async def fake_size(client, name):
        return 20e9 if name.startswith("big") else 1e9

    async def no_evict(client, model, keep):
        pass

    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_evict_other_big", no_evict)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", True)
    monkeypatch.setattr(ollama_openai, "_load_connections", lambda: [LOCAL])
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: REAL(transport=httpx.MockTransport(fake), **kw))
    raw = "loc_" + secrets.token_urlsafe(24)
    async with database.async_session_maker() as s:
        u = User(username="kuyruk", pass_hash="x", role="user")
        s.add(u)
        await s.flush()
        s.add(ApiKey(user_id=u.id, name="k", key_hash=_hash_key(raw), scopes=""))
        await s.commit()
    client = REAL(transport=httpx.ASGITransport(app=app), base_url="http://t",
                  headers={"Authorization": f"Bearer {raw}"})
    yield fake, client
    await client.aclose()
    model_gate._reset_for_tests()


async def wait_until(cond, timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if cond():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("beklenen durum olusmadi")


def chat(c, model, stream=False):
    return c.post(CHAT, json={"model": model, "messages": [{"role": "user", "content": "x"}],
                              "stream": stream})


async def test_second_big_model_waits_until_the_first_finishes(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(chat(c, "big-b"))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    await asyncio.sleep(0.1)
    assert fake.started == ["big-a"]                       # big-b henuz Ollama'ya ulasmadi
    fake.release("big-a")
    r1, r2 = await asyncio.gather(t1, t2)
    assert (r1.status_code, r2.status_code) == (200, 200)
    assert fake.started == ["big-a", "big-b"] and fake.finished[0] == "big-a"
    assert r2.json()["choices"][0]["message"]["content"] == "merhaba"
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}


async def test_same_big_model_requests_run_concurrently(env):
    fake, c = env
    fake.hold("big-a")
    tasks = [asyncio.create_task(chat(c, "big-a")) for _ in range(2)]
    await wait_until(lambda: fake.started == ["big-a", "big-a"])
    assert model_gate.stats()["waiting"] == []
    fake.release("big-a")
    assert [r.status_code for r in await asyncio.gather(*tasks)] == [200, 200]


async def test_small_model_passes_while_a_big_one_is_running(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await asyncio.wait_for(chat(c, "small-x"), 3)
    assert r.status_code == 200
    fake.release("big-a")
    await t1


async def test_remote_connection_bypasses_the_gate(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(ollama_openai, "_load_connections", lambda: [REMOTE])
    fake.hold("big-a")
    fake.hold("big-b")
    t1 = asyncio.create_task(chat(c, "big-a"))
    t2 = asyncio.create_task(chat(c, "big-b"))
    await wait_until(lambda: sorted(fake.started) == ["big-a", "big-b"])    # ikisi de aninda Ollama'da
    assert model_gate.stats()["waiting"] == []
    fake.release("big-a")
    fake.release("big-b")
    assert [r.status_code for r in await asyncio.gather(t1, t2)] == [200, 200]


async def test_nonstream_queue_timeout_is_a_503_with_retry_after(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.2)
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await chat(c, "big-b")
    assert r.status_code == 503 and r.headers["retry-after"] == "30"
    err = r.json()["error"]
    assert err["type"] == "queue_timeout" and "Sırada bekleme süresi doldu" in err["message"]
    assert fake.started == ["big-a"] and model_gate.stats()["waiting"] == []
    fake.release("big-a")
    assert (await t1).status_code == 200


async def test_stream_sends_keepalive_comments_while_waiting_then_the_answer(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_KEEPALIVE_S", 0.05)
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(chat(c, "big-b", stream=True))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    await asyncio.sleep(0.3)
    fake.release("big-a")
    r2 = await t2
    await t1
    assert r2.status_code == 200 and r2.headers["content-type"].startswith("text/event-stream")
    assert r2.text.count(": sirada") >= 2
    assert "merhaba" in r2.text and r2.text.rstrip().endswith("data: [DONE]")
    assert r2.text.index(": sirada") < r2.text.index("merhaba")


async def test_stream_queue_timeout_emits_an_error_event_and_done(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.2)
    monkeypatch.setattr(config, "GATE_KEEPALIVE_S", 0.05)
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await chat(c, "big-b", stream=True)
    assert r.status_code == 200
    assert "queue_timeout" in r.text and r.text.rstrip().endswith("data: [DONE]")
    assert "merhaba" not in r.text and fake.started == ["big-a"]
    assert model_gate.stats()["waiting"] == []
    fake.release("big-a")
    await t1


async def test_client_that_gives_up_while_waiting_frees_its_place(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(chat(c, "big-b"))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    t2.cancel()
    await asyncio.gather(t2, return_exceptions=True)
    await wait_until(lambda: model_gate.stats()["waiting"] == [])
    fake.release("big-a")
    await t1
    r = await asyncio.wait_for(chat(c, "big-c"), 3)               # kapi tikanmadi
    assert r.status_code == 200 and "big-b" not in fake.started


async def test_stream_client_disconnect_while_waiting_frees_its_place(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_KEEPALIVE_S", 0.05)
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(chat(c, "big-b", stream=True))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    t2.cancel()
    await asyncio.gather(t2, return_exceptions=True)
    await wait_until(lambda: model_gate.stats()["waiting"] == [])
    fake.release("big-a")
    await t1
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}


async def test_completions_endpoint_is_gated_too(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(c.post(COMP, json={"model": "big-a", "prompt": "x"}))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(c.post(COMP, json={"model": "big-b", "prompt": "x"}))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    assert fake.started == ["big-a"]
    fake.release("big-a")
    r1, r2 = await asyncio.gather(t1, t2)
    assert r1.json()["choices"][0]["text"] == "merhaba" and r2.status_code == 200
    assert fake.started == ["big-a", "big-b"]


async def test_completions_nonstream_timeout_and_stream_keepalive(env, monkeypatch):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(c.post(COMP, json={"model": "big-a", "prompt": "x"}))
    await wait_until(lambda: fake.started == ["big-a"])
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.2)
    monkeypatch.setattr(config, "GATE_KEEPALIVE_S", 0.05)
    r = await c.post(COMP, json={"model": "big-b", "prompt": "x"})
    assert r.status_code == 503 and r.headers["retry-after"] == "30"
    rs = await c.post(COMP, json={"model": "big-b", "prompt": "x", "stream": True})
    assert "queue_timeout" in rs.text and rs.text.rstrip().endswith("data: [DONE]")
    fake.release("big-a")
    await t1


async def test_slot_is_released_after_a_stream_completes(env):
    fake, c = env
    r = await chat(c, "big-a", stream=True)
    assert r.status_code == 200 and "merhaba" in r.text
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}
    r = await asyncio.wait_for(chat(c, "big-b"), 3)
    assert r.status_code == 200


async def test_gate_off_switch_lets_everything_through(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    fake.hold("big-a")
    fake.hold("big-b")
    t1 = asyncio.create_task(chat(c, "big-a"))
    t2 = asyncio.create_task(chat(c, "big-b"))
    await wait_until(lambda: sorted(fake.started) == ["big-a", "big-b"])
    assert model_gate.stats()["api_models"] == {"big-a:latest": 1, "big-b:latest": 1}
    fake.release("big-a")
    fake.release("big-b")
    await asyncio.gather(t1, t2)
```

- [ ] **Step 2: Testlerin başarısız olduğunu doğrula**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_queue.py -q -p no:cacheprovider`
Expected: `5 failed, 8 passed` — `test_remote_connection_bypasses_the_gate`, `test_nonstream_queue_timeout_is_a_503_with_retry_after`, `test_stream_sends_keepalive_comments_while_waiting_then_the_answer`, `test_stream_queue_timeout_emits_an_error_event_and_done`, `test_completions_nonstream_timeout_and_stream_keepalive` (uzak bağlantı henüz `local=False` ile geçmiyor; `GateTimeout` yakalanmıyor; keepalive yok).

- [ ] **Step 3: `server/routers/ollama_openai.py` dosyasını değiştir**

Diff'i uygula (7 hunk): `JSONResponse` içe aktarımı; `_is_local`/`_queue_timeout_*` yardımcıları; sohbet akışında talebin jeneratör içinde `acquire_ticks` ile alınması; akışsız sohbetin sarmalayıcı + iç fonksiyona ayrılması; `/completions` akışlı ve akışsız yolları.

```diff
--- a/server/routers/ollama_openai.py
+++ b/server/routers/ollama_openai.py
@@ -29,7 +29,7 @@
 
 import httpx
 from fastapi import APIRouter, Depends, HTTPException, Request
-from fastapi.responses import StreamingResponse
+from fastapi.responses import JSONResponse, StreamingResponse
 from pydantic import BaseModel, Field
 from sqlalchemy.ext.asyncio import AsyncSession
 
@@ -159,6 +159,25 @@
 
 
 # --- Ortak yardimcilar -------------------------------------------------------
+
+def _is_local(conn: dict) -> bool:
+    """GPU kapisi yalniz yerel (bu makinenin GPU'su) Ollama icin gecerlidir."""
+    return bool(conn.get("is_local"))
+
+
+def _queue_timeout_body(e: Exception) -> dict:
+    return {"error": {"message": f"Sırada bekleme süresi doldu ({e}). Daha sonra tekrar deneyin.",
+                      "type": "queue_timeout"}}
+
+
+def _queue_timeout_event(e: Exception) -> str:
+    return f"data: {json.dumps(_queue_timeout_body(e), ensure_ascii=False)}\n\n"
+
+
+def _queue_timeout_response(e: Exception) -> JSONResponse:
+    return JSONResponse(status_code=503, content=_queue_timeout_body(e),
+                        headers={"Retry-After": "30"})
+
 
 def _extract_bearer(request: Request) -> str | None:
     auth = request.headers.get("authorization", "")
@@ -329,10 +348,21 @@
         idx += 1
         return f"data: {json.dumps(out, ensure_ascii=False)}\n\n"
 
+    lease = None
     try:
-        async with model_gate.api_use(ollama_payload["model"]), \
-                client.stream("POST", f"{base}/api/chat",
-                              json=ollama_payload, headers=headers) as resp:
+        try:
+            async for item in model_gate.acquire_ticks(
+                    ollama_payload["model"], local=_is_local(conn)):
+                if item is None:
+                    yield ": sirada\n\n"      # SSE yorum satiri: baglanti bosta kapanmasin
+                else:
+                    lease = item
+        except model_gate.GateTimeout as e:
+            yield _queue_timeout_event(e)
+            yield "data: [DONE]\n\n"
+            return
+        async with client.stream("POST", f"{base}/api/chat",
+                                 json=ollama_payload, headers=headers) as resp:
             if resp.status_code != 200:
                 text = await resp.aread()
                 yield f"data: {json.dumps({'error': {'message': text.decode('utf-8', 'replace')[:500], 'type': 'ollama_error'}})}\n\n"
@@ -381,10 +411,20 @@
                     break
             yield "data: [DONE]\n\n"
     finally:
+        if lease is not None:
+            lease.release()
         await client.aclose()
 
 
-async def _openai_chat_nonstream(
+async def _openai_chat_nonstream(conn: dict, ollama_payload: dict):
+    """Sira beklerken zaman asimi olursa OpenAI bicimli 503 doner."""
+    try:
+        return await _openai_chat_nonstream_inner(conn, ollama_payload)
+    except model_gate.GateTimeout as e:
+        return _queue_timeout_response(e)
+
+
+async def _openai_chat_nonstream_inner(
     conn: dict,
     ollama_payload: dict,
 ) -> dict:
@@ -393,7 +433,7 @@
     headers = {}
     if conn.get("api_key"):
         headers["Authorization"] = f"Bearer {conn['api_key']}"
-    async with model_gate.api_use(ollama_payload["model"]), \
+    async with model_gate.api_use(ollama_payload["model"], local=_is_local(conn)), \
             httpx.AsyncClient(timeout=_OPENAI_TIMEOUT) as client:
         r = await client.post(f"{base}/api/chat", json=ollama_payload, headers=headers)
         if r.status_code != 200:
@@ -533,10 +573,20 @@
         async def gen():
             client = httpx.AsyncClient(timeout=_OPENAI_TIMEOUT)
             idx = 0
+            lease = None
             try:
-                async with model_gate.api_use(req.model), \
-                        client.stream("POST", f"{base}/api/generate",
-                                      json=ollama_payload, headers=headers) as resp:
+                try:
+                    async for item in model_gate.acquire_ticks(req.model, local=_is_local(conn)):
+                        if item is None:
+                            yield ": sirada\n\n"
+                        else:
+                            lease = item
+                except model_gate.GateTimeout as e:
+                    yield _queue_timeout_event(e)
+                    yield "data: [DONE]\n\n"
+                    return
+                async with client.stream("POST", f"{base}/api/generate",
+                                         json=ollama_payload, headers=headers) as resp:
                     async for line in resp.aiter_lines():
                         if not line:
                             continue
@@ -564,30 +614,35 @@
                             break
                     yield "data: [DONE]\n\n"
             finally:
+                if lease is not None:
+                    lease.release()
                 await client.aclose()
         return StreamingResponse(gen(), media_type="text/event-stream",
                                  headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
 
-    async with model_gate.api_use(req.model), \
-            httpx.AsyncClient(timeout=_OPENAI_TIMEOUT) as client:
-        r = await client.post(f"{base}/api/generate", json=ollama_payload, headers=headers)
-        if r.status_code != 200:
-            raise HTTPException(status_code=502,
-                                detail=f"Ollama hatasi {r.status_code}: {r.text[:500]}")
-        data = r.json()
-        return {
-            "id": f"cmpl-{conn['id']}",
-            "object": "text_completion",
-            "created": int(time.time()),
-            "model": req.model,
-            "choices": [{
-                "index": 0,
-                "text": data.get("response", ""),
-                "finish_reason": "stop",
-            }],
-            "usage": {
-                "prompt_tokens": data.get("prompt_eval_count", 0),
-                "completion_tokens": data.get("eval_count", 0),
-                "total_tokens": (data.get("prompt_eval_count", 0) + data.get("eval_count", 0)),
-            },
-        }
+    try:
+        async with model_gate.api_use(req.model, local=_is_local(conn)), \
+                httpx.AsyncClient(timeout=_OPENAI_TIMEOUT) as client:
+            r = await client.post(f"{base}/api/generate", json=ollama_payload, headers=headers)
+            if r.status_code != 200:
+                raise HTTPException(status_code=502,
+                                    detail=f"Ollama hatasi {r.status_code}: {r.text[:500]}")
+            data = r.json()
+            return {
+                "id": f"cmpl-{conn['id']}",
+                "object": "text_completion",
+                "created": int(time.time()),
+                "model": req.model,
+                "choices": [{
+                    "index": 0,
+                    "text": data.get("response", ""),
+                    "finish_reason": "stop",
+                }],
+                "usage": {
+                    "prompt_tokens": data.get("prompt_eval_count", 0),
+                    "completion_tokens": data.get("eval_count", 0),
+                    "total_tokens": (data.get("prompt_eval_count", 0) + data.get("eval_count", 0)),
+                },
+            }
+    except model_gate.GateTimeout as e:
+        return _queue_timeout_response(e)
```

- [ ] **Step 4: Testlerin geçtiğini doğrula**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api_queue.py -q -p no:cacheprovider -W error::pytest.PytestUnhandledThreadExceptionWarning`
Expected: `13 passed`.

- [ ] **Step 5: Tam paket**

Run: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider -W error::pytest.PytestUnhandledThreadExceptionWarning`
Expected: `360 passed`.

---

### Task 3: `derin_analiz` uygulamanın API'sinden geçer

**Files:**
- Create: `mcp/api_chat.py`
- Modify: `mcp/ollama_mcp.py`
- Create: `tests/test_mcp_api_chat.py`
- Modify: `tests/test_mcp_tools.py`

**Interfaces:**
- Produces: `api_chat.chat(model: str, prompt: str, *, transport=None) -> str` — hataları istisna değil metin olarak döner (`NOT_CONFIGURED`, `[Sırada bekleme süresi doldu] ...`, `[API hatası <kod>] ...`, `[API geçersiz yanıt verdi]`); `api_chat.CHAT_PATH`, `api_chat.NOT_CONFIGURED`.
- Consumes: Görev 2'nin `503`/`queue_timeout` yanıtı (`{"error": {"message": ...}}`) ve `/api/v2/openai/v1/chat/completions`.
- `ollama_mcp.derin_analiz(soru, baglam="")` artık `api_chat.chat(REASONER_MODEL, prompt)` çağırır; `ollama_mcp._chat` ve `KEEP_ALIVE` kalkar; `_resolve_connection`, `OLLAMA_CONNECTION_ID` yalnız `modelleri_listele` için kalır.

- [ ] **Step 1: Testleri yaz**

`tests/test_mcp_api_chat.py`:

```python
"""derin_analiz'in uygulama API'sine istemcisi (mcp/api_chat.py)."""
import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
import api_chat  # noqa: E402


def ok(content="cevap"):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("LOCALAGENT_API_BASE", "http://app:9000/")
    monkeypatch.setenv("LOCALAGENT_API_KEY", "loc_secret")


async def test_not_configured_without_key(monkeypatch):
    monkeypatch.delenv("LOCALAGENT_API_KEY")
    assert await api_chat.chat("m", "p") == api_chat.NOT_CONFIGURED


async def test_request_shape_and_stripped_answer():
    seen = []

    def handler(request):
        seen.append(request)
        return ok("  cevap  ")

    out = await api_chat.chat("gpt-oss:120b", "soru", transport=httpx.MockTransport(handler))
    req = seen[0]
    assert out == "cevap"
    assert str(req.url) == "http://app:9000/api/v2/openai/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer loc_secret"
    body = json.loads(req.content)
    assert body == {"model": "gpt-oss:120b", "stream": False,
                    "messages": [{"role": "user", "content": "soru"}]}


async def test_default_base_url(monkeypatch):
    monkeypatch.delenv("LOCALAGENT_API_BASE")
    urls = []

    def handler(request):
        urls.append(str(request.url))
        return ok()

    await api_chat.chat("m", "p", transport=httpx.MockTransport(handler))
    assert urls == ["http://127.0.0.1:9000/api/v2/openai/v1/chat/completions"]


async def test_queue_timeout_503_is_reported_as_text():
    body = {"error": {"message": "Sırada bekleme süresi doldu (300 sn). Daha sonra tekrar deneyin.",
                      "type": "queue_timeout"}}
    out = await api_chat.chat("m", "p", transport=httpx.MockTransport(
        lambda r: httpx.Response(503, json=body, headers={"Retry-After": "30"})))
    assert out.startswith("[Sırada bekleme süresi doldu]") and "300 sn" in out


@pytest.mark.parametrize("status,payload,expected", [
    (401, {"detail": "Geçersiz API anahtari."}, "[API hatası 401] Geçersiz API anahtari."),
    (502, {"detail": "Ollama hatasi 500: x"}, "[API hatası 502] Ollama hatasi 500: x"),
    (500, "düz metin", "[API hatası 500] düz metin"),
])
async def test_other_errors_are_text(status, payload, expected):
    resp = httpx.Response(status, json=payload) if isinstance(payload, dict) else httpx.Response(status, text=payload)
    assert await api_chat.chat("m", "p", transport=httpx.MockTransport(lambda r: resp)) == expected


async def test_connection_error_is_text():
    def handler(request):
        raise httpx.ConnectError("refused")

    out = await api_chat.chat("m", "p", transport=httpx.MockTransport(handler))
    assert "ulaşılamadı" in out and "http://app:9000" in out


@pytest.mark.parametrize("resp", [
    httpx.Response(200, text="<html>bad gateway</html>"),
    httpx.Response(200, json={"choices": []}),
    httpx.Response(200, json={"no": "choices"}),
    httpx.Response(200, json=["liste"]),
])
async def test_invalid_success_bodies_do_not_crash(resp):
    out = await api_chat.chat("m", "p", transport=httpx.MockTransport(lambda r: resp))
    assert out == "[API geçersiz yanıt verdi]"


async def test_null_content_becomes_empty_string():
    out = await api_chat.chat("m", "p", transport=httpx.MockTransport(lambda r: ok(None)))
    assert out == ""
```

`tests/test_mcp_tools.py` değişiklikleri (`_patch_http` fabrikası `transport=` anahtarını yok sayar; silinen parçalar listesine `_chat`, `KEEP_ALIVE`; dört eski `derin_analiz` testi beş yeni testle değişir):

```diff
--- a/tests/test_mcp_tools.py
+++ b/tests/test_mcp_tools.py
@@ -15,6 +15,8 @@
 
 def _patch_http(monkeypatch, handler, seen=None):
     def factory(**kw):
+        kw.pop("transport", None)
+
         def wrapped(request):
             if seen is not None:
                 seen.append(request)
@@ -30,7 +32,7 @@
 
 @pytest.mark.parametrize("name", ["genel_sohbet", "kod_yaz", "web_ara", "yerel_sohbet", "uzaktan_sohbet",
                                   "uzaktan_modelleri_listele", "_load_remote_connection", "_list_remote_models",
-                                  "CHAT_MODEL", "CODER_MODEL"])
+                                  "CHAT_MODEL", "CODER_MODEL", "_chat", "KEEP_ALIVE"])
 def test_removed_pieces_are_really_gone(name):
     assert not hasattr(ollama_mcp, name)
 
@@ -41,41 +43,54 @@
         assert (t.description or "").strip(), t.name
 
 
-async def test_derin_analiz_uses_the_reasoner_model_with_context(monkeypatch):
+async def test_derin_analiz_goes_through_the_apps_api_with_the_reasoner_model(monkeypatch):
     seen = {}
 
-    async def fake_chat(model, prompt, system="", num_ctx=0, base_url=None, api_key=None):
-        seen.update(model=model, prompt=prompt, base_url=base_url, api_key=api_key)
+    async def fake_chat(model, prompt, *, transport=None):
+        seen.update(model=model, prompt=prompt)
         return "sonuc"
 
-    monkeypatch.setattr(ollama_mcp, "_chat", fake_chat)
-    monkeypatch.setattr(ollama_mcp, "OLLAMA_CONNECTION_ID", "")
+    monkeypatch.setattr(ollama_mcp.api_chat, "chat", fake_chat)
     assert await ollama_mcp.derin_analiz("neden?", "kisa baglam") == "sonuc"
     assert seen["model"] == ollama_mcp.REASONER_MODEL == "gpt-oss:120b"
     assert seen["prompt"] == "BAGLAM:\nkisa baglam\n\nSORU/GOREV:\nneden?"
-    assert seen["base_url"] == ollama_mcp.OLLAMA_HOST.rstrip("/") and seen["api_key"] is None
     assert await ollama_mcp.derin_analiz("yalniz soru") == "sonuc" and seen["prompt"] == "yalniz soru"
 
 
-async def test_chat_sends_keep_alive_so_the_big_model_unloads_afterwards(monkeypatch):
-    seen = []
-    _patch_http(monkeypatch, lambda r: httpx.Response(200, json={"message": {"content": "<think>x</think>cevap"}}), seen)
-    out = await ollama_mcp.derin_analiz("soru")
-    body = json.loads(seen[0].content)
-    assert out == "cevap"                                    # dusunme blogu ayiklanir
-    assert body["model"] == "gpt-oss:120b" and body["stream"] is False
-    assert body["keep_alive"] == ollama_mcp.KEEP_ALIVE == "2m"
-    assert str(seen[0].url).endswith("/api/chat")
+async def test_derin_analiz_never_calls_ollama_directly(monkeypatch):
+    urls = []
+
+    def handler(request):
+        urls.append(str(request.url))
+        return httpx.Response(200, json={"choices": [{"message": {"content": "<think>x</think>cevap"}}]})
+
+    _patch_http(monkeypatch, handler)
+    monkeypatch.setenv("LOCALAGENT_API_KEY", "loc_x")
+    monkeypatch.setenv("LOCALAGENT_API_BASE", "http://app:9000")
+    assert await ollama_mcp.derin_analiz("soru") == "cevap"            # dusunme blogu ayiklanir
+    assert urls == ["http://app:9000/api/v2/openai/v1/chat/completions"]
+    assert not any(":11434" in u or u.endswith("/api/chat") for u in urls)
 
 
-async def test_derin_analiz_reports_ollama_errors_as_text(monkeypatch):
-    _patch_http(monkeypatch, lambda r: httpx.Response(500, text="model yuklenemedi"))
+async def test_derin_analiz_without_key_says_not_configured(monkeypatch):
+    monkeypatch.delenv("LOCALAGENT_API_KEY", raising=False)
     out = await ollama_mcp.derin_analiz("soru")
-    assert out.startswith("[Ollama hatasi 500]") and "model yuklenemedi" in out
+    assert "yapılandırılmamış" in out and "LOCALAGENT_API_KEY" in out
+
+
+async def test_derin_analiz_reports_queue_timeout_as_text(monkeypatch):
+    body = {"error": {"message": "Sırada bekleme süresi doldu (300 sn).", "type": "queue_timeout"}}
+    _patch_http(monkeypatch, lambda r: httpx.Response(503, json=body))
+    monkeypatch.setenv("LOCALAGENT_API_KEY", "loc_x")
+    out = await ollama_mcp.derin_analiz("soru")
+    assert out.startswith("[Sırada bekleme süresi doldu]")
 
 
 async def test_derin_analiz_empty_reply_is_marked(monkeypatch):
-    _patch_http(monkeypatch, lambda r: httpx.Response(200, json={"message": {"content": "  "}}))
+    async def fake_chat(model, prompt, *, transport=None):
+        return "  "
+
+    monkeypatch.setattr(ollama_mcp.api_chat, "chat", fake_chat)
     assert await ollama_mcp.derin_analiz("soru") == "[Bos yanit]"
 
 
```

- [ ] **Step 2: Testlerin başarısız olduğunu doğrula**

Run: `.venv/Scripts/python.exe -m pytest tests/test_mcp_api_chat.py tests/test_mcp_tools.py -q -p no:cacheprovider`
Expected: FAIL — `ModuleNotFoundError: No module named 'api_chat'` (`test_mcp_api_chat.py`) ve `test_mcp_tools.py` içindeki yeni `derin_analiz` testleri (`AttributeError: module 'ollama_mcp' has no attribute 'api_chat'`).

- [ ] **Step 3: `mcp/api_chat.py` oluştur**

```python
"""derin_analiz icin uygulamanin OpenAI uyumlu sohbet ucuna istemci (FastMCP'den bagimsiz; test edilebilir).

Istek dogrudan Ollama'ya degil uygulamanin API'sine gider; boylece GPU kapisindan (kuyruk) gecer.

Ortam degiskenleri:
  LOCALAGENT_API_BASE  (vars. http://127.0.0.1:9000)
  LOCALAGENT_API_KEY   (loc_... kisisel API anahtari; yoksa "yapilandirilmamis" metni doner)
"""
import os

import httpx

CHAT_PATH = "/api/v2/openai/v1/chat/completions"
NOT_CONFIGURED = "Derin analiz yapılandırılmamış: LOCALAGENT_API_KEY tanımlı değil."


def _detail(r: httpx.Response) -> str:
    try:
        data = r.json()
    except ValueError:
        return r.text[:200]
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if data.get("detail"):
            return str(data["detail"])
    return r.text[:200]


async def chat(model: str, prompt: str, *, transport=None) -> str:
    """Tek atimlik sohbet. Hatalari istisna degil, arac cikti metni olarak dondurur."""
    key = os.getenv("LOCALAGENT_API_KEY", "").strip()
    if not key:
        return NOT_CONFIGURED
    base = os.getenv("LOCALAGENT_API_BASE", "http://127.0.0.1:9000").rstrip("/")
    body = {"model": model, "stream": False,
            "messages": [{"role": "user", "content": prompt}]}
    # 120B buyuk olcude CPU'da calisir ve sirada beklenebilir: okuma suresi uzun.
    timeout = httpx.Timeout(connect=10.0, read=3600.0, write=60.0, pool=10.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            r = await client.post(f"{base}{CHAT_PATH}", json=body,
                                  headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as e:
        return f"Uygulama API'sine ulaşılamadı ({base}): {e}"
    if r.status_code == 503:
        return f"[Sırada bekleme süresi doldu] {_detail(r)}"
    if r.status_code != 200:
        return f"[API hatası {r.status_code}] {_detail(r)}"
    try:
        return (r.json()["choices"][0]["message"].get("content") or "").strip()
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return "[API geçersiz yanıt verdi]"
```

- [ ] **Step 4: `mcp/ollama_mcp.py` dosyasını değiştir**

Diff: başlık/ayar listesi, `import api_chat`, `MCP_KEEP_ALIVE`/`KEEP_ALIVE` ve `_chat` kaldırılır, `derin_analiz` API'den geçer.

```diff
--- a/mcp/ollama_mcp.py
+++ b/mcp/ollama_mcp.py
@@ -3,14 +3,13 @@
 Claude Desktop / Cowork / OpenCode'a stdio MCP olarak eklenir (bkz. mcp/README.md).
 Araclar (yalnizca 3 tane):
   * derin_analiz      → MCP_REASONER_MODEL (vars. gpt-oss:120b) — YAVAS ama guclu;
-                        model is bitince en gec MCP_KEEP_ALIVE sonra bellekten cikar
+                        uygulamanin API'sinden (GPU kuyrugu) gecer, LOCALAGENT_API_KEY gerekir
   * modelleri_listele → diskteki + bellekte yuklu Ollama modelleri
   * generate_image    → yerel ComfyUI ile gorsel uretir (LOCALAGENT_API_KEY gerekir)
 
 Ortam degiskenleri:
   OLLAMA_HOST          (vars. http://127.0.0.1:11434)
   MCP_REASONER_MODEL   (vars. gpt-oss:120b)
-  MCP_KEEP_ALIVE       (vars. 2m)
   OLLAMA_CONNECTION_ID (opsiyonel) → data/ollama_connections.json'daki baglanti
   LOCALAGENT_API_BASE / LOCALAGENT_API_KEY / IMAGE_SAVE_ROOTS
 
@@ -31,14 +30,11 @@
 import httpx
 from mcp.server.fastmcp import FastMCP, Image
 
+import api_chat
 import image_client
 
 OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
 REASONER_MODEL = os.getenv("MCP_REASONER_MODEL", "gpt-oss:120b")
-# Relay bir API baglantisidir: sirali yukleme kapisini beklemez, bu yuzden
-# model is bitince en gec bu sure icinde bellekten cikmali (panel: API_KEEP_ALIVE).
-KEEP_ALIVE = os.getenv("MCP_KEEP_ALIVE", "2m")
-
 # Uzak baglanti env'si: "__local_default__" veya bos ise yerel Ollama kullanilir.
 OLLAMA_CONNECTION_ID = os.getenv("OLLAMA_CONNECTION_ID", "").strip()
 OLLAMA_PROXY_DOMAIN = os.getenv("OLLAMA_PROXY_DOMAIN", "api.rorcun.com")
@@ -98,51 +94,22 @@
     return text.strip()
 
 
-async def _chat(model: str, prompt: str, system: str = "",
-                num_ctx: int = 16384,
-                base_url: str | None = None, api_key: str | None = None) -> str:
-    host = (base_url or _default_host()).rstrip("/")
-    messages = []
-    if system:
-        messages.append({"role": "system", "content": system})
-    messages.append({"role": "user", "content": prompt})
-    payload = {
-        "model": model,
-        "messages": messages,
-        "stream": False,
-        "options": {"num_ctx": num_ctx},
-        "keep_alive": KEEP_ALIVE,
-    }
-    headers = {}
-    if api_key:
-        headers["Authorization"] = f"Bearer {api_key}"
-    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
-        r = await client.post(f"{host}/api/chat", json=payload, headers=headers)
-        if r.status_code != 200:
-            return f"[Ollama hatasi {r.status_code}] {r.text[:300]}"
-        data = r.json()
-        msg = data.get("message") or {}
-        # Ollama, thinking'i ayri alanda dondurebilir — nihai icerigi tercih et
-        content = (msg.get("content") or "").strip()
-        return _strip_thinking(content) or "[Bos yanit]"
-
-
 @mcp.tool()
 async def derin_analiz(soru: str, baglam: str = "") -> str:
-    """Ortak varsayılan Ollama bağlantısı üzerinden güçlü modelle derin analiz.
-
-    Karmaşık analiz, çok adımlı planlama, zor matematik/mantık soruları için.
-    UYARI: Model büyük ölçüde CPU'da çalışabilir — yanıt DAKİKALAR sürebilir.
-    Basit sorular için bunu KULLANMA.
+    """En guclu yerel modelle derin analiz (uygulamanin GPU kuyrugundan gecer).
+
+    Karmasik analiz, cok adimli planlama, zor matematik/mantik sorulari icin.
+    UYARI: Model buyuk olcude CPU'da calisabilir — yanit DAKIKALAR surebilir; baska bir
+    model ya da gorsel isi surerken sirada beklemesi gerekebilir (en cok birkac dakika,
+    sonra "Sirada bekleme suresi doldu" doner). Basit sorular icin bunu KULLANMA.
 
     Args:
-        soru: Analiz edilecek soru/görev.
-        baglam: (opsiyonel) İlgili arka plan bilgisi, veri veya kod.
+        soru: Analiz edilecek soru/gorev.
+        baglam: (opsiyonel) Ilgili arka plan bilgisi, veri veya kod.
     """
     prompt = soru if not baglam else f"BAGLAM:\n{baglam}\n\nSORU/GOREV:\n{soru}"
-    host, key = _resolve_connection()
-    return await _chat(REASONER_MODEL, prompt, num_ctx=16384,
-                       base_url=host, api_key=key)
+    text = await api_chat.chat(REASONER_MODEL, prompt)
+    return _strip_thinking(text) or "[Bos yanit]"
 
 
 @mcp.tool()
```

- [ ] **Step 5: Testlerin geçtiğini doğrula**

Run: `.venv/Scripts/python.exe -m pytest tests/test_mcp_api_chat.py tests/test_mcp_tools.py tests/test_mcp_image_client.py -q -p no:cacheprovider`
Expected: PASS (`57 passed`: 13 + 25 + 19).

- [ ] **Step 6: MCP sürecinin gerçekten ayağa kalktığını doğrula (stdio)**

Run: `.venv/Scripts/python.exe -c "import asyncio, sys; sys.path.insert(0, 'mcp'); import ollama_mcp; print(sorted(t.name for t in asyncio.run(ollama_mcp.mcp.list_tools())))"`
Expected: `['derin_analiz', 'generate_image', 'modelleri_listele']`

- [ ] **Step 7: Tam paket**

Run: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider -W error::pytest.PytestUnhandledThreadExceptionWarning`
Expected: `376 passed`.

---

### Task 4: Belgeler, canlı kontrol betiği ve son doğrulama

**Files:**
- Modify: `README.md` (yeni bölüm, `## Aider / uzak vibe coding` başlığından hemen önce)
- Modify: `mcp/README.md`, `mcp/claude_desktop_config.example.json`, `set_env.example.bat`
- Create: `scripts/gate_smoke.py`

- [ ] **Step 1: `README.md` bölümü**

`README.md` içinde `## Aider / uzak vibe coding` satırının hemen ÜSTÜNE (Edit aracıyla; dosya UTF-8) şu bölümü ekle:

```markdown
## İstek kuyruğu (GPU kapısı)

Tek GPU'yu paylaşan ağır istekler (web sohbet, OpenAI uyumlu API, MCP `derin_analiz`, görsel işleri, dahili özet/embedding) **geliş sırasıyla** çalışır:

- **Aynı büyük model** birlikte çalışır (örn. OpenCode alt ajanları birbirini beklemez).
- **Farklı büyük model** ya da **görsel işi** sırayla bekler; çalışan bir API modeli varken görsel işi `waiting_gpu` aşamasında bekler.
- Küçük modeller (`BIG_MODEL_MIN_GB` altı), uzak Ollama bağlantıları ve `SEQUENTIAL_MODEL_LOADING=false` iken model istekleri sıraya girmez.
- API/MCP isteği sırada en çok `GATE_QUEUE_TIMEOUT_S` (vars. **300 sn**) bekler; dolarsa akışsız istek `503` + `Retry-After: 30` (`{"error":{"type":"queue_timeout"}}`), akışlı istek hata olayı alır. Beklerken akışlı isteklere her `GATE_KEEPALIVE_S` (vars. 15 sn) saniyede bir `: sirada` yorum satırı gider. Bu süre yalnız **sıra beklemeyi** sınırlar, üretimin süresini değil. Web sohbet ve görsel işleri süresiz bekler.
- Durum: `GET /api/v2/health` → `model_gate` (`active`, `waiting`, `api_models`).
```

- [ ] **Step 2: `mcp/README.md` düzenlemeleri**

`derin_analiz` satırı — eski:

```
| `derin_analiz` | `gpt-oss:120b` | Derin muhakeme, çok adımlı analiz (**yavaş** — dakikalar sürebilir). Model işi bitirince en geç `MCP_KEEP_ALIVE` (vars. 2 dk) sonra bellekten çıkar |
```

yeni:

```
| `derin_analiz` | `gpt-oss:120b` | Derin muhakeme, çok adımlı analiz (**yavaş** — dakikalar sürebilir). Uygulamanın API'sinden (GPU kuyruğu) geçer; `LOCALAGENT_API_KEY` gerekir. Model işi bitirince en geç `API_KEEP_ALIVE` (vars. 2 dk) sonra bellekten çıkar |
```

Kurulum JSON'u — eski:

```
           "OLLAMA_HOST": "http://127.0.0.1:11434",
           "MCP_REASONER_MODEL": "gpt-oss:120b"
```

yeni:

```
           "OLLAMA_HOST": "http://127.0.0.1:11434",
           "MCP_REASONER_MODEL": "gpt-oss:120b",
           "LOCALAGENT_API_BASE": "http://127.0.0.1:9000",
           "LOCALAGENT_API_KEY": "loc_BURAYA_ANAHTAR"
```

Notlar — eski:

```
- **Kuyruk çekişmesi:** Web arayüzü ile MCP aynı Ollama'yı kullanır; aynı anda
  iki büyük istek birbirini bekletir/model takası yaratır.
```

yeni:

```
- **GPU kuyruğu:** Web arayüzü, API ve MCP aynı GPU kapısından geçer: aynı büyük model
  birlikte çalışır, farklı büyük model ya da görsel işi geliş sırasıyla bekler. API/MCP isteği
  sırada en çok `GATE_QUEUE_TIMEOUT_S` (vars. 300 sn) bekler, sonra "Sırada bekleme süresi doldu"
  döner. Panelden başlatılan relay konteyner içinde çalışır; `derin_analiz` için `.env`'e
  `LOCALAGENT_API_KEY=loc_...` ekleyin.
```

`mcp/claude_desktop_config.example.json` `env` bölümü:

```json
      "env": {
        "OLLAMA_HOST": "http://127.0.0.1:11434",
        "MCP_REASONER_MODEL": "gpt-oss:120b",
        "LOCALAGENT_API_BASE": "http://127.0.0.1:9000",
        "LOCALAGENT_API_KEY": "loc_BURAYA_ANAHTAR"
      }
```

- [ ] **Step 3: `set_env.example.bat` düzenlemesi**

Eski (CRLF dosya; `Edit` satır sonlarını korur):

```
REM API baglantisi (/v1, Ollama proxy, MCP) sirayi beklemez ama modeli is
REM bitince en gec bu sure icinde bellekten cikarir.
set API_KEEP_ALIVE=2m
```

yeni:

```
REM API baglantisi (/v1, Ollama proxy, MCP): modeli is bitince en gec bu sure
REM icinde bellekten cikarir.
set API_KEEP_ALIVE=2m
REM GPU kapisi: API/MCP istegi sirada en cok bu kadar saniye bekler (sonra 503 /
REM "Sirada bekleme suresi doldu"). Web sohbet ve gorsel isleri suresiz bekler.
set GATE_QUEUE_TIMEOUT_S=300
REM Akisli API isteklerinde beklerken bu aralikta (sn) ": sirada" satiri gonderilir.
set GATE_KEEPALIVE_S=15
```

- [ ] **Step 4: Canlı kontrol betiğini ekle**

`scripts/gate_smoke.py`:

```python
"""Canli kontrol (yerel Ollama gerekir): iki farkli buyuk model ayni anda istenir; sirayla calismali.

Kullanim (proje kokunden, gecici DATA_DIR ile calisan sunucuya karsi):
    PYTHONPATH=. DATA_DIR=<gecici> JWT_SECRET=x python scripts/gate_smoke.py seed   -> anahtari DATA_DIR/live_key.txt'ye yazar
    python scripts/gate_smoke.py check http://127.0.0.1:9100 <DATA_DIR>
"""
import asyncio
import json
import os
import secrets
import sys
import time

import httpx


async def seed():
    from server import database
    from server.auth_v2 import hash_password
    from server.database import ApiKey, User
    from server.routers.api_keys import _hash_key

    raw = "loc_" + secrets.token_urlsafe(24)
    async with database.async_session_maker() as s:
        u = User(username="kuyruk_test", pass_hash=hash_password("Passw0rd!x"), role="user")
        s.add(u)
        await s.flush()
        s.add(ApiKey(user_id=u.id, name="kuyruk", key_hash=_hash_key(raw), scopes=""))
        await s.commit()
    open(os.path.join(os.environ["DATA_DIR"], "live_key.txt"), "w").write(raw)
    print("seeded")


async def check(base, data_dir):
    key = open(os.path.join(data_dir, "live_key.txt")).read().strip()
    h = {"Authorization": f"Bearer {key}"}
    t0 = time.monotonic()
    marks = {}

    async def ask(name, model):
        async with httpx.AsyncClient(timeout=900) as c:
            marks[name] = {"sent": round(time.monotonic() - t0, 1)}
            r = await c.post(f"{base}/api/v2/openai/v1/chat/completions", headers=h, json={
                "model": model, "max_tokens": 8, "stream": False,
                "messages": [{"role": "user", "content": "Sadece 'tamam' yaz."}]})
            marks[name].update(done=round(time.monotonic() - t0, 1), status=r.status_code)

    timeline = []

    async def watch():
        seen = timeline
        async with httpx.AsyncClient(timeout=10) as c:
            while True:
                g = (await c.get(f"{base}/api/v2/health")).json()["model_gate"]
                snap = ([a["model"] for a in g["active"]], [w["model"] for w in g["waiting"]])
                if not seen or seen[-1][1] != snap:
                    seen.append((round(time.monotonic() - t0, 1), snap))
                await asyncio.sleep(0.25)
        return seen

    wt = asyncio.create_task(watch())
    a = asyncio.create_task(ask("A gpt-oss:20b", "gpt-oss:20b"))
    await asyncio.sleep(0.5)
    b = asyncio.create_task(ask("B gemma4:26b", "gemma4:26b"))
    await asyncio.gather(a, b)
    wt.cancel()
    print(json.dumps(marks, indent=1, ensure_ascii=False))
    print("Kapi zaman cizelgesi (sn, (aktif, bekleyen)):")
    for t, (act, wait) in timeline:
        print(f"  {t:6.1f}  aktif={act}  bekleyen={wait}")
    print("A bitti, B'den ONCE mi?  ", marks["A gpt-oss:20b"]["done"] <= marks["B gemma4:26b"]["done"])
    ps = httpx.get("http://127.0.0.1:11434/api/ps", timeout=10).json().get("models", [])
    print("Ollama'da yuklu simdi:", [m["name"] for m in ps])


if __name__ == "__main__":
    if sys.argv[1] == "seed":
        asyncio.run(seed())
    else:
        asyncio.run(check(sys.argv[2], sys.argv[3]))
```

- [ ] **Step 5: Tam paket + derleme gerektirmeyen son kontrol**

Run: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider -W error::pytest.PytestUnhandledThreadExceptionWarning`
Expected: `376 passed`, uyarısız. (Frontend değişmedi; derleme gerekmez.)

- [ ] **Step 6: Canlı doğrulama (gerçek Ollama; GPU kullanır — başlamadan kullanıcıya sor)**

Üretim konteynerine dokunmadan, geçici veri klasörüyle ayrı bir portta:

```bash
SP=<scratchpad>; mkdir -p "$SP/gate_live"
DATA_DIR="$SP/gate_live" JWT_SECRET=x COOKIE_SECURE=false .venv/Scripts/python.exe -m uvicorn server.main:app --host 127.0.0.1 --port 9100 &
# sunucu ayağa kalkınca (curl http://127.0.0.1:9100/api/v2/health -> 200):
PYTHONPATH=. DATA_DIR="$SP/gate_live" JWT_SECRET=x .venv/Scripts/python.exe scripts/gate_smoke.py seed
.venv/Scripts/python.exe scripts/gate_smoke.py check http://127.0.0.1:9100 "$SP/gate_live"
```

Expected (örnek ölçüm): zaman çizelgesinde önce `aktif=['gpt-oss:20b']  bekleyen=[]`, hemen ardından `bekleyen=['gemma4:26b']`, A bitince `aktif=['gemma4:26b']  bekleyen=[]`; çıktı `A bitti, B'den ONCE mi?   True`. Sonra geçici sunucuyu kapat (`--port 9100` komut satırıyla eşleşen süreç) ve üretim sağlığını doğrula (`curl http://127.0.0.1:9000/api/v2/health`).

- [ ] **Step 7: Devreye alma notu (kullanıcı kararı)**

Üretim konteyneri bu değişiklikleri `docker compose up -d --build` yapılana kadar almaz (sunucu kodu imajın içinde; `mcp/` ve `web/dist` bağlı klasör). Bunu planın parçası olarak çalıştırma; kullanıcıya bildir.

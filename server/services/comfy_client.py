"""ComfyUI HTTP/WS istemcisi (host'taki ComfyUI, varsayilan 127.0.0.1:8188).

Tamamlanma /history ile POLL edilir (guvenilir); WebSocket yalniz ilerleme
yuzdesi icindir ve basarisiz olursa sessizce yok sayilir.
"""
import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Callable

import httpx

from .. import config

log = logging.getLogger(__name__)

ProgressFn = Callable[[int, int, str], None]


class ComfyError(Exception):
    pass


class ComfyOOM(ComfyError):
    pass


def _error_from_status(status: dict) -> ComfyError:
    for msg in status.get("messages") or []:
        if not isinstance(msg, (list, tuple)) or len(msg) < 2:
            continue
        kind, data = msg[0], msg[1] or {}
        if kind == "execution_error":
            text = f"{data.get('exception_type', '')}: {data.get('exception_message', '')}".strip()
            low = text.lower()
            if "out of memory" in low or "outofmemory" in low:
                return ComfyOOM(text)
            return ComfyError(text)
        if kind == "execution_interrupted":
            return ComfyError("ComfyUI islemi kesildi")
    return ComfyError("ComfyUI bilinmeyen hata")


UPLOAD_SUBFOLDER = "localagent"


_discard_tasks: set[asyncio.Task] = set()


def _remote_discard(kind: str, subfolder: str, filename: str | None) -> None:
    """ComfyUI baska makinedeyse kopyayi oradaki ajana sildir (scripts/strata_agent.py /comfy/discard).

    Ajan token'i yoksa (ComfyUI ayni makinede) atlanir. Arka planda calisir; hata isi bozmaz.
    """
    if not filename or subfolder != UPLOAD_SUBFOLDER or not config.COMFY_DISCARD_VIA_AGENT:
        return
    try:
        token = config.STRATA_TOKEN_FILE.read_text(encoding="utf-8").strip()
        loop = asyncio.get_running_loop()
    except (OSError, RuntimeError):
        return
    if not token:
        return

    async def run() -> None:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=3.0)) as c:
                r = await c.post(f"{config.STRATA_AGENT_URL}/comfy/discard",
                                 headers={"X-Strata-Token": token},
                                 json={"kind": kind, "name": f"{subfolder}/{filename}"})
            if r.status_code != 200:
                log.warning("ComfyUI kopyasi ajanda silinemedi (%s %s): HTTP %s %s",
                            kind, filename, r.status_code, r.text[:200])
        except httpx.HTTPError as e:
            log.warning("ComfyUI kopyasi ajanda silinemedi (%s %s): %s", kind, filename, e)

    t = loop.create_task(run())
    _discard_tasks.add(t)
    t.add_done_callback(_discard_tasks.discard)


def _safe_unlink(root: str, subfolder: str, filename: str | None, retries: int = 3) -> None:
    """root/localagent altindaki dosyayi siler; disariya isaret eden yollar yok sayilir.

    Windows'ta ComfyUI dosyayi kisa sure acik tutabilir (WinError 32): birkac kez yeniden denenir.
    """
    root = (root or "").strip()
    if not root or not filename:
        return
    try:
        base = Path(root).resolve()
        target = (base / subfolder / filename).resolve()
    except (OSError, ValueError):
        return
    if base not in target.parents or target.parent.name != UPLOAD_SUBFOLDER:
        return
    for attempt in range(retries):
        try:
            target.unlink(missing_ok=True)
            return
        except PermissionError:
            if attempt + 1 < retries:
                time.sleep(0.2)
        except OSError:
            break
    log.warning("ComfyUI kopyasi silinemedi: %s", target)


def is_video_ref(ref: dict) -> bool:
    """SaveVideo ciktisi da history'de "images" altinda gelir; tur yalniz uzantidan anlasilir."""
    return str(ref.get("filename") or "").lower().endswith(".mp4")


class ComfyClient:
    def __init__(self, base_url: str | None = None, *, transport=None,
                 poll_interval: float = 1.0, use_ws: bool = True):
        self.base_url = (base_url or config.COMFY_HOST).rstrip("/")
        self._transport = transport
        self.poll_interval = poll_interval
        self.use_ws = use_ws

    def _client(self, timeout: float = 30.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, timeout=timeout,
                                 transport=self._transport)

    async def health(self) -> bool:
        try:
            async with self._client(5.0) as c:
                r = await c.get("/system_stats")
                return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def object_info(self) -> dict:
        try:
            async with self._client(60.0) as c:
                r = await c.get("/object_info")
                r.raise_for_status()
                return r.json()
        except httpx.HTTPError as e:
            raise ComfyError(f"ComfyUI'ya baglanilamadi: {str(e)[:100]}")

    async def list_models(self, folder: str) -> list[str]:
        try:
            async with self._client(10.0) as c:
                r = await c.get(f"/models/{folder}")
                if r.status_code == 404:
                    return []
                r.raise_for_status()
                return list(r.json())
        except httpx.HTTPError as e:
            raise ComfyError(f"ComfyUI'ya baglanilamadi: {str(e)[:100]}")

    async def submit(self, workflow: dict, client_id: str) -> str:
        try:
            async with self._client() as c:
                r = await c.post("/prompt", json={"prompt": workflow, "client_id": client_id})
                if r.status_code != 200:
                    raise ComfyError(f"ComfyUI workflow'u reddetti: {r.text[:800]}")
                return r.json()["prompt_id"]
        except ComfyError:
            raise
        except httpx.HTTPError as e:
            raise ComfyError(f"ComfyUI'ya baglanilamadi: {str(e)[:100]}")

    async def wait(self, prompt_id: str, client_id: str, timeout_s: float,
                   on_progress: ProgressFn | None = None) -> list[dict]:
        ws_task = None
        if self.use_ws and on_progress is not None:
            ws_task = asyncio.create_task(self._watch_progress(client_id, prompt_id, on_progress))
        try:
            return await asyncio.wait_for(self._poll_history(prompt_id), timeout_s)
        finally:
            if ws_task is not None:
                ws_task.cancel()
                try:
                    await ws_task
                except BaseException:  # noqa: BLE001 - iptal/baglanti hatasi onemsiz
                    pass

    async def _poll_history(self, prompt_id: str) -> list[dict]:
        consecutive_errors = 0
        async with self._client() as c:
            while True:
                try:
                    r = await c.get(f"/history/{prompt_id}")
                    r.raise_for_status()
                    consecutive_errors = 0  # resetuj sayaci
                    entry = r.json().get(prompt_id)
                    if entry:
                        status = entry.get("status") or {}
                        if status.get("status_str") == "error":
                            raise _error_from_status(status)
                        refs = [
                            {"filename": img["filename"], "subfolder": img.get("subfolder", ""),
                             "type": img.get("type", "output")}
                            for out in (entry.get("outputs") or {}).values()
                            for img in out.get("images", [])
                            if img.get("type", "output") == "output"
                        ]
                        if not refs:
                            raise ComfyError("ComfyUI cikti uretmedi")
                        return refs
                    await asyncio.sleep(self.poll_interval)
                except httpx.HTTPError:
                    consecutive_errors += 1
                    if consecutive_errors > 5:
                        raise ComfyError("ComfyUI baglantisi koptu")
                    await asyncio.sleep(self.poll_interval)
                except ComfyError:
                    raise  # status hatalari tekrarlanmaz

    async def _watch_progress(self, client_id: str, prompt_id: str, on_progress: ProgressFn):
        import websockets

        url = self.base_url.replace("http", "ws", 1) + f"/ws?clientId={client_id}"
        try:
            async with websockets.connect(url, max_size=None) as ws:
                async for raw in ws:
                    if isinstance(raw, bytes):
                        continue  # onizleme kareleri
                    msg = json.loads(raw)
                    if msg.get("type") != "progress":
                        continue
                    d = msg.get("data") or {}
                    if d.get("prompt_id") not in (None, prompt_id) or not d.get("max"):
                        continue
                    on_progress(int(d.get("value", 0)), int(d["max"]), str(d.get("node") or ""))
        except Exception:  # noqa: BLE001
            log.debug("ComfyUI ilerleme WS'i kullanilamadi", exc_info=True)

    async def fetch_image(self, ref: dict) -> bytes:
        """Cikti dosyasini indirir (gorsel ya da MP4; video buyuk oldugundan daha uzun beklenir)."""
        try:
            async with self._client(300.0 if is_video_ref(ref) else 60.0) as c:
                r = await c.get("/view", params={"filename": ref["filename"],
                                                 "subfolder": ref.get("subfolder", ""),
                                                 "type": ref.get("type", "output")})
                r.raise_for_status()
                return r.content
        except httpx.HTTPError as e:
            raise ComfyError(f"ComfyUI'ya baglanilamadi: {str(e)[:100]}")

    async def upload_image(self, data: bytes, name: str) -> str:
        """Kaynak gorseli ComfyUI input/localagent'a yukler; LoadImage'a verilecek adi dondurur."""
        try:
            async with self._client(60.0) as c:
                r = await c.post("/upload/image",
                                 files={"image": (name, data, "image/png")},
                                 data={"subfolder": UPLOAD_SUBFOLDER, "type": "input", "overwrite": "true"})
                if r.status_code != 200:
                    raise ComfyError(f"ComfyUI görseli kabul etmedi: {r.text[:200]}")
                d = r.json()
                return f"{d['subfolder']}/{d['name']}" if d.get("subfolder") else d["name"]
        except ComfyError:
            raise
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise ComfyError(f"ComfyUI'ya görsel yüklenemedi: {str(e)[:100]}")

    def discard_output(self, ref: dict) -> None:
        """ComfyUI'nin diske yazdigi kopyayi sil (gorseller yalniz data/images'ta kalsin).

        Yalniz COMFY_OUTPUT_DIR icindeki, bizim SaveImage onekimizle yazilmis dosyalar silinir.
        """
        if ref.get("type", "output") != "output":
            return
        _safe_unlink(config.COMFY_OUTPUT_DIR, ref.get("subfolder") or "", ref.get("filename"))
        _remote_discard("output", ref.get("subfolder") or "", ref.get("filename"))

    def discard_input(self, name: str) -> None:
        """upload_image ile yuklenen kaynagi COMFY_INPUT_DIR/localagent'tan sil."""
        sub, _, fname = name.rpartition("/")
        _safe_unlink(config.COMFY_INPUT_DIR, sub, fname)
        _remote_discard("input", sub, fname)

    async def interrupt(self) -> None:
        try:
            async with self._client(10.0) as c:
                await c.post("/interrupt", json={})
        except httpx.HTTPError:
            log.warning("ComfyUI interrupt basarisiz", exc_info=True)

    async def free(self) -> None:
        try:
            async with self._client(30.0) as c:
                await c.post("/free", json={"unload_models": True, "free_memory": True})
        except httpx.HTTPError:
            log.warning("ComfyUI free basarisiz", exc_info=True)

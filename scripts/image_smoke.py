"""ComfyUI duman testi + kalibrasyon (LLM kullanmaz).

  .venv\\Scripts\\python.exe scripts\\image_smoke.py --check   # workflow'lari /object_info ile dogrula
  .venv\\Scripts\\python.exe scripts\\image_smoke.py           # her preset x 3 kalite uret, sure + tepe VRAM
  .venv\\Scripts\\python.exe scripts\\image_smoke.py --only qwen   # tek preset (uzun calismalari bolmek icin)
"""
import argparse
import asyncio
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# server.config import'u JWT_SECRET ister; duman testi auth kullanmaz (yalniz yerel).
os.environ.setdefault("COOKIE_SECURE", "false")

from server.services.comfy_client import ComfyClient  # noqa: E402
from server.services.image_presets import PRESETS, QUALITIES, target_size  # noqa: E402
from server.services.workflow_builder import build, validate  # noqa: E402

PROMPTS = {
    "zimage": "close-up portrait of an old fisherman at golden hour, weathered skin, shallow depth of field, 85mm lens",
    "qwen": 'a retro travel poster of Istanbul with the Galata tower, large bold title text "ISTANBUL" at the top, '
            'smaller text "LOCAL AGENT" at the bottom',
}
PROMPTS["qwen21"] = PROMPTS["qwen"]
PROMPTS["juggernaut"] = PROMPTS["zimage"]
NEGATIVE = "low quality, blurry, jpeg artifacts, deformed hands, watermark"


class VramPeak(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.peak = 0
        self.stop = threading.Event()

    def run(self):
        while not self.stop.is_set():
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=5).stdout
                self.peak = max(self.peak, int(out.strip().splitlines()[0]))
            except Exception:
                pass
            self.stop.wait(0.5)


async def check(c: ComfyClient) -> int:
    info = await c.object_info()
    bad = 0
    for p in PRESETS.values():
        for q in QUALITIES:
            w, h = target_size(p, q, "1:1")
            problems = validate(build(p, q, "test", "", w, h, 1, []), info)
            print(f"{p.key:7} {q:8} {'OK' if not problems else 'SORUN'}")
            for x in problems:
                print("    -", x)
            bad += bool(problems)
    return bad


async def run_all(c: ComfyClient, out_dir: Path, only: str | None = None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    print("| preset | kalite | süre (sn) | tepe VRAM (MiB) |\n|---|---|---|---|", flush=True)
    for p in PRESETS.values():
        if only and p.key != only:
            continue
        for q in QUALITIES:
            w, h = target_size(p, q, "1:1")
            wf = build(p, q, PROMPTS[p.key], NEGATIVE, w, h, 1234, [])
            mon = VramPeak()
            mon.start()
            t0 = time.monotonic()
            cid = uuid.uuid4().hex
            try:
                refs = await c.wait(await c.submit(wf, cid), cid, p.timeout_s * 2)
                (out_dir / f"{p.key}_{q}.png").write_bytes(await c.fetch_image(refs[-1]))
                dt = f"{time.monotonic() - t0:.1f}"
            except Exception as e:  # noqa: BLE001
                dt = f"HATA: {e}"
            mon.stop.set()
            print(f"| {p.key} | {q} | {dt} | {mon.peak} |", flush=True)
            await c.free()


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--only", choices=sorted(PRESETS), default=None, help="yalniz bu preseti uret")
    ap.add_argument("--host", default="http://127.0.0.1:8188")
    args = ap.parse_args()
    c = ComfyClient(args.host, use_ws=False)
    if not await c.health():
        print("ComfyUI calismiyor:", args.host)
        return 2
    if args.check:
        return 1 if await check(c) else 0
    await run_all(c, ROOT / "data" / "image_smoke", args.only)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

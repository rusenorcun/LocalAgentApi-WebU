"""Faz 0 denemesi: Qwen-Image 2.1 ile referans gorselli (talimatla) duzenleme.

  .venv\\Scripts\\python.exe scripts\\image_edit_spike.py --sources        # Z-Image ile kaynak gorselleri uret
  .venv\\Scripts\\python.exe scripts\\image_edit_spike.py --only jacket --quality fast   # tek deneme
  .venv\\Scripts\\python.exe scripts\\image_edit_spike.py                  # tum senaryolar x kaliteler

Ciktilar: data/image_smoke/edit/  (gitignore'da). LLM kullanmaz.
"""
import argparse
import asyncio
import io
import os
import sys
import time
import uuid
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("COOKIE_SECURE", "false")

from scripts.image_smoke import VramPeak  # noqa: E402
from server.services.comfy_client import ComfyClient  # noqa: E402
from server.services.image_presets import PRESETS, QUALITIES, target_size  # noqa: E402
from server.services.workflow_builder import _Graph, _out, build  # noqa: E402

OUT = ROOT / "data" / "image_smoke" / "edit"
EDIT_MP = {"fast": 1.0, "quality": 2.25, "max": 4.0}

SOURCES = {
    "portrait": ("3:4",
                 "Waist-up photo of a man in his thirties with short dark curly hair and a trimmed beard, "
                 "wearing a navy blue denim jacket over a white t-shirt, standing on a quiet city street "
                 "with blurred shop windows behind him, soft overcast daylight, 50mm lens, natural colors."),
    "cafe": ("4:3",
             "Daytime photo of a small corner cafe storefront in an old European street. Above the door a "
             "painted wooden sign reads \"CAFE ROMA\" in large cream letters on dark green. A red bicycle "
             "leans against the wall next to the window, two small bistro tables with chairs on the "
             "sidewalk, potted plants, warm sunlight, 35mm lens."),
}

SCENARIOS = {
    # ad: (kaynak, talimat)
    "jacket": ("portrait", "Change the denim jacket to a bright red leather jacket. Keep the man's face, "
                           "hair, beard, pose, framing and the background exactly the same."),
    "glasses": ("portrait", "Add black sunglasses to the man's face. Keep everything else exactly the same."),
    "background": ("portrait", "Replace the background with a snowy mountain landscape at sunrise. Keep the "
                               "man, his face, clothes and pose exactly the same."),
    "remove": ("cafe", "Remove the red bicycle from the image and fill the area with the wall and window "
                       "naturally. Keep everything else exactly the same."),
    "text": ("cafe", "Change the sign text from \"CAFE ROMA\" to \"LOCAL AGENT\", same font style and "
                     "colors. Keep everything else exactly the same."),
    "style": ("cafe", "Turn this photo into a loose watercolor painting with visible paper texture, "
                      "keeping the same composition."),
}


def edit_size(src_w: int, src_h: int, mp: float) -> tuple[int, int]:
    """Kaynak en-boy oranini koruyarak ~mp megapiksel, 32'nin kati."""
    ratio = src_w / src_h
    h = (mp * 1_000_000 / ratio) ** 0.5
    w = h * ratio
    return int(round(w / 32)) * 32, int(round(h / 32)) * 32


def build_edit(prompt: str, src_names: list[str], width: int, height: int, seed: int,
               ref_resolution: int = 1024, upscale_to: tuple[int, int] | None = None) -> dict:
    p = PRESETS["qwen21"]
    g = _Graph()
    model = _out(g.add("UNETLoader", unet_name=p.unet, weight_dtype=p.weight_dtype))
    clip = _out(g.add("CLIPLoader", clip_name=p.text_encoder, type=p.clip_type))
    vae = _out(g.add("VAELoader", vae_name=p.vae))
    model = _out(g.add("QwenImage21Cache", model=model, device="auto", dtype="default"))
    refs = {f"images.image_{i + 1}": _out(g.add("LoadImage", image=name)) for i, name in enumerate(src_names)}
    enc = g.add("TextEncodeQwenImage21", clip=clip, prompt=prompt, negative_prompt="",
                resolution=ref_resolution, vae=vae, **refs)
    latent = _out(g.add("EmptyLatentImage", width=width, height=height, batch_size=1))
    samples = _out(g.add("KSampler", model=model, seed=seed, steps=p.steps, cfg=p.cfg,
                         sampler_name=p.sampler, scheduler=p.scheduler, positive=_out(enc, 0),
                         negative=_out(enc, 1), latent_image=latent, denoise=1.0))
    image = _out(g.add("VAEDecode", samples=samples, vae=vae))
    if upscale_to:  # 1 MP'de duzenle, sonra model ile buyut (kadraj korunur)
        um = _out(g.add("UpscaleModelLoader", model_name="4x-UltraSharp.pth"))
        up = _out(g.add("ImageUpscaleWithModel", upscale_model=um, image=image))
        image = _out(g.add("ImageScale", image=up, upscale_method="lanczos",
                           width=upscale_to[0], height=upscale_to[1], crop="disabled"))
    g.add("SaveImage", images=image, filename_prefix="localagent/edit_spike")
    return g.nodes


async def upload(host: str, path: Path) -> str:
    async with httpx.AsyncClient(base_url=host, timeout=60) as c:
        r = await c.post("/upload/image",
                         files={"image": (path.name, path.read_bytes(), "image/png")},
                         data={"subfolder": "localagent", "type": "input", "overwrite": "true"})
        r.raise_for_status()
        d = r.json()
        return f"{d['subfolder']}/{d['name']}" if d.get("subfolder") else d["name"]


async def run(c: ComfyClient, wf: dict, timeout: float) -> tuple[bytes, float, int]:
    mon = VramPeak()
    mon.start()
    t0 = time.monotonic()
    cid = uuid.uuid4().hex
    try:
        refs = await c.wait(await c.submit(wf, cid), cid, timeout)
        png = await c.fetch_image(refs[-1])
        for ref in refs:
            c.discard_output(ref)
        return png, time.monotonic() - t0, mon.peak
    finally:
        mon.stop.set()


async def make_sources(c: ComfyClient) -> None:
    p = PRESETS["zimage"]
    for key, (aspect, prompt) in SOURCES.items():
        w, h = target_size(p, "fast", aspect)
        png, dt, _ = await run(c, build(p, "fast", prompt, "", w, h, 4242, []), 300)
        (OUT / f"src_{key}.png").write_bytes(png)
        print(f"kaynak {key}: {w}x{h} {dt:.1f} sn", flush=True)
    await c.free()


async def run_scenarios(c: ComfyClient, host: str, only: list[str] | None, qualities: list[str],
                        ref_match: bool = False, upscale: bool = False) -> None:
    names = {}
    for key in SOURCES:
        path = OUT / f"src_{key}.png"
        if not path.exists():
            raise SystemExit(f"Kaynak yok: {path} (once --sources)")
        names[key] = await upload(host, path)
    print("| senaryo | kalite | boyut | süre (sn) | tepe VRAM (MiB) |\n|---|---|---|---|---|", flush=True)
    for sc, (src, instr) in SCENARIOS.items():
        if only and sc not in only:
            continue
        sw, sh = Image.open(io.BytesIO((OUT / f"src_{src}.png").read_bytes())).size
        for q in qualities:
            w, h = edit_size(sw, sh, EDIT_MP[q])
            # ref_match: referansi cikti boyutunda kodla (yuksek cozunurlukte kadraj kaymasini onler mi?)
            ref_res = int(round((w * h) ** 0.5 / 32)) * 32 if ref_match else 1024
            suffix = "_refmatch" if ref_match else ""
            up_to = None
            if upscale and q != "fast":
                up_to, (w, h), suffix = (w, h), edit_size(sw, sh, EDIT_MP["fast"]), "_upscale"
            try:
                png, dt, peak = await run(c, build_edit(instr, [names[src]], w, h, 1234, ref_res, up_to),
                                          1200)
                (OUT / f"{sc}_{q}{suffix}.png").write_bytes(png)
                res = f"{dt:.1f}"
            except Exception as e:  # noqa: BLE001
                res, peak = f"HATA: {str(e)[:300]}", 0
            print(f"| {sc} | {q} | {w}x{h} | {res} | {peak} |", flush=True)
            await c.free()  # her denemeyi soguk VRAM'le baslat (birikmeyi/cokmeyi onler)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", action="store_true")
    ap.add_argument("--only", choices=sorted(SCENARIOS), action="append")
    ap.add_argument("--quality", choices=QUALITIES, action="append")
    ap.add_argument("--ref-match", action="store_true", help="referans cozunurlugunu ciktiya esitle")
    ap.add_argument("--upscale", action="store_true", help="1 MP'de duzenle + 4x model buyutme")
    ap.add_argument("--host", default="http://127.0.0.1:8188")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    c = ComfyClient(a.host, use_ws=False)
    if not await c.health():
        print("ComfyUI calismiyor:", a.host)
        return 2
    if a.sources:
        await make_sources(c)
        return 0
    await run_scenarios(c, a.host, a.only, a.quality or list(QUALITIES), a.ref_match, a.upscale)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

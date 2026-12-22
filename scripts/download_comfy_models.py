r"""ComfyUI modellerini scripts/comfy_models.json'a gore indirir.

  python scripts/download_comfy_models.py --comfy-root C:\AI\ComfyUI_windows_portable\ComfyUI --check
  python scripts/download_comfy_models.py --comfy-root ... [--only zimage,qwen21]

"optional" isaretli modeller (ltx25 video, ~40 GB) yalniz --only ile istenirse iner. LTX-2.5
deposu lisans onayi ister: once huggingface.co/Lightricks/LTX-2.5 sayfasinda kosullari kabul
edip HF_TOKEN ayarlayin (ya da "hf auth login").

Dosyalar manifest'teki "dest" adiyla kaydedilir (presetler bu adlari kullanir).
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download, list_repo_files

MANIFEST = Path(__file__).with_name("comfy_models.json")
EXTS = (".safetensors", ".gguf", ".pth", ".pt")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--comfy-root", required=True, type=Path)
    ap.add_argument("--only", default="", help="virgulle preset listesi (common her zaman dahil)")
    ap.add_argument("--check", action="store_true", help="indirmeden repo/dosya adlarini dogrula")
    args = ap.parse_args()
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    items = json.loads(MANIFEST.read_text("utf-8"))["files"]
    bad = 0
    for it in items:
        if only and not ({*it["presets"]} & (only | {"common"})):
            continue
        if it.get("optional") and not args.check and not ({*it["presets"]} & only):
            continue
        dest = args.comfy_root / "models" / it["dest"]
        if args.check:
            files = list_repo_files(it["repo"])
            if it["file"] in files:
                print(f"OK   {it['repo']}/{it['file']}")
            else:
                bad += 1
                print(f"YOK  {it['repo']}/{it['file']}")
                print("     adaylar:", [f for f in files if f.endswith(EXTS)][:25])
            continue
        if dest.exists():
            print(f"var  {dest}")
            continue
        tmp = dest.parent / ".hf_tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        print(f"indiriliyor {it['repo']}/{it['file']} -> {dest}")
        src = Path(hf_hub_download(repo_id=it["repo"], filename=it["file"], local_dir=tmp))
        src.replace(dest)
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

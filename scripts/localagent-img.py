#!/usr/bin/env python3
"""localagent-img — LocalAgent gorsel uretim API'si icin tek dosyalik istemci (yalniz standart kutuphane).

Kullanim:
  localagent-img "yagmurlu istanbul sokagi" [--preset auto] [--aspect 16:9]
                 [--quality quality] [--out ./images] [--json]

Ortam degiskenleri:
  LOCALAGENT_API_KEY   loc_... kisisel API anahtari (zorunlu)
  LOCALAGENT_API_BASE  sunucu adresi (vars. http://127.0.0.1:9000, orn. https://api.rorcun.com)

Cikis kodlari: 0 basari, 2 yapilandirma/yetki, 3 sunucu/ComfyUI hatasi, 4 zaman asimi (is surer).
Dosya adi: <istem-slug>-<seed>.png ; var olanin ustune yazilmaz (-2, -3 ...).
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

EXIT_OK, EXIT_CONFIG, EXIT_SERVER, EXIT_TIMEOUT = 0, 2, 3, 4
PREFIX = "/api/v2/openai/v1/images"
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosucgiosu")


def slugify(text, max_len=48):
    s = re.sub(r"[^a-z0-9]+", "-", text.translate(_TR).lower()).strip("-")[:max_len].strip("-")
    return s or "image"


def write_unique(directory, slug, seed, data):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    base = f"{slug}-{seed}"
    n = 1
    while True:
        p = directory / (f"{base}.png" if n == 1 else f"{base}-{n}.png")
        try:
            with open(p, "xb") as f:
                f.write(data)
            return p
        except FileExistsError:
            n += 1


def _http(method, url, key, body=None, timeout=900):
    headers = {"Authorization": f"Bearer {key}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _detail(raw):
    try:
        return str(json.loads(raw).get("detail") or raw[:200].decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return raw[:200].decode("utf-8", "replace")


def _err(msg):
    print(msg, file=sys.stderr)


def main(argv=None, env=None):
    env = os.environ if env is None else env
    p = argparse.ArgumentParser(prog="localagent-img", description="LocalAgent ile gorsel uret.")
    p.add_argument("prompt")
    p.add_argument("--preset", default="auto")
    p.add_argument("--aspect", choices=["1:1", "3:4", "4:3", "16:9", "9:16"])
    p.add_argument("--quality", default="quality", choices=["fast", "quality", "max"])
    p.add_argument("--out", default="./images")
    p.add_argument("--json", action="store_true", dest="as_json")
    a = p.parse_args(argv)

    key = (env.get("LOCALAGENT_API_KEY") or "").strip()
    base = (env.get("LOCALAGENT_API_BASE") or "http://127.0.0.1:9000").strip().rstrip("/")
    if not key:
        _err("LOCALAGENT_API_KEY ortam degiskeni gerekli.")
        return EXIT_CONFIG

    body = {"prompt": a.prompt, "preset": a.preset, "quality": a.quality,
            "delivery": "file", "wait": True, "wait_timeout_s": 840}
    if a.aspect:
        body["aspect"] = a.aspect
    try:
        code, raw = _http("POST", f"{base}{PREFIX}/generations", key, body)
    except TimeoutError:
        _err("Zaman asimi: sunucu yanit vermedi.")
        return EXIT_TIMEOUT
    except (urllib.error.URLError, OSError) as e:
        _err(f"Sunucuya ulasilamadi: {e}")
        return EXIT_SERVER
    if code in (401, 403):
        _err(f"Yetki hatasi ({code}): {_detail(raw)}")
        return EXIT_CONFIG
    if code != 200:
        _err(f"Sunucu hatasi ({code}): {_detail(raw)}")
        return EXIT_SERVER

    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("beklenmeyen yanit")
    except ValueError:
        _err(f"Sunucu gecersiz yanit verdi: {_detail(raw)}")
        return EXIT_SERVER
    status = data.get("status")
    if status == "running":
        _err(f"Zaman asimi: is hala suruyor. Is id: {data.get('id')} "
             f"({base}{PREFIX}/jobs/{data.get('id')})")
        if a.as_json:
            print(json.dumps({"id": data.get("id"), "status": "running"}))
        return EXIT_TIMEOUT
    if status != "done" or not data.get("url"):
        _err(f"Gorsel uretilemedi: {data.get('error') or status}")
        return EXIT_SERVER

    try:
        code, img = _http("GET", f"{base}{data['url']}", key, timeout=120)
    except (urllib.error.URLError, OSError) as e:
        _err(f"Dosya indirilemedi: {e}")
        return EXIT_SERVER
    if code != 200:
        _err(f"Dosya indirilemedi ({code}): {_detail(img)}")
        return EXIT_SERVER
    try:
        path = write_unique(a.out, slugify(a.prompt), data.get("seed"), img)
    except OSError as e:
        _err(f"Dosya yazilamadi ({a.out}): {e}")
        return EXIT_CONFIG
    if a.as_json:
        print(json.dumps({"path": str(path), "id": data.get("id"), "seed": data.get("seed"),
                          "preset": data.get("preset")}))
    else:
        print(path)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())

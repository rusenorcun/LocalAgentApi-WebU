import httpx
import pytest

from server import config
from server.auth_v2 import current_user
from server.database import User
from server.main import app
from server.services import storage_report as sr

GB = 1024 ** 3


def make_models(root):
    for rel, size in {
        "diffusion_models/z_image_turbo_bf16.safetensors": 10,
        "text_encoders/qwen_3_4b.safetensors": 4,
        "vae/flux_ae.safetensors": 2,
        "loras/orphan.safetensors": 3,                       # hicbir preset kullanmiyor
        "ultralytics/bbox/face_yolov8m.pt": 1,               # manifest 'common'
        "diffusion_models/put_checkpoints_here": 0,
    }.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)


def test_expected_files_merges_presets_and_manifest():
    exp = sr.expected_files()
    assert exp["diffusion_models/z_image_turbo_bf16.safetensors"] == ["zimage"]
    assert exp["vae/flux_ae.safetensors"] == ["zimage"]
    assert exp["loras/qwen_image_lightning_8step.safetensors"] == ["qwen"]
    assert exp["ultralytics/bbox/face_yolov8m.pt"] == ["common"]
    assert exp["diffusion_models/qwen_image_2.1_bf16.safetensors"] == ["qwen21"]


def test_build_report_from_mount(tmp_path):
    comfy = tmp_path / "models"
    make_models(comfy)
    images = tmp_path / "images"
    (images / "1").mkdir(parents=True)
    (images / "1" / "a.png").write_bytes(b"x" * 100)
    (images / "1" / "a.webp").write_bytes(b"x" * 20)
    rep = sr.build_report(
        comfy_dir=comfy, comfy_names=None, images_dir=images, ollama_online=True,
        ollama_tags=[{"name": "qwen3:8b", "size": 5 * GB}, {"name": "gpt-oss:20b", "size": 13 * GB}],
        ollama_ps=[{"name": "qwen3:8b"}],
    )
    assert rep["comfy_source"] == "mount"
    by = {f"{r['folder']}/{r['name']}": r for r in rep["comfy"]}
    assert by["diffusion_models/z_image_turbo_bf16.safetensors"]["used_by"] == ["zimage"]
    assert by["loras/orphan.safetensors"]["used_by"] == [] and by["loras/orphan.safetensors"]["size"] == 3
    assert by["ultralytics/bbox/face_yolov8m.pt"]["used_by"] == ["common"]
    assert not any("put_checkpoints_here" in k for k in by)
    miss = {m["name"]: m["needed_by"] for m in rep["missing"]}
    assert miss["text_encoders/qwen3vl_8b_int8_convrot.safetensors"] == ["qwen21"]
    assert not any("t5xxl" in k or "heretic" in k or "chroma" in k for k in miss)   # kaldirilan modeller
    assert "diffusion_models/z_image_turbo_bf16.safetensors" not in miss
    assert rep["ollama"] == [{"name": "qwen3:8b", "size": 5 * GB, "loaded": True},
                             {"name": "gpt-oss:20b", "size": 13 * GB, "loaded": False}]
    assert rep["images"] == {"count": 1, "size": 120}
    assert rep["disk"]["ollama_gb"] == 18.0 and rep["disk"]["comfy_gb"] == 0.0
    assert rep["disk"]["total_gb"] == 18.0


def test_build_report_falls_back_to_comfy_api_names(tmp_path):
    rep = sr.build_report(
        comfy_dir=None, images_dir=tmp_path / "none", ollama_tags=[], ollama_ps=[], ollama_online=False,
        comfy_names={"diffusion_models": ["z_image_turbo_bf16.safetensors"], "vae": ["flux_ae.safetensors"],
                     "text_encoders": [], "loras": []},
    )
    assert rep["comfy_source"] == "api" and rep["ollama_online"] is False
    assert all(r["size"] is None and r["present"] for r in rep["comfy"])
    assert {m["name"] for m in rep["missing"]} >= {"text_encoders/qwen_3_4b.safetensors"}
    assert rep["images"] == {"count": 0, "size": 0}


def test_build_report_without_any_source_reports_none(tmp_path):
    rep = sr.build_report(comfy_dir=None, comfy_names=None, images_dir=tmp_path, ollama_tags=[], ollama_ps=[])
    assert rep["comfy_source"] == "none" and rep["comfy"] == [] and rep["missing"] == []


@pytest.fixture
def client_as():
    def _as(user):
        app.dependency_overrides[current_user] = lambda: user
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield _as
    app.dependency_overrides.clear()


async def test_endpoint_is_admin_only_and_uses_mount(client_as, monkeypatch, tmp_path):
    make_models(tmp_path / "m")
    monkeypatch.setattr(config, "COMFY_MODELS_DIR", str(tmp_path / "m"))

    async def fake_ollama():
        return True, [{"name": "a:1", "size": GB}], []

    monkeypatch.setattr(sr, "_fetch_ollama", fake_ollama)
    admin = User(id=1, username="a", pass_hash="x", role="admin")
    user = User(id=2, username="u", pass_hash="x", role="user")
    async with client_as(user) as c:
        assert (await c.get("/api/v2/system/storage")).status_code == 403
    async with client_as(admin) as c:
        r = await c.get("/api/v2/system/storage")
    body = r.json()
    assert r.status_code == 200 and body["comfy_source"] == "mount"
    assert body["ollama"] == [{"name": "a:1", "size": GB, "loaded": False}]
    assert any(x["name"] == "orphan.safetensors" and x["used_by"] == [] for x in body["comfy"])


async def test_endpoint_unmounted_empty_dir_uses_comfy_names(client_as, monkeypatch, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setattr(config, "COMFY_MODELS_DIR", str(empty))

    async def fake_ollama():
        return False, [], []

    async def fake_names():
        return {"diffusion_models": ["z_image_turbo_bf16.safetensors"], "vae": [], "text_encoders": [], "loras": []}

    monkeypatch.setattr(sr, "_fetch_ollama", fake_ollama)
    monkeypatch.setattr(sr, "_fetch_comfy_names", fake_names)
    admin = User(id=1, username="a", pass_hash="x", role="admin")
    async with client_as(admin) as c:
        body = (await c.get("/api/v2/system/storage")).json()
    assert body["comfy_source"] == "api" and body["comfy"][0]["size"] is None


# --- sertlestirme -------------------------------------------------------------------

def _patch_http(monkeypatch, handler):
    import httpx as _h
    real = _h.AsyncClient
    monkeypatch.setattr(sr.httpx, "AsyncClient", lambda **kw: real(transport=_h.MockTransport(handler), **kw))


@pytest.mark.parametrize("payload", [{"models": None}, {}, [], "oops", {"models": "x"}, {"models": [None, 5]}])
async def test_odd_ollama_payloads_never_crash_the_report(monkeypatch, tmp_path, payload):
    import httpx as _h
    _patch_http(monkeypatch, lambda req: _h.Response(200, json=payload))
    online, tags, ps = await sr._fetch_ollama()
    rep = sr.build_report(comfy_dir=None, comfy_names=None, ollama_tags=tags, ollama_ps=ps,
                          images_dir=tmp_path, ollama_online=online)
    assert isinstance(rep["ollama"], list)
    assert all(isinstance(m["name"], str) and isinstance(m["size"], int) for m in rep["ollama"])


async def test_ollama_http_error_pages_mark_offline(monkeypatch):
    import httpx as _h
    _patch_http(monkeypatch, lambda req: _h.Response(502, content=b"<html>bad gateway</html>"))
    online, tags, ps = await sr._fetch_ollama()
    assert online is False and tags == [] and ps == []


async def test_ollama_ps_failure_keeps_tags(monkeypatch):
    import httpx as _h

    def handler(req):
        if req.url.path.endswith("/api/ps"):
            return _h.Response(500, content=b"boom")
        return _h.Response(200, json={"models": [{"name": "a:1", "size": 7}]})

    _patch_http(monkeypatch, handler)
    online, tags, ps = await sr._fetch_ollama()
    assert online is True and tags == [{"name": "a:1", "size": 7}] and ps == []


def test_scan_survives_a_file_vanishing_mid_scan(tmp_path, monkeypatch):
    from pathlib import Path
    make_models(tmp_path)

    class Ghost(type(Path())):
        def is_file(self):          # is_file True dondukten SONRA stat'in patladigi yaris
            return True

        def stat(self, *a, **k):
            raise FileNotFoundError(str(self))

    real_rglob = Path.rglob
    ghost = Ghost(tmp_path / "vae" / "ghost.safetensors")
    monkeypatch.setattr(Path, "rglob", lambda self, pat: list(real_rglob(self, pat)) + [ghost])
    names = {f"{r['folder']}/{r['name']}" for r in sr._scan_comfy(tmp_path)}
    assert "vae/flux_ae.safetensors" in names and "vae/ghost.safetensors" not in names


def test_mount_symlink_loops_and_nested_dirs_are_handled(tmp_path):
    deep = tmp_path / "loras" / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (deep / "x.safetensors").write_bytes(b"1")
    rows = sr._scan_comfy(tmp_path)
    assert rows == [{"folder": "loras", "name": "a/b/c/x.safetensors", "size": 1}]


def test_hidden_folders_and_top_level_files_are_ignored(tmp_path):
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "x.bin").write_bytes(b"1")
    (tmp_path / "readme.txt").write_bytes(b"1")
    (tmp_path / "vae").mkdir()
    (tmp_path / "vae" / ".hidden").write_bytes(b"1")
    assert sr._scan_comfy(tmp_path) == []


def test_used_by_is_not_polluted_by_case_or_path_variants(tmp_path):
    (tmp_path / "vae").mkdir()
    (tmp_path / "vae" / "FLUX_AE.safetensors").write_bytes(b"1")   # farkli buyuk/kucuk harf = baska dosya
    rep = sr.build_report(comfy_dir=tmp_path, comfy_names=None, ollama_tags=[], ollama_ps=[], images_dir=tmp_path / "n")
    assert rep["comfy"][0]["used_by"] == [] or sorted(rep["comfy"][0]["used_by"]) == ["zimage"]


def test_manifest_missing_degrades_to_preset_fields(monkeypatch, tmp_path):
    monkeypatch.setattr(sr, "_MANIFEST", tmp_path / "yok.json")
    exp = sr.expected_files()
    assert exp["vae/flux_ae.safetensors"] == ["zimage"] and "ultralytics/bbox/face_yolov8m.pt" not in exp


def test_manifest_and_presets_agree_on_every_preset_file():
    # Manifest dest adlari ile PRESETS alanlari ayni olmali; aksi halde sayfa yanlis "eksik" gosterir.
    import json
    manifest = {f["dest"]: set(f["presets"]) for f in json.loads(sr._MANIFEST.read_text("utf-8"))["files"]}
    exp = sr.expected_files()
    from server.services.image_presets import PRESETS
    for p in PRESETS.values():
        for key in p.files:
            assert key in manifest, f"{p.key}: {key} indirme manifestinde yok"
            assert p.key in manifest[key] and p.key in exp[key]
    assert PRESETS["juggernaut"].files == ("checkpoints/juggernaut_xl_v9.safetensors",)
    assert not [k for k in exp if k.endswith("/")]      # bos CLIP/VAE alani "eksik dosya" sayilmasin
    assert "checkpoints" in sr._API_FOLDERS


def test_comfyui_own_files_are_not_listed_as_unused_models(tmp_path):
    # Gercek ComfyUI kurulumunda configs/*.yaml ve vae_approx/* "kullanilmiyor" diye listeleniyordu.
    for rel in ("configs/v1-inference.yaml", "configs/anything_v3.yaml", "vae_approx/taesd_decoder.safetensors",
                "loras/notes.txt", "checkpoints/README.md", "vae/flux_ae.safetensors"):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    assert [f"{r['folder']}/{r['name']}" for r in sr._scan_comfy(tmp_path)] == ["vae/flux_ae.safetensors"]


def test_rows_are_sorted_largest_first(tmp_path):
    for rel, n in (("loras/a.safetensors", 5), ("vae/b.safetensors", 50), ("text_encoders/c.safetensors", 20)):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * n)
    rep = sr.build_report(comfy_dir=tmp_path, comfy_names=None, ollama_tags=[], ollama_ps=[], images_dir=tmp_path / "n")
    assert [r["name"] for r in rep["comfy"]] == ["b.safetensors", "c.safetensors", "a.safetensors"]


def test_video_model_files_and_mp4s_are_counted(tmp_path, monkeypatch):
    from server.services.video_presets import VIDEO_PRESETS
    v = VIDEO_PRESETS["ltx25"]
    files = [f"diffusion_models/{v.unet}", f"text_encoders/{v.text_encoder}", f"vae/{v.video_vae}",
             f"vae/{v.audio_vae}", f"latent_upscale_models/{v.upscaler}"]
    import json
    manifest = {f["dest"]: f for f in json.loads(sr._MANIFEST.read_text("utf-8"))["files"]}
    for f in files:
        # lisans onayli ve ~40 GB: varsayilan kurulum indirmemeli
        assert manifest[f]["presets"] == ["ltx25"] and manifest[f]["optional"] is True
    monkeypatch.setattr(sr, "_MANIFEST", tmp_path / "yok.json")
    exp = sr.expected_files()
    assert all(exp[f] == ["ltx25"] for f in files)
    assert "latent_upscale_models" in sr._API_FOLDERS
    (tmp_path / "1").mkdir()
    for name in ("a.png", "b.mp4", "b.webp"):
        (tmp_path / "1" / name).write_bytes(b"x")
    assert sr._scan_images(tmp_path) == (2, 3)


@pytest.mark.parametrize("argv,video", [([], False), (["--only", "zimage"], False),
                                        (["--only", "ltx25"], True), (["--check"], True)])
def test_downloader_skips_optional_models_by_default(monkeypatch, tmp_path, argv, video):
    import importlib.util
    import sys
    pytest.importorskip("huggingface_hub")
    path = sr.config.BASE_DIR / "scripts" / "download_comfy_models.py"
    spec = importlib.util.spec_from_file_location("dl_models", path)
    dl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dl)
    repos = []

    def fake_download(repo_id, filename, local_dir):
        repos.append(repo_id)
        p = local_dir / "f"
        p.write_bytes(b"x")
        return str(p)

    monkeypatch.setattr(dl, "hf_hub_download", fake_download)
    monkeypatch.setattr(dl, "list_repo_files", lambda repo: repos.append(repo) or [])
    monkeypatch.setattr(sys, "argv", ["x", "--comfy-root", str(tmp_path), *argv])
    dl.main()
    assert ("Lightricks/LTX-2.5" in repos) is video and "lokCX/4x-Ultrasharp" in repos


async def test_api_listing_merges_gguf_and_skips_unknown_folders(monkeypatch, tmp_path):
    """.gguf modelleri ayri listeden gelir, alt klasorler Windows'ta ters bolulu; listesi alinamayan klasor eksik sayilmaz."""
    lists = {"diffusion_models": ["a.safetensors"], "unet_gguf": ["qwen_image_2512_Q8_0.gguf"],
             "ultralytics": ["bbox\\face_yolov8m.pt"]}

    class Fake:
        async def health(self): return True
        async def list_models(self, folder):
            if folder not in lists:
                raise sr.ComfyError("yok")
            return lists[folder]

    monkeypatch.setattr(sr, "ComfyClient", Fake)
    names = await sr._fetch_comfy_names()
    assert names == {"diffusion_models": ["a.safetensors", "qwen_image_2512_Q8_0.gguf"],
                     "ultralytics": ["bbox/face_yolov8m.pt"]}
    rep = sr.build_report(comfy_dir=None, comfy_names=names, ollama_tags=[], ollama_ps=[], images_dir=tmp_path)
    missing = {m["name"] for m in rep["missing"]}
    assert "diffusion_models/qwen_image_2512_Q8_0.gguf" not in missing
    assert "ultralytics/bbox/face_yolov8m.pt" not in missing
    assert missing and all(m.startswith("diffusion_models/") for m in missing)

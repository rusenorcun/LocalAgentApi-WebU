from server import config
from server.services.comfy_client import ComfyClient


def test_discard_removes_only_our_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "COMFY_OUTPUT_DIR", str(tmp_path))
    ours = tmp_path / "localagent" / "img_00001_.png"
    ours.parent.mkdir()
    ours.write_bytes(b"x")
    other = tmp_path / "baska.png"
    other.write_bytes(b"x")
    c = ComfyClient()
    c.discard_output({"filename": "img_00001_.png", "subfolder": "localagent", "type": "output"})
    c.discard_output({"filename": "baska.png", "subfolder": "", "type": "output"})
    c.discard_output({"filename": "../baska.png", "subfolder": "localagent", "type": "output"})
    assert not ours.exists() and other.exists()


def test_discard_is_noop_without_output_dir(monkeypatch):
    monkeypatch.setattr(config, "COMFY_OUTPUT_DIR", "")
    ComfyClient().discard_output({"filename": "x.png", "subfolder": "localagent"})


def test_discard_input_removes_only_localagent_uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "COMFY_INPUT_DIR", str(tmp_path))
    ours = tmp_path / "localagent" / "src.png"
    ours.parent.mkdir()
    ours.write_bytes(b"x")
    other = tmp_path / "example.png"
    other.write_bytes(b"x")
    c = ComfyClient()
    c.discard_input("localagent/src.png")
    c.discard_input("example.png")
    c.discard_input("localagent/../example.png")
    assert not ours.exists() and other.exists()


def test_discard_retries_when_file_is_locked(tmp_path, monkeypatch):
    from pathlib import Path

    from server.services import comfy_client
    monkeypatch.setattr(config, "COMFY_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setattr(comfy_client.time, "sleep", lambda s: None)
    f = tmp_path / "localagent" / "img.png"
    f.parent.mkdir()
    f.write_bytes(b"x")
    calls = {"n": 0}
    real_unlink = Path.unlink

    def flaky(self, missing_ok=False):
        calls["n"] += 1
        if calls["n"] == 1:
            raise PermissionError("WinError 32")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", flaky)
    ComfyClient().discard_output({"filename": "img.png", "subfolder": "localagent", "type": "output"})
    assert calls["n"] == 2 and not f.exists()


def test_discard_removes_mp4_and_poster(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "COMFY_OUTPUT_DIR", str(tmp_path))
    d = tmp_path / "localagent"
    d.mkdir()
    c = ComfyClient()
    for name in ("vid_00001_.mp4", "vid_poster_00001_.png"):
        (d / name).write_bytes(b"x")
        c.discard_output({"filename": name, "subfolder": "localagent", "type": "output"})
    assert list(d.iterdir()) == []

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "localagent-img.py"
spec = importlib.util.spec_from_file_location("localagent_img", SCRIPT)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

PNG = b"\x89PNG-fake-bytes"


class Handler(BaseHTTPRequestHandler):
    mode = "ok"
    posts: list = []

    def log_message(self, *a):
        pass

    def _send(self, code, payload, ctype="application/json"):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).posts.append((self.path, self.headers.get("Authorization"), body))
        m = type(self).mode
        if m == "dl_fail":
            return self._send(200, {"id": "j" * 32, "status": "done", "seed": 7, "preset": "zimage",
                                    "url": "/api/v2/openai/v1/images/x/file"})
        if m == "forbidden":
            return self._send(403, {"detail": "Bu model için izniniz yok"})
        if m == "comfy_down":
            return self._send(503, {"detail": "Görsel motoru (ComfyUI) çalışmıyor"})
        if m == "html":
            return self._send(200, b"<html>502 bad gateway</html>", "text/html")
        if m == "nourl":
            return self._send(200, {"id": "j", "status": "done", "seed": 7})
        if m == "running":
            return self._send(200, {"id": "job-123", "status": "running"})
        if m == "error":
            return self._send(200, {"id": "j", "status": "error", "error": "Bu istek engellendi"})
        self._send(200, {"id": "j" * 32, "status": "done", "seed": 7, "preset": "zimage",
                         "width": 8, "height": 8, "title": "Kedi",
                         "url": "/api/v2/openai/v1/images/" + "j" * 32 + "/file"})

    def do_GET(self):
        if type(self).mode == "dl_fail":
            return self._send(500, {"detail": "disk dolu"})
        self._send(200, PNG, "image/png")


@pytest.fixture
def server():
    Handler.mode, Handler.posts = "ok", []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def env(base, key="loc_secret"):
    e = {"LOCALAGENT_API_BASE": base}
    if key:
        e["LOCALAGENT_API_KEY"] = key
    return e


def test_slugify():
    assert cli.slugify("Yağmurlu İstanbul Sokağı!") == "yagmurlu-istanbul-sokagi"
    assert cli.slugify("../../etc/passwd") == "etc-passwd"
    assert cli.slugify("???") == "image"
    assert len(cli.slugify("a" * 200)) == 48


def test_success_writes_file_and_prints_path(server, tmp_path, capsys):
    out = tmp_path / "images"
    code = cli.main(["Yağmurlu sokak", "--out", str(out), "--preset", "zimage", "--aspect", "16:9"], env(server))
    assert code == 0
    printed = capsys.readouterr().out.strip()
    assert Path(printed) == out / "yagmurlu-sokak-7.png" and Path(printed).read_bytes() == PNG
    path, auth, body = Handler.posts[0]
    assert path == "/api/v2/openai/v1/images/generations" and auth == "Bearer loc_secret"
    assert body["prompt"] == "Yağmurlu sokak" and body["preset"] == "zimage" and body["aspect"] == "16:9"
    assert body["delivery"] == "file" and body["wait"] is True


def test_never_overwrites(server, tmp_path, capsys):
    out = tmp_path / "i"
    cli.main(["kedi", "--out", str(out)], env(server))
    cli.main(["kedi", "--out", str(out)], env(server))
    assert sorted(p.name for p in out.iterdir()) == ["kedi-7-2.png", "kedi-7.png"]


def test_json_output(server, tmp_path, capsys):
    assert cli.main(["kedi", "--out", str(tmp_path), "--json"], env(server)) == 0
    data = json.loads(capsys.readouterr().out)
    assert set(data) == {"path", "id", "seed", "preset"} and data["seed"] == 7 and data["preset"] == "zimage"


def test_missing_key_is_exit_2(server, tmp_path, capsys):
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server, key=None)) == 2
    assert "LOCALAGENT_API_KEY" in capsys.readouterr().err
    assert Handler.posts == []


def test_forbidden_is_exit_2(server, tmp_path, capsys):
    Handler.mode = "forbidden"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 2
    assert "Bu model için izniniz yok" in capsys.readouterr().err


def test_comfy_down_and_error_status_are_exit_3(server, tmp_path, capsys):
    Handler.mode = "comfy_down"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 3
    assert "ComfyUI" in capsys.readouterr().err
    Handler.mode = "error"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 3
    assert "engellendi" in capsys.readouterr().err


def test_running_is_exit_4_and_prints_job_id(server, tmp_path, capsys):
    Handler.mode = "running"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 4
    assert "job-123" in capsys.readouterr().err
    assert cli.main(["kedi", "--out", str(tmp_path), "--json"], env(server)) == 4
    assert json.loads(capsys.readouterr().out) == {"id": "job-123", "status": "running"}


def test_unreachable_server_is_exit_3(tmp_path, capsys):
    assert cli.main(["kedi", "--out", str(tmp_path)], env("http://127.0.0.1:9")) == 3


# --- sertlestirme: bozuk sunucu yanitlari asla traceback ile cokmemeli ----------------

def test_html_200_from_proxy_is_exit_3_not_a_traceback(server, tmp_path, capsys):
    Handler.mode = "html"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 3
    assert capsys.readouterr().err.strip()


def test_done_without_url_is_exit_3(server, tmp_path, capsys):
    Handler.mode = "nourl"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 3


def test_download_failure_is_exit_3_and_writes_nothing(server, tmp_path, capsys):
    Handler.mode = "dl_fail"
    assert cli.main(["kedi", "--out", str(tmp_path / "o")], env(server)) == 3
    assert not (tmp_path / "o").exists() or not list((tmp_path / "o").iterdir())


def test_out_path_that_is_a_file_is_exit_2(server, tmp_path, capsys):
    blocker = tmp_path / "images"
    blocker.write_text("x")
    assert cli.main(["kedi", "--out", str(blocker)], env(server)) == 2     # yerel yol sorunu = yapilandirma
    assert "images" in capsys.readouterr().err


def test_prompt_with_only_symbols_still_gets_a_safe_filename(server, tmp_path, capsys):
    assert cli.main(["???", "--out", str(tmp_path)], env(server)) == 0
    assert Path(capsys.readouterr().out.strip()).name == "image-7.png"

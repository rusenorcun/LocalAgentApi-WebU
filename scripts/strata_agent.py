#!/usr/bin/env python3
"""LocalAgent Strata Host Agent.

Uygulama Docker (Linux) icinde calisir; Strata ise Windows'ta (GPU + RAM) calisan
ayri bir sunucudur ve container icinden baslatilip durdurulamaz. Bu kucuk servis
ana makinede calisir ve Strata'nin kendi CLI'si (`strata runtime start|stop|status`)
uzerinden profilleri yonetir:

  GET  /health                     -> "OK"
  GET  /status?profile=NAME        -> strata runtime status --json
  POST /start   {"profile": NAME}  -> strata runtime start --json (hazir olana kadar bekler)
  POST /stop    {"profile": NAME}  -> strata runtime stop --json (+ port hala aciksa surec agaci)

Guvenlik: yalniz 127.0.0.1'de dinler (Docker Desktop host.docker.internal'i host
loopback'ine yonlendirir) ve her istekte X-Strata-Token basligi ister. Token
data/.strata_agent_token dosyasindadir; ilk calismada uretilir ve container ayni
dosyayi data/ baglamasi uzerinden okur.

Calistirma: scripts/start_strata_agent.bat (pythonw, pencere acmaz).
"""
from __future__ import annotations

import glob
import json
import os
import re
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

try:
    import psutil
except ImportError:
    psutil = None  # type: ignore

HOST = os.getenv("STRATA_AGENT_HOST", "127.0.0.1")
PORT = int(os.getenv("STRATA_AGENT_PORT", "11436"))
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TOKEN_FILE = DATA_DIR / ".strata_agent_token"
LOG_FILE = DATA_DIR / "strata_agent.log"
LOCALAPPDATA = Path(os.getenv("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
STRATA_ROOT = LOCALAPPDATA / "Strata"
START_WAIT_S = int(os.getenv("STRATA_START_WAIT_S", "600"))
_PROFILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_CREATE_NO_WINDOW = 0x08000000

_op_lock = threading.Lock()          # ayni anda tek start/stop


def _log(msg: str) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


def _token() -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if TOKEN_FILE.exists():
        t = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if t:
            return t
    t = secrets.token_urlsafe(32)
    TOKEN_FILE.write_text(t, encoding="utf-8")
    return t


def _terminal_dir() -> Path:
    """Strata Terminal kurulumu: once terminal/current, yoksa en yeni surum klasoru."""
    env = os.getenv("STRATA_TERMINAL_DIR")
    if env and (Path(env) / "strata.py").exists():
        return Path(env)
    cur = STRATA_ROOT / "terminal" / "current"
    if (cur / "strata.py").exists():
        return cur
    found = sorted(glob.glob(str(STRATA_ROOT / "terminal" / "*" / "strata.py")))
    if not found:
        raise RuntimeError(f"Strata Terminal bulunamadi: {STRATA_ROOT / 'terminal'}")
    return Path(found[-1]).parent


def _strata(args: list[str], timeout: float) -> dict:
    root = _terminal_dir()
    py = root / "python" / "python.exe"
    if not py.exists():
        py = STRATA_ROOT / "terminal" / "current" / "python" / "python.exe"
    env = dict(os.environ, PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    cmd = [str(py), str(root / "strata.py"), *args, "--json"]
    _log("run: " + " ".join(args))
    p = subprocess.run(cmd, cwd=str(root), env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
                       stdin=subprocess.DEVNULL)
    out = (p.stdout or "").strip()
    # --json ciktisi son satirdaki JSON nesnesidir
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
                data.setdefault("exit_code", p.returncode)
                return data
            except json.JSONDecodeError:
                pass
    return {"ok": False, "exit_code": p.returncode,
            "error": (p.stderr or out or "strata ciktisi okunamadi").strip()[-800:]}


def _profile_port(profile: str) -> int | None:
    """Profilin dinledigi port (profiles/<p>.json overrides.port ya da launch config)."""
    try:
        roaming = Path(os.getenv("APPDATA", "")) / "Strata" / "profiles" / f"{profile}.json"
        d = json.loads(roaming.read_text(encoding="utf-8"))
        port = (d.get("overrides") or {}).get("port")
        if port:
            return int(port)
        src = d.get("source_config")
        if src:
            return int(json.loads(Path(src).read_text(encoding="utf-8")).get("port") or 0) or None
    except Exception:
        return None
    return None


def _port_up(port: int) -> bool:
    try:
        req = Request(f"http://127.0.0.1:{port}/v1/models")
        with urlopen(req, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _kill_strata_on_port(port: int) -> bool:
    """`runtime stop` sahiplenmedigi (orn. masaustu uygulamasinin actigi) Strata
    sunucusunu durdurur: porttaki surec Strata klasorundense surec agacini sonlandirir."""
    if psutil is None:
        return False
    killed = False
    for c in psutil.net_connections(kind="tcp"):
        if c.status != psutil.CONN_LISTEN or not c.laddr or c.laddr.port != port or not c.pid:
            continue
        try:
            proc = psutil.Process(c.pid)
            exe = (proc.exe() or "").lower()
            if "strata" not in exe:
                _log(f"port {port} Strata degil ({exe}); dokunulmadi")
                continue
            tree = proc.children(recursive=True) + [proc]
            for p in tree:
                try:
                    p.terminate()
                except Exception:
                    pass
            _, alive = psutil.wait_procs(tree, timeout=15)
            for p in alive:
                try:
                    p.kill()
                except Exception:
                    pass
            killed = True
            _log(f"port {port}: Strata surec agaci sonlandirildi (pid {c.pid})")
        except Exception as e:
            _log(f"port {port} sonlandirma hatasi: {e}")
    return killed


def do_status(profile: str) -> dict:
    data = _strata(["runtime", "status", "--profile", profile], timeout=60)
    port = _profile_port(profile)
    if port:
        data["port"] = port
        data["port_up"] = _port_up(port)
    return data


def do_start(profile: str) -> dict:
    with _op_lock:
        port = _profile_port(profile)
        if port and _port_up(port):
            return {"ok": True, "profile": profile, "state": "ready", "port": port, "already": True}
        t0 = time.monotonic()
        data = _strata(["runtime", "start", "--profile", profile, "--wait", str(START_WAIT_S)],
                       timeout=START_WAIT_S + 60)
        data["elapsed_s"] = round(time.monotonic() - t0, 1)
        if port:
            data["port"] = port
        _log(f"start {profile}: ok={data.get('ok')} state={data.get('state')} {data.get('elapsed_s')} sn")
        return data


def do_stop(profile: str) -> dict:
    with _op_lock:
        data = _strata(["runtime", "stop", "--profile", profile], timeout=120)
        port = _profile_port(profile)
        if port:
            data["port"] = port
            # Strata'nin sahiplenmedigi bir ornek hala acik olabilir (masaustu uygulamasi).
            deadline = time.monotonic() + 10
            while _port_up(port) and time.monotonic() < deadline:
                time.sleep(0.5)
            if _port_up(port):
                data["force_killed"] = _kill_strata_on_port(port)
                time.sleep(1.0)
            data["port_up"] = _port_up(port)
            data["ok"] = not data["port_up"]
        _log(f"stop {profile}: ok={data.get('ok')} state={data.get('state')}")
        return data


class Handler(BaseHTTPRequestHandler):
    token = ""

    def _send(self, code: int, obj) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        got = self.headers.get("X-Strata-Token", "")
        return bool(got) and secrets.compare_digest(got, self.token)

    def _profile(self, value) -> str | None:
        if isinstance(value, str) and _PROFILE_RE.match(value):
            return value
        self._send(400, {"ok": False, "error": "gecersiz profil adi"})
        return None

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"OK")
            return
        if not self._authorized():
            return self._send(401, {"ok": False, "error": "yetkisiz"})
        if url.path == "/status":
            profile = self._profile((parse_qs(url.query).get("profile") or [""])[0])
            if profile:
                try:
                    self._send(200, do_status(profile))
                except Exception as e:
                    self._send(500, {"ok": False, "error": str(e)})
            return
        self._send(404, {"ok": False, "error": "bulunamadi"})

    def do_POST(self):
        if not self._authorized():
            return self._send(401, {"ok": False, "error": "yetkisiz"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except Exception:
            return self._send(400, {"ok": False, "error": "gecersiz JSON"})
        path = urlparse(self.path).path
        if path not in ("/start", "/stop"):
            return self._send(404, {"ok": False, "error": "bulunamadi"})
        profile = self._profile(body.get("profile"))
        if not profile:
            return
        try:
            data = do_start(profile) if path == "/start" else do_stop(profile)
            self._send(200 if data.get("ok") else 502, data)
        except subprocess.TimeoutExpired:
            self._send(504, {"ok": False, "error": "strata komutu zaman asimina ugradi"})
        except Exception as e:
            _log(f"{path} {profile} hata: {e}")
            self._send(500, {"ok": False, "error": str(e)})

    def log_message(self, format, *args):
        pass


def main() -> None:
    Handler.token = _token()
    _log(f"Strata ajani basladi: {HOST}:{PORT} (terminal: {_terminal_dir()})")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()

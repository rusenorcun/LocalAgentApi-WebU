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

Guc yonetimi (sunucudaki services/host_power.py; WoL ile acilan makineyi bosta kapatir):

  GET  /power/status                  -> {state: idle|pending|cancelled|shutting_down|error, ...}
  POST /power/shutdown {"delay_s": N} -> N sn geri sayim, sonra kapat. Makine o an kullaniliyorsa
                                         (oturum acik, kilitsiz, son giris < POWER_IN_USE_IDLE_S)
                                         notify=true olur ve oturumdaki guc_bildirim.ps1 iptal
                                         edilebilir bir pencere gosterir; degilse hicbir sey gorunmez.
  POST /power/cancel {"reason": R}    -> geri sayimi iptal eder (R="user": kullanici iptal etti)
  POST /power/session {...}           -> oturumdaki guc_bildirim.ps1'in nabzi (bosta sure, kilit)

ComfyUI kopyalari (sunucudaki comfy_client.discard_*; gorseller yalniz sunucuda saklanir):
  POST /comfy/discard {"kind": "output"|"input", "name": "localagent/x.png"}
                                       -> ComfyUI/<kind>/localagent altindaki dosyayi siler.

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


# ── Guc yonetimi ─────────────────────────────────────────────────────────────

POWER_IN_USE_IDLE_S = int(os.getenv("POWER_IN_USE_IDLE_S", "600"))
_SESSION_FRESH_S = 20.0
_SHUTDOWN_STUCK_S = 600.0
_power_lock = threading.Lock()
_power: dict = {"state": "idle", "deadline": None, "reason": None, "notify": False,
                "seq": 0, "at": None, "error": None}
_session: dict = {"ts": 0.0, "idle_s": None, "locked": None, "user": None}
_can_shutdown: bool | None = None


def _in_use() -> bool:
    """Oturumdaki kullanici makineyi kullaniyor mu (guc_bildirim.ps1 nabzina gore)."""
    s = _session
    return (time.time() - s["ts"] < _SESSION_FRESH_S and not s["locked"]
            and s["idle_s"] is not None and s["idle_s"] < POWER_IN_USE_IDLE_S)


def _shutdown_privilege() -> bool | None:
    global _can_shutdown
    if _can_shutdown is None and os.name == "nt":
        try:
            out = subprocess.run(["whoami", "/priv"], capture_output=True, text=True, timeout=10,
                                 encoding="oem", errors="replace",
                                 creationflags=_CREATE_NO_WINDOW).stdout
            _can_shutdown = "SeShutdownPrivilege" in out
        except Exception:
            pass
    return _can_shutdown


def power_status() -> dict:
    with _power_lock:
        d = {k: v for k, v in _power.items() if k != "seq"}
        if d["state"] == "pending" and d["deadline"]:
            d["remaining_s"] = max(0, round(d["deadline"] - time.time()))
        d["in_use"] = _in_use()
        age = time.time() - _session["ts"]
        d["session"] = None if _session["ts"] == 0 else {
            "age_s": round(age), "idle_s": _session["idle_s"], "locked": _session["locked"],
            "user": _session["user"]}
    d["can_shutdown"] = _shutdown_privilege()
    d["ok"] = True
    return d


def _do_shutdown(force: bool) -> None:
    # Kimse kullanmiyorsa /f: kaydedilmemis bir uygulama kapanmayi sonsuza dek bekletmesin.
    # Kullanici uyarildiysa /f yok: Windows kapanmayi engelleyen uygulamalari gosterir.
    cmd = ["shutdown", "/s", "/t", "0", "/d", "p:0:0"] + (["/f"] if force else [])
    _log(f"guc: kapatiliyor ({' '.join(cmd)})")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                           encoding="oem" if os.name == "nt" else None, errors="replace",
                           creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0)
        if p.returncode != 0:
            raise RuntimeError((p.stderr or p.stdout or f"cikis {p.returncode}").strip())
        # Hala calisiyorsak kapanma engellendi (or. kaydedilmemis belge): sunucu tekrar denesin.
        time.sleep(_SHUTDOWN_STUCK_S)
        raise RuntimeError(f"kapatma komutu verildi ama makine {_SHUTDOWN_STUCK_S:.0f} sn icinde kapanmadi")
    except Exception as e:
        _log(f"guc: kapatma basarisiz: {e}")
        with _power_lock:
            _power.update(state="error", error=str(e), at=time.time())


def _countdown(seq: int) -> None:
    while True:
        with _power_lock:
            if _power["seq"] != seq or _power["state"] != "pending":
                return
            if _in_use():
                _power["notify"] = True       # kullanici geri sayim sirasinda geldi
            remaining = _power["deadline"] - time.time()
            if remaining <= 0:
                _power.update(state="shutting_down", at=time.time())
                notified = _power["notify"]
                break
        time.sleep(min(1.0, max(0.05, remaining)))
    _do_shutdown(force=not notified)


def power_shutdown(delay_s) -> dict:
    try:
        delay = max(0, min(3600, int(delay_s)))
    except (TypeError, ValueError):
        delay = 180
    with _power_lock:
        if _power["state"] in ("pending", "shutting_down"):
            return {"ok": True, "already": True, "state": _power["state"], "notify": _power["notify"]}
        _power["seq"] += 1
        _power.update(state="pending", deadline=time.time() + delay, reason=None,
                      notify=_in_use(), at=time.time(), error=None)
        seq, notify = _power["seq"], _power["notify"]
    threading.Thread(target=_countdown, args=(seq,), daemon=True).start()
    _log(f"guc: {delay} sn sonra kapatma istendi (bildirim: {notify})")
    return {"ok": True, "state": "pending", "delay_s": delay, "notify": notify}


def power_cancel(reason) -> dict:
    reason = reason if isinstance(reason, str) and len(reason) <= 64 else "bilinmiyor"
    with _power_lock:
        if _power["state"] != "pending":
            return {"ok": False, "state": _power["state"], "error": "bekleyen kapatma yok"}
        _power["seq"] += 1
        _power.update(state="cancelled", reason=reason, deadline=None, at=time.time())
    _log(f"guc: kapatma iptal edildi ({reason})")
    return {"ok": True, "state": "cancelled", "reason": reason}


# ── ComfyUI kopyalari ─────────────────────────────────────────────────────────
COMFY_DIR = Path(os.getenv("COMFY_DIR", r"C:\AI\ComfyUI_windows_portable\ComfyUI"))
_COMFY_SUB = "localagent"


def comfy_discard(body: dict) -> tuple[int, dict]:
    """Yalniz ComfyUI/<output|input>/localagent/<dosya> silinir; disariya isaret eden yol reddedilir."""
    kind, name = body.get("kind"), body.get("name")
    if kind not in ("output", "input") or not isinstance(name, str) or not 0 < len(name) <= 200:
        return 400, {"ok": False, "error": "gecersiz istek"}
    try:
        base = (COMFY_DIR / kind).resolve()
        target = (base / name).resolve()
    except (OSError, ValueError):
        return 400, {"ok": False, "error": "gecersiz yol"}
    if target.parent != base / _COMFY_SUB:
        return 400, {"ok": False, "error": "izin verilmeyen yol"}
    for _ in range(10):      # ComfyUI dosyayi kisa sure acik tutabilir (WinError 32)
        try:
            target.unlink(missing_ok=True)
            return 200, {"ok": True}
        except PermissionError:
            time.sleep(0.3)
        except OSError as e:
            return 500, {"ok": False, "error": str(e)[:200]}
    _log(f"comfy: silinemedi {target}")
    return 409, {"ok": False, "error": "dosya kullanimda"}


def power_session(body: dict) -> dict:
    try:
        idle = float(body.get("idle_s"))
    except (TypeError, ValueError):
        idle = None
    user = body.get("user")
    with _power_lock:
        _session.update(ts=time.time(), idle_s=idle, locked=bool(body.get("locked")),
                        user=user if isinstance(user, str) and len(user) <= 64 else None)
    return power_status()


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
        if url.path == "/power/status":
            return self._send(200, power_status())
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
        if not isinstance(body, dict):
            return self._send(400, {"ok": False, "error": "gecersiz govde"})
        if path == "/power/shutdown":
            return self._send(200, power_shutdown(body.get("delay_s", 180)))
        if path == "/power/cancel":
            return self._send(200, power_cancel(body.get("reason")))
        if path == "/power/session":
            return self._send(200, power_session(body))
        if path == "/comfy/discard":
            return self._send(*comfy_discard(body))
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

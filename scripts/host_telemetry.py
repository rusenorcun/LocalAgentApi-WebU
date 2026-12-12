#!/usr/bin/env python3
"""LocalAgent Host Telemetry Service.

Uygulama Docker (Linux) içinde çalıştığı için Windows'taki Ollama süreçlerini
(ollama.exe, llama-server.exe runner'ları) göremez. Bu servis ana makinede
çalışır ve Ollama'ya ait gerçek metrikleri toplar:

  - Süreç CPU %'si (Görev Yöneticisi gibi tüm çekirdeklere normalize)
  - Çalışma kümesi / özel bellek
  - Disk okuma/yazma hızı (model diskten belleğe alınırken okuma MB/s)
  - Ollama sunucusunun çalışma süresi
  - GPU yükü: toplam + yalnızca Ollama (Görev Yöneticisi ile aynı "GPU Engine"
    sayaçları; pywin32 yoksa nvidia-smi) ve GPU bellek (nvidia-smi)
  - Model klasörünün bulunduğu sürücünün boyutu

Her saniye data/host_stats.json dosyasına yazar ve 0.0.0.0:11435/stats
üzerinden HTTP ile sunar.
"""
from __future__ import annotations

from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

try:
    import psutil
except ImportError:
    psutil = None  # type: ignore

PORT = 11435
SAMPLE_INTERVAL = 1.0
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
_OLLAMA_KEYS = ("ollama", "llama-server", "llama_server", "llama-quantize")

_latest_stats: dict = {}
_stats_lock = threading.Lock()

# pid -> psutil.Process (cpu_percent() ölçümü aynı nesne üzerinde birikir)
_procs: dict[int, "psutil.Process"] = {}
# pid -> (read_bytes, write_bytes)
_last_io: dict[int, tuple[int, int]] = {}
_last_sample: float = 0.0


def _is_ollama(p: "psutil.Process") -> bool:
    try:
        name = (p.name() or "").lower()
        if any(k in name for k in _OLLAMA_KEYS):
            return True
        exe = (p.exe() or "").lower()
        return "\\ollama\\" in exe or "/ollama/" in exe
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def _models_dir() -> str:
    d = os.environ.get("OLLAMA_MODELS") or os.path.expanduser("~/.ollama/models")
    return d if os.path.exists(d) else os.path.expanduser("~")


class _GpuEngineCounters:
    """Görev Yöneticisi'nin GPU % değeri: Windows "GPU Engine" performans sayaçları.

    nvidia-smi'nin utilization.gpu değeri "örnekleme aralığında herhangi bir kernel
    çalıştı mı" oranıdır ve boşta bile %15-30 gösterebilir. Görev Yöneticisi ise
    her motor (3D, Compute, Copy, VideoDecode...) için süreç kullanımlarını toplar
    ve en yoğun motoru gösterir. Sayaç örnekleri süreç bazlı olduğu için yalnızca
    Ollama süreçlerinin GPU yükü de hesaplanabilir.
    """

    _INST = re.compile(r"pid_(\d+)_luid_(\w+?_\w+?)_phys_(\d+)_eng_(\d+)_engtype_(.*)")

    def __init__(self) -> None:
        import win32pdh  # pywin32

        self._pdh = win32pdh
        self._q = win32pdh.OpenQuery()
        self._eng = win32pdh.AddEnglishCounter(self._q, r"\GPU Engine(*)\Utilization Percentage")
        self._mem = win32pdh.AddEnglishCounter(self._q, r"\GPU Adapter Memory(*)\Dedicated Usage")
        win32pdh.CollectQueryData(self._q)

    def sample(self, ollama_pids: set[int]) -> tuple[float, float, float | None] | None:
        """(toplam %, Ollama %, ayrılmış bellek MB) — ayrık GPU'nun (en çok ayrılmış belleği olan adaptör) sayaçlarından."""
        pdh = self._pdh
        pdh.CollectQueryData(self._q)
        try:
            engines = pdh.GetFormattedCounterArray(self._eng, pdh.PDH_FMT_DOUBLE)
            mems = pdh.GetFormattedCounterArray(self._mem, pdh.PDH_FMT_LARGE)
        except Exception:
            return None
        # iGPU + ayrık GPU varsa ayrık GPU'yu seç ("luid_0x..._0x..._phys_0")
        luid = None
        mem_mb: float | None = None
        if mems:
            top, top_bytes = max(mems.items(), key=lambda kv: kv[1])
            m = re.match(r"luid_(\w+?_\w+?)_phys", top)
            luid = m[1] if m else None
            mem_mb = round(top_bytes / 1024 ** 2)
        total: dict[tuple, float] = {}
        mine: dict[tuple, float] = {}
        for inst, val in engines.items():
            m = self._INST.match(inst)
            if not m or (luid and m[2] != luid):
                continue
            key = (m[2], m[3], m[4])
            total[key] = total.get(key, 0.0) + val
            if int(m[1]) in ollama_pids:
                mine[key] = mine.get(key, 0.0) + val
        return (
            round(min(100.0, max(total.values(), default=0.0)), 1),
            round(min(100.0, max(mine.values(), default=0.0)), 1),
            mem_mb,
        )


_gpu_counters: _GpuEngineCounters | None = None
_gpu_counters_failed = False


def _gpu_engine_usage(ollama_pids: set[int]) -> tuple[float, float, float | None] | None:
    global _gpu_counters, _gpu_counters_failed
    if _gpu_counters_failed or os.name != "nt":
        return None
    try:
        if _gpu_counters is None:
            _gpu_counters = _GpuEngineCounters()
        return _gpu_counters.sample(ollama_pids)
    except Exception:
        _gpu_counters_failed = True  # pywin32 yok veya sayaçlar kapalı → nvidia-smi
        return None


# nvidia-smi her çağrıda yeni süreç açıp sürücüyü (NVML) başlatır; saniyede bir
# çalıştırmak hem gereksiz yük hem de Windows kapanırken "nvidia-smi başlatılamadı"
# hatası üretir. Bu yüzden: ad + toplam bellek bir kez okunur, anlık yük ve
# bellek GPU performans sayaçlarından gelir; sayaçlar yoksa nvidia-smi en fazla
# NVSMI_FALLBACK_INTERVAL saniyede bir çağrılır ve sonuç önbellekten verilir.
NVSMI_FALLBACK_INTERVAL = 10.0
NVSMI_STATIC_RETRY = 60.0
_gpu_static: dict | None = None
_gpu_static_at = -NVSMI_STATIC_RETRY
_gpu_cache: dict | None = None
_gpu_cache_at = -NVSMI_FALLBACK_INTERVAL


def _gpu_static_info() -> dict | None:
    """GPU adı ve toplam bellek — değişmez, bir kez okunur (başarısızsa 60 sn'de bir yeniden denenir)."""
    global _gpu_static, _gpu_static_at
    if _gpu_static is not None:
        return _gpu_static
    now = time.monotonic()
    if now - _gpu_static_at < NVSMI_STATIC_RETRY:
        return None
    _gpu_static_at = now
    full = _nvidia_smi()
    if full is not None:
        _gpu_static = {"name": full["name"], "mem_total_mb": full["mem_total_mb"]}
    return _gpu_static


def _gpu_fallback() -> dict | None:
    """Sayaçlar kullanılamıyorsa: nvidia-smi, en fazla NVSMI_FALLBACK_INTERVAL sn'de bir."""
    global _gpu_cache, _gpu_cache_at
    now = time.monotonic()
    if now - _gpu_cache_at >= NVSMI_FALLBACK_INTERVAL:
        _gpu_cache_at = now
        _gpu_cache = _nvidia_smi()
    return dict(_gpu_cache) if _gpu_cache else None


def _nvidia_smi() -> dict | None:
    """GPU adı, yük ve bellek (nvidia-smi)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        res = subprocess.run(
            [exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        parts = [x.strip() for x in res.stdout.strip().splitlines()[0].split(",")]
        return {
            "name": parts[0],
            "util_percent": float(parts[1]),
            "mem_used_mb": float(parts[2]),
            "mem_total_mb": float(parts[3]),
        }
    except Exception:
        return None


def get_stats() -> dict:
    global _last_sample
    if psutil is None:
        return {"ok": False, "error": "psutil_not_installed"}

    now = time.monotonic()
    dt = now - _last_sample if _last_sample else 0.0
    _last_sample = now
    cpu_count = psutil.cpu_count() or 1

    # Yeni Ollama süreçlerini ekle, kapananları at
    alive: set[int] = set()
    for p in psutil.process_iter():
        if p.pid in _procs:
            alive.add(p.pid)
        elif _is_ollama(p):
            _procs[p.pid] = p
            alive.add(p.pid)
            try:
                p.cpu_percent(None)  # ilk çağrı referans noktası
            except Exception:
                pass
    for pid in list(_procs):
        if pid not in alive or not _procs[pid].is_running():
            _procs.pop(pid, None)
            _last_io.pop(pid, None)

    total_cpu = 0.0
    total_ws = 0
    total_private = 0
    read_delta = 0
    write_delta = 0
    server_start: float | None = None
    processes = []
    for pid, p in list(_procs.items()):
        try:
            with p.oneshot():
                name = p.name()
                cpu = p.cpu_percent(None)  # tek çekirdeğe göre (%0..%N*100)
                mem = p.memory_info()
                ws = mem.rss
                private = getattr(mem, "private", 0) or 0
                io = p.io_counters()
                created = p.create_time()
                cmd = p.cmdline()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        total_cpu += cpu
        total_ws += ws
        total_private += private
        if pid in _last_io:
            read_delta += max(0, io.read_bytes - _last_io[pid][0])
            write_delta += max(0, io.write_bytes - _last_io[pid][1])
        _last_io[pid] = (io.read_bytes, io.write_bytes)
        if name.lower() == "ollama.exe" and "serve" in cmd:
            server_start = created if server_start is None else min(server_start, created)
        processes.append({
            "pid": pid,
            "name": name,
            "cpu_percent": round(cpu / cpu_count, 1),
            "ram_working_set_gb": round(ws / 1024 ** 3, 2),
        })

    sys_mem = psutil.virtual_memory()
    per_cpu = psutil.cpu_percent(interval=None, percpu=True)
    engine = _gpu_engine_usage(set(_procs))
    static = _gpu_static_info()
    gpu: dict | None = None
    if engine is not None and static is not None and engine[2] is not None:
        gpu = {
            "name": static["name"],
            "util_percent": engine[0],
            "mem_used_mb": float(engine[2]),
            "mem_total_mb": static["mem_total_mb"],
            "util_source": "gpu-engine",
            "ollama_util_percent": engine[1],
        }
    else:
        gpu = _gpu_fallback()
        if gpu is not None:
            gpu["util_source"] = "nvidia-smi"
            gpu["ollama_util_percent"] = None
            if engine is not None:
                gpu["util_percent"], gpu["ollama_util_percent"] = engine[0], engine[1]
                gpu["util_source"] = "gpu-engine"

    disk_total = disk_used = 0
    models_dir = _models_dir()
    try:
        disk_total, disk_used, _ = shutil.disk_usage(models_dir)
    except Exception:
        pass

    return {
        "ok": True,
        "version": 2,
        "timestamp": time.time(),
        # Sistem geneli
        "cpu_count": cpu_count,
        "cpu_percent_total": round(sum(per_cpu) / len(per_cpu), 1) if per_cpu else 0.0,
        "cpu_percent_per_core": [round(x, 1) for x in per_cpu],
        "system_total_ram_gb": round(sys_mem.total / 1024 ** 3, 1),
        "system_ram_used_gb": round((sys_mem.total - sys_mem.available) / 1024 ** 3, 1),
        "system_ram_usage_percent": round(sys_mem.percent, 1),
        # Ollama süreçleri
        "ollama_cpu_percent": round(min(100.0, total_cpu / cpu_count), 1),
        "ram_working_set_bytes": total_ws,
        "ram_private_bytes": total_private,
        "disk_read_mbs": round(read_delta / dt / 1024 ** 2, 1) if dt > 0 else 0.0,
        "disk_write_mbs": round(write_delta / dt / 1024 ** 2, 1) if dt > 0 else 0.0,
        "uptime_seconds": int(time.time() - server_start) if server_start else None,
        "active_processes": len(processes),
        "process_names": sorted({p["name"] for p in processes}),
        "processes": processes,
        # Model sürücüsü ve GPU
        "models_dir": models_dir,
        "disk_total_bytes": disk_total,
        "disk_used_bytes": disk_used,
        "gpu": gpu,
    }


def background_sampler():
    global _latest_stats
    if psutil:
        psutil.cpu_percent(interval=None, percpu=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_file = DATA_DIR / "host_stats.tmp"
    target_file = DATA_DIR / "host_stats.json"
    while True:
        started = time.monotonic()
        try:
            stats = get_stats()
            with _stats_lock:
                _latest_stats = stats
            tmp_file.write_text(json.dumps(stats), encoding="utf-8")
            tmp_file.replace(target_file)
        except Exception:
            pass
        time.sleep(max(0.1, SAMPLE_INTERVAL - (time.monotonic() - started)))


class TelemetryHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/stats", "/api/stats"):
            with _stats_lock:
                stats = dict(_latest_stats) if _latest_stats else {"ok": False, "error": "warming_up"}
            body = json.dumps(stats).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"OK")
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass


def run_server():
    threading.Thread(target=background_sampler, daemon=True).start()
    HTTPServer(("0.0.0.0", PORT), TelemetryHandler).serve_forever()


if __name__ == "__main__":
    run_server()

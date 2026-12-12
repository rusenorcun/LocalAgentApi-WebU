"""Sistem izleci — Ollama süreç ve LLM kaynak kullanım metrikleri.

Veri kaynakları (öncelik sırasıyla):
  1. Ana makine telemetrisi (scripts/host_telemetry.py): Uygulama Docker içinde
     çalışırken Windows'taki Ollama süreçlerini (ollama.exe, llama-server.exe)
     yalnızca bu servis görebilir. data/host_stats.json veya :11435/stats.
  2. Yerel psutil: Uygulama Ollama ile aynı makinede (konteynersiz) çalışıyorsa.
  3. Hiçbiri yoksa süreç metrikleri None döner — tahmini/sabit değer uydurulmaz.

VRAM her zaman Ollama'nın /api/ps'te bildirdiği size_vram'dir; GPU çekirdek
yükü ve toplam GPU belleği nvidia-smi'den (önce ana makine, sonra konteyner).
Tüm ölçümler senkrondur; async uçlarda asyncio.to_thread ile çağrılmalıdır.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import platform as _platform
import shutil
import subprocess
import time
from typing import Any
import urllib.request

from .. import config

try:
    import psutil
except ImportError:
    psutil = None  # type: ignore[assignment]

log = logging.getLogger(__name__)

_GB = 1024 ** 3
_MB = 1024 ** 2
_OLLAMA_KEYS = ("ollama", "llama-server", "llama_server", "llama-quantize")
# Telemetri dosyası bu süreden eskiyse servis durmuş sayılır
_HOST_STALE_S = 6.0

# Yerel psutil ölçümü için süreç önbelleği: pid -> Process, pid -> (read, write)
_local_procs: dict[int, Any] = {}
_local_io: dict[int, tuple[int, int]] = {}
_local_last_sample: float = 0.0

# nvidia-smi önbelleği
_gpu_cache: tuple[float, dict | None] = (0.0, None)

# Model yükleme durumu takibi (admin "belleğe yükle" eylemi)
_loading_model_name: str | None = None
_loading_model_start: float = 0.0


def set_model_loading(name: str | None) -> None:
    """Modelin diskten belleğe çekilme sürecini işaretler."""
    global _loading_model_name, _loading_model_start
    _loading_model_name = name
    _loading_model_start = time.monotonic() if name else 0.0


def is_model_loading() -> tuple[bool, str | None]:
    """Model yükleniyor mu kontrol eder (en fazla 300 saniye)."""
    if _loading_model_name and (time.monotonic() - _loading_model_start < 300.0):
        return True, _loading_model_name
    return False, None


def _get_host_telemetry() -> dict | None:
    """Ana makinedeki telemetri servisinin son örneği (taze değilse None)."""
    try:
        fpath = Path(config.DATA_DIR) / "host_stats.json"
        if fpath.is_file() and time.time() - fpath.stat().st_mtime < _HOST_STALE_S:
            data = json.loads(fpath.read_text(encoding="utf-8"))
            if data.get("ok"):
                return data
    except Exception:
        pass

    host = os.environ.get("HOST_TELEMETRY_URL")
    urls = [host] if host else ["http://host.docker.internal:11435/stats", "http://127.0.0.1:11435/stats"]
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "LocalAgent/1.0"})
            with urllib.request.urlopen(req, timeout=0.3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("ok"):
                    return data
        except Exception:
            continue
    return None


def _local_ollama_metrics() -> dict | None:
    """Ollama aynı makinede çalışıyorsa psutil ile süreç metrikleri; bulunamazsa None."""
    global _local_last_sample
    if psutil is None:
        return None

    alive: set[int] = set()
    for p in psutil.process_iter(["name", "exe"]):
        try:
            name = (p.info.get("name") or "").lower()
            exe = (p.info.get("exe") or "").lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if p.pid in _local_procs or any(k in name or k in exe for k in _OLLAMA_KEYS):
            if p.pid not in _local_procs:
                _local_procs[p.pid] = p
                try:
                    p.cpu_percent(None)
                except Exception:
                    pass
            alive.add(p.pid)
    for pid in list(_local_procs):
        if pid not in alive:
            _local_procs.pop(pid, None)
            _local_io.pop(pid, None)
    if not _local_procs:
        return None

    now = time.monotonic()
    dt = now - _local_last_sample if _local_last_sample else 0.0
    _local_last_sample = now
    cpu_count = psutil.cpu_count() or 1

    cpu = ws = r_delta = w_delta = 0.0
    start: float | None = None
    names: set[str] = set()
    measured = 0
    for pid, p in list(_local_procs.items()):
        try:
            with p.oneshot():
                cpu += p.cpu_percent(None)
                ws += p.memory_info().rss
                created = p.create_time()
                names.add(p.name())
                try:
                    io = p.io_counters()
                    if pid in _local_io:
                        r_delta += max(0, io.read_bytes - _local_io[pid][0])
                        w_delta += max(0, io.write_bytes - _local_io[pid][1])
                    _local_io[pid] = (io.read_bytes, io.write_bytes)
                except (AttributeError, psutil.AccessDenied):
                    pass
            start = created if start is None else min(start, created)
            measured += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    return {
        "ollama_cpu_percent": round(min(100.0, cpu / cpu_count), 1),
        "ram_working_set_bytes": int(ws),
        "ram_private_bytes": None,
        "disk_read_mbs": round(r_delta / dt / _MB, 1) if dt > 0 else 0.0,
        "disk_write_mbs": round(w_delta / dt / _MB, 1) if dt > 0 else 0.0,
        "uptime_seconds": int(time.time() - start) if start else None,
        "active_processes": measured,
        "process_names": sorted(names),
    }


def _local_gpu() -> dict | None:
    """Konteyner/yerel nvidia-smi (1.5 sn önbellekli)."""
    global _gpu_cache
    now = time.monotonic()
    if now - _gpu_cache[0] < 1.5:
        return _gpu_cache[1]
    out = None
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            res = subprocess.run(
                [exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=2,
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [x.strip() for x in res.stdout.strip().splitlines()[0].split(",")]
                out = {
                    "name": parts[0],
                    "util_percent": float(parts[1]),
                    "mem_used_mb": float(parts[2]),
                    "mem_total_mb": float(parts[3]),
                }
        except Exception:
            out = None
    _gpu_cache = (now, out)
    return out


def _local_disk() -> tuple[int, int]:
    """Model klasörünün (yoksa veri klasörünün) bulunduğu sürücü: (toplam, kullanılan)."""
    for d in (os.environ.get("OLLAMA_MODELS"), os.path.expanduser("~/.ollama/models"), str(config.DATA_DIR)):
        if d and os.path.exists(d):
            try:
                total, used, _ = shutil.disk_usage(d)
                return total, used
            except Exception:
                continue
    return 0, 0


def _pct(part: float | None, whole: float | None) -> float | None:
    if part is None or not whole:
        return None
    return round(min(100.0, part / whole * 100.0), 1)


def collect(
    running_models: list[dict] | None = None,
    installed_models: list[dict] | None = None,
    ollama_online: bool = True,
) -> dict:
    """Anlık Ollama odaklı sistem ve süreç metrikleri."""
    running_models = running_models or []
    installed_models = installed_models or []

    host = _get_host_telemetry()
    if host:
        source = "host"
        proc = host
        cpu_count = host.get("cpu_count")
        cores = host.get("cpu_percent_per_core") or []
        system_cpu = host.get("cpu_percent_total")
        mem_total_gb = host.get("system_total_ram_gb")
        sys_used_gb = host.get("system_ram_used_gb")
        sys_used_pct = host.get("system_ram_usage_percent")
        gpu = host.get("gpu") or _local_gpu()
        disk_total_b = host.get("disk_total_bytes") or 0
        disk_host_used_b = host.get("disk_used_bytes") or 0
        # v1 telemetri betiği süreç CPU'su göndermiyordu
        ollama_cpu = host.get("ollama_cpu_percent")
    else:
        proc = _local_ollama_metrics()
        source = "local" if proc else "none"
        proc = proc or {}
        cpu_count = (psutil.cpu_count() if psutil else None) or os.cpu_count()
        cores = [round(x, 1) for x in psutil.cpu_percent(interval=None, percpu=True)] if psutil else []
        system_cpu = round(sum(cores) / len(cores), 1) if cores else None
        mem_total_gb = sys_used_gb = sys_used_pct = None
        if psutil:
            vm = psutil.virtual_memory()
            mem_total_gb = round(vm.total / _GB, 1)
            sys_used_gb = round((vm.total - vm.available) / _GB, 1)
            sys_used_pct = round(vm.percent, 1)
        gpu = _local_gpu()
        disk_total_b, disk_host_used_b = _local_disk()
        ollama_cpu = proc.get("ollama_cpu_percent")

    # RAM: Ollama süreçlerinin çalışma kümesi (Görev Yöneticisi "Bellek")
    ws = proc.get("ram_working_set_bytes")
    mem_used_gb = round(ws / _GB, 2) if ws is not None else None
    private = proc.get("ram_private_bytes")

    # VRAM: Ollama'nın modeller için ayırdığı GPU belleği
    vram_used_b = sum(m.get("size_vram", 0) or 0 for m in running_models)
    vram_total_mb = (gpu or {}).get("mem_total_mb") or getattr(config, "GPU_VRAM_MB", 0) or None
    vram_used_mb = round(vram_used_b / _MB, 1)

    # Disk: yüklü modellerin kapladığı alan / model sürücüsü
    models_b = sum(m.get("size", 0) or 0 for m in installed_models)

    loading, loading_model = is_model_loading()

    running_summary = [
        {
            "name": m.get("name") or m.get("model"),
            "vram_gb": round((m.get("size_vram", 0) or 0) / _GB, 2),
            "ram_gb": round(max(0, (m.get("size", 0) or 0) - (m.get("size_vram", 0) or 0)) / _GB, 2),
            "size_gb": round((m.get("size", 0) or 0) / _GB, 2),
            "expires_at": m.get("expires_at"),
        }
        for m in running_models
        if m.get("name") or m.get("model")
    ]

    return {
        "telemetry_source": source,
        "cpu_usage": ollama_cpu,
        "cpu_count": cpu_count,
        "cpu_cores_usage": cores,
        "system_cpu_usage": system_cpu,
        "memory_usage": _pct(mem_used_gb, mem_total_gb),
        "memory_used_gb": mem_used_gb,
        "memory_total_gb": mem_total_gb,
        "ram_private_gb": round(private / _GB, 2) if private else None,
        "system_ram_used_gb": sys_used_gb,
        "system_ram_usage_percent": sys_used_pct,
        "vram_usage": _pct(vram_used_mb, vram_total_mb),
        "vram_used_gb": round(vram_used_mb / 1024, 2),
        "vram_used_mb": vram_used_mb,
        "vram_total_gb": round(vram_total_mb / 1024, 1) if vram_total_mb else None,
        "vram_total_mb": vram_total_mb,
        # Toplam GPU yükü (ana makinede Görev Yöneticisi ile aynı sayaçlar) ve yalnızca Ollama'nın payı
        "gpu_usage": (gpu or {}).get("util_percent"),
        "ollama_gpu_usage": (gpu or {}).get("ollama_util_percent"),
        "gpu_name": (gpu or {}).get("name"),
        "gpu_memory_used_gb": round(gpu["mem_used_mb"] / 1024, 2) if gpu else None,
        "disk_usage": _pct(models_b, disk_total_b),
        "disk_used_gb": round(models_b / _GB, 1),
        "disk_total_gb": round(disk_total_b / _GB, 1) if disk_total_b else None,
        "disk_free_gb": round((disk_total_b - disk_host_used_b) / _GB, 1) if disk_total_b else None,
        "disk_read_mbs": proc.get("disk_read_mbs"),
        "disk_write_mbs": proc.get("disk_write_mbs"),
        "active_processes": proc.get("active_processes") or 0,
        "process_names": proc.get("process_names") or [],
        "uptime_seconds": proc.get("uptime_seconds"),
        "running_model": running_summary[0]["name"] if running_summary else None,
        "running_models": running_summary,
        "ollama_online": ollama_online,
        "platform": _platform.system() or None,
        "is_loading": loading,
        "loading_model": loading_model,
    }


async def gather() -> dict:
    """Ollama'dan model listelerini alıp collect()'i thread havuzunda çalıştırır."""
    import asyncio

    import httpx

    from .. import chat

    online = True
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            (await client.get(f"{config.OLLAMA_HOST}/api/version")).raise_for_status()
    except Exception:
        online = False

    installed: list[dict] = []
    running: list[dict] = []
    if online:
        installed, running = await asyncio.gather(chat.list_models(), chat.running_models())
    return await asyncio.to_thread(
        collect, running_models=running, installed_models=installed, ollama_online=online
    )

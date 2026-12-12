"""API v2 — Sistem izleci: kaynak kullanımı ve performans metrikleri.

Ayarlar > Sistem sekmesindeki canlı izleç kartının veri kaynağı.
Yönetim eylemi içermediği için (salt-okunur metrikler) giriş yapmış tüm
kullanıcılara açıktır; model yükleme/boşaltma yine admin uçlarındadır.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..auth_v2 import current_user, require_admin
from ..database import User
from ..services import storage_report
from ..services.system_stats import gather
from .models import SystemStats

router = APIRouter(prefix="/api/v2/system", tags=["system"])


@router.get("/stats", response_model=SystemStats)
async def system_stats(user: User = Depends(current_user)):
    """Canlı izleç verisi: CPU / bellek / VRAM / disk I/O / süreç / çalışma süresi + çalışan model."""
    return await gather()


@router.get("/storage")
async def storage(admin: User = Depends(require_admin)):
    """Admin: indirilmis modeller (ComfyUI dosyalari, Ollama, uretilen gorseller) ve boyutlari. Salt-okunur."""
    return await storage_report.gather_storage()


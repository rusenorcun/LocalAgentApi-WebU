#!/usr/bin/env python3
"""Wake-on-LAN aktarici (sunucu, host agi).

Uygulama Docker kopru aginda calisir; oradan gonderilen yayin (broadcast) paketi LAN'a
cikmaz. Bu kucuk servis docker-compose'da `network_mode: host` ile calisir ve uygulamanin
data/wol/uyandir.json dosyasina yazdigi istegi gorunce sihirli paketi LAN'a yayinlar.
Ag portu acmaz; yalniz paylasilan klasoru izler. Yalniz standart kutuphane.

Ortam: WOL_RELAY_DIR (vars. /data/wol), WOL_BROADCAST (virgulle, vars. 255.255.255.255),
WOL_PORT (vars. 9), WOL_MAC (istekte MAC yoksa).
"""
import json
import os
import re
import socket
import sys
import time
from pathlib import Path

DIR = Path(os.getenv("WOL_RELAY_DIR", "/data/wol"))
BROADCAST = [a.strip() for a in os.getenv("WOL_BROADCAST", "255.255.255.255").split(",") if a.strip()]
PORT = int(os.getenv("WOL_PORT", "9"))
DEFAULT_MAC = os.getenv("WOL_MAC", "").strip()
MAX_AGE_S = 120                        # bundan eski istekler (servis kapaliyken yazilmis) yok sayilir
_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}([-:]?[0-9A-Fa-f]{2}){5}$")


def log(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def send(mac: str) -> None:
    raw = bytes.fromhex(re.sub(r"[-:]", "", mac))
    pkt = b"\xff" * 6 + raw * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            for addr in BROADCAST:
                try:
                    s.sendto(pkt, (addr, PORT))
                except OSError as e:
                    log(f"gonderilemedi {addr}:{PORT}: {e}")
            time.sleep(0.2)


def main() -> None:
    req = DIR / "uyandir.json"
    last = 0.0
    log(f"wol-relay basladi: {req} -> {','.join(BROADCAST)}:{PORT}")
    while True:
        try:
            data = json.loads(req.read_text(encoding="utf-8"))
            ts = float(data.get("ts") or 0)
            mac = (data.get("mac") or DEFAULT_MAC).strip()
            if ts > last:
                last = ts
                if time.time() - ts > MAX_AGE_S:
                    pass
                elif not _MAC_RE.match(mac):
                    log(f"gecersiz MAC: {mac!r}")
                else:
                    send(mac)
                    log(f"sihirli paket gonderildi: {mac}")
        except FileNotFoundError:
            pass
        except Exception as e:
            log(f"hata: {e}")
        time.sleep(0.5)


if __name__ == "__main__":
    if len(sys.argv) == 2:                 # elle deneme: python wol_relay.py D8:43:AE:61:05:20
        send(sys.argv[1])
        log(f"sihirli paket gonderildi: {sys.argv[1]}")
    else:
        main()

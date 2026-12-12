"""Canli kontrol (yerel Ollama gerekir): iki farkli buyuk model ayni anda istenir; sirayla calismali.

Kullanim (proje kokunden, gecici DATA_DIR ile calisan sunucuya karsi):
    PYTHONPATH=. DATA_DIR=<gecici> JWT_SECRET=x python scripts/gate_smoke.py seed   -> anahtari DATA_DIR/live_key.txt'ye yazar
    python scripts/gate_smoke.py check http://127.0.0.1:9100 <DATA_DIR>
"""
import asyncio
import json
import os
import secrets
import sys
import time

import httpx


async def seed():
    from server import database
    from server.auth_v2 import hash_password
    from server.database import ApiKey, User
    from server.routers.api_keys import _hash_key

    raw = "loc_" + secrets.token_urlsafe(24)
    async with database.async_session_maker() as s:
        u = User(username="kuyruk_test", pass_hash=hash_password("Passw0rd!x"), role="user")
        s.add(u)
        await s.flush()
        s.add(ApiKey(user_id=u.id, name="kuyruk", key_hash=_hash_key(raw), scopes=""))
        await s.commit()
    open(os.path.join(os.environ["DATA_DIR"], "live_key.txt"), "w").write(raw)
    print("seeded")


async def check(base, data_dir):
    key = open(os.path.join(data_dir, "live_key.txt")).read().strip()
    h = {"Authorization": f"Bearer {key}"}
    t0 = time.monotonic()
    marks = {}

    async def ask(name, model):
        async with httpx.AsyncClient(timeout=900) as c:
            marks[name] = {"sent": round(time.monotonic() - t0, 1)}
            r = await c.post(f"{base}/api/v2/openai/v1/chat/completions", headers=h, json={
                "model": model, "max_tokens": 8, "stream": False,
                "messages": [{"role": "user", "content": "Sadece 'tamam' yaz."}]})
            marks[name].update(done=round(time.monotonic() - t0, 1), status=r.status_code)

    timeline = []

    async def watch():
        seen = timeline
        async with httpx.AsyncClient(timeout=10) as c:
            while True:
                g = (await c.get(f"{base}/api/v2/health")).json()["model_gate"]
                snap = ([a["model"] for a in g["active"]], [w["model"] for w in g["waiting"]])
                if not seen or seen[-1][1] != snap:
                    seen.append((round(time.monotonic() - t0, 1), snap))
                await asyncio.sleep(0.25)
        return seen

    wt = asyncio.create_task(watch())
    a = asyncio.create_task(ask("A gpt-oss:20b", "gpt-oss:20b"))
    await asyncio.sleep(0.5)
    b = asyncio.create_task(ask("B gemma4:26b", "gemma4:26b"))
    await asyncio.gather(a, b)
    wt.cancel()
    print(json.dumps(marks, indent=1, ensure_ascii=False))
    print("Kapi zaman cizelgesi (sn, (aktif, bekleyen)):")
    for t, (act, wait) in timeline:
        print(f"  {t:6.1f}  aktif={act}  bekleyen={wait}")
    print("A bitti, B'den ONCE mi?  ", marks["A gpt-oss:20b"]["done"] <= marks["B gemma4:26b"]["done"])
    ps = httpx.get("http://127.0.0.1:11434/api/ps", timeout=10).json().get("models", [])
    print("Ollama'da yuklu simdi:", [m["name"] for m in ps])


if __name__ == "__main__":
    if sys.argv[1] == "seed":
        asyncio.run(seed())
    else:
        asyncio.run(check(sys.argv[2], sys.argv[3]))

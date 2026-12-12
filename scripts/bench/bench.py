"""Ayni promptlari Ollama'ya ya da llama-server'a gonderip hizlari olcer.

Kullanim:
  python scripts/bench/bench.py llama  prompt1.txt prompt2.txt
  python scripts/bench/bench.py ollama prompt1.txt prompt2.txt [--model qwen4] [--ctx 32768]

Her prompt dosyasi tek bir kullanici mesajidir. Sonuc: prompt isleme ve uretim hizlari (tok/s).
llama modunda sunucu acilis suresi (ilk yukleme) ayrica olculur: sunucu hazir olana kadar bekler.
"""
import argparse
import json
import time
import urllib.error
import urllib.request


def post(url, body, timeout=3600):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def wait_llama(base):
    t0 = time.time()
    while True:
        try:
            with urllib.request.urlopen(base + "/health", timeout=5) as r:
                if r.status == 200:
                    return time.time() - t0
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(0.5)


def run_llama(base, prompt, max_tokens):
    t0 = time.time()
    d = post(base + "/v1/chat/completions", {
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens, "stream": False,
    })
    t = d["timings"]
    return dict(wall=time.time() - t0, p_n=t["prompt_n"], p_tps=t["prompt_per_second"],
                g_n=t["predicted_n"], g_tps=t["predicted_per_second"])


def run_ollama(base, prompt, model, ctx, max_tokens):
    t0 = time.time()
    d = post(base + "/api/chat", {
        "model": model, "stream": False,
        "messages": [{"role": "user", "content": prompt}],
        "options": {"num_ctx": ctx, "num_predict": max_tokens},
    })
    pd = d.get("prompt_eval_duration") or 1
    ed = d.get("eval_duration") or 1
    return dict(wall=time.time() - t0, load=d.get("load_duration", 0) / 1e9,
                p_n=d.get("prompt_eval_count", 0), p_tps=d.get("prompt_eval_count", 0) / (pd / 1e9),
                g_n=d.get("eval_count", 0), g_tps=d.get("eval_count", 0) / (ed / 1e9))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("backend", choices=["llama", "ollama"])
    ap.add_argument("prompts", nargs="+")
    ap.add_argument("--model", default="qwen4")
    ap.add_argument("--ctx", type=int, default=32768)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--url")
    a = ap.parse_args()
    base = a.url or ("http://127.0.0.1:8091" if a.backend == "llama" else "http://127.0.0.1:11434")

    if a.backend == "llama":
        print("Sunucu bekleniyor...")
        print(f"Sunucu hazir ({wait_llama(base):.1f} sn bekledi)\n")

    print(f"{'prompt':<28}{'sure(sn)':>9}{'yukleme':>9}{'p_tok':>8}{'p_tok/s':>9}{'g_tok':>7}{'g_tok/s':>9}")
    for path in a.prompts:
        prompt = open(path, encoding="utf-8").read()
        r = run_llama(base, prompt, a.max_tokens) if a.backend == "llama" else \
            run_ollama(base, prompt, a.model, a.ctx, a.max_tokens)
        load = f"{r['load']:.1f}" if "load" in r else "-"
        print(f"{path[-28:]:<28}{r['wall']:>9.1f}{load:>9}{r['p_n']:>8}{r['p_tps']:>9.1f}{r['g_n']:>7}{r['g_tps']:>9.1f}")


if __name__ == "__main__":
    main()

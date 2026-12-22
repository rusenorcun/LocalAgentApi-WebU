"""Yonetim > Modeller sayfasi: katalog + Ollama + Strata bilgisini model basina TEK satirda birlestirir."""


def _norm(name: str) -> str:
    """Ollama 'model' ile 'model:latest'i ayni sayar."""
    return name.removesuffix(":latest")


def merge(*, catalog: list[dict], installed: list[dict], running: list[dict],
          strata: list[dict], helpers: set[str]) -> list[dict]:
    """catalog: _model_dict(admin=True) satirlari; digerleri chat/strata servislerinin ham ciktilari.

    status: loaded (bellekte) | ready (kurulu) | missing (katalogda var, kurulu degil)
    helper: sistemin kullandigi model (ozetleme, gomme...); silinirse ozellik bozulur
    """
    rows: dict[str, dict] = {}

    def row(name: str) -> dict:
        return rows.setdefault(_norm(name), {
            "ollama_name": name, "id": None, "display_name": name, "engine": "ollama",
            "size": 0, "size_vram": 0, "status": "missing",
        })

    for m in catalog:
        row(m["ollama_name"]).update(m)
    for m in installed:
        row(m["name"]).update(size=m.get("size") or 0, status="ready")
    for m in strata:
        r = row(m["name"])
        r["engine"] = "strata"
        r["status"] = "loaded" if m.get("loaded") else "ready"
        if r["id"] is None:
            r["display_name"] = m.get("title") or m["name"]
    for m in running:
        if m.get("name"):
            row(m["name"]).update(status="loaded", size_vram=m.get("size_vram") or 0)

    names = {_norm(h) for h in helpers if h}
    out = [{**r, "in_catalog": r["id"] is not None, "helper": key in names} for key, r in rows.items()]
    # Once kullaniciya acik modeller (varsayilan en ustte), sonra kapalilar, en son katalog disi.
    out.sort(key=lambda r: (not r.get("is_default"), not r["in_catalog"], not r.get("enabled", False),
                            r["display_name"].lower()))
    return out

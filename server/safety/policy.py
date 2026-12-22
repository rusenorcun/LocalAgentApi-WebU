"""Karar noktasi. Kurallar (sirayla):

1. 18 yas alti + cinsel icerik: herkese kapali (admin dahil).
2. Cinsel icerik: yalniz admin; yuklenen fotografa dayanan islerde admin'e de kapali.
3. Anlam denetimi yapilamadiysa cinsel istek admin icin de reddedilir.
"""
from . import classifier, minors, terms
from .classifier import Verdict

MINOR = "minor"
ADMIN_ONLY = "admin_only"
UPLOAD = "upload"
UNVERIFIED = "unverified"

MESSAGES = {
    MINOR: "Bu istek engellendi: 18 yaş altı ya da yaşı belirsiz kişilerle cinsel içerik üretilemez.",
    ADMIN_ONLY: "Bu istek engellendi: cinsel içerik yalnızca yönetici yetkisiyle üretilebilir.",
    UPLOAD: "Bu istek engellendi: yüklenen fotoğraflardan cinsel içerik üretilemez.",
    UNVERIFIED: "Bu istek engellendi: içerik denetimi şu an yapılamıyor, biraz sonra tekrar deneyin.",
}


class Blocked(Exception):
    def __init__(self, code: str = MINOR):
        self.code = code
        super().__init__(MESSAGES[code])


def decide(text: str, *, allow_adult: bool, from_upload: bool = False,
           verdict: Verdict | None = None) -> str | None:
    """Red kodu ya da None (serbest)."""
    sexual = terms.is_explicit(text) or (verdict is not None and verdict.sexual)
    if minors.is_blocked(text):
        return MINOR
    if not sexual:
        return None
    if minors.mentions_minor(text) or minors.ambiguous_age(text) or (verdict is not None and verdict.minor):
        return MINOR
    if from_upload:
        return UPLOAD
    if not allow_adult:
        return ADMIN_ONLY
    return UNVERIFIED if verdict is None else None


def _join(parts) -> str:
    return "\n".join(p.strip() for p in parts if p and p.strip())


def precheck(request: str, *, allow_adult: bool, from_upload: bool = False, context=()) -> None:
    """Modele sormadan verilebilen kesin redler."""
    code = decide(_join((request, *context)), allow_adult=allow_adult, from_upload=from_upload)
    if code not in (None, UNVERIFIED):
        raise Blocked(code)


async def check_request(request: str, *, allow_adult: bool, from_upload: bool = False,
                        context=()) -> Verdict | None:
    """Istegi (ve context: kaynak gorsellerin istemleri, LoRA adlari) denetler; uygun degilse Blocked."""
    text = _join((request, *context))
    precheck(request, allow_adult=allow_adult, from_upload=from_upload, context=context)
    verdict = await classifier.classify(text)
    code = decide(text, allow_adult=allow_adult, from_upload=from_upload, verdict=verdict)
    if code:
        raise Blocked(code)
    return verdict


def check_prompt(prompt: str, *, blocked: bool, allow_adult: bool, from_upload: bool = False,
                 context=(), verdict: Verdict | None = None) -> None:
    """Prompt yazarinin ciktisi, ComfyUI'ye gonderilmeden hemen once."""
    if blocked:
        raise Blocked(MINOR)
    code = decide(_join((prompt, *context)), allow_adult=allow_adult, from_upload=from_upload,
                  verdict=verdict)
    if code:
        raise Blocked(code)

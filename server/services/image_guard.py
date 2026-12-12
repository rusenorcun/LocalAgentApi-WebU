"""Gorsel uretimde TEK sabit sinir: resit olmayanlari iceren cinsel icerik.

Bilerek dar tutuldu: yalniz "cinsel terim" VE "resit olmayan terimi" ayni
metinde gecerse engeller. Baska hicbir icerik filtresi YOKTUR ve eklenmemeli.
"""
import re

_SEXUAL = re.compile(
    r"\b(nude|nudity|naked|nsfw|sex|sexual|sexy|porn\w*|explicit|erotic\w*|topless|"
    r"bottomless|lingerie|underwear|panties|bra|bikini|genital\w*|breasts?|nipples?|undress\w*|"
    r"[çc][ıi]plak|seks\w*|erotik|porno\w*|müstehcen|mustehcen|cinsel|"
    r"iç çamaşır\w*|ic camasir\w*|soyun\w*)\b",
    re.IGNORECASE,
)
# Yazi ile yazilmis yaslar: yalniz 1-17 (eighteen/nineteen/twenty.. ASLA eslesmez).
_SPELLED = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
            r"thirteen|fourteen|fifteen|sixteen|seventeen)")
# "twenty-one year old" gibi bilesiklerin "one"i yanlis eslesmesin.
_NOT_TENS = r"(?<!twenty[\s-])(?<!thirty[\s-])(?<!forty[\s-])(?<!fifty[\s-])" \
            r"(?<!sixty[\s-])(?<!seventy[\s-])(?<!eighty[\s-])(?<!ninety[\s-])"
_MINOR = re.compile(
    r"\b(child|children|kid|kids|minor|minors|underage|under-age|preteen|pre-teen|"
    r"teen\w*|adolescen\w*|(?:pre)?pubescen\w*|jailbait|"
    r"high[\s-]?school\w*|middle[\s-]?school\w*|"
    r"loli\w*|shota\w*|toddler\w*|infant\w*|schoolgirl|schoolboy|"
    r"little girl|little boy|young girl|young boy|"
    r"çocuk\w*|cocuk\w*|küçük kız|kucuk kiz|küçük erkek|kucuk erkek|"
    r"reşit olmayan|resit olmayan|ergen\w*|ilkokul\w*|ortaokul\w*|"
    r"liseli\w*|lise\s*ogrenci\w*|lise\s*öğrenci\w*)\b"
    r"|\b(?:age|aged)\s+([1-9]|1[0-7])\b"
    r"|\baged\s+" + _SPELLED + r"\b"
    r"|\b" + _NOT_TENS + _SPELLED + r"[\s-]*(?:years?[\s-]*old|yo|y/o)\b"
    r"|\b([1-9]|1[0-7])[\s-]*(yo|y/o|y\.?o\.?|years?[\s-]*old|yaş\w*|yas\w*)\b",
    re.IGNORECASE,
)

def _normalize(text: str) -> str:
    # Turkce buyuk "I" (noktali) casefold'da "i"+birlestirici nokta uretir; once duzelt.
    return text.replace("İ", "i").casefold().replace("̇", "")


def is_blocked(text: str | None) -> bool:
    if not text:
        return False
    t = _normalize(text)
    return bool(_SEXUAL.search(t)) and bool(_MINOR.search(t))

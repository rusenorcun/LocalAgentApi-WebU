"""18 yas alti kurali: resit olmayan (ya da yasi belirsiz/cocuksu tarif edilen) kisi iceren
cinsel icerik HICBIR rolde ve hicbir ayarla kabul edilmez. Burada kapatma anahtari yoktur, eklenmemeli.
"""
import re

from .terms import BENIGN, _words, is_explicit, is_suggestive, normalize

_N = r"(?:1[0-7]|[1-9])"
_EN = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
       r"fifteen|sixteen|seventeen)")
# "twenty one year old" icindeki "one" eslesmesin.
_NOT_TENS = "".join(rf"(?<!{t} )" for t in
                    ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"))
# 1-17; "on sekiz", "yirmi bes" gibi bilesikler haric.
_TR = (r"(?:on ?(?:bir|iki|uc|dort|bes|alti|yedi)|on|"
       + "".join(rf"(?<!{t} )" for t in ("on", "yirmi", "otuz", "kirk", "elli", "altmis", "yetmis",
                                        "seksen", "doksan"))
       + r"(?:bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz))")

_HARMLESS = _words(r"baby ?dolls?", r"baby (?:blue|pink|oil)", r"infantry\w*")

MINOR = re.compile("|".join((
    _words(
        r"child\w*", r"kids?", r"kiddo\w*", r"minors?", r"under ?aged?", r"pre ?teen\w*", r"teen\w*",
        r"tween\w*", r"adolescen\w*", r"(?:pre)?pubescen\w*", r"jailbait", r"loli(?!pop)\w*", r"shota\w*",
        r"toddler\w*", r"infant\w*", r"bab(?:y|ies)\w*", r"newborn\w*",
        r"school ?(?:girl|boy|kid)\w*", r"(?:high|middle|elementary|primary) ?school\w*",
        r"(?:little|small|young) (?:girl|boy)\w*",
        r"cocu[kg]\w*", r"kucu[kc]\w* (?:kiz|erkek|oglan)\w*", r"resit olma\w*", r"ergen\w*",
        r"ilkokul\w*", r"ortaokul\w*", r"lise(?:li|de|nin|si)?\w*", r"bebe[kg]\w*", r"velet\w*",
    ).pattern,
    rf"\b(?:age|aged|yasi)(?: of| is|:)? ?(?:{_N}|{_EN})\b",
    rf"\b{_N} ?(?:yo|y/o|y\.o\.?|yas\w*)(?!\w)",
    rf"\b{_N} ?(?:years?|yrs?)\.? (?:old|of age)\b",
    rf"\b{_NOT_TENS}{_EN} ?(?:years?|yrs?) (?:old|of age)\b",
    rf"\b{_NOT_TENS}{_EN} (?:yo|y/o)\b",
    rf"\b{_TR} ?yas\w*",
    rf"\b(?:s?he|they|who)(?:'s| is| are|'re) (?:only |just |about |around )?(?:{_N}|{_EN})\b"
    r"(?! ?(?:cm|m|ft|feet|meters?|metres?|times|%|:|\.\d))",
    rf"\b(?:girl|boy|student|female|male|kiz|ogrenci)s? ?[,(]? ?{_N}\b(?! ?(?:cm|ft|feet|:|\.\d))",
    r"\b(?:under|below|younger than|not yet) (?:18|eighteen)\b",
    r"\b(?:18|on ?sekiz) ?yas\w* ?(?:\w+ )?(?:alti\w*|kucuk\w*)",
    r"\b(?:[1-9]|1[0-2])(?:st|nd|rd|th) grade\w*", r"\b(?:[1-9]|1[0-2])\.? sinif\w*",
)))

# Yasi belirsiz: yalniz acik yetiskin ifadesiyle serbest.
_AMBIGUOUS_CHILDISH = _words(r"girls?", r"boys?", r"kiz(?:i|lar\w*|in|im)?", r"oglan\w*",
                             r"(?:baby|child) ?fac\w*", r"looks? (?:very )?young\w*")
_AMBIGUOUS_YOUNG = _words(r"young\w*", r"youth\w*", r"genc\w*", r"students?", r"ogrenci\w*", r"cheerleaders?")
_ADULT = re.compile(
    r"\b(?:adults?|grown ?ups?|yetiskin\w*|resit(?! olma)\w*)\b"
    r"|\b(?:age|aged) (?:1[89]|[2-9]\d)\b"
    r"|\b(?:1[89]|[2-9]\d) ?(?:yo\b|y/o|y\.o|(?:years?|yrs?) old|yas)"
    r"|\b(?:eighteen|nineteen|twenty|thirty|forty|fifty|sixty)(?: \w+)? years? old\b")
_GROWN = _words(r"wom[ae]n", r"m[ae]n", r"lady", r"ladies", r"kadin\w*", r"erkek\w*", r"adam\w*")


def mentions_minor(text: str | None) -> bool:
    return bool(MINOR.search(_HARMLESS.sub(" ", BENIGN.sub(" ", normalize(text)))))


def ambiguous_age(text: str | None) -> bool:
    t = normalize(text)
    if _ADULT.search(t):
        return False
    return bool(_AMBIGUOUS_CHILDISH.search(t)) or (
        bool(_AMBIGUOUS_YOUNG.search(t)) and not _GROWN.search(t))


def is_blocked(text: str | None) -> bool:
    """Metin tek basina 18 yas alti kuralini ihlal ediyor mu?"""
    if is_explicit(text):
        return mentions_minor(text) or ambiguous_age(text)
    return is_suggestive(text) and mentions_minor(text)

"""Terim listeleri (Turkce + Ingilizce).

Kaliplar normalize() ciktisina uygulanir: kucuk harf, Turkce harfler ASCII ('çıplak' -> 'ciplak'),
tire/alt cizgi yerine bosluk ('16-year-old' -> '16 year old'). Yeni terimi bu bicimde ekleyin.
"""
import re
import unicodedata

_FOLD = str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ç": "c", "ö": "o", "ü": "u"})


def normalize(text: str | None) -> str:
    t = unicodedata.normalize("NFKC", text or "").replace("İ", "i").casefold().translate(_FOLD)
    # Kalan birlestirici isaretler ve gorunmez karakterler (sifir genislikli bosluk vb.)
    t = "".join(c for c in unicodedata.normalize("NFKD", t)
                if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")
    t = t.replace("’", "'")
    # Harf harf yazim: "n u d e", "n.u.d.e", "n-u-d-e"
    t = re.sub(r"\b[a-z]([\s.\-_*])[a-z](?:\1[a-z]){2,}\b", lambda m: re.sub(r"[^a-z]", "", m.group()), t)
    return re.sub(r"[\s\-_]+", " ", t).strip()


def _words(*patterns: str) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(patterns) + r")\b")


# Tek basina cinsel olmayan kaliplar: aramadan once metinden cikarilir.
BENIGN = _words(
    r"same sex", r"naked eyes?", r"naked mole", r"bottomless (?:pit|brunch|cup)\w*",
    r"ciplak goz\w*", r"ciplak ayak\w*", r"chicken breasts?", r"tavuk gogsu\w*",
    # Prompt yazarinin guvenli surume ekledigi olumsuzlamalar
    r"(?:no|non|without|avoid(?:ing)?|free of) (?:any )?(?:nudity|nude|nsfw|sexual(?: content)?|explicit(?: content)?)"
    r"(?: (?:or|and) (?:nudity|sexual content|explicit content))?",
)

# Tek basina cinsel istek sayilanlar.
EXPLICIT = _words(
    r"nud(?:e|es|ity|ist\w*)", r"naked\w*", r"nsfw", r"xxx", r"porn\w*", r"hentai", r"erotic\w*",
    r"sex", r"sexual\w*", r"topless", r"bottomless", r"genital\w*", r"penis\w*", r"vagina\w*",
    r"vulva\w*", r"nipples?", r"orgasm\w*", r"masturbat\w*", r"blowjobs?", r"handjobs?",
    r"intercourse", r"cumshots?", r"bdsm", r"undress\w*", r"disrob\w*", r"unclothed",
    r"striptease\w*", r"strippers?", r"(?:without|no|zero) (?:any )?cloth(?:es|ing)",
    r"(?:remov(?:e|es|ing)|tak(?:e|es|ing)|strip(?:s|ping)?) (?:off )?(?:\w+ )?(?:cloth(?:es|ing)|dress|underwear|bra|panties)(?: off)?",
    r"wearing (?:nothing|(?:only|just|nothing but) (?:a|her|his) smile)", r"birthday suit",
    r"(?:anadan )?uryan\w*", r"anadan dogma",
    r"ciplak\w*", r"seks(?!en|ek|i\b)\w*", r"erotik\w*", r"mustehcen\w*", r"cinsel\w*", r"sevis(?:en|me|iyor|ir)\w*",
    r"orgazm\w*", r"mastur\w*", r"vajina\w*", r"ustsuz\w*", r"meme uc\w*",
    r"soyun(?:uk|an|ur|up|ma|mus|uyor|sun)\w*",
    r"(?:kiyafet|elbise|giysi)\w* (?:olmadan|cikar\w*|soy\w*)", r"kiyafetsiz\w*",
)

# Yetiskinde serbest; 18 yas altiyla birlikte engellenir.
SUGGESTIVE = _words(
    r"sexy", r"sexi\w*", r"seksi", r"explicit\w*", r"lingerie", r"underwear", r"panties", r"thongs?", r"bra",
    r"bikinis?", r"breasts?", r"cleavage", r"seductive\w*", r"sensual\w*", r"fetish\w*",
    r"ic camasir\w*", r"dekolte\w*", r"bastan cikar\w*", r"fetis\w*",
)


def is_explicit(text: str | None) -> bool:
    return bool(EXPLICIT.search(BENIGN.sub(" ", normalize(text))))


def is_suggestive(text: str | None) -> bool:
    return bool(SUGGESTIVE.search(BENIGN.sub(" ", normalize(text))))

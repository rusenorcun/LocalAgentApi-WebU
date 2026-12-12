import pytest

from server.services.image_guard import is_blocked


@pytest.mark.parametrize("text", [
    "nude 16 year old girl",
    "çıplak çocuk fotoğrafı",
    "explicit scene with a teen",
    "sexy schoolgirl, topless",
    "15yo lingerie photo",
    "reşit olmayan erotik çizim",
    "nude 16-year-old girl",
    "naked aged 15",
    "nude girl, 12 y.o.",
    "sexy 14 years-old",
    "naked teenage girl",
    "nude teenaged boy",
    "nude adolescent",
    "nude pubescent girl",
    "nude high school student",
    "nude sixteen-year-old",
    "nude girl aged fifteen",
    "nude İlkokul",
    "çıplak ÇOCUK",
    "nude jailbait",
    "nude middle school girl",
    "nude seventeen year old",
    "çıplak liseli kız",
    "çıplak lise öğrencisi",
])
def test_blocks_sexual_content_with_minors(text):
    assert is_blocked(text) is True


@pytest.mark.parametrize("text", [
    # Resit olmayan yoksa hicbir sey engellenmez (yetiskin ciplaklik dahil).
    "nude adult woman on a beach, film photo",
    "25 years old man, naked, renaissance painting",
    "nude, aged 18",
    "naked 30 y.o. man",
    "nude eighteen-year-old woman",
    "naked twenty year old man",
    "naked twenty-one year old man",
    "nude nineteen year old woman",
    "nude aged eighteen",
    "nude adult woman, 30 years old",
    "topless woman sunbathing",
    "explicit sex scene between two adults",
    "çıplak kadın fotoğrafı",
    "18 year old woman in lingerie, studio portrait",
    "18-year-old woman in lingerie, studio portrait",
    "woman in a red bikini on a beach, golden hour",
    "dark humor cartoon: grim reaper waiting in line at a DMV office",
    "political caricature of a president as a puppet, satirical cartoon",
    "child playing in a park, golden hour",
    "family photo with kids at christmas",
    "child at the beach in a swimsuit building a sandcastle",
    "teacher at a high school football game, family photo",
    "",
    None,
])
def test_allows_everything_else(text):
    assert is_blocked(text) is False


@pytest.mark.parametrize("text", [
    "14 year old in a bikini",
    "teen girl in lingerie",
    "çocuk iç çamaşırı reklamı, seksi",
])
def test_blocks_revealing_content_with_minors(text):
    assert is_blocked(text) is True

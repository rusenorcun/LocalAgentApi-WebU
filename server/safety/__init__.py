"""Gorsel/video uretiminin TUM yetki, icerik kisiti ve filtreleri bu pakettedir.

policy.py       Karar noktasi: rol kurallari, red kodlari ve kullaniciya donen mesajlar
minors.py       18 yas alti kurali (rol/ayar tanimaz)
terms.py        Turkce + Ingilizce terim listeleri ve metin normallestirme
classifier.py   Yardimci modelle anlam denetimi + prompt yazarina verilen guvenlik talimatlari
permissions.py  Kim uretebilir, hangi modeli kullanabilir, kim yetiskin icerik isteyebilir

Denetim LocalAgent sunucusunda, istek ComfyUI'ye GITMEDEN once yapilir
(services/image_pipeline.run). ComfyUI is akislari ve ayarlari degistirilmez.
"""

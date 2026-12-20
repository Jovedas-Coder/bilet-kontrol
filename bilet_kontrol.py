#!/usr/bin/env python3
"""
Perma (Bubilet) bilet kontrolü.

Sayfaya gömülü JSON verisindeki "sessions" listesinden her etkinliğin
isSoldOut alanını okur. Sadece YENİ bilet düştüğünde (tükenmişti -> satışta)
uyarı verir; aynı bilet için tekrar tekrar uyarı üretmez.

Çıkış kodları:
  0 -> yeni bilet yok (ya da sayfa alınamadı) => normal
  1 -> yeni bir etkinlikte bilet satışa açıldı => iş "başarısız" olur,
       GitHub sana e-posta atar
"""

import json
import os
import sys
import urllib.error
import urllib.request

SAYFA_URL = os.environ.get("SAYFA_URL", "").strip()
NTFY_KONU = os.environ.get("NTFY_KONU", "").strip()          # isteğe bağlı
DURUM_DOSYA = os.environ.get("DURUM_DOSYA", "durum.json").strip()
SITE = "https://www.bubilet.com.tr"

# Bubilet düz istekleri 403 ile engelliyor; tarayıcı gibi görünmek gerekiyor.
BASLIKLAR = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
    "Accept-Encoding": "identity",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Connection": "keep-alive",
}


def sayfayi_al(url):
    istek = urllib.request.Request(url, headers=BASLIKLAR)
    with urllib.request.urlopen(istek, timeout=30) as yanit:
        return yanit.read().decode("utf-8", errors="ignore")


def etkinlikleri_bul(html):
    """Sayfaya gömülü Next.js verisinden 'sessions' listesini çıkarır."""
    im = html.find('\\"sessions\\":[')
    if im == -1:
        im = html.find('"sessions":[')
    if im == -1:
        return []

    bas = html.find("[", im)
    derinlik = 0
    son = -1
    for i in range(bas, len(html)):
        if html[i] == "[":
            derinlik += 1
        elif html[i] == "]":
            derinlik -= 1
            if derinlik == 0:
                son = i
                break
    if son == -1:
        return []

    ham = html[bas:son + 1].replace('\\"', '"').replace("\\\\", "\\")
    try:
        return json.loads(ham)
    except json.JSONDecodeError:
        return []


def durumu_oku():
    """Önceki çalıştırmada satışta olan etkinliklerin kimliklerini okur."""
    try:
        with open(DURUM_DOSYA, encoding="utf-8") as dosya:
            return set(json.load(dosya).get("satista", []))
    except (OSError, json.JSONDecodeError):
        return None


def durumu_yaz(satista):
    with open(DURUM_DOSYA, "w", encoding="utf-8") as dosya:
        json.dump({"satista": sorted(satista)}, dosya, ensure_ascii=False, indent=2)


def etkinlik_metni(e):
    tarih = e.get("formattedDate") or {}
    fiyat = e.get("discountedPrice") or e.get("price")
    satir = "{} - {} - {} {}".format(
        e.get("cityName", "?"), e.get("venueName", "?"),
        tarih.get("fullDate", "?"), tarih.get("time", ""),
    ).strip()
    satir += " - {} TL".format(fiyat) if fiyat else " - ÜCRETSİZ"
    if e.get("slug"):
        satir += "  ({}{})".format(SITE, e["slug"])
    return satir


def ntfy(baslik, mesaj):
    if not NTFY_KONU:
        return
    istek = urllib.request.Request(
        "https://ntfy.sh/" + NTFY_KONU,
        data=mesaj.encode("utf-8"),
        headers={"Title": baslik, "Priority": "urgent", "Click": SAYFA_URL},
        method="POST",
    )
    try:
        urllib.request.urlopen(istek, timeout=30).read()
    except Exception as hata:
        print("ntfy gönderilemedi:", hata)


def main():
    if not SAYFA_URL:
        print("SAYFA_URL ayarlanmamış.")
        sys.exit(0)

    try:
        html = sayfayi_al(SAYFA_URL)
    except (urllib.error.URLError, TimeoutError, OSError) as hata:
        print("Sayfa alınamadı:", hata)
        sys.exit(0)

    etkinlikler = etkinlikleri_bul(html)
    if not etkinlikler:
        print("Etkinlik listesi bulunamadı (sayfa yapısı değişmiş olabilir).")
        sys.exit(0)

    satista = {e["sessionId"]: e for e in etkinlikler if not e.get("isSoldOut")}
    print("{} etkinlik bulundu, {} tanesi şu an satışta.".format(
        len(etkinlikler), len(satista)))
    for e in satista.values():
        print("  SATIŞTA:", etkinlik_metni(e))

    onceki = durumu_oku()
    durumu_yaz(list(satista))

    if onceki is None:
        print("İlk çalıştırma: durum kaydedildi, uyarı verilmedi.")
        sys.exit(0)

    yeni = [sid for sid in satista if sid not in onceki]
    if not yeni:
        print("Yeni açılan bilet yok.")
        sys.exit(0)

    print()
    print("YENİ BİLET DÜŞTÜ!")
    satirlar = []
    for sid in yeni:
        satir = etkinlik_metni(satista[sid])
        print("  " + satir)
        satirlar.append(satir)

    ntfy("PERMA: YENİ BİLET DÜŞTÜ!", "\n".join(satirlar))
    sys.exit(1)


if __name__ == "__main__":
    main()

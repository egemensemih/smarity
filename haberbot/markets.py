"""Ana sayfadaki piyasa şeridi: dolar, euro, sterlin, gram altın, BIST 100, bitcoin.

Bot her turda (en fazla ~10 dakikada bir) değerleri çeker ve state'e yazar; site bu değerlerle üretilir, böylece sayfa
açılır açılmaz gerçek rakamlar görünür (tarayıcı veri kaynağına ulaşamasa bile). Tarayıcıdaki betik dakikada bir
günceller. Değer yoksa ya da çok eskiyse şerit hiç gösterilmez; "00,00" gibi yer tutucu hiçbir zaman görünmez.
"""
from __future__ import annotations

import requests

from .util import hours_since, iso, log, now_utc

FX_URL = "https://finans.truncgil.com/v4/today.json"
BTC_URLS = ("https://data-api.binance.vision/api/v3/ticker/24hr?symbol=BTCUSDT",
            "https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT")
# (anahtar, ad, simge, ondalık, ön ek)
ITEMS = (("USD", "Dolar", "$", 2, ""), ("EUR", "Euro", "€", 2, ""), ("GBP", "Sterlin", "£", 2, ""),
         ("GRA", "Gram altın", "Au", 0, ""), ("XU100", "BIST 100", "B", 0, ""), ("BTC", "Bitcoin", "₿", 0, "$"))
MAX_AGE_HOURS = 12        # sitede gösterilecek en eski değer (tarayıcı güncelleyemezse 3 saatten eskisi gizlenir)


def num(x) -> float:
    """"50,81" / "6.542,72" / "84812.33" / 50.8 → float (çözülemezse nan)."""
    if isinstance(x, (int, float)):
        return float(x)
    s = "".join(ch for ch in str(x or "") if ch.isdigit() or ch in ",.-")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return float("nan")


def tr_number(v: float, dec: int) -> str:
    """Türkçe sayı biçimi: 50,81 · 5.933 · 58.170"""
    s = f"{v:,.{dec}f}"
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _ok(v: float) -> bool:
    return v == v and v > 0      # nan ve 0 değil


def fetch(timeout: float = 8.0) -> dict:
    """{anahtar: {"v": değer, "ch": yüzde değişim}}; ulaşılamayan kalem yer almaz."""
    out: dict = {}
    try:
        r = requests.get(FX_URL, timeout=timeout, headers={"User-Agent": "Mozilla/5.0 (smarity.com.tr)"})
        r.raise_for_status()
        j = r.json()
        for k in ("USD", "EUR", "GBP", "GRA", "XU100"):
            o = j.get(k) or {}
            v = num(o.get("Selling"))
            if not _ok(v):
                v = num(o.get("Buying"))
            if _ok(v):
                ch = num(o.get("Change"))
                out[k] = {"v": v, "ch": ch if ch == ch else None}
    except Exception as e:  # noqa: BLE001
        log.info("Piyasa verisi (döviz/altın/borsa) alınamadı: %s", str(e)[:120])
    for url in BTC_URLS:
        try:
            r = requests.get(url, timeout=timeout)
            r.raise_for_status()
            j = r.json()
            v = num(j.get("lastPrice"))
            if _ok(v):
                ch = num(j.get("priceChangePercent"))
                out["BTC"] = {"v": v, "ch": ch if ch == ch else None}
                break
        except Exception as e:  # noqa: BLE001
            log.info("Bitcoin fiyatı alınamadı (%s): %s", url.split("/")[2], str(e)[:120])
    return out


def update(state: dict, every_minutes: float = 9, fetcher=fetch) -> bool:
    """Gerekiyorsa değerleri yenile (state["markets"]). Yeni değer geldiyse True."""
    m = state.get("markets") or {}
    if hours_since(m.get("tried")) * 60 < every_minutes:
        return False
    m["tried"] = iso(now_utc())
    state["markets"] = m
    data = fetcher()
    if len(data) < 3:              # kaynak çöktüyse eski değerler kalır (yaşına göre sitede gizlenir)
        return False
    m.update({"at": iso(now_utc()), "data": data})
    return True


def view(state: dict) -> dict:
    """Şablon için: {"at": ISO, "items": [...]} ya da değer yoksa / çok eskiyse {"at": "", "items": []}."""
    m = state.get("markets") or {}
    data = m.get("data") or {}
    if not data or hours_since(m.get("at")) > MAX_AGE_HOURS:
        return {"at": "", "items": []}
    items = []
    for k, name, sym, dec, pre in ITEMS:
        d = data.get(k) or {}
        v = d.get("v")
        if not isinstance(v, (int, float)) or not _ok(float(v)):
            continue
        ch = d.get("ch")
        if isinstance(ch, (int, float)):
            cls = "up" if ch > 0.004 else "dn" if ch < -0.004 else "eq"
            arrow = "▲ " if cls == "up" else "▼ " if cls == "dn" else ""
            ch_txt = f"{arrow}%{tr_number(abs(ch), 2)}"
        else:
            cls, ch_txt = "", ""
        items.append({"k": k, "name": name, "sym": sym, "v": pre + tr_number(float(v), dec), "ch": ch_txt, "cls": cls})
    return {"at": m.get("at") or "", "items": items}

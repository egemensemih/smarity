"""Temel birim testleri:  python -m pytest -q  (ya da: python tests/test_core.py)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haberbot import policy  # noqa: E402
from haberbot.config import Config  # noqa: E402
from haberbot.site import render_body  # noqa: E402
from haberbot.sources import parse_feed, parse_html_listing  # noqa: E402
from haberbot.app import md_to_tg  # noqa: E402
from haberbot.util import normalize_url, slugify, publisher_name  # noqa: E402

CFG = Config(raw={"autonomy": {"mode": "kural", "min_sources": 3, "broad_importance": 8, "auto_min_importance": 7,
                               "never_auto": ["Vivo", "Oppo", "iQOO"], "pause_removals": 2, "pause_hours": 72}})
THREE = [{"name": n, "url": n} for n in ("Webtekno", "LOG", "The Verge")]
GOOD = {"id": "x", "flags": [], "confidence": "yuksek", "importance": 8, "category": "teknoloji", "sources": THREE,
        "title": "Samsung Galaxy S27 tanıtıldı", "tags": ["Samsung"], "source_keys": ["Webtekno", "LOG", "The Verge"]}


def test_rule_three_sources_broad_or_big_brand():
    stats = {"sources": {}, "decisions": [{"ok": False, "manual": True}] * 30}   # onay oranı artık karara etki etmez
    d = dict(GOOD)
    assert policy.decide(CFG, {}, stats, d) == ("auto", "3 farklı kaynak + geniş kitle")
    assert d["policy_tier"] == "auto" and d["auto_reason"]
    for cat in ("gaming", "otomotiv", "super-zeka", "girisimcilik", "inovasyon"):       # tüm kategoriler
        assert policy.decide(CFG, {}, stats, {**GOOD, "category": cat})[0] == "auto"
    # aynı kaynak iki kez sayılmaz
    assert policy.decide(CFG, {}, stats, {**GOOD, "sources": [THREE[0], THREE[0], THREE[1]]})[0] == "ask"
    # geniş kitleli ama 2 kaynak → sorar + bekler
    w = {**GOOD, "sources": THREE[:2]}
    assert policy.decide(CFG, {}, stats, w)[0] == "ask" and w["policy_tier"] == "wait"
    # küçük kitle (puan 7) + büyük marka değil → sorar, kaynak artsa da beklemez
    small = {**GOOD, "importance": 7, "title": "Nothing CMF hoparlör tanıttı", "tags": []}
    assert policy.decide(CFG, {}, stats, small)[0] == "ask" and small["policy_tier"] == "ask"
    # küçük puan ama büyük marka → otomatik
    assert policy.decide(CFG, {}, stats, {**small, "big_brand": True}) == ("auto", "3 farklı kaynak + büyük marka")
    # her zaman sorulanlar
    for bad in ({"flags": ["iddia"]}, {"confidence": "dusuk"}, {"importance": 6},
                {"title": "Vivo'nun yeni telefonu V80 Lite Türkiye'de"}, {"tags": ["iQOO"]},
                {"title": "Oppo Find X10", "big_brand": True}):
        x = {**GOOD, **bad}
        assert policy.decide(CFG, {}, stats, x)[0] == "ask" and x["policy_tier"] == "hard", bad
    assert policy.decide(CFG, {}, stats, {**GOOD, "confidence": "orta"})[0] == "auto"
    assert policy.decide(CFG, {}, stats, {**GOOD, "title": "Vivos adlı yeni uygulama çıktı"})[0] == "auto"


def test_modes_and_removal_brake():
    stats = {"sources": {}, "decisions": []}
    assert policy.decide(CFG, {"mode_override": "manuel"}, stats, dict(GOOD))[0] == "ask"
    assert policy.current_mode(CFG, {"mode_override": "ogrenen"}) == "kural"            # eski mod adı
    one = {**GOOD, "sources": THREE[:1], "importance": 7, "title": "Küçük bir uygulama", "tags": []}
    assert policy.decide(CFG, {"mode_override": "tam"}, stats, one)[0] == "auto"
    # tam otonomda şüpheli / listedeki marka: yayınlanmaz, sorulmaz
    for bad in ({"flags": ["iddia"]}, {"flags": ["celiski"]}, {"confidence": "dusuk"}, {"title": "Oppo Find X10"}):
        x = {**one, **bad}
        assert policy.decide(CFG, {"mode_override": "tam"}, stats, x)[0] == "drop" and x["policy_tier"] == "drop", bad
    assert "Doğrulanmamış iddia" in policy.decide(CFG, {"mode_override": "tam"}, stats, {**one, "flags": ["iddia"]})[1]
    # 2 otomatik haber kaldırılınca fren
    assert policy.record_removal(CFG, stats) is False
    assert policy.decide(CFG, {}, stats, dict(GOOD))[0] == "auto"
    assert policy.record_removal(CFG, stats) is True and policy.auto_paused_until(CFG, stats)
    x = dict(GOOD)
    assert policy.decide(CFG, {}, stats, x)[0] == "ask" and x["policy_tier"] == "paused"
    policy.resume(stats)
    assert policy.decide(CFG, {}, stats, dict(GOOD))[0] == "auto"
    # eski kaldırmalar (3 günden eski) freni tetiklemez
    stats["auto_removals"] = ["2020-01-01T00:00:00Z", "2020-01-02T00:00:00Z"]
    assert policy.auto_paused_until(CFG, stats) is None


def test_parse_rss_and_atom():
    rss = b"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
      <item><title>A &amp; B</title><link>https://x.com/a</link><description>short</description>
      <content:encoded><![CDATA[<p>Long content here that is definitely more than eighty characters long for testing purposes ok.</p>]]></content:encoded>
      <pubDate>Tue, 22 Sep 2026 21:00:00 GMT</pubDate></item></channel></rss>"""
    items = parse_feed(rss)
    assert items[0]["title"] == "A & B" and items[0]["link"] == "https://x.com/a"
    assert "Long content" in items[0]["summary"] and items[0]["published"].year == 2026
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title>
      <link rel="alternate" href="https://y.com/t"/><updated>2026-09-22T10:00:00Z</updated><summary>S</summary></entry></feed>"""
    a = parse_feed(atom)
    assert a[0]["link"] == "https://y.com/t" and a[0]["published"].hour == 10


def test_html_listing():
    html = b'<a href="/news/foo-bar"><h3>Foo bar announcement here</h3></a><a href="/careers">Careers page link</a>'
    out = parse_html_listing(html, "https://www.anthropic.com/news", r"^/news/[a-z0-9-]+/?$")
    assert len(out) == 1 and out[0]["link"] == "https://www.anthropic.com/news/foo-bar"


def test_body_is_safe():
    html = render_body('Metin <script>alert(1)</script> [x](javascript:alert(1))\n\n**Neden önemli?** Çünkü.')
    assert "<script>" not in html and "javascript:" not in html
    assert '<aside class="why">' in html


def test_misc():
    assert slugify("Şirket İstanbul'da yapay zekâ ofisi açtı!") == "sirket-istanbul-da-yapay-zeka-ofisi-acti"
    assert normalize_url("https://www.x.com/a/?utm_source=rss&id=3") == "https://x.com/a?id=3"
    assert publisher_name("https://www.bloomberg.com/graphics/x") == "Bloomberg"
    assert md_to_tg("**a** <b>") == "<b>a</b> &lt;b&gt;"


def test_categories_and_covers():
    from haberbot.config import CATEGORIES, DEFAULT_CATEGORY
    from haberbot.covers import CATEGORY_SCALES, cover_word, design, palette_for
    from haberbot.prompts import TRIAGE_SCHEMA
    from haberbot.visuals import ACCENTS, BACKDROPS
    assert DEFAULT_CATEGORY in CATEGORIES
    for k in CATEGORIES:  # her kategorinin rengi, kapağı ve görsel tonu tanımlı
        assert k in CATEGORY_SCALES and k in ACCENTS and k in BACKDROPS, k
    assert "on_topic" in TRIAGE_SCHEMA["properties"]["stories"]["items"]["required"]
    for cat in CATEGORIES:  # her kategori kendi renk ailesinde kalır
        for i in range(12):
            name, pal = palette_for({"id": f"{i:06x}", "title": "Xbox, TOGG ve OpenAI", "category": cat})
            assert name.startswith(cat) and len(pal) == 6
    assert cover_word({"tags": ["Apple", "iPhone 18 Pro", "oyun"]}) == "iPhone 18 Pro"
    d = design({"id": "abc123", "title": "BYD yeni sedanını tanıttı", "hero_stat": "1.000 km", "category": "teknoloji",
                "cover_headline": "BYD'den 1.000 km menzilli sedan", "cover_highlight": "1.000 km"})
    assert d["layout"] == "manset" and d["brand_name"] == "Smarity"      # kapakta her zaman vurucu kapak başlığı
    assert '<em class="grad-text">1.000 km</em>' in d["headline"]
    assert design({"id": "abc123", "title": "BYD yeni sedanını tanıttı", "hero_stat": "1.000 km",
                   "category": "teknoloji"}, caption=True)["layout"] == "sayi"   # sosyal "kapak" tarzı eski düzende
    from haberbot.covers import photo_design
    pd = photo_design({"id": "x1", "title": "OpenAI modelini durdurdu", "tags": ["OpenAI"], "hero_stat": "5",
                       "cover_headline": "OpenAI en güçlü modelini durdurdu", "cover_highlight": "durdurdu"})
    assert pd["layout"] == "manset" and pd["title"] == "OpenAI en güçlü modelini durdurdu"
    from haberbot.covers import _mark, news_card, tr_upper
    assert _mark("Circle Games'e Tencent liderliğinde yatırım", {"tags": ["Circle Games"]}).startswith("<mark>Circle Games'e</mark>")
    assert "<mark>Gemini Omni</mark>" in _mark("Google Vids'e Gemini Omni geldi", {"cover_text": "Gemini Omni", "tags": ["Google Vids"]})
    assert tr_upper("Girişimcilik") == "GİRİŞİMCİLİK" and tr_upper("Gaming") == "GAMING"
    c = news_card({"id": "ab12", "title": "<b>x</b> Xbox yeni konsol tanıttı", "category": "gaming"}, 1080, 1350, label="Gaming")
    assert "<b>" not in c["headline"] and len(c["reeds"]) == 22 and c["label"] == "GAMING"
    from haberbot.covers import carousel_points, why_text
    body = "Giriş paragrafı burada uzunca bir cümleyle başlıyor. İkinci cümle.\n\n## Ara başlık\n\nİkinci paragraf da uzun bir cümleyle devam ediyor.\n\n**Neden önemli?** Çünkü bu önemli."
    assert why_text({"body": body}) == "Çünkü bu önemli."
    assert carousel_points({"body": body}) == ["Giriş paragrafı burada uzunca bir cümleyle başlıyor.", "İkinci paragraf da uzun bir cümleyle devam ediyor."]
    assert carousel_points({"carousel_points": ["a" * 20, "b" * 20, "c" * 20, "d" * 20]}) == ["a" * 20, "b" * 20, "c" * 20]


def test_image_helpers():
    import base64
    from haberbot.visuals import _find_image_b64, image_prompt
    fake = base64.b64encode(b"x" * 2000).decode()
    gc = {"candidates": [{"content": {"parts": [{"text": "ok"}, {"inlineData": {"mimeType": "image/png", "data": fake}}]}}]}
    assert _find_image_b64(gc) == fake
    inter = {"outputs": [{"type": "image", "mime_type": "image/jpeg", "data": fake}]}
    assert _find_image_b64(inter) == fake
    assert _find_image_b64({"candidates": [{"finishReason": "SAFETY"}]}) is None
    pr = image_prompt({"category": "girisimcilik", "visual_style": "macro", "visual_scene": "glass cubes"})
    assert "glass cubes" in pr and "no text" in pr.lower() and "macro" in pr


def test_social_card_never_stops_mid_sentence():
    from haberbot.covers import why_card, whole_sentences
    a, b = "Apple bu ürünle yeni bir alana giriyor. ", "Rakipler de aynı yıl benzer kulaklıklar hazırlıyor. "
    assert whole_sentences(a + b * 6) == (a + b * 3).strip()
    assert why_card({"body": "**Neden önemli?** " + "uzun " * 90, "summary": "Kısa özet cümlesi."}) == ("Kısa özet cümlesi.", "Özetle")
    assert why_card({"body": "**Neden önemli?** Çünkü ucuz.", "summary": "Özet."}) == ("Çünkü ucuz.", "Neden önemli?")
    assert "…" not in whole_sentences(b * 20)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)

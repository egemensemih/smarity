"""Vitrin ve kart görselleri: fotoğrafsız haber manşete çıkmaz, bulanık zemin kendi çerçevesinden taşmaz."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haberbot.site import SiteBuilder  # noqa: E402
from haberbot.util import iso, now_utc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _v(i, hot, kind="photo"):
    return {"id": f"h{i}", "hot": hot, "ekey": f"e{i}", "category": f"c{i % 3}", "published_at": iso(now_utc()),
            "disp": {"kind": kind}, "appeal": 5, "ts": i}


def test_showcase_prefers_posts_with_photos():
    posts = [_v(1, 90, "art"), _v(2, 80), _v(3, 70), _v(4, 60, "art"), _v(5, 50), _v(6, 40), _v(7, 30), _v(8, 20)]
    home = SiteBuilder._home(posts, 3, 0)
    assert [p["id"] for p in home["featured"]] == ["h2", "h3", "h5"]
    assert all(p["disp"]["kind"] == "photo" for p in home["top"][:3])
    few = SiteBuilder._home([_v(1, 90, "art"), _v(2, 80)], 2, 0)     # fotoğraflı haber yetmezse fotoğrafsız da girer
    assert [p["id"] for p in few["featured"]] == ["h2", "h1"]


def test_blurred_backdrop_stays_inside_its_frame():
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
    base = re.search(r"\.fit-bg \{[^}]*\}", css).group(0)
    assert "display: none" in base                                    # bilinmeyen çerçevede hiç görünmez
    shown = re.search(r"([^}]*)\{ display: block; \}", css[css.index(base):]).group(1)
    for frame in (".card .ph", ".next-img", ".row-img", ".rcard-ph", ".art-media .ph", ".slide-media"):
        assert f"{frame} > .fit-bg" in shown
    macros = (ROOT / "templates" / "_macros.html").read_text(encoding="utf-8")
    assert '<span class="rcard-ph">{{ img(p) }}</span>' in macros       # şerit kartında görsel kendi kutusunda


def test_homepage_shows_only_recent_news():
    from datetime import timedelta
    old = dict(_v(9, 95), published_at=iso(now_utc() - timedelta(days=4)))          # ilgi puanı yüksek ama eski
    posts = [old, _v(1, 90), _v(2, 80), _v(3, 70)]
    home = SiteBuilder._home(posts, 3, 0)
    assert "h9" not in [p["id"] for p in home["featured"] + home["top"]]
    pinned = dict(old, hot=150)                                                       # manşete sabitlenen haber kalır
    assert SiteBuilder._home([pinned, _v(1, 90)], 2, 0)["featured"][0]["id"] == "h9"
    ancient = dict(_v(8, 5), published_at=iso(now_utc() - timedelta(days=9)))
    assert "h8" not in [p["id"] for p in SiteBuilder._home([ancient] + posts, 3, 0)["discover"]]


def test_market_strip_values():
    from haberbot import markets as M
    assert M.tr_number(50.8125, 2) == "50,81" and M.tr_number(5933.4, 0) == "5.933" and M.tr_number(58170.2, 0) == "58.170"
    assert M.num("6.542,72") == 6542.72 and M.num("84812.33") == 84812.33
    st = {}
    data = {"USD": {"v": 50.81, "ch": 0.09}, "EUR": {"v": 55.41, "ch": -0.34}, "GBP": {"v": 66.41, "ch": 0.0},
            "GRA": {"v": 5933.0, "ch": None}, "BTC": {"v": 58170.0, "ch": -3.86}}
    assert M.update(st, fetcher=lambda: data) and not M.update(st, fetcher=lambda: data)   # 9 dakikada bir
    v = M.view(st)
    items = {x["k"]: x for x in v["items"]}
    assert items["USD"]["v"] == "50,81" and items["USD"]["ch"] == "▲ %0,09" and items["EUR"]["cls"] == "dn"
    assert items["BTC"]["v"] == "$58.170" and items["GRA"]["ch"] == "" and "XU100" not in items
    st2 = {}
    assert not M.update(st2, fetcher=lambda: {"USD": {"v": 1, "ch": 0}}) and M.view(st2)["items"] == []   # eksik veri
    st["markets"]["at"] = "2020-01-01T00:00:00Z"
    assert M.view(st)["items"] == []                                                  # çok eski değer gösterilmez
    tpl = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert "00,00" not in tpl                                                         # yer tutucu rakam yok


def test_text_fixes_remote_photos_and_about_page():
    from tests.test_home import _App, _post
    with _App() as (cfg, a):
        p = _post(1, 2, title="Biyonik el sınır sistemine bağlandı", body="## Bölüm\n\nEl, sınır sistemine bağlanıyor.")
        p["photos"] = [{"src": "https://kaynak.com/uzak.jpg", "credit": "Kaynak", "page": "https://kaynak.com/a",
                        "remote": True, "w": 1600, "h": 900}]
        a.store.save_post(p)
        cfg.raw["maintenance"] = {"fix_text": {p["id"]: [["sınır sistem", "sinir sistem"]]}}
        a.apply_maintenance()
        q = a.store.load_post(p["id"])
        assert "sinir sistemine" in q["title"] and "sinir sistemine" in q["body"]
        q["body"] += " Sınır kapısı."                                   # bir kez uygulanır
        a.store.save_post(q)
        a.apply_maintenance()
        assert "Sınır kapısı" in a.store.load_post(p["id"])["body"]
        sb = SiteBuilder(cfg)
        assert sb._photos(q, "x") == []                                 # kaynağın sunucusundaki görsel gösterilmez
        sb.build()
        about = (cfg.out_dir / "hakkinda" / "index.html").read_text(encoding="utf-8")
        assert "yayımlanan haber" in about and "takip edilen kaynak" in about and "İddia" in about
        assert "başka bir kaynak da doğrulayana kadar" not in about

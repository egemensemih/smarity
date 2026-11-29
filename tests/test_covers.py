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

"""Google toparlanma planı: zayıf eski sayfalara noindex, basın görseli kuralı."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haberbot import site as sitemod  # noqa: E402
from haberbot.photos import press_ok  # noqa: E402
from haberbot.site import SiteBuilder, is_thin  # noqa: E402
from tests.test_home import _App, _post  # noqa: E402

SEO = {"prune_thin": True, "prune_before": "2026-11-25", "thin_words": 250}


def test_is_thin_rules():
    old = {"slug": "eski", "published_at": "2026-10-01T10:00:00+00:00",
           "sources": [{"name": "A", "url": "https://a.com/1"}]}
    assert is_thin(old, 180, SEO, set())
    assert not is_thin(old, 180, SEO, {"eski"})                                       # Google'da gösterim almış
    assert not is_thin(old, 400, SEO, set())                                          # dolu haber
    two = {**old, "sources": old["sources"] + [{"name": "B", "url": "https://b.com/1"}]}
    assert not is_thin(two, 180, SEO, set())                                          # iki ayrı yayın
    assert not is_thin({**old, "published_at": "2026-11-26T08:00:00+00:00"}, 180, SEO, set())   # yeni dönem
    assert not is_thin(old, 180, {**SEO, "prune_thin": False}, set())


def test_thin_pages_get_noindex_and_leave_sitemap(monkeypatch):
    with _App() as (cfg, a):
        cfg.raw.setdefault("seo", {}).update(SEO)
        monkeypatch.setattr(sitemod, "load_keep", lambda: {"haber-2"})
        # _post: 2 kısa paragraf, tek kaynak → zayıf; haber-2 Google'da gösterim almış, haber-3 yeni dönemde
        for i in (1, 2, 3):
            a.store.save_post(_post(i, 24 * 90 if i < 3 else 1, tags=["Apple"]))
        sb = SiteBuilder(cfg)
        sb.build()
        page = lambda slug: max((f.read_text(encoding="utf-8") for f in cfg.out_dir.rglob(f"{slug}/index.html")),  # noqa: E731
                                key=len)   # eski adreslerdeki yönlendirme sayfaları değil, haberin kendisi
        thin, kept = page("haber-1"), page("haber-2")
        assert 'content="noindex, follow"' in thin
        assert "noindex" not in kept
        sm = (cfg.out_dir / "sitemap.xml").read_text(encoding="utf-8")
        assert "haber-1" not in sm and "haber-2" in sm


def test_press_photo_rule():
    hosts = ["apple.com", "togg.com.tr"]
    assert press_ok({"src_kind": "official", "src": "https://cdn.x.com/a.jpg"}, hosts)
    assert press_ok({"kind": "wiki", "src": "https://upload.wikimedia.org/a.jpg"}, hosts)
    assert press_ok({"src_kind": "media", "src": "https://www.apple.com/newsroom/images/a.jpg"}, hosts)
    assert press_ok({"src_kind": "media", "src": "https://newsroom.example.com/a.jpg"}, hosts)
    assert not press_ok({"src_kind": "media", "src": "https://www.theverge.com/a.jpg"}, hosts)
    assert not press_ok({"src_kind": "media", "src": "https://notapple.com/a.jpg"}, hosts)
    assert not press_ok({"src_kind": "media", "src": ""}, hosts)


def test_single_outlet_foreign_story_leaves_index_after_three_days():
    seo = {"prune_thin": True, "prune_single_days": 3}
    p = lambda h, **k: {**_post(1, h, tags=["Anker"], title="Anker powerbank belgelerde göründü"), **k}  # noqa: E731
    assert is_thin(p(80), 400, seo, set()) and not is_thin(p(60), 400, seo, set())
    assert not is_thin(p(80, coverage=[{"name": "İkinci", "url": "https://i.com"}]), 400, seo, set())
    assert not is_thin(p(80, tags=["Türkiye"]), 400, seo, set())
    assert not is_thin(p(80, sources=[{"name": "Apple", "url": "https://apple.com/a", "kind": "official"}]), 400, seo, set())
    assert not is_thin(p(80), 400, seo, {"haber-1"})


def test_lists_are_paged_and_heat_is_shown():
    with _App() as (cfg, a):
        cfg.raw["site"]["posts_per_list"] = 5
        for i in range(12):
            a.store.save_post(_post(i, i + 1, tags=["Apple"]))
        cov = [{"name": n, "url": f"https://{n}.com/x", "title": f"{n} başlığı"} for n in ("Verge", "CNET", "BBC", "Wired")]
        a.store.save_post(_post(50, 1, tags=["Apple"], coverage=cov))
        a.migrate_urls()
        SiteBuilder(cfg).build()
        out = cfg.out_dir
        first = (out / "teknoloji" / "index.html").read_text(encoding="utf-8")
        assert first.count('class="card reveal"') == 5 and "/teknoloji/sayfa/2/" in first and 'content="noindex' not in first
        last = (out / "teknoloji" / "sayfa" / "3" / "index.html").read_text(encoding="utf-8")
        assert 'content="noindex' in last and "sayfa 3" in last and not (out / "teknoloji" / "sayfa" / "4").exists()
        assert (out / "etiket" / "apple" / "sayfa" / "2" / "index.html").exists()
        assert "/sayfa/" not in (out / "sitemap.xml").read_text(encoding="utf-8")
        art = (out / a.store.load_post("p50")["path"] / "index.html").read_text(encoding="utf-8")
        assert "5 yayın yazdı" in art and "Bu haberi veren diğer yayınlar" in art and "CNET başlığı" in art
        assert "adsbygoogle" not in art and not (out / "ads.txt").exists()                    # reklam varsayılan kapalı
        cfg.raw["ads"] = {"enabled": True, "client": "ca-pub-1234567890123456", "slots": {"article": "42"}}
        SiteBuilder(cfg).build()
        art = (out / a.store.load_post("p50")["path"] / "index.html").read_text(encoding="utf-8")
        assert 'data-ad-slot="42"' in art and "pub-1234567890123456" in (out / "ads.txt").read_text(encoding="utf-8")
        assert "yalnızca onay verirsen" in (out / "gizlilik" / "index.html").read_text(encoding="utf-8")


def test_related_index_matches_full_sort():
    cats = ["teknoloji", "gaming", "otomotiv"]
    posts = [{"id": str(i), "category": cats[i % 3], "tag_list": [{"slug": f"t{(i * 7) % 5}"}, {"slug": f"u{i % 11}"}]} for i in range(60)]
    rel = SiteBuilder._related_index(posts)
    for p in posts:
        mine = {t["slug"] for t in p["tag_list"]}
        full = sorted((q for q in posts if q is not p), key=lambda q: (
            -(len(mine & {t["slug"] for t in q["tag_list"]}) * 2 + (q["category"] == p["category"])), posts.index(q)))[:8]
        assert [q["id"] for q in rel(p, 8)] == [q["id"] for q in full]

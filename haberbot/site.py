"""Statik web sitesi üretici: content/posts/*.json → _site/"""
from __future__ import annotations

import heapq
import html as htmlmod
import json
import math
import re
import shutil
from collections import Counter
from email.utils import format_datetime

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import CATEGORIES, DEFAULT_CATEGORY, ROOT, Config, category_color, category_label, category_seo, indexnow_key
from .covers import art_style
from .guides import load_guides
from .markets import view as markets_view
from .guides import matches as guide_matches
from .photos import is_portrait, plain_edge
from .store import Store
from .textfix import drop_lead_heading, primary_key, tag_display
from .util import clip, hours_since, iso, local, log, now_utc, parse_iso, slugify, tr_date

ASSET_V = "27"
FOREIGN_PRICE = re.compile(r"(?=.*fiyat)(?=.*(\$|€|£|¥|dolar|euro|avro|sterlin|yuan|yen\b))", re.I)
WHY_RE = re.compile(r"<p><strong>Neden önemli\?</strong>\s*(.*?)</p>", re.S)
H2_RE = re.compile(r"<h[1-3]>(.*?)</h[1-3]>", re.S)


def img_ver(rec: dict) -> str:
    """Fotoğraf yenilenince adresi de değişsin: dosya adı aynı kalıyor, tarayıcı ve Cloudflare eskisini 4 saat saklıyordu."""
    return f"?v={rec['dh'][:8]}" if rec.get("dh") else ""


def og_ver(p: dict) -> str:
    """Paylaşım görselinin sürümü: fotoğrafı ya da tasarımı değişince adresi de değişir (eski görsel önbellekte kalmasın)."""
    v = ((p.get("photos") or [{}])[0].get("dh") or "")[:8] + (str(p["og_v"]) if p.get("og_v") else "")
    return f"?v={v}" if v else ""


def render_body(md: str) -> str:
    safe = htmlmod.escape(drop_lead_heading(md or ""), quote=False)
    safe = re.sub(r"(?<=\d) (?=(?:TL|GB|TB|MP|mAh|Hz|kWh|km)\b)", "\u00a0", safe)   # sayı ile birimi satır sonunda ayrılmasın
    out = markdown.markdown(safe, extensions=["sane_lists", "tables"], output_format="html")
    out = re.sub(r'href="(?!https?://)[^"]*"', 'href="#"', out)
    out = re.sub(r"<img\b[^>]*>", "", out)          # metne dışarıdan görsel gömülmez (fotoğraflar ayrı, kaynaklı eklenir)
    out = out.replace('<a href="http', '<a rel="noopener nofollow" target="_blank" href="http')
    out = WHY_RE.sub(r'<aside class="why"><strong>Neden önemli?</strong><p>\1</p></aside>', out)
    # Metindeki başlıklar sayfanın H1'i ile yarışmasın: hepsi H2, bağlantılanabilir
    out = H2_RE.sub(lambda m: f'<h2 id="{slugify(re.sub("<[^>]+>", "", m.group(1)), 60)}">{m.group(1)}</h2>', out)
    return out


FILLER_RE = re.compile(r"^(?:(?:tüm |bütün )?(?:detaylar|ayrıntılar)\b.*haberimizde|.*\bhaberimizde|[İi]şte detaylar)[.!]?$", re.I)
CUT_END = re.compile(r"[\wçğıöşüÇĞİÖŞÜ]+$")


def clean_meta(meta: str) -> str:
    """Açıklamanın sonundaki "Detaylar haberimizde." gibi boş cümleyi at (kalan metin yeterince uzunsa)."""
    meta = re.sub(r"\s+", " ", meta or "").strip()
    parts = re.split(r"(?<=[.!?])\s+", meta)
    if len(parts) > 1 and FILLER_RE.match(parts[-1].strip()):
        rest = " ".join(parts[:-1]).strip()
        if len(rest) >= 80:
            return rest
    return meta


def load_keep() -> set[str]:
    """Google'da gösterim almış haberlerin adresleri (seo-keep.txt): kısa olsalar da dizinde kalırlar."""
    f = ROOT / "seo-keep.txt"
    if not f.exists():
        return set()
    return {ln.strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}


TR_TOPIC = re.compile(r"türkiye|\btürk|\btl\b|istanbul|ankara|izmir|togg|\bbtk\b|e-devlet|bakanl", re.I)


def about_turkiye(p: dict) -> bool:
    """Türkiye'yi ilgilendiren haber mi (etiket ya da başlık / özet)? Türkçe okur için özgün değeri olan haberler."""
    return "Türkiye" in (p.get("tags") or []) or bool(TR_TOPIC.search(f"{p.get('title') or ''} {p.get('summary') or ''}"))


def is_thin(p: dict, words: int, seo: dict, keep: set[str]) -> bool:
    """Zayıf sayfa: sitede kalır ama arama motorlarına "dizine ekleme" denir ve site haritasına girmez. İki kural:

    - eski dönemde (prune_before) yazılmış, kısa ve tek kaynaklı haber (Kasım 2026 çekirdek güncellemesi sonrası)
    - yayınından prune_single_days gün sonra hâlâ tek yayının verdiği yabancı haber: başka hiçbir yayın önemsememiş,
      Türkiye'yle ilgisi yok, resmi duyuru değil. Google bunları "taradım, değersiz" diye sayıp siteyi aşağı çekiyor
      (Aralık 2026: 1.008 sayfa "keşfedildi, dizine eklenmedi").
    Google'da gösterim almış haberler (seo-keep.txt) her zaman dizinde kalır."""
    if not seo.get("prune_thin", True):
        return False
    days = float(seo.get("prune_single_days") or 0)
    if (days and hours_since(p.get("published_at")) > days * 24 and outlet_count(p) < 2 and p.get("slug") not in keep
            and not about_turkiye(p) and not any(s.get("kind") == "official" for s in p.get("sources") or [])):
        return True
    before = str(seo.get("prune_before") or "")
    if not before or (p.get("published_at") or "") >= before:
        return False
    outlets = {s.get("name") for s in p.get("sources") or [] if s.get("name")}
    return words < int(seo.get("thin_words", 250) or 250) and len(outlets) < 2 and p.get("slug") not in keep


def seo_title_of(p: dict, title: str, short: str) -> str:
    """Arama sonucu başlığı: yazarın SEO başlığı yarım kalmışsa ("…hazırlan", "…" ile biten) haber başlığına dönülür."""
    s = re.sub(r"\s+", " ", p.get("seo_title") or "").strip()
    words = set(re.findall(r"[\wçğıöşü]+", f"{title} {short}".lower()))
    last = (CUT_END.findall(s.lower()) or [""])[0]
    cut = (not s or s.endswith(("…", "...")) or len(s) > 62
           or (last and last not in words and any(w.startswith(last) and w != last for w in words)))
    if not cut:
        return s
    for cand in (title, short):
        cand = (cand or "").strip()
        if cand and len(cand) <= 62:
            return cand
    return clip(short or title, 62)


def weburl(u) -> str:
    """Dış bağlantı yalnızca http(s) olabilir (javascript: gibi adresler bağlantıya dönüşmez)."""
    u = str(u or "").strip()
    return u if re.match(r"https?://", u, re.I) else "#"


BLOCK_RE = re.compile(r"<(aside|blockquote|ul|ol|table|pre|figure)\b.*?</\1>", re.S)


def figure_html(ph: dict) -> str:
    """Haberin içine yerleşen fotoğraf: kaynağı altında."""
    e = lambda v: htmlmod.escape(str(v or ""), quote=True)  # noqa: E731
    # kaynağından gösterilen fotoğraf açılmazsa site.js figürü kaldırır (satır içi betik yok: içerik güvenlik politikası)
    remote = ' referrerpolicy="no-referrer" data-remote' if ph.get("remote") else ""
    cap = (f'<figcaption><a href="{e(ph.get("page"))}" rel="noopener nofollow" target="_blank">Görsel: {e(ph.get("credit"))}</a>'
           f'</figcaption>' if ph.get("credit") else "")
    return (f'<figure class="inl{" graphic" if ph.get("graphic") else ""}"><img src="{e(ph["url"])}" alt="{e(ph.get("alt"))}" '
            f'width="{int(ph.get("w") or 1600)}" height="{int(ph.get("h") or 900)}" loading="lazy" decoding="async"{remote}>'
            f'{cap}</figure>')


def inline_figures(body_html: str, figs: list[dict], first: int = 0, every: int = 1) -> tuple[str, list[dict]]:
    """Fotoğrafları metnin paragrafları arasına yerleştir (ilk paragraftan sonra başlayarak her paragrafın ardına bir
    fotoğraf; haber görsellerle akar).

    Liste, alıntı ve "Neden önemli?" kutularının içine girmez. Yer kalmazsa artanlar geri döner.
    """
    if not figs:
        return body_html, []
    blocked = [m.span() for m in BLOCK_RE.finditer(body_html)]
    ends = [m.end() for m in re.finditer(r"</p>", body_html) if not any(a <= m.start() < b for a, b in blocked)]
    slots = ends[first::every]
    use = figs[:len(slots)]
    out, last = [], 0
    for pos, ph in zip(slots, use):
        out += [body_html[last:pos], "\n", figure_html(ph)]
        last = pos
    out.append(body_html[last:])
    return "".join(out), figs[len(use):]


def follow_links(site: dict) -> list[dict]:
    """Takip kanalları (ayarlarda yazılı olanlar) + RSS."""
    out = []
    ig = (site.get("instagram") or "").lstrip("@").strip()
    if ig:
        out.append({"key": "instagram", "label": "Instagram", "handle": "@" + ig, "url": f"https://www.instagram.com/{ig}/"})
    tg = (site.get("telegram") or "").lstrip("@").strip()
    if tg:
        out.append({"key": "telegram", "label": "Telegram", "handle": "@" + tg, "url": f"https://t.me/{tg}"})
    wa = (site.get("whatsapp") or "").strip()
    if wa:
        out.append({"key": "whatsapp", "label": "WhatsApp", "handle": "Kanal", "url": wa})
    x = (site.get("x") or "").lstrip("@").strip()
    if x:
        out.append({"key": "x", "label": "X", "handle": "@" + x, "url": f"https://x.com/{x}"})
    out.append({"key": "rss", "label": "RSS", "handle": "Besleme", "url": f"{site.get('url', '')}/feed.xml"})
    return out


# Türkçe yayın yapan kaynaklar (Hakkında sayfasındaki sayım için)
TR_SOURCES = {"Webrazzi", "Egirisim", "Webtekno", "ShiftDelete.Net", "DonanımHaber", "LOG", "Anadolu Ajansı", "Teknoseyir",
              "Technopat", "Donanım Arşivi", "Chip Online", "Swipeline"}


def news_age(p: dict) -> float:
    """Haberin yaşı (saat): yayın ya da son güncelleme, hangisi daha yeniyse."""
    return max(0.0, min(hours_since(p.get("published_at")), hours_since(p.get("refreshed_at") or p.get("published_at"))))


def outlet_count(p: dict) -> int:
    """Haberin büyüklüğü: kaç ayrı yayın kuruluşu aynı haberi verdi (kaynaklar + aynı haberi sonradan veren siteler)."""
    return len({s.get("name") for s in (p.get("sources") or []) + (p.get("coverage") or []) if s.get("name")})


def hot(p: dict, now=None) -> float:
    """Ana sayfa sıralaması (manşet stratejisi, Aralık 2026). Manşet "en son gelen" değil, günün en önemli haberleridir:

    - ilgi puanı (1–10) + fotoğraf + haberin büyüklüğü: aynı haberi veren ayrı yayın sayısı en güçlü nesnel ölçüttür
      (17 sitenin verdiği haber 1 sitenin verdiğinin çok önünde; 2·log2(yayın), en fazla +6)
    - tazelik: tek kaynaklı haber hızlı, büyük haber (8+ yayın) yavaş eskir; günün büyük haberi ~bir gün öne çıkar,
      gece yayınlanan büyük haber sabah okur geldiğinde hâlâ manşettedir
    - 30 saatten eski haber puanının yarısını kaybeder: dünün haberi bugünün haberine yer açar
    Manşete sabitlenen haber 36 saat boyunca en üstte durur; "ana sayfada gösterme" denen haber hiç çıkmaz."""
    home = p.get("home")
    if home == "hide":
        return -1.0
    age = max(0.0, min(hours_since(p.get("published_at")), hours_since(p.get("refreshed_at") or p.get("published_at"))))
    base = float(p.get("appeal") or max(5, int(p.get("importance") or 6) - 1))
    if (p.get("image") or {}).get("source") == "photo":
        base += 1.0
    outlets = max(1, outlet_count(p))
    base += min(6.0, 2.0 * math.log2(outlets))
    if int(p.get("importance") or 0) >= 9:
        base += 0.5
    decay = 0.7 - 0.2 * min(1.0, (outlets - 1) / 7)
    score = base / (age + 4) ** decay
    if age > 30:
        score *= 0.5
    if home == "pin" and hours_since(p.get("home_at") or p.get("published_at")) < 36:
        score += 100          # editör manşete sabitledi: 36 saat en üstte
    return score


def nobr_hyphen(title: str) -> str:
    """'GPT-6' gibi kısa tireli sözcüklerin satır sonunda bölünmesini engelle."""
    return re.sub(r"(?<=\w)-(?=\w)", "‑", title or "")


def reading_minutes(text: str) -> int:
    return max(1, round(len((text or "").split()) / 180))


def plain(md: str) -> str:
    s = re.sub(r"[*_`#>]+", "", md or "")
    return re.sub(r"\s+", " ", s).strip()


def tag_slug(tag: str) -> str:
    return slugify(tag, 50)


# Her habere uyan genel sözcükler konu sayfası olmaz
GENERIC_TAGS = {"yapay-zeka", "yapay-zek", "ai", "artificial-intelligence", "teknoloji", "technology", "haber", "haberler",
                "gelisme", "duyuru", "yenilik", "yapay-zeka-haberleri", "oyun", "oyunlar", "gaming", "games", "otomobil",
                "araba", "cars", "girisim", "girisimler", "startup", "startups", "inovasyon", "innovation", "urun", "yeni-urun",
                "teknoloji-haberleri", "bilim", "super-zeka", "girisimcilik"}


def edge_color(path) -> tuple[str, bool]:
    """Görselin sol kenar rengi: manşet zemini bu renge boyanır, görsel dikişsiz kaynaşır."""
    from PIL import Image
    try:
        im = Image.open(path).convert("RGB")
    except Exception:  # noqa: BLE001
        return "#F5F5F7", False
    w, h = im.size
    r, g, b = im.crop((0, 0, max(2, int(w * .05)), h)).resize((1, 1), Image.BOX).getpixel((0, 0))
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    return f"#{r:02X}{g:02X}{b:02X}", lum < .5


GRAD_STOPS = [(0, (43, 89, 255)), (.38, (0, 163, 255)), (.72, (0, 209, 178)), (1, (155, 226, 45))]


def _brand_gradient(size: int):
    """Marka degradesi (sol üstten sağ alta: mavi → turkuaz → yeşil)."""
    from PIL import Image
    n = 256
    g = Image.new("RGB", (n, n))
    px = g.load()
    for x in range(n):
        for y in range(n):
            t = (x + y) / (2 * (n - 1))
            for i in range(len(GRAD_STOPS) - 1):
                a, ca = GRAD_STOPS[i]
                b, cb = GRAD_STOPS[i + 1]
                if a <= t <= b:
                    f = (t - a) / (b - a)
                    px[x, y] = tuple(int(ca[k] + (cb[k] - ca[k]) * f) for k in range(3))
                    break
    return g.resize((size, size), Image.BILINEAR)


def make_logo(path, size: int = 512, dark: bool = False) -> None:
    """Marka simgesini (degrade 'S' ve kıvılcım noktası) PNG olarak üret: arama motorları ve paylaşım için."""
    from PIL import Image, ImageDraw
    s = size * 4
    u = s * 0.72 / 24                      # 24 birimlik çizim kutusu
    X = lambda x: s / 2 + (x - 12.55) * u  # noqa: E731
    Y = lambda y: s / 2 + (y - 12.2) * u   # noqa: E731
    w = 3.6 * u
    mask = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(mask)

    def arc(cx, cy, r, a0, a1):
        R = r + 3.6 / 2
        d.arc([X(cx - R), Y(cy - R), X(cx + R), Y(cy + R)], a0, a1, fill=255, width=int(w))

    def dot(cx, cy, r):
        d.ellipse([X(cx - r), Y(cy - r), X(cx + r), Y(cy + r)], fill=255)

    arc(10.8, 7.2, 4.8, 90, 360)      # üst yay: alttan sola, yukarı, sağa
    arc(10.8, 16.8, 4.8, -90, 180)    # alt yay: üstten sağa, aşağı, sola
    dot(15.6, 7.2, 1.8)               # yuvarlak uçlar
    dot(6.0, 16.8, 1.8)
    dot(10.8, 12.0, 1.8)
    dot(19.0, 3.2, 1.9)               # kıvılcım
    bg = Image.new("RGB", (s, s), (10, 15, 31) if dark else (255, 255, 255))
    bg.paste(_brand_gradient(s), (0, 0), mask)
    bg.resize((size, size), Image.LANCZOS).save(path, "PNG", optimize=True)


class SiteBuilder:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.base = cfg.base_path
        self.skip_tags = GENERIC_TAGS | {slugify(x.get("name", ""), 50) for x in cfg.sources
                                         if x.get("kind") in ("media", "community")}
        self.env = Environment(
            loader=FileSystemLoader(str(ROOT / "templates")),
            autoescape=select_autoescape(["html", "xml"]),
            trim_blocks=True, lstrip_blocks=True,
        )
        self.env.filters["weburl"] = weburl
        self.seo = dict(cfg.raw.get("seo") or {})
        self.keep = load_keep()

    def _guide_view(self, g: dict, by_id: dict[str, dict]) -> dict:
        """Rehber sayfası görünümü (/rehber/slug/)."""
        cfg, b = self.cfg, self.base
        cat = g.get("category") if g.get("category") in CATEGORIES else DEFAULT_CATEGORY
        upd = parse_iso(g.get("updated_at")) or now_utc()
        based = [by_id[i] for i in g.get("based_on") or [] if i in by_id]
        return {
            **g,
            "url": f"{b}/rehber/{g['slug']}/",
            "abs_url": f"{cfg.site_url}/rehber/{g['slug']}/",
            "body_html": render_body(g.get("body", "")),
            "iso": iso(parse_iso(g.get("created_at")) or upd),
            "mod_iso": iso(upd),
            "updated_str": tr_date(upd, cfg.tz, with_time=False),
            "cat_label": category_label(cat), "cat_color": category_color(cat), "cat_url": f"{b}/{cat}/",
            "based": sorted(based, key=lambda q: q.get("published_at") or "", reverse=True),
            "history_list": [{"date": tr_date(h.get("at"), cfg.tz, with_time=False), "note": h.get("note", "")}
                             for h in (g.get("history") or [])[:8] if h.get("note")],
            "words": len(plain(g.get("body", "")).split()),
        }

    def _post_view(self, p: dict) -> dict:
        cfg, b = self.cfg, self.base
        pub = p.get("published_at")
        dt = parse_iso(pub) or now_utc()
        mod = parse_iso(p.get("updated_at")) or dt
        has_og = (cfg.images_dir / f"{p['id']}-og.jpg").exists()
        title = p.get("title", "")
        short = p.get("short_title") or title
        summary = p.get("summary", "")
        seo_title = seo_title_of(p, title, short)
        # eski haberin paylaşım kapağı siteye konmaz (yer: GitHub Pages sınırı 1 GB); paylaşım görseli fotoğrafı olur
        old_og = hours_since(pub) > float(self.seo.get("og_days", 45) or 45) * 24
        meta = clean_meta(p.get("meta_description") or "")
        if len(meta) < 70:  # yedek: özet + ilk paragraf
            meta = summary if len(summary) >= 110 else f"{summary} {plain(p.get('body', ''))}"
        tags = []
        for t in dict.fromkeys(t.strip() for t in (p.get("tags") or []) if t and t.strip()):
            ts = tag_slug(t)
            if ts and ts not in self.skip_tags and len(tags) < 6:
                tags.append({"label": tag_display(t), "slug": ts, "url": f"{b}/etiket/{ts}/"})
        cat = p.get("category", DEFAULT_CATEGORY)
        disp = self._display(p)
        disp_url = disp.get("url") or ""
        return {
            **p,
            "url": f"{b}/{cfg.post_path(p)}/",
            "path": cfg.post_path(p),
            "disp": disp,
            "ts": int(dt.timestamp()),
            "hot": hot(p),
            "photo_cover": (p.get("image") or {}).get("source") == "photo",
            "title_disp": nobr_hyphen(title),
            "short_disp": nobr_hyphen(short),
            "kicker_disp": p.get("kicker") or category_label(cat),
            # yurtdışı fiyatı öne çıkarılmaz (Türkiye'ye haber yapıyoruz): "64.050 $" gibi rakamlar kutuda gösterilmez
            "hero_stat": "" if FOREIGN_PRICE.search(f"{p.get('hero_stat') or ''} {p.get('hero_stat_label') or ''}")
            else (p.get("hero_stat") or "").strip(),
            "hero_stat_label": (p.get("hero_stat_label") or "").strip(),
            "ai_image": (p.get("image") or {}).get("source") == "ai",
            "cover_image": (p.get("image") or {}).get("source") == "cover",
            # rakam kapakta yazıyorsa "öne çıkanlar" kutusunda tekrar edilmez
            "stat_on_cover": False,   # sitede görsellerin üstünde yazı yok: rakam "öne çıkanlar" kutusunda görünür
            "img_alt": self._alt(p, disp, short),
            "seo_title": seo_title,
            "meta_description": clip(meta, 158),
            "focus_keyword": p.get("focus_keyword", ""),
            "tag_list": tags,
            "abs_url": cfg.post_url(p),
            "img": disp_url,
            "og_file": f"{p['id']}-og.jpg" if has_og and not (old_og and disp_url) else "",
            "abs_og": (og := f"{cfg.site_url}/img/{p['id']}-og.jpg{og_ver(p)}" if has_og and not (old_og and disp_url)
                       else f"{cfg.site_url}{disp_url[len(b):]}" if disp_url else f"{cfg.site_url}/static/og-default.jpg"),
            "og_w": disp.get("w") if old_og and disp_url else 1200, "og_h": disp.get("h") if old_og and disp_url else 630,
            **self._heat(p),
            "abs_img": f"{cfg.site_url}{disp_url[len(b):]}" if disp_url else og,
            "date_str": tr_date(pub, cfg.tz),
            "date_short": tr_date(pub, cfg.tz, with_time=False),
            "iso": iso(dt),
            "mod_iso": iso(max(mod, dt)),
            "rfc822": format_datetime(dt),
            "cat_label": category_label(cat),
            "cat_seo": category_seo(cat)[0],
            "cat_color": category_color(cat),
            "cat_url": f"{b}/{cat}/",
            "abs_cat_url": f"{cfg.site_url}/{cat}/",
            "credits": list(dict.fromkeys(s["name"] for s in p.get("sources", []))),
            "minutes": reading_minutes(p.get("body", "")),
            "words": (nw := len(plain(p.get("body", "")).split())),
            "thin": is_thin(p, nw, self.seo, self.keep),
            **(media := self._media(p, short, render_body(p.get("body", "")))),
            "toc": [{"id": m.group(1), "text": re.sub("<[^>]+>", "", m.group(2))}
                    for m in re.finditer(r'<h2 id="([^"]+)">(.*?)</h2>', media["body_html"])],
            "key_points": [x for x in (p.get("carousel_points") or []) if x][:4],
            "photos": self._photos(p, short),
            "has_photo": bool(p.get("photos")),
            "updated_str": tr_date(p.get("updated_at"), cfg.tz) if p.get("updated_at") else "",
            "ekey": primary_key(p),
            "update_list": [{"date": tr_date(u.get("at"), cfg.tz), "iso": u.get("at", ""), "note": u.get("note", "")}
                            for u in reversed(p.get("updates") or []) if u.get("note")],
        }

    @staticmethod
    def _heat(p: dict) -> dict:
        """Haberin büyüklüğü: kaç ayrı yayın verdi. 4 ve üstünde kartta ve haberde görünür; haberin altında, metne kaynak
        olmayan ama aynı haberi veren yayınlar da bağlantısıyla listelenir."""
        own = {s.get("name") for s in p.get("sources") or []}
        also: dict[str, dict] = {}
        for s in p.get("coverage") or []:
            if s.get("name") and s["name"] not in own and s["name"] not in also and re.match(r"https?://", s.get("url") or ""):
                also[s["name"]] = {"name": s["name"], "url": s["url"], "title": s.get("title") or ""}
        n = outlet_count(p)
        return {"outlets_n": n if n >= 4 else 0, "also": list(also.values())[:14]}

    def _photos(self, p: dict, short: str) -> list[dict]:
        """Haberin gerçek fotoğrafları. Yerel kopyası olmayan fotoğraf kaynaktaki adresinden gösterilir."""
        cfg, b = self.cfg, self.base
        out = []
        for i, r in enumerate(p.get("photos") or []):
            local = bool(r.get("file")) and (cfg.images_dir / r["file"]).exists()
            if not local:
                # kaynağın sunucusundan gösterilen ek görseller gösterilmez: kaynak siteler başka siteden gösterimi
                # engelleyebiliyor (kırık görsel) ve bu fazlalar çoğu zaman kaynağın kendi "ilgili haber" görselleri
                continue
            out.append({
                "file": r.get("file") or "",
                "url": f"{b}/img/{r['file']}{img_ver(r)}" if local else r["src"],
                "remote": not local,
                "graphic": bool(r.get("graphic")),
                "credit": (r.get("credit") or "") + (" (arşiv)" if r.get("archive") and r.get("credit") else ""),
                "page": r.get("page") or "",
                "alt": clip(r.get("alt") or f"{short}: {r.get('credit') or 'habere ait'} fotoğrafı ({i + 1})", 125),
                "w": r.get("w") or 1600, "h": r.get("h") or 900,
            })
        return out

    @staticmethod
    def _alt(p: dict, disp: dict, short: str) -> str:
        """Görselin alt metni gösterilen görsele göre: image_alt yalnızca yapay zeka görselini anlatır (çizim tarifinden
        yazılır); gerçek fotoğrafta kaynağın kendi açıklaması (makulse) ya da haber + fotoğraf sahibi; renk zemininde
        başlık (zemin süs, okuyucuya bir şey anlatmaz)."""
        kind = disp.get("kind")
        if kind == "image":
            return clip(p.get("image_alt") or f"{short}: temsili görsel", 125)
        if kind == "photo":
            rec = next((r for r in p.get("photos") or [] if r.get("file") == disp.get("file")), {})
            a = re.sub(r"\s+", " ", str(rec.get("alt") or "")).strip()
            if 20 <= len(a) <= 125 and a.count(",") <= 2 and not re.search(r"\.(jpe?g|png|webp)\b", a, re.I):
                return a
            return clip(f"{short}: {disp.get('credit') or 'habere ait'} fotoğrafı", 125)
        return clip(short, 125)

    def _display(self, p: dict) -> dict:
        """Sitede görünen görsel — üstünde yazı yok, başlık sayfada HTML olarak durur (tek parça görünüm):
        haberin gerçek fotoğrafı; yoksa yapay zeka görseli; o da yoksa habere özel renk ağı (CSS)."""
        cfg, b = self.cfg, self.base
        img = p.get("image") or {}
        recs = [r for r in p.get("photos") or [] if r.get("file") and (cfg.images_dir / r["file"]).exists()]
        pick = None
        if img.get("source") == "photo" and img.get("photo"):
            pick = next((r for r in recs if r["file"] == img["photo"]), None)
        # Yazı basılmayacağı için düz zeminli tanıtım görselleri ve 720 px'lik fotoğraflar da olur; boş renk ağı son çare.
        # Önce gerçek fotoğraflar (en büyüğü), yoksa ekran görüntüsü / grafik (kırpılmadan, sığdırılarak).
        if pick is None:
            big = sorted((r for r in recs if (r.get("w") or 0) >= 600),
                         key=lambda r: (bool(r.get("graphic")), is_portrait(r), -(r.get("w") or 0)))
            pick = big[0] if big else None
        if pick:
            # ekran görüntüsü ve dikey görsel kırpılmaz: bütünüyle, arkasında kendi bulanık hâliyle gösterilir;
            # kenarları düz renkse (beyaz zeminli ürün fotoğrafı) arkası o renk olur
            fit = bool(pick.get("graphic")) or is_portrait(pick)
            return {"kind": "photo", "file": pick["file"], "url": f"{b}/img/{pick['file']}{img_ver(pick)}", "w": pick.get("w") or 1600,
                    "h": pick.get("h") or 900, "credit": pick.get("credit") or "", "page": pick.get("page") or "",
                    "focus": p.get("photo_focus") or "50% 40%", "fit": fit,
                    "edge": plain_edge(cfg.images_dir / pick["file"]) if fit else None}
        if img.get("source") in ("ai", "fallback") and (cfg.images_dir / f"{p['id']}.webp").exists():
            return {"kind": "image", "file": f"{p['id']}.webp", "url": f"{b}/img/{p['id']}.webp", "w": 1280, "h": 960,
                    "credit": "", "page": "", "focus": "50% 50%"}
        art = f"{p['id']}-editorial.webp"
        if p.get("editorial_art") and (cfg.images_dir / art).exists():
            return {"kind": "editorial", "file": art, "url": f"{b}/img/{art}", "w": 960, "h": 620,
                    "credit": "", "page": "", "focus": "50% 50%"}
        style, base = art_style(p)
        return {"kind": "art", "style": style, "base": base, "url": ""}

    def _media(self, p: dict, short: str, body_html: str) -> dict:
        """Ana görsel (yazısız) + metnin içine paragraf paragraf yerleşen fotoğraflar + sona kalanlar için galeri.

        Ana görselde kullanılan fotoğraf tekrar gösterilmez."""
        ph = self._photos(p, short)
        disp = self._display(p)
        cover = next((x for x in ph if x["file"] and x["file"] == disp.get("file")), None)
        rest = [x for x in ph if x is not cover]
        good = [x for x in rest if not x["graphic"]]
        graphics = [x for x in rest if x["graphic"]]
        body_html, left = inline_figures(body_html, good + graphics)
        return {"body_html": body_html, "cover_photo": cover, "slides": left}

    def _redirect(self, rel: str, target: str, title: str) -> None:
        """GitHub Pages'te sunucu yönlendirmesi yok: anında yenileme + kanonik adres (Google bunu kalıcı yönlendirme sayar)."""
        if (self.cfg.out_dir / rel).exists():
            return
        t = htmlmod.escape(target, quote=True)
        name = htmlmod.escape(title or "Smarity")
        self._write(rel, f'<!doctype html><html lang="tr"><head><meta charset="utf-8"><title>{name}</title>'
                         f'<link rel="canonical" href="{t}"><meta http-equiv="refresh" content="0; url={t}">'
                         f'<script src="{self.base}/static/go.js"></script></head>'
                         f'<body><a href="{t}">{name}</a></body></html>')

    def _write(self, rel: str, content: str) -> None:
        path = self.cfg.out_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    @staticmethod
    def _home(posts: list[dict], n_feat: int, max_per_cat: int = 3) -> dict:
        """Ana sayfa seçkisi. Her onaylanan haber ana sayfaya çıkmaz: en dikkat çekiciler (ilgi × tazelik) seçilir,
        bir haber sayfada yalnızca bir kez görünür. Tüm haberler kategori ve "Tüm haberler" sayfalarında durur.
        Vitrin dengeli olur: manşette bir kategoriden en fazla max_per_cat, "Öne çıkanlar"da en fazla 2 haber
        (ör. otomobil fuarı günü manşet otomobil haberiyle dolmaz)."""
        visible = [p for p in posts if p["hot"] >= 0]
        ranked = sorted(visible, key=lambda p: -p["hot"])

        def within(pool: list[dict], hours: float) -> list[dict]:
            # ana sayfada eski haber durmaz: yayın ya da son güncelleme bu kadar saat içinde olmalı (sabitlenen her zaman)
            return [p for p in pool if p["hot"] >= 100 or news_age(p) <= hours]
        fresh = within(ranked, 48)
        fresh += [p for p in within(ranked, 72) if p not in fresh]
        # Vitrinde (manşet + öne çıkanlar) her şirketten tek haber: aynı şirketin ikinci haberi aşağıdaki listelerde kalır
        used: set[str] = set()

        def pick(pool: list[dict], n: int, shown: set[str], cap: int) -> list[dict]:
            out: list[dict] = []
            per_cat: Counter = Counter()
            # 2: şirket + kategori sınırı · 1: yalnızca şirket sınırı · 0: yer kalırsa sınırsız (az haberli günler)
            for level in (2, 1, 0):
                for p in pool:
                    if len(out) >= n:
                        return out
                    if p["id"] in shown or p in out:
                        continue
                    if level >= 1 and p["ekey"] and p["ekey"] in used:
                        continue
                    if level == 2 and cap and p["hot"] < 100 and per_cat[p.get("category")] >= cap:
                        continue
                    out.append(p)
                    per_cat[p.get("category")] += 1
                    if p["ekey"]:
                        used.add(p["ekey"])
            return out
        def photo_first(pool: list[dict]) -> list[dict]:
            # vitrin (manşet, öne çıkanlar) fotoğraflı haberlerle dolar; fotoğrafsız haber yalnızca yer kalırsa girer
            has = [p for p in pool if (p.get("disp") or {}).get("kind", "photo") != "art"]
            return has + [p for p in pool if p not in has]
        featured = pick(photo_first(fresh), n_feat, set(), max_per_cat)
        shown = {p["id"] for p in featured}
        # kartlarda yayın tarihi yazar: manşet dışındaki bölümlerde yaş, güncelleme değil yayın zamanından sayılır
        top = pick(photo_first([p for p in ranked if p["hot"] >= 100 or hours_since(p.get("published_at")) <= 72]),
                   6, shown, min(2, max_per_cat) if max_per_cat else 0)
        shown |= {p["id"] for p in top}
        latest = [p for p in visible if p["id"] not in shown and hours_since(p.get("published_at")) <= 48][:6]
        shown |= {p["id"] for p in latest}
        # "Kaçırmış olabilirsin": son üç günün ilgi çekici haberlerinden her ziyarette farklı dördü (tarayıcıda seçilir)
        pool = sorted((p for p in visible if p["id"] not in shown and hours_since(p.get("published_at")) <= 72),
                      key=lambda p: (-(p.get("appeal") or 5), -p["ts"]))[:16]
        return {"featured": featured, "top": top, "latest": latest, "discover": pool, "shown": shown,
                "ranked": ranked}

    @staticmethod
    def _related_index(posts: list[dict]):
        """İlgili haberler: ortak konu sayısı × 2 + aynı kategori, eşitlikte yeni olan önce. Konudan habere dizin kurulur;
        her haber için bütün arşiv sıralanmaz (2.300 haberde site üretimi dakikalarca sürüyordu)."""
        pos = {p["id"]: i for i, p in enumerate(posts)}
        tags = {p["id"]: {t["slug"] for t in p["tag_list"]} for p in posts}
        by_tag: dict[str, list[dict]] = {}
        by_cat: dict[str, list[dict]] = {}
        for p in posts:
            by_cat.setdefault(p["category"], []).append(p)
            for t in tags[p["id"]]:
                by_tag.setdefault(t, []).append(p)

        def related(p: dict, n: int) -> list[dict]:
            mine = tags[p["id"]]
            cand = {q["id"]: q for t in mine for q in by_tag[t]}
            for q in by_cat[p["category"]][:n + 1] + posts[:n + 1]:
                cand[q["id"]] = q
            cand.pop(p["id"], None)
            return heapq.nsmallest(n, cand.values(), key=lambda q: (
                -(len(mine & tags[q["id"]]) * 2 + (q["category"] == p["category"])), pos[q["id"]]))
        return related

    def build(self) -> int:
        cfg, b = self.cfg, self.base
        seo = cfg.raw.get("seo") or {}
        out = cfg.out_dir
        if out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True)
        store = Store(cfg)
        posts = [self._post_view(p) for p in store.posts()]
        counts = Counter(p["category"] for p in posts)
        latest_by_cat: dict[str, str] = {}
        for p in posts:
            latest_by_cat.setdefault(p["category"], p["mod_iso"])
        cats = [{"slug": k, "label": v[0], "color": v[1], "count": counts.get(k, 0),
                 "seo_title": category_seo(k)[0], "intro": category_seo(k)[1],
                 "url": f"{b}/{k}/", "abs_url": f"{cfg.site_url}/{k}/", "lastmod": latest_by_cat.get(k)}
                for k, v in CATEGORIES.items()]

        # etiketler (konular)
        tag_posts: dict[str, list[dict]] = {}
        tag_label: dict[str, Counter] = {}
        for p in posts:
            for t in p["tag_list"]:
                tag_posts.setdefault(t["slug"], []).append(p)
                tag_label.setdefault(t["slug"], Counter())[t["label"]] += 1
        tags = sorted(({"slug": s, "label": tag_label[s].most_common(1)[0][0], "count": len(ps),
                        "idx_count": sum(1 for q in ps if not q["thin"]),
                        "url": f"{b}/etiket/{s}/", "lastmod": ps[0]["mod_iso"]}
                       for s, ps in tag_posts.items()), key=lambda t: (-t["count"], t["label"].lower()))
        for p in posts:   # tek haberlik konu sayfası noindex: haberden ona bağlantı verilmez (Google boşuna taramasın)
            for t in p["tag_list"]:
                t["linked"] = len(tag_posts.get(t["slug"], [])) >= 2

        now_l = local(now_utc(), cfg.tz)
        key = indexnow_key(cfg.site_url)
        site = {
            **cfg.site,
            "base": b,
            "url": cfg.site_url,
            "year": now_l.year,
            # Instagram hesabı: ayarda yazılı değilse bağlanan hesaptan (data/instagram.json) alınır
            "instagram": cfg.site.get("instagram") or (store.ig.get("username") if cfg.instagram_token else ""),
            "categories": cats,
            "nav_categories": [c for c in cats if c["count"] > 0] or cats[:6],
            "top_tags": [t for t in tags if t["count"] >= 2][:14],
            "built": tr_date(now_utc(), cfg.tz),
            "built_iso": iso(now_utc()),
            "today_count": sum(1 for p in posts if (local(p["published_at"], cfg.tz) or now_l).date() == now_l.date()),
            "og_image": f"{cfg.site_url}/static/og-default.jpg",
            "logo": f"{cfg.site_url}/static/logo.png",
            "logo_svg": f"{b}/static/logo.svg" if (ROOT / "static" / "logo.svg").exists() else "",
            "asset_v": ASSET_V,
            "home_h1": seo.get("home_h1") or "Teknoloji haberleri",
            "today_str": f"{tr_date(now_utc(), cfg.tz, with_time=False)}, "
                         f"{['Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar'][now_l.weekday()]}",
            "home_title": seo.get("home_title") or f"{cfg.site.get('name')}: {cfg.site.get('tagline')}",
            "home_description": seo.get("home_description") or cfg.site.get("description", ""),
            "verify": {k: seo.get(k) for k in ("google_site_verification", "bing_site_verification", "yandex_verification")},
            # arama: dizin yalnızca arama açılınca yüklenir; sürüm en yeni haberle değişir (eski dizin önbellekte kalmasın)
            "search_url": f"{b}/ara/",
            "search_index": f"{b}/api/search.json?v={max((p['ts'] for p in posts), default=0)}",
            # ziyaretçi istatistiği: Cloudflare Web Analytics (çerezsiz); belirteç Cloudflare panelinden alınır
            "cf_analytics": str(((cfg.raw.get("analytics") or {}).get("cloudflare_token") or "")).strip(),
        }
        site["follow"] = follow_links(site)
        # reklam altyapısı: varsayılan kapalı. Açılınca (ads.enabled + AdSense yayıncı numarası) yerler ayrılmış olarak gelir
        ads = cfg.raw.get("ads") or {}
        client = str(ads.get("client") or "").strip()
        site["ads"] = ({"client": client, "slots": ads.get("slots") or {}}
                       if ads.get("enabled") and re.fullmatch(r"ca-pub-\d{10,20}", client) else None)
        legal = {k: str(v).strip() for k, v in (cfg.raw.get("legal") or {}).items() if v}
        ctx = {"site": site, "legal": legal}
        # sürekli güncel rehberler: ilgili haberlerin altında rehbere bağlantı çıkar (eski aylık listeden güncel olana)
        by_id = {p["id"]: p for p in posts}
        guides = [self._guide_view(g, by_id) for g in load_guides(cfg)]
        site["has_guides"] = bool(guides)
        for p in posts:
            p["guide"] = next((g for g in guides if guide_matches(g["spec"], p)), None)

        # statik dosyalar, logo ve görseller
        shutil.copytree(ROOT / "static", out / "static")
        # Marka görselleri static/ klasöründe hazır gelir; yoksa basit bir simge üretilir.
        for name, size, dark in (("logo.png", 512, False), ("apple-touch-icon.png", 180, True)):
            if not (ROOT / "static" / name).exists():
                try:
                    make_logo(out / "static" / name, size, dark=dark)
                except Exception as e:  # noqa: BLE001
                    log.warning("Logo üretilemedi: %s", e)
        (out / "img").mkdir()
        for p in posts:
            # yazılı kapak ({id}.webp) sitede kullanılmaz (paylaşım görseli -og.jpg ayrı); yalnızca görünen görsel kopyalanır
            names = [p["disp"]["file"]] if p["disp"].get("file") else []
            names += [p["og_file"]] if p["og_file"] else []
            names += [ph["file"] for ph in p.get("photos") or [] if ph.get("file") and not ph.get("remote")]
            for name in dict.fromkeys(names):
                src = cfg.images_dir / name
                if src.exists():
                    shutil.copy2(src, out / "img" / name)

        # ana sayfa: seçki (manşet, öne çıkanlar, son dakika, kaçırmış olabilirsin, kategori şeritleri)
        n_feat = int((cfg.raw.get("home") or {}).get("featured_count") or seo.get("featured_count", 5) or 5)
        home = self._home(posts, n_feat, int((cfg.raw.get("home") or {}).get("max_per_category", 3) or 0))
        featured = home["featured"]
        for p in featured:   # manşette tek, sakin bir zemin: görselden renk alınmaz (her slaytta başka renk olmasın)
            p["slide_bg"], p["slide_dark"] = "", False
        shown = set(home["shown"])
        rails = []
        for c in sorted(cats, key=lambda c: -c["count"]):
            cp = [p for p in home["ranked"] if p["category"] == c["slug"] and p["id"] not in shown
                  and hours_since(p.get("published_at")) <= 72][:8]
            if len(cp) >= 3 and len(rails) < 3:
                rails.append({"cat": c, "posts": cp})
        per = int(cfg.site.get("posts_per_page", 18))
        pages = max(1, (len(posts) + per - 1) // per)
        self._write("index.html", self.env.get_template("index.html").render(
            **ctx, featured=featured, top=home["top"], latest=home["latest"], discover=home["discover"],
            rails=rails, tags=site["top_tags"], markets=markets_view(store.state), guides=guides[:8],
            latest_iso=max((q["iso"] for q in posts), default=site["built_iso"]),
            latest_str=tr_date(max((q.get("published_at") or "" for q in posts), default=None), cfg.tz),
            all_url=f"{b}/haberler/", canonical=cfg.site_url + "/"))
        # tüm haberler (kronolojik, sayfalı): /haberler/, /haberler/sayfa/2/ …
        for n in range(1, pages + 1):
            chunk = posts[(n - 1) * per:n * per]
            url = lambda k: f"{b}/haberler/" if k == 1 else f"{b}/haberler/sayfa/{k}/"  # noqa: E731
            rel = "haberler/index.html" if n == 1 else f"haberler/sayfa/{n}/index.html"
            self._write(rel, self.env.get_template("archive.html").render(
                **ctx, posts=chunk, page=n, pages=pages, total=len(posts),
                prev_url=url(n - 1) if n > 1 else None, next_url=url(n + 1) if n < pages else None,
                canonical=cfg.site_url + url(n)[len(b):], noindex=n > 1))
        # eski arşiv adresleri (/sayfa/N/) yeni sayfalara yönlenir
        for n in range(2, pages + 2):
            target = f"{cfg.site_url}/haberler/" if n - 1 <= 1 else f"{cfg.site_url}/haberler/sayfa/{n - 1}/"
            self._write(f"sayfa/{n}/index.html",
                        f'<!doctype html><meta charset="utf-8"><title>Tüm haberler</title><meta name="robots" content="noindex">'
                        f'<link rel="canonical" href="{target}"><meta http-equiv="refresh" content="0; url={target}">'
                        f'<a href="{target}">Tüm haberler</a>')

        # haber sayfaları
        related_of = self._related_index(posts)
        for p in posts:
            related = related_of(p, 8)
            # sıradaki haber: aynı kategoriden en dikkat çekici güncel haber, yoksa genel seçkiden
            pool = [q for q in home["ranked"][:24] if q["id"] != p["id"]]
            nxt = next((q for q in pool if q["category"] == p["category"]), pool[0] if pool else None)
            related = [q for q in related if not nxt or q["id"] != nxt["id"]]
            self._write(f"{p['path']}/index.html", self.env.get_template("article.html").render(
                **ctx, post=p, related=related, next_post=nxt, canonical=p["abs_url"], noindex=p["thin"]))
            # eski adres (/haber/slug/) yeni adrese yönlenir
            self._redirect(f"haber/{p['slug']}/index.html", p["abs_url"], p["title"])
            for old in p.get("old_paths") or []:
                if old != p["path"]:
                    self._redirect(f"{old}/index.html", p["abs_url"], p["title"])

        # kategoriler: /teknoloji/ ; yıl ve ay adresleri (/teknoloji/2026/10/) kategori sayfasına yönlenir
        months: set[str] = set()
        for p in posts:
            parts = p["path"].split("/")
            if len(parts) == 4:
                months |= {"/".join(parts[:2]), "/".join(parts[:3])}
        per_list = int(cfg.site.get("posts_per_list", 36) or 36)

        def paged(rel: str, rows: list[dict], tpl: str, noindex: bool, limit: int = 0, **kw) -> None:
            """Kategori / konu listesi sayfa sayfa yazılır; 2. sayfadan sonrası dizine eklenmez (yalnızca liste)."""
            rows = rows[:limit] if limit else rows
            n_pages = max(1, (len(rows) + per_list - 1) // per_list)
            at = lambda k: f"{b}/{rel}/" if k == 1 else f"{b}/{rel}/sayfa/{k}/"  # noqa: E731
            for n in range(1, n_pages + 1):
                self._write(f"{rel}/index.html" if n == 1 else f"{rel}/sayfa/{n}/index.html",
                            self.env.get_template(tpl).render(
                                **ctx, **kw, posts=rows[(n - 1) * per_list:n * per_list], page=n, pages=n_pages,
                                prev_url=at(n - 1) if n > 1 else None, next_url=at(n + 1) if n < n_pages else None,
                                canonical=cfg.site_url + at(n)[len(b):], noindex=noindex or n > 1))
        for c in cats:
            cp = [p for p in posts if p["category"] == c["slug"]]
            paged(c["slug"], cp, "category.html", not cp, cat=c, active_cat=c["slug"],
                  guides=[g for g in guides if g.get("category") == c["slug"]])
            self._redirect(f"kategori/{c['slug']}/index.html", c["abs_url"], c["seo_title"])
        for m in sorted(months):
            cat = m.split("/")[0]
            if cat in CATEGORIES:
                self._redirect(f"{m}/index.html", f"{cfg.site_url}/{cat}/", category_seo(cat)[0])

        # konu (etiket) sayfaları: az haberli konular dizine eklenmez (ince içerik); tek haberlik konunun sayfası üretilmez
        # (hiçbir yerden bağlantı almıyordu, 2.000 boş sayfa demekti)
        tag_min = int(seo.get("tag_min_posts", 5) or 5)
        for t in tags:
            if t["count"] >= 2:
                paged(f"etiket/{t['slug']}", tag_posts[t["slug"]], "tag.html", t["idx_count"] < tag_min, limit=360, tag=t,
                      guides=[g for g in guides if any(tag_slug(m) == t["slug"] for m in g["spec"].get("match") or [])])

        for g in guides:
            self._write(f"rehber/{g['slug']}/index.html", self.env.get_template("guide.html").render(
                **ctx, guide=g, others=[x for x in guides if x["slug"] != g["slug"]], canonical=g["abs_url"]))
        if guides:
            self._write("rehber/index.html", self.env.get_template("guides.html").render(
                **ctx, guides=guides, canonical=f"{cfg.site_url}/rehber/"))

        # Hakkında: rakamlar site her üretildiğinde güncel verilerden hesaplanır (elle yazılmış, eskiyen sayı yok)
        first = min((q.get("published_at") or "" for q in posts if q.get("published_at")), default="")
        src_tr = [s for s in cfg.sources if s.get("name") in TR_SOURCES]
        about = {"posts": len(posts), "sources": len(cfg.sources), "sources_tr": len(src_tr),
                 "sources_official": sum(1 for s in cfg.sources if s.get("kind") == "official"),
                 "since": tr_date(first, cfg.tz, with_time=False) if first else "",
                 "updated": sum(1 for q in posts if q.get("update_list")),
                 "claims": sum(1 for q in posts if "iddia" in (q.get("flags") or []))}
        self._write("hakkinda/index.html", self.env.get_template("about.html").render(
            **ctx, canonical=f"{cfg.site_url}/hakkinda/", about=about,
            sources=[s for s in cfg.sources if s.get("kind") != "official"],
            official=[s for s in cfg.sources if s.get("kind") == "official"]))
        self._write("gizlilik/index.html", self.env.get_template("privacy.html").render(
            **ctx, canonical=f"{cfg.site_url}/gizlilik/"))
        self._write("iletisim/index.html", self.env.get_template("contact.html").render(
            **ctx, canonical=f"{cfg.site_url}/iletisim/"))
        # Instagram profilindeki bağlantı: Instagram'da paylaşılan haberler (yeniden eskiye)
        ig_posts = sorted((p for p in posts if (p.get("ig") or {}).get("at")), key=lambda p: p["ig"]["at"], reverse=True)
        self._write("instagram/index.html", self.env.get_template("instagram.html").render(
            **ctx, posts=ig_posts[:36], canonical=f"{cfg.site_url}/instagram/", noindex=True))
        self._write("404.html", self.env.get_template("404.html").render(
            **ctx, latest=posts[:3], canonical=cfg.site_url + "/", noindex=True))
        # arama sayfası (/ara/?q=…) ve tarayıcıda aranan haber dizini
        self._write("ara/index.html", self.env.get_template("search.html").render(
            **ctx, canonical=f"{cfg.site_url}/ara/", noindex=True, search_page=True))
        self._write("api/search.json", json.dumps([{
            "t": p["title"], "u": p["url"], "c": p["cat_label"], "o": p["cat_color"], "d": p["date_short"], "ts": p["ts"],
            "s": clip(p.get("summary") or "", 200),
            "g": " ".join(dict.fromkeys([t["label"] for t in p["tag_list"]] + list(p.get("entities") or []))),
            "i": p["disp"].get("url") if p["disp"].get("kind") in ("photo", "image") else "",
        } for p in posts], ensure_ascii=False, separators=(",", ":")))
        # eski adresler için kalıcı (301) yönlendirme listesi: Cloudflare → Bulk Redirects listesine yüklenir
        # (sayfa içi yönlendirmeler de durur; Cloudflare önde olduğunda Google gerçek 301 görür)
        host = cfg.site_url.split("://", 1)[-1].rstrip("/")
        rows, seen = [], set()
        for p in posts:
            for old in [f"haber/{p['slug']}", *(p.get("old_paths") or [])]:
                old = old.strip("/")
                src = f"{host}/{old}/"
                if old and old != p["path"] and src not in seen:
                    seen.add(src)
                    rows.append(f"{src},{p['abs_url']},301,TRUE,FALSE,FALSE,FALSE")
        self._write("api/redirects.csv", "\n".join(sorted(rows)) + "\n")

        # besleme, site haritaları, robots, IndexNow anahtarı, json
        self._write("feed.xml", self.env.get_template("feed.xml").render(
            **ctx, posts=posts[:40], now_rfc=format_datetime(now_utc())))
        self._write("sitemap.xml", self.env.get_template("sitemap.xml").render(
            **ctx, posts=[p for p in posts if not p["thin"]], cats=[c for c in cats if c["count"]],
            tags=[t for t in tags if t["idx_count"] >= tag_min], pages=pages, guides=guides))
        # reklam ağının istediği yetkili satıcı dosyası: yalnızca reklam açıksa ve yayıncı numarası yazılıysa
        if site["ads"]:
            self._write("ads.txt", f"google.com, {site['ads']['client'].removeprefix('ca-')}, DIRECT, f08c47fec0942fa0\n")
        # ana ekrana eklenebilir site (PWA bildirimi)
        self._write("manifest.webmanifest", json.dumps({
            "name": cfg.site.get("name", "Smarity"), "short_name": cfg.site.get("name", "Smarity"),
            "description": cfg.site.get("tagline", ""), "lang": "tr", "start_url": f"{b}/?kaynak=uygulama",
            "scope": f"{b}/", "display": "standalone", "background_color": "#FFFFFF", "theme_color": "#FFFFFF",
            "icons": [{"src": f"{b}/static/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
                      {"src": f"{b}/static/logo.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}]},
            ensure_ascii=False, indent=1))
        news = [p for p in posts if hours_since(p.get("published_at")) <= 48 and not p["thin"]][:1000]
        self._write("news-sitemap.xml", self.env.get_template("news-sitemap.xml").render(**ctx, posts=news))
        self._write("robots.txt", "User-agent: *\nAllow: /\nDisallow: /api/\n\n"
                                  f"Sitemap: {cfg.site_url}/sitemap.xml\nSitemap: {cfg.site_url}/news-sitemap.xml\n")
        self._write(f"{key}.txt", key)
        latest_json = [{"id": p["id"], "title": p["title"], "summary": p["summary"], "url": p["abs_url"],
                        "image": p["abs_img"], "og_image": p["abs_og"], "category": p["category"],
                        "published_at": p["published_at"],
                        "sources": [{"name": s["name"], "url": s["url"]} for s in p.get("sources", [])]}
                       for p in posts[:50]]
        self._write("api/latest.json", json.dumps(latest_json, ensure_ascii=False, indent=1))
        (out / ".nojekyll").write_text("")
        log.info("Site üretildi: %d haber, %d sayfa, %d konu → %s", len(posts), pages, len(tags), out)
        return len(posts)

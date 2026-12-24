"""Haber fotoğrafları: şirketin resmi görselleri ya da kaynak haberin görselleri, kredisiyle.

Sıra: resmi kaynak (şirketin kendi duyurusu) → diğer kaynaklar. Her kaynağın sayfasından
paylaşım görseli (og:image), yapılandırılmış veri görseli ve metin içindeki büyük fotoğraflar alınır.
Küçük/logo/ikon görseller ve aynı fotoğrafın farklı boyutları elenir.

Her fotoğraf "fotoğraf" ya da "grafik" (ekran görüntüsü, tablo, belge) diye sınıflanır: kapakta yalnızca
gerçek fotoğraf kullanılır, grafikler haberin içine yerleşir. Paylaşım görsellerine yazı basan kaynaklar
(ayarlarda photo_cover: false) için yalnızca haber metnindeki fotoğraflar alınır.
Hak sahibi talep ederse fotoğraflar Telegram'dan tek tuşla kaldırılır.
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit, urlunsplit

import requests
from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

# Küçük dosyada dev çözünürlük ("sıkıştırma bombası") belleği doldurmasın: 40 MP üstü uyarı, 80 MP üstü reddedilir
Image.MAX_IMAGE_PIXELS = 40_000_000

from .extract import UA, fetch_html
from .util import log

MAX_BYTES = 15_000_000
MAX_SIDE = 2400        # bellekte tutulan en büyük kenar (sitede en çok 1600 px kullanılır)
MIN_W, MIN_H = 600, 320
FULL_W = 1200          # bundan küçük gelen görselin özgün boyutu aranır
HERO_W = 1000          # manşet / kapak için en az genişlik (daha küçükler büyük ekranda yumuşak görünür)
SHARP_MIN = 19.5       # netlik eşiği: altı bulanık (videodan alınmış kare, büyütülmüş küçük görsel)
SHARP_BAD = 12.0       # bunun altı belirgin biçimde bulanık: başka seçenek varsa hiç kullanılmaz
BAD_URL = re.compile(
    r"(logo|icon|favicon|sprite|avatar|gravatar|/authors?/|profile[-_]?(pic|photo|image)|placeholder|blank\.|"
    r"pixel|spacer|badge|emoji|/ads?/|advert|doubleclick|banner-ad|/share|social[-_]|newsletter|"
    r"default[-_]?(image|og|thumb)|fallback|wp-content/plugins|gstatic\.com/images/branding)", re.I)
BAD_EXT = (".svg", ".gif", ".ico", ".bmp")
SIZE_SUFFIX = re.compile(r"-\d{2,4}x\d{2,4}(?=\.\w{3,4}$)")
RESIZE_KEYS = {"w", "h", "width", "height", "resize", "fit", "quality", "q", "crop", "strip", "ssl", "format", "auto"}
LD_TYPES = {"newsarticle", "article", "blogposting", "reportagenewsarticle", "product", "webpage", "report",
            "techarticle", "analysisnewsarticle"}


# ── adaylar ───────────────────────────────────────────────
def _abs(u: str, base: str) -> str:
    u = (u or "").strip().split(" ")[0]
    if not u or u.startswith("data:"):
        return ""
    u = urljoin(base, u)
    if u.startswith("//"):
        u = "https:" + u
    if u.startswith("http://"):
        u = "https://" + u[7:]
    return u if u.startswith("https://") else ""


def _key(u: str) -> str:
    """Aynı fotoğrafın farklı boyut/parametre sürümlerini birleştirmek için anahtar."""
    p = urlsplit(u)
    path = SIZE_SUFFIX.sub("", p.path.lower())
    q = "&".join(x for x in p.query.split("&") if x and x.split("=")[0].lower() not in RESIZE_KEYS)
    return urlunsplit(("", p.netloc.lower(), path, q, ""))


# Sitelerin sayfada gösterdiği küçültülmüş kopya → aynı fotoğrafın özgün boyutu
def originals(u: str) -> list[str]:
    """Aynı görselin daha büyük olması beklenen adresleri (en olasıdan başlayarak). Bilinmeyen adreste boş liste."""
    p = urlsplit(u)
    host, path = p.netloc.lower(), p.path
    out: list[str] = []
    if "donanimhaber.com" in host:                      # sayfada 720 px; "Tam Boyutta Gör" bağlantısı: /haber/ID/src/…
        inner = parse_qs(p.query).get("path", [""])[0] if "cache" in path else u
        m = re.match(r"(https?://[^?]+/haber/\d+)/(?!src/)([^/?]+\.\w{3,4})", inner)
        if m:
            out.append(f"{m.group(1)}/src/{m.group(2)}".replace("http://", "https://", 1))
    elif host.endswith("webtekno.com"):
        out.append(re.sub(r"-\d{2,4}x(?:auto|\d{2,4})(?=\.\w{3,4}$)", "-1200xauto", u))
    elif host.endswith("aa.com.tr"):
        out.append(re.sub(r"/thumbs_[a-z]_[a-z]_", "/", u))
    elif host.endswith("gsmarena.com"):
        out.append(re.sub(r"/-\d*x?\d+(?:x\d+)?(?:w\d+)?/", "/", u))
    elif host.endswith("gnwcdn.com"):
        out.append(re.sub(r"([?&]width=)\d+", r"\g<1>1600", u))
    elif SIZE_SUFFIX.search(path):                       # WordPress: foto-660x371.jpg → foto.jpg
        out.append(urlunsplit((p.scheme, p.netloc, SIZE_SUFFIX.sub("", path), "", "")))
    elif re.search(r"(?:^|&)(?:w|width|resize|fit)=", p.query) and "/wp-content/" in path:
        out.append(urlunsplit((p.scheme, p.netloc, path, "", "")))
    return [x for x in dict.fromkeys(out) if x and x != u]


def file_label(src: str, alt: str = "") -> str:
    """Fotoğraf editörüne ipucu: dosya adı (çoğu zaman modelin adını taşır) ve kısa açıklama."""
    name = re.sub(r"\.\w{3,5}$", "", unquote(urlsplit(src or "").path.rsplit("/", 1)[-1]))
    name = name if re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]{3}", name) and not re.fullmatch(r"[\w]{18,}", name) else ""
    return " / ".join(x for x in (name[:70], (alt or "").strip()[:60]) if x)


_MODEL = re.compile(r"([a-zçğıöşü]{2,})[ _-]?(\d{1,4}[a-z]?)(?![a-z0-9])")


def other_model(title: str, label: str) -> bool:
    """Dosya adı / açıklama, başlıktaki ürünün başka bir modelini mi söylüyor? ("Galaxy Fit 4" haberinde galaxy-fit-3-….jpg)"""
    norm = lambda s: re.sub(r"[()\[\]+%.,:;'’\"]+", " ", (s or "").lower()).replace("_", " ").replace("-", " ")  # noqa: E731
    want: dict[str, set[str]] = {}
    for w, n in _MODEL.findall(re.sub(r" +", " ", norm(title))):
        want.setdefault(w, set()).add(n)
    have = _MODEL.findall(re.sub(r" +", " ", norm(label)))
    if any(n in want.get(w, ()) for w, n in have):
        return False
    return any(w in want and n not in want[w] for w, n in have)


def _largest_src(srcset: str) -> tuple[str, int]:
    best, bw = "", -1
    for part in (srcset or "").split(","):
        bits = part.strip().split()
        if not bits:
            continue
        w = 0
        if len(bits) > 1:
            m = re.match(r"(\d+(?:\.\d+)?)([wx])", bits[1])
            if m:
                w = int(float(m.group(1)) * (1 if m.group(2) == "w" else 1000))
        if w > bw:
            best, bw = bits[0], w
    return best, max(bw, 0)


def _ld_images(obj, out: list[str]) -> None:
    if isinstance(obj, list):
        for x in obj:
            _ld_images(x, out)
        return
    if not isinstance(obj, dict):
        return
    if "@graph" in obj:
        _ld_images(obj["@graph"], out)
    t = obj.get("@type")
    types = {str(x).lower() for x in (t if isinstance(t, list) else [t])}
    if types & LD_TYPES:
        img = obj.get("image") or obj.get("thumbnailUrl")
        for it in (img if isinstance(img, list) else [img]):
            if isinstance(it, str):
                out.append(it)
            elif isinstance(it, dict):
                out.append(it.get("url") or it.get("contentUrl") or "")


# reklam / alışveriş / öneri bloklarının sınıf adlarında geçen sözcükler (bu blokların içindeki görseller habere ait değil)
BAD_BLOCK = {"ad", "ads", "advert", "adverts", "advertisement", "adsbygoogle", "reklam", "banner", "sponsor", "sponsored",
             "promo", "promotion", "affiliate", "commerce", "ecommerce", "shop", "shopping", "product", "products", "deal",
             "deals", "kampanya", "campaign", "teaser", "outbrain", "taboola", "related", "recommended", "recommend",
             "popular", "trending", "widget", "newsletter", "author", "avatar", "share", "comments", "subscribe", "firsat",
             "alisveris", "indirim", "partner", "native"}


def _bad_block(el, stop=None) -> bool:
    """Görsel, haber metninin içindeki bir reklam / alışveriş / öneri bloğunda mı? (metin kökünün üstüne bakılmaz)"""
    for anc in [el, *el.parents]:
        if anc is stop or getattr(anc, "name", None) in (None, "[document]", "body", "html"):
            break
        names = " ".join([*(anc.get("class") or []), anc.get("id") or "", anc.get("data-ad") and "ad" or ""]).lower()
        if set(re.split(r"[^a-z0-9]+", names)) & BAD_BLOCK:
            return True
    return False


def _foreign_link(el, base_url: str) -> bool:
    """Görsel başka bir siteye giden bir bağlantının içindeyse (alışveriş / reklam bağlantısı) habere ait değildir."""
    a = el.find_parent("a")
    href = (a.get("href") or "") if a else ""
    if not href.startswith("http") or re.search(r"\.(jpe?g|png|webp|avif)(\?|$)", href, re.I):
        return False
    host = lambda u: ".".join(urlsplit(u).netloc.lower().split(".")[-2:])  # noqa: E731
    return host(href) != host(base_url)


def candidates(html: str, base_url: str, limit: int = 48) -> list[dict]:
    """Sayfadaki fotoğraf adayları: paylaşım görseli, yapılandırılmış veri, metin içi fotoğraflar."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    out: list[dict] = []
    seen: set[str] = set()

    def add(u: str, kind: str, alt: str = "", w: int = 0) -> None:
        u = _abs(u, base_url)
        if not u:
            return
        low = urlsplit(u).path.lower()
        if low.endswith(BAD_EXT) or BAD_URL.search(u):
            return
        if w and w < 400:
            return
        k = _key(u)
        if k in seen:
            return
        seen.add(k)
        out.append({"url": u, "kind": kind, "alt": (alt or "").strip()[:160]})

    metas = [("property", "og:image:secure_url"), ("property", "og:image"), ("property", "og:image:url"),
             ("name", "twitter:image"), ("name", "twitter:image:src"), ("property", "twitter:image")]
    og_alt = ""
    tag = soup.find("meta", attrs={"property": "og:image:alt"})
    if tag:
        og_alt = tag.get("content") or ""
    for attr, val in metas:
        for tag in soup.find_all("meta", attrs={attr: val}):
            add(tag.get("content") or "", "og", og_alt)
    for s in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(s.string or s.get_text() or "")
        except (ValueError, TypeError):
            continue
        found: list[str] = []
        _ld_images(data, found)
        for u in found:
            add(u, "ld")

    root = (soup.find(attrs={"itemprop": "articleBody"}) or soup.find("article")
            or soup.find(class_=re.compile(r"(entry|post|article|story)[-_]?(content|body)", re.I))
            or soup.find("main") or soup.body)
    if root is not None:
        for bad in root.find_all(["header", "footer", "nav", "aside", "form"]):
            bad.decompose()
        for img in root.find_all(["img", "source"]):
            if _bad_block(img, root) or _foreign_link(img, base_url):
                continue
            srcset = img.get("data-srcset") or img.get("srcset") or img.get("data-lazy-srcset") or ""
            u, sw = _largest_src(srcset)
            if not u:
                u = (img.get("data-src") or img.get("data-lazy-src") or img.get("data-original")
                     or img.get("data-full-url") or img.get("src") or "")
            try:
                w = int(str(img.get("width") or "0").rstrip("px") or 0)
            except ValueError:
                w = 0
            add(u, "body", img.get("alt") or "", max(w, sw) if (w or sw) else 0)
            if len(out) >= limit:
                break
    return out[:limit]


# ── indirme ve eleme ───────────────────────────────────────
def _dhash(im: Image.Image) -> int:
    g = im.convert("L").resize((9, 8), Image.BILINEAR)
    px = list(g.tobytes())
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = (bits << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    return bits


def _similar(a: int, b: int) -> bool:
    return bin(a ^ b).count("1") <= 8


def fetch_image(url: str, referer: str = "", timeout: int = 20, ua: str = "") -> Image.Image | None:
    try:
        r = requests.get(url, headers={"User-Agent": ua or UA, "Referer": referer or url,
                                       "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"},
                         timeout=timeout, stream=True)
        if r.status_code >= 400 or not r.headers.get("content-type", "image").startswith("image"):
            return None
        data = r.raw.read(MAX_BYTES + 1, decode_content=True)
        if len(data) > MAX_BYTES:
            return None
        im = Image.open(io.BytesIO(data))
        if max(im.size) > 2 * MAX_SIDE:
            im.draft("RGB", (MAX_SIDE, MAX_SIDE))       # dev JPEG'ler baştan küçük açılır (bellek)
        im.load()
    except (requests.RequestException, OSError, Image.DecompressionBombError, ValueError):
        return None
    im = ImageOps.exif_transpose(im)
    if max(im.size) > MAX_SIDE:
        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg
    return im.convert("RGB")


def fetch_best(url: str, referer: str = "") -> Image.Image | None:
    """Görseli indirir; küçük geldiyse aynı fotoğrafın özgün boyutunu dener ve büyük olanı döndürür."""
    im = fetch_image(url, referer)
    if im is not None and not 560 <= im.width < FULL_W:
        return im                       # zaten büyük; ya da "ilgili haberler" kutusundaki minik görsel (büyütülmez, elenir)
    for u in originals(url)[:2]:
        big = fetch_image(u, referer)
        if big is None:
            continue
        if im is None:
            return big
        same = bin(_dhash(im) ^ _dhash(big)).count("1") <= 16      # kırpım farkı olabilir, başka fotoğraf olmasın
        if same and big.width > im.width * 1.1:
            return big
    return im


def _stats(im: Image.Image) -> tuple[float, float]:
    """(düz zemin oranı, ince çizgi yoğunluğu) — 480 px genişlikte ölçülür."""
    w = 480
    small = im.convert("RGB").resize((w, max(2, round(im.height * w / im.width))), Image.BILINEAR)
    px = small.tobytes()
    counts: dict[int, int] = {}
    for i in range(0, len(px), 3):
        k = (px[i] >> 4) << 8 | (px[i + 1] >> 4) << 4 | (px[i + 2] >> 4)
        counts[k] = counts.get(k, 0) + 1
    n = len(px) // 3
    flat = sum(sorted(counts.values(), reverse=True)[:2]) / n
    g = small.convert("L")
    gw, gh = g.size
    base = g.crop((0, 0, gw - 1, gh - 1))
    dx = ImageChops.difference(base, g.crop((1, 0, gw, gh - 1)))
    dy = ImageChops.difference(base, g.crop((0, 1, gw - 1, gh)))
    hist = ImageChops.add(dx, dy).histogram()      # 255'te doyar; eşik 80 olduğu için sorun değil
    return flat, sum(hist[81:]) / n


def sharpness(im: Image.Image) -> float:
    """Netlik: 800 px genişlikte Laplace kenar enerjisinin en keskin 5 bölgedeki ortalaması (8×6 ızgara).
    Arka planı bulanık ama konusu net fotoğraflar yüksek, videodan alınmış / büyütülmüş görseller düşük çıkar."""
    g = im.convert("L")
    if g.width > 800:
        g = g.resize((800, max(6, round(g.height * 800 / g.width))), Image.LANCZOS)
    e = g.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], 1, 128))
    tw, th = max(1, e.width // 8), max(1, e.height // 6)
    tiles = sorted((ImageStat.Stat(e.crop((i * tw, j * th, (i + 1) * tw, (j + 1) * th))).stddev[0]
                    for i in range(8) for j in range(6)), reverse=True)
    return round(sum(tiles[:5]) / 5, 1)


def fingerprint(im: Image.Image) -> str:
    return f"{_dhash(im):016x}"


def cover_hash(path) -> int | None:
    """Kayıtlı fotoğrafın parmak izi (aynı kapağın yakın günlerde tekrarını bulmak için)."""
    try:
        with Image.open(path) as im:
            return _dhash(im.convert("RGB"))
    except Exception:  # noqa: BLE001
        return None


def same_photo(a: int, b: int) -> bool:
    return _similar(a, b)


def is_portrait(rec: dict) -> bool:
    """Dikey ya da kareye yakın görsel: yatay kapak alanında kırpılınca yalnızca bir şerit kalır (ör. ayakta duran konsol)."""
    w, h = rec.get("w") or 0, rec.get("h") or 0
    if not (w and h) and rec.get("image") is not None:
        w, h = rec["image"].size
    return bool(w and h and h > w * 0.9)


def plain_edge(path) -> str | None:
    """Görselin kenarları tek renk mi (ör. beyaz zeminli ürün fotoğrafı)? Öyleyse o renk (#rrggbb): sığdırılan görselin
    arkasına bulanık kopyası yerine bu düz renk konur, görsel çerçeveyle kesintisiz birleşir."""
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((200, 200))
            w, h = im.size
            px = im.load()
            edge = [px[x, y] for x in range(w) for y in (0, 1, h - 2, h - 1)] + \
                   [px[x, y] for y in range(h) for x in (0, 1, w - 2, w - 1)]
    except Exception:  # noqa: BLE001
        return None
    n = len(edge)
    mean = [sum(c[i] for c in edge) / n for i in range(3)]
    spread = max((sum((c[i] - mean[i]) ** 2 for c in edge) / n) ** 0.5 for i in range(3))
    if spread > 10:
        return None
    return "#%02x%02x%02x" % tuple(round(v) for v in mean)


def hero_rank(rec: dict) -> int:
    """Kapak / manşet sırası: 0 büyük ve net yatay gerçek fotoğraf · 1 net ama küçük · 2 bulanık ya da dikey ·
    3 ekran görüntüsü / grafik."""
    if rec.get("graphic"):
        return 3
    sharp = rec.get("sharp")
    if (sharp is not None and sharp < SHARP_MIN) or is_portrait(rec):
        return 2
    return 0 if (rec.get("w") or 0) >= HERO_W and rec.get("cover_ok", True) else 1


def classify(im: Image.Image) -> dict:
    """Fotoğrafın türü.

    graphic : ekran görüntüsü, tablo, harita, belge (zeminin çoğu tek renk + yoğun ince çizgi/yazı).
              Kapak ya da kaydırmalı alan yerine haberin içine yerleşir.
    cover_ok: kapak olabilir mi? Düz zeminli tanıtım görsellerinde (üstünde çoğu zaman kendi yazısı olur)
              bizim yazımız kalabalık durur; bunlarda kapak yazılı olur, fotoğraf galeride gösterilir.
    """
    flat, edge = _stats(im)
    graphic = flat >= 0.62 and edge >= 0.025
    return {"graphic": graphic, "cover_ok": not graphic and flat < 0.7, "sharp": sharpness(im), "w": im.width}


def is_graphic(im: Image.Image) -> bool:
    return classify(im)["graphic"]


def usable(im: Image.Image) -> bool:
    w, h = im.size
    if w < MIN_W or h < MIN_H or not (0.5 <= w / h <= 2.4):
        return False
    st = ImageStat.Stat(im.resize((64, 64)).convert("L"))
    return st.stddev[0] >= 14  # düz/boş görseller (logo zemini, yer tutucu) elenir


# ── yedek: Wikipedia'daki ürün / şirket / kişi görseli ─────
WIKI_UA = "SmarityBot/1.0 (https://smarity.com.tr; haber sitesi gorsel arama)"
GENERIC_NAMES = {"türkiye", "turkey", "yapay zeka", "ai", "elektrikli otomobil", "abd", "avrupa", "çin"}


# Haber görseli olmaz: logo / simge, şirket binası, yapay zeka ile çizilmiş görsel (dosya adına ya da sayfa başlığına göre)
WIKI_BAD = re.compile(r"(?<![a-z])(?:logo|icon|wordmark|emblem|hq|bina)(?![a-z])|logotype|headquart|headquater|"
                      r"building|campus|genel[_ ]merkez|dall[-_ ]?e(?![a-z])|midjourney|stable[_ ]diffusion|"
                      r"\.svg|(?<![a-z])(?:flag|bayrak|bayrağı|coat[_ ]of[_ ]arms|arma|seal|map|harita|apple[_ ]park|street)(?![a-z])|"
                      r"ai[-_ ]generated|generated[_ ]by[_ ]ai|yapay[_ ]zeka[_ ]ile", re.I)


def wiki_bad(src: str, title: str = "") -> bool:
    name = re.sub(r"%[0-9A-Fa-f]{2}", "_", (src or "").rsplit("/", 1)[-1])
    return bool(WIKI_BAD.search(name) or WIKI_BAD.search(title or ""))


def _wiki_names(names: list[str]) -> list[str]:
    """Aranacak adlar: özel adlar (büyük harf içeren), en belirgin olan önce (ürün adı şirket adından önce)."""
    out = []
    for n in names:
        n = (n or "").strip()
        if n and n.lower() not in GENERIC_NAMES and any(c.isupper() for c in n) and n not in out:
            out.append(n)
    return sorted(out[:5], key=lambda n: -len(n.split()))


def wiki_photo(names: list[str]) -> dict | None:
    """Kaynaklarda hiç fotoğraf yoksa: haberin ürününün / şirketinin / kişisinin Wikipedia görseli (kaynağıyla)."""
    for name in _wiki_names(names):
        for lang in ("tr", "en"):
            try:
                r = requests.get(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(name.replace(' ', '_'))}",
                                 headers={"User-Agent": WIKI_UA}, timeout=10)
                if r.status_code != 200:
                    continue
                j = r.json()
            except (requests.RequestException, ValueError):
                continue
            if j.get("type") == "disambiguation":
                continue
            org = j.get("originalimage") or {}
            src = org.get("source") or ""
            if not src or src.lower().endswith(".svg") or (org.get("width") or 0) > 2400:
                th = (j.get("thumbnail") or {}).get("source") or ""
                src = re.sub(r"/\d+px-", "/960px-", th) if "/thumb/" in th else src
            if not src or src.lower().endswith(".svg"):
                continue
            if wiki_bad(org.get("source") or src) or wiki_bad(src):
                log.info("Wikipedia görseli kullanılmadı (logo / bina / yapay zeka görseli): %s", src.rsplit("/", 1)[-1][:80])
                continue
            im = fetch_image(src, "https://wikipedia.org/", ua=WIKI_UA)
            if im is None or not usable(im):
                continue
            page = ((j.get("content_urls") or {}).get("desktop") or {}).get("page") or f"https://{lang}.wikipedia.org/"
            log.info("Fotoğraf: kaynaklarda yok, Wikipedia görseli kullanıldı (%s)", name)
            return {"image": im, "src": src, "credit": "Wikipedia", "page": page, "alt": j.get("title") or name,
                    "kind": "wiki", **classify(im)}
    return None


def press_ok(rec: dict, hosts: list[str] | tuple = ()) -> bool:
    """Basın görseli mi: şirketin kendi duyurusundaki görsel, açık lisanslı Wikipedia görseli ya da görsel adresi bir
    şirketin basın/haber odası alan adında. Haber sitelerinin kendi fotoğrafları değil."""
    if rec.get("src_kind") == "official" or rec.get("kind") == "wiki" or rec.get("credit") == "Wikipedia":
        return True
    host = urlsplit(rec.get("src") or "").netloc.lower().split(":")[0]
    if not host:
        return False
    if host.startswith(("newsroom.", "press.", "pressroom.")):
        return True
    return any(host == h or host.endswith("." + h) for h in (x.lower().strip() for x in hosts) if h)


def gather(sources: list[dict], limit: int = 16, per_source: int = 12, pages: int = 3,
           skip_cover: set[str] | frozenset = frozenset(), entities: list[str] | None = None) -> list[dict]:
    """Kaynaklardan fotoğraf topla. Dönen her öğe: {'image': PIL, 'src', 'credit', 'page', 'alt', 'kind', 'graphic'}

    skip_cover: paylaşım görseline yazı basan kaynakların adları (bunlarda besleme/og görseli alınmaz).
    Sıra: resmi kaynak önce; aynı sırada gerçek fotoğraflar grafiklerden önce gelir.
    """
    order = sorted(sources, key=lambda s: 0 if s.get("kind") == "official" else 1)[:pages]
    picked: list[dict] = []
    hashes: list[int] = []
    for s in order:
        url = s.get("url") or ""
        no_cover = (s.get("name") or "") in skip_cover
        cands: list[dict] = []
        feed_img = _abs(s.get("image") or "", url or "https://x/")
        if feed_img and not BAD_URL.search(feed_img) and not no_cover:
            cands.append({"url": feed_img, "kind": "feed", "alt": ""})
        html = fetch_html(url) if url else ""
        if html:
            known = {_key(c["url"]) for c in cands}
            cands += [c for c in candidates(html, url) if _key(c["url"]) not in known
                      and not (no_cover and c["kind"] != "body")]
        n = 0
        for c in cands:
            if len(picked) >= limit or n >= per_source:
                break
            im = fetch_best(c["url"], url)
            if im is None or not usable(im):
                continue
            h = _dhash(im)
            if any(_similar(h, x) for x in hashes):
                continue
            hashes.append(h)
            picked.append({"image": im, "src": c["url"], "credit": s.get("name") or urlsplit(url).netloc,
                           "page": url, "alt": c["alt"], "kind": c["kind"], "src_kind": s.get("kind") or "media", "dh": fingerprint(im),
                           **classify(im)})
            n += 1
        if len(picked) >= limit:
            break
    if not picked and entities:
        w = wiki_photo(entities)
        if w:
            picked.append(w)
    picked.sort(key=lambda p: p["graphic"])  # kararlı sıralama: kaynak sırası korunur
    log.info("Fotoğraf: %d bulundu, %d grafik (%s)", len(picked), sum(p["graphic"] for p in picked),
             ", ".join(dict.fromkeys(p["credit"] for p in picked)) or "-")
    return picked


# ── kaydetme ──────────────────────────────────────────────
def save_webp(im: Image.Image, out: Path, max_w: int, quality: int) -> tuple[int, int]:
    out.parent.mkdir(parents=True, exist_ok=True)
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    im.save(out, "WEBP", quality=quality, method=6)
    return im.size


def og_crop(im: Image.Image, out: Path, size=(1200, 630)) -> None:
    """Paylaşım görseli: fotoğrafın ortasından (hafif yukarıdan) 1200x630 kırpım."""
    tw, th = size
    w, h = im.size
    scale = max(tw / w, th / h)
    nw, nh = round(w * scale), round(h * scale)
    im = im.resize((nw, nh), Image.LANCZOS)
    x = (nw - tw) // 2
    y = max(0, min(nh - th, round((nh - th) * 0.4)))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.crop((x, y, x + tw, y + th)).save(out, "JPEG", quality=84, optimize=True, progressive=True)


def thumb_jpeg(im: Image.Image, size: int = 512) -> bytes:
    """Yapay zeka fotoğraf editörüne gönderilecek küçük kopya."""
    t = im.convert("RGB").copy()
    t.thumbnail((size, size))
    buf = io.BytesIO()
    t.save(buf, "JPEG", quality=72)
    return buf.getvalue()

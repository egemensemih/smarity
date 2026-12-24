SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/haberbot/app.py
+++ b/haberbot/app.py
@@ -106,4 +106,6 @@
 Komutlar: /manset /secki /durum /bekleyen /mod /topla /duraklat /devam /kaynaklar /instagram /rapor"""
 
+
+OG_VERSION = 3          # paylaşım görselinin tasarım sürümü (değişince son 7 günün görselleri yenilenir)
 
 # bakım listesiyle (maintenance.fix_posts) düzeltilebilen alanlar
@@ -3746,5 +3748,9 @@
         st = self.store
         img = p.get("image") or {}
-        photo = self.cfg.images_dir / img["photo"] if img.get("source") == "photo" and img.get("photo") else None
+        p["og_v"] = OG_VERSION
+        if img.get("source") != "ai":
+            self.vis.render_card(p, "og", st.post_image(p["id"]), st.post_og(p["id"]))
+            return
+        photo = self.cfg.images_dir / img["photo"] if img.get("photo") else None
         if photo is not None and photo.exists():
             try:
@@ -3798,4 +3804,22 @@
             p.pop("photos", None)
         p["photos_v"] = self.PHOTOS_V
+
+    def refresh_og(self, limit: int = 20, days: int = 7) -> None:
+        """Paylaşım görselinin tasarımı değişince son günlerin haberlerini yenile (eskiler olduğu gibi kalır: depo şişmesin)."""
+        n = 0
+        for p in self.store.posts():
+            if n >= limit or hours_since(p.get("published_at")) > 24 * days:
+                break
+            if p.get("og_v") == OG_VERSION:
+                continue
+            try:
+                self._make_og(p)
+            except Exception as e:  # noqa: BLE001
+                log.warning("Paylaşım görseli yenilenemedi (%s): %s", p["id"], e)
+                return
+            self.store.save_post(p)
+            n += 1
+        if n:
+            log.info("Paylaşım görselleri yenilendi: %d", n)
 
     def upgrade_photos(self, limit: int = 30) -> None:
@@ -3899,4 +3923,5 @@
         try:
             self.upgrade_photos()
+            self.refresh_og()
         except Exception as e:  # noqa: BLE001
             log.exception("Fotoğraflı kapak hatası: %s", e)
--- a/haberbot/covers.py
+++ b/haberbot/covers.py
@@ -325,4 +325,21 @@
     m = WHY_RE.search(d.get("body") or "")
     return _cut(_plain(m.group(1)) if m else (d.get("summary") or ""), 230)
+
+
+def whole_sentences(text: str, soft: int = 230, hard: int = 340) -> str:
+    """Metni cümle sonunda keser: karta yarım cümle ("… kullanımını daha…") girmez. İlk cümle bile çok uzunsa boş döner."""
+    out = ""
+    for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9\"'“])", (text or "").strip()):
+        if out and len(out) + 1 + len(s) > soft:
+            break
+        out = f"{out} {s}".strip()
+    return out if len(out) <= hard else ""
+
+
+def why_card(d: dict) -> tuple[str, str]:
+    """Son sayfanın metni ve etiketi: haberde "Neden önemli?" varsa o, yoksa haberin özeti."""
+    m = WHY_RE.search(d.get("body") or "")
+    why = whole_sentences(_plain(m.group(1))) if m else ""
+    return (why, "Neden önemli?") if why else (whole_sentences(d.get("summary") or "") or _cut(d.get("summary") or "", 230), "Özetle")
 
 
--- a/haberbot/prompts.py
+++ b/haberbot/prompts.py
@@ -585,5 +585,5 @@
 
 DECISION
-- score 1–10: how good and how useful the CORRECTED article is for a general Turkish reader (9–10 excellent, 7–8 good, 5–6 passable, ≤4 not worth publishing).
+- score 1–10: how good and how useful the CORRECTED article is for a general Turkish reader (9–10 excellent, 7–8 good, 5–6 passable, ≤4 not worth publishing). Be strict: most articles are 6–8, a routine story is never a 9 or 10.
 - verdict "yayinlama" only when correction cannot save it: the sources do not support the central claim (hold_reason "kaynak_desteklemiyor"); it is an advertisement, shopping deal, opinion or evergreen how-to and not news (hold_reason "haber_degil"); or the sources contain almost no information beyond a headline (hold_reason "bilgi_yetersiz"). Otherwise "yayinla" with hold_reason "".
 - problems: short Turkish notes on what you corrected (max 6, ≤100 characters each); empty if the draft was already right.
@@ -855,7 +855,7 @@
 VISUAL_KINDS = {"post": "post page 1/3, cover (1080x1350)", "c2": "post page 2/3, key points (1080x1350)",
                 "c3": "post page 3/3, why it matters (1080x1350)", "story": "story (1080x1920)"}
-VISUAL_LAYOUTS = {"auto": "the news photo full-bleed behind a dark gradient",
-                  "contain": "the news photo shown whole and uncropped in a rounded frame on a blurred copy of itself",
-                  "nophoto": "no photo, a dark background lit in the category color"}
+VISUAL_LAYOUTS = {"auto": "the news photo across the full width with a dark text panel under it",
+                  "contain": "the news photo shown whole and uncropped above the text panel",
+                  "nophoto": "no photo, a plain deep background in the category color with a big headline"}
 
 
@@ -864,5 +864,5 @@
 site's Instagram account you inspect the finished images exactly as followers will see them on a phone. Nothing weak,
 broken, misleading or absurd may go out: the account must look like one consistent, premium news brand, in the same
-style as the site (real news photo, dark gradient, bold white headline, a colored category chip, small white logo).
+style as the site (real news photo on top, dark panel under it, bold white headline, a colored category chip, small logo).
 
 CHECK EVERY IMAGE
@@ -873,5 +873,6 @@
    or bright part of the photo; text or logos printed in the photo do not clash with our own headline.
 3. Layout: no cut-off, overlapping or overflowing text, no clipped words, nothing lost at the edges, no empty or broken
-   photo area, no awkward crop (faces cut through the eyes, the product cut in half, the subject hidden behind the text).
+   photo area, no awkward crop (faces cut through the eyes, the product cut in half, the subject hidden behind the text),
+   no sentence that stops half-way.
 4. Story safe area: in the 1080x1920 story the logo, photo, headline and the "Haberin devamı smarity.com.tr'de" line stay
    out of the top 13% and the bottom 18%, where Instagram draws its own bars. The story has no button on purpose.
@@ -886,6 +887,5 @@
 - "fix": what would solve the problems:
   "none": nothing to fix;
-  "contain_photo": the photo is right, but the full-bleed crop or the text over it is the problem; show the whole photo
-  uncropped in a frame instead;
+  "contain_photo": the photo is right, but its crop is the problem; show the whole photo uncropped instead;
   "no_photo": the photo itself is wrong, irrelevant, low quality or unsuitable; use the plain category-colored
   background without a photo;
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -24,5 +24,5 @@
 from .util import clip, hours_since, iso, local, log, now_utc, parse_iso, slugify, tr_date
 
-ASSET_V = "26"
+ASSET_V = "27"
 FOREIGN_PRICE = re.compile(r"(?=.*fiyat)(?=.*(\$|€|£|¥|dolar|euro|avro|sterlin|yuan|yen\b))", re.I)
 WHY_RE = re.compile(r"<p><strong>Neden önemli\?</strong>\s*(.*?)</p>", re.S)
@@ -33,4 +33,10 @@
     """Fotoğraf yenilenince adresi de değişsin: dosya adı aynı kalıyor, tarayıcı ve Cloudflare eskisini 4 saat saklıyordu."""
     return f"?v={rec['dh'][:8]}" if rec.get("dh") else ""
+
+
+def og_ver(p: dict) -> str:
+    """Paylaşım görselinin sürümü: fotoğrafı ya da tasarımı değişince adresi de değişir (eski görsel önbellekte kalmasın)."""
+    v = ((p.get("photos") or [{}])[0].get("dh") or "")[:8] + (str(p["og_v"]) if p.get("og_v") else "")
+    return f"?v={v}" if v else ""
 
 
@@ -395,5 +401,5 @@
             "img": disp_url,
             "og_file": f"{p['id']}-og.jpg" if has_og and not (old_og and disp_url) else "",
-            "abs_og": (og := f"{cfg.site_url}/img/{p['id']}-og.jpg{img_ver((p.get('photos') or [{}])[0])}" if has_og and not (old_og and disp_url)
+            "abs_og": (og := f"{cfg.site_url}/img/{p['id']}-og.jpg{og_ver(p)}" if has_og and not (old_og and disp_url)
                        else f"{cfg.site_url}{disp_url[len(b):]}" if disp_url else f"{cfg.site_url}/static/og-default.jpg"),
             "og_w": disp.get("w") if old_og and disp_url else 1200, "og_h": disp.get("h") if old_og and disp_url else 630,
--- a/haberbot/visuals.py
+++ b/haberbot/visuals.py
@@ -10,11 +10,12 @@
 import base64
 import io
+import re
 import time
 from pathlib import Path
 
 import requests
-from PIL import Image
-
-from . import covers
+from PIL import Image, ImageChops
+
+from . import covers, photos
 from .config import Config, category_color, category_label
 from .render import Renderer
@@ -24,5 +25,4 @@
 def nobr(text: str) -> str:
     """'GPT-6' gibi tireli sözcükler satır sonunda bölünmesin."""
-    import re
     return re.sub(r"(?<=\w)-(?=\w)", "\u2011", text or "")
 
@@ -289,4 +289,17 @@
     VARIANTS = ("auto", "contain", "nophoto")
 
+    def trim_plain(self, path: Path, edge: str) -> tuple[Path, int, int]:
+        """Düz zeminli ürün fotoğrafının çevresindeki boş alanı atar (küçücük görünen bileklik büyük görünsün)."""
+        with Image.open(path) as im:
+            im = im.convert("RGB")
+            diff = ImageChops.difference(im, Image.new("RGB", im.size, edge)).convert("L").point(lambda v: 255 if v > 18 else 0)
+            box = diff.getbbox()
+            if not box or (box[2] - box[0]) * (box[3] - box[1]) > im.width * im.height * .9 or min(box[2] - box[0], box[3] - box[1]) < 60:
+                return path, im.width, im.height
+            out = self.renderer.cache / f"trim-{path.stem}.png"
+            crop = im.crop(box)
+            crop.save(out)
+            return out, crop.width, crop.height
+
     def manset_context(self, d: dict, kind: str, variant: str = "auto") -> dict:
         """Manşet tarzı Instagram kartı: haberin gerçek fotoğrafı tam ekran, koyu geçiş, beyaz başlık (sitenin mobil
@@ -297,11 +310,31 @@
         credits = list(dict.fromkeys(s["name"] for s in d.get("sources", [])))
         w, h = ((ph.get("w") or 1600), (ph.get("h") or 900)) if ph else (16, 9)
+        edge = photos.plain_edge(ph["path"]) if ph else None        # düz zeminli ürün fotoğrafı: zemin o renkle uzar
+        if edge:
+            path, w, h = self.trim_plain(ph["path"], edge)          # ürün, çevresindeki boşluk atılıp büyük gösterilir
+            ph = {**ph, "path": path}
+        ratio = w / max(1, h)
+        accent = category_color(cat)
+        pc = (ph.get("credit") or "") if ph else ""
+        src, cr = ", ".join(credits[:2]), f" · Görsel: {pc}" if pc else ""
+        line = f"Kaynak: {src}{cr}"
+        stat = (d.get("hero_stat") or "").strip()
+        why, why_label = covers.why_card(d)
         return {
-            "mode": self.NEWS_MODES[kind],
+            "mode": self.NEWS_MODES.get(kind, kind),
+            "edge": edge, "light": bool(edge and covers._lum(edge) > .55), "focus": d.get("photo_focus") or "50% 38%",
+            "on_accent": "#14151B" if covers._lum(accent) > .5 else "#FFFFFF",
+            "headline": nobr(d.get("cover_headline") or d.get("short_title") or d.get("title", "")),
+            "stat": stat if len(stat) <= 14 and not re.fullmatch(r"(19|20)\d\d", stat) else "",
+            "stat_label": (d.get("hero_stat_label") or "").strip(),
+            "source_line": (f"Kaynak ve görsel: {src}" if pc and [pc] == credits else line if len(line) <= 48 else
+                            f"Kaynak: {credits[0]}{f' +{len(credits) - 1}' if len(credits) > 1 else ''}{cr}"),
+            "why_label": why_label,
             "photo": ph["path"].resolve().as_uri() if ph else "",
             "photo_credit": (ph.get("credit") or "") if ph else "",
-            "photo_ratio": max(.5, min(2.2, w / max(1, h))),
-            "fit": bool(ph and (ph.get("graphic") or variant == "contain")),
-            "accent": category_color(cat),
+            "photo_ratio": max(.5, min(2.2, ratio)),
+            # grafik, dikey / kare görsel ve düz zeminli ürün fotoğrafı kırpılmaz, bütün hâliyle gösterilir
+            "fit": bool(ph and (ph.get("graphic") or variant == "contain" or ratio < 1.2 or edge)),
+            "accent": accent,
             "label": category_label(cat),
             "title": nobr(d.get("title", "")),
@@ -309,5 +342,5 @@
             "summary": d.get("summary", ""),
             "points": covers.carousel_points(d),
-            "why": covers.why_text(d),
+            "why": why,
             "credits": ", ".join(credits[:3]),
             "date": tr_date(d.get("published_at") or d.get("created_at"), self.cfg.tz, with_time=False),
@@ -363,4 +396,9 @@
     def render_card(self, d: dict, kind: str, hero: Path, out: Path, variant: str = "auto") -> Path:
         size = self.SIZES[kind]
+        if kind == "og":
+            try:
+                return self.renderer.html_to_image("og.html", self.manset_context(d, "og", variant), size, out, quality=86)
+            except Exception as e:  # noqa: BLE001
+                log.warning("Paylaşım görseli üretilemedi, kapak kartı kullanılıyor: %s", e)
         if kind in self.NEWS_MODES and self.card_style == "manset":
             try:
--- a/static/site.js
+++ b/static/site.js
@@ -544,2 +544,22 @@
   });
 })();
+
+// Aydınlık / karanlık görünüm: varsayılan cihazın ayarı; düğmeye basılınca seçim bu tarayıcıda saklanır
+(function () {
+  var root = document.documentElement, btns = document.querySelectorAll("[data-theme-toggle]");
+  function get() { try { return localStorage.getItem("tema"); } catch (e) { return null; } }
+  function apply(t) {
+    root.setAttribute("data-theme", t);
+    var m = document.querySelector('meta[name="theme-color"]'); if (m) m.content = t === "dark" ? "#0F0F12" : "#FFFFFF";
+    btns.forEach(function (b) { b.setAttribute("aria-label", t === "dark" ? "Aydınlık görünüme geç" : "Karanlık görünüme geç"); });
+  }
+  apply(root.getAttribute("data-theme") || "light");
+  btns.forEach(function (b) { b.addEventListener("click", function () {
+    var t = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
+    try { localStorage.setItem("tema", t); } catch (e) {}
+    apply(t);
+  }); });
+  var mq = window.matchMedia && matchMedia("(prefers-color-scheme: dark)");
+  if (mq && mq.addEventListener) mq.addEventListener("change", function (e) { if (!get()) apply(e.matches ? "dark" : "light"); });
+  window.addEventListener("storage", function (e) { if (e.key === "tema" && e.newValue) apply(e.newValue); });
+})();
--- a/static/style.css
+++ b/static/style.css
@@ -721,21 +721,26 @@
 
 /* ── koyu görünüm (cihaz ayarına göre) ── */
-@media (prefers-color-scheme: dark) {
-  :root { color-scheme: dark; --bg: #0F0F12; --bg-alt: #1A1A1F; --ink: #F5F5F7; --ink-2: #C9C9D1; --muted: #9A9AA3; --line: #34343B;
-    --link: #7FA8FF; --glass: rgba(15, 15, 18, .92); --card: #1E1E24; --hover: #2A2A31; --hover-2: #36363F; --hair: #2A2A31; --dot: #4A4A54;
-    --body: #DEDEE4; --mix: #fff; }
-  .skip { background: var(--card); }
-  .nav { border-bottom-color: rgba(255, 255, 255, .08); }
-  .mkt-item + .mkt-item::before { background: var(--line); }
-  .mkt-v i.up { color: #4ADE80; } .mkt-v i.dn { color: #FF8A8A; } .mkt-v i.eq { background: rgba(255, 255, 255, .08); }
-  .mkt.loading .mkt-v b { background: linear-gradient(90deg, #26262C 0%, #33333B 50%, #26262C 100%); }
-  .rcard, .next-in { box-shadow: none; border: 1px solid var(--hair); }
-  .follow { background: radial-gradient(120% 140% at 0% 0%, #17233F 0%, #14241F 55%, #1A1A1F 100%); border-color: var(--hair); }
-  .fl { border-color: var(--line); }
-  .badge.new { background: rgba(48, 209, 88, .18); color: #7CF0A0; }
-  .heat { background: rgba(255, 159, 64, .16); color: #FFC285; }
-  .meta-top .claim { background: rgba(255, 200, 80, .16); color: #FFD98A; }
-  .srch-form input::placeholder { color: var(--muted); }
-  .card img, .rcard-ph img, .slide-img, .row-img img { filter: brightness(.94); }
-  @media (min-width: 800px) { .slide .upd-chip { background: var(--hover-2); } }
-}
+/* Karanlık görünüm: <html data-theme="dark"> (sayfa başındaki betik cihaz ayarına ya da okurun seçimine göre koyar) */
+:root[data-theme="dark"] { color-scheme: dark; --bg: #0F0F12; --bg-alt: #1A1A1F; --ink: #F5F5F7; --ink-2: #C9C9D1; --muted: #9A9AA3; --line: #34343B;
+  --link: #7FA8FF; --glass: rgba(15, 15, 18, .92); --card: #1E1E24; --hover: #2A2A31; --hover-2: #36363F; --hair: #2A2A31; --dot: #4A4A54;
+  --body: #DEDEE4; --mix: #fff; }
+:root[data-theme="dark"] .skip { background: var(--card); }
+:root[data-theme="dark"] .nav { border-bottom-color: rgba(255, 255, 255, .08); }
+:root[data-theme="dark"] .mkt-item + .mkt-item::before { background: var(--line); }
+:root[data-theme="dark"] .mkt-v i.up { color: #4ADE80; } :root[data-theme="dark"] .mkt-v i.dn { color: #FF8A8A; } :root[data-theme="dark"] .mkt-v i.eq { background: rgba(255, 255, 255, .08); }
+:root[data-theme="dark"] .mkt.loading .mkt-v b { background: linear-gradient(90deg, #26262C 0%, #33333B 50%, #26262C 100%); }
+:root[data-theme="dark"] .rcard, :root[data-theme="dark"] .next-in { box-shadow: none; border: 1px solid var(--hair); }
+:root[data-theme="dark"] .follow { background: radial-gradient(120% 140% at 0% 0%, #17233F 0%, #14241F 55%, #1A1A1F 100%); border-color: var(--hair); }
+:root[data-theme="dark"] .fl { border-color: var(--line); }
+:root[data-theme="dark"] .badge.new { background: rgba(48, 209, 88, .18); color: #7CF0A0; }
+:root[data-theme="dark"] .heat { background: rgba(255, 159, 64, .16); color: #FFC285; }
+:root[data-theme="dark"] .meta-top .claim { background: rgba(255, 200, 80, .16); color: #FFD98A; }
+:root[data-theme="dark"] .srch-form input::placeholder { color: var(--muted); }
+:root[data-theme="dark"] .card img, :root[data-theme="dark"] .rcard-ph img, :root[data-theme="dark"] .slide-img, :root[data-theme="dark"] .row-img img { filter: brightness(.94); }
+@media (min-width: 800px) { :root[data-theme="dark"] .slide .upd-chip { background: var(--hover-2); } }
+/* Aydınlık / karanlık düğmesi */
+.theme-btn { width: 36px; height: 36px; border: 0; padding: 0; border-radius: 50%; background: transparent; color: inherit; display: grid; place-items: center; cursor: pointer; }
+@media (hover: hover) { .theme-btn:hover { background: var(--hover); } }
+.theme-btn .sun, :root[data-theme="dark"] .theme-btn .moon { display: none; }
+:root[data-theme="dark"] .theme-btn .sun { display: block; }
+
--- a/templates/base.html
+++ b/templates/base.html
@@ -31,6 +31,6 @@
 <link rel="icon" href="{{ site.base }}/static/favicon.svg" type="image/svg+xml">
 <link rel="apple-touch-icon" href="{{ site.base }}/static/apple-touch-icon.png">
-<meta name="theme-color" content="#FFFFFF" media="(prefers-color-scheme: light)">
-<meta name="theme-color" content="#0F0F12" media="(prefers-color-scheme: dark)">
+<meta name="theme-color" content="#FFFFFF">
+<script src="{{ site.base }}/static/theme.js?v={{ site.asset_v }}"></script>
 <link rel="manifest" href="{{ site.base }}/manifest.webmanifest">
 <meta name="apple-mobile-web-app-title" content="{{ site.name }}">
@@ -53,4 +53,5 @@
     <div class="nav-end">
       <a class="srch-btn" href="{{ site.search_url }}" data-search-open aria-label="Haberlerde ara" title="Haberlerde ara"><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/></svg></a>
+      <button type="button" class="theme-btn" data-theme-toggle aria-label="Karanlık görünüme geç" title="Aydınlık / karanlık görünüm"><svg class="moon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/></svg><svg class="sun" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M18.7 5.3l-1.4 1.4M6.7 17.3l-1.4 1.4"/></svg></button>
       {% if site.has_guides %}<a href="{{ site.base }}/rehber/" class="hide-sm">Rehberler</a>{% endif %}
       <a href="{{ site.base }}/haberler/" class="hide-sm">Tüm haberler</a>
--- a/templates/privacy.html
+++ b/templates/privacy.html
@@ -22,5 +22,5 @@
   <p>Hangi haberlerin okunduğunu görmek için Cloudflare Web Analytics kullanıyoruz. Bu hizmet çerez kullanmaz, cihazında bilgi saklamaz ve ziyaretçileri tek tek tanımlamaz; yalnızca toplam sayıları (sayfa görüntüleme, ülke, cihaz türü, siteye nereden gelindiği, sayfa hızı) gösterir.</p>
   <h3>3. Cihazında tutulan bilgiler</h3>
-  <p>Okuduğun haberleri "Okundu" diye işaretlemek, son ziyaretinden beri kaç yeni haber çıktığını göstermek ve manşette daha önce gördüğün haberleri sona almak için tarayıcının yerel depolama alanında haber kimlikleri ve son ziyaret zamanın tutulur. Bu bilgiler cihazından çıkmaz, bize ya da başka birine gönderilmez. Tarayıcının site verilerini silerek istediğin zaman kaldırabilirsin.</p>
+  <p>Okuduğun haberleri "Okundu" diye işaretlemek, son ziyaretinden beri kaç yeni haber çıktığını göstermek ve manşette daha önce gördüğün haberleri sona almak için tarayıcının yerel depolama alanında haber kimlikleri ve son ziyaret zamanın, aydınlık / karanlık görünüm düğmesini kullandıysan seçimin tutulur. Bu bilgiler cihazından çıkmaz, bize ya da başka birine gönderilmez. Tarayıcının site verilerini silerek istediğin zaman kaldırabilirsin.</p>
   <h3>4. Başka sitelerden yüklenen içerikler</h3>
   <ul>
--- a/tests/test_core.py
+++ b/tests/test_core.py
@@ -153,4 +153,13 @@
 
 
+def test_social_card_never_stops_mid_sentence():
+    from haberbot.covers import why_card, whole_sentences
+    a, b = "Apple bu ürünle yeni bir alana giriyor. ", "Rakipler de aynı yıl benzer kulaklıklar hazırlıyor. "
+    assert whole_sentences(a + b * 6) == (a + b * 3).strip()
+    assert why_card({"body": "**Neden önemli?** " + "uzun " * 90, "summary": "Kısa özet cümlesi."}) == ("Kısa özet cümlesi.", "Özetle")
+    assert why_card({"body": "**Neden önemli?** Çünkü ucuz.", "summary": "Özet."}) == ("Çünkü ucuz.", "Neden önemli?")
+    assert "…" not in whole_sentences(b * 20)
+
+
 if __name__ == "__main__":
     for name, fn in list(globals().items()):
--- a/tests/test_home.py
+++ b/tests/test_home.py
@@ -533,2 +533,15 @@
             fn()
             print("ok", name)
+
+
+def test_theme_toggle_is_on_every_page():
+    with _App() as (cfg, a):
+        a.store.save_post(_post(1, 3))
+        SiteBuilder(cfg).build()
+        for f in ("index.html", "hakkinda/index.html", "404.html"):
+            html = (cfg.out_dir / f).read_text(encoding="utf-8")
+            head = html.split("</head>")[0]
+            assert "/static/theme.js?v=" in head and "data-theme-toggle" in html
+            assert head.index("theme.js") < head.index("style.css") and "defer" not in head.split("theme.js")[1].split(">")[0]
+        css = (cfg.out_dir / "static" / "style.css").read_text(encoding="utf-8")
+        assert ':root[data-theme="dark"] {' in css and "prefers-color-scheme" not in css
--- a/tests/test_instagram.py
+++ b/tests/test_instagram.py
@@ -270,5 +270,5 @@
         it = a.state["ig_queue"][0]
         assert it["vok"] and it["variant"] == "contain" and it["vtried"] == ["auto", "contain"]
-        assert a.llm.seen[0][1] == 4 and "full-bleed" in a.llm.seen[0][0] and "uncropped" in a.llm.seen[1][0]
+        assert a.llm.seen[0][1] == 4 and "full width" in a.llm.seen[0][0] and "uncropped" in a.llm.seen[1][0]
         assert sorted(x.name for x in (out / "ig").iterdir()) == ["v1-c2.jpg", "v1-c3.jpg", "v1-post.jpg", "v1-story.jpg"]
         a.ig_tick()
@@@SM@@@ FILE templates/cards/manset.html
{# Smarity Instagram kartları.
   mode: cover  (gönderi 1/3: üstte fotoğraf kırpılmadan ya da çok az kırpılarak, altta koyu panelde etiket + başlık)
         points (gönderi 2/3: öne çıkan 3 madde)
         why    (gönderi 3/3: neden önemli + haberin tamamı için yönlendirme)
         story  (hikâye 1080×1920: Instagram'ın çubuklarına denk gelen üst 250 px ve alt 340 px boş)
   Fotoğraf yoksa kategori renginde düz zemin ve büyük başlık (varsa haberin rakamı). #}
<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><style>
{% include "_kart.html" %}
.list { list-style: none; display: grid; gap: 44px; }
.list li { display: grid; grid-template-columns: 62px 1fr; gap: 28px; font-size: 45px; line-height: 1.26; letter-spacing: -.014em; }
.list b { width: 62px; height: 62px; border-radius: 50%; background: var(--c); color: var(--on-c); display: grid; place-items: center; font-size: 32px; }
.col { position: absolute; left: 64px; right: 64px; display: flex; flex-direction: column; justify-content: center; }
.cta { background: rgba(255,255,255,.12); border-radius: 28px; padding: 34px 40px; }
</style></head>
{% macro pic(style) %}<div class="pic{{ ' fit' if fit }}" style="{{ style }}">{% if fit and not edge %}<img class="under" src="{{ photo }}" alt="">{% endif %}<img src="{{ photo }}" alt=""></div>{% endmacro %}
{% macro top(right) %}<div class="abs" style="left:64px;right:64px;top:0;height:124px;display:flex;align-items:center;justify-content:space-between"><img class="logo" src="{{ logo_light_uri }}" alt=""><span class="meta">{{ right }}</span></div>{% endmacro %}
<body class="{{ 'solid' if mode == 'why' or not photo else '' }}">
{% if mode == 'cover' %}
  {{ top(date) }}
  {% if photo %}
  {% set ph = 676 %}
  {{ pic('left:0;right:0;top:124px;height:' ~ ph ~ 'px') }}
  {% if not light %}<div class="fade" style="top:{{ 124 + ph - 220 }}px;height:221px;background:linear-gradient(to bottom, transparent, color-mix(in oklab, var(--c) 7%, var(--base)))"></div>{% endif %}
  <div class="abs" style="left:64px;right:64px;top:{{ 124 + ph - 26 }}px">
    <span class="chip">{{ label }}</span>
    <h1 data-max="370" style="font-size:88px;margin-top:28px">{{ title }}</h1>
  </div>
  {% else %}
  <div class="col" style="top:140px;bottom:140px;justify-content:{{ 'center' if stat else 'flex-end' }};align-items:flex-start">
    {% if stat %}<div class="num" data-fitw style="font-size:300px">{{ stat }}</div>{% if stat_label %}<div class="meta" style="font-size:44px;margin:14px 0 70px">{{ stat_label }}</div>{% endif %}{% endif %}
    <span class="chip">{{ label }}</span>
    <h1 data-max="{{ 480 if stat else 760 }}" style="font-size:{{ 88 if stat else 124 }}px;margin-top:30px">{{ title }}</h1>
  </div>
  {% endif %}
  <div class="abs meta" style="left:64px;right:270px;bottom:54px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{{ source_line }}</div>
  <div class="abs meta" style="right:64px;bottom:54px;color:#fff;font-weight:700">Kaydır →</div>

{% elif mode == 'points' %}
  {{ top(page ~ '/' ~ pages) }}
  <div class="col" style="top:150px;bottom:90px"><div>
    <span class="chip">{{ label }}</span>
    <h1 data-max="230" style="font-size:72px;margin-top:28px">{{ short }}</h1>
    <ul class="list" data-max="700" style="margin-top:60px">{% for t in points %}<li><b>{{ loop.index }}</b><span>{{ t }}</span></li>{% endfor %}</ul>
  </div></div>

{% elif mode == 'why' %}
  {{ top(page ~ '/' ~ pages) }}
  <div class="col" style="top:150px;bottom:330px;align-items:flex-start">
    <span class="chip">{{ why_label }}</span>
    <h1 data-max="700" style="font-size:72px;line-height:1.16;margin-top:34px;letter-spacing:-.028em;text-wrap:pretty">{{ why }}</h1>
  </div>
  <div class="abs cta" style="left:64px;right:64px;bottom:90px">
    <div style="font-size:42px;font-weight:700;letter-spacing:-.02em">Haberin tamamı profildeki bağlantıda</div>
    <div class="meta" style="font-size:34px;margin-top:10px">{{ site_host or "smarity.com.tr" }}</div>
  </div>

{% else %}{# hikâye #}
  <div class="col" data-col style="left:0;right:0;top:250px;bottom:340px">
    <img class="logo" src="{{ logo_light_uri }}" style="margin:0 64px;align-self:flex-start;height:50px;flex:none" alt="">
    {% if photo %}{% set ph = [[1080 / photo_ratio, 560]|max, 720]|min %}
    <div style="position:relative;height:{{ ph|int }}px;margin-top:36px;flex:none">{{ pic('inset:0') }}</div>
    {% endif %}
    <div style="padding:0 64px;margin-top:{{ 40 if photo else 90 }}px;flex:none">
      {% if not photo and stat %}<div><div class="num" data-fitw style="font-size:300px">{{ stat }}</div></div>{% if stat_label %}<div class="meta" style="font-size:44px;margin:14px 0 70px">{{ stat_label }}</div>{% endif %}{% endif %}
      <span class="chip" style="font-size:36px">{{ label }}</span>
      <h1 data-max="{{ 380 if photo else 640 }}" style="font-size:{{ 90 if photo or stat else 124 }}px;margin-top:28px">{{ title }}</h1>
      <div class="meta" style="margin-top:26px;font-size:32px">{{ source_line }}</div>
      <div style="margin-top:34px;font-size:40px;letter-spacing:-.012em">Haberin devamı <b>{{ site_host or "smarity.com.tr" }}</b>'de</div>
    </div>
  </div>
{% endif %}
{% include "_kart_js.html" %}
</body></html>
@@@SM@@@ FILE templates/cards/og.html
{# Paylaşım görseli (WhatsApp, X, Google): Instagram kartlarıyla aynı dil. Fotoğraf varsa her zaman gösterilir:
   yatay fotoğraf tam zemin, dikey / düz zeminli / ekran görüntüsü sağda bütün hâliyle; yoksa kategori renginde düz zemin. #}
<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><style>
{% include "_kart.html" %}
.logo { height: 40px; } .chip { font-size: 27px; padding: 12px 20px; } .meta { font-size: 21px; }
</style></head>
<body class="{{ '' if photo else 'solid' }}">
{% if photo and fit %}
  <div class="pic fit" style="right:0;top:0;bottom:0;width:560px">{% if not edge %}<img class="under" src="{{ photo }}" alt="">{% endif %}<img src="{{ photo }}" alt=""></div>
  <img class="logo abs" src="{{ logo_light_uri }}" style="left:56px;top:52px" alt="">
  <div class="abs" style="left:56px;width:536px;bottom:96px"><span class="chip">{{ label }}</span><h1 data-max="310" style="font-size:62px;margin-top:22px">{{ headline }}</h1></div>
{% elif photo %}
  <div class="pic" style="inset:0"><img src="{{ photo }}" alt=""></div>
  <div class="abs" style="inset:0;background:linear-gradient(to top, rgba(8,9,14,.94) 0%, rgba(8,9,14,.80) 28%, rgba(8,9,14,0) 66%)"></div>
  <div class="abs" style="left:0;top:0;width:420px;height:170px;background:radial-gradient(120% 120% at 0 0, rgba(8,9,14,.72), rgba(8,9,14,0) 70%)"></div>
  <img class="logo abs" src="{{ logo_light_uri }}" style="left:56px;top:46px" alt="">
  <div class="abs" style="left:56px;right:56px;bottom:74px"><span class="chip">{{ label }}</span><h1 data-max="150" style="font-size:68px;margin-top:20px">{{ headline }}</h1></div>
{% else %}
  <img class="logo abs" src="{{ logo_light_uri }}" style="left:56px;top:52px" alt="">
  <div class="abs" style="left:56px;right:56px;bottom:80px">{% if stat %}<div class="num" data-fitw style="font-size:190px">{{ stat }}</div><div class="meta" style="font-size:30px;margin:8px 0 34px">{{ stat_label }}</div>{% endif %}
  <span class="chip">{{ label }}</span><h1 data-max="{{ 140 if stat else 330 }}" style="font-size:{{ 60 if stat else 96 }}px;margin-top:22px">{{ headline }}</h1></div>
{% endif %}
{% if photo_credit %}<div class="abs meta" style="left:56px;bottom:32px">Görsel: {{ photo_credit }}</div>{% endif %}
{% include "_kart_js.html" %}
</body></html>
@@@SM@@@ FILE static/theme.js
/* Sayfa çizilmeden önce çalışır (renk sıçraması olmasın): okurun seçimi, yoksa cihazın ayarı */
(function () {
  var t = null;
  try { t = localStorage.getItem("tema"); } catch (e) {}
  if (t !== "light" && t !== "dark") t = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", t);
  var m = document.querySelector('meta[name="theme-color"]');
  if (m) m.content = t === "dark" ? "#0F0F12" : "#FFFFFF";
})();
@@@SM@@@ FILE templates/cards/_kart.html
{# Ortak görsel dil: koyu zemin (kategori renginde hafif ışık), kırpılmayan gerçek fotoğraf, düz renk kategori etiketi,
   beyaz kalın başlık. Instagram kartları (manset.html) ve paylaşım görseli (og.html) bunu kullanır. #}
@font-face { font-family: "IS"; src: url("{{ font_dir }}/InstrumentSans-Regular.ttf"); font-weight: 400; }
@font-face { font-family: "IS"; src: url("{{ font_dir }}/InstrumentSans-Bold.ttf"); font-weight: 700; }
:root { --c: {{ accent }}; --on-c: {{ on_accent }}; --base: #0D0E14; --panel: color-mix(in oklab, var(--c) 16%, var(--base));
  --deep: color-mix(in oklab, var(--c) 62%, #05060A); --soft: rgba(255,255,255,.76); }
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: {{ W }}px; height: {{ H }}px; overflow: hidden; }
body { font-family: "IS", system-ui, sans-serif; color: #fff; position: relative; font-kerning: normal; -webkit-font-smoothing: antialiased;
  background: linear-gradient(200deg, var(--panel) 0%, var(--base) 62%); }
/* fotoğrafsız kart ve "neden önemli" sayfası: kategori renginin koyu, düz tonu */
body.solid { background: linear-gradient(165deg, var(--deep) 0%, color-mix(in oklab, var(--deep) 46%, var(--base)) 100%); }
.abs { position: absolute; }
h1 { font-weight: 700; letter-spacing: -.035em; line-height: 1.06; text-wrap: balance; }
.logo { display: block; height: 44px; }
.chip { display: inline-block; background: var(--c); color: var(--on-c); font-weight: 700; line-height: 1; border-radius: 999px; letter-spacing: -.01em;
  font-size: 32px; padding: 14px 24px; }
.solid .chip { background: #fff; color: #14151B; }
.meta { color: var(--soft); font-size: 29px; line-height: 1.2; }
.pic { position: absolute; overflow: hidden; background: {{ edge or '#15161D' }}; }
.pic > img { position: relative; width: 100%; height: 100%; object-fit: cover; object-position: {{ focus }}; display: block; }
.pic.fit > img { object-fit: contain; object-position: center; padding: {{ '4%' if edge else '0' }}; }
.pic > img.under { position: absolute; inset: -40px; width: calc(100% + 80px); height: calc(100% + 80px); padding: 0; object-fit: cover; filter: blur(30px) brightness(.55); }
.fade { position: absolute; left: 0; right: 0; }
.num { font-weight: 700; line-height: .92; letter-spacing: -.055em; white-space: nowrap; }
@@@SM@@@ FILE templates/cards/_kart_js.html
<script>
function fitH(el, max, min) { var fs = parseFloat(getComputedStyle(el).fontSize); while (el.scrollHeight > max && fs > (min || 22)) { fs -= 2; el.style.fontSize = fs + "px"; } }
function fitW(el) { var max = el.parentElement.clientWidth, r = document.createRange(); r.selectNodeContents(el);
  var fs = parseFloat(getComputedStyle(el).fontSize); while (r.getBoundingClientRect().width > max && fs > 40) { fs -= 4; el.style.fontSize = fs + "px"; } }
document.fonts.ready.then(function () {
  document.querySelectorAll("[data-fitw]").forEach(fitW);
  document.querySelectorAll("[data-max]").forEach(function (e) { fitH(e, +e.dataset.max); });
  document.querySelectorAll("[data-col]").forEach(function (c) {          // sütun taşarsa başlık küçülür
    var h = c.querySelector("h1"); if (!h) return; var fs = parseFloat(getComputedStyle(h).fontSize);
    while (c.scrollHeight > c.clientHeight + 1 && fs > 40) { fs -= 2; h.style.fontSize = fs + "px"; } });
  Promise.all([].slice.call(document.images).map(function (i) {
    return i.complete ? 1 : new Promise(function (r) { i.onload = i.onerror = r; }); })).then(function () { window.__ready = true; });
});
</script>
@@@SM@@@ SHA
f0eeb03974aacdacc417c5c5b181bd340e566c69ed867ae1afa13b43cb4d3d70 haberbot/app.py
3c3d942b057ce5d93a8e7732add1f0685829c8aa25265765523fa2bdde11ae3c haberbot/covers.py
ded01cddf6fec2429089b3a7ae5ace12efefd6319828a0a146eb3867ce6d96a4 haberbot/prompts.py
03702e40c76d700638d5eb0f0e14a85402105719dd9cd72b870047b5d7f39c00 haberbot/site.py
ab601dbd9b8fd6fc0487cb04974174434ae9b973f7649fba4df4fd596367bdd6 haberbot/visuals.py
8e4eeb0260823a035c52cde4254fa03762bd330a51e290377b74d85d71ff07e6 static/site.js
540545d2093c5cda99d9ad034231328eebff74b90dca47c7390c02504e6bc402 static/style.css
e2d587df8446fbdacdf5e4022679fa3957515d8e22cf6d8026c50f264547cbbb templates/base.html
dfc0dd52d7f940c06c83333e5bab9de057eb5d9e108bfd7940f0973625028b7c templates/cards/manset.html
13cc0219d3c8c9d6c159bbf9c7a2d39101664178b795a1ac10abe12b84dcc57e templates/cards/og.html
f89ac9df49f6a12e69adb95c873d93b4ec383ddbba199a712f4e9c8474b9c050 templates/privacy.html
a7c4f282d60f3951f38a878f1ecd2f545f3081b559aae564256a1360c5bde26c tests/test_core.py
073f2dcb26cb24629d833b5d960977e5c8612806a03f17f151d78834b039bbe9 tests/test_home.py
d113393c42f2c1968c3bac45c30d47a70bc3298c3484cc997b346f7a6b285281 tests/test_instagram.py
bcb28ad5a89c2a8fcde33b3b377796a7709c25be944e765650b4a1470b9cc53c static/theme.js
3a4a085965632a9a2ac62fcb0f1e1ed5eefef7197eee86b2c8b77f4a4dcd8936 templates/cards/_kart.html
e88323b80972ce4b4c0cc52936839968d504e9405c80c49f9904c6828aa11cc0 templates/cards/_kart_js.html

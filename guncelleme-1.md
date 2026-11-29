SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -20,5 +20,5 @@
 from .util import clip, hours_since, iso, local, log, now_utc, parse_iso, slugify, tr_date
 
-ASSET_V = "23"
+ASSET_V = "24"
 FOREIGN_PRICE = re.compile(r"(?=.*fiyat)(?=.*(\$|€|£|¥|dolar|euro|avro|sterlin|yuan|yen\b))", re.I)
 WHY_RE = re.compile(r"<p><strong>Neden önemli\?</strong>\s*(.*?)</p>", re.S)
--- a/static/style.css
+++ b/static/style.css
@@ -256,5 +256,6 @@
   box-shadow: 2px 4px 12px rgba(0, 0, 0, .08); transition: transform .4s var(--ease), box-shadow .4s var(--ease); }
 .rcard:hover { transform: scale(1.015); box-shadow: 2px 8px 28px rgba(0, 0, 0, .12); }
-.rcard img { aspect-ratio: 4 / 3; object-fit: cover; width: 100%; }
+.rcard-ph { display: block; position: relative; overflow: hidden; aspect-ratio: 4 / 3; background: var(--bg-alt); }
+.rcard-ph img, .rcard-ph .ph-art { width: 100%; height: 100%; aspect-ratio: auto; object-fit: cover; display: block; }
 .rcard-body { padding: 18px 22px 24px; display: grid; gap: 6px; }
 .rcard h3 { margin: 0; font-size: 20px; line-height: 1.24; letter-spacing: -.016em; font-weight: 700; text-wrap: pretty; }
@@ -349,6 +350,9 @@
 /* sığdırılan görselin (ekran görüntüsü, koyu ekran fotoğrafı) arkasında kendi bulanık hâli: boş kenar kalmaz */
 .fit-bg { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; transform: scale(1.2);
-  filter: blur(28px) saturate(1.1) brightness(.9); pointer-events: none; }
-.card .ph, .next-img, .row-img { position: relative; }
+  filter: blur(28px) saturate(1.1) brightness(.9); pointer-events: none; display: none; }
+/* bulanık zemin yalnızca kendi çerçevesinin içinde: çerçevesi bilinmeyen yerde hiç görünmez (sayfaya taşmasın) */
+.card .ph, .next-img, .row-img, .rcard-ph, .art-media .ph { position: relative; overflow: hidden; }
+.card .ph > .fit-bg, .next-img > .fit-bg, .row-img > .fit-bg, .rcard-ph > .fit-bg, .art-media .ph > .fit-bg,
+.slide-media > .fit-bg { display: block; }
 .slide-media img.is-fit { position: absolute; }
 .slide-media .ph-art, .art-media .ph-art { position: absolute; inset: 0; height: 100%; aspect-ratio: auto; }
@@ -497,5 +501,5 @@
 .slide-top .badge { font-size: 12px; padding: 6px 10px; }
 .slide.dark .badge.new { background: rgba(48, 209, 88, .22); color: #7CF0A0; }
-.is-read .ph img, .is-read .ph .ph-art, .is-read > img, .is-read > .ph-art, .is-read .row-img img, .is-read .row-img .ph-art { filter: saturate(.55); opacity: .72; }
+.is-read .ph img, .is-read .ph .ph-art, .is-read > img, .is-read > .ph-art, .is-read .row-img img, .is-read .row-img .ph-art, .is-read .rcard-ph img, .is-read .rcard-ph .ph-art { filter: saturate(.55); opacity: .72; }
 .is-read h2 a, .is-read h3 a, .is-read h3, .is-read .row-title { color: var(--ink-2); }
 .since { display: flex; align-items: center; gap: 8px; margin-block: -4px 14px; font-size: 14px; color: var(--ink-2); }
--- a/templates/_macros.html
+++ b/templates/_macros.html
@@ -22,5 +22,5 @@
 {% macro rcard(p) %}
 <a class="rcard" href="{{ p.url }}" style="--c:{{ p.cat_color }}" data-id="{{ p.id }}" data-ts="{{ p.ts }}">
-  {{ img(p) }}
+  <span class="rcard-ph">{{ img(p) }}</span>
   <div class="rcard-body">
     <span class="card-top"><span class="eyebrow sm">{{ p.cat_label }}</span></span>
@@@SM@@@ SHA
258237c4b7fd9db23f0e6ecc15ee3ff29df9087ecfcceb10a9d5e77ffe1e1fed haberbot/site.py
c5565cf45e192c99372d0c1354b3caf70e133502b60b1021bd2337af933799a0 static/style.css
759527d2c00688d05ac5e8f17644adafa8737f6bcd6caa375812c8ff4139bb7f templates/_macros.html

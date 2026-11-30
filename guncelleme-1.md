SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/config.yaml
+++ b/config.yaml
@@ -188,11 +188,30 @@
     - ["c70726c28f", "b99febacda"]   # GTA 6 lansman fragmanı (19 Eki ↔ 15 Eki)
     - ["346e3cd8ab", "b99febacda"]   # GTA 6 lansman fragmanı (23 Eki ↔ 15 Eki)
+    - ["ec45de1bfb", "ca6bf131f2"]   # OpenAI'ın Apple'a karşı davası (27 Kas ↔ 30 Kas, aynı dava; yeni haber kalır)
   relaunch:                          # ön izleme olarak açılıp asıl gelişmeyle güncellenen haber: yeni haber olarak yeniden yayınla
     - "248dd99ad3"                   # Tesla Roadster tanıtıldı (14 Eki "tanıtım tarihi" haberi olarak açılmıştı)
   retitle:
     "95a0ae8187": "Uygun fiyatlı elektrikli Dacia Hipster 2027'de geliyor"   # başlıkta yurtdışı fiyatı vardı
+  fix_text:                          # metin içi birebir düzeltmeler (başlık, özet, metin, paylaşım metni; bir kez uygulanır)
+    "dd259c8b8d": [["havüleleri", "havaleleri"]]
+    "8090aaa5fd": [["sınır sistem", "sinir sistem"], ["Sınır sistem", "Sinir sistem"]]
+    "90f92d6497": [["30# Çikolata", "30# Choco-SEB"]]
+    "df06500275": [["0.5 ms", "0,5 ms"]]
+    "a4d7e41388": [["yapay zekâ", "yapay zeka"]]
+    "a6411f26f6": [["Billboard Top 200", "Billboard 200"]]
+    "0b8d0c3c6f": [["cD Projekt Red", "CD Projekt Red"]]
   unpublish:                         # doğrulanmamış söylenti (tam otonomda yayımlanmamalıydı)
     - "1ede6986ae"                   # "Yenilenen MacBook Pro tasarımı ortaya çıktı" (27 Eki, sızıntı)
   fix_posts:                         # yazım, büyük-küçük harf, kategori düzeltmeleri (bir kez uygulanır; adres değişmez)
+    # 30 Kasım video öncesi denetim: anlatım bozukluğu, yanlış ifade, eksik bilgi
+    "dd259c8b8d": {title: "Anthropic'in kuantum sonrası şifrelemeyi kırmanın yolunu bulduğu bildirildi", short_title: "Anthropic'ten kuantum sonrası şifreleme bulgusu", seo_title: "Anthropic'in ML-KEM şifrelemesini kırdığı bildirildi"}
+    "8090aaa5fd": {title: "Biyonik el teknolojisinde bir ilk: Dokunma hissi veren protez evde kullanılmaya başlandı"}
+    "f5656c2391": {title: "Epic Games Store'un bu haftaki ücretsiz oyunu Strange Antiquities", seo_title: "Epic Games ücretsiz oyun: Strange Antiquities (3-10 Aralık)", summary: "Epic Games Store, bulmaca macera oyunu Strange Antiquities'i 3-10 Aralık tarihleri arasında ücretsiz sunacak. Bu sürede kütüphaneye eklenen oyun hesapta kalıcı olarak kalacak."}
+    "e096ecc690": {title: "BMW, CarPlay Ultra'yı neden desteklemeyeceğini açıkladı"}
+    "ec131d857e": {title: "WhatsApp iOS desteği sona erdi: Eski iPhone'larda çalışmayacak"}
+    "e5e6b9c9db": {title: "Türkiye'de erişime engellenen Steam oyunu sayısı 1.281'e yükseldi", seo_title: "Türkiye'de engellenen Steam oyunu sayısı 1.281'e yükseldi"}
+    "016ec6bb17": {title: "Lenovo, dahili bataryalı taşınabilir akıllı monitörünü tanıttı", seo_title: "Lenovo Lecoo AI taşınabilir akıllı monitör tanıtıldı"}
+    "3e93c1756e": {title: "Kutudan virüslü çıkan Android telefonların sayısı hızla artıyor", summary: "Kullanıcıya ulaşmadan önce Android telefonlara yüklenen zararlı yazılımlar yaygınlaşıyor. Cihazın yazılımına yerleşen bu tehditler klasik yöntemlerle kolayca temizlenemiyor."}
+    "4d4b788c5c": {title: "Neuralink, ALS hastaları için LINK klinik çalışmasına hasta kabul etmeye başladı"}
     "73c7bf9f15": {title: "Mercedes-AMG GT SUV tanıtıldı: 1.153 beygir gücünde elektrikli SUV", seo_title: "Mercedes-AMG GT SUV tanıtıldı: 1.153 beygirlik elektrikli"}
     "787a9bdf1d": {title: "iPhone Duo tamir ücretleri açıklandı"}
@@ -426,8 +445,4 @@
     url: https://wccftech.com/feed/
     kind: media
-  - name: VideoCardz
-    url: https://videocardz.com/feed
-    kind: media
-    browser_ua: true      # bot kimliğini reddediyor
   - name: The Next Web
     url: https://thenextweb.com/feed
@@ -532,8 +547,4 @@
     url: https://www.thedrive.com/feed
     kind: media
-  - name: Autoblog
-    url: https://www.autoblog.com/rss.xml
-    kind: media
-    browser_ua: true      # bot kimliğini reddediyor
   - name: Teslarati
     url: https://www.teslarati.com/feed/
@@ -570,7 +581,4 @@
     url: https://the-decoder.com/feed/
     kind: media
-  - name: VentureBeat
-    url: https://venturebeat.com/category/ai/feed/
-    kind: media
 
   # ── Uzay ──
@@ -580,8 +588,4 @@
 
   # ── Türkiye (ek) ──
-  - name: Teknoseyir
-    url: https://teknoseyir.com/feed
-    kind: media
-    browser_ua: true      # bot kimliğini reddediyor
   - name: Technopat
     url: https://www.technopat.net/feed/
--- a/haberbot/app.py
+++ b/haberbot/app.py
@@ -14,4 +14,5 @@
 
 from . import guides as guidesmod
+from . import markets as marketsmod
 from . import photos, policy
 from . import report as reportmod
@@ -902,4 +903,30 @@
             st.save_post(p)
             log.info("Haber düzeltildi: %s (%s)", p["id"], ", ".join(ch))
+        # fix_text: {haber_id: [[eski, yeni], …]} → başlık, özet, metin ve paylaşım metinlerinde birebir değiştirme (bir kez)
+        for pid, pairs in (m.get("fix_text") or {}).items():
+            p = st.load_post(str(pid))
+            if not p or not isinstance(pairs, list):
+                continue
+            key = f"{pid}:t:{short_hash(json.dumps(pairs, ensure_ascii=False), n=8)}"
+            if key in done:
+                continue
+            done.append(key)
+            changed = []
+            for pair in pairs:
+                if not (isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0]):
+                    continue
+                old_s, new_s = str(pair[0]), str(pair[1])
+                for k in ("title", "short_title", "seo_title", "summary", "meta_description", "body"):
+                    if isinstance(p.get(k), str) and old_s in p[k]:
+                        p[k] = p[k].replace(old_s, new_s)
+                        changed.append(k)
+                if isinstance(p.get("carousel_points"), list):
+                    pts = [x.replace(old_s, new_s) if isinstance(x, str) else x for x in p["carousel_points"]]
+                    if pts != p["carousel_points"]:
+                        p["carousel_points"] = pts
+                        changed.append("carousel_points")
+            if changed:
+                st.save_post(p)
+                log.info("Haber metni düzeltildi: %s (%s)", p["id"], ", ".join(dict.fromkeys(changed)))
         for pid, title in (m.get("retitle") or {}).items():
             p = st.load_post(str(pid))
@@ -3535,4 +3562,9 @@
         self.maybe_weekly_report()
         self.listen(int(self.cfg.get("schedule", "listen_seconds", 120) or 0))
+        if not (self.cfg.mock or self.cfg.fixtures_dir):
+            try:
+                marketsmod.update(self.state)       # ana sayfadaki piyasa şeridi sayfaya gerçek değerlerle basılsın
+            except Exception as e:  # noqa: BLE001
+                log.warning("Piyasa verisi güncellenemedi: %s", e)
         self.store.save()
         if self._vis:
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -15,4 +15,5 @@
 from .covers import art_style
 from .guides import load_guides
+from .markets import view as markets_view
 from .guides import matches as guide_matches
 from .photos import is_portrait, plain_edge
@@ -21,5 +22,5 @@
 from .util import clip, hours_since, iso, local, log, now_utc, parse_iso, slugify, tr_date
 
-ASSET_V = "25"
+ASSET_V = "26"
 FOREIGN_PRICE = re.compile(r"(?=.*fiyat)(?=.*(\$|€|£|¥|dolar|euro|avro|sterlin|yuan|yen\b))", re.I)
 WHY_RE = re.compile(r"<p><strong>Neden önemli\?</strong>\s*(.*?)</p>", re.S)
@@ -148,4 +149,14 @@
     out.append({"key": "rss", "label": "RSS", "handle": "Besleme", "url": f"{site.get('url', '')}/feed.xml"})
     return out
+
+
+# Türkçe yayın yapan kaynaklar (Hakkında sayfasındaki sayım için)
+TR_SOURCES = {"Webrazzi", "Egirisim", "Webtekno", "ShiftDelete.Net", "DonanımHaber", "LOG", "Anadolu Ajansı", "Teknoseyir",
+              "Technopat", "Donanım Arşivi", "Chip Online", "Swipeline"}
+
+
+def news_age(p: dict) -> float:
+    """Haberin yaşı (saat): yayın ya da son güncelleme, hangisi daha yeniyse."""
+    return max(0.0, min(hours_since(p.get("published_at")), hours_since(p.get("refreshed_at") or p.get("published_at"))))
 
 
@@ -377,5 +388,7 @@
         for i, r in enumerate(p.get("photos") or []):
             local = bool(r.get("file")) and (cfg.images_dir / r["file"]).exists()
-            if not local and not r.get("src"):
+            if not local:
+                # kaynağın sunucusundan gösterilen ek görseller gösterilmez: kaynak siteler başka siteden gösterimi
+                # engelleyebiliyor (kırık görsel) ve bu fazlalar çoğu zaman kaynağın kendi "ilgili haber" görselleri
                 continue
             out.append({
@@ -473,5 +486,10 @@
         visible = [p for p in posts if p["hot"] >= 0]
         ranked = sorted(visible, key=lambda p: -p["hot"])
-        fresh = [p for p in ranked if hours_since(p.get("published_at")) <= 72 or p["hot"] >= 100]  # sabitlenen her zaman
+
+        def within(pool: list[dict], hours: float) -> list[dict]:
+            # ana sayfada eski haber durmaz: yayın ya da son güncelleme bu kadar saat içinde olmalı (sabitlenen her zaman)
+            return [p for p in pool if p["hot"] >= 100 or news_age(p) <= hours]
+        fresh = within(ranked, 48)
+        fresh += [p for p in within(ranked, 72) if p not in fresh]
         # Vitrinde (manşet + öne çıkanlar) her şirketten tek haber: aynı şirketin ikinci haberi aşağıdaki listelerde kalır
         used: set[str] = set()
@@ -500,12 +518,12 @@
             has = [p for p in pool if (p.get("disp") or {}).get("kind", "photo") != "art"]
             return has + [p for p in pool if p not in has]
-        featured = pick(photo_first(fresh + [p for p in ranked if p not in fresh]), n_feat, set(), max_per_cat)
+        featured = pick(photo_first(fresh), n_feat, set(), max_per_cat)
         shown = {p["id"] for p in featured}
-        top = pick(photo_first(ranked), 6, shown, min(2, max_per_cat) if max_per_cat else 0)
+        top = pick(photo_first(within(ranked, 72)), 6, shown, min(2, max_per_cat) if max_per_cat else 0)
         shown |= {p["id"] for p in top}
         latest = [p for p in visible if p["id"] not in shown and hours_since(p.get("published_at")) <= 48][:6]
         shown |= {p["id"] for p in latest}
         # "Kaçırmış olabilirsin": son iki haftanın ilgi çekici haberlerinden her ziyarette farklı dördü (tarayıcıda seçilir)
-        pool = sorted((p for p in visible if p["id"] not in shown and hours_since(p.get("published_at")) <= 24 * 14),
+        pool = sorted((p for p in visible if p["id"] not in shown and news_age(p) <= 24 * 5),
                       key=lambda p: (-(p.get("appeal") or 5), -p["ts"]))[:16]
         return {"featured": featured, "top": top, "latest": latest, "discover": pool, "shown": shown,
@@ -615,5 +633,6 @@
         rails = []
         for c in sorted(cats, key=lambda c: -c["count"]):
-            cp = [p for p in home["ranked"] if p["category"] == c["slug"] and p["id"] not in shown][:8]
+            cp = [p for p in home["ranked"] if p["category"] == c["slug"] and p["id"] not in shown
+                  and news_age(p) <= 24 * 5][:8]
             if len(cp) >= 3 and len(rails) < 3:
                 rails.append({"cat": c, "posts": cp})
@@ -622,5 +641,5 @@
         self._write("index.html", self.env.get_template("index.html").render(
             **ctx, featured=featured, top=home["top"], latest=home["latest"], discover=home["discover"],
-            rails=rails, tags=site["top_tags"],
+            rails=rails, tags=site["top_tags"], markets=markets_view(store.state),
             latest_iso=max((q["iso"] for q in posts), default=site["built_iso"]),
             latest_str=tr_date(max((q.get("published_at") or "" for q in posts), default=None), cfg.tz),
@@ -690,7 +709,16 @@
                 **ctx, guides=guides, canonical=f"{cfg.site_url}/rehber/"))
 
+        # Hakkında: rakamlar site her üretildiğinde güncel verilerden hesaplanır (elle yazılmış, eskiyen sayı yok)
+        first = min((q.get("published_at") or "" for q in posts if q.get("published_at")), default="")
+        src_tr = [s for s in cfg.sources if s.get("name") in TR_SOURCES]
+        about = {"posts": len(posts), "sources": len(cfg.sources), "sources_tr": len(src_tr),
+                 "sources_official": sum(1 for s in cfg.sources if s.get("kind") == "official"),
+                 "since": tr_date(first, cfg.tz, with_time=False) if first else "",
+                 "updated": sum(1 for q in posts if q.get("update_list")),
+                 "claims": sum(1 for q in posts if "iddia" in (q.get("flags") or []))}
         self._write("hakkinda/index.html", self.env.get_template("about.html").render(
-            **ctx, canonical=f"{cfg.site_url}/hakkinda/",
-            sources=[s for s in cfg.sources]))
+            **ctx, canonical=f"{cfg.site_url}/hakkinda/", about=about,
+            sources=[s for s in cfg.sources if s.get("kind") != "official"],
+            official=[s for s in cfg.sources if s.get("kind") == "official"]))
         self._write("gizlilik/index.html", self.env.get_template("privacy.html").render(
             **ctx, canonical=f"{cfg.site_url}/gizlilik/"))
--- a/static/site.js
+++ b/static/site.js
@@ -323,12 +323,20 @@
         }).catch(function () {});
       });
-      var btc = get("https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT").then(function (j) {
-        put("BTC", num(j.lastPrice), num(j.priceChangePercent), 0, "$");
-      }).catch(function () {});
+      var onBtc = function (j) { put("BTC", num(j.lastPrice), num(j.priceChangePercent), 0, "$"); };
+      var btc = get("https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT").then(onBtc).catch(function () {
+        return get("https://data-api.binance.vision/api/v3/ticker/24hr?symbol=BTCUSDT").then(onBtc).catch(function () {});
+      });
       Promise.all([fx, btc]).then(function () {
-        if (!mkt.classList.contains("loading")) return;
+        // tarayıcı güncelleyemediği kalemde sayfayla gelen değer 3 saatten eskiyse gizlenir; hiç değer yoksa şerit kaybolur
+        var at = Date.parse(mkt.getAttribute("data-at") || "");
+        var srvFresh = isFinite(at) && Date.now() - at < 3 * 3600 * 1000;
         mkt.classList.remove("loading");
-        mkt.querySelectorAll("[data-k]").forEach(function (it) { if (!seenK[it.getAttribute("data-k")]) it.hidden = true; });
-        if (!Object.keys(seenK).length) mkt.classList.add("gone");
+        var shown = 0;
+        mkt.querySelectorAll("[data-k]").forEach(function (it) {
+          var ok = seenK[it.getAttribute("data-k")] || (srvFresh && it.hasAttribute("data-srv"));
+          it.hidden = !ok;
+          if (ok) shown++;
+        });
+        mkt.classList.toggle("gone", !shown);
       });
     };
--- a/static/style.css
+++ b/static/style.css
@@ -110,4 +110,5 @@
   background-size: 200% 100%; animation: shimmer 1.3s linear infinite; }
 @keyframes shimmer { from { background-position: 200% 0; } to { background-position: -200% 0; } }
+.mkt.loading .mkt-v b:empty { display: inline-block; width: 4.4em; height: 1.15em; vertical-align: middle; }
 @media (max-width: 1099px) {
   .mkt { display: flex; overflow-x: auto; scroll-snap-type: x proximity; scrollbar-width: none; gap: 0;
@@ -470,4 +471,10 @@
 .prose li { margin: 8px 0; }
 .prose h3 { font-size: 21px; letter-spacing: -.02em; margin: 28px 0 8px; }
+/* Hakkında: rakamlarla */
+.prose .about-facts { list-style: none; padding: 0; margin: 0 0 8px; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
+.prose .about-facts li { margin: 0; padding: 18px 16px; border-radius: var(--r-md); background: var(--bg-alt); display: grid; gap: 6px; align-content: start; }
+.about-facts b { font-size: clamp(28px, 4vw, 38px); line-height: 1; letter-spacing: -.03em; font-variant-numeric: tabular-nums; }
+.about-facts span { font-size: 14px; line-height: 1.35; color: var(--ink-2); }
+@media (max-width: 699px) { .prose .about-facts { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
 .kunye { display: grid; grid-template-columns: max-content 1fr; gap: 10px 24px; font-size: 17px; margin: 16px 0; }
 .kunye dt { color: var(--muted); }
--- a/templates/index.html
+++ b/templates/index.html
@@ -32,11 +32,14 @@
     {% endif %}
   </div>
-  {# Canlı piyasalar: veri gelene kadar iskelet görünür (sayfa kaymaz), hiç veri gelmezse kaybolur #}
-  <div class="mkt loading" data-mkt role="list" aria-label="Piyasalar">
-    {% for k, name, sym, col in [("USD", "Dolar", "$", "#16A34A"), ("EUR", "Euro", "€", "#2563EB"), ("GBP", "Sterlin", "£", "#7C3AED"),
-                                 ("GRA", "Gram altın", "Au", "#C9930A"), ("XU100", "BIST 100", "B", "#E11D48"), ("BTC", "Bitcoin", "₿", "#F7931A")] %}
-    <div class="mkt-item" role="listitem" data-k="{{ k }}" style="--ic:{{ col }}">
+  {# Canlı piyasalar: site üretilirken alınan gerçek değerlerle basılır, tarayıcı dakikada bir günceller.
+     Değer yoksa şerit iskelet olarak bekler (rakam yazmaz); tarayıcı da veri alamazsa tamamen kaybolur. #}
+  {% set mk = {} %}{% for it in markets["items"] %}{% set _ = mk.update({it.k: it}) %}{% endfor %}
+  <div class="mkt{{ '' if mk else ' loading' }}" data-mkt data-at="{{ markets['at'] }}" role="list" aria-label="Piyasalar">
+    {% for k, name, sym in [("USD", "Dolar", "$"), ("EUR", "Euro", "€"), ("GBP", "Sterlin", "£"),
+                            ("GRA", "Gram altın", "Au"), ("XU100", "BIST 100", "B"), ("BTC", "Bitcoin", "₿")] %}
+    {% set it = mk.get(k) %}
+    <div class="mkt-item" role="listitem" data-k="{{ k }}"{% if mk and not it %} hidden{% endif %}{% if it %} data-srv="1"{% endif %}>
       <span class="mkt-ic" aria-hidden="true">{{ sym }}</span>
-      <span class="mkt-tx"><span class="mkt-n">{{ name }}</span><span class="mkt-v"><b>00,00</b><i></i></span></span>
+      <span class="mkt-tx"><span class="mkt-n">{{ name }}</span><span class="mkt-v"><b>{{ it.v if it else '' }}</b><i{% if it and it.cls %} class="{{ it.cls }}"{% endif %}>{{ it.ch if it else '' }}</i></span></span>
     </div>
     {% endfor %}
--- a/tests/test_covers.py
+++ b/tests/test_covers.py
@@ -35,2 +35,57 @@
     macros = (ROOT / "templates" / "_macros.html").read_text(encoding="utf-8")
     assert '<span class="rcard-ph">{{ img(p) }}</span>' in macros       # şerit kartında görsel kendi kutusunda
+
+
+def test_homepage_shows_only_recent_news():
+    from datetime import timedelta
+    old = dict(_v(9, 95), published_at=iso(now_utc() - timedelta(days=4)))          # ilgi puanı yüksek ama eski
+    posts = [old, _v(1, 90), _v(2, 80), _v(3, 70)]
+    home = SiteBuilder._home(posts, 3, 0)
+    assert "h9" not in [p["id"] for p in home["featured"] + home["top"]]
+    pinned = dict(old, hot=150)                                                       # manşete sabitlenen haber kalır
+    assert SiteBuilder._home([pinned, _v(1, 90)], 2, 0)["featured"][0]["id"] == "h9"
+    ancient = dict(_v(8, 5), published_at=iso(now_utc() - timedelta(days=9)))
+    assert "h8" not in [p["id"] for p in SiteBuilder._home([ancient] + posts, 3, 0)["discover"]]
+
+
+def test_market_strip_values():
+    from haberbot import markets as M
+    assert M.tr_number(50.8125, 2) == "50,81" and M.tr_number(5933.4, 0) == "5.933" and M.tr_number(58170.2, 0) == "58.170"
+    assert M.num("6.542,72") == 6542.72 and M.num("84812.33") == 84812.33
+    st = {}
+    data = {"USD": {"v": 50.81, "ch": 0.09}, "EUR": {"v": 55.41, "ch": -0.34}, "GBP": {"v": 66.41, "ch": 0.0},
+            "GRA": {"v": 5933.0, "ch": None}, "BTC": {"v": 58170.0, "ch": -3.86}}
+    assert M.update(st, fetcher=lambda: data) and not M.update(st, fetcher=lambda: data)   # 9 dakikada bir
+    v = M.view(st)
+    items = {x["k"]: x for x in v["items"]}
+    assert items["USD"]["v"] == "50,81" and items["USD"]["ch"] == "▲ %0,09" and items["EUR"]["cls"] == "dn"
+    assert items["BTC"]["v"] == "$58.170" and items["GRA"]["ch"] == "" and "XU100" not in items
+    st2 = {}
+    assert not M.update(st2, fetcher=lambda: {"USD": {"v": 1, "ch": 0}}) and M.view(st2)["items"] == []   # eksik veri
+    st["markets"]["at"] = "2020-01-01T00:00:00Z"
+    assert M.view(st)["items"] == []                                                  # çok eski değer gösterilmez
+    tpl = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
+    assert "00,00" not in tpl                                                         # yer tutucu rakam yok
+
+
+def test_text_fixes_remote_photos_and_about_page():
+    from tests.test_home import _App, _post
+    with _App() as (cfg, a):
+        p = _post(1, 2, title="Biyonik el sınır sistemine bağlandı", body="## Bölüm\n\nEl, sınır sistemine bağlanıyor.")
+        p["photos"] = [{"src": "https://kaynak.com/uzak.jpg", "credit": "Kaynak", "page": "https://kaynak.com/a",
+                        "remote": True, "w": 1600, "h": 900}]
+        a.store.save_post(p)
+        cfg.raw["maintenance"] = {"fix_text": {p["id"]: [["sınır sistem", "sinir sistem"]]}}
+        a.apply_maintenance()
+        q = a.store.load_post(p["id"])
+        assert "sinir sistemine" in q["title"] and "sinir sistemine" in q["body"]
+        q["body"] += " Sınır kapısı."                                   # bir kez uygulanır
+        a.store.save_post(q)
+        a.apply_maintenance()
+        assert "Sınır kapısı" in a.store.load_post(p["id"])["body"]
+        sb = SiteBuilder(cfg)
+        assert sb._photos(q, "x") == []                                 # kaynağın sunucusundaki görsel gösterilmez
+        sb.build()
+        about = (cfg.out_dir / "hakkinda" / "index.html").read_text(encoding="utf-8")
+        assert "yayımlanan haber" in about and "takip edilen kaynak" in about and "İddia" in about
+        assert "başka bir kaynak da doğrulayana kadar" not in about
--- a/tests/test_photos.py
+++ b/tests/test_photos.py
@@ -193,9 +193,10 @@
         assert view["cover_photo"]["file"] == "p1-g0.webp" and view["disp"]["file"] == "p1-g0.webp"
         assert view["img"] == "/img/p1-g0.webp" and view["slides"] == []
-        assert view["body_html"].count('<figure class="inl') == 4 and 'class="inl graphic"' in view["body_html"]
+        # kaynağın sunucusundan gösterilecek 5. görsel (grafik) sitede gösterilmez: kırık görsel riski
+        assert view["body_html"].count('<figure class="inl') == 3 and 'class="inl graphic"' not in view["body_html"]
         SiteBuilder(cfg).build()
         assert not (cfg.out_dir / "img" / "p1.webp").exists()            # yazılı kapak sitede kullanılmıyor
         html = (cfg.out_dir / cfg.post_path(p) / "index.html").read_text(encoding="utf-8")
-        assert "/img/p1-g3.webp" in html and "Görsel: Marka" in html and "https://x/doc.jpg" in html
+        assert "/img/p1-g3.webp" in html and "Görsel: Marka" in html and "https://x/doc.jpg" not in html
         assert html.index("/img/p1-g0.webp") < html.index('class="art-body"') < html.index("/img/p1-g1.webp")
         # düğmeler: başka foto, yazılı kapak, fotoğrafsız
@@ -211,5 +212,5 @@
         view = SiteBuilder(cfg)._post_view(p)
         assert view["cover_photo"]["file"] == "p1-g0.webp" and view["disp"]["kind"] == "photo"   # sitede yine fotoğraf
-        assert view["body_html"].count('<figure class="inl') == 4
+        assert view["body_html"].count('<figure class="inl') == 3
         a._on_button("g", "p1")                                # fotoğraflı kapağa dönüş
         assert a.store.load_post("p1")["image"]["source"] == "photo"
@@@SM@@@ FILE templates/about.html
{% extends "base.html" %}
{% block title %}Hakkında ve yayın ilkeleri | {{ site.name }}{% endblock %}
{% block description %}{{ site.name }} nasıl çalışır? Takip ettiğimiz kaynaklar, haberleri nasıl seçip yazdığımız, kaynak gösterme, doğruluk ve düzeltme ilkelerimiz.{% endblock %}
{% block main %}
<header class="page-head wrap" style="--c:#6E6E73">
  <span class="eyebrow">Hakkında</span>
  <h1>Kaynağıyla,<br>sakin ve net.</h1>
  <p>{{ site.description }}</p>
</header>
<article class="narrow prose">
  <ul class="about-facts" aria-label="Rakamlarla {{ site.name }}">
    <li><b>{{ "{:,}".format(about.posts).replace(",", ".") }}</b><span>yayımlanan haber{% if about.since %}<br>{{ about.since }} tarihinden beri{% endif %}</span></li>
    <li><b>{{ about.sources }}</b><span>takip edilen kaynak<br>({{ about.sources_tr }} Türkçe, {{ about.sources - about.sources_tr }} yabancı)</span></li>
    <li><b>{{ about.sources_official }}</b><span>şirketin resmi<br>duyuru sayfası</span></li>
    <li><b>15 dk</b><span>yeni haberlere<br>bakma sıklığı</span></li>
  </ul>

  <h2>{{ site.name }} nedir?</h2>
  <p>{{ site.name }}, dünyadan ve Türkiye'den teknoloji haberlerini Türkçe ve kaynağıyla aktaran bir haber sitesidir. Yeni telefonlar ve bilgisayarlar, yapay zeka, otomobil, oyun, uygulamalar, girişimler ve Türkiye'nin teknoloji gündemi başlıca konularımızdır. Her haberde bilginin nereden geldiği adıyla ve bağlantısıyla yazar.</p>

  <h2>Nasıl çalışıyoruz?</h2>
  <p>{{ site.name }}, yapay zeka destekli bir yayın masasıyla çalışır. Haberler şu adımlardan geçer:</p>
  <ol>
    <li><strong>Tarama.</strong> Teknoloji şirketlerinin resmi duyuru sayfaları ile Türkiye'nin ve dünyanın teknoloji, otomobil, oyun ve girişim yayınları on beş dakikada bir taranır.</li>
    <li><strong>Birleştirme.</strong> Aynı olayı veren farklı yayınlar tek haberde toplanır. Böylece bir gelişme sitede bir kez yer alır ve haberin altında onu veren tüm kaynaklar görünür.</li>
    <li><strong>Seçme.</strong> Yayın masası her gelişmeyi önem ve okur ilgisine göre değerlendirir. Okurlarımızın gerçekten bilmek isteyeceği haberler seçilir; tanıtım içerikleri, kaynağı belirsiz söylentiler ve küçük güncellemeler elenir.</li>
    <li><strong>Yazma.</strong> Seçilen haber, kaynaklardaki bilgilerle Türkçe olarak özgün biçimde yazılır. Kaynak metinler çevrilip kopyalanmaz.</li>
    <li><strong>Güncelleme.</strong> Yayımlanmış bir habere önemli yeni bilgi gelirse ayrı haber açılmaz; haber güncellenir ve neyin değiştiği tarihiyle haberin başında yazar.</li>
  </ol>
  <p>Haberler yayın masasının doğruluk kuralları çerçevesinde yayımlanır; bu durum her haberin altında belirtilir. Editör yayındaki haberleri izler, hatalı bulduklarını düzeltir ya da kaldırır.</p>

  <h2>Etiketler</h2>
  <ul>
    <li><strong>İddia.</strong> Resmî olarak doğrulanmamış, ancak tanınmış bir kaynağa dayanan bilgiler (ör. bilinen bir sızıntı kaynağı, sertifika kayıtları, büyük bir yayının haberi) bu etiketle verilir; başlıkta da bunun bir iddia olduğu belli edilir ve bilgi kaynağına atfedilir.</li>
    <li><strong>Güncellendi.</strong> Yayımlandıktan sonra yeni gelişmeyle güncellenen haberlerde görünür. Haberin başında güncellemenin tarihi ve kısa açıklaması yer alır.</li>
    <li><strong>Yeni.</strong> Son ziyaretinden bu yana yayımlanan haberleri gösterir.</li>
  </ul>

  <h2 id="ilkeler">Yayın ilkelerimiz</h2>
  <ul>
    <li><strong>Her haberde kaynak.</strong> Haberin dayandığı tüm kaynaklar adıyla ve bağlantısıyla belirtilir.</li>
    <li><strong>Kopyalama yok.</strong> Kaynak metinler çevrilip aktarılmaz; bilgiler özetlenip kendi cümlelerimizle yazılır.</li>
    <li><strong>Uydurma yok.</strong> Kaynaklarda olmayan rakam, tarih, alıntı ya da bilgi eklenmez.</li>
    <li><strong>Söylentiye yer yok.</strong> Kaynağı belirsiz söylentiler ve kaynakları birbiriyle çelişen haberler yayımlanmaz. Tanınmış bir kaynağa dayanan doğrulanmamış bilgiler yalnızca "İddia" etiketiyle ve kaynağına açıkça atfedilerek verilir.</li>
    <li><strong>Fotoğraflar kaynağıyla.</strong> Haberlerde öncelikle ilgili şirketin yayımladığı görseller, bunlar yoksa haberin kaynağında yayımlanan görseller kullanılır. Her fotoğrafın altında sahibi ve bağlantısı yer alır. Kaynakta uygun görsel yoksa aynı konudaki önceki haberlerimizden birinin fotoğrafı kullanılabilir; bu fotoğrafların notunda “arşiv” yazar. Fotoğraf bulunamayan haberlerde habere özel renkli bir zemin kullanılır.</li>
    <li><strong>Kaldırma talepleri.</strong> Bir fotoğrafın ya da metnin hak sahibiysen ve kaldırılmasını istiyorsan {% if site.contact_email %}<strong>{{ site.contact_email }}</strong> adresine{% else %}bize{% endif %} yaz; talebini hızla değerlendiririz.</li>
    <li id="duzeltme"><strong>Düzeltme.</strong> Hatalı bir bilgi fark edersek haberi düzeltir ya da kaldırırız; güncellenen haberlerde neyin değiştiği ve tarihi haberin başında yazar. Hata bildirimlerini {% if site.contact_email %}<strong>{{ site.contact_email }}</strong> adresinden{% else %}iletişim sayfasından{% endif %} alırız.</li>
  </ul>

  {% if legal.owner %}
  <h2>Sorumlu editör</h2>
  <p>{{ site.name }}'nin yayın ilkelerini belirleyen ve yayımlanan haberlerden sorumlu olan editör <strong>{{ legal.owner }}</strong>'dir. Yayın masasının seçtiği ve yazdığı haberler bu ilkelere göre yayımlanır; editör yayındaki haberleri izler, gerektiğinde düzeltir ya da kaldırır.</p>
  {% endif %}

  <h2>Takip ettiğimiz kaynaklar</h2>
  {% if official %}<h3>Şirketlerin resmi duyuruları</h3>
  <p>{% for s in official %}{{ s.name }}{{ ', ' if not loop.last }}{% endfor %}.</p>{% endif %}
  <h3>Yayınlar</h3>
  <p>{% for s in sources %}{{ s.name }}{{ ', ' if not loop.last }}{% endfor %}.</p>

  <h2>Takip et</h2>
  <p>Haberlerin seçkisini {% if site.instagram %}Instagram'da <a href="https://www.instagram.com/{{ site.instagram }}/" rel="noopener">@{{ site.instagram }}</a> hesabımızdan ve {% endif %}<a href="{{ site.base }}/feed.xml">RSS beslememizden</a> takip edebilirsin.</p>

  <h2>İletişim</h2>
  <p>{% if site.contact_email %}Hata bildirimi, öneri ve telif talepleri için: <strong>{{ site.contact_email }}</strong>. {% endif %}Künye ve ayrıntılar: <a href="{{ site.base }}/iletisim/">İletişim ve künye</a> · <a href="{{ site.base }}/gizlilik/">Gizlilik ve çerez politikası</a>.</p>
</article>
{% endblock %}
@@@SM@@@ FILE haberbot/markets.py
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
@@@SM@@@ SHA
704518bf6256a32ab8c618079ae3a77fd146e06889693b657ec053f4023d29e2 config.yaml
9a65552ae0325602b1b64715938c71a2c3e0e77f5f5ed8d294e4461e91f95735 haberbot/app.py
a84848996b49fd4fee1debcc029199a8cb14d823cd8152402e07e5d3b5996e2a haberbot/site.py
5c50afc880f78bb1331aaf4f592b35b21f3a692ae528006a35b5e5e6a7cc1e6e static/site.js
2886b55725b6355c007236a0da3de566126e86cf685c5b4b320275f2b31c9317 static/style.css
888d2cd3a11c8ae78e3670f45692b60cbed16c5b5bc1a88a4d8e60da4344913d templates/about.html
107157c1f7194836f34f92a2d854246b1566a1a599db611c53173117fc0f8997 templates/index.html
adc2381b6ddc6aa8681cc30571392b8105f2da0a99069ff2756f15ef91e0d943 tests/test_covers.py
2649dd72a30c02ad6c102379ee64af64a35d6061343b92f59169332baecc9725 tests/test_photos.py
8707a73c7954cf9c3961ec7d7d5432044607fb0c2395c7279214239e6ffc0795 haberbot/markets.py

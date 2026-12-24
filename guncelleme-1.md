SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/config.yaml
+++ b/config.yaml
@@ -136,5 +136,5 @@
   photo_policy: any                # Kasım 2026: kullanıcı kararıyla kaynak fotoğraflarına geri dönüldü
   photo_redo_since: "2026-12-10"  # bu tarihten beri yayımlanan fotoğrafsız / Wikipedia görselli haberler bir kez yeniden denenir
-  photo_retry: [6e5288e1e7]       # bu haberlerin görselleri bir kez yeniden seçilir (Galaxy Fit 4 haberine Fit 3 fotoğrafı gelmişti)
+  photo_retry: [6e5288e1e7, 5ce91c2e00, 1a3def2e63]   # görselleri bir kez yeniden seçilecek haberler (yanlış model fotoğrafı)
   press_hosts: [apple.com, samsung.com, blog.google, googleblog.com, google.com, openai.com, anthropic.com,
                 microsoft.com, nvidia.com, sony.com, playstation.com, xbox.com, nintendo.com, tesla.com, togg.com.tr,
--- a/haberbot/app.py
+++ b/haberbot/app.py
@@ -3467,4 +3467,6 @@
             log.info("Konuyla eşleşmeyen Wikipedia görseli kaldırıldı: %s (%s)", p["id"], ph[0].get("alt"))
 
+    PHOTO_RETRY_V = 2
+
     def redo_recent_photos(self, per_run: int = 6) -> None:
         """Tek seferlik: "yalnızca basın görseli" kuralının açık olduğu dönemde (24 Kasım 2026'dan beri) fotoğrafsız kalan
@@ -3482,7 +3484,7 @@
         # photo_retry: ayarlarda adı geçen haberlerin görselleri koşula bakılmadan bir kez daha seçilir
         retry = [p for p in (self.store.load_post(str(x)) for x in self.cfg.get("images", "photo_retry", []) or [])
-                 if p and f"{p['id']}:r" not in done and not p.get("photos_removed")]
+                 if p and f"{p['id']}:{self.PHOTO_RETRY_V}" not in done and not p.get("photos_removed")]
         for p in retry:
-            done.append(f"{p['id']}:r")
+            done.append(f"{p['id']}:{self.PHOTO_RETRY_V}")
         todo = retry + [p for p in self.store.posts()
                 if (p.get("published_at") or "") >= since and p["id"] not in done and not p.get("photos_removed")
@@ -3610,4 +3612,10 @@
                 w = None
             vetted = self._vet_photos(d, [w]) if w else []
+        # başka modelin fotoğrafı ("Fit 4" haberinde Fit 3): uygun başka görsel varsa hiç kullanılmaz
+        exact = [g for g in vetted if not photos.other_model(d.get("title", ""), photos.file_label(g.get("src") or "",
+                                                                                                  g.get("alt") or ""))]
+        if exact and len(exact) < len(vetted):
+            log.info("Fotoğraf: %d görsel başka bir modele ait, kullanılmadı (%s)", len(vetted) - len(exact), d.get("id"))
+            vetted = exact
         recent = self._recent_covers(d.get("id") or "") if len(vetted) > 1 else []
         got = photos_by_quality(vetted, (lambda g: bool(g.get("dh")) and any(photos.same_photo(int(g["dh"], 16), h)
--- a/haberbot/photos.py
+++ b/haberbot/photos.py
@@ -97,4 +97,19 @@
     name = name if re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]{3}", name) and not re.fullmatch(r"[\w]{18,}", name) else ""
     return " / ".join(x for x in (name[:70], (alt or "").strip()[:60]) if x)
+
+
+_MODEL = re.compile(r"([a-zçğıöşü]{2,})[ _-]?(\d{1,4}[a-z]?)(?![a-z0-9])")
+
+
+def other_model(title: str, label: str) -> bool:
+    """Dosya adı / açıklama, başlıktaki ürünün başka bir modelini mi söylüyor? ("Galaxy Fit 4" haberinde galaxy-fit-3-….jpg)"""
+    norm = lambda s: re.sub(r"[()\[\]+%.,:;'’\"]+", " ", (s or "").lower()).replace("_", " ").replace("-", " ")  # noqa: E731
+    want: dict[str, set[str]] = {}
+    for w, n in _MODEL.findall(re.sub(r" +", " ", norm(title))):
+        want.setdefault(w, set()).add(n)
+    have = _MODEL.findall(re.sub(r" +", " ", norm(label)))
+    if any(n in want.get(w, ()) for w, n in have):
+        return False
+    return any(w in want and n not in want[w] for w, n in have)
 
 
@@ -275,6 +290,6 @@
     """Görseli indirir; küçük geldiyse aynı fotoğrafın özgün boyutunu dener ve büyük olanı döndürür."""
     im = fetch_image(url, referer)
-    if im is not None and im.width >= FULL_W:
-        return im
+    if im is not None and not 560 <= im.width < FULL_W:
+        return im                       # zaten büyük; ya da "ilgili haberler" kutusundaki minik görsel (büyütülmez, elenir)
     for u in originals(url)[:2]:
         big = fetch_image(u, referer)
--- a/tests/test_photos.py
+++ b/tests/test_photos.py
@@ -601,2 +601,20 @@
     from haberbot.site import render_body
     assert "259,99\u00a0TL" in render_body("Fiyat 259,99 TL oldu.")
+
+
+def test_wrong_model_photo_is_recognised():
+    from haberbot.photos import other_model
+    fit = "Galaxy Fit 4 sızdı: Samsung'un yeni akıllı bilekliği"
+    assert other_model(fit, "galaxy-fit-3-offwhite-sofa") and not other_model(fit, "Samsung-Galaxy-Fit-4-render")
+    assert other_model("Nothing Phone (5a) Lite özellikleri", "nothing-phone-4a")
+    assert not other_model("Nothing Phone (5a) Lite özellikleri", "nothing-phone-5a-lite / Phone (5a)")
+    assert not other_model("iPhone 20 Pro iddiaları", "l-intro-1797882895") and not other_model("Apple yatırımı", "iphone-18")
+    assert not other_model("GTA 6 ve GTA 5 karşılaştırması", "gta-5-kapak")
+
+
+def test_tiny_related_thumbnails_are_not_enlarged(monkeypatch):
+    from haberbot import photos
+    big = _photo("#446", size=(1920, 1080), seed=1)
+    files = {"https://s.com/a-347x151.jpg": big.resize((347, 195)), "https://s.com/a.jpg": big}
+    monkeypatch.setattr(photos, "fetch_image", lambda u, *a, **k: files.get(u))
+    assert photos.fetch_best("https://s.com/a-347x151.jpg").width == 347
@@@SM@@@ SHA
6f866742f7db288887754210756b159d8b2997dd2e6c1c9b00eb4f0b882109b3 config.yaml
746f40a28b7d6a09e458c6574844630eb660ac9e6d23f6b3f2ce0f6e58166950 haberbot/app.py
9937ecc3e0cb13cadcca081b4752c8aef55a53af123997d7d85188a77e9bb7fe haberbot/photos.py
18097bedd5f5e3c35c41579cb0cd3d2224cb255a650224f62973ab8b87a6a920 tests/test_photos.py

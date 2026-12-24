SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/haberbot/app.py
+++ b/haberbot/app.py
@@ -3641,6 +3641,5 @@
                    "graphic": bool(p.get("graphic")), "cover_ok": bool(p.get("cover_ok", not p.get("graphic"))),
                    "sharp": p.get("sharp"), "src_w": p["image"].width}
-            if p.get("dh"):
-                rec["dh"] = p["dh"]
+            rec["dh"] = p.get("dh") or photos.fingerprint(p["image"])
             if p.get("archive"):
                 rec["archive"] = True
--- a/haberbot/photos.py
+++ b/haberbot/photos.py
@@ -337,4 +337,8 @@
 
 
+def fingerprint(im: Image.Image) -> str:
+    return f"{_dhash(im):016x}"
+
+
 def cover_hash(path) -> int | None:
     """Kayıtlı fotoğrafın parmak izi (aynı kapağın yakın günlerde tekrarını bulmak için)."""
@@ -523,5 +527,5 @@
             hashes.append(h)
             picked.append({"image": im, "src": c["url"], "credit": s.get("name") or urlsplit(url).netloc,
-                           "page": url, "alt": c["alt"], "kind": c["kind"], "src_kind": s.get("kind") or "media", "dh": f"{h:016x}",
+                           "page": url, "alt": c["alt"], "kind": c["kind"], "src_kind": s.get("kind") or "media", "dh": fingerprint(im),
                            **classify(im)})
             n += 1
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -28,4 +28,9 @@
 WHY_RE = re.compile(r"<p><strong>Neden önemli\?</strong>\s*(.*?)</p>", re.S)
 H2_RE = re.compile(r"<h[1-3]>(.*?)</h[1-3]>", re.S)
+
+
+def img_ver(rec: dict) -> str:
+    """Fotoğraf yenilenince adresi de değişsin: dosya adı aynı kalıyor, tarayıcı ve Cloudflare eskisini 4 saat saklıyordu."""
+    return f"?v={rec['dh'][:8]}" if rec.get("dh") else ""
 
 
@@ -390,5 +395,5 @@
             "img": disp_url,
             "og_file": f"{p['id']}-og.jpg" if has_og and not (old_og and disp_url) else "",
-            "abs_og": (og := f"{cfg.site_url}/img/{p['id']}-og.jpg" if has_og and not (old_og and disp_url)
+            "abs_og": (og := f"{cfg.site_url}/img/{p['id']}-og.jpg{img_ver((p.get('photos') or [{}])[0])}" if has_og and not (old_og and disp_url)
                        else f"{cfg.site_url}{disp_url[len(b):]}" if disp_url else f"{cfg.site_url}/static/og-default.jpg"),
             "og_w": disp.get("w") if old_og and disp_url else 1200, "og_h": disp.get("h") if old_og and disp_url else 630,
@@ -445,5 +450,5 @@
             out.append({
                 "file": r.get("file") or "",
-                "url": f"{b}/img/{r['file']}" if local else r["src"],
+                "url": f"{b}/img/{r['file']}{img_ver(r)}" if local else r["src"],
                 "remote": not local,
                 "graphic": bool(r.get("graphic")),
@@ -490,5 +495,5 @@
             # kenarları düz renkse (beyaz zeminli ürün fotoğrafı) arkası o renk olur
             fit = bool(pick.get("graphic")) or is_portrait(pick)
-            return {"kind": "photo", "file": pick["file"], "url": f"{b}/img/{pick['file']}", "w": pick.get("w") or 1600,
+            return {"kind": "photo", "file": pick["file"], "url": f"{b}/img/{pick['file']}{img_ver(pick)}", "w": pick.get("w") or 1600,
                     "h": pick.get("h") or 900, "credit": pick.get("credit") or "", "page": pick.get("page") or "",
                     "focus": p.get("photo_focus") or "50% 40%", "fit": fit,
--- a/tests/test_photos.py
+++ b/tests/test_photos.py
@@ -193,5 +193,5 @@
         assert view["hero_stat"] == ""                                     # "15 bin €" yurtdışı fiyatı öne çıkarılmaz
         assert view["cover_photo"]["file"] == "p1-g0.webp" and view["disp"]["file"] == "p1-g0.webp"
-        assert view["img"] == "/img/p1-g0.webp" and view["slides"] == []
+        assert view["img"].split("?")[0] == "/img/p1-g0.webp" and view["slides"] == []
         # kaynağın sunucusundan gösterilecek 5. görsel (grafik) sitede gösterilmez: kırık görsel riski
         assert view["body_html"].count('<figure class="inl') == 3 and 'class="inl graphic"' not in view["body_html"]
@@ -619,2 +619,15 @@
     monkeypatch.setattr(photos, "fetch_image", lambda u, *a, **k: files.get(u))
     assert photos.fetch_best("https://s.com/a-347x151.jpg").width == 347
+
+
+def test_replaced_photo_gets_a_new_address():
+    from haberbot.site import SiteBuilder, img_ver
+    assert img_ver({"dh": "0123456789abcdef"}) == "?v=01234567" and img_ver({}) == ""
+    with _App() as (cfg, a):
+        got = [{"image": _photo("#446", seed=1), "src": "https://x/1.jpg", "credit": "M", "page": "https://p", "alt": "",
+                "kind": "og", "graphic": False, "sharp": 40.0}]
+        a.store.save_post(_post())
+        p = a.store.load_post("p1")
+        assert a._attach_photos(p, draft=False, got=got)
+        v = SiteBuilder(cfg)._post_view(p)
+        assert v["disp"]["url"].endswith("p1-g0.webp?v=" + p["photos"][0]["dh"][:8]) and "-og.jpg?v=" in v["abs_og"]
@@@SM@@@ SHA
80ed44f6a5c6025c8e40d86865f46eabffcd6185ea3a61e59a44ff1c70a686d4 haberbot/app.py
28947e6da010c5a37cab7c6301e85dbcae7d2e550b1fbb97c381274c2e3c9aac haberbot/photos.py
0e73dcb63db02339e2e9ec5a2373b7c82bf76a3c25ad1d7b5e4dbaeab3f1185c haberbot/site.py
683f64e780f583999f8a6f8e6cad0d54d08c15125e9e0fb76764b3ff529c6fa7 tests/test_photos.py

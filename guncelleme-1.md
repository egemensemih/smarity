SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/config.yaml
+++ b/config.yaml
@@ -136,4 +136,5 @@
   photo_policy: any                # Kasım 2026: kullanıcı kararıyla kaynak fotoğraflarına geri dönüldü
   photo_redo_since: "2026-12-10"  # bu tarihten beri yayımlanan fotoğrafsız / Wikipedia görselli haberler bir kez yeniden denenir
+  photo_retry: [6e5288e1e7]       # bu haberlerin görselleri bir kez yeniden seçilir (Galaxy Fit 4 haberine Fit 3 fotoğrafı gelmişti)
   press_hosts: [apple.com, samsung.com, blog.google, googleblog.com, google.com, openai.com, anthropic.com,
                 microsoft.com, nvidia.com, sony.com, playstation.com, xbox.com, nintendo.com, tesla.com, togg.com.tr,
--- a/haberbot/app.py
+++ b/haberbot/app.py
@@ -3340,5 +3340,6 @@
             thumbs = [photos.thumb_jpeg(g["image"]) for g in got]
             out = self.llm.json(self.cfg.get("ai", "triage_model", "gemini-flash-lite-latest"), photo_system(),
-                                photo_user(d.get("title", ""), d.get("summary", ""), len(got), archive), PHOTO_SCHEMA,
+                                photo_user(d.get("title", ""), d.get("summary", ""), len(got), archive,
+                                           [photos.file_label(g.get("src") or "", g.get("alt") or "") for g in got]), PHOTO_SCHEMA,
                                 max_tokens=800, images=thumbs)
         except Exception as e:  # noqa: BLE001
@@ -3479,5 +3480,10 @@
         done = self.state.setdefault("photo_redo4", [])
         folder = self.cfg.images_dir
-        todo = [p for p in self.store.posts()
+        # photo_retry: ayarlarda adı geçen haberlerin görselleri koşula bakılmadan bir kez daha seçilir
+        retry = [p for p in (self.store.load_post(str(x)) for x in self.cfg.get("images", "photo_retry", []) or [])
+                 if p and f"{p['id']}:r" not in done and not p.get("photos_removed")]
+        for p in retry:
+            done.append(f"{p['id']}:r")
+        todo = retry + [p for p in self.store.posts()
                 if (p.get("published_at") or "") >= since and p["id"] not in done and not p.get("photos_removed")
                 and hours_since(p.get("published_at")) >= 6
@@ -3490,5 +3496,5 @@
             old = list(p.get("photos") or [])
             small = (self._has_display_photo(p, folder) and not self._cover_portrait(p)
-                     and any(r.get("credit") != "Wikipedia" for r in old))
+                     and any(r.get("credit") != "Wikipedia" for r in old) and p not in retry)
             if self._attach_photos(p, draft=False, better_than=self._cover_width(p) if small else 0):
                 p["updated_at"] = p.get("updated_at") or p.get("published_at")
--- a/haberbot/photos.py
+++ b/haberbot/photos.py
@@ -16,5 +16,5 @@
 import re
 from pathlib import Path
-from urllib.parse import parse_qs, quote, urljoin, urlsplit, urlunsplit
+from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit, urlunsplit
 
 import requests
@@ -90,4 +90,11 @@
         out.append(urlunsplit((p.scheme, p.netloc, path, "", "")))
     return [x for x in dict.fromkeys(out) if x and x != u]
+
+
+def file_label(src: str, alt: str = "") -> str:
+    """Fotoğraf editörüne ipucu: dosya adı (çoğu zaman modelin adını taşır) ve kısa açıklama."""
+    name = re.sub(r"\.\w{3,5}$", "", unquote(urlsplit(src or "").path.rsplit("/", 1)[-1]))
+    name = name if re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]{3}", name) and not re.fullmatch(r"[\w]{18,}", name) else ""
+    return " / ".join(x for x in (name[:70], (alt or "").strip()[:60]) if x)
 
 
--- a/haberbot/prompts.py
+++ b/haberbot/prompts.py
@@ -732,4 +732,8 @@
   (an app logo on a phone or on a designed scene, a product render), as long as no headline text is added on it.
 When unsure whether an image fits, keep it but put it after the clearer ones.
+The EXACT subject comes first: for a story about a new model, a picture or render of that model always goes before a photo
+of the previous generation or of another model of the brand, even if the older model's photo looks nicer. The file names in
+the list often name the model (e.g. "galaxy-fit-3-sofa.jpg" is NOT the Galaxy Fit 4); use them to tell similar products
+apart. If an image of the exact subject exists, drop the older model's photos.
 
 DROP only what clearly does not belong: advertisements and shopping/deal promos, thumbnails of other articles, unrelated
@@ -747,10 +751,11 @@
 
 
-def photo_user(title: str, summary: str, n: int, archive: bool = False) -> str:
+def photo_user(title: str, summary: str, n: int, archive: bool = False, names: list[str] | None = None) -> str:
     note = ("\nTHESE ARE FILE PHOTOS from our earlier stories, not from this story's sources. Be strict here: keep an image "
             "only if it clearly shows this story's MAIN subject itself (the same app, product, model, company or person "
             "the title is about). Drop images of a different product of the same brand or shop, of a related company, or "
             "of an unrelated event. Keeping none is fine.") if archive else ""
-    return f"STORY TITLE: {title}\nSUMMARY: {summary}\nNUMBER OF IMAGES: {n} (numbered 0 to {n - 1} in order){note}"
+    files = "\nFILE NAMES: " + " · ".join(f"{i}: {x}" for i, x in enumerate(names)) if any(names or []) else ""
+    return f"STORY TITLE: {title}\nSUMMARY: {summary}\nNUMBER OF IMAGES: {n} (numbered 0 to {n - 1} in order){files}{note}"
 
 
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -32,4 +32,5 @@
 def render_body(md: str) -> str:
     safe = htmlmod.escape(drop_lead_heading(md or ""), quote=False)
+    safe = re.sub(r"(?<=\d) (?=(?:TL|GB|TB|MP|mAh|Hz|kWh|km)\b)", "\u00a0", safe)   # sayı ile birimi satır sonunda ayrılmasın
     out = markdown.markdown(safe, extensions=["sane_lists", "tables"], output_format="html")
     out = re.sub(r'href="(?!https?://)[^"]*"', 'href="#"', out)
--- a/tests/test_photos.py
+++ b/tests/test_photos.py
@@ -587,2 +587,16 @@
     assert [g["src"] for g in photos_by_quality(got, lambda g: g["src"] == "a")] == ["b", "a"]
     assert [g["src"] for g in photos_by_quality(got[:1], lambda g: True)] == ["a"]       # tek fotoğrafsa yine kullanılır
+
+
+def test_photo_editor_sees_file_names():
+    from haberbot.photos import file_label
+    from haberbot.prompts import photo_user
+    assert file_label("https://x.com/a/galaxy-fit-3-offwhite-sofa.jpg?w=500", "Fit 3 kanepede") == "galaxy-fit-3-offwhite-sofa / Fit 3 kanepede"
+    assert file_label("https://x.com/RQwj3qAdtQZre7rrgkmWxQ.jpg") == ""
+    assert "0: galaxy-fit-4 · 1: " in photo_user("T", "S", 2, names=["galaxy-fit-4", ""])
+    assert "FILE NAMES" not in photo_user("T", "S", 2, names=["", ""])
+
+
+def test_number_and_unit_stay_together():
+    from haberbot.site import render_body
+    assert "259,99\u00a0TL" in render_body("Fiyat 259,99 TL oldu.")
@@@SM@@@ SHA
f076e5f71479954c379131aea855c0edee5b2121643660eb70307886c9a55f53 config.yaml
0b4f7143188266f0bc2b7f1cff8025cad782c573a10625fb88a9cc2f8092d4f6 haberbot/app.py
57f66a8345b3b933651c0a81afadabdcb9294921c03f3f927ccfbc4c56d9ee90 haberbot/photos.py
c8ef494bb9d1e0d7665844068c2d0783c461b021948f7ccd22b42e72ab657631 haberbot/prompts.py
a9f43b641096c53630df95ed7ae69901d93e04bb6679f125eec65b843c011425 haberbot/site.py
70651e4a84fc26eea268c4444a96915290311733f0fc6267133e91f87e79f4a6 tests/test_photos.py

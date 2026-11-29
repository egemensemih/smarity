SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/config.yaml
+++ b/config.yaml
@@ -120,5 +120,5 @@
   # any: kaynak haberin görselleri de kullanılır (eski davranış).
   photo_policy: any                # Kasım 2026: kullanıcı kararıyla kaynak fotoğraflarına geri dönüldü
-  photo_redo_since: "2026-11-24"  # bu tarihten beri yayımlanan fotoğrafsız / Wikipedia görselli haberler bir kez yeniden denenir
+  photo_redo_since: "2026-11-21"  # bu tarihten beri yayımlanan fotoğrafsız / Wikipedia görselli haberler bir kez yeniden denenir
   press_hosts: [apple.com, samsung.com, blog.google, googleblog.com, google.com, openai.com, anthropic.com,
                 microsoft.com, nvidia.com, sony.com, playstation.com, xbox.com, nintendo.com, tesla.com, togg.com.tr,
@@ -151,7 +151,7 @@
   instagram_every_post: false      # false: her haber paylaşılmaz; sosyal medya masası seçer (gönderi + hikâye / hikâye / hiç)
   instagram_daily_posts: 4         # günlük en fazla kalıcı gönderi (her gönderinin hikâyesi de atılır)
-  instagram_daily_stories: 7       # günlük en fazla hikâye (gönderilerin hikâyeleri dahil)
+  instagram_daily_stories: 5       # günlük en fazla hikâye (gönderilerin hikâyeleri dahil)
   instagram_post_min: 8            # masanın gönderi için istediği en düşük puan (1–10)
-  instagram_story_min: 6           # hikâye için en düşük puan
+  instagram_story_min: 7           # hikâye için en düşük puan (ayrıca önem ya da masa puanı 8+ ve gerçek fotoğraf)
   instagram_visual_check: true     # görsel yönetmen her kartı paylaşımdan önce inceler (uygun değilse başka hâli dener ya da paylaşmaz)
   instagram_visual_min: 7          # görsel kontrolünde geçmek için en düşük puan (1–10)
--- a/haberbot/app.py
+++ b/haberbot/app.py
@@ -2480,10 +2480,22 @@
         fmt, score = out.get("format"), int(out.get("score") or 0)
         post_min = int(self._ig_cfg("instagram_post_min", 8) or 0)
-        story_min = int(self._ig_cfg("instagram_story_min", 6) or 0)
-        if fmt == "post" and (not posts_left or score < post_min):
+        story_min = int(self._ig_cfg("instagram_story_min", 7) or 0)
+        imp = int(post.get("importance") or 0)
+        real_photo = bool(ph) and not ph.get("graphic")
+        note = ""
+        if fmt == "post" and (not posts_left or score < post_min or not real_photo):
             fmt = "story"
         if fmt == "story" and (not stories_left or score < story_min):
             fmt = "none"
+        elif fmt == "story" and score < 8 and imp < 8:
+            # hikâye de seçkidir: geniş kitleyi ilgilendirmeyen, orta önemdeki haber (ör. az bilinen bir yazılımın
+            # güvenlik sorunu, sürücü hatası, küçük uygulama uyarısı) paylaşılmaz
+            fmt, note = "none", "Önem ve ilgi puanı hikâye için yetersiz."
+        if fmt in IG_FORMATS and not real_photo and score < 9:
+            # fotoğrafsız (yalnızca yazılı) ya da ekran görüntülü kart Instagram'da zayıf durur
+            fmt, note = "none", "Gerçek fotoğrafı olmadığı için Instagram'a gönderilmedi."
         reason = clip(str(out.get("reason") or "").strip(), 300)
+        if note:
+            reason = clip(f"{note} {reason}".strip(), 300)
         votes = [{"role": v.get("role"), "format": v.get("format"), "score": v.get("score"),
                   "reason": clip(str(v.get("reason") or ""), 200)} for v in out.get("votes") or [] if isinstance(v, dict)]
@@ -2989,5 +3001,5 @@
         d["image"] = self.vis.make_hero(d, hero)
 
-    def _vet_photos(self, d: dict, got: list[dict]) -> list[dict]:
+    def _vet_photos(self, d: dict, got: list[dict], archive: bool = False) -> list[dict]:
         """Yapay zeka fotoğraf editörü: kaynak sayfadan gelen görsellerden habere ait olmayanları (reklam, alışveriş
         önerisi, başka haberin küçük resmi…) ve üstüne başlık / yazı basılmış olanları ayıklar, en iyi görseli başa alır.
@@ -2998,5 +3010,5 @@
             thumbs = [photos.thumb_jpeg(g["image"]) for g in got]
             out = self.llm.json(self.cfg.get("ai", "triage_model", "gemini-flash-lite-latest"), photo_system(),
-                                photo_user(d.get("title", ""), d.get("summary", ""), len(got)), PHOTO_SCHEMA,
+                                photo_user(d.get("title", ""), d.get("summary", ""), len(got), archive), PHOTO_SCHEMA,
                                 max_tokens=800, images=thumbs)
         except Exception as e:  # noqa: BLE001
@@ -3006,4 +3018,10 @@
         texty, wanted = set(idx(out.get("text"))), list(dict.fromkeys(idx(out.get("keep"))))
         keep = [i for i in wanted if i not in texty]
+        if not keep:
+            # Editör hiçbirini seçmediyse kaynak haberin bu haber için seçtiği ana görsel (og / besleme görseli) kalır:
+            # yayıncının kendi kapağıdır, konuyla ilgisi kesindir. Üzerinde başlık yazısı olan yine kullanılmaz.
+            keep = [i for i, g in enumerate(got) if g.get("kind") in ("og", "feed") and i not in texty][:1]
+            if keep:
+                log.info("Fotoğraf editörü görsel seçmedi; kaynağın ana görseli kullanılıyor (%s)", d.get("id"))
         if len(keep) < len(got):
             log.info("Fotoğraf editörü %d görseli ayıkladı: %d ilgisiz, %d üzerinde yazı var (%s)", len(got) - len(keep),
@@ -3126,9 +3144,14 @@
         if not since:
             return
-        done = self.state.setdefault("photo_redo2", [])      # 2: bulanık kapaklar da (netlik ölçümü eklendi)
+        # 3: fotoğraf editörü gevşetildi, kaynağın ana görseli ve arşiv görseli eklendi; fotoğrafsız, dikey kapaklı,
+        # yalnızca Wikipedia görselli ya da bulanık kapaklı haberler yeniden denenir
+        done = self.state.setdefault("photo_redo3", [])
+        folder = self.cfg.images_dir
         todo = [p for p in self.store.posts()
                 if (p.get("published_at") or "") >= since and p["id"] not in done and not p.get("photos_removed")
                 and (p.get("image") or {}).get("source") != "ai"
-                and (all(r.get("credit") == "Wikipedia" for r in p.get("photos") or []) or self._cover_blurry(p))][:per_run]
+                and (not self._has_display_photo(p, folder) or self._cover_portrait(p)
+                     or all(r.get("credit") == "Wikipedia" for r in p.get("photos") or [])
+                     or self._cover_blurry(p))][:per_run]
         for p in todo:
             done.append(p["id"])
@@ -3149,4 +3172,12 @@
             self.store.save_post(p)
         del done[:-400]
+
+    def _cover_portrait(self, p: dict) -> bool:
+        """Sitede kapak olarak gösterilen fotoğraf dikey mi (yatay alanda yalnızca bir şeridi görünür)."""
+        f = (p.get("image") or {}).get("photo")
+        rec = next((r for r in p.get("photos") or [] if f and r.get("file") == f), None)
+        if rec is None:
+            rec = next((r for r in p.get("photos") or [] if r.get("file")), None)
+        return bool(rec) and photos.is_portrait(rec)
 
     def _cover_blurry(self, p: dict) -> bool:
@@ -3216,4 +3247,8 @@
             vetted = self._vet_photos(d, [w]) if w else []
         got = photos_by_quality(vetted)
+        if not got or all(not g.get("graphic") and photos.is_portrait(g) for g in got):
+            # son çare: aynı konudaki yakın tarihli haberimizin net, yatay fotoğrafı (yalnızca dikey görsel varsa öne geçer)
+            arch = self._archive_photo(d)
+            got = ([arch] if arch else []) + got
         if not got:
             return False
@@ -3229,4 +3264,6 @@
                    "graphic": bool(p.get("graphic")), "cover_ok": bool(p.get("cover_ok", not p.get("graphic"))),
                    "sharp": p.get("sharp"), "src_w": p["image"].width}
+            if p.get("archive"):
+                rec["archive"] = True
             if len([r for r in recs if r.get("file")]) < keep:
                 name = f"{d['id']}-g{len([r for r in recs if r.get('file')])}.webp"
@@ -3245,4 +3282,54 @@
             self._make_og(d)
         return True
+
+    def _archive_photo(self, d: dict, days: int = 120, limit: int = 4) -> dict | None:
+        """Kaynaklarda da Wikipedia'da da uygun görsel yoksa: aynı şirket / ürün / kişi hakkındaki yakın tarihli
+        haberlerimizin net, yatay, yazısız fotoğrafları aday olur (arşiv görseli; sitede "arşiv" notuyla, sahibi yine
+        belirtilir). Fotoğraf editörü yalnızca bu haberin asıl konusunu gösteren adayı seçer (ör. PlayStation 5 haberine
+        aynı marketin drone fotoğrafı ya da Telegram haberine HomePod fotoğrafı gelmez); uygun aday yoksa hiçbiri."""
+        from PIL import Image
+        keys = [guidesmod._low(n).strip() for n in self._photo_names(d)[:2] if n and len(n.strip()) >= 3]
+        if not keys:
+            return None
+        folder = self.cfg.images_dir
+        found: list[tuple[int, dict, dict]] = []
+        for p in self.store.posts():
+            if p["id"] == d.get("id"):
+                continue
+            if hours_since(p.get("published_at")) > 24 * days or len(found) >= 12:
+                break
+            ents = {guidesmod._low(e).strip() for e in p.get("entities") or []}
+            title = guidesmod._low(p.get("title", ""))
+            rank = next((i for i, k in enumerate(keys)
+                         if k in ents or re.search(r"(?<![\w])" + re.escape(k) + r"(?![\w])", title)), None)
+            if rank is None:
+                continue
+            for r in p.get("photos") or []:
+                w, h = r.get("w") or 0, r.get("h") or 0
+                if (not r.get("file") or r.get("graphic") or r.get("archive") or not r.get("cover_ok", True)
+                        or w < photos.HERO_W or not h or w < h * 1.3
+                        or (r.get("sharp") is not None and r["sharp"] < photos.SHARP_MIN)
+                        or (r.get("credit") == "Wikipedia" and photos.wiki_bad(r.get("src", ""), r.get("alt", "")))
+                        or not (folder / r["file"]).exists()):
+                    continue
+                found.append((rank, r, p))
+                break
+        found.sort(key=lambda x: x[0])              # kararlı: aynı sırada en yeni haber önce
+        cands = []
+        for rank, r, p in found[:limit]:
+            try:
+                im = Image.open(folder / r["file"]).convert("RGB")
+            except OSError:
+                continue
+            cands.append({"image": im, "src": r.get("src") or "", "credit": r.get("credit") or "",
+                          "page": r.get("page") or "", "alt": r.get("alt") or "", "kind": "archive", "graphic": False,
+                          "cover_ok": True, "sharp": r.get("sharp"), "archive": True, "from": p["id"]})
+        if not cands or not self.llm:
+            return None                      # arşiv görseli editör onayı olmadan kullanılmaz
+        kept = self._vet_photos(d, cands, archive=True)
+        if kept is cands or not kept:
+            return None
+        log.info("Fotoğraf: arşivden kullanıldı (%s ← %s, %s)", d.get("id"), kept[0]["from"], kept[0]["credit"])
+        return kept[0]
 
     def _reorder_photos(self, d: dict, where: str, order: list[dict]) -> None:
--- a/haberbot/photos.py
+++ b/haberbot/photos.py
@@ -266,10 +266,40 @@
 
 
+def is_portrait(rec: dict) -> bool:
+    """Dikey ya da kareye yakın görsel: yatay kapak alanında kırpılınca yalnızca bir şerit kalır (ör. ayakta duran konsol)."""
+    w, h = rec.get("w") or 0, rec.get("h") or 0
+    if not (w and h) and rec.get("image") is not None:
+        w, h = rec["image"].size
+    return bool(w and h and h > w * 0.9)
+
+
+def plain_edge(path) -> str | None:
+    """Görselin kenarları tek renk mi (ör. beyaz zeminli ürün fotoğrafı)? Öyleyse o renk (#rrggbb): sığdırılan görselin
+    arkasına bulanık kopyası yerine bu düz renk konur, görsel çerçeveyle kesintisiz birleşir."""
+    try:
+        with Image.open(path) as im:
+            im = im.convert("RGB")
+            im.thumbnail((200, 200))
+            w, h = im.size
+            px = im.load()
+            edge = [px[x, y] for x in range(w) for y in (0, 1, h - 2, h - 1)] + \
+                   [px[x, y] for y in range(h) for x in (0, 1, w - 2, w - 1)]
+    except Exception:  # noqa: BLE001
+        return None
+    n = len(edge)
+    mean = [sum(c[i] for c in edge) / n for i in range(3)]
+    spread = max((sum((c[i] - mean[i]) ** 2 for c in edge) / n) ** 0.5 for i in range(3))
+    if spread > 10:
+        return None
+    return "#%02x%02x%02x" % tuple(round(v) for v in mean)
+
+
 def hero_rank(rec: dict) -> int:
-    """Kapak / manşet sırası: 0 büyük ve net gerçek fotoğraf · 1 net ama küçük · 2 bulanık · 3 ekran görüntüsü / grafik."""
+    """Kapak / manşet sırası: 0 büyük ve net yatay gerçek fotoğraf · 1 net ama küçük · 2 bulanık ya da dikey ·
+    3 ekran görüntüsü / grafik."""
     if rec.get("graphic"):
         return 3
     sharp = rec.get("sharp")
-    if sharp is not None and sharp < SHARP_MIN:
+    if (sharp is not None and sharp < SHARP_MIN) or is_portrait(rec):
         return 2
     return 0 if (rec.get("w") or 0) >= HERO_W and rec.get("cover_ok", True) else 1
--- a/haberbot/prompts.py
+++ b/haberbot/prompts.py
@@ -141,4 +141,7 @@
           corporate partnerships and MoUs, enterprise software, developer tools, cloud deals
         - niche gadgets from little-known brands, very cheap or entry-level products, minor accessories
+        - security flaws and malware in little-known software, drivers, plug-ins or enterprise tools (a file manager, a Windows
+          driver, a NAS model) unless millions of ordinary users must act; warnings that only affect old OS versions;
+          energy, nuclear and heavy-industry news without a consumer angle; local events, courses and NGO programmes ≤5
         - research papers, lab and university research, AI safety studies, robotics demos without a product
         - vague rumors from unknown accounts and unsourced leaks, teasers without details, unboxings, hands-ons, reviews,
@@ -253,5 +256,6 @@
 hardware, season updates/DLC/previews/remasters, car news that only matters abroad (foreign-market prices, US-only charging
 or tax matters, trucks and fleet orders, trims, concepts), local news from other countries, B2B/enterprise (data centres,
-supercomputers, chip supply, factories, R&D centres, partnerships), niche gadgets from little-known brands, research
+supercomputers, chip supply, factories, R&D centres, partnerships), niche gadgets from little-known brands, security
+flaws in little-known software or drivers, energy/industry news without a consumer angle, local events, research
 papers and AI safety studies, thin rumors from unknown accounts (accessory or case leaks, vague "might" stories), reviews,
 opinions, buying guides and "best X" lists, store campaigns and sponsored brand events, defence and weapons news, minor
@@ -574,24 +578,36 @@
     return """You are the photo editor of a Turkish tech news site. You receive candidate images scraped from the source
 pages of ONE news story, numbered in the order they are attached (0, 1, 2, …), and the story's title and summary.
-Return in "keep" the numbers of the images that clearly belong to THIS story: the product, car, device, game, company,
-people, place or event the story is about, or a screenshot / chart / document of it. Order "keep" from the best image to
-show at the top of the article (a clear, attractive photo of the main subject) to the least important.
-Drop everything else, in particular: advertisements and shopping/deal promos (unrelated products such as keychains,
-mice, scales, gadgets for sale), thumbnails of other articles, unrelated products or cars, logos and banners of the news
-outlet, author photos, app-store badges, generic stock images that do not show the subject. Also drop: a company's
-headquarters, office building or store front (unless the story is about that building), a bare logo or app icon on a
-plain background, AI-generated illustrations and clip-art (circuit-board brains, glowing robots), and pictures of a
-different company or product than the one the story is about (e.g. Sony's building for a CD Projekt game).
-When unsure, drop it.
+Return in "keep" the numbers of the images that belong to THIS story, ordered from the best image to show at the top of
+the article (a clear, attractive, horizontal photo of the main subject) to the least important.
+
+KEEP (an article needs an image; a reasonable image is far better than none):
+- the product, car, device, game, app, service, company, people, place or event the story is about, or a screenshot,
+  chart or document of it;
+- the subject's ecosystem and context: e.g. CarPlay on a car dashboard for a story about a carmaker and CarPlay, a phone
+  showing the app for a story about that app, the game's artwork, the company's CEO, the product family;
+- the lead image the source article chose for this story, including a styled editorial illustration of the app or brand
+  (an app logo on a phone or on a designed scene, a product render), as long as no headline text is added on it.
+When unsure whether an image fits, keep it but put it after the clearer ones.
+
+DROP only what clearly does not belong: advertisements and shopping/deal promos, thumbnails of other articles, unrelated
+products or cars, logos and banners of the news outlet itself, author photos, app-store badges, a company headquarters,
+office building or store front (unless the story is about that building), a bare logo file on a plain white/transparent
+background, AI-generated clip-art (circuit-board brains, glowing robots), and pictures that would mislead the reader about
+the subject (e.g. Sony's building for a CD Projekt game).
+
 Return in "text" the numbers of ALL images (kept or not) that have words ADDED ON TOP of the picture by a publisher: a
 headline or title, a caption, a slogan, "NEW" / "LEAKED" / "BREAKING" style banners, price tags, big outlet logos, or a
 thumbnail / collage designed with words. Our site prints its own headline next to the image, so such images look like a
 second, clashing headline and are never shown. Text that is naturally part of the scene does NOT count (a sign, a license
-plate, a brand name or model badge on the product, an app on a phone screen, a slide on a stage behind a speaker, a
+plate, a brand name, logo or model badge on the product, an app on a phone screen, a slide on a stage behind a speaker, a
 screenshot of the product's own interface), and neither does a small, unobtrusive watermark in a corner."""
 
 
-def photo_user(title: str, summary: str, n: int) -> str:
-    return f"STORY TITLE: {title}\nSUMMARY: {summary}\nNUMBER OF IMAGES: {n} (numbered 0 to {n - 1} in order)"
+def photo_user(title: str, summary: str, n: int, archive: bool = False) -> str:
+    note = ("\nTHESE ARE FILE PHOTOS from our earlier stories, not from this story's sources. Be strict here: keep an image "
+            "only if it clearly shows this story's MAIN subject itself (the same app, product, model, company or person "
+            "the title is about). Drop images of a different product of the same brand or shop, of a related company, or "
+            "of an unrelated event. Keeping none is fine.") if archive else ""
+    return f"STORY TITLE: {title}\nSUMMARY: {summary}\nNUMBER OF IMAGES: {n} (numbered 0 to {n - 1} in order){note}"
 
 
@@ -628,9 +644,17 @@
   {max(1, posts_per_day - 1)}–{posts_per_day} posts on a busy day of ~15 stories; most days fewer is better than weak posts.
   Every post is also shared as a story.
-- "story": a 24-hour story. Notable, broadly interesting stories that are worth a glance but not worth a permanent spot.
-  Target about {max(1, stories_per_day - 1)}–{stories_per_day} stories per day in total (stories of posts included).
-- "none": do not share. Niche, specialist, B2B or industry-only news, routine software betas and minor updates, price
-  lists and campaigns, small funding rounds, stock and earnings news (unless huge and widely known), rumors and leaks,
-  stories very similar to something already shared today.
+- "story": a 24-hour story. Stories that a large share of the audience cares about today but that are not worth a
+  permanent spot: a popular app's (WhatsApp, Instagram, YouTube, Google, ChatGPT) new feature that many people will use,
+  a new phone/console/car people want and its Türkiye price, a big game's news, a Türkiye rule or fee that affects many
+  users. Target at most {stories_per_day} stories per day in total (stories of posts included); 2–3 strong ones beat 5
+  average ones.
+- "none": do not share. This is the right answer for most stories. Niche, specialist, B2B or industry-only news; security
+  flaws in little-known software, drivers or enterprise tools (e.g. a file manager or a Windows driver issue) unless
+  millions of ordinary users must act now; warnings that affect only users of old OS versions; minor app tweaks; routine
+  software betas and updates; weekly free-game giveaways; price lists and campaigns; small funding rounds; stock and
+  earnings news (unless huge and widely known); rumors and leaks; local events; energy/industry news without a consumer
+  angle; stories very similar to something already shared today.
+TEST: would Webtekno's or ShiftDelete.Net's Instagram account (millions of followers) put this in a story today? If you
+are not sure, the answer is "none".
 
 THE THREE EDITORS (each votes format, score 1–10 and one short reason in Turkish)
@@ -644,5 +668,7 @@
 DECISION
 - Final "format": "post" only if at least two editors vote "post" and the desk score is 8 or more and post budget remains;
-  "story" if the desk score is 6 or more and story budget remains; otherwise "none".
+  "story" if the desk score is 7 or more and story budget remains; otherwise "none".
+- Score honestly: 6 or lower for anything only a minority of readers would care about. A story without a real photo of
+  its subject is never shared.
 - Respect the remaining budget for today; never lower the bar just because budget is left late in the day.
 - Balance: avoid two posts about the same brand or topic on the same day; vary categories when quality is equal.
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -16,9 +16,10 @@
 from .guides import load_guides
 from .guides import matches as guide_matches
+from .photos import is_portrait, plain_edge
 from .store import Store
 from .textfix import primary_key, tag_display
 from .util import clip, hours_since, iso, local, log, now_utc, parse_iso, slugify, tr_date
 
-ASSET_V = "24"
+ASSET_V = "25"
 FOREIGN_PRICE = re.compile(r"(?=.*fiyat)(?=.*(\$|€|£|¥|dolar|euro|avro|sterlin|yuan|yen\b))", re.I)
 WHY_RE = re.compile(r"<p><strong>Neden önemli\?</strong>\s*(.*?)</p>", re.S)
@@ -383,5 +384,5 @@
                 "remote": not local,
                 "graphic": bool(r.get("graphic")),
-                "credit": r.get("credit") or "",
+                "credit": (r.get("credit") or "") + (" (arşiv)" if r.get("archive") and r.get("credit") else ""),
                 "page": r.get("page") or "",
                 "alt": clip(r.get("alt") or f"{short}: {r.get('credit') or 'habere ait'} fotoğrafı ({i + 1})", 125),
@@ -418,10 +419,15 @@
         # Önce gerçek fotoğraflar (en büyüğü), yoksa ekran görüntüsü / grafik (kırpılmadan, sığdırılarak).
         if pick is None:
-            big = sorted((r for r in recs if (r.get("w") or 0) >= 600), key=lambda r: (bool(r.get("graphic")), -(r.get("w") or 0)))
+            big = sorted((r for r in recs if (r.get("w") or 0) >= 600),
+                         key=lambda r: (bool(r.get("graphic")), is_portrait(r), -(r.get("w") or 0)))
             pick = big[0] if big else None
         if pick:
+            # ekran görüntüsü ve dikey görsel kırpılmaz: bütünüyle, arkasında kendi bulanık hâliyle gösterilir;
+            # kenarları düz renkse (beyaz zeminli ürün fotoğrafı) arkası o renk olur
+            fit = bool(pick.get("graphic")) or is_portrait(pick)
             return {"kind": "photo", "file": pick["file"], "url": f"{b}/img/{pick['file']}", "w": pick.get("w") or 1600,
                     "h": pick.get("h") or 900, "credit": pick.get("credit") or "", "page": pick.get("page") or "",
-                    "focus": p.get("photo_focus") or "50% 40%", "fit": bool(pick.get("graphic"))}
+                    "focus": p.get("photo_focus") or "50% 40%", "fit": fit,
+                    "edge": plain_edge(cfg.images_dir / pick["file"]) if fit else None}
         if img.get("source") in ("ai", "fallback") and (cfg.images_dir / f"{p['id']}.webp").exists():
             return {"kind": "image", "file": f"{p['id']}.webp", "url": f"{b}/img/{p['id']}.webp", "w": 1280, "h": 960,
@@ -490,7 +496,11 @@
                         used.add(p["ekey"])
             return out
-        featured = pick(fresh + [p for p in ranked if p not in fresh], n_feat, set(), max_per_cat)
+        def photo_first(pool: list[dict]) -> list[dict]:
+            # vitrin (manşet, öne çıkanlar) fotoğraflı haberlerle dolar; fotoğrafsız haber yalnızca yer kalırsa girer
+            has = [p for p in pool if (p.get("disp") or {}).get("kind", "photo") != "art"]
+            return has + [p for p in pool if p not in has]
+        featured = pick(photo_first(fresh + [p for p in ranked if p not in fresh]), n_feat, set(), max_per_cat)
         shown = {p["id"] for p in featured}
-        top = pick(ranked, 6, shown, min(2, max_per_cat) if max_per_cat else 0)
+        top = pick(photo_first(ranked), 6, shown, min(2, max_per_cat) if max_per_cat else 0)
         shown |= {p["id"] for p in top}
         latest = [p for p in visible if p["id"] not in shown and hours_since(p.get("published_at")) <= 48][:6]
--- a/static/style.css
+++ b/static/style.css
@@ -347,5 +347,5 @@
   opacity: .32; background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M15.6 7.2A4.8 4.8 0 1 0 10.8 12a4.8 4.8 0 1 1-4.8 4.8' fill='none' stroke='%23fff' stroke-width='3.6' stroke-linecap='round'/%3E%3Ccircle cx='19' cy='3.2' r='1.9' fill='%23fff'/%3E%3C/svg%3E") center / contain no-repeat; }
 /* ekran görüntüsü / grafik ana görsel olunca kırpılmaz */
-img.is-fit { object-fit: contain !important; background: transparent !important; position: relative; z-index: 1; }
+img.is-fit { object-fit: contain !important; background: var(--fit-edge, transparent) !important; position: relative; z-index: 1; }
 /* sığdırılan görselin (ekran görüntüsü, koyu ekran fotoğrafı) arkasında kendi bulanık hâli: boş kenar kalmaz */
 .fit-bg { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; transform: scale(1.2);
--- a/templates/_macros.html
+++ b/templates/_macros.html
@@ -4,6 +4,6 @@
 <span class="ph-art {{ cls }}" aria-hidden="true" style="{{ p.disp.style }}; view-transition-name: v{{ p.id }}"></span>
 {% else %}
-{% if p.disp.fit %}<img class="fit-bg" src="{{ p.img }}" alt="" aria-hidden="true" loading="lazy" decoding="async">{% endif %}
-<img src="{{ p.img }}" alt="{{ p.img_alt }}" width="{{ p.disp.w }}" height="{{ p.disp.h }}"{% if not eager %} loading="lazy"{% endif %}{% if priority %} fetchpriority="high"{% endif %} decoding="async" class="{{ cls }}{{ ' is-fit' if p.disp.fit }}" style="object-position: {{ p.disp.focus }}; view-transition-name: v{{ p.id }}">
+{% if p.disp.fit and not p.disp.edge %}<img class="fit-bg" src="{{ p.img }}" alt="" aria-hidden="true" loading="lazy" decoding="async">{% endif %}
+<img src="{{ p.img }}" alt="{{ p.img_alt }}" width="{{ p.disp.w }}" height="{{ p.disp.h }}"{% if not eager %} loading="lazy"{% endif %}{% if priority %} fetchpriority="high"{% endif %} decoding="async" class="{{ cls }}{{ ' is-fit' if p.disp.fit }}" style="object-position: {{ p.disp.focus }};{% if p.disp.fit and p.disp.edge %} --fit-edge: {{ p.disp.edge }};{% endif %} view-transition-name: v{{ p.id }}">
 {% endif %}
 {% endmacro %}
--- a/templates/about.html
+++ b/templates/about.html
@@ -16,5 +16,5 @@
     <li><strong>Kopyalama yok.</strong> Kaynak metinler çevrilip aktarılmaz; bilgiler özetlenip kendi cümlelerimizle yazılır.</li>
     <li><strong>Uydurma yok.</strong> Kaynaklarda olmayan rakam, tarih, alıntı ya da iddia eklenmez. Doğrulanmamış bilgiler kaynağına atfedilir.</li>
-    <li><strong>Fotoğraflar kaynağıyla.</strong> Haberlerdeki fotoğraflar, öncelikle ilgili şirketin basın için yayımladığı görsellerdir; bunlar yoksa haberin kaynağında yayımlanan görseller kullanılır. Her fotoğrafın altında kaynağı ve bağlantısı yer alır. Fotoğraf bulunamayan haberlerde habere özel renkli bir zemin kullanılır; yapay zeka ile üretilmiş temsili görseller altında belirtilir.</li>
+    <li><strong>Fotoğraflar kaynağıyla.</strong> Haberlerdeki fotoğraflar, öncelikle ilgili şirketin basın için yayımladığı görsellerdir; bunlar yoksa haberin kaynağında yayımlanan görseller kullanılır. Her fotoğrafın altında kaynağı ve bağlantısı yer alır. Kaynakta uygun görsel yoksa aynı konudaki önceki haberlerimizden birinin fotoğrafı kullanılabilir; bu fotoğrafların notunda “arşiv” yazar. Fotoğraf bulunamayan haberlerde habere özel renkli bir zemin kullanılır; yapay zeka ile üretilmiş temsili görseller altında belirtilir.</li>
     <li><strong>Kaldırma talepleri.</strong> Bir fotoğrafın ya da metnin hak sahibiysen ve kaldırılmasını istiyorsan {% if site.contact_email %}<strong>{{ site.contact_email }}</strong> adresine{% else %}bize{% endif %} yaz; talebini hızla değerlendiririz.</li>
     <li><strong>Yapay zeka destekli yayın masası.</strong> Haberler yapay zeka destekli yayın masasında seçilir ve yazılır; bu durum her haberin altında belirtilir. Doğrulanmamış iddialar, söylentiler ve kaynakları çelişen haberler yayımlanmaz; resmi olmayan bilgiler ancak kaynağına açıkça atfedilerek aktarılır. Editör, yayındaki haberleri izler; hatalı bulunanları düzeltir ya da kaldırır.</li>
--- a/tests/test_instagram.py
+++ b/tests/test_instagram.py
@@ -1,3 +1,4 @@
 """Instagram otomatik paylaşım testleri (ağ yok: Instagram istemcisi sahte)."""
+import re
 import sys
 import tempfile
@@ -494,2 +495,30 @@
             fn()
             print("ok", name)
+
+
+def test_social_desk_shares_only_broad_stories_with_real_photos():
+    """Hikâye de seçkidir: düşük puanlı, orta önemli ya da gerçek fotoğrafı olmayan haber Instagram'a gitmez."""
+    appmod.Instagram, appmod.head_ok = FakeIG, (lambda url: 200)
+    with tempfile.TemporaryDirectory() as t:
+        a = _app(Path(t))
+        a.cfg.raw["social"].update({"instagram_every_post": False, "instagram_daily_posts": 4, "instagram_daily_stories": 9})
+        a.vis.best_photo = lambda d: d.get("ph")
+
+        class Desk:
+            def json(self, model, system, user, schema, max_tokens=0, effort=None, images=None):
+                assert "Webtekno" in system
+                score = int(re.search(r"Sosyal haber \d+ \[(\d+)\]", user).group(1))
+                return {"format": "story", "score": score, "reason": "Gerekçe.", "votes": []}
+        a.llm = Desk()
+        photo, shot = {"credit": "K", "w": 1600, "h": 900}, {"credit": "K", "w": 1600, "h": 900, "graphic": True}
+        cases = [(1, 6, 8, photo), (2, 7, 7, photo), (3, 7, 8, photo), (4, 8, 7, photo), (5, 8, 8, None),
+                 (6, 8, 8, shot), (7, 9, 9, None)]
+        for i, score, imp, ph in cases:
+            p = _pub(i, 1, imp, ph=ph)
+            p["title"] = f"Sosyal haber {i} [{score}]"
+            a.store.save_post(p)
+            a.social_desk(p)
+        got = {x["id"]: x["format"] for x in a.state["ig_queue"]}
+        assert got == {"s3": "story", "s4": "story", "s7": "story"}
+        assert "fotoğraf" in a.store.load_post("s5")["social"]["reason"]
+        assert "yetersiz" in a.store.load_post("s2")["social"]["reason"]
--- a/tests/test_photos.py
+++ b/tests/test_photos.py
@@ -454,5 +454,5 @@
         assert not p2.get("photos") and p2["image"]["source"] == "cover"                     # bina görseli kalktı
         a.redo_recent_photos()                                                               # bir kez çalışır
-        assert sorted(a.state["photo_redo2"]) == ["p1", "p2"]
+        assert sorted(a.state["photo_redo3"]) == ["p1", "p2"]
 
 
@@ -473,2 +473,80 @@
         assert "bulanik" not in [g["src"] for g in got]                # başka seçenek varken bulanık hiç kullanılmaz
     assert [g["src"] for g in photos_by_quality([rec(blurry, "bulanik")])] == ["bulanik"]   # tek seçenekse kalır
+
+
+def test_source_lead_image_kept_when_editor_drops_all():
+    # editör hiçbir görseli seçmezse kaynağın bu haber için seçtiği ana görsel (og / besleme) kalır; yazılı olan kalmaz
+    with _App() as (cfg, a):
+        class Strict:
+            def json(self, model, system, user, schema, max_tokens=0, effort=None, images=None):
+                return {"keep": [], "text": []}
+        a.llm = Strict()
+        got = [{"image": _photo("#446", seed=i), "src": f"https://x/{i}.jpg", "kind": k}
+               for i, k in enumerate(["body", "og", "feed"])]
+        assert [g["src"] for g in a._vet_photos({"id": "d1", "title": "T", "summary": ""}, got)] == ["https://x/1.jpg"]
+
+        class StrictText(Strict):
+            def json(self, *a_, **k):
+                return {"keep": [], "text": [1, 2]}
+        a.llm = StrictText()
+        assert a._vet_photos({"id": "d1", "title": "T", "summary": ""}, got) == []
+
+
+def test_portrait_photos_rank_low_and_are_shown_whole():
+    from haberbot.app import photos_by_quality
+    from haberbot.site import SiteBuilder
+    tall = _photo("#446", (900, 1600), seed=4)
+    wide = _photo("#644", (1600, 900), seed=5)
+    rec = lambda im, name: {"image": im, "src": name, **photos.classify(im)}  # noqa: E731
+    assert photos.is_portrait({"w": 900, "h": 1600}) and not photos.is_portrait({"w": 1600, "h": 900})
+    assert [g["src"] for g in photos_by_quality([rec(tall, "dikey"), rec(wide, "yatay")])] == ["yatay", "dikey"]
+    with _App() as (cfg, a):
+        cfg.images_dir.mkdir(parents=True, exist_ok=True)
+        tall.save(cfg.images_dir / "p1-g0.webp")
+        p = _post(photos=[{"file": "p1-g0.webp", "w": 900, "h": 1600, "credit": "Wikipedia", "src": "s", "page": "p"}],
+                  image={"source": "photo", "photo": "p1-g0.webp"})
+        disp = SiteBuilder(cfg)._display(p)
+        assert disp["kind"] == "photo" and disp["fit"]                 # kırpılmaz, bulanık zeminle bütün gösterilir
+
+
+def test_archive_photo_only_when_editor_confirms_main_subject(monkeypatch):
+    # kaynakta görsel yoksa aynı konudaki eski haberimizin net, yatay fotoğrafı aday olur; editör onaylamazsa kullanılmaz
+    with _App() as (cfg, a):
+        cfg.images_dir.mkdir(parents=True, exist_ok=True)
+        old = _photo("#446", (1600, 900), seed=11)
+        old.save(cfg.images_dir / "old1-g0.webp")
+        a.store.save_post(_post(id="old1", slug="eski", title="Paribu ve Circle iş birliği yaptı", entities=["Paribu"],
+                                published_at=iso(now_utc() - __import__("datetime").timedelta(days=3)),
+                                photos=[{"file": "old1-g0.webp", "w": 1600, "h": 900, "credit": "Egirisim",
+                                         "src": "https://egirisim.com/p.jpg", "page": "https://egirisim.com/a",
+                                         "cover_ok": True, "sharp": 40.0}]))
+        d = _post(id="new1", slug="yeni", title="Paribu SPK onayı aldı", entities=["Paribu", "SPK"])
+        a.store.save_post(d)
+        monkeypatch.setattr(appmod.photos, "gather", lambda *a_, **k: [])
+        monkeypatch.setattr(appmod.photos, "wiki_photo", lambda names: None)
+        seen = []
+
+        class Editor:
+            def __init__(self, keep):
+                self.keep = keep
+
+            def json(self, model, system, user, schema, max_tokens=0, effort=None, images=None):
+                seen.append(user)
+                return {"keep": self.keep, "text": []}
+        a.llm = Editor([])
+        assert not a._attach_photos(d, draft=False)                     # editör uygun bulmadı → arşivden de yok
+        assert "FILE PHOTOS" in seen[-1]
+        a.llm = Editor([0])
+        assert a._attach_photos(d, draft=False)
+        assert d["photos"][0]["archive"] and d["photos"][0]["credit"] == "Egirisim"
+        from haberbot.site import SiteBuilder
+        assert SiteBuilder(cfg)._photos(d, "x")[0]["credit"] == "Egirisim (arşiv)"
+
+
+def test_plain_edge_for_product_shots(tmp_path):
+    shot = Image.new("RGB", (900, 1600), "white")
+    ImageDraw.Draw(shot).rectangle([300, 300, 600, 1300], fill=(20, 20, 20))
+    shot.save(tmp_path / "urun.webp")
+    _photo("#446", (1600, 900), seed=2).save(tmp_path / "foto.webp")
+    assert photos.plain_edge(tmp_path / "urun.webp") == "#ffffff"
+    assert photos.plain_edge(tmp_path / "foto.webp") is None
@@@SM@@@ FILE tests/test_covers.py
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
@@@SM@@@ SHA
63d7caf1e93d327fdb7a5f868c881126f99f7bf8f373fe352e24f995db4a5466 config.yaml
bec11364305c49eb6f63b3d120a6ab129860448438ef4e709443aaa88570160d haberbot/app.py
19c5483887349a04eba31c0c8797a393c7c38fed2aa758b40d3d88a116616f5e haberbot/photos.py
f0eac63f7a78bd926fd4e09fd20045fc0aca4f4568924abda97efb5eb25d27da haberbot/prompts.py
7b733d48ad99c4ba84f49d835d491fa5331849fda94ab3b0602ba964794944c7 haberbot/site.py
77492297b9b4106cd2ec3dc078c990adc4606b54b103480c57f386dd6ed5e0a9 static/style.css
19298d5aa09c684dbdc95c601170dba465d6b663590cd12aea79c4b6b5ee89e5 templates/_macros.html
c1aaa6a09eb6b82f1ba8c3a1a7cd1fc0f8b72ff25e49b9ae3199cca010cd5520 templates/about.html
16d76f4d3190e8d6f3858b0ce97b09a1eaaa7e3d39ebb2af062b307b2ca770b9 tests/test_instagram.py
05201d61c2004da9e6865f28af3c3509f61361b8159b56e60f8ba100a544bb9c tests/test_photos.py
b3bfc97b9af8a9010488b72db4e103614cfdfd056e475fc55a5814015bec659e tests/test_covers.py

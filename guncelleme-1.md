SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -520,10 +520,12 @@
         featured = pick(photo_first(fresh), n_feat, set(), max_per_cat)
         shown = {p["id"] for p in featured}
-        top = pick(photo_first(within(ranked, 72)), 6, shown, min(2, max_per_cat) if max_per_cat else 0)
+        # kartlarda yayın tarihi yazar: manşet dışındaki bölümlerde yaş, güncelleme değil yayın zamanından sayılır
+        top = pick(photo_first([p for p in ranked if p["hot"] >= 100 or hours_since(p.get("published_at")) <= 72]),
+                   6, shown, min(2, max_per_cat) if max_per_cat else 0)
         shown |= {p["id"] for p in top}
         latest = [p for p in visible if p["id"] not in shown and hours_since(p.get("published_at")) <= 48][:6]
         shown |= {p["id"] for p in latest}
-        # "Kaçırmış olabilirsin": son iki haftanın ilgi çekici haberlerinden her ziyarette farklı dördü (tarayıcıda seçilir)
-        pool = sorted((p for p in visible if p["id"] not in shown and news_age(p) <= 24 * 3),
+        # "Kaçırmış olabilirsin": son üç günün ilgi çekici haberlerinden her ziyarette farklı dördü (tarayıcıda seçilir)
+        pool = sorted((p for p in visible if p["id"] not in shown and hours_since(p.get("published_at")) <= 72),
                       key=lambda p: (-(p.get("appeal") or 5), -p["ts"]))[:16]
         return {"featured": featured, "top": top, "latest": latest, "discover": pool, "shown": shown,
@@ -634,5 +636,5 @@
         for c in sorted(cats, key=lambda c: -c["count"]):
             cp = [p for p in home["ranked"] if p["category"] == c["slug"] and p["id"] not in shown
-                  and news_age(p) <= 24 * 3][:8]
+                  and hours_since(p.get("published_at")) <= 72][:8]
             if len(cp) >= 3 and len(rails) < 3:
                 rails.append({"cat": c, "posts": cp})
@@@SM@@@ SHA
6c3b2ae82651c2c8150ba6f4c6da1ca2aef41a6253ad63b6b99e910948d3625c haberbot/site.py

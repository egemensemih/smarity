SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -525,5 +525,5 @@
         shown |= {p["id"] for p in latest}
         # "Kaçırmış olabilirsin": son iki haftanın ilgi çekici haberlerinden her ziyarette farklı dördü (tarayıcıda seçilir)
-        pool = sorted((p for p in visible if p["id"] not in shown and news_age(p) <= 24 * 5),
+        pool = sorted((p for p in visible if p["id"] not in shown and news_age(p) <= 24 * 3),
                       key=lambda p: (-(p.get("appeal") or 5), -p["ts"]))[:16]
         return {"featured": featured, "top": top, "latest": latest, "discover": pool, "shown": shown,
@@ -634,5 +634,5 @@
         for c in sorted(cats, key=lambda c: -c["count"]):
             cp = [p for p in home["ranked"] if p["category"] == c["slug"] and p["id"] not in shown
-                  and news_age(p) <= 24 * 5][:8]
+                  and news_age(p) <= 24 * 3][:8]
             if len(cp) >= 3 and len(rails) < 3:
                 rails.append({"cat": c, "posts": cp})
@@@SM@@@ SHA
e70d6ae22d27eeff5d4be6e467c16bd613e38cb350ebe7b3dd037ecb61c7ef2e haberbot/site.py

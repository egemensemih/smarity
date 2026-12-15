SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/config.yaml
+++ b/config.yaml
@@ -34,6 +34,8 @@
 
 home:
-  # Ana sayfa seçkisi: her haber ana sayfaya çıkmaz. İlgi puanı (yapay zeka verir) ve tazeliğe göre en dikkat çekiciler
-  # manşete ve "Öne çıkanlar"a girer; diğerleri kategori ve "Tüm haberler" sayfalarında durur.
+  # Ana sayfa seçkisi: her haber ana sayfaya çıkmaz. Manşet "en son gelen" değil, günün en önemli haberleridir: ilgi puanı
+  # (yapay zeka verir) + haberi kaç ayrı yayının verdiği (en güçlü ölçüt) + tazelik. Tek kaynaklı haber hızlı, çok
+  # yayının verdiği büyük haber yavaş eskir (~bir gün öne çıkar); 30 saatten eski haber geri çekilir (site.py → hot).
+  # Diğer haberler "Öne çıkanlar", kategori ve "Tüm haberler" sayfalarında durur.
   # Telegram'daki "⭐ Manşete al" ve "🙈 Ana sayfada gösterme" düğmeleriyle tek tek yönetebilirsin.
   featured_count: 10       # manşetteki (kaydırmalı) haber sayısı
@@ -76,4 +78,6 @@
                                  # Türkiye'ye özel haberlerin çoğunu yayından alıkoyuyordu)
   max_per_company_per_day: 0     # Aynı şirketten 24 saatte en fazla kaç haber (0 = sınır yok)
+  same_event_check: true         # Yeni haber yayınlanmadan önce aynı şirketin son 48 saatteki haberleriyle "aynı olay mı?"
+                                 # kontrolü (Aralık 2026: ChatGPT Skydive haberi Bloomberg kaynağıyla ikinci kez yayınlanmıştı)
   max_drafts_per_run: 4          # Bir taramada aynı anda yazılan taslak (fazlası kaybolmaz, bir sonraki taramada gelir)
   max_drafts_per_day: 40         # Günlük üst sınır (Webtekno / ShiftDelete / LOG benzeri akış: günde 25-40 haber)
@@ -189,4 +193,6 @@
     - ["346e3cd8ab", "b99febacda"]   # GTA 6 lansman fragmanı (23 Eki ↔ 15 Eki)
     - ["ec45de1bfb", "ca6bf131f2"]   # OpenAI'ın Apple'a karşı davası (27 Kas ↔ 30 Kas, aynı dava; yeni haber kalır)
+    - ["ad2ba05df6", "3b7aa3ae42"]   # ChatGPT Skydive: Bloomberg'in aynı haberi ikinci kez yayınlandı (14 Ara 21:37 ↔ 19:16)
+    - ["38f361bb09", "3b7aa3ae42"]   # OpenAI canlı yayın ön izlemesi → asıl duyuru ChatGPT Skydive (14 Ara)
   relaunch:                          # ön izleme olarak açılıp asıl gelişmeyle güncellenen haber: yeni haber olarak yeniden yayınla
     - "248dd99ad3"                   # Tesla Roadster tanıtıldı (14 Eki "tanıtım tarihi" haberi olarak açılmıştı)
@@ -220,4 +226,5 @@
     "3e93c1756e": {title: "Kutudan virüslü çıkan Android telefonların sayısı hızla artıyor", summary: "Kullanıcıya ulaşmadan önce Android telefonlara yüklenen zararlı yazılımlar yaygınlaşıyor. Cihazın yazılımına yerleşen bu tehditler klasik yöntemlerle kolayca temizlenemiyor."}
     "4d4b788c5c": {title: "Neuralink, ALS hastaları için LINK klinik çalışmasına hasta kabul etmeye başladı"}
+    "abad6ec65b": {title: "Android Auto beta programı herkese açıldı: Yeni tasarım ve özellikler yayında", short_title: "Android Auto beta herkese açıldı"}
     "16df9266e3": {title: "Apple TV Aralık takvimi belli oldu: Türkiye'de iCloud+ ücretine dahil", short_title: "Apple TV'nin Aralık takvimi belli oldu", seo_title: "Apple TV Aralık takvimi: Bad Monkey geri dönüyor", summary: "Apple TV'nin Aralık yayın takvimi duyuruldu. Bad Monkey ekranlara geri dönüyor. Türkiye'de Apple TV ayrı satılmıyor; aylık 49,99 TL'den başlayan iCloud+ paketlerine dahil.", carousel_points: ["Apple TV'nin Aralık takviminde Bad Monkey dizisinin geri döneceği açıklandı.", "Fraggle Rock özel bir yılbaşı yapımı sunarken dört dizi final yapıyor.", "Türkiye'de Apple TV, aylık 49,99 TL'den başlayan iCloud+ paketlerine dahil."]}
     "73c7bf9f15": {title: "Mercedes-AMG GT SUV tanıtıldı: 1.153 beygir gücünde elektrikli SUV", seo_title: "Mercedes-AMG GT SUV tanıtıldı: 1.153 beygirlik elektrikli"}
--- a/haberbot/app.py
+++ b/haberbot/app.py
@@ -23,4 +23,5 @@
 from .llm import LLMError, MockLLM, estimate_cost, make_llm
 from .prompts import (APPEAL_SCHEMA, COVERLINE_SCHEMA, EDIT_SCHEMA, FLAG_LABELS, FLAGS, PHOTO_SCHEMA, SEO_SCHEMA, TRIAGE_SCHEMA,
+                      SAME_EVENT_SCHEMA, same_event_system, same_event_user,
                       SOCIAL_SCHEMA, social_system, social_user, VISUAL_SCHEMA, visual_system, visual_user,
                       photo_system, photo_user,
@@ -509,5 +510,63 @@
                 x["action"] = "hold"
             decisions[i] = x
-        return self._guard(queue, decisions, slots, min_score, covered + older)
+        decisions = self._guard(queue, decisions, slots, min_score, covered + older)
+        return self._same_event(queue, decisions, covered)
+
+    def _same_event(self, queue: list[dict], decisions: dict[int, dict], covered: list[dict]) -> dict[int, dict]:
+        """Kopya haber emniyeti: yönetmenin "yeni haber" dediği aday, aynı şirketin son 48 saatte yayınlanan bir haberiyle
+        aynı olaysa yeni haber açılmaz (ör. 14 Aralık: "ChatGPT Skydive duyuruldu" yayındayken Bloomberg'in aynı haberi
+        "ChatGPT ile bilgisayar sesle yönetilecek" diye ikinci kez yayınlandı ve manşette asıl haberin yerini aldı).
+        Aynı olaysa aday geçilir, veren site haberin kapsamına eklenir (haber büyür); onay bekleyen taslaksa kaynak olarak
+        eklenir. Aday, yayındaki bir ön izlemenin (canlı yayın / davet / tarih / sızıntı) asıl olayıysa ön izlemenin yerini alır.
+        Yapay zeka yanıt vermezse kararlar olduğu gibi kalır."""
+        if not self.cfg.get("editorial", "same_event_check", True):
+            return decisions
+        recent = [c for c in covered if c["status"] in ("published", "pending") and c["hours"] <= 48]
+        cands, rel = [], {}
+        for i, x in decisions.items():
+            if x.get("action") != "publish":
+                continue
+            s = queue[i]["story"]
+            keys = entity_keys(s)
+            near = [c for c in recent if c["keys"] & keys][:8]
+            if not near:
+                continue
+            cid = f"c{i + 1}"
+            rel[cid] = (i, {c["id"]: c for c in near})
+            cands.append({"cid": cid, "topic": s.get("topic", ""),
+                          "headlines": [f"{it.get('credit')}: {it.get('title')}" for it in queue[i]["items"]],
+                          "recent": [{"id": c["id"], "age": c["age"], "title": c["title"], "topic": c.get("topic", "")}
+                                     for c in near]})
+        if not cands:
+            return decisions
+        try:
+            out = self.llm.json(self.cfg.get("ai", "editor_model", None) or self.cfg.get("ai", "writer_model", "gemini-flash-latest"),
+                                same_event_system(), same_event_user(cands), SAME_EVENT_SCHEMA, max_tokens=2000)
+        except LLMError as e:
+            log.warning("Aynı olay kontrolü yapılamadı, yönetmenin kararı geçerli: %s", str(e)[:160])
+            return decisions
+        for r in out.get("checks") or []:
+            if not isinstance(r, dict) or str(r.get("cid")) not in rel:
+                continue
+            i, near = rel[str(r["cid"])]
+            x, q = decisions[i], queue[i]
+            same = str(r.get("same_as") or "").strip().removeprefix("s:")
+            full = str(r.get("fulfils") or "").strip().removeprefix("s:")
+            why = clip(str(r.get("reason") or ""), 90)
+            if full and full in near and full != same and near[full]["status"] == "published" \
+                    and not x.get("preview") and not x.get("replaces") and self._is_preview(full):
+                x["replaces"] = full
+                x["reason"] = clip(f"asıl olay, ön izleme haberinin yerini alır: {why or x.get('reason', '')}", 120)
+                continue
+            if not same or same not in near:
+                continue
+            if near[same]["status"] == "pending":
+                x["action"], x["target"] = "merge", same
+            else:
+                x["action"], x["target"] = "skip", same
+                self._note_coverage(same, q["items"])   # aynı haberi veren site: haberin büyüklüğüne sayılır
+            x["reason"] = clip(f"aynı olay zaten yayında: {why}", 120)
+            log.info("Kopya haber engellendi: %s → %s", clip(q["story"].get("topic", ""), 70), same)
+        return decisions
 
     @property
--- a/haberbot/llm.py
+++ b/haberbot/llm.py
@@ -335,4 +335,6 @@
         if "stories" in schema.get("properties", {}):
             return self._triage(user)
+        if "checks" in schema.get("properties", {}):      # aynı olay kontrolü: test modunda kopya yok
+            return {"checks": []}
         if "faq" in schema.get("properties", {}):          # rehber: ilk haberin başlığı ve özetinden (rakamsız) metin
             m = re.search(r"--- id: (\w+)", user)
--- a/haberbot/prompts.py
+++ b/haberbot/prompts.py
@@ -207,4 +207,56 @@
 
 
+# ── 2b) Aynı olay kontrolü: yönetmenin "yeni haber" dediği aday, aynı şirketin son haberlerinden birinin tekrarı mı? ──
+SAME_EVENT_SCHEMA = {
+    "type": "object",
+    "properties": {
+        "checks": {
+            "type": "array",
+            "items": {
+                "type": "object",
+                "properties": {
+                    "cid": {"type": "string"},
+                    "same_as": {"type": "string"},
+                    "fulfils": {"type": "string"},
+                    "reason": {"type": "string"},
+                },
+                "required": ["cid", "same_as", "fulfils", "reason"],
+                "additionalProperties": False,
+            },
+        }
+    },
+    "required": ["checks"],
+    "additionalProperties": False,
+}
+
+
+def same_event_system() -> str:
+    return """You check a Turkish technology news site for duplicate stories. Each CANDIDATE is a story the editor wants to publish
+as a NEW article. Under it are stories about the same company that the site ALREADY published in the last two days.
+For each candidate decide:
+- same_as: the id of an already published story that reports the SAME news event: the same announcement, product, feature,
+  launch, incident, outage, deal, lawsuit or report — even if worded differently, in another language, from another outlet,
+  without the product's name (e.g. "OpenAI lets users control computers by voice" = "ChatGPT Skydive announced: computers
+  controlled by voice"), or as a reaction/commentary on it. Empty string if none.
+  NOT the same: a genuinely different event about the same company (another product, another announcement), or a later
+  development with clearly new facts (a release date or price revealed later, a court ruling after the lawsuit).
+- fulfils: if an already published story was only a teaser of this event (a livestream/event invitation, a date, a countdown,
+  a leak or rumour) and the candidate reports the actual official announcement/launch, the teaser's id. Otherwise "".
+- reason: one short sentence in Turkish.
+Be strict: when in doubt whether two stories are the same event, look at what actually happened, not at the wording."""
+
+
+def same_event_user(cands: list[dict]) -> str:
+    out = []
+    for c in cands:
+        out.append(f"CANDIDATE {c['cid']}: {c['topic']}")
+        out += [f"  headline: {h}" for h in c["headlines"][:4]]
+        out.append("  ALREADY PUBLISHED:")
+        out += [f"  - {r['id']} | {r['age']} önce | {r['title']}" + (f" | {r['topic']}" if r.get("topic") else "")
+                for r in c["recent"]]
+        out.append("")
+    return "\n".join(out)
+
+
 CONFIRMED_ONLY_RULE = """
 - CONFIRMED NEWS ONLY: we publish only confirmed facts (official announcements, launches, filings, on-record statements,
--- a/haberbot/site.py
+++ b/haberbot/site.py
@@ -4,4 +4,5 @@
 import html as htmlmod
 import json
+import math
 import re
 import shutil
@@ -161,7 +162,18 @@
 
 
+def outlet_count(p: dict) -> int:
+    """Haberin büyüklüğü: kaç ayrı yayın kuruluşu aynı haberi verdi (kaynaklar + aynı haberi sonradan veren siteler)."""
+    return len({s.get("name") for s in (p.get("sources") or []) + (p.get("coverage") or []) if s.get("name")})
+
+
 def hot(p: dict, now=None) -> float:
-    """Ana sayfa sıralaması: ilgi puanı (1–10) × tazelik. Fotoğraflı kapak az öne çıkar; manşete sabitlenen haber
-    36 saat boyunca en üstte durur; "ana sayfada gösterme" denen haber hiç çıkmaz (kategoride kalır)."""
+    """Ana sayfa sıralaması (manşet stratejisi, Aralık 2026). Manşet "en son gelen" değil, günün en önemli haberleridir:
+
+    - ilgi puanı (1–10) + fotoğraf + haberin büyüklüğü: aynı haberi veren ayrı yayın sayısı en güçlü nesnel ölçüttür
+      (17 sitenin verdiği haber 1 sitenin verdiğinin çok önünde; 2·log2(yayın), en fazla +6)
+    - tazelik: tek kaynaklı haber hızlı, büyük haber (8+ yayın) yavaş eskir; günün büyük haberi ~bir gün öne çıkar,
+      gece yayınlanan büyük haber sabah okur geldiğinde hâlâ manşettedir
+    - 30 saatten eski haber puanının yarısını kaybeder: dünün haberi bugünün haberine yer açar
+    Manşete sabitlenen haber 36 saat boyunca en üstte durur; "ana sayfada gösterme" denen haber hiç çıkmaz."""
     home = p.get("home")
     if home == "hide":
@@ -171,10 +183,12 @@
     if (p.get("image") or {}).get("source") == "photo":
         base += 1.0
-    # haberin büyüklüğü: kaç ayrı yayın kuruluşu aynı haberi verdi (kaynaklar + aynı haberi sonradan veren siteler)
-    outlets = len({s.get("name") for s in (p.get("sources") or []) + (p.get("coverage") or []) if s.get("name")})
-    base += min(2.0, 0.5 * max(0, outlets - 2))
+    outlets = max(1, outlet_count(p))
+    base += min(6.0, 2.0 * math.log2(outlets))
     if int(p.get("importance") or 0) >= 9:
         base += 0.5
-    score = base / (age + 4) ** 0.7
+    decay = 0.7 - 0.2 * min(1.0, (outlets - 1) / 7)
+    score = base / (age + 4) ** decay
+    if age > 30:
+        score *= 0.5
     if home == "pin" and hours_since(p.get("home_at") or p.get("published_at")) < 36:
         score += 100          # editör manşete sabitledi: 36 saat en üstte
--- a/haberbot/textfix.py
+++ b/haberbot/textfix.py
@@ -81,4 +81,11 @@
             if v:
                 self.map.setdefault(k, v)
+        # cümle başında büyük harfle yazılan biçimler (başlık küçük harfle başlamasın: "yapay zeka…" → "Yapay zeka…",
+        # "youtube…" → "YouTube…"); hep küçük yazılan marka (microagi, fizy, e2vc) hiç büyük görülmediği için dokunulmaz
+        self.caps: dict[str, Counter] = {}
+        for text in list(texts or []):
+            for w in WORD.findall(text or ""):
+                if w[0].isupper() and not w.isupper():
+                    self.caps.setdefault(tr_lower(w), Counter())[w] += 1
         self.brands = {b.lower(): b for b in LOWER_BRANDS}
         for text in texts or []:
@@ -129,4 +136,25 @@
         return slips(self.brands_case(self.diacritics(s))) if s else s
 
+    def cap_first(self, s: str) -> str:
+        """Başlık / özet küçük harfle başlamasın. Türkçe sözcük büyütülür; diğerleri metinlerde cümle başında en sık
+        görülen biçimiyle yazılır (youtube → YouTube). iPhone, macOS gibi içinde büyük harf olanlar ve hiç büyük harfle
+        görülmemiş adlar (microagi, fizy) olduğu gibi kalır."""
+        m = re.match(r"\s*([A-Za-zÇĞİÖŞÜçğıöşüÂâÎîÛû][\w:]*)", s or "")
+        if not m:
+            return s
+        w = m.group(1)
+        if not w[0].islower() or not w.isalpha() or any(c.isupper() for c in w[1:]):
+            return s
+        if w.lower() in self.brands:          # iphone → iPhone
+            rep = self.brands[w.lower()]
+        elif any(ch in TR_LETTERS for ch in w):
+            rep = tr_upper_first(w)
+        else:
+            forms = self.caps.get(tr_lower(w))
+            if not forms or sum(forms.values()) < 2:
+                return s
+            rep = forms.most_common(1)[0][0]
+        return s[:m.start(1)] + rep + s[m.end(1):]
+
     def post(self, p: dict) -> list[str]:
         """Bir haberin metin alanlarını düzelt; değişen alan adlarını döndür."""
@@ -138,4 +166,6 @@
             if isinstance(v, str) and v:
                 nv = self.text(v)
+                if k in ("title", "short_title", "seo_title", "summary", "meta_description"):
+                    nv = self.cap_first(nv)
                 if nv != v:
                     p[k] = nv
--- a/tests/test_editor.py
+++ b/tests/test_editor.py
@@ -154,4 +154,49 @@
         assert a.store.load_post("p04")["slug"] == p["slug"]
 
+def test_same_event_check_blocks_duplicates_and_retires_preview():
+    """14 Aralık: "ChatGPT Skydive duyuruldu" yayındayken aynı haber Bloomberg'den ikinci kez yayınlanmıştı."""
+    with _App() as (cfg, a):
+        a.store.save_post(_post(1, 2, entities=["OpenAI", "ChatGPT"], topic="OpenAI Skydive computer control",
+                                title="ChatGPT Skydive duyuruldu: Bilgisayarlar sesle kontrol edilecek"))
+        a.store.save_post(_post(2, 5, entities=["OpenAI"], topic="OpenAI livestream announcement", preview=True,
+                                title="OpenAI yeni bir duyuru için canlı yayın düzenliyor"))
+        a.store.save_post(_post(3, 3, entities=["Apple"], topic="Apple Watch update", title="Apple Watch güncellendi"))
+        queue = [_q("OpenAI ChatGPT voice computer control feature", 8, ["OpenAI", "ChatGPT"]),
+                 _q("OpenAI unveils GPT-7", 9, ["OpenAI", "GPT-7"]),
+                 _q("Apple Vision Air launched", 9, ["Apple"]),
+                 _q("Samsung Galaxy Ring 2", 8, ["Samsung"]),
+                 _q("OpenAI hires new CFO", 6, ["OpenAI"])]
+        dec = lambda: {0: {"action": "publish", "target": "", "must_read": 8, "reason": "yeni"},  # noqa: E731
+                       1: {"action": "publish", "target": "", "must_read": 9, "reason": "yeni"},
+                       2: {"action": "publish", "target": "", "must_read": 9, "reason": "yeni"},
+                       3: {"action": "publish", "target": "", "must_read": 8, "reason": "yeni"},
+                       4: {"action": "skip", "target": "", "must_read": 6, "reason": "küçük"}}
+        seen = {}
+
+        def fake(model, system, user, schema, **k):
+            assert "checks" in schema["properties"]
+            seen["user"] = user
+            return {"checks": [{"cid": "c1", "same_as": "p01", "fulfils": "", "reason": "Aynı Skydive duyurusu."},
+                               {"cid": "c2", "same_as": "", "fulfils": "p02", "reason": "Canlı yayında duyurulan model."},
+                               {"cid": "c3", "same_as": "p09", "fulfils": "", "reason": "listede olmayan id"}]}
+        a.llm.json = fake
+        out = a._same_event(queue, dec(), a._covered(48))
+        assert "CANDIDATE c1" in seen["user"] and "p01" in seen["user"] and "CANDIDATE c4" not in seen["user"]
+        assert "CANDIDATE c5" not in seen["user"]                          # yalnızca "yeni haber" kararları sorulur
+        assert out[0]["action"] == "skip" and out[0]["target"] == "p01" and "aynı olay" in out[0]["reason"]
+        assert [c["name"] for c in a.store.load_post("p01")["coverage"]] == ["Kaynak"]   # veren site haberi büyütür
+        assert out[1]["action"] == "publish" and out[1]["replaces"] == "p02"            # ön izlemenin asıl olayı
+        assert out[2]["action"] == "publish" and out[3]["action"] == "publish"          # bilinmeyen id / ilgisiz şirket
+        from haberbot.llm import LLMError
+
+        def boom(*a_, **k):
+            raise LLMError("HTTP 503")
+        a.llm.json = boom
+        assert a._same_event(queue, dec(), a._covered(48)) == dec()       # yapay zeka yoksa yönetmenin kararı geçerli
+        cfg.raw["editorial"]["same_event_check"] = False
+        a.llm.json = fake
+        assert a._same_event(queue, dec(), a._covered(48)) == dec()
+
+
 def test_edit_uses_llm_and_falls_back():
     with _App() as (cfg, a):
--- a/tests/test_home.py
+++ b/tests/test_home.py
@@ -34,4 +34,16 @@
     assert missing_turkish("Bu oyun yarin tum platformlarda cikiyor ve fiyati belli oldu")
     assert not missing_turkish("World of Warcraft Forever duyuruldu")
+    # başlık küçük harfle başlamasın; hep küçük yazılan markalara dokunulmaz
+    fx3 = Fixer(["Yapay zeka gelişiyor. YouTube yeni özellik açtı. Yapay zeka yine. microagi ve fizy büyüdü. YouTube."])
+    assert fx3.cap_first("yapay zeka siber saldırı ile DEUTZ sistemlerine sızdı") == \
+        "Yapay zeka siber saldırı ile DEUTZ sistemlerine sızdı"
+    assert fx3.cap_first("youtube mekansal video desteğini başlattı") == "YouTube mekansal video desteğini başlattı"
+    assert fx3.cap_first("karayollarında İHA pisti dönemi") == "Karayollarında İHA pisti dönemi"
+    assert fx3.cap_first("iphone 18 tanıtıldı") == "iPhone 18 tanıtıldı"
+    for keep in ("microagi, Atlas'ı satın aldı", "fizy 2026 verileri", "e2vc yeni fon kurdu", "each::labs yatırım aldı",
+                 "iPhone 18 tanıtıldı", "macOS 27.3 yayınlandı"):
+        assert fx3.cap_first(keep) == keep
+    p2 = {"title": "yapay zeka DEUTZ'a sızdı", "body": "yapay zeka metni."}
+    assert fx3.post(p2) == ["title"] and p2["title"] == "Yapay zeka DEUTZ'a sızdı" and p2["body"] == "yapay zeka metni."
     assert [tag_display(t) for t in ("elektrikli otomobil", "iPhone 18", "ısı pompası")] == \
         ["Elektrikli otomobil", "iPhone 18", "Isı pompası"]
@@ -51,4 +63,14 @@
     assert hot(_post(6, 20, 5, home="pin", home_at=iso(now_utc()))) > hot(fresh_high)
     assert hot(_post(7, 1, 10, home="hide")) < 0
+    # Manşet stratejisi: 17 yayının verdiği 15 saatlik büyük haber, 1 sitenin verdiği 1 saatlik haberin önünde
+    # (14 Aralık: ChatGPT Skydive sabah sigorta ve DEUTZ haberlerinin altında kalmıştı); 30 saati geçince geri çekilir
+    src = lambda n: {"name": f"Yayın {n}", "url": f"https://y{n}.com/a", "kind": "media"}  # noqa: E731
+    big = lambda h: _post(8, h, 8, importance=9, image={"source": "photo"}, sources=[src(i) for i in range(3)],  # noqa: E731
+                          coverage=[src(i) for i in range(3, 17)])
+    small = _post(9, 1, 8, importance=8, image={"source": "photo"})
+    assert hot(big(15)) > hot(small) * 1.1 and hot(big(22)) > hot(small)
+    assert hot(big(34)) < hot(small)
+    two = _post(10, 3, 7, sources=[src(1), src(2)])
+    assert hot(two) > hot(_post(11, 3, 8))                          # ikinci bir yayının da vermesi ilgi puanından değerli
 
 
@@@SM@@@ SHA
973cec91a96124bc65c4843df8ea2344e478940c14f27cdfe810cefa7e0d3ead config.yaml
251aba6911b8454db9bf87d03bd0afa1974a496361b9cdaa42f239d0f420365b haberbot/app.py
3cb9ebd547cd4f4f3ce91c420a159c0bd01d3fd550c61c69e3f077ebf998097c haberbot/llm.py
4f0770e3bded2532bc0c26154109b172fdba19906784f98999b50a305342fc47 haberbot/prompts.py
4358c2ea851de8ab10ad6de252716c18fb74022b53ce382e6e878139f19879cc haberbot/site.py
98fde495953ac75fc7c8c088d71eb975b2a50d4cd41de3f90dbdceba83be91be haberbot/textfix.py
ec4b3838bbd8ea002cb4f75558b76f28d4635341520813d6177bead6713fd376 tests/test_editor.py
d1d4afe90ecd916e920f9dc47f795b834f693c8717f775873ab1f91c007a1964 tests/test_home.py

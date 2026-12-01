SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/config.yaml
+++ b/config.yaml
@@ -197,4 +197,6 @@
     "8090aaa5fd": [["sınır sistem", "sinir sistem"], ["Sınır sistem", "Sinir sistem"]]
     "90f92d6497": [["30# Çikolata", "30# Choco-SEB"]]
+    "6f3dff829d": [["ile nüzler değişti", "ile neler değişti"]]
+    "b95f8d73b6": [["sınırlandırılmalar", "sınırlamalar"]]
     "df06500275": [["0.5 ms", "0,5 ms"]]
     "a4d7e41388": [["yapay zekâ", "yapay zeka"]]
--- a/haberbot/textfix.py
+++ b/haberbot/textfix.py
@@ -34,4 +34,5 @@
 güncel güney kuzey doğu batı ışık işık süre süreç sürecinde süresi sürdürülebilir sağlık sağlıyor sağladı sağlayacak
 Çin Çinli Japonya Güney Kore Avrupa Birliği yapımcı yapımı yönetici yönetim yöntem yöntemi çözüm çözümü çözümler
+aksi
 """
 SHORT_OK = {"cok": "çok", "uc": "üç", "guc": "güç", "hiz": "hız", "ise": None, "ic": "iç", "dis": "dış"}
@@ -126,5 +127,5 @@
 
     def text(self, s: str) -> str:
-        return self.brands_case(self.diacritics(s)) if s else s
+        return slips(self.brands_case(self.diacritics(s))) if s else s
 
     def post(self, p: dict) -> list[str]:
@@ -150,4 +151,17 @@
 
 
+# Yazarın ara sıra yaptığı, anlamı değiştirmeden her zaman düzeltilebilecek yazım kaymaları
+SLIPS = ((re.compile(r"\b([Aa])ksı takdirde"), r"\1ksi takdirde"),
+         (re.compile(r"\b([Hh])erşey"), r"\1er şey"), (re.compile(r"\b([Bb])irşey"), r"\1ir şey"),
+         (re.compile(r"\b([Hh])iç bir\b"), r"\1içbir"), (re.compile(r"\b([Mm])alesef\b"), r"\1aalesef"),
+         (re.compile(r"\b([Şş])uan\b"), r"\1u an"), (re.compile(r"\b([Yy])anlız"), r"\1alnız"))
+
+
+def slips(text: str) -> str:
+    for pat, rep in SLIPS:
+        text = pat.sub(rep, text)
+    return text
+
+
 def missing_turkish(text: str) -> bool:
     """Uzun bir Türkçe metinde hiç Türkçe karakter yoksa (büyük olasılıkla karakterler düşmüş)."""
--- a/tests/test_home.py
+++ b/tests/test_home.py
@@ -26,4 +26,8 @@
     assert fx.text("Al Gore konuştu, one more thing") == "Al Gore konuştu, one more thing"   # özel ad ve İngilizce dokunulmaz
     assert fx.text("Cikis tarihi belli oldu") == "Çıkış tarihi belli oldu"                        # cümle başı büyük harf
+    fx2 = Fixer(["Aksı takdirde veri silinir."])           # yanlış yazımı öğrenmiş olsa bile
+    assert fx2.text("Standart getirilmeli, aksı takdirde şirketler hiç bir şey yapmaz. Herşey şuan belli.") == \
+        "Standart getirilmeli, aksi takdirde şirketler hiçbir şey yapmaz. Her şey şu an belli."
+    assert fx2.text("Aksi takdirde bir çok oyunculu mod ve hiç biri") == "Aksi takdirde bir çok oyunculu mod ve hiç biri"
     p = {"title": "Oyun cikis tarihi aciklandi", "tags": ["akilli gozluk", "Apple"], "body": "Metin."}
     assert set(fx.post(p)) == {"title", "tags"} and p["tags"][0] == "akıllı gözlük"
@@@SM@@@ SHA
8dac5851a68fd7ecccb633f1315e809ac40be3b09bc1248b697b25a2e58c43c0 config.yaml
8cc7ac00a5ec77d625a9591bf952a19fad275748bff64d0c931e5bd26de1298c haberbot/textfix.py
064f9967e907929da8ff2e7c84f1d6734f17c5e4c9b32ea63c734155557f2082 tests/test_home.py

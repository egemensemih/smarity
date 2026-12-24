SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/config.yaml
+++ b/config.yaml
@@ -254,4 +254,5 @@
     "8090aaa5fd": [["sınır sistem", "sinir sistem"], ["Sınır sistem", "Sinir sistem"]]
     "90f92d6497": [["30# Çikolata", "30# Choco-SEB"]]
+    "587d66a72d": [["Testlerde 5 yıldız alan modeller arasında BYD Dolphin Surf, EBRO s800, EBRO s700, Voyah Courage ve Zeekr 7X bulunuyor. Geely ve Mercedes-Benz ortaklığının ürünü olan smart #5 ise kendi kategorisinin güvenli modellerinden biri oldu.", "Çinli markalar önceki test kriterlerinde de iyi sonuç almıştı: BYD Dolphin Surf, EBRO s800, EBRO s700, Voyah Courage ve Zeekr 7X 5 yıldız kazanmış, Geely ve Mercedes-Benz ortaklığının ürünü smart #5 kendi kategorisinin en güvenli otomobillerinden biri olmuştu."], ["Yetkililer, test kriterlerinin yıllara göre değişmesi nedeniyle farklı dönemlerdeki yıldız derecelendirmelerini doğrudan karşılaştırmanın yanıltıcı olabileceği konusunda uyarıyor.", "Test kriterleri yıllara göre değiştiği için farklı dönemlerdeki yıldız derecelerini doğrudan karşılaştırmak yanıltıcı olabilir."]]
     "c39cc429c1": [["Figüre AI", "Figure AI"]]
     "cf0b96afb3": [["geçici geçici çözümler", "geçici çözümler"]]
--- a/haberbot/prompts.py
+++ b/haberbot/prompts.py
@@ -567,4 +567,6 @@
 - Every name, number, date, price, unit, quote and claim must be supported by the SOURCES (or by the PREVIOUS ARTICLE, if one is given). Delete or correct what is not. Never add a fact from your own memory.
 - Look for mistranslation and shifted meaning: who did what, "up to", "select" (seçili, not "seçkin"), "by the end of", billion/trillion, "as early as", past vs. planned, test vs. launch, one region vs. worldwide.
+- Do not merge separate facts: examples, models or figures from an earlier year, an older test or another product must not be presented as part of the new result ("önceki kriterlere göre 5 yıldız alan" is not "bu yılki testte 5 yıldız alan"). Keep the time and scope of every list.
+- Attribute a statement only to who really said it: never invent "yetkililer", "uzmanlar" or "analistler" for a remark by the outlet's own writer.
 - Certainty must match the sources. A leak, listing, forecast, patent or analyst opinion is never "doğruladı", "kesinleşti" or "yolda"; say who claims it. Set is_claim true if the central news is not officially confirmed.
 - Company and product names stay exactly as in the sources (never give a foreign name Turkish letters: "Figure AI", not "Figüre AI").
@@@SM@@@ SHA
1ec324272485cb412c28033d09fabc212a2caf6054b639d68b0c50ee1049e5df config.yaml
f43b8977662fd229be2ce1adae469ec083f59ffecc363b7b850d37463aade227 haberbot/prompts.py

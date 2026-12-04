SMARITY-BUNDLE v1 part 1/1
@@@SM@@@ PATCH
--- a/config.yaml
+++ b/config.yaml
@@ -199,4 +199,8 @@
     "6f3dff829d": [["ile nüzler değişti", "ile neler değişti"]]
     "b95f8d73b6": [["sınırlandırılmalar", "sınırlamalar"]]
+    "16df9266e3": [["Apple TV Aralık takvimi detayları ve Türkiye platform erişim ücreti açıklandı.", "Apple TV Aralık takvimi detayları açıklandı."],
+                   [" Aynı zamanda Türkiye'deki yayın servisi abonelik fiyatında da yeni bir düzenleme yapıldığı bildirildi.", ""],
+                   ["Aktarılan bilgilere göre Apple TV yayın servisini Türkiye'den izlemenin aylık ücreti **49,99 TL** olarak kaydedildi.", "Apple TV Türkiye'de ayrı bir abonelik olarak satılmıyor; servis, aylık **49,99 TL**'den başlayan iCloud+ paketlerine Apple Arcade ile birlikte dahil."],
+                   ["Apple TV'nin abonelik seçeneğini 49,99 TL seviyesinde sunması", "Apple TV'ye 49,99 TL'lik iCloud+ paketiyle erişilebilmesi"]]
     "df06500275": [["0.5 ms", "0,5 ms"]]
     "a4d7e41388": [["yapay zekâ", "yapay zeka"]]
@@ -216,4 +220,5 @@
     "3e93c1756e": {title: "Kutudan virüslü çıkan Android telefonların sayısı hızla artıyor", summary: "Kullanıcıya ulaşmadan önce Android telefonlara yüklenen zararlı yazılımlar yaygınlaşıyor. Cihazın yazılımına yerleşen bu tehditler klasik yöntemlerle kolayca temizlenemiyor."}
     "4d4b788c5c": {title: "Neuralink, ALS hastaları için LINK klinik çalışmasına hasta kabul etmeye başladı"}
+    "16df9266e3": {title: "Apple TV Aralık takvimi belli oldu: Türkiye'de iCloud+ ücretine dahil", short_title: "Apple TV'nin Aralık takvimi belli oldu", seo_title: "Apple TV Aralık takvimi: Bad Monkey geri dönüyor", summary: "Apple TV'nin Aralık yayın takvimi duyuruldu. Bad Monkey ekranlara geri dönüyor. Türkiye'de Apple TV ayrı satılmıyor; aylık 49,99 TL'den başlayan iCloud+ paketlerine dahil.", carousel_points: ["Apple TV'nin Aralık takviminde Bad Monkey dizisinin geri döneceği açıklandı.", "Fraggle Rock özel bir yılbaşı yapımı sunarken dört dizi final yapıyor.", "Türkiye'de Apple TV, aylık 49,99 TL'den başlayan iCloud+ paketlerine dahil."]}
     "73c7bf9f15": {title: "Mercedes-AMG GT SUV tanıtıldı: 1.153 beygir gücünde elektrikli SUV", seo_title: "Mercedes-AMG GT SUV tanıtıldı: 1.153 beygirlik elektrikli"}
     "787a9bdf1d": {title: "iPhone Duo tamir ücretleri açıklandı"}
--- a/templates/guide.html
+++ b/templates/guide.html
@@ -58,5 +58,18 @@
 
   <section class="sources" aria-labelledby="dayanak">
+    {% if guide.checked and guide.checked.sources %}
+    <h2 id="dayanak">Fiyat kaynakları</h2>
+    <ol>
+      {% for s in guide.checked.sources %}
+      <li><a href="{{ s.url }}" rel="noopener" target="_blank">
+        <span><span class="s-name">{{ s.name }}</span><span class="s-title">{{ s.note }}</span></span>
+        <span class="s-go" aria-hidden="true">↗</span>
+      </a></li>
+      {% endfor %}
+    </ol>
+    {% if guide.based %}<h2>İlgili haberlerimiz</h2>{% endif %}
+    {% else %}
     <h2 id="dayanak">Bu rehberin dayandığı haberler</h2>
+    {% endif %}
     <ol>
       {% for p in guide.based %}
@@ -68,7 +81,13 @@
     </ol>
     <p class="disclosure">
+      {% if guide.checked and guide.checked.sources %}
+      Bu sürümdeki fiyatlar {{ guide.checked.date }} tarihinde yukarıdaki kaynaklar karşılaştırılarak güncellendi;
+      birden fazla kaynakta aynı görünen fiyatlar kullanıldı. Fiyatlar kampanyaya, ödeme yöntemine (web, uygulama
+      mağazası) ve tarihe göre değişebilir; abone olmadan önce servisin kendi sayfasından doğrulamanı öneririz.
+      {% else %}
       Bu rehber, {{ site.name }}'de kaynaklarıyla yayımlanan haberlerden yapay zeka yardımıyla derlenir ve ilgili yeni
       bir haber yayımlandığında güncellenir. Rakamlar dayandığı haberlerdekiyle birebir aynıdır; fiyatlar kampanyaya,
       bayiye ve tarihe göre değişebilir, satın almadan önce resmi kaynaktan doğrulamanı öneririz.
+      {% endif %}
       {% if legal.owner %}Sorumlu editör: {{ legal.owner }}. {% endif %}<a href="{{ site.base }}/hakkinda/#ilkeler">Yayın ilkelerimiz</a> ·
       Bir hata görürsen <a href="{{ site.base }}/iletisim/">bize bildir</a>.
@@@SM@@@ FILE content/guides/dijital-abonelik-fiyatlari.json
{
  "slug": "dijital-abonelik-fiyatlari",
  "title": "Dijital abonelik fiyatları",
  "h1": "Dijital abonelik fiyatları: Netflix, Spotify, YouTube Premium ve diğerleri",
  "category": "teknoloji",
  "seo_title": "Dijital abonelik fiyatları Aralık 2026: Netflix, Spotify, YouTube",
  "meta_description": "Netflix, Disney+, HBO Max, Amazon Prime, Spotify, YouTube Premium, PS Plus ve Game Pass'in Aralık 2026 Türkiye fiyatları tek sayfada.",
  "summary": "Netflix, Disney+, HBO Max, Amazon Prime, Spotify, YouTube Premium, Apple Music, iCloud+, PlayStation Plus, Xbox Game Pass ve X'in güncel Türkiye abonelik ücretleri tek sayfada.",
  "body": "4 Aralık 2026 itibarıyla Türkiye'deki dizi-film, müzik, oyun ve sosyal medya aboneliklerinin aylık ücretleri aşağıda. Son aylarda en büyük değişiklik Netflix'te oldu: platform 3 Ekim'de tüm paketlerine yüzde 30'u aşan zam yaptı. Apple TV ise Türkiye'de ayrı satılmıyor, iCloud+ paketlerine dahil.\n\n## Dizi ve film platformları\n\n| Servis | Paket | Aylık fiyat | Not |\n| :--- | :--- | :--- | :--- |\n| Netflix | Temel | 259,99 TL | 1 ekran, 720p |\n| Netflix | Standart | 389,99 TL | 2 ekran, 1080p |\n| Netflix | Premium | 499,99 TL | 4 ekran, 4K |\n| Disney+ | Reklamlı | 249,90 TL | |\n| Disney+ | Reklamsız | 449,90 TL | |\n| HBO Max | Standart | 229,90 TL | Yıllık 2.299 TL; 2 ekran, 1080p |\n| HBO Max | Özel | 299,90 TL | Yıllık 2.999 TL; 4 ekran, 4K |\n| Amazon Prime | Prime üyeliği | 69,90 TL | Prime Video reklamlı izlenir |\n| Amazon Prime | Reklamsız Prime Video | +59,90 TL | Prime üyeliğine ek ücret |\n| Apple TV | iCloud+ 50 GB | 49,99 TL | Ayrı abonelik yok; Apple Arcade da dahil |\n\n## Müzik ve video\n\n| Servis | Paket | Aylık fiyat | Not |\n| :--- | :--- | :--- | :--- |\n| Spotify Premium | Bireysel | 115 TL | |\n| Spotify Premium | Duo | 159 TL | 2 hesap |\n| Spotify Premium | Aile | 199 TL | 6 hesap, aynı ev |\n| Spotify Premium | Öğrenci | 60 TL | Öğrenci doğrulaması gerekir |\n| YouTube Premium | Bireysel | 119,99 TL | YouTube Music dahil |\n| YouTube Premium | Aile | 239,99 TL | 6 kişi, aynı ev |\n| YouTube Premium | Öğrenci | 79,99 TL | |\n| YouTube Premium | Premium Lite | 79,99 TL | Reklamsız video; müzik dahil değil |\n| Apple Music | Bireysel | 89,99 TL | iCloud+ abonelerine 49,99 TL |\n| Apple Music | Aile | 149,99 TL | iCloud+ abonelerine 134,99 TL |\n| Apple Music | Öğrenci | 49,99 TL | |\n\n## iCloud+ (Apple TV ve Apple Arcade dahil)\n\n| Depolama | Aylık fiyat |\n| :--- | :--- |\n| 50 GB | 49,99 TL |\n| 200 GB | 169,99 TL |\n| 2 TB | 549,99 TL |\n| 6 TB | 1.699,99 TL |\n| 12 TB | 3.399,99 TL |\n\n## Oyun abonelikleri\n\n| PlayStation Plus | 1 aylık | 3 aylık | 12 aylık |\n| :--- | :--- | :--- | :--- |\n| Essential | 400 TL | 1.020 TL | 2.890 TL |\n| Extra | 600 TL | 1.660 TL | 4.810 TL |\n| Deluxe | 710 TL | 1.960 TL | 5.560 TL |\n\n| Xbox Game Pass | Aylık fiyat |\n| :--- | :--- |\n| Essential | 269 TL |\n| Premium | 409 TL |\n| PC Game Pass | 419 TL |\n| Ultimate | 529 TL |\n\n## X (Twitter) abonelikleri\n\nX, Ekim 2026'da abonelik kademelerini Plus, Premium, Super ve Ultra olarak yeniledi. Aşağıdaki fiyatlar 16 Ekim'de açıklanan Türkiye fiyatlarıdır.\n\n| Paket | Aylık fiyat | Yıllık fiyat | Not |\n| :--- | :--- | :--- | :--- |\n| X Plus | 379,99 TL | 3.799,90 TL | İlk 6 ay indirimli: 284,99 TL |\n| X Premium | 1.749,99 TL | 17.499,90 TL | İlk ay indirimli: 875 TL |\n| X Super | 5.899,99 TL | 58.999,90 TL | İlk ay indirimli: 2.950 TL |\n| X Ultra | 11.499,99 TL | 114.999,90 TL | İlk ay indirimli: 5.750 TL |\n\n## Son değişiklikler\n\n- **Netflix (3 Ekim 2026):** Temel paket 189,99 TL'den 259,99 TL'ye, Standart 289,99 TL'den 389,99 TL'ye, Premium 379,99 TL'den 499,99 TL'ye çıktı.\n- **Apple TV (Eylül 2026):** Servis Türkiye'ye geldi; ayrı abonelik olarak satılmıyor, aylık 49,99 TL'den başlayan iCloud+ paketlerine dahil.\n- **Amazon Prime Video (17 Haziran 2026):** İçeriklerde reklam gösterilmeye başlandı. Reklamsız izlemek isteyenler Prime üyeliğine ek olarak aylık 59,90 TL ödüyor.\n- **Xbox Game Pass (Nisan 2026):** Ultimate 799 TL'den 529 TL'ye, PC Game Pass 449 TL'den 419 TL'ye indi.\n- **PlayStation Plus:** Yıllık paketlerdeki indirim kampanyası 30 Kasım'da sona erdi; tablodaki normal fiyatlar geçerli.\n",
  "faq": [
    {
      "q": "Netflix Türkiye aylık ücreti ne kadar?",
      "a": "3 Ekim 2026 zammından bu yana Temel paket 259,99 TL, Standart paket 389,99 TL, Premium paket 499,99 TL."
    },
    {
      "q": "Apple TV için ayrıca ücret ödeniyor mu?",
      "a": "Hayır. Türkiye'de Apple TV ayrı satılmıyor; aylık 49,99 TL'den başlayan iCloud+ paketlerine Apple Arcade ile birlikte dahil."
    },
    {
      "q": "Amazon Prime Video'yu reklamsız izlemek ne kadar?",
      "a": "Prime üyeliği aylık 69,90 TL. Reklamsız izlemek için üyeliğe ek olarak aylık 59,90 TL ödeniyor; toplam 129,80 TL."
    },
    {
      "q": "En uygun müzik aboneliği hangisi?",
      "a": "Öğrenciler için Apple Music 49,99 TL, Spotify 60 TL. Bireysel paketlerde Apple Music 89,99 TL, Spotify 115 TL, YouTube Premium 119,99 TL."
    }
  ],
  "based_on": [
    "16df9266e3",
    "2706179519",
    "fe4cfaa7e4"
  ],
  "sig": [
    "16df9266e3@2026-11-23T06:06:19Z",
    "2706179519@2026-10-16T19:16:38Z",
    "fe4cfaa7e4@2026-10-05T05:00:54Z"
  ],
  "checked": {
    "date": "4 Aralık 2026",
    "sources": [
      {
        "name": "HBO Max",
        "url": "https://www.hbomax.com/tr/en",
        "note": "Resmi sayfa: HBO Max paket fiyatları"
      },
      {
        "name": "ShiftDelete.Net",
        "url": "https://shiftdelete.net/dijital-abonelik-fiyatlari",
        "note": "Dijital abonelik fiyatları listesi"
      },
      {
        "name": "TechTurco",
        "url": "https://www.techturco.com/abonelik-fiyatlari",
        "note": "Disney+, Spotify, Apple Music ve iCloud+ fiyatları (1 Aralık 2026)"
      },
      {
        "name": "ioptera",
        "url": "https://ioptera.com/tr/abonelik-fiyatlari",
        "note": "Netflix, YouTube Premium, Amazon Prime ve Game Pass fiyatları (15 Kasım 2026)"
      },
      {
        "name": "DonanımHaber",
        "url": "https://www.donanimhaber.com/netflix-turkiye-fiyatlari-yuzde-30-dan-fazla-zamlandi--211203",
        "note": "Netflix Türkiye zammı"
      },
      {
        "name": "Teknoblog",
        "url": "https://www.teknoblog.com/playstation-plus-turkiye-zammi-aciklandi/",
        "note": "PlayStation Plus Türkiye fiyatları"
      },
      {
        "name": "DonanımHaber",
        "url": "https://www.donanimhaber.com/xbox-game-pass-fiyatlarina-indirim-geldi-iste-yeni-fiyatlar--204765",
        "note": "Xbox Game Pass Türkiye fiyatları"
      },
      {
        "name": "Teknoblog",
        "url": "https://www.teknoblog.com/prime-video-reklamsiz-paket-fiyati-turkiyede-5990-tl-oldu/",
        "note": "Amazon Prime ve reklamsız Prime Video"
      },
      {
        "name": "Euronews",
        "url": "https://tr.euronews.com/2026/09/15/apple-tv-turkiyeye-geliyor-icloud-abonelerine-ucretsiz-olacak",
        "note": "Apple TV ve iCloud+ fiyatları"
      }
    ]
  },
  "created_at": "2026-11-24T18:07:48Z",
  "updated_at": "2026-12-04T06:30:00Z",
  "history": [
    {
      "at": "2026-12-04T06:30:00Z",
      "note": "Netflix, Disney+, HBO Max, Amazon Prime, Spotify, YouTube Premium, Apple Music, iCloud+, PlayStation Plus ve Xbox Game Pass fiyatları eklendi; Apple TV bilgisi düzeltildi (ayrı abonelik yok, iCloud+'a dahil)."
    },
    {
      "at": "2026-11-24T18:07:48Z",
      "note": "İlk sürüm."
    }
  ]
}
@@@SM@@@ SHA
c1915a6ea0f80d1bcd4cac0fa2e9fc469eb1c57d478204038febb29e364ffdec config.yaml
784c443d782ba79c1a4746aa8d4af7da4d71ec414a50fc8296cde328529b4843 templates/guide.html
73fbb8f21740e5ec95e17b756e704bd12ca7b5826a64d69718fcb08f7566ec9e content/guides/dijital-abonelik-fiyatlari.json

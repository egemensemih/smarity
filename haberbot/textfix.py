"""Türkçe metin düzeltmeleri (yapay zekaya gerek kalmadan, kurallı ve güvenli).

1) Türkçe karakteri düşmüş sözcükler: "cikis tarihi aciklandi" → "çıkış tarihi açıklandı".
   Sözlük, sitedeki haberlerin metinlerinden kendiliğinden öğrenilir (+ sık sözcüklerden oluşan çekirdek liste).
   Yalnızca Türkçe karakterli hâli bilinen ve düz hâli ayrı bir sözcük olmayan kelimeler düzeltilir; cümle ortasında
   büyük harfle başlayan (özel ad olabilecek) sözcüklere, sözlükte de özel ad olarak geçmiyorsa dokunulmaz.
2) Küçük harfle başlayan marka adları: "İPhone" → "iPhone", "EFlyer 2" → "eFlyer 2".
3) Etiketlerin görünen adı: "elektrikli otomobil" → "Elektrikli otomobil" (içinde büyük harf varsa olduğu gibi).
"""
from __future__ import annotations

import re
from collections import Counter

TR_LETTERS = "çğıöşüÇĞİÖŞÜ"
FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
                      "Ç": "C", "Ğ": "G", "İ": "I", "Ö": "O", "Ş": "S", "Ü": "U", "â": "a", "Â": "A", "î": "i", "û": "u"})
WORD = re.compile(r"[A-Za-zÇĞİÖŞÜçğıöşüÂâÎîÛû]+")

SEED = """
açıkladı açıklandı açıklama açıklamada açıklamasına açık açıklığı çıkış çıkışı çıktı çıkıyor çıkacak çıkarıyor çıkardı
erişim erişimi erişimini kararı kararları kararlar karşı karşısında Atatürk Türkiye Türkiye'de Türk Türkçe İstanbul Ankara İzmir
özellik özellikleri özelliği özelliğini özel güncelleme güncellemesi güncellendi şirket şirketi şirketin şirketler şirketleri
üretim üretimi üretti üretiyor üretici kullanıcı kullanıcılar kullanıcıların kullanım kullanılıyor ücretsiz ücret ücreti
oyuncu oyuncular oyuncuların sürüm sürümü sürümünü donanım donanımı yazılım yazılımı öğrenme öğrendi büyük büyüme küçük
çok göre önce sonra dünya dünyanın geliştirdi geliştirme geliştiriyor geliştirici güç gücü gücünü hız hızı hızlı ürün ürünü
ürünleri ürünler satış satışa satışları tanıttı tanıtıldı tanıtım başladı başlıyor başlattı başarı başarılı akıllı gözlük
gözlüğü şarj güvenlik güvenliği düşük düşüş yüksek artış artırdı yatırım yatırımı girişim girişimi işlemci işlemcisi çip çipi
sürücü sürücüsüz aracı araç araçlar çalıştı çalıştırıldı çalışıyor çalışma iş işbirliği ortaklık müşteri müşteriler abonelik
üyelik gösterdi gösteriyor görüntü görüntülü sesli yenilik yenilikleri yeniliği gün günü günü Eylül Ekim Kasım Aralık Şubat
Mayıs Ağustos tarihi tarihinde çıkış tarihi ilgili ilgi dikkat değişiklik değişti dönüşüm döneminde dönem hâlâ şu anda
şimdi şöyle böyle üzere üzerinde içinde için içerik içeriği ağ ağı bağlantı bağlantısı uygulama uygulaması uygulamasının
ülke ülkede ülkeler bölge bölgesinde önemli öne öncelik ödeme ödül ölçek ölçüde örnek örneğin ücretli üst ünlü ünvanı
güncel güney kuzey doğu batı ışık işık süre süreç sürecinde süresi sürdürülebilir sağlık sağlıyor sağladı sağlayacak
Çin Çinli Japonya Güney Kore Avrupa Birliği yapımcı yapımı yönetici yönetim yöntem yöntemi çözüm çözümü çözümler
aksi
"""
SHORT_OK = {"cok": "çok", "uc": "üç", "guc": "güç", "hiz": "hız", "ise": None, "ic": "iç", "dis": "dış"}
LOWER_BRANDS = """iPhone iPad iPadOS iOS iMac iCloud iMessage iTunes iPod macOS watchOS visionOS tvOS eSIM eFootball eVTOL eBay
iRobot xAI eFlyer eGolf eMobility iX iQOO""".split()


def fold(s: str) -> str:
    return s.translate(FOLD)


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def tr_upper_first(s: str) -> str:
    if not s:
        return s
    c = s[0]
    c = "İ" if c == "i" else "I" if c == "ı" else c.upper()
    return c + s[1:]


class Fixer:
    """Sözlüğü haber metinlerinden öğrenen düzeltici."""

    def __init__(self, texts: list[str] | None = None):
        orig: dict[str, Counter] = {}
        plain: set[str] = set()
        for text in [SEED] + list(texts or []):
            for w in WORD.findall(text or ""):
                if any(ch in TR_LETTERS for ch in w):
                    key = tr_lower(fold(w)) if w[0].isupper() else fold(w).lower()
                    orig.setdefault(key, Counter())[w] += 1
                else:
                    plain.add(w.lower())
        self.map: dict[str, str] = {}
        for key, c in orig.items():
            if key in plain or (len(key) < 4 and key not in SHORT_OK):
                continue
            # en sık görülen yazım; küçük harfli hâli varsa o esas alınır (cümle başı büyük harfi sayılmaz)
            lows = Counter({w: n for w, n in c.items() if not w[0].isupper()})
            best = (lows or c).most_common(1)[0][0]
            self.map[key] = best
        for k, v in SHORT_OK.items():
            if v:
                self.map.setdefault(k, v)
        # cümle başında büyük harfle yazılan biçimler (başlık küçük harfle başlamasın: "yapay zeka…" → "Yapay zeka…",
        # "youtube…" → "YouTube…"); hep küçük yazılan marka (microagi, fizy, e2vc) hiç büyük görülmediği için dokunulmaz
        self.caps: dict[str, Counter] = {}
        for text in list(texts or []):
            for w in WORD.findall(text or ""):
                if w[0].isupper() and not w.isupper():
                    self.caps.setdefault(tr_lower(w), Counter())[w] += 1
        self.brands = {b.lower(): b for b in LOWER_BRANDS}
        for text in texts or []:
            for w in re.findall(r"\b[a-z]{1,2}[A-Z][A-Za-z0-9]*\b", text or ""):
                self.brands.setdefault(w.lower(), w)

    # ── sözcük düzeltme ──
    def _word(self, w: str, sentence_start: bool) -> str:
        if any(ch in TR_LETTERS for ch in w):
            return w
        lw = w.lower()
        rep = self.map.get(lw)
        if not rep:
            return w
        if w.isupper() and len(w) > 1:
            return rep.replace("i", "İ").replace("ı", "I").upper()
        if w[0].isupper():
            if rep[0].isupper():          # sözlükte de özel ad: Ataturk → Atatürk
                return rep
            return tr_upper_first(rep) if sentence_start else w   # cümle ortasında büyük harf: özel ad olabilir
        return rep if not rep[0].isupper() else w

    def diacritics(self, text: str) -> str:
        if not text:
            return text
        out, last, start = [], 0, True
        for m in WORD.finditer(text):
            gap = text[last:m.start()]
            if re.search(r"[.!?:\n]\s*$", gap) or (last == 0 and not gap.strip()):
                start = True
            out.append(gap)
            out.append(self._word(m.group(), start))
            start = False
            last = m.end()
        out.append(text[last:])
        return "".join(out)

    def brands_case(self, text: str) -> str:
        """İPhone / IPhone / EFlyer → iPhone / eFlyer (cümle başında büyütülmüş küçük harfli markalar)."""
        def fix(m):
            w = m.group(0)
            key = tr_lower(w[0]) + w[1:].lower() if w[0] in "İI" else w.lower()
            b = self.brands.get(key)
            return b if b and w != b and w[1:] == b[1:] else w
        return re.sub(r"\b[A-ZİÇĞÖŞÜ][A-Z][A-Za-z0-9]*\b", fix, text or "")

    def text(self, s: str) -> str:
        return slips(self.brands_case(self.diacritics(s))) if s else s

    def cap_first(self, s: str) -> str:
        """Başlık / özet küçük harfle başlamasın. Türkçe sözcük büyütülür; diğerleri metinlerde cümle başında en sık
        görülen biçimiyle yazılır (youtube → YouTube). iPhone, macOS gibi içinde büyük harf olanlar ve hiç büyük harfle
        görülmemiş adlar (microagi, fizy) olduğu gibi kalır."""
        m = re.match(r"\s*([A-Za-zÇĞİÖŞÜçğıöşüÂâÎîÛû][\w:]*)", s or "")
        if not m:
            return s
        w = m.group(1)
        if not w[0].islower() or not w.isalpha() or any(c.isupper() for c in w[1:]):
            return s
        if w.lower() in self.brands:          # iphone → iPhone
            rep = self.brands[w.lower()]
        elif any(ch in TR_LETTERS for ch in w):
            rep = tr_upper_first(w)
        else:
            forms = self.caps.get(tr_lower(w))
            if not forms or sum(forms.values()) < 2:
                return s
            rep = forms.most_common(1)[0][0]
        return s[:m.start(1)] + rep + s[m.end(1):]

    def post(self, p: dict) -> list[str]:
        """Bir haberin metin alanlarını düzelt; değişen alan adlarını döndür."""
        changed = []
        for k in ("title", "short_title", "summary", "body", "seo_title", "meta_description", "kicker",
                  "hero_stat_label", "image_alt", "cover_text", "focus_keyword", "cover_headline", "cover_highlight",
                  "update_note"):
            v = p.get(k)
            if isinstance(v, str) and v:
                nv = self.text(repair_body(v) if k == "body" else v)
                if k in ("title", "short_title", "seo_title", "summary", "meta_description"):
                    nv = self.cap_first(nv)
                if nv != v:
                    p[k] = nv
                    changed.append(k)
        for k in ("tags", "carousel_points"):
            v = p.get(k)
            if isinstance(v, list):
                nv = [self.text(x) if isinstance(x, str) else x for x in v]
                if nv != v:
                    p[k] = nv
                    changed.append(k)
        return changed


# Yazarın ara sıra yaptığı, anlamı değiştirmeden her zaman düzeltilebilecek yazım kaymaları
SLIPS = ((re.compile(r"\b([Aa])ksı takdirde"), r"\1ksi takdirde"),
         (re.compile(r"\b([Hh])erşey"), r"\1er şey"), (re.compile(r"\b([Bb])irşey"), r"\1ir şey"),
         (re.compile(r"\b([Hh])iç bir\b"), r"\1içbir"), (re.compile(r"\b([Mm])alesef\b"), r"\1aalesef"),
         (re.compile(r"\b([Şş])uan\b"), r"\1u an"), (re.compile(r"\b([Yy])anlız"), r"\1alnız"))


# iPhone, iPad… Türkçe büyük İ ile yazılmış: "İphone 18" → "iPhone 18"
I_BRANDS = {"phone": "iPhone", "pad": "iPad", "os": "iOS", "mac": "iMac", "cloud": "iCloud", "padOS".lower(): "iPadOS"}
I_RE = re.compile(r"\bİ(phone|pados|pad|os|mac|cloud)\b")


def repair_body(text: str) -> str:
    """Yazarın bozuk döndürdüğü biçim: metne düz yazı olarak giren "\\n" satır sonu olur, cümleye yapışan alt başlık ayrılır."""
    text = (text or "").replace("\\r", "").replace("\\n", "\n")
    if "nn## " in text:      # ters bölüsü düşmüş satır sonları: "sunuldu.nn## Şubat ayında"
        text = re.sub(r"nn(?=#{2,3} |[*-] |\*\*|[A-ZÇĞİÖŞÜ])", "\n\n", text)
    text = re.sub(r"(?<=[.!?…])[ \t]*(#{2,3} )", r"\n\n\1", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def collapsed(body: str) -> bool:
    """Yazar satır sonlarını düşürmüş mü: alt başlık cümlenin içinde kalmış ya da uzun metin tek paragraf."""
    b = repair_body(body)
    return bool(re.search(r"(?<!\n)(?<!^)#{2,3} ", body or "")) or (len(b) > 900 and b.count("\n\n") < 2) \
        or any(ln.startswith("#") and len(ln) > 130 for ln in b.split("\n"))


def reflow(body: str, marks: list[str]) -> str:
    """Satır sonları kaybolmuş metni yeniden böler: marks alt başlıklardır; "¶" ile başlayan işaret yeni paragrafın ilk
    sözcükleridir. Liste maddeleri, tablo satırları ve "Neden önemli?" kendi satırına alınır, uzun paragraf bölünür."""
    s = re.sub(r"\bnn(?=[A-ZÇĞİÖŞÜ])|(?<=[a-zçğıöşü?.!:])nn(?=[A-ZÇĞİÖŞÜ#*])", "\n\n", repair_body(body))
    s = re.sub(r"(?<=[.)!?])n\* (?=\S)", "\n* ", s)
    for m in marks:
        if m.startswith("¶"):
            s = s.replace(m[1:], "\n\n" + m[1:], 1)
        else:
            s = re.sub(r"\s*(?:#{2,3}\s*)+" + re.escape(m) + r"\s*(?:#{2,3}\s*)?", lambda _m, h=m: f"\n\n## {h}\n\n", s, count=1)
    s = re.sub(r"\s*(?=\*\*Neden önemli\?)", "\n\n", s)
    if len(re.findall(r"[ \n]\* \S", s)) > 1:
        s = re.sub(r"(?<=:)[ \t]+\* ", "\n\n* ", s)
        s = re.sub(r"(?<=\S)[ \t]+\* (?=\S)", "\n* ", s)
    if "| |" in s:
        s = re.sub(r"[ \t]+(?=\| [^|\n]+ \| [^|\n]+ \| \|)", "\n\n", s, count=1)
        s = re.sub(r"\| +\|", "|\n|", s)
        s = re.sub(r"(\|)[ \t]{2,}(?=[A-ZÇĞİÖŞÜ])", r"\1\n\n", s)
    out = []
    for block in re.split(r"\n{2,}", s):
        block = block.strip()
        if not block:
            continue
        if len(block) <= 480 or block[0] in "#*|-":
            out.append(block)
            continue
        part = ""
        for sent in re.split(r"(?<=[a-zçğıöşü\d)\"”%][.!?]) (?=[A-ZÇĞİÖŞÜ\"“])", block):
            if part and len(part) + len(sent) > 400:
                out.append(part)
                part = ""
            part = f"{part} {sent}".strip()
        out.append(part)
    return "\n\n".join(out)


def slips(text: str) -> str:
    text = I_RE.sub(lambda m: I_BRANDS[m.group(1)], text)
    for pat, rep in SLIPS:
        text = pat.sub(rep, text)
    return text


def missing_turkish(text: str) -> bool:
    """Uzun bir Türkçe metinde hiç Türkçe karakter yoksa (büyük olasılıkla karakterler düşmüş)."""
    words = [w for w in WORD.findall(text or "") if w[0].islower()]
    return len(words) >= 6 and not any(ch in TR_LETTERS for ch in text)


def tag_display(tag: str) -> str:
    """Etiketin görünen adı: tamamı küçük harfse ilk harf büyür (Türkçe kurallarıyla)."""
    t = (tag or "").strip()
    if not t or any(ch.isupper() for ch in t):
        return t
    return tr_upper_first(t)


# Şirket / ürün adından karşılaştırma anahtarı ("HONOR Watch 6" → "honor"): aynı şirketin haberlerini tanımak için
_EKEY_STOP = {"the", "a", "an", "new", "yeni"}
_EKEY_GENERIC = {"turkiye", "abd", "cin", "avrupa", "japonya", "kore", "yapay", "elektrikli", "akilli", "otonom", "oyun",
                 "otomobil", "teknoloji", "girisim", "yatirim", "uzay", "robot", "robotlar", "insansi", "batarya",
                 "siber", "veri", "bulut", "kripto", "bitcoin", "ai", "ev", "suv", "5g", "6g"}


def entity_key(name: str) -> str:
    words = [w.strip(".'’-") for w in re.split(r"[\s/,:;()]+", fold(name or "").lower().strip())]
    words = [w for w in words if w and w not in _EKEY_STOP]
    if not words or len(words[0]) < 2 or words[0] in _EKEY_GENERIC:
        return ""
    return words[0]


def primary_key(p: dict) -> str:
    """Haberin ana şirket/ürün anahtarı: önce ayıklamanın verdiği adlar, yoksa ilk etiketler."""
    for e in list(p.get("entities") or []) + list(p.get("tags") or [])[:2]:
        k = entity_key(e)
        if k:
            return k
    return ""


TITLE_STOP = {"the", "a", "an", "new", "yeni", "ve", "ile", "için", "bu", "how", "why", "what", "this", "is", "to", "in",
              "on", "of", "for", "and", "with", "türkiye", "turkey", "türkiye'de", "here's", "here", "it", "its", "you",
              "işte", "ilk", "resmi", "artık"}


def title_words(text: str) -> set[str]:
    """Başlıktaki ayırt edici sözcükler (özel adlar ve sayılar): farklı dillerdeki aynı haberi eşleştirmek için."""
    out = set()
    for w in re.findall(r"[\wÇĞİÖŞÜçğıöşü][\w'’.\-ÇĞİÖŞÜçğıöşü]*", text or ""):
        w = w.strip(".-'’")
        base = re.split(r"['’]", w)[0]
        if len(base) < 2 or not (base[0].isupper() or any(c.isdigit() for c in base)):
            continue
        k = base.replace("İ", "i").replace("I", "ı").lower() if base[0] in "İI" else base.lower()
        if k not in TITLE_STOP:
            out.add(k)
    return out


def entity_keys(p: dict) -> set[str]:
    names = list(p.get("entities") or []) or list(p.get("tags") or [])[:1]
    return {k for k in (entity_key(e) for e in names) if k}


# ── Otomotiv: araba haberini tanı (kategori geçişi için) ─────
CAR_BRANDS = {
    "toyota", "lexus", "honda", "acura", "nissan", "infiniti", "mazda", "subaru", "mitsubishi", "suzuki", "hyundai", "kia",
    "genesis", "bmw", "mini cooper", "rolls-royce", "mercedes", "mercedes-benz", "mercedes-amg", "maybach", "audi", "volkswagen",
    "vw", "porsche", "lamborghini", "bentley", "bugatti", "skoda", "škoda", "seat", "cupra", "ferrari", "maserati",
    "alfa romeo", "fiat", "lancia", "jeep", "chrysler", "dodge", "chevrolet", "cadillac", "gmc", "buick",
    "general motors", "ford", "lincoln", "tesla", "rivian", "lucid", "lucid motors", "polestar", "volvo", "renault",
    "dacia", "peugeot", "citroën", "citroen", "opel", "ds automobiles", "stellantis", "jaguar", "land rover",
    "range rover", "aston martin", "mclaren", "lotus", "byd", "nio", "xpeng", "li auto", "zeekr", "geely", "chery",
    "omoda", "jaecoo", "mg motor", "togg", "waymo", "zoox", "leapmotor", "lynk & co", "denza", "yangwang",
    "aito", "rimac", "koenigsegg", "pagani", "alpine", "abarth", "isuzu", "scout", "fisker", "vinfast",
}
CAR_WORDS = re.compile(r"\b(otomobil|elektrikli araç|elektrikli otomobil|elektrikli suv|suv\b|sedan|hatchback|pikap|"
                       r"motosiklet|robotaksi|şarj istasyon|menzilli|beygir|model y\b|model 3\b|cybertruck|su7|yu7)", re.I)
NOT_CAR = re.compile(r"optimus|insansı robot|humanoid|starlink|spacex|carplay|android auto", re.I)


def is_car_story(d: dict) -> bool:
    """Haber bir araba / elektrikli araç / araç üreticisi haberi mi? (Tesla'nın robotu, CarPlay vb. hariç)"""
    text = f"{d.get('title', '')} {d.get('summary', '')}"
    if NOT_CAR.search(text):
        return False
    names = {str(x).strip().lower() for x in (d.get("entities") or []) + (d.get("tags") or [])}
    first = {n.split()[0] for n in names if n}
    if names & CAR_BRANDS or first & (CAR_BRANDS - {"seat", "scout", "alpine", "genesis", "lotus", "smart"}):
        return True
    return bool(CAR_WORDS.search(d.get("title", "")))


# ── Dil denetimi: başlık İngilizce mi kalmış? ─────────────────
EN_WORDS = {"the", "of", "for", "on", "in", "to", "with", "and", "its", "is", "are", "a", "an", "from", "by", "at", "as",
            "after", "says", "gets", "launches", "announces", "reveals", "adds", "pins", "focus", "reboot", "new", "will",
            "could", "over", "into", "how", "why", "what", "customers", "business", "about", "this", "that", "now"}


def looks_english(text: str) -> bool:
    """Türkçe harf hiç yok ve en az iki İngilizce bağlaç/sözcük var → İngilizce."""
    if not text or re.search(r"[çğıöşüÇĞİÖŞÜ]", text):
        return False
    words = re.findall(r"[a-z']+", text.lower().replace("’", "'"))
    if set(words) & TR_WORDS:
        return False
    hits = [w for w in words if w in EN_WORDS or w.endswith("'s")]
    strong = [w for w in hits if w not in {"the", "of", "a", "an"}]   # "The Last of Us" gibi adlar sayılmaz
    return len(hits) >= 3 or (len(hits) >= 2 and bool(strong))


TR_WORDS = {"ve", "ile", "bir", "yeni", "icin", "oldu", "geliyor", "tanitildi", "aciklandi", "sezon", "tarihi", "fiyati",
            "fiyat", "satis", "ozellikleri", "cikti", "duyurdu", "geldi", "artik"}


# ── yayın öncesi metin denetimi (yazı işleri masasına ipucu) ──────────────
FILLER = ("merakla beklenen", "dikkat çek", "öne çık", "gözler önüne ser", "yeni bir dönem", "önemli bir adım",
          "teknoloji dünyası", "yerini koru", "olarak değerlendiril", "ses getir", "potansiyeli taşı", "kapı arala",
          "büyük önem taşı", "bir kez daha göster", "merak konusu", "heyecan yarat", "iddialı bir", "çığır aç",
          "deneyimini bir üst", "gün yüzüne çık", "önem arz et", "zemin hazırla", "fark yarat")
# doğal ikilemeler: hata sayılmaz ("adım adım", "ayrı ayrı")
TWIN_OK = {"adım", "ayrı", "zaman", "tekrar", "parça", "katman", "kelime", "hatta", "sık", "yavaş", "hızlı", "bire", "uzun",
           "kısa", "derin", "sıcak", "kat", "çeşit", "türlü", "grup", "satır", "madde", "yer", "ara", "tek", "baştan"}
_NUM = re.compile(r"\d+(?:[.,:]\d+)*")


def _digits(text: str) -> set[str]:
    out = set()
    for n in _NUM.findall(text or ""):
        d = re.sub(r"\D", "", n)
        out.add(d)
        out.add(d.rstrip("0") or d)                      # 5,30 ≈ 5,3 · 5.000 ≈ 5 bin
    return out


def unsourced_numbers(text: str, source: str) -> list[str]:
    """Metinde olup kaynakta hiç geçmeyen sayılar. Tek haneliler atlanır (kaynakta yazıyla geçebilir)."""
    known = _digits(source)
    out = []
    for n in _NUM.findall(text or ""):
        d = re.sub(r"\D", "", n)
        if len(d) > 1 and d not in known and (d.rstrip("0") or d) not in known and n not in out:
            out.append(n)
    return out


def drop_lead_heading(body: str) -> str:
    """Haber alt başlıkla başlamaz: ilk satır "## …" ise atılır (başlığın hemen altında ikinci bir başlık gibi duruyordu)."""
    return re.sub(r"\A\s*#{1,4} [^\n]*\n+(?=\s*\S)", "", body or "")


def copy_notes(res: dict, source: str) -> list[str]:
    """Taslaktaki ölçülebilir sorunlar: kaynakta olmayan sayı, klişe, yinelenen sözcük, kaynak adıyla başlayan giriş."""
    body = res.get("body") or ""
    text = " ".join([res.get("title") or "", res.get("summary") or "", body])
    low = tr_lower(text)
    notes = []
    nums = unsourced_numbers(text, source)
    if nums:
        notes.append("Numbers not found in the sources (verify each; delete or correct if unsupported): " + ", ".join(nums[:12]))
    fill = [f for f in FILLER if f in low]
    if fill:
        notes.append("Filler phrases to remove (Turkish stems): " + ", ".join(fill))
    twins = [m for m in dict.fromkeys(re.findall(r"\b([a-zçğıöşü]{3,}) \1\b", low)) if m not in TWIN_OK]
    if twins:
        notes.append("Accidentally repeated words: " + ", ".join(f"{t} {t}" for t in twins))
    for k in ("summary", "body"):
        if re.match(r"\W*[^.]{0,60}?(?:aktardığına|haberine|bildirdiğine|duyurusuna|açıklamasına|bilgilere) göre", res.get(k) or ""):
            notes.append(f"The {k} opens with the source's name instead of the news")
    if re.search(r"Türkiye[^.]{0,120}(?:henüz|bulunmuyor|yapılmadı|paylaşılmadı|açıklanmadı)", body):
        notes.append("There is a 'nothing announced for Türkiye' sentence: keep it only if this is a consumer product normally "
                     "sold in Türkiye, otherwise delete it")
    sents = [re.sub(r"\W+", " ", tr_lower(x)).strip() for x in re.split(r"(?<=[.!?])\s+", body)]
    longs = [x for x in sents if len(x) > 40]
    if len(longs) != len(set(longs)):
        notes.append("A sentence is repeated in the body")
    return notes

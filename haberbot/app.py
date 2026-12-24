"""Ana akış: topla → ayıkla → yaz → (onay | otomatik) → yayınla.  Telegram etkileşimleri de burada."""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import time
from datetime import timedelta
from urllib.parse import urlsplit

import requests

from . import guides as guidesmod
from . import markets as marketsmod
from . import photos, policy
from . import report as reportmod
from .config import CATEGORIES, DEFAULT_CATEGORY, Config, category_label, indexnow_key
from .covers import COVER_VERSION, PHOTO_COVER_VERSION, photo_design
from .extract import full_text
from .instagram import Instagram, InstagramError, TokenStore, Zernio, fingerprint, head_ok, is_fb_token, is_meta_token
from .llm import LLMError, MockLLM, estimate_cost, make_llm
from .prompts import (APPEAL_SCHEMA, COVERLINE_SCHEMA, DESK_SCHEMA, desk_system, desk_user, EDIT_SCHEMA, FLAG_LABELS, FLAGS, PHOTO_SCHEMA, SEO_SCHEMA, TRIAGE_SCHEMA,
                      SAME_EVENT_SCHEMA, same_event_system, same_event_user,
                      SOCIAL_SCHEMA, social_system, social_user, VISUAL_SCHEMA, visual_system, visual_user,
                      photo_system, photo_user,
                      WRITE_SCHEMA, appeal_system, appeal_user, coverline_system, coverline_user, edit_system, edit_user,
                      seo_system, seo_user, triage_system, triage_user, write_system, write_user)
from .sources import fetch_all
from .store import Store, read_json, write_json
from .site import about_turkiye, hot, outlet_count
from .textfix import (Fixer, collapsed, copy_notes, drop_lead_heading, entity_keys, is_car_story, looks_english, reflow,
                      title_words, unsourced_numbers)
from .telegram import MockTelegram, Telegram, TelegramError
from .util import (clip, hours_since, iso, local, log, now_utc, short_hash, slugify,
                   tr_date)

KIND_ORDER = {"official": 0, "media": 1, "community": 2}
# Uzun süren düğmeler: (hemen gösterilen yanıt, işlem bitince beklenen sonuç)
SLOW_ACTIONS = {
    "p": ("⏳ Yayınlanıyor…", "✅ Yayınlandı"),
    "P": ("⏳ Yayınlanıyor…", "⭐ Yayınlandı ve manşete alındı"),
    "v": ("⏳ Yeni görsel hazırlanıyor…", "🎨 Yeni görsel hazır"),
    "g": ("⏳ Fotoğraf değiştiriliyor…", "🖼 Fotoğraf değişti"),
    "n": ("⏳ Fotoğraflar kaldırılıyor…", "🚫 Fotoğraflar kaldırıldı"),
    "w": ("⏳ Yeniden yazılıyor…", "🔁 Yeniden yazıldı"),
}
IG_WINDOW_DEFAULT = [8, 24]
IG_FORMATS = {"post": "Gönderi", "story": "Hikâye"}   # Instagram paylaşım biçimleri (sıradaki haber)
# görsel yönetmenin onayladığı kart hâli (Telegram'da gösterilir)
IG_VARIANTS = {"auto": "fotoğraf tam ekran", "contain": "fotoğraf kırpılmadan", "nophoto": "fotoğrafsız, kategori renginde zemin"}
CONF_LABEL = {"yuksek": "yüksek", "orta": "orta", "dusuk": "düşük"}
COMMANDS = [
    ("durum", "Sistem durumu ve istatistikler"),
    ("bekleyen", "Onay bekleyen haberler"),
    ("mod", "Yayın modu: manuel / kural / tam"),
    ("topla", "Kaynakları hemen tara"),
    ("duraklat", "Toplama ve otomatik yayını durdur"),
    ("devam", "Yeniden başlat"),
    ("kaynaklar", "Kaynaklar ve onay oranları"),
    ("manset", "Manşeti yönet: haberi manşete al / çıkar"),
    ("secki", "Yayın yönetmeninin son kararları (neden seçildi / elendi)"),
    ("instagram", "Instagram paylaşımları: durum / kapat / ac / dene"),
    ("rapor", "Son 7 günün okur ve yayın raporu"),
    ("yardim", "Nasıl kullanılır"),
]
COMMANDS_VERSION = 6
COVERLINE_V = 3               # kapak başlığı yazım kuralları değişince eski haberlerin kapak başlıkları yeniden yazılır
PHOTO_VET_V = 2               # fotoğraf editörü ölçütleri değişince artır: son iki haftanın fotoğrafları yeniden denetlenir
RESELECT_V = 1                # seçki ölçütleri değişince artır: onay bekleyen yığın bir kez yeniden elden geçer
KEYBOARD_VERSION = 4          # yayındaki haber mesajlarının düğmeleri bu sürüme göre bir kez yenilenir
HELP = """<b>Nasıl çalışır?</b>
Kaynaklar düzenli taranır; teknoloji, girişim, yapay zeka, ürün, otomobil ve oyun dünyasından önemli haberler Türkçe yazılıp buraya düşer.

✅ <b>Yayınla</b> — siteye koyar
❌ <b>Reddet</b> — yayınlamaz (Geri al ile dönebilirsin)
📄 <b>Tam metin</b> — haberin tamamını gösterir
🔁 <b>Yeniden yaz</b> — yapay zeka metni yeniden yazar
🖼 <b>Başka foto</b> — kapaktaki fotoğrafı sıradaki fotoğrafla değiştirir
🎨 <b>Yazılı kapak / Yeni kapak</b> — kapağı bizim yazılı tasarımımıza çevirir ya da yenisini üretir (fotoğraflar haberde kalır)
🚫 <b>Fotoğrafsız</b> — haberdeki tüm fotoğrafları kaldırır
🔤 <b>Kapak başlığı</b> — mesajı yanıtlayıp <code>görsel: Starship ilk kez yörüngede</code> gibi kısa bir başlık yazarsan kapakta o yazar
✏️ <b>Düzeltme</b> — bir haber mesajını <i>yanıtlayıp</i> talimat yaz: "başlığı kısalt", "ikinci paragrafı çıkar" gibi. Yayınlanmış habere de uygulanır.
🗑 <b>Kaldır</b> — yayınlanmış haberi siteden kaldırır
⭐ <b>Yayınla + manşet</b> — onay beklerken tek tuşla yayınlar ve manşete alır
⭐ <b>Manşete al</b> — haberi 36 saat ana sayfa manşetinin en başına koyar (<code>/manset</code> ile son haberlerden de seçebilirsin)
🙈 <b>Ana sayfada gösterme</b> — haber ana sayfaya çıkmaz, kategoride ve "Tüm haberler"de kalır

<b>Seçki:</b> Sitede aynı gün her şey yer almaz. Haber masası aynı olayı tek habere toplar; yayın yönetmeni o güne kadar yayınlananları görerek karar verir: bu alanı takip eden biri için günün kaçırılmaması gereken gelişmesi mi? Aynı olay tek haber olur; yayındaki bir haberin devamı gelirse yeni haber yerine 🔄 <b>güncelleme önerisi</b> gelir; onaylarsan mevcut haber yeni gelişmeyle güncellenir, adresi değişmez. Neyin neden elendiğini /secki gösterir.

<b>Ana sayfa seçkisi:</b> Her haber ana sayfaya çıkmaz. Yapay zeka her habere bir ilgi puanı verir; puan ve tazeliğe göre en dikkat çekiciler manşete ve "Öne çıkanlar"a girer.

<b>Yayın kuralı</b> (yönetmenin seçtiği haberler için):
🟢 <b>Otomatik</b> — en az 3 farklı kaynakta çıkan ve geniş kitleye hitap eden ya da büyük bir markaya ait haber doğrudan yayınlanır, sana sessizce bildirilir.
⏳ <b>Sorar + bekler</b> — geniş kitleli ama henüz 1-2 kaynakta olan haber sana sorulur; sen karar vermeden 3. kaynak gelirse kendiliğinden yayınlanır.
🟡 <b>Sorar</b> — küçük kitleye hitap eden ve büyük marka olmayan haber.
🔴 <b>Hep sorar</b> — uyarı işaretli (iddia, söylenti) haberler, Vivo / Oppo gibi listedeki markalar.
Otomatik yayınlanan 2 haberi 3 gün içinde kaldırırsan otomatik yayın kendiliğinden durur; <code>/mod kural</code> ile yeniden açılır. <code>/mod manuel</code>: her şey sorulur.
<b>Tam otonom</b> (<code>/mod tam</code>): yönetmenin seçtiği her haber sorulmadan yayınlanır ve sana "yayınlandı" diye gelir. Şüpheli içerik (doğrulanmamış iddia, söylenti, çelişen kaynak, eski haber, tanıtım) ve listedeki markalar hiç yayınlanmaz; sana da sorulmaz. Beğenmediğini 🗑 <b>Kaldır</b>'la çıkar: reddettiğin ve kaldırdığın haberler yönetmene "sahibin istemediği haberler" olarak gösterilir, benzerlerini seçmez.

📸 <b>Instagram</b> — yayınlanan her haber birkaç dakika içinde carousel ve hikâye olarak Instagram'da paylaşılır. Sıradaki bir haberi mesajındaki <b>Instagram'a gönderme</b> düğmesiyle durdurabilirsin. Tümünü durdurmak için <code>/instagram kapat</code>.

📊 <b>Haftalık rapor</b> — her pazartesi sabahı son haftanın okur sayısı, en çok okunanlar, okurların nereden geldiği ve yayın özeti gelir. İstediğin an /rapor.

Komutlar: /manset /secki /durum /bekleyen /mod /topla /duraklat /devam /kaynaklar /instagram /rapor"""


OG_VERSION = 3          # paylaşım görselinin tasarım sürümü (değişince son 7 günün görselleri yenilenir)

# bakım listesiyle (maintenance.fix_posts) düzeltilebilen alanlar
FIXABLE = {"title", "short_title", "seo_title", "summary", "meta_description", "category", "carousel_points"}


# Türk teknoloji basınının ana siteleri: en az ikisinin verdiği konu Türk okurun gündemindedir
TR_PRESS = {"Webtekno", "ShiftDelete.Net", "LOG", "DonanımHaber", "Webrazzi", "Chip Online", "Technopat",
            "Donanım Arşivi", "Teknoseyir", "Egirisim", "Swipeline"}


def photos_by_quality(got: list[dict], used=None) -> list[dict]:
    """Fotoğraf editörünün sırasını koruyarak kaliteye göre diz: önce büyük ve net gerçek fotoğraflar (kapak bunlardan
    olur), sonra küçük ama net olanlar, sonra bulanıklar, en son ekran görüntüleri. Belirgin biçimde bulanık görseller
    (videodan alınmış kare, büyütülmüş küçük görsel) başka seçenek varsa hiç kullanılmaz.
    used(g): bu fotoğraf yakın günlerde başka bir haberin kapağı oldu mu? Olduysa, uygun başka fotoğraf varken kapak olmaz."""
    rank = lambda g: photos.hero_rank({**g, "w": g["image"].width if g.get("image") is not None else g.get("w")})  # noqa: E731
    clear = [g for g in got if g.get("graphic") or g.get("sharp") is None or g["sharp"] >= photos.SHARP_BAD]
    if clear:
        got = clear
    if used is None:
        return sorted(got, key=rank)
    seen = [bool(used(g)) for g in got]
    order = sorted(range(len(got)), key=lambda i: (rank(got[i]) >= 2, seen[i], rank(got[i])))
    return [got[i] for i in order]


def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


def md_to_tg(md: str) -> str:
    """Basit Markdown → Telegram HTML."""
    s = esc(md)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"<i>\1</i>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2">\1</a>', s)
    return s


class App:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.store = Store(cfg)
        self.state = self.store.state
        self.stats = self.store.stats
        self.force_collect = cfg.force_collect
        self.brand = cfg.site.get("name", "Smarity")

        if cfg.mock:
            self.llm = MockLLM(usage_cb=self._usage)
        else:
            self.llm = make_llm(cfg, usage_cb=self._usage)

        if cfg.mock:
            self.tg = MockTelegram(cfg.data_dir / "_mock")
        elif cfg.telegram_token:
            self.tg = Telegram(cfg.telegram_token)
        else:
            self.tg = None
        self.chat_id = cfg.telegram_chat_id or ("1" if cfg.mock else "")
        self._vis = None
        self._ig = None
        self._cb_mid = None

    @property
    def vis(self):
        if self._vis is None:
            from .visuals import Visuals
            self._vis = Visuals(self.cfg)
        return self._vis

    # ── yardımcılar ─────────────────────────────────────────
    def today(self) -> str:
        return local(now_utc(), self.cfg.tz).strftime("%Y-%m-%d")

    def _usage(self, model: str, tin: int, tout: int) -> None:
        d = self.state.setdefault("day_counts", {}).setdefault(self.today(), {})
        d["tok_in"] = d.get("tok_in", 0) + tin
        d["tok_out"] = d.get("tok_out", 0) + tout
        d["cost_usd"] = round(d.get("cost_usd", 0.0) + estimate_cost(model, tin, tout), 4)

    def quiet(self) -> bool:
        a, b = (self.cfg.get("schedule", "quiet_hours", [0, 8]) or [0, 0])[:2]
        h = local(now_utc(), self.cfg.tz).hour
        return (a <= h < b) if a <= b else (h >= a or h < b)

    def draft_budget(self) -> int:
        """Şu an yazılabilecek taslak sayısı. Günlük sınır güne yayılır: sabah hepsi birden tükenmez,
        akşam da haber gelmeye devam eder."""
        ed = lambda k, d: self.cfg.get("editorial", k, d)  # noqa: E731
        cap = int(ed("max_drafts_per_day", 0) or 0)
        used = self.store.count(self.today(), "drafts")
        if cap <= 0:  # günlük sınır yok: seçim yalnızca önem eşiğine göre yapılır
            return 10 ** 6
        a, b = (ed("active_hours", [7, 24]) or [0, 24])[:2]
        now_l = local(now_utc(), self.cfg.tz)
        h = now_l.hour + now_l.minute / 60
        frac = min(1.0, max(0.0, (h - a) / max(1, b - a)))
        allowed = int(cap * frac + 0.999) + int(ed("burst", 3))
        return max(0, min(cap - used, allowed - used))

    def big_extra_left(self) -> int:
        """Günlük sınır (ya da günün o saatine düşen pay) dolduğunda bile yayımlanabilecek büyük haber sayısı."""
        n = int(self.cfg.get("editorial", "big_news_extra", 0) or 0)
        if n <= 0 or int(self.cfg.get("editorial", "max_drafts_per_day", 0) or 0) <= 0:
            return 0
        b = self.state.get("big_extra") or {}
        return max(0, n - (int(b.get("n", 0)) if b.get("date") == self.today() else 0))

    def _use_big_extra(self) -> None:
        b = self.state.get("big_extra") or {}
        n = int(b.get("n", 0)) if b.get("date") == self.today() else 0
        self.state["big_extra"] = {"date": self.today(), "n": n + 1}

    @staticmethod
    def is_big_news(x: dict) -> bool:
        """Sınırı beklemeyen haber: günün öne çıkan haberi (9+) ya da herkesin bildiği bir markanın yeni ürünü/hamlesi (8+)."""
        mr = int(x.get("must_read") or 0)
        return mr >= 9 or (mr >= 8 and bool(x.get("big_brand")))

    def notify(self, text: str, silent: bool | None = None, keyboard=None) -> None:
        if not (self.tg and self.chat_id):
            log.info("[bildirim] %s", re.sub(r"<[^>]+>", "", text)[:200])
            return
        try:
            self.tg.send_message(self.chat_id, text, keyboard=keyboard,
                                 silent=self.quiet() if silent is None else silent)
        except TelegramError as e:
            log.warning("Telegram bildirimi gönderilemedi: %s", e)

    @staticmethod
    def _transient(e: Exception) -> bool:
        """Google tarafındaki geçici yoğunluk/sınır: kullanıcıyı rahatsız etmeye gerek yok, sonraki turda tekrar denenir."""
        return bool(re.search(r"HTTP (429|5\d\d)|meşgul|Tekrar denemeler|Bağlantı hatası|high demand|UNAVAILABLE", str(e)))

    def notify_error(self, text: str) -> None:
        """Aynı tür hata için en fazla 6 saatte bir uyar."""
        if hours_since(self.state.get("last_error_notice")) < 6:
            log.error(text)
            return
        self.state["last_error_notice"] = iso(now_utc())
        self.notify("⚠️ <b>Sorun</b>\n" + esc(text), silent=False)

    # ── 1) TOPLAMA ──────────────────────────────────────────
    def collect(self) -> None:
        if not self.llm:
            log.warning("GEMINI_API_KEY tanımlı değil; haber toplama atlandı.")
            return
        cfg, st = self.cfg, self.store
        ed = lambda k, d: cfg.get("editorial", k, d)  # noqa: E731
        today = self.today()
        remaining = self.draft_budget()
        big_only = False
        if remaining <= 0:
            extra = self.big_extra_left()
            if extra <= 0:
                # Haberler "görüldü" sayılmaz; sıra gelince (en geç ertesi sabah) değerlendirilir.
                self.state["last_collect"] = iso(now_utc())
                log.info("Taslak sırası dolu (bugün %d taslak); yeni haberler sonraki turda değerlendirilecek.",
                         st.count(today, "drafts"))
                return
            # sınır dolu ama büyük haber kaçmasın: tarama sürer, yalnızca büyük haberler yazılır, diğerleri sırada bekler
            big_only, remaining = True, extra
        items = fetch_all(cfg, st)
        seeded = set(self.state.get("seeded_sources", []))
        max_age = ed("max_item_age_hours", 36)
        fresh, keys = [], set()
        for it in items:
            if it["key"] in st.seen or it["key"] in keys:
                continue
            keys.add(it["key"])
            if it["source"] not in seeded and (it["html_source"] or not it["published"]
                                               or hours_since(it["published"]) > 6):
                st.seen[it["key"]] = iso(now_utc())   # yeni eklenen kaynağın ilk taraması: eski haberleri yığma
                continue
            if it["published"] and hours_since(it["published"]) > max_age:
                st.seen[it["key"]] = iso(now_utc())
                continue
            fresh.append(it)
        self.state["seeded_sources"] = sorted(seeded | {it["source"] for it in items})
        self.state["last_collect"] = iso(now_utc())
        # Bir turda en fazla N öğe ayıklanır; kalanlar "görülmedi" sayılır ve sonraki turda sıraya girer (kaybolmaz)
        batch = int(ed("triage_batch", 100) or 100)
        fresh.sort(key=lambda x: (KIND_ORDER.get(x["kind"], 3), hours_since(x["published"]) if x["published"] else 0))
        later = len(fresh) - batch
        fresh = fresh[:batch]
        for it in fresh:
            st.seen[it["key"]] = iso(now_utc())
        log.info("Yeni öğe: %d (toplam okunan %d%s)", len(fresh), len(items),
                 f", {later} tanesi sonraki tura kaldı" if later > 0 else "")
        queue = self._queue(max_age)
        if not fresh and not queue:
            return

        min_imp = ed("min_importance", 6)
        new_stories, merged, skipped = [], 0, 0
        if fresh:
            by_tid = {}
            for i, it in enumerate(fresh, 1):
                it["tid"] = f"i{i}"
                by_tid[it["tid"]] = it

            pub, older = [], []
            for p in st.posts():
                h = hours_since(p.get("published_at"))
                if h > 24 * 7:
                    break
                (pub if h <= 72 else older).append(p)
            # 3-7 gün önce yayınlanmış ve yeni öğelerle aynı ürünü / şirketi anan haberler de gösterilir:
            # aynı haber günler sonra başka bir siteden yeniden geldiğinde tekrar yazılmasın (ör. iki ayrı Kia Seltos haberi)
            words = title_words(" ".join(it["title"] for it in fresh))
            older = [p for p in older if len(title_words(p["title"]) & words) >= 2][:30]
            recent = [{"sid": f"q:{i}", "status": "queued", "title": q["story"].get("topic", "")}
                      for i, q in enumerate(queue)]
            for d in st.drafts():
                recent.append({"sid": "s:" + d["id"], "status": d.get("status", "pending"), "title": d["title"]})
            for p in pub[:100] + older:
                recent.append({"sid": "s:" + p["id"], "status": "published", "title": p["title"]})
            for a in st.recent_archive(72):   # reddedilen / süresi dolan / şüpheli diye düşen haberler tekrar önerilmesin
                if a.get("status") in ("rejected", "expired", "removed", "dropped"):
                    recent.append({"sid": "s:" + a["id"], "status": a["status"], "title": a.get("title", "")})

            try:
                tri = self.llm.json(cfg.get("ai", "triage_model", "claude-haiku-4-5-20251001"),
                                    triage_system(self.brand), triage_user(fresh, recent[:260], today),
                                    TRIAGE_SCHEMA, max_tokens=12000)
            except LLMError as e:
                if self._transient(e):
                    log.warning("Yapay zeka şu an yoğun (ayıklama), sonraki turda tekrar denenecek: %s", str(e)[:160])
                else:
                    self.notify_error(f"Yapay zeka (ayıklama) hatası: {e}")
                for it in fresh:  # bir sonraki turda tekrar denensin
                    st.seen.pop(it["key"], None)
                tri = {"stories": []}

            posted = {p["id"] for p in st.posts() if hours_since(p.get("published_at")) <= 72}
            for s in tri.get("stories", []):
                its = [by_tid[t] for t in s.get("item_ids", []) if t in by_tid]
                if not its:
                    continue
                s["entities"] = [clip(str(e).strip(), 40) for e in (s.get("entities") or []) if str(e).strip()][:3]
                dup = (s.get("duplicate_of") or "").strip()
                if dup.startswith("q:") and dup[2:].isdigit() and int(dup[2:]) < len(queue):
                    q = queue[int(dup[2:])]  # sıradaki habere yeni kaynak ekle
                    urls = {it["url"] for it in q["items"]}
                    q["items"] += [it for it in its if it["url"] not in urls]
                    merged += 1
                    continue
                if dup:
                    did = dup.removeprefix("s:")
                    if self._merge_sources(did, its):
                        merged += 1
                        continue
                    if did in posted:
                        self._note_coverage(did, its)   # aynı haberi veren başka siteler: büyüklük + fotoğraf adayı
                    # yayındaki bir haberin devamı: önemliyse yönetmen "güncelle" ya da "geç" der
                    if did in posted and int(s.get("importance", 0)) >= min_imp and s.get("on_topic", True):
                        new_stories.append({"story": s, "items": its, "at": iso(now_utc())})
                    else:
                        merged += 1
                    continue
                if not (s.get("on_topic") or s.get("ai_related")) or int(s.get("importance", 0)) < min_imp:
                    skipped += 1
                    continue
                new_stories.append({"story": s, "items": its, "at": iso(now_utc())})

        # Yayın yönetmeni: adaylar arasından günün seçkisi (yeni haber / mevcut haberi güncelle / geç / beklet)
        queue = sorted(queue + new_stories, key=lambda q: (-int(q["story"].get("importance", 0)), q["at"]))[:24]
        slots = min(int(ed("max_drafts_per_run", 2)), remaining)
        if fresh:
            log.info("Ayıklama: %d aday, %d elendi, %d mevcut habere eklendi", len(new_stories), skipped, merged)
        if not new_stories and all(hours_since(q.get("held_at")) < 0.75 for q in queue):
            self.state["queue"] = queue[:30]   # yeni aday yok, bekleyenlere az önce bakıldı
            return
        decisions = self._edit(queue, slots) if queue else {}
        todo, updates, keep = [], [], []
        for i, q in enumerate(queue):
            x = decisions.get(i) or {"action": "hold", "target": "", "must_read": 0, "reason": ""}
            q["story"]["must_read"] = int(x.get("must_read") or 0)
            q["story"]["big_brand"] = bool(x.get("big_brand"))
            q["story"]["preview"] = bool(x.get("preview"))
            q["story"]["replaces"] = x.get("replaces") or ""
            q["story"]["editor_reason"] = x.get("reason", "")
            act = x["action"]
            if big_only and act == "publish" and not self.is_big_news(x):
                # günlük sınır dolu: büyük haber değil, sıra açılınca yazılır (bekleme sayısı artmaz)
                x["action"], x["reason"] = "hold", clip("günlük sınır dolu, sıra bekliyor" +
                                                        (f": {x['reason']}" if x.get("reason") else ""), 120)
                q["held_at"] = iso(now_utc())
                keep.append(q)
                self._edit_log(q, "hold", x)
                continue
            if act == "publish":
                todo.append(q)
            elif act == "update":
                updates.append((q, x["target"]))
            elif act == "merge":
                self._merge_sources(x["target"], q["items"])
            elif act == "hold":
                # ikinci kaynağı beklenen haber tur sınırına takılmaz; sıradaki süre sınırı (_queue) yine geçerli
                if not str(x.get("reason", "")).startswith("tek kaynak"):
                    q["holds"] = int(q.get("holds", 0)) + 1
                q["held_at"] = iso(now_utc())
                if q.get("holds", 0) <= 8:
                    keep.append(q)
            self._edit_log(q, act, x)
        todo.sort(key=lambda q: -q["story"]["must_read"])
        self.state["queue"] = keep[:30]
        log.info("Yönetmen: %d yeni haber, %d güncelleme, %d bekliyor, %d geçildi", len(todo), len(updates), len(keep),
                 len(queue) - len(todo) - len(updates) - len(keep))
        for n, q in enumerate(todo):
            if n:
                self.process_updates()  # yazım sürerken basılan düğmeler beklemesin
            try:
                self.create_draft(q["story"], q["items"])
                if big_only:
                    self._use_big_extra()
                    log.info("Günlük sınır dolu, büyük haber yine de yazıldı: %s", clip(q["story"].get("topic", ""), 80))
            except LLMError as e:
                if self._transient(e):
                    log.warning("Yapay zeka şu an yoğun (yazım), kalan %d haber sonraki turda yazılacak: %s",
                                len(todo) - n, str(e)[:160])
                else:
                    self.notify_error(f"Yapay zeka (yazım) hatası: {e}")
                self.state["queue"] = (todo[n:] + self.state["queue"])[:30]  # yazılamayanlar sırada kalsın
                break
            except Exception as e:  # noqa: BLE001
                log.exception("Taslak oluşturulamadı: %s", e)
        for q, target in updates[:2]:
            post = st.load_post(target)
            if not post:
                continue
            self.process_updates()
            try:
                self.create_update(post, q["story"], q["items"])
            except LLMError as e:
                log.warning("Güncelleme yazılamadı (%s): %s", target, str(e)[:160])
            except Exception as e:  # noqa: BLE001
                log.exception("Güncelleme oluşturulamadı: %s", e)

    # ── yayın yönetmeni ─────────────────────────────────────
    def _covered(self, hours: float = 48) -> list[dict]:
        """Yönetmenin gördüğü 'elimizdekiler': yayındakiler, onay bekleyenler, reddedilen / süresi dolanlar."""
        out = []

        def add(d: dict, status: str, at: str | None) -> None:
            h = hours_since(at)
            if h <= hours:
                out.append({"id": d["id"], "status": status, "age": f"{h:.0f} sa", "hours": h,
                            "category": d.get("category", ""), "entities": list(d.get("entities") or (d.get("tags") or [])[:2]),
                            "title": d.get("title", ""), "topic": d.get("topic", ""), "keys": entity_keys(d), "updated": bool(d.get("refreshed_at"))})
        for p in self.store.posts():
            if hours_since(p.get("published_at")) > hours:
                break
            add(p, "published", p.get("refreshed_at") or p.get("published_at"))
        for d in self.store.drafts():
            if d.get("status") in ("pending", "rejected"):
                add(d, d["status"], d.get("created_at"))
        for a in self.store.recent_archive(hours):
            if a.get("status") in ("rejected", "expired", "removed", "dropped"):
                add(a, a["status"], a.get("created_at") or a.get("closed_at"))
        out.sort(key=lambda c: c["hours"])
        return out

    def _edit(self, queue: list[dict], slots: int) -> dict[int, dict]:
        """Her aday için yönetmen kararı: {sıra: {"action", "target", "must_read", "reason"}}."""
        cfg = self.cfg
        ed = lambda k, d: cfg.get("editorial", k, d)  # noqa: E731
        min_score = int(ed("min_must_read", 8))
        covered = self._covered(48)
        cand_keys = set().union(*(entity_keys(q["story"]) for q in queue)) if queue else set()
        have = {c["id"] for c in covered}
        older = [c for c in self._covered(24 * 7) if c["status"] == "published" and c["id"] not in have
                 and c["keys"] & cand_keys][:30]
        cands = []
        for i, q in enumerate(queue):
            s = q["story"]
            cands.append({"cid": f"c{i + 1}", "category": s.get("category", ""), "importance": s.get("importance", 0),
                          "entities": s.get("entities") or [], "topic": s.get("topic", ""),
                          "dup": (s.get("duplicate_of") or "").removeprefix("s:"),
                          "headlines": [f"{it['credit']}: {it['title']}" for it in q["items"]]})
        now_l = local(now_utc(), cfg.tz)
        raw = None
        try:
            out = self.llm.json(cfg.get("ai", "editor_model", None) or cfg.get("ai", "writer_model", "gemini-flash-latest"),
                                edit_system(self.brand, min_score, self._confirmed_only),
                                edit_user(now_l.strftime("%Y-%m-%d %H:%M"), slots, covered[:90] + older, cands,
                                          self._owner_rejected()),
                                EDIT_SCHEMA, max_tokens=6000)
            raw = {str(x.get("cid")): x for x in (out.get("decisions") or []) if isinstance(x, dict)}
        except LLMError as e:
            log.warning("Yayın yönetmeni yanıt vermedi, masanın puanı kullanılacak: %s", str(e)[:160])
        decisions = {}
        for i, q in enumerate(queue):
            imp = int(q["story"].get("importance", 0))
            if raw is None:   # yedek: masanın puanı, yönetmen eşiğiyle
                x = {"action": "publish" if imp >= max(8, min_score) else "hold", "target": "", "must_read": imp,
                     "reason": "masa puanı"}
            else:
                x = dict(raw.get(f"c{i + 1}") or {"action": "hold", "target": "", "must_read": 0, "reason": ""})
            try:
                x["must_read"] = max(0, min(10, int(x.get("must_read") or 0)))
            except (TypeError, ValueError):
                x["must_read"] = 0
            x["target"] = (x.get("target") or "").strip().removeprefix("s:")
            x["reason"] = clip(str(x.get("reason") or ""), 120)
            x["big_brand"] = x.get("big_brand") is True
            x["preview"] = x.get("preview") is True
            if x.get("action") not in ("publish", "update", "skip", "hold"):
                x["action"] = "hold"
            decisions[i] = x
        decisions = self._guard(queue, decisions, slots, min_score, covered + older)
        return self._same_event(queue, decisions, covered)

    def _same_event(self, queue: list[dict], decisions: dict[int, dict], covered: list[dict]) -> dict[int, dict]:
        """Kopya haber emniyeti: yönetmenin "yeni haber" dediği aday, aynı şirketin son 48 saatte yayınlanan bir haberiyle
        aynı olaysa yeni haber açılmaz (ör. 14 Aralık: "ChatGPT Skydive duyuruldu" yayındayken Bloomberg'in aynı haberi
        "ChatGPT ile bilgisayar sesle yönetilecek" diye ikinci kez yayınlandı ve manşette asıl haberin yerini aldı).
        Aynı olaysa aday geçilir, veren site haberin kapsamına eklenir (haber büyür); onay bekleyen taslaksa kaynak olarak
        eklenir. Aday, yayındaki bir ön izlemenin (canlı yayın / davet / tarih / sızıntı) asıl olayıysa ön izlemenin yerini alır.
        Yapay zeka yanıt vermezse kararlar olduğu gibi kalır."""
        if not self.cfg.get("editorial", "same_event_check", True):
            return decisions
        recent = [c for c in covered if c["status"] in ("published", "pending") and c["hours"] <= 48]
        cands, rel = [], {}
        for i, x in decisions.items():
            if x.get("action") != "publish":
                continue
            s = queue[i]["story"]
            keys = entity_keys(s)
            near = [c for c in recent if c["keys"] & keys][:8]
            if not near:
                continue
            cid = f"c{i + 1}"
            rel[cid] = (i, {c["id"]: c for c in near})
            cands.append({"cid": cid, "topic": s.get("topic", ""),
                          "headlines": [f"{it.get('credit')}: {it.get('title')}" for it in queue[i]["items"]],
                          "recent": [{"id": c["id"], "age": c["age"], "title": c["title"], "topic": c.get("topic", "")}
                                     for c in near]})
        if not cands:
            return decisions
        try:
            out = self.llm.json(self.cfg.get("ai", "editor_model", None) or self.cfg.get("ai", "writer_model", "gemini-flash-latest"),
                                same_event_system(), same_event_user(cands), SAME_EVENT_SCHEMA, max_tokens=2000)
        except LLMError as e:
            log.warning("Aynı olay kontrolü yapılamadı, yönetmenin kararı geçerli: %s", str(e)[:160])
            return decisions
        for r in out.get("checks") or []:
            if not isinstance(r, dict) or str(r.get("cid")) not in rel:
                continue
            i, near = rel[str(r["cid"])]
            x, q = decisions[i], queue[i]
            same = str(r.get("same_as") or "").strip().removeprefix("s:")
            full = str(r.get("fulfils") or "").strip().removeprefix("s:")
            why = clip(str(r.get("reason") or ""), 90)
            if full and full in near and full != same and near[full]["status"] == "published" \
                    and not x.get("preview") and not x.get("replaces") and self._is_preview(full):
                x["replaces"] = full
                x["reason"] = clip(f"asıl olay, ön izleme haberinin yerini alır: {why or x.get('reason', '')}", 120)
                continue
            if not same or same not in near:
                continue
            if near[same]["status"] == "pending":
                x["action"], x["target"] = "merge", same
            else:
                x["action"], x["target"] = "skip", same
                self._note_coverage(same, q["items"])   # aynı haberi veren site: haberin büyüklüğüne sayılır
            x["reason"] = clip(f"aynı olay zaten yayında: {why}", 120)
            log.info("Kopya haber engellendi: %s → %s", clip(q["story"].get("topic", ""), 70), same)
        return decisions

    @property
    def _confirmed_only(self) -> bool:
        """Yalnızca doğrulanmış haber: yönetmen söylenti / sızıntı / doğrulanmamış iddiaları baştan eler."""
        return bool(self.cfg.get("editorial", "confirmed_only", False))

    def _drop(self, d: dict, reason: str) -> None:
        """Tam otonomda şüpheli / istenmeyen taslak: yayınlanmaz, sana da sorulmaz (günün özetinde sayısı yazar)."""
        d["policy_reason"] = reason
        log.info("Taslak %s yayınlanmadı (%s): %s", d.get("id"), reason, d.get("title"))
        self.store.bump(self.today(), "dropped")
        if (d.get("telegram") or {}).get("message_id"):
            self._update_preview(d, "dropped")      # daha önce sorulmuş bir taslaksa mesajı kapanır
        self.store.archive_draft(d, "dropped")

    def _owner_rejected(self) -> list[dict]:
        """Son haftalarda reddettiğin ya da yayından kaldırdığın haberler: yönetmen zevkini bunlardan öğrenir."""
        ed = lambda k, d: self.cfg.get("editorial", k, d)  # noqa: E731
        days, n = float(ed("taste_days", 21) or 0), int(ed("taste_examples", 40) or 0)
        if not days or not n:
            return []
        out, seen = [], set()
        for a in self.store.recent_archive(days * 24):          # en yeniden eskiye
            t = (a.get("title") or "").strip()
            if a.get("status") in ("rejected", "removed") and t and t.lower() not in seen:
                seen.add(t.lower())
                out.append({"category": a.get("category", ""), "title": clip(t, 110)})
            if len(out) >= n:
                break
        return out

    @staticmethod
    def _same_update_subject(old: dict, new: dict) -> bool:
        """A model's duplicate vote is not evidence by itself."""
        if old.get("category") and new.get("category") and old["category"] != new["category"]:
            return False
        shared = entity_keys(old) & entity_keys(new)
        if not shared:
            return False

        def terms(value: str) -> set[str]:
            return set(re.findall(r"[a-z0-9]+", slugify(value, max_len=500)))

        focus = " ".join(str(new.get(k) or "") for k in ("title", "topic"))
        # Prefer the actual product/event named in the old story over a shared company.
        specific = [terms(e) for e in (old.get("entities") or []) if isinstance(e, str) and len(terms(e)) > 1]
        if specific:
            candidate = terms(focus)
            return any(t <= candidate for t in specific)
        # Legacy entries with only a company need a second shared proper name/model token.
        old_text = " ".join(str(old.get(k) or "") for k in ("title", "topic"))
        generic = {"ai", "yapay", "zeka", "haber", "turkiye", "avrupa", "abd", "google", "yeni", "launch", "duyuru", "ces"}
        def distinctive(txt: str) -> set[str]:
            ws = {part for w in title_words(txt) for part in terms(w)}
            return ws - generic - {part for k in shared for part in terms(k)}
        return bool(distinctive(old_text) & distinctive(focus))

    def _guard(self, queue: list[dict], decisions: dict[int, dict], slots: int, min_score: int,
               covered: list[dict]) -> dict[int, dict]:
        """Yönetmen kararlarına kurallı emniyet: eşik, tur başına yer, aynı habere tek güncelleme, (isteğe bağlı) şirket
        sınırı. Günlük adet sınırı yoktur: eşiği geçen her haber gelir, geçemeyen gelmez."""
        cap = int(self.cfg.get("editorial", "max_per_company_per_day", 0) or 0)   # 0 = sınır yok
        min_out = int(self.cfg.get("editorial", "min_outlets", 0) or 0)            # tek kaynaklı haber bekler
        solo_min = int(self.cfg.get("editorial", "single_source_min", 0) or 0)    # tek yayının verdiği yabancı haber eşiği
        tr_boost = bool(self.cfg.get("editorial", "tr_press_boost", False))
        day_keys: dict[str, int] = {}
        for c in covered:
            if c["status"] in ("published", "pending") and c["hours"] <= 24:
                for k in c["keys"]:
                    day_keys[k] = day_keys.get(k, 0) + 1
        published = {c["id"] for c in covered if c["status"] == "published"}
        published |= {p["id"] for p in self.store.posts()[:300] if hours_since(p.get("published_at")) <= 24 * 7}
        pending = {c["id"] for c in covered if c["status"] == "pending"}
        references = {c["id"]: c for c in covered if c["status"] in ("published", "pending")}

        def matches(target: str, story: dict) -> bool:
            old = references.get(target) or self.store.load_post(target)
            return bool(old and self._same_update_subject(old, story))
        refreshed = {c["id"] for c in covered if c["status"] == "published" and c.get("updated") and c["hours"] < 6}
        used, round_targets, retiring = 0, set(), set()
        for i in sorted(decisions, key=lambda i: -decisions[i]["must_read"]):
            x, s = decisions[i], queue[i]["story"]
            keys = entity_keys(s)
            mr = x["must_read"]
            # asıl olay (tanıtım, çıkış, imza…) ön izleme haberinin (tarih, davet, sızıntı) güncellemesi ya da tekrarı
            # sayılmaz: yeni haber olarak yayınlanır; ön izleme haberi kalkar, adresi yeni habere yönlenir
            if not x.get("preview") and mr >= min_score and x["action"] in ("update", "skip", "publish"):
                dup = (s.get("duplicate_of") or "").removeprefix("s:")
                tgt = x["target"] if x["action"] in ("update", "skip") and x.get("target") else dup
                if tgt and tgt in published and tgt not in retiring and matches(tgt, s) and self._is_preview(tgt):
                    x["action"], x["target"], x["replaces"] = "publish", "", tgt
                    x["reason"] = clip("asıl gelişme, ön izleme haberinin yerini alır" +
                                       (f": {x['reason']}" if x.get("reason") else ""), 120)
                    retiring.add(tgt)
            its = queue[i].get("items") or []
            outlets = {it.get("credit") for it in its if it.get("credit")}
            # Türk teknoloji basınının en az iki büyük sitesi vermişse konu okurun gündeminde: eşiğin bir altı da yayınlanır
            if (tr_boost and x["action"] in ("skip", "publish") and not x.get("target") and mr == min_score - 1
                    and not (s.get("duplicate_of") or "") and len(outlets & TR_PRESS) >= 2):
                mr = x["must_read"] = min_score
                s["importance"] = max(int(s.get("importance") or 0), min_score)
                x["action"], x["reason"] = "publish", clip("Türk teknoloji basınında geniş yer aldı" +
                                                           (f"; {x['reason']}" if x.get("reason") else ""), 120)
            if x["action"] == "update":
                if x["target"] in pending and matches(x["target"], s):
                    x["action"] = "merge"
                    continue
                if x["target"] not in published or not matches(x["target"], s):
                    dup = (s.get("duplicate_of") or "").removeprefix("s:")
                    x["action"], x["target"] = ("update", dup) if dup in published and matches(dup, s) else ("publish", "")
                if x["action"] == "update":
                    if mr < max(7, min_score - 1):
                        x["action"], x["reason"] = "skip", x["reason"] or "yeni gelişme yeterince önemli değil"
                    elif x["target"] in round_targets or (x["target"] in refreshed and mr < 9):
                        x["action"], x["reason"] = "skip", "haber az önce güncellendi"
                    else:
                        round_targets.add(x["target"])
                    continue
            if x["action"] != "publish":
                continue
            dup = (s.get("duplicate_of") or "").removeprefix("s:")
            # masa "aynı haber" dedi: yeni haber değil, olsa olsa güncelleme. Yönetmen 9+ ile "yeni haber" dediyse
            # (ör. ön izlemesi yayınlanmış bir etkinlikte ürünlerin resmen tanıtılması) yönetmenin kararı geçerli
            if dup in published and mr < 9 and not x.get("replaces") and matches(dup, s):
                ok = mr >= min_score and dup not in round_targets and (dup not in refreshed or mr >= 9)
                x["action"], x["target"] = ("update", dup) if ok else ("skip", dup)
                if ok:
                    round_targets.add(dup)
                continue
            official = any(it.get("kind") == "official" for it in its)
            if mr < min_score:
                x["action"], x["reason"] = "skip", f"önem {mr}/10, eşik {min_score}"
            elif min_out and len(outlets) < min_out and not official and mr < 9:
                # Google tek kaynaktan yeniden yazılmış haberi değersiz sayıyor: ikinci bir yayın da verene kadar bekle
                x["action"], x["reason"] = "hold", "tek kaynak, ikinci bir yayın bekleniyor"
            elif (solo_min and len(outlets) < 2 and mr < solo_min and not official and not x.get("replaces")
                  and not about_turkiye({"title": s.get("topic"), "tags": s.get("entities"),
                                         "summary": " ".join(it.get("title") or "" for it in its)})):
                # orta önemdeki yabancı haberi tek site yazmışsa bekler: ikinci bir yayın da verince (çoğu birkaç saatte
                # verir) daha dolu bir haber olarak çıkar; kimse vermezse yayımlanmaz
                x["action"], x["reason"] = "hold", "tek kaynak, ikinci bir yayın bekleniyor"
            elif cap and mr < 9 and any(day_keys.get(k, 0) >= cap for k in keys):
                x["action"], x["reason"] = "skip", "aynı şirketten son 24 saatte haber var"
            elif used >= slots:
                x["action"] = "hold"
            else:
                used += 1
        return decisions

    def _edit_log(self, q: dict, action: str, x: dict) -> None:
        """Yönetmenin son kararları (/secki komutu ve günlük özet için)."""
        lg = self.state.setdefault("edit_log", [])
        lg.append({"t": iso(now_utc()), "topic": clip(q["story"].get("topic", ""), 90), "action": action,
                   "score": x.get("must_read", 0), "reason": x.get("reason", ""), "target": x.get("target", "")})
        del lg[:-200]

    def _queue(self, max_age: float) -> list[dict]:
        """Seçilmiş ama henüz yazılmamış haberler (eskiyenler düşer)."""
        out = []
        for q in self.state.get("queue") or []:
            pubs = [it.get("published") for it in q.get("items", []) if it.get("published")]
            newest = max(pubs) if pubs else q.get("at")
            if hours_since(newest) <= max_age and hours_since(q.get("at")) <= max_age:
                out.append(q)
        return out

    def _merge_sources(self, did: str, its: list[dict]) -> bool:
        d = self.store.load_draft(did)
        if not d or d.get("status") != "pending":
            return False
        urls = {s["url"] for s in d["sources"]}
        added = False
        for it in its:
            if it["url"] not in urls:
                d["sources"].append(self._source_entry(it))
                if it["source"] not in d["source_keys"]:
                    d["source_keys"].append(it["source"])
                added = True
        if added:
            self.store.save_draft(d)
        return added

    def _note_coverage(self, pid: str, its: list[dict]) -> bool:
        """Yayındaki bir haberi sonradan veren siteleri kaydet (metne kaynak olarak eklenmez): manşet sıralamasında
        haberin büyüklüğünü, fotoğrafsız haberde de fotoğraf adayını verir. Site yeniden üretimini tetiklemez."""
        post = self.store.load_post(pid)
        if not post:
            return False
        cov = post.setdefault("coverage", [])
        known = {s.get("url") for s in (post.get("sources") or []) + cov}
        added = 0
        for it in its:
            if not it.get("url") or it["url"] in known:
                continue
            known.add(it["url"])
            cov.append({"name": it.get("credit"), "url": it["url"], "title": clip(it.get("title") or "", 140),
                        "kind": it.get("kind"), "image": it.get("image"), "at": iso(now_utc())})
            added += 1
        if added:
            del cov[:-20]
            write_json(self.store.post_path(pid), post)
        return bool(added)

    @staticmethod
    def _source_entry(it: dict) -> dict:
        return {"name": it["credit"], "url": it["url"], "title": it["title"], "kind": it["kind"],
                "via": it.get("via"), "via_url": it.get("via_url"), "published": it.get("published"),
                "image": it.get("image")}

    # ── 2) YAZIM ────────────────────────────────────────────
    @property
    def fixer(self) -> Fixer:
        """Türkçe metin düzeltici; sözlüğünü yayındaki haberlerin metinlerinden öğrenir (tur başına bir kez)."""
        if getattr(self, "_fixer", None) is None:
            self._fixer = Fixer([f"{p.get('summary', '')}\n{p.get('body', '')}" for p in self.store.posts()])
        return self._fixer

    @staticmethod
    def _appeal(v) -> int | None:
        try:
            return max(1, min(10, int(v)))
        except (TypeError, ValueError):
            return None

    def fix_texts(self) -> None:
        """Yayındaki haberlerde Türkçe karakteri düşmüş sözcükleri ve marka yazımlarını düzelt."""
        for p in self.store.posts():
            changed = self.fixer.post(p)
            if changed:
                p["updated_at"] = p.get("updated_at") or p.get("published_at")
                self.store.save_post(p)
                self.queue_indexnow(self.cfg.post_url(p))
                log.info("Metin düzeltildi: %s (%s)", p["id"], ", ".join(changed))

    def backfill_appeal(self, batch: int = 25) -> None:
        """İlgi puanı olmayan eski haberleri toplu puanla (ana sayfa seçkisi için)."""
        if not self.llm:
            return
        todo = [p for p in self.store.posts() if p.get("appeal") is None and not p.get("appeal_skip")][:batch]
        if not todo:
            return
        try:
            out = self.llm.json(self.cfg.get("ai", "triage_model", "gemini-flash-lite-latest"),
                                appeal_system(self.brand), appeal_user(todo), APPEAL_SCHEMA, max_tokens=3000)
        except LLMError as e:
            log.warning("İlgi puanları alınamadı: %s", e)
            return
        got = {str(x.get("id")): self._appeal(x.get("appeal")) for x in (out.get("scores") or []) if isinstance(x, dict)}
        for p in todo:
            if got.get(p["id"]):
                p["appeal"] = got[p["id"]]
            else:
                p["appeal_tries"] = int(p.get("appeal_tries", 0)) + 1
                if p["appeal_tries"] >= 3:
                    p["appeal_skip"] = True
            self.store.save_post(p)
        log.info("İlgi puanı verildi: %d haber", sum(1 for p in todo if p.get("appeal")))

    def backfill_cover_lines(self, batch: int = 25) -> None:
        """Kapak başlığı olmayan haberlere toplu kapak başlığı yaz (kapaklar ardından bu başlıkla yenilenir)."""
        if not self.llm:
            return
        todo = [p for p in self.store.posts()
                if p.get("cover_line_v") != COVERLINE_V and not p.get("cover_line_skip")][:batch]
        if not todo:
            return
        try:
            out = self.llm.json(self.cfg.get("ai", "writer_model", "gemini-flash-latest"),
                                coverline_system(self.brand), coverline_user(todo), COVERLINE_SCHEMA, max_tokens=5000)
        except LLMError as e:
            log.warning("Kapak başlıkları alınamadı: %s", e)
            return
        got = {str(x.get("id")): x for x in (out.get("lines") or []) if isinstance(x, dict)}
        n = 0
        for p in todo:
            line = self._cover_line((got.get(p["id"]) or {}).get("cover_headline"), (got.get(p["id"]) or {}).get("cover_highlight"))
            if line:
                changed = line.get("cover_headline") != p.get("cover_headline")
                p.update(line)
                p["cover_line_v"] = COVERLINE_V
                self.fixer.post(p)
                if changed and p.get("image"):
                    p["image"]["cover_v"] = 0          # kapak yeni başlıkla yeniden üretilsin
                n += 1
            else:
                p["cover_line_tries"] = int(p.get("cover_line_tries", 0)) + 1
                if p["cover_line_tries"] >= 3:
                    p["cover_line_skip"] = True
            self.store.save_post(p)
        log.info("Kapak başlığı yazıldı: %d haber", n)

    @staticmethod
    def _cover_ready(p: dict) -> bool:
        """Kapak yenilemesi için kapak başlığı hazır mı (ya da artık beklenmiyor mu)."""
        return bool((p.get("cover_headline") and p.get("cover_line_v") == COVERLINE_V) or p.get("cover_line_skip"))

    def _related_coverage(self, sources: list[dict], previous: dict | None = None, n: int = 3) -> list[dict]:
        """Sitede daha önce yayınlanmış ilgili haberler (yazara bağlam için): kaynak başlıklarında geçen etiket ve
        şirket/ürün adlarıyla eşleşen, son 90 günün en ilgili haberleri."""
        text = " ".join(f"{s.get('title', '')} {(s.get('text') or s.get('summary') or '')[:400]}" for s in sources).lower()
        if not text.strip():
            return []
        skip = (previous or {}).get("id")
        scored = []
        for p in self.store.posts()[:600]:
            if p.get("id") == skip or hours_since(p.get("published_at")) > 24 * 90:
                continue
            names = {str(x).strip().lower() for x in list(p.get("tags") or []) + list(p.get("entities") or [])
                     if len(str(x).strip()) >= 3}
            score = sum(1 for x in names if re.search(r"(?<![\wçğıöşü])" + re.escape(x) + r"(?![\wçğıöşü])", text))
            if score:
                scored.append((score, p.get("published_at") or "", p))
        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)   # en çok eşleşen, eşitse en yeni
        out = []
        for _, _, p in scored[:n]:
            out.append({"date": tr_date(p.get("published_at"), self.cfg.tz, with_time=False),
                        "title": p.get("title", ""), "summary": clip(p.get("summary") or "", 220)})
        return out

    def _write(self, sources: list[dict], previous: dict | None = None, instruction: str | None = None,
               _retry: bool = True) -> dict:
        cfg = self.cfg
        try:
            related = self._related_coverage(sources, previous)
        except Exception as e:  # noqa: BLE001
            log.warning("İlgili eski haberler bulunamadı: %s", e)
            related = []
        out = self.llm.json(
            cfg.get("ai", "writer_model", "claude-sonnet-5"),
            write_system(self.brand),
            write_user(sources, self.today(), previous, instruction, related),
            WRITE_SCHEMA, max_tokens=16000, effort=cfg.get("ai", "writer_effort", "medium"))
        cat = out.get("category") if out.get("category") in CATEGORIES else None
        res = {
            "title": clip((out.get("title") or "").strip().rstrip("."), 120),
            "summary": clip((out.get("summary") or "").strip(), 280),
            "body": (out.get("body") or "").strip(),
            "category": cat,
            "tags": [clip(t, 30) for t in (out.get("tags") or [])][:6],
            "confidence": out.get("confidence") if out.get("confidence") in CONF_LABEL else "orta",
            "flags": [f for f in (out.get("flags") or []) if f in FLAGS],
            "editor_note": clip(out.get("editor_note") or "", 200),
            "short_title": clip((out.get("short_title") or "").strip().rstrip("."), 70),
            "kicker": clip((out.get("kicker") or "").strip(), 28),
            "hero_stat": clip((out.get("hero_stat") or "").strip(), 16),
            "hero_stat_label": clip((out.get("hero_stat_label") or "").strip(), 36),
            "visual_style": out.get("visual_style") or "studio",
            "visual_scene": clip((out.get("visual_scene") or "").strip(), 600),
            "focus_keyword": clip((out.get("focus_keyword") or "").strip(), 60),
            "seo_title": clip((out.get("seo_title") or "").strip().rstrip("."), 62),
            "meta_description": clip((out.get("meta_description") or "").strip(), 170),
            "seo_slug": slugify(out["slug"], 64) if (out.get("slug") or "").strip() else "",
            "image_alt": clip((out.get("image_alt") or "").strip(), 125),
            "cover_text": clip((out.get("cover_text") or "").strip(), 24),
            "carousel_points": [clip(x.strip(), 130) for x in (out.get("carousel_points") or []) if x and x.strip()][:4],
            "appeal": self._appeal(out.get("appeal")),
            "update_note": clip((out.get("update_note") or "").strip(), 160),
            **self._cover_line(out.get("cover_headline"), out.get("cover_highlight")),
        }
        if res.get("cover_headline"):
            res["cover_line_v"] = COVERLINE_V
        if _retry and looks_english(res["title"]):   # kaynak başlığı çevrilmeden kalmış: bir kez daha yazdır
            log.warning("Başlık İngilizce kaldı, yeniden yazılıyor: %s", res["title"])
            fix = "Başlık ve metnin tamamı Türkçe olmalı; kaynağın İngilizce başlığını olduğu gibi kullanma."
            return self._write(sources, previous, f"{instruction}\n{fix}" if instruction else fix, _retry=False)
        if collapsed(res["body"]):      # satır sonları kaybolmuş: alt başlıklar metnin içinde kalır, haber duvar gibi görünür
            if _retry:
                log.warning("Metin tek blok geldi, yeniden yazılıyor: %s", res["title"])
                fix = ("body alanı düzgün Markdown olmalı: her alt başlık, paragraf ve liste maddesi gerçek satır sonuyla "
                       "ayrılmalı (paragraflar ve başlıklar arasında boş satır).")
                return self._write(sources, previous, f"{instruction}\n{fix}" if instruction else fix, _retry=False)
            res["body"] = reflow(res["body"], [h + "?" for h in re.findall(r"#{2,3} ([^#?\n]{8,90})\?", res["body"])])
        res["body"] = drop_lead_heading(res["body"])
        self.fixer.post(res)          # Türkçe karakter ve marka yazımı düzeltmeleri
        return self._desk(sources, res, previous)

    def _desk(self, sources: list[dict], w: dict, previous: dict | None = None) -> dict:
        """Yazı işleri masası: yazılan haber kaynaklarla karşılaştırılır, yanlış / eksik / dolgu cümleler düzeltilir ve
        yayına değip değmediğine karar verilir (w["desk"]). Masa yanıt vermezse ya da düzeltmesi güven vermezse (metin
        kısalmış, bozulmuş, kaynakta olmayan sayı eklenmiş) yazarın metni olduğu gibi kalır."""
        cfg = self.cfg
        if not cfg.get("editorial", "quality_desk", False) or cfg.mock or not self.llm:
            return w
        prev = previous if previous and previous.get("body") else None
        src = "\n".join(f"{s.get('title', '')}\n{s.get('text') or s.get('summary') or ''}" for s in sources)
        if prev:
            src += f"\n{prev.get('title')}\n{prev.get('summary')}\n{prev.get('body')}"
        notes = copy_notes(w, src)
        try:
            out = self.llm.json(cfg.get("ai", "writer_model", "claude-sonnet-5"), desk_system(self.brand),
                                desk_user(sources, w, self.today(), notes, prev), DESK_SCHEMA, max_tokens=12000,
                                effort=cfg.get("ai", "writer_effort", "medium"))
        except Exception as e:  # noqa: BLE001
            log.warning("Yazı işleri masası yanıt vermedi, yazarın metni kullanılacak: %s", str(e)[:160])
            return w
        score = out.get("score")
        desk = {"score": max(1, min(10, int(score))) if str(score).lstrip("-").isdigit() else 0,
                "verdict": out.get("verdict") or "yayinla", "hold": out.get("hold_reason") or "",
                "problems": [clip(str(x), 120) for x in out.get("problems") or []][:6]}
        new = {k: str(out.get(k) or "").strip() for k in ("title", "summary", "body")}
        new["title"] = clip(new["title"].rstrip("."), 120)
        new["summary"] = clip(new["summary"], 280)
        new["body"] = drop_lead_heading(new["body"])
        old_n, n = len(w["body"].split()), len(new["body"].split())
        added = set(unsourced_numbers(new["body"] + " " + new["title"], src)) - set(unsourced_numbers(
            w["body"] + " " + w["title"], src))
        why = ("eksik alan" if not all(new.values()) else
               "metin bozuk" if collapsed(new["body"]) else
               "başlık İngilizce" if looks_english(new["title"]) else
               "metin çok kısaldı" if n < min(90, old_n * 0.8) or n < old_n * 0.4 else
               "metin çok uzadı" if n > max(700, old_n * 1.8) else
               f"kaynakta olmayan sayı: {', '.join(sorted(added)[:4])}" if added else "")
        if why:
            log.warning("Yazı işleri düzeltmesi kullanılmadı (%s): %s", why, w["title"])
            desk["skipped"] = why
        else:
            w.update(new)
            limits = {"short_title": 70, "seo_title": 62, "meta_description": 170}
            for k, lim in limits.items():
                v = str(out.get(k) or "").strip()
                if v:
                    w[k] = clip(v if k == "meta_description" else v.rstrip("."), lim)
            line = self._cover_line(out.get("cover_headline"), out.get("cover_highlight"))
            if line:
                w.update(line)
                w["cover_line_v"] = COVERLINE_V
            pts = [clip(str(x).strip(), 130) for x in out.get("carousel_points") or [] if str(x or "").strip()][:4]
            if len(pts) >= 3:
                w["carousel_points"] = pts
            if out.get("is_claim") and "iddia" not in w["flags"]:
                w["flags"] = [*w["flags"], "iddia"]
            self.fixer.post(w)
        w["desk"] = desk
        log.info("Yazı işleri: %s, puan %s, %d düzeltme (%s)%s", desk["verdict"], desk["score"], len(desk["problems"]),
                 w["title"], " · " + " · ".join(desk["problems"][:3]) if desk["problems"] else "")
        return w

    def _desk_veto(self, d: dict) -> str:
        """Yazı işleri masası haberi geri çevirdiyse nedeni ("" = yayınlanabilir). Çok önemli haber (8+) yalnızca kaynak
        ana iddiayı desteklemiyorsa durur; puanı düşük ya da bilgisi az diye gündemin büyük haberi kaçmasın."""
        k = d.get("desk") or {}
        big = int(d.get("importance") or 0) >= 8
        if k.get("verdict") == "yayinlama" and (k.get("hold") == "kaynak_desteklemiyor" or not big):
            return {"kaynak_desteklemiyor": "kaynak ana iddiayı desteklemiyor", "haber_degil": "haber değeri yok",
                    "bilgi_yetersiz": "kaynakta yeterli bilgi yok"}.get(k.get("hold") or "", "yayına uygun değil")
        low = int(self.cfg.get("editorial", "desk_min_score", 5) or 0)
        if not big and k.get("score") and k["score"] < low:
            return f"kalite puanı düşük ({k['score']}/10)"
        return ""

    def apply_maintenance(self) -> None:
        """Ayarlardaki bakım listesi (config.yaml → maintenance). Tekrar çalışması zararsızdır.

        merge_posts: [[yinelenen_id, kalan_id], …] → yinelenen haber silinir, adresi kalan habere yönlenir,
                     kaynakları kalan habere eklenir.
        retitle: {haber_id: "Yeni başlık"} → başlık düzeltilir (adres değişmez).
        relaunch: [haber_id, …] → ön izleme olarak açılıp asıl gelişmeyle güncellenen haber yeni haber olarak yeniden
                  yayınlanır (yeni adres, eski adres yönlenir); bir kez uygulanır.
        fix_posts: {haber_id: {alan: değer}} → yazım/kategori düzeltmesi (title, short_title, seo_title, summary,
                   meta_description, category, carousel_points); adres değişmez.
        unpublish: [haber_id, …] → haber yayından kaldırılır (ör. sonradan doğrulanamayan söylenti)."""
        m = self.cfg.raw.get("maintenance") or {}
        st = self.store
        for pair in m.get("merge_posts") or []:
            try:
                dup_id, keep_id = str(pair[0]), str(pair[1])
            except (TypeError, IndexError, KeyError):
                continue
            dup, keep = st.load_post(dup_id), st.load_post(keep_id)
            if not dup or not keep or dup_id == keep_id:
                continue
            self._fold_into(dup, keep)
            urls = {s.get("url") for s in keep.get("sources") or []}
            keep["sources"] = (keep.get("sources") or []) + [s for s in dup.get("sources") or [] if s.get("url") not in urls]
            keep["updated_at"] = iso(now_utc())
            st.save_post(keep)
            st.delete_post(dup_id)
            self.queue_indexnow(self.cfg.post_url(keep))
            log.info("Yinelenen haber birleştirildi: %s → %s", dup_id, keep_id)
        for pid in m.get("relaunch") or []:
            p = st.load_post(str(pid))
            if p and not p.get("relaunched"):
                self._relaunch(p)
        for pid in m.get("unpublish") or []:
            if st.load_post(str(pid)):
                st.delete_post(str(pid))
                self._ig_drop(str(pid), "🗑 Haber yayından kaldırıldı; Instagram'a gönderilmeyecek")
                log.info("Haber yayından kaldırıldı (bakım listesi): %s", pid)
        done = self.state.setdefault("fixes_done", [])
        for pid, fields in (m.get("fix_posts") or {}).items():
            p = st.load_post(str(pid))
            if not p or not isinstance(fields, dict):
                continue
            # bir kez uygulanır: haber sonra güncellenirse (yeni başlık vb.) eski düzeltme geri yazılmaz
            key = f"{pid}:{short_hash(json.dumps(fields, ensure_ascii=False, sort_keys=True), n=8)}"
            if key in done:
                continue
            done.append(key)
            del done[:-300]
            ch = {k: v for k, v in fields.items()
                  if k in FIXABLE and v not in (None, "", []) and p.get(k) != v
                  and not (k == "category" and v not in CATEGORIES)}
            if not ch:
                continue
            p.update(ch)
            if "title" in ch:
                p.pop("cover_line_v", None)            # kapak başlığı da yeni başlıkla yeniden yazılsın
                try:
                    self._make_og(p)                   # paylaşım görselindeki başlık da yenilensin
                except Exception as e:  # noqa: BLE001
                    log.warning("Paylaşım görseli yenilenemedi (%s): %s", p["id"], e)
            st.save_post(p)
            log.info("Haber düzeltildi: %s (%s)", p["id"], ", ".join(ch))
        # reflow: {haber_id: [alt başlık, …]} → satır sonları kaybolmuş metin yeniden bölünür (bir kez; düzgün metne dokunmaz)
        for pid, marks in (m.get("reflow") or {}).items():
            p = st.load_post(str(pid))
            if p and isinstance(marks, list) and collapsed(p.get("body") or ""):
                p["body"] = reflow(p["body"], [str(x) for x in marks])
                st.save_post(p)
                log.info("Haber metni yeniden bölündü: %s", pid)
        # fix_text: {haber_id: [[eski, yeni], …]} → başlık, özet, metin ve paylaşım metinlerinde birebir değiştirme (bir kez)
        for pid, pairs in (m.get("fix_text") or {}).items():
            p = st.load_post(str(pid))
            if not p or not isinstance(pairs, list):
                continue
            key = f"{pid}:t:{short_hash(json.dumps(pairs, ensure_ascii=False), n=8)}"
            if key in done:
                continue
            done.append(key)
            changed = []
            for pair in pairs:
                if not (isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0]):
                    continue
                old_s, new_s = str(pair[0]), str(pair[1])
                for k in ("title", "short_title", "seo_title", "summary", "meta_description", "body", "focus_keyword",
                          "cover_text", "cover_headline", "cover_highlight"):
                    if isinstance(p.get(k), str) and old_s in p[k]:
                        p[k] = p[k].replace(old_s, new_s)
                        changed.append(k)
                for k in ("carousel_points", "tags"):
                    if isinstance(p.get(k), list):
                        pts = [x.replace(old_s, new_s) if isinstance(x, str) else x for x in p[k]]
                        if pts != p[k]:
                            p[k] = pts
                            changed.append(k)
            if {"title", "short_title", "cover_headline"} & set(changed):
                try:
                    self._make_og(p)                   # paylaşım görselindeki yazı da düzelsin
                except Exception as e:  # noqa: BLE001
                    log.warning("Paylaşım görseli yenilenemedi (%s): %s", p["id"], e)
            if changed:
                st.save_post(p)
                log.info("Haber metni düzeltildi: %s (%s)", p["id"], ", ".join(dict.fromkeys(changed)))
        for pid, title in (m.get("retitle") or {}).items():
            p = st.load_post(str(pid))
            title = clip(str(title or "").strip(), 120)
            if not p or not title or p.get("title") == title:
                continue
            p["title"] = title
            p["short_title"] = clip(title, 70)
            p["seo_title"] = clip(title, 62)
            p.pop("cover_line_v", None)                # kapak başlığı da yeni başlıkla yeniden yazılsın
            p["updated_at"] = iso(now_utc())
            try:
                self._make_og(p)                       # paylaşım görselindeki başlık da yenilensin
            except Exception as e:  # noqa: BLE001
                log.warning("Paylaşım görseli yenilenemedi (%s): %s", p["id"], e)
            st.save_post(p)
            log.info("Başlık düzeltildi: %s → %s", p["id"], title)

    def fix_english_titles(self) -> None:
        """Tek seferlik: başlığı İngilizce kalmış yayındaki haberleri Türkçe yeniden yaz (adres değişmez)."""
        if self.state.get("english_fix_v") == 1 or not self.llm:
            return
        self.state["english_fix_v"] = 1
        for p in [p for p in self.store.posts() if looks_english(p.get("title", ""))][:5]:
            try:
                self._rewrite(p, "Başlık ve metnin tamamı Türkçe olmalı; kaynağın İngilizce başlığını olduğu gibi kullanma.",
                              "post")
                log.info("İngilizce başlık Türkçeleştirildi: %s → %s", p["id"], p.get("title"))
            except Exception as e:  # noqa: BLE001
                log.warning("İngilizce başlık düzeltilemedi (%s): %s", p["id"], e)

    @staticmethod
    def _cover_line(head, hl) -> dict:
        """Kapak başlığını denetle: çok uzunsa ya da boşsa kullanılmaz (kısa başlığa düşülür)."""
        head = re.sub(r"\s+", " ", str(head or "")).strip().rstrip(".!?…")
        hl = re.sub(r"\s+", " ", str(hl or "")).strip()
        if not head or len(head) > 56 or len(head.split()) < 2:
            return {}
        if not hl or hl.lower() not in head.lower() or len(hl) >= len(head):
            hl = ""
        return {"cover_headline": head, "cover_highlight": hl}

    def create_draft(self, story: dict, its: list[dict]) -> dict:
        cfg, st = self.cfg, self.store
        its = sorted(its, key=lambda x: KIND_ORDER.get(x["kind"], 3))[:4]
        texts = []
        for i, it in enumerate(its):
            txt = ""
            if i < 3 and cfg.get("editorial", "fetch_full_text", True) and not cfg.mock and not cfg.fixtures_dir:
                txt = full_text(it["url"])
            texts.append({"credit": it["credit"], "kind": it["kind"], "title": it["title"], "url": it["url"],
                          "published": it.get("published"), "summary": it.get("summary", ""), "text": txt})
        w = self._write(texts)
        did = short_hash(*sorted(it["key"] for it in its))
        d = {
            "id": did,
            "status": "pending",
            "created_at": iso(now_utc()),
            **w,
            "category": w["category"] or story.get("category") or DEFAULT_CATEGORY,
            "importance": int(story.get("must_read") or story.get("importance", 5)),
            "big_brand": bool(story.get("big_brand")),
            "preview": bool(story.get("preview")),
            "replaces": story.get("replaces") or "",
            "triage_reason": story.get("editor_reason") or story.get("reason", ""),
            "entities": list(story.get("entities") or []),
            "topic": story.get("topic", ""),
            "sources": [self._source_entry(it) for it in its],
            "source_keys": list(dict.fromkeys(it["source"] for it in its)),
            "source_texts": texts,
            "rewrites": 0,
            "telegram": {},
        }
        if not self._attach_photos(d, draft=True):
            d["image"] = self.vis.make_hero(d, st.draft_image(did))
            self._image_feedback(d["image"])
        st.bump(self.today(), "drafts")
        decision, reason = policy.decide(cfg, self.state, self.stats, d)
        veto = self._desk_veto(d)
        if veto and decision == "auto":
            decision, reason = "drop", f"yazı işleri: {veto}"
        d["policy_reason"] = reason
        log.info("Taslak %s [%s] önem=%s güven=%s → %s (%s)", did, d["category"], d["importance"],
                 d["confidence"], decision, reason)
        if decision == "drop":
            self._drop(d, reason)
            return d
        if decision == "auto" and not self.state.get("paused"):
            post = self.publish(d, auto=True)
            self._send_preview(post, "auto")
            self._send_social(post)
        else:
            st.save_draft(d)
            self._send_preview(d, "pending")
        return d

    # ── mevcut haberi geliştirme ────────────────────────────
    UPDATE_FIELDS = ("title", "summary", "body", "tags", "short_title", "kicker", "hero_stat", "hero_stat_label",
                     "focus_keyword", "seo_title", "meta_description", "image_alt", "cover_text", "carousel_points",
                     "cover_headline", "cover_highlight", "cover_line_v", "confidence", "flags", "editor_note")

    def create_update(self, post: dict, story: dict, its: list[dict]) -> dict | None:
        """Yayındaki habere yeni gelişme geldi: yeni haber yerine güncelleme taslağı (onaylanınca haber yerinde güncellenir)."""
        cfg, st = self.cfg, self.store
        if not self._same_update_subject(post, story):
            log.warning("Konu eşleşmedi, güncelleme atlandı (%s)", post["id"])
            return None
        known = {x["url"] for x in post.get("sources") or []}
        its = [it for it in sorted(its, key=lambda x: KIND_ORDER.get(x["kind"], 3)) if it["url"] not in known][:3]
        if not its:
            return None
        texts = []
        for it in its:
            txt = ""
            if cfg.get("editorial", "fetch_full_text", True) and not cfg.mock and not cfg.fixtures_dir:
                txt = full_text(it["url"])
            texts.append({"credit": it["credit"], "kind": it["kind"], "title": it["title"], "url": it["url"],
                          "published": it.get("published"), "summary": it.get("summary", ""), "text": txt})
        prev = {"_update": True, "title": post["title"], "summary": post["summary"], "body": post["body"]}
        w = self._write(texts, previous=prev)
        did = short_hash("u", post["id"], *sorted(it["key"] for it in its))
        d = {
            "id": did,
            "status": "pending",
            "update_of": post["id"],
            "created_at": iso(now_utc()),
            **w,
            "category": post.get("category") or w["category"] or DEFAULT_CATEGORY,
            "importance": int(story.get("must_read") or story.get("importance", 5)),
            "big_brand": bool(story.get("big_brand")),
            "triage_reason": story.get("editor_reason") or story.get("reason", ""),
            "entities": list(story.get("entities") or post.get("entities") or []),
            "topic": story.get("topic", ""),
            "sources": [self._source_entry(it) for it in its],
            "source_keys": list(dict.fromkeys(it["source"] for it in its)),
            "source_texts": texts,
            "rewrites": 0,
            "telegram": {},
            "image": dict(post.get("image") or {}),
        }
        st.bump(self.today(), "updates")
        decision, reason = policy.decide(cfg, self.state, self.stats, d)
        veto = self._desk_veto(d)
        if veto and decision == "auto":
            decision, reason = "drop", f"yazı işleri: {veto}"
        d["policy_reason"] = reason
        log.info("Güncelleme taslağı %s → %s: %s (%s)", did, post["id"], decision, reason)
        if decision == "drop":
            self._drop(d, reason)
            return d
        if decision == "auto" and not self.state.get("paused"):
            new = self.apply_update(d)
            if new:
                self._send_preview({**d, "slug": new["slug"], "path": self.cfg.post_path(new)}, "updated")
        else:
            st.save_draft(d)
            self._send_preview(d, "pending")
        return d

    def apply_update(self, d: dict) -> dict | None:
        """Güncelleme taslağını yayındaki habere işle: adres aynı kalır, yeni kaynaklar eklenir, kapak yeni başlıkla yenilenir."""
        st = self.store
        post = st.load_post(d.get("update_of") or "")
        if not post:
            return None
        # Recheck the written headline rather than trusting the candidate's original topic.
        if not self._same_update_subject(post, {**d, "topic": ""}):
            log.warning("Yazılan güncellemenin konusu eşleşmedi (%s)", post["id"])
            return None
        for k in self.UPDATE_FIELDS:
            if d.get(k) not in (None, "", []):
                post[k] = d[k]
        if "hero_stat" in d and not (d.get("hero_stat") and d.get("hero_stat_label")):
            post.pop("hero_stat", None)
            post.pop("hero_stat_label", None)
        known = {x["url"] for x in post.get("sources") or []}
        post["sources"] = (post.get("sources") or []) + [x for x in d.get("sources") or [] if x["url"] not in known]
        post["source_keys"] = list(dict.fromkeys((post.get("source_keys") or []) + (d.get("source_keys") or [])))
        now = iso(now_utc())
        post["updated_at"] = post["refreshed_at"] = now
        post.setdefault("updates", []).append({"at": now, "note": d.get("update_note") or "",
                                               "sources": list(dict.fromkeys(x["name"] for x in d.get("sources") or []))})
        post["importance"] = max(int(post.get("importance") or 0), int(d.get("importance") or 0))
        if d.get("appeal"):
            post["appeal"] = max(int(post.get("appeal") or 0), int(d["appeal"]))
        if d.get("entities") and not post.get("entities"):
            post["entities"] = d["entities"]
        if (not post.get("photos_removed") and (post.get("image") or {}).get("source") != "ai"
                and not self._has_display_photo(post, self.cfg.images_dir)):
            # fotoğrafsız habere yeni kaynaklarla fotoğraf (ör. etkinlik duyurusu fotoğrafsızdı, tanıtım fotoğraflı geldi)
            post["photos_filled"] = iso(now_utc())
            try:
                attached = self._attach_photos(post, draft=False)       # kapak ve paylaşım görseli de üretilir
                if attached:
                    log.info("Güncellenen habere fotoğraf bulundu: %s (%d)", post["id"], len(post["photos"]))
            except Exception as e:  # noqa: BLE001
                attached = False
                log.warning("Güncellenen habere fotoğraf eklenemedi (%s): %s", post["id"], e)
        else:
            attached = False
        try:
            if attached:
                pass
            elif post.get("photos") and (post.get("image") or {}).get("source") == "photo":
                self._build_cover(post, draft=False)
            elif (post.get("image") or {}).get("source") in ("cover", "fallback", None):
                post["image"] = {**self.vis.make_hero(post, st.post_image(post["id"])), "cover_v": COVER_VERSION}
            self._make_og(post)
        except Exception as e:  # noqa: BLE001
            log.warning("Güncellenen haberin kapağı yenilenemedi (%s): %s", post["id"], e)
        st.save_post(post)
        self.queue_indexnow(self.cfg.post_url(post))
        st.draft_path(d["id"]).unlink(missing_ok=True)
        st.bump(self.today(), "updated")
        log.info("Haber güncellendi: %s", post["id"])
        return post

    def _credits(self, d: dict) -> list[str]:
        return list(dict.fromkeys(s["name"] for s in d.get("sources", [])))

    def _image_feedback(self, info: dict) -> None:
        if info.get("source") == "ai":
            self.store.bump(self.today(), "images")
        elif info.get("error"):
            self.notify_error("Yapay zeka görseli üretilemedi, yedek 3D görsel kullanıldı. "
                              "Google hesabında ödeme bağlı mı ve GEMINI_API_KEY doğru mu? Ayrıntı: " + info["error"][:200])
        elif not self.cfg.google_key and not self.cfg.mock and not self.state.get("gemini_hint_sent"):
            self.state["gemini_hint_sent"] = True
            self.notify("ℹ️ <b>GEMINI_API_KEY</b> tanımlı olmadığı için haber görselleri ücretsiz 3D görsellerle üretiliyor. "
                        "Her habere özel yapay zeka görseli için kurulum rehberindeki 3. adımı tamamla.", silent=True)

    def _hero(self, d: dict):
        st = self.store
        return st.post_image(d["id"]) if st.post_path(d["id"]).exists() else st.draft_image(d["id"])

    def _card(self, d: dict, kind: str, variant: str = "auto"):
        """Kartı (.cache içine) üret ve yolunu döndür. variant: görsel yönetmenin seçtiği hâl (auto / contain / nophoto)."""
        hero = self._hero(d)
        if not hero.exists():
            d["image"] = self.vis.make_hero(d, hero)
        return self.vis.render_card(d, kind, hero, self.store.card_path(d["id"], kind), variant)

    # ── 3) YAYIN ────────────────────────────────────────────
    def publish(self, d: dict, auto: bool) -> dict:
        st = self.store
        used = {p.get("slug") for p in st.posts()}
        base = d.get("seo_slug") if len(d.get("seo_slug") or "") >= 12 else slugify(d["title"], 64)
        slug, n = base, 2
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        post = {k: v for k, v in d.items() if k not in ("source_texts", "status", "policy_reason")}
        post.update({"slug": slug, "published_at": iso(now_utc()), "publish_mode": "auto" if auto else "manual"})
        post.pop("path", None)
        post["path"] = self.cfg.post_path(post)        # kalıcı adres: kategori/yıl/ay/slug
        self.queue_indexnow(self.cfg.post_url(post))
        st.move_image_to_post(d["id"])
        img = post.get("image") or {}
        if img.get("source") in ("cover", "fallback") and img.get("cover_v") != COVER_VERSION:
            post["image"] = self.vis.make_hero(post, st.post_image(d["id"]))
        elif not st.post_image(d["id"]).exists():
            post["image"] = self.vis.make_hero(post, st.post_image(d["id"]))
        self._make_og(post)
        st.save_post(post)
        st.draft_path(d["id"]).unlink(missing_ok=True)
        st.bump(self.today(), "published")
        st.bump(self.today(), "auto" if auto else "approved")
        log.info("Yayınlandı: %s → %s", post["id"], self.cfg.post_url(post))
        if post.get("replaces"):
            try:
                self._retire_preview(post["replaces"], post)
            except Exception as e:  # noqa: BLE001
                log.warning("Ön izleme haberi kaldırılamadı (%s): %s", post.get("replaces"), e)
        return post

    PREVIEW_TOPIC = re.compile(r"\b(scheduled|upcoming|dates?|invites?|invitation|teasers?|teases?d?|countdown|what to expect|"
                               r"expected|preview|leaks?|leaked|rumou?rs?|rumou?red|to unveil|will unveil|set to|plans to|"
                               r"coming soon)\b", re.I)

    def _is_preview(self, pid: str) -> bool:
        """Yayındaki haber bir ön izleme mi (tarih / davet / teaser / sızıntı)? Eski haberlerde yönetmenin konu notuna bakılır."""
        p = self.store.load_post(pid)
        if not p:
            return False
        if "preview" in p:
            return bool(p["preview"])
        return bool(self.PREVIEW_TOPIC.search(p.get("topic") or ""))

    def _fold_into(self, dup: dict, keep: dict) -> None:
        """dup haberinin adresleri keep haberine yönlenir (site eski adreslere yönlendirme sayfası yazar)."""
        olds = list(keep.get("old_paths") or [])
        for o in (self.cfg.post_path(dup), f"haber/{dup['slug']}", *(dup.get("old_paths") or [])):
            if o and o not in olds and o != keep.get("path"):
                olds.append(o)
        keep["old_paths"] = olds

    def _retire_preview(self, old_id: str, post: dict) -> None:
        """Asıl gelişme yayınlandı: ön izleme haberi (ör. "Tesla Roadster'ın tanıtım tarihi açıklandı") yayından kalkar,
        adresi yeni habere yönlenir, Telegram'daki mesajı güncellenir."""
        st = self.store
        old = st.load_post(old_id)
        if not old or old_id == post["id"]:
            return
        self._fold_into(old, post)
        st.save_post(post)
        st.delete_post(old_id)
        self._ig_drop(old_id, "↪️ Haber yerini asıl gelişmeye bıraktı; Instagram'a gönderilmeyecek")
        st.archive_draft(old, "superseded")
        self._update_preview({**old, "replaced_by": post.get("title")}, "superseded")
        log.info("Ön izleme haberi yerini asıl habere bıraktı: %s → %s", old_id, post["id"])

    def _relaunch(self, p: dict) -> None:
        """Ön izleme olarak açılıp asıl gelişmeyle güncellenmiş haberi yeni haber olarak yeniden yayınla: yeni adres
        (başlıktan), yayın zamanı şimdi, "Güncellendi" geçmişi temizlenir; eski adres yeni adrese yönlenir."""
        st = self.store
        old_path, old_slug = self.cfg.post_path(p), p["slug"]
        used = {q.get("slug") for q in st.posts() if q["id"] != p["id"]}
        base = slugify(p["title"], 64)
        slug, n = base, 2
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        p["slug"] = p["seo_slug"] = slug
        p["published_at"] = iso(now_utc())
        for k in ("refreshed_at", "updated_at", "updates", "update_note", "path"):
            p.pop(k, None)
        p["path"] = self.cfg.post_path(p)
        p["old_paths"] = [o for o in dict.fromkeys([*(p.get("old_paths") or []), old_path, f"haber/{old_slug}"])
                          if o != p["path"]]
        p["preview"] = False
        p["relaunched"] = p["published_at"]
        st.save_post(p)
        self.queue_indexnow(self.cfg.post_url(p))
        self._send_preview(p, "auto")
        log.info("Haber yeni haber olarak yeniden yayınlandı: %s → %s", p["id"], self.cfg.post_url(p))

    # ── Telegram önizlemeleri ───────────────────────────────
    def _caption(self, d: dict, kind: str) -> str:
        head = {
            "pending": "🟡 <b>ONAY BEKLİYOR</b>",
            "published": "✅ <b>YAYINLANDI</b>",
            "auto": "🤖 <b>OTOMATİK YAYINLANDI</b>",
            "rejected": "❌ <b>REDDEDİLDİ</b>",
            "expired": "⌛ <b>SÜRESİ DOLDU</b>",
            "removed": "🗑 <b>SİTEDEN KALDIRILDI</b>",
            "rewritten": "🔁 <b>YENİDEN YAZILDI</b> (yeni sürüm aşağıda)",
            "updated": "🔄 <b>HABER GÜNCELLENDİ</b>",
            "culled": "🧹 <b>SEÇKİ DIŞI</b> (yeni ölçütlere göre elendi)",
            "dropped": "🚫 <b>YAYINLANMADI</b> (şüpheli ya da istenmeyen içerik)",
            "superseded": "↪️ <b>YERİNİ ASIL HABERE BIRAKTI</b> (ön izleme haberiydi; eski adresi yeni habere yönlenir)",
        }[kind]
        upd = d.get("update_of")
        if upd and kind == "pending":
            head = "🔄 <b>GÜNCELLEME ÖNERİSİ</b> (yeni haber değil, mevcut haber geliştirilir)"
        meta = f"🏷 {esc(category_label(d['category']))} · Önem {d.get('importance', '?')}/10 · Güven {CONF_LABEL.get(d.get('confidence'), '?')}"
        lines = [head, "", f"<b>{esc(d['title'])}</b>", "", "{SUMMARY}", ""]
        if upd and kind in ("pending", "updated", "rejected", "expired"):
            orig = self.store.load_post(upd) or {}
            if orig.get("title") and orig.get("title") != d.get("title"):
                lines.append(f"📌 Mevcut haber: <i>{esc(clip(orig['title'], 110))}</i>")
            if d.get("update_note"):
                lines.append(f"🆕 {esc(d['update_note'])}")
        lines += ["📰 " + esc(", ".join(self._credits(d))), meta]
        if d.get("focus_keyword") and kind in ("pending", "auto"):
            lines.append(f"🔎 Google: <i>{esc(d['focus_keyword'])}</i>")
        if kind == "auto" and (d.get("auto_reason") or d.get("auto_group")):
            late = " (sonradan gelen kaynaklarla)" if d.get("auto_late") else ""
            lines.append(f"🤖 Otomatik yayın nedeni: {esc(d.get('auto_reason') or d['auto_group'])}{late}. "
                         f"Beğenmezsen Kaldır'a bas.")
        if d.get("flags"):
            fl = ", ".join(FLAG_LABELS.get(f, f) for f in d["flags"])
            note = f" — {esc(d['editor_note'])}" if d.get("editor_note") else ""
            lines.append(f"⚠️ {esc(fl)}{note}")
        elif d.get("editor_note") and kind == "pending":
            lines.append(f"📝 {esc(d['editor_note'])}")
        if kind == "superseded" and d.get("replaced_by"):
            lines.append(f"🆕 Yeni haber: <i>{esc(clip(d['replaced_by'], 110))}</i>")
        if kind == "dropped" and d.get("policy_reason"):
            lines.append(f"<i>{esc(d['policy_reason'])}</i>")
        if kind == "pending" and d.get("policy_reason"):
            if d.get("policy_tier") == "wait":
                lines.append(f"⏳ <i>{esc(d['policy_reason'])}. Beklemek istemezsen Yayınla'ya bas.</i>")
            else:
                icon = policy.TIER_ICON.get(d.get("policy_tier"), "")
                lines.append(f"{icon} <i>Neden sordum: {esc(d['policy_reason'])}</i>".strip())
        if kind in ("published", "auto", "updated") and d.get("slug"):
            lines.append(f'🔗 <a href="{esc(self.cfg.post_url(d))}">Sitede aç</a>')
        cap = "\n".join(lines)
        room = 1024 - len(cap) + len("{SUMMARY}") - 5
        return cap.replace("{SUMMARY}", esc(clip(d.get("summary", ""), max(60, room))))

    def _keyboard(self, d: dict, kind: str):
        did = d["id"]
        src = d["sources"][0]["url"] if d.get("sources") else None
        if kind == "pending" and d.get("update_of"):
            kb = [[{"text": "🔄 Güncelle", "callback_data": f"p:{did}"},
                   {"text": "❌ Reddet", "callback_data": f"r:{did}"}],
                  [{"text": "📄 Tam metin", "callback_data": f"f:{did}"},
                   {"text": "🔁 Yeniden yaz", "callback_data": f"w:{did}"}]]
            orig = self.store.load_post(d["update_of"])
            links = ([{"text": "🔗 Mevcut haber", "url": self.cfg.post_url(orig)}] if orig else []) + \
                    ([{"text": "🔗 Yeni kaynak", "url": src}] if src else [])
            if links:
                kb.append(links)
            return kb
        if kind == "updated":
            return [[{"text": "🔗 Haberi aç", "url": self.cfg.post_url(d)}]] if d.get("slug") else []
        if kind == "pending":
            kb = [[{"text": "✅ Yayınla", "callback_data": f"p:{did}"},
                   {"text": "❌ Reddet", "callback_data": f"r:{did}"}],
                  [{"text": "⭐ Yayınla + manşet", "callback_data": f"P:{did}"}],
                  [{"text": "📄 Tam metin", "callback_data": f"f:{did}"},
                   {"text": "🔁 Yeniden yaz", "callback_data": f"w:{did}"}], self._visual_buttons(d)]
            if src:
                kb.append([{"text": "🔗 Kaynağı aç", "url": src}])
            return kb
        if kind in ("published", "auto"):
            return [[{"text": "🔗 Haberi aç", "url": self.cfg.post_url(d)},
                     {"text": "🗑 Kaldır", "callback_data": f"d:{did}"}],
                    [{"text": "📄 Tam metin", "callback_data": f"f:{did}"}], self._visual_buttons(d),
                    [{"text": "⭐ Manşetten çıkar" if d.get("home") == "pin" else "⭐ Manşete al", "callback_data": f"m:{did}"},
                     {"text": "🏠 Ana sayfada göster" if d.get("home") == "hide" else "🙈 Ana sayfada gösterme",
                      "callback_data": f"h:{did}"}]]
        if kind == "rejected":
            return [[{"text": "↩️ Geri al", "callback_data": f"u:{did}"}]]
        return []

    def _send_preview(self, d: dict, kind: str) -> None:
        if not (self.tg and self.chat_id):
            return
        st = self.store
        try:
            if d.get("update_of") and st.post_image(d["update_of"]).exists():
                img = st.post_image(d["update_of"])       # güncelleme: haberin mevcut kapağı
            else:
                img = self._hero(d) if d.get("photos") and self._hero(d).exists() else self._card(d, "post")
        except Exception as e:  # noqa: BLE001
            log.warning("Önizleme kartı üretilemedi: %s", e)
            img = self._hero(d)
        # tam otonomda "yayınlandı" mesajları ana akış: gündüz sesli gelir (kural modunda otomatikler sessiz)
        tam = policy.current_mode(self.cfg, self.state) == "tam"
        silent = True if kind == "auto" and not tam else self.quiet()
        caption = self._caption(d, kind)
        try:
            res = self.tg.send_photo(self.chat_id, img, caption, self._keyboard(d, kind), silent=silent)
        except TelegramError as e:
            log.warning("Önizleme HTML ile gönderilemedi (%s); düz metin deneniyor", e)
            plain = html.unescape(re.sub(r"<[^>]+>", "", caption))[:1024]
            try:
                res = self.tg.send_photo(self.chat_id, img, plain, self._keyboard(d, kind), silent=silent,
                                         parse_mode=None)
            except (TelegramError, OSError) as e2:
                log.warning("Önizleme gönderilemedi: %s", e2)
                return
        except OSError as e:
            log.warning("Önizleme görseli okunamadı: %s", e)
            return
        if kind == "updated":
            return
        d.setdefault("telegram", {})["message_id"] = res.get("message_id")
        if kind in ("published", "auto"):
            st.save_post(d)
        else:
            st.save_draft(d)

    def instagram_caption(self, post: dict) -> str:
        """Instagram gönderi açıklaması: başlık, özet, neden önemli, kaynak, yönlendirme ve etiketler."""
        from .covers import why_text
        tags = []
        for t in (post.get("tags") or []) + [category_label(post.get("category", "")), self.brand]:
            h = re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü]", "", t or "")
            if h and h.lower() not in {x.lower() for x in tags}:
                tags.append(h)
        why = why_text(post)
        parts = [post["title"], "", post.get("summary", "")]
        if why and why != post.get("summary"):
            parts += ["", f"Neden önemli? {why}"]
        parts += ["", f"Kaynak: {', '.join(self._credits(post))}", "Haberin tamamı profildeki bağlantıda.", "",
                  " ".join("#" + t for t in tags[:8])]
        return "\n".join(parts)

    def channel_tick(self) -> None:
        """Telegram kanalı (site.telegram dolu ve bot kanalda yöneticiyse): seçilmiş haberler başlık, özet ve bağlantıyla
        kanala gider. Büyük haber (önem 8+ ya da en az 3 yayın) seçilir; haber sitede açılmadan gönderilmez."""
        name = str(self.cfg.site.get("telegram") or "").strip().lstrip("@")
        if not (name and self.tg) or self.quiet() or self.state.get("paused"):
            return
        sent = self.state.setdefault("tgc_sent", [])
        cap = int(self.cfg.get("social", "telegram_channel_per_day", 12) or 0)
        if self.store.count(self.today(), "tg_channel") >= cap or hours_since(self.state.get("tgc_at")) * 60 < 40:
            return
        pool = [p for p in self.store.posts()[:60] if 0.2 <= hours_since(p.get("published_at")) <= 8 and p["id"] not in sent
                and hot(p) >= 0 and (int(p.get("importance") or 0) >= 8 or outlet_count(p) >= 3)]
        for p in sorted(pool, key=lambda p: -hot(p))[:2]:
            url = self.cfg.post_url(p)
            if head_ok(url + "/" if not url.endswith("/") else url) != 200:
                continue
            try:
                self.tg.send_message("@" + name, f"<b>{esc(p['title'])}</b>\n\n{esc(p.get('summary') or '')}\n\n{url}", preview=True)
            except TelegramError as e:
                log.warning("Telegram kanalına gönderilemedi: %s", e)
                self.state["tgc_at"] = iso(now_utc())
                return
            sent.append(p["id"])
            del sent[:-200]
            self.state["tgc_at"] = iso(now_utc())
            self.store.bump(self.today(), "tg_channel")
            return

    def _send_social(self, post: dict, force: bool = False) -> None:
        """Instagram için hazır carousel ve hikâyeyi Telegram'a gönder (elle paylaşım için).
        Carousel: kapak + öne çıkanlar + neden önemli. Hikâye: bağlantı çıkartmasıyla siteye yönlendirir."""
        if not force and self.ig_enabled:
            # her haber paylaşılmaz: sosyal medya masası seçer (social.instagram_every_post true ise hepsi gider)
            if self._ig_cfg("instagram_every_post", True):
                self.ig_enqueue(post)
            else:
                self.social_desk(post)
            return
        if not (self.tg and self.chat_id):
            return
        if not force and not self.cfg.get("social", "send_to_telegram", True):
            return
        url = self.cfg.post_url(post)
        try:
            kinds = self.vis.CAROUSEL if self.vis.summary_style else ["post"]
            files = [self._card(post, k) for k in kinds]
            cap = (f"📱 <b>Instagram gönderisi</b> ({len(files)} görsel, bu sırayla)\n"
                   f"Açıklama metni (dokunup kopyala):\n<code>{esc(clip(self.instagram_caption(post), 850))}</code>")
            self.tg.send_media_group(self.chat_id, files, caption=cap, silent=True)
        except Exception as e:  # noqa: BLE001
            log.warning("Instagram gönderisi hazırlanamadı: %s", e)
        try:
            story = self._card(post, "story")
            cap = (f"📲 <b>Instagram hikâyesi</b>\nHikâyeye <b>Bağlantı</b> çıkartması ekle, bu adresi yapıştır ve "
                   f"çıkartmayı okun altındaki boşluğa yerleştir:\n<code>{esc(url)}</code>")
            self.tg.send_photo(self.chat_id, story, cap, [[{"text": "🔗 Haberi aç", "url": url}]], silent=True)
        except Exception as e:  # noqa: BLE001
            log.warning("Instagram hikâyesi hazırlanamadı: %s", e)

    def _update_preview(self, d: dict, kind: str) -> None:
        mid = (d.get("telegram") or {}).get("message_id")
        if self.tg and self.chat_id and mid:
            self.tg.edit_caption(self.chat_id, mid, self._caption(d, kind), self._keyboard(d, kind))

    # ── 4) TELEGRAM GİRDİLERİ ───────────────────────────────
    def process_updates(self, timeout: int = 0) -> int:
        if not self.tg:
            return 0
        try:
            ups = self.tg.get_updates(self.state.get("telegram_offset", 0), timeout=timeout)
        except TelegramError as e:
            log.warning("Telegram güncellemeleri alınamadı: %s", e)
            if timeout:
                time.sleep(min(timeout, 10))
            return 0
        if ups:
            log.info("Telegram: %d yeni girdi (offset %s → %s)", len(ups), self.state.get("telegram_offset", 0),
                     ups[-1]["update_id"] + 1)
        for u in ups:
            self.state["telegram_offset"] = u["update_id"] + 1
            try:
                self._handle(u)
            except LLMError as e:
                self.notify(f"⚠️ Yapay zeka hatası: {esc(e)}")
            except Exception as e:  # noqa: BLE001
                log.exception("Güncelleme işlenemedi: %s", e)
        return len(ups)

    def _authorized(self, chat_id) -> bool:
        return bool(self.chat_id) and str(chat_id) == str(self.chat_id)

    def _handle(self, u: dict) -> None:
        if "callback_query" in u:
            cq = u["callback_query"]
            chat = (cq.get("message") or {}).get("chat", {}).get("id")
            if not self._authorized(chat):
                self.tg.answer_callback(cq["id"], "Yetkin yok.")
                return
            self.state["last_activity"] = iso(now_utc())
            action, _, did = (cq.get("data") or "").partition(":")
            self._cb_mid = (cq.get("message") or {}).get("message_id")
            log.info("Telegram düğmesi: %s %s", action, did)
            slow = SLOW_ACTIONS.get(action)
            if slow:  # uzun süren işlerde düğme hemen yanıt versin
                self.tg.answer_callback(cq["id"], slow[0])
                msg = self._on_button(action, did)
                if msg and msg != slow[1]:
                    self.notify(esc(msg), silent=True)
                return
            msg = self._on_button(action, did)
            self.tg.answer_callback(cq["id"], msg)
            return

        msg = u.get("message") or {}
        chat = msg.get("chat", {}).get("id")
        text = (msg.get("text") or "").strip()
        if not chat:
            return
        if not self.chat_id:
            # Kurulum yardımcısı: sohbet numarasını söyle
            if str(chat) not in self.state.setdefault("chat_id_hint_sent", []):
                self.state["chat_id_hint_sent"].append(str(chat))
                self.tg.send_message(chat, f"👋 Merhaba! Senin sohbet numaran: <code>{chat}</code>\n\n"
                                           f"Bunu GitHub'da <b>TELEGRAM_CHAT_ID</b> adıyla gizli anahtar olarak kaydet. "
                                           f"Sonra bot sadece sana çalışır.")
            return
        if not self._authorized(chat):
            return
        self.state["last_activity"] = iso(now_utc())
        # depo herkese açık, çalışma kayıtları da öyle: mesajın içeriği değil yalnızca türü yazılır
        log.info("Telegram mesajı: %s", text.split()[0].split("@")[0][:20] if text.startswith("/") else "metin")
        self.tg.typing(chat)

        reply_to = (msg.get("reply_to_message") or {}).get("message_id")
        if reply_to and text and not text.startswith("/"):
            self._on_reply_edit(reply_to, text, msg.get("message_id"))
            return
        if not text.startswith("/"):
            self.tg.send_message(chat, "Komutlar için /yardim yazabilirsin. Bir haberi düzeltmek için o haberin mesajını yanıtla.")
            return
        cmd, _, arg = text[1:].partition(" ")
        cmd = cmd.split("@")[0].lower()
        self._on_command(cmd, arg.strip().lower())

    # ── butonlar ────────────────────────────────────────────
    def _on_button(self, action: str, did: str) -> str:
        st = self.store
        if action == "x":
            day = self._ig_day()
            day[:] = [x for x in day if x.get("id") != did]          # günlük hak geri döner
            return "🚫 Instagram'a gönderilmeyecek" if self._ig_drop(did, cancelled=True) else "Sırada değil (paylaşılmış olabilir)."
        if action in ("y", "b"):          # Instagram sırası: y = yalnızca hikâye, b = gönderi + hikâye
            it = next((x for x in self.state.get("ig_queue") or [] if x["id"] == did), None)
            post = st.load_post(did)
            if not it or not post:
                return "Sırada değil (paylaşılmış olabilir)."
            if it.get("media_id") or it.get("story_id"):
                return "Paylaşım başladı, artık değiştirilemez."
            it["format"] = "story" if action == "y" else "post"
            for x in self._ig_day():
                if x.get("id") == did:
                    x["format"] = it["format"]
            self.store.site_dirty = True                                # gönderi kartları da siteye konsun
            self._ig_msg(it, *self._ig_queue_msg(post, it))
            return f"📸 {IG_FORMATS[it['format']]} olarak paylaşılacak"
        if action == "k":                 # görsel kontrolünden geçmeyeni sahibinin onayıyla yine de paylaş
            post = st.load_post(did)
            if not post:
                return "Bu haber artık yayında değil."
            soc = post.get("social") or {}
            fmt = (soc.get("vfail") or {}).get("format") or soc.get("format")
            if not self.ig_enqueue(post, mid=self._cb_mid, fmt=fmt if fmt in IG_FORMATS else "story"):
                return "Zaten sırada ya da paylaşıldı."
            it = next(x for x in self.state["ig_queue"] if x["id"] == did)
            it.update({"vok": True, "variant": (soc.get("vfail") or {}).get("variant") or "auto",
                       "vcheck": {"skipped": True, "at": iso(now_utc())}})
            self._ig_msg(it, *self._ig_queue_msg(post, it))
            return "📸 Görsel kontrolü atlanarak sıraya alındı"
        if action == "q":
            post = st.load_post(did)
            if not post:
                return "Bu haber artık yayında değil."
            fmt = (post.get("social") or {}).get("format")
            fmt = fmt if fmt in IG_FORMATS else "story"
            return "📸 Tekrar sıraya alındı" if self.ig_enqueue(post, mid=self._cb_mid, fmt=fmt) else "Zaten sırada ya da paylaşıldı."
        where, d = st.find_any(did)
        if not d:
            return "Bu haber artık yok."
        if action in ("p", "P") and where == "draft" and d.get("update_of"):
            if d.get("status") not in ("pending", "rejected"):
                return "Bu taslak kapanmış."
            if d.get("status") == "rejected":
                self._undo_decision(d)
            post = self.apply_update(d)
            if not post:
                st.archive_draft(d, "expired")
                return "Asıl haber artık yayında değil."
            policy.record(self.stats, d, ok=True)
            self._update_preview({**d, "slug": post["slug"], "path": self.cfg.post_path(post)}, "updated")
            return "🔄 Haber güncellendi"
        if action == "P":                     # yayınla ve manşete al
            if where == "post":
                return self._on_button("m", did) if d.get("home") != "pin" else "Zaten manşette."
            if d.get("status") not in ("pending", "rejected"):
                return "Bu taslak kapanmış."
            if d.get("status") == "rejected":
                self._undo_decision(d)
            d["home"], d["home_at"] = "pin", iso(now_utc())
            post = self.publish(d, auto=False)
            policy.record(self.stats, post, ok=True)
            self._update_preview(post, "published")
            self._send_social(post)
            return "⭐ Yayınlandı ve manşete alındı"
        if action == "p":
            if where == "post":
                return "Zaten yayında."
            if d.get("status") not in ("pending", "rejected"):
                return "Bu taslak kapanmış."
            if d.get("status") == "rejected":
                self._undo_decision(d)
            post = self.publish(d, auto=False)
            policy.record(self.stats, post, ok=True)
            self._update_preview(post, "published")
            self._send_social(post)
            return "✅ Yayınlandı"
        if action == "r":
            if where != "draft" or d.get("status") != "pending":
                return "Bu haber beklemede değil."
            d["status"] = "rejected"
            d["rejected_at"] = iso(now_utc())
            st.save_draft(d)
            st.bump(self.today(), "rejected")
            policy.record(self.stats, d, ok=False)
            self._update_preview(d, "rejected")
            return "❌ Reddedildi"
        if action == "u":
            if where != "draft" or d.get("status") != "rejected":
                return "Geri alınacak bir şey yok."
            self._undo_decision(d)
            st.bump(self.today(), "rejected", -1)
            d["status"] = "pending"
            d.pop("rejected_at", None)
            st.save_draft(d)
            self._update_preview(d, "pending")
            return "↩️ Tekrar beklemede"
        if action == "d":
            if where != "post":
                return "Bu haber yayında değil."
            st.delete_post(did)
            self._ig_drop(did, "🗑 Haber siteden kaldırıldığı için Instagram'a gönderilmeyecek")
            weight = 2 if d.get("publish_mode") == "auto" else 1
            policy.record(self.stats, d, ok=False, weight=weight)
            if (d.get("publish_mode") == "auto" and policy.current_mode(self.cfg, self.state) == "kural"
                    and policy.record_removal(self.cfg, self.stats)):
                until = policy.auto_paused_until(self.cfg, self.stats)
                self.notify(f"⏸ <b>Otomatik yayın durdu</b>\nKısa sürede otomatik yayınlanan haberlerden "
                            f"{self.cfg.get('autonomy', 'pause_removals', 2)} tanesini kaldırdın. "
                            f"{esc(tr_date(until, self.cfg.tz))} tarihine kadar her haber sana sorulacak. "
                            f"Hemen yeniden açmak için <code>/mod kural</code>", silent=True)
            st.bump(self.today(), "removed")
            st.archive_draft(d, "removed")
            self._update_preview(d, "removed")
            return "🗑 Siteden kaldırılıyor (birkaç dakika sürebilir)"
        if action == "f":
            mid = (d.get("telegram") or {}).get("message_id")
            body = f"<b>{esc(d['title'])}</b>\n\n{md_to_tg(d.get('body', ''))}\n\n" + "\n".join(
                f'• <a href="{esc(s["url"])}">{esc(s["name"])}</a>: {esc(clip(s.get("title", ""), 90))}'
                for s in d.get("sources", []))
            self.tg.send_message(self.chat_id, body, reply_to=mid, silent=True)
            return ""
        if action in ("m", "h"):
            # ana sayfa seçkisi: manşete sabitle (36 saat) ya da ana sayfada hiç gösterme (kategoride kalır)
            if where != "post":
                return "Önce yayınlanmalı."
            cur = d.get("home")
            new = ("pin" if cur != "pin" else None) if action == "m" else ("hide" if cur != "hide" else None)
            if new:
                d["home"], d["home_at"] = new, iso(now_utc())
            else:
                d.pop("home", None)
                d.pop("home_at", None)
            st.save_post(d)
            self._update_preview(d, "auto" if d.get("publish_mode") == "auto" else "published")
            if self._cb_mid and self._cb_mid == self.state.get("manset_mid"):
                self.tg.edit_text(self.chat_id, self._cb_mid, self._manset_text(), self._manset_keyboard())
            return {"pin": "⭐ Manşete alındı", "hide": "🙈 Ana sayfada gösterilmeyecek (kategoride kalır)",
                    None: "↩️ Ana sayfada normal sıralamaya döndü"}[new]
        if action == "v":
            if where == "draft" and d.get("status") != "pending":
                return "Bu taslak kapanmış."
            self._rewrite(d, None, where, visual_only="")
            return "🎨 Yeni görsel hazır"
        if action in ("g", "n"):
            if where == "draft" and d.get("status") != "pending":
                return "Bu taslak kapanmış."
            if not d.get("photos"):
                return "Bu haberde fotoğraf yok."
            if action == "g":
                local = [r for r in d["photos"] if r.get("file")]
                good = [r for r in local if not r.get("graphic")]
                if d.get("cover_mode") == "type" and any(self._coverable(r) for r in good):
                    d.pop("cover_mode", None)            # yazılı kapaktan fotoğraflı kapağa dön
                    self._build_cover(d, where == "draft")
                    msg = "🖼 Fotoğraflı kapak"
                else:
                    coverable = [r for r in good if self._coverable(r)]
                    if len(coverable) < 2:
                        return "Kapak olabilecek başka fotoğraf yok."
                    cur = next((r for r in coverable if r["file"] == (d.get("image") or {}).get("photo")), coverable[0])
                    rest = [r for r in good if r is not cur]      # grafikler sonda kalır
                    self._reorder_photos(d, where, rest + [cur] + [r for r in local if r.get("graphic")])
                    msg = "🖼 Fotoğraf değişti"
            else:
                self._drop_photos(d, where)
                d["image"] = self.vis.make_hero(d, self._hero(d))
                msg = "🚫 Fotoğraflar kaldırıldı"
            kind = "pending" if where == "draft" else ("auto" if d.get("publish_mode") == "auto" else "published")
            if where == "draft":
                st.save_draft(d)
            else:
                d["updated_at"] = iso(now_utc())
                self._make_og(d)
                st.save_post(d)
            self._update_preview(d, "rewritten")
            self._send_preview(d, kind)
            return msg
        if action == "s":   # eski mesajlardaki "Instagram" düğmesi: görseller artık Telegram'a gelmez
            if where != "post":
                return "Önce yayınlanmalı."
            if self.ig_enabled:
                return "📸 Instagram sırasına eklendi" if self.ig_enqueue(d) else "Zaten sırada ya da paylaşıldı."
            return "📸 Instagram bağlanınca haberler kendiliğinden paylaşılacak."
        if action == "w":
            if where != "draft" or d.get("status") != "pending":
                return "Sadece bekleyen haberler yeniden yazılabilir. Yayındakini düzeltmek için mesajı yanıtla."
            self._rewrite(d, None, where)
            return "🔁 Yeniden yazıldı"
        return ""

    def _undo_decision(self, d: dict) -> None:
        """Son reddi istatistiklerden düş."""
        for s in d.get("source_keys", []):
            e = self.stats.get("sources", {}).get(s)
            if e and e.get("rejected", 0) > 0:
                e["rejected"] -= 1
        decs = self.stats.get("decisions", [])
        for i in range(len(decs) - 1, -1, -1):
            if decs[i].get("id") == d["id"] and not decs[i].get("ok"):
                decs.pop(i)
                break

    def _on_reply_edit(self, reply_to: int, instruction: str, user_mid: int | None) -> None:
        st = self.store
        target, where = None, ""
        for d in st.drafts("pending"):
            if (d.get("telegram") or {}).get("message_id") == reply_to:
                target, where = d, "draft"
                break
        if not target:
            for p in st.posts()[:200]:
                if (p.get("telegram") or {}).get("message_id") == reply_to:
                    target, where = p, "post"
                    break
        if not target:
            self.tg.send_message(self.chat_id, "Bu mesaja bağlı bekleyen ya da yayında olan bir haber bulamadım.",
                                 reply_to=user_mid)
            return
        m = re.match(r"^\s*g[öo]rsel\s*[:：]\s*(.*)$", instruction, re.I | re.S)
        if m:
            self._rewrite(target, None, where, visual_only=m.group(1))
            return
        if not self.llm:
            self.tg.send_message(self.chat_id, "Yapay zeka anahtarı (GEMINI_API_KEY) tanımlı değil.", reply_to=user_mid)
            return
        self._rewrite(target, instruction, where)

    def _rewrite(self, d: dict, instruction: str | None, where: str, visual_only: str | None = None) -> None:
        """Metni yeniden yaz; visual_only verilirse sadece görseli yenile (boş dize = aynı sahne, yeni deneme)."""
        if (d.get("rewrites") or 0) >= 8:
            self.tg.send_message(self.chat_id, "Bu haber 8 kez düzenlendi; lütfen yayınla ya da reddet.")
            return
        st = self.store
        new_visual = visual_only is not None
        if new_visual:
            text = visual_only.strip()
            if text and len(text) <= 56:   # kısa ifade: kapak başlığı olsun (fotoğraflı kapakta da)
                d["cover_headline"], d["cover_highlight"], d["cover_line_v"] = text, "", COVERLINE_V
                d["cover_variant"] = int(d.get("cover_variant", 0)) + 1
            elif text:                      # uzun ifade: yapay zeka görseli sahnesi
                d["visual_scene"] = text
                d["cover_mode"] = "type"
            else:                           # "Yeni kapak" düğmesi: yazılı kapak, yeni renk ve düzen
                d["cover_variant"] = int(d.get("cover_variant", 0)) + 1
                d["cover_mode"] = "type"
            d["rewrites"] = (d.get("rewrites") or 0) + 1
            old_kind = "pending" if where == "draft" else ("auto" if d.get("publish_mode") == "auto" else "published")
            self._build_cover(d, where == "draft")   # fotoğraflar galeride kalır
            self._image_feedback(d["image"])
            if where == "draft":
                self._update_preview(d, "rewritten")
                st.save_draft(d)
                self._send_preview(d, "pending")
            else:
                d["updated_at"] = iso(now_utc())
                self._make_og(d)
                st.save_post(d)
                self._update_preview(d, "rewritten")
                self._send_preview(d, old_kind)
            return
        sources = d.get("source_texts") or [
            {"credit": s["name"], "kind": s["kind"], "title": s["title"], "url": s["url"],
             "published": s.get("published"), "summary": "", "text": ""} for s in d["sources"]]
        prev = {"title": d["title"], "summary": d["summary"], "body": d["body"]}
        w = self._write(sources, previous=prev, instruction=instruction)
        old_kind = "pending" if where == "draft" else d.get("publish_mode") == "auto" and "auto" or "published"
        d.update({k: v for k, v in w.items() if v not in (None, "", [])})
        d["rewrites"] = (d.get("rewrites") or 0) + 1
        st = self.store
        if where == "draft":
            self._update_preview(d, "rewritten")
            st.save_draft(d)
            self._send_preview(d, "pending")
        else:  # yayındaki haber: yerinde güncelle (adres değişmez)
            d["updated_at"] = iso(now_utc())
            self._make_og(d)
            st.save_post(d)
            self._update_preview(d, "rewritten")
            self._send_preview(d, old_kind if old_kind in ("published", "auto") else "published")

    # ── komutlar ────────────────────────────────────────────
    def _on_command(self, cmd: str, arg: str) -> None:
        if cmd in ("start", "yardim", "help"):
            self.notify(HELP, silent=True)
        elif cmd == "durum":
            self.notify(self.status_text(), silent=True)
        elif cmd == "mod":
            m = policy.normalize_mode(arg)
            if m:
                self.state["mode_override"] = m
                if m == "kural":
                    policy.resume(self.stats)      # kaldırma freni sıfırlanır
                n = self.recheck_pending()
                self.notify(f"Mod: <b>{policy.MODES[m]}</b>" + (f"\n🤖 Bekleyenlerden {n} haber kurala uyduğu için yayınlandı."
                                                                 if n else ""), silent=True)
            else:
                m = policy.current_mode(self.cfg, self.state)
                self.notify(f"Şu anki mod: <b>{policy.MODES[m]}</b>\n"
                            f"<code>/mod kural</code> — 3+ kaynakta çıkan geniş kitleli / büyük marka haberleri otomatik\n"
                            f"<code>/mod manuel</code> — her haber sana sorulur\n"
                            f"<code>/mod tam</code> — hiçbir şey sorulmaz; şüpheli haberler yayınlanmaz", silent=True)
        elif cmd == "duraklat":
            self.state["paused"] = True
            self.notify("⏸ Duraklatıldı. Toplama ve otomatik yayın durdu. Devam için /devam", silent=True)
        elif cmd == "devam":
            self.state["paused"] = False
            self.notify("▶️ Devam ediyor.", silent=True)
        elif cmd == "topla":
            self.force_collect = True
            self.notify("🔎 Kaynaklar taranıyor…", silent=True)
        elif cmd == "bekleyen":
            pend = self.store.drafts("pending")
            if not pend:
                self.notify("Bekleyen haber yok. 🎉", silent=True)
            else:
                lines = [f"🟡 <b>{len(pend)} haber onay bekliyor</b>"]
                for d in pend[:20]:
                    lines.append(f"• {esc(clip(d['title'], 90))} <i>({hours_since(d['created_at']):.0f} sa)</i>")
                self.notify("\n".join(lines), silent=True)
        elif cmd == "kaynaklar":
            self.notify(self.sources_text(), silent=True)
        elif cmd in ("secki", "seçki"):
            self.notify(self.edit_text(), silent=True)
        elif cmd in ("manset", "manşet"):
            res = self.tg.send_message(self.chat_id, self._manset_text(), keyboard=self._manset_keyboard(), silent=True)
            if isinstance(res, dict) and res.get("message_id"):
                self.state["manset_mid"] = res["message_id"]
        elif cmd == "rapor":
            self.notify(self.weekly_report_text(), silent=True)
        elif cmd == "instagram":
            if arg in ("kapat", "durdur"):
                self.state["ig_off"] = True
                self.notify("⏸ Instagram paylaşımları durdu. Sıradakiler bekliyor. Açmak için <code>/instagram ac</code>", silent=True)
            elif arg in ("ac", "aç", "baslat", "başlat"):
                self.state["ig_off"] = False
                self.notify("▶️ Instagram paylaşımları açık.", silent=True)
            elif arg in ("dene", "test", "son"):
                self.notify(self.ig_try_latest(), silent=True)
            else:
                self.notify(self.instagram_status(), silent=True)
        else:
            self.notify("Bilinmeyen komut. /yardim", silent=True)

    def _cost(self, c: dict) -> float:
        return c.get("cost_usd", 0) + c.get("images", 0) * float(self.cfg.get("images", "cost_per_image", 0.035))

    def edit_text(self) -> str:
        """/secki: yayın yönetmeninin son kararları."""
        lg = self.state.get("edit_log") or []
        if not lg:
            return "Henüz karar yok."
        icon = {"publish": "✅", "update": "🔄", "merge": "➕", "skip": "⏭", "hold": "⏳"}
        label = {"publish": "yazılıyor", "update": "güncelleme", "merge": "kaynak eklendi", "skip": "elendi", "hold": "bekliyor"}
        lines = ["🧭 <b>Yayın yönetmeni — son kararlar</b>"]
        for x in reversed(lg[-20:]):
            why = f" — {esc(x['reason'])}" if x.get("reason") else ""
            lines.append(f"{icon.get(x['action'], '•')} <b>{x.get('score', 0)}</b>/10 {esc(clip(x.get('topic', ''), 70))} "
                         f"<i>({label.get(x['action'], x['action'])}{why})</i>")
        today = [x for x in lg if (x.get("t") or "")[:10] == iso(now_utc())[:10]]
        if today:
            n = {k: sum(1 for x in today if x["action"] == k) for k in ("publish", "update", "skip")}
            lines.append(f"\nBugün: {n['publish']} seçildi, {n['update']} güncelleme, {n['skip']} elendi")
        return "\n".join(lines)

    def status_text(self) -> str:
        t = self.today()
        c = self.state.get("day_counts", {}).get(t, {})
        n, rate = policy.global_rate(self.cfg, self.stats)
        mode = policy.MODES[policy.current_mode(self.cfg, self.state)]
        drafts = self.store.drafts("pending")
        pend = len(drafts)
        waiting = sum(1 for d in drafts if d.get("policy_tier") == "wait")
        until = policy.auto_paused_until(self.cfg, self.stats)
        bad = [k for k, v in self.state.get("source_health", {}).items() if v.get("fails", 0) >= 3]
        lines = [
            f"📊 <b>Durum</b> — {esc(tr_date(now_utc(), self.cfg.tz))}",
            f"Mod: <b>{mode}</b>{' · ⏸ DURAKLATILDI' if self.state.get('paused') else ''}",
            f"Bugün: {c.get('published', 0)} yayın ({c.get('auto', 0)} otomatik, {c.get('approved', 0)} onayla), "
            f"{c.get('rejected', 0)} ret, {c.get('drafts', 0)} taslak",
            f"Onay bekleyen: {pend} ({waiting} tanesi 3. kaynağı bekliyor) · Yazılmak için sırada: "
            f"{len(self.state.get('queue') or [])}",
            (f"Tam otonom: yönetmenin seçtiği haberler sorulmadan yayınlanır; şüpheli olanlar yayınlanmaz "
             f"(bugün {c.get('dropped', 0)}). Kaldırdıkların yönetmene örnek olur."
             if policy.current_mode(self.cfg, self.state) == "tam"
             else "Her haber sana soruluyor." if policy.current_mode(self.cfg, self.state) == "manuel"
             else f"⏸ Otomatik yayın {esc(tr_date(until, self.cfg.tz))} tarihine kadar durdu (/mod kural ile aç)" if until
             else f"Otomatik yayın kuralı: en az {policy.min_sources(self.cfg)} farklı kaynak + geniş kitle ya da büyük marka"),
            f"Son {n} kararında onay oranın: %{rate * 100:.0f}",
            f"Toplam yayın: {len(self.store.posts())}",
            f"Bugünkü tahmini maliyet: ${self._cost(c):.2f} ({c.get('images', 0)} görsel)",
            f"Son tarama: {esc(tr_date(self.state.get('last_collect'), self.cfg.tz)) or '—'}",
            f"Site: {esc(self.cfg.site_url)}",
        ]
        if self.cfg.instagram_token:
            q = len(self.state.get("ig_queue") or [])
            lines.append(f"Instagram: {c.get('instagram', 0)} paylaşım · sırada {q}"
                         f"{' · ⏸ kapalı' if self.state.get('ig_off') else ''}")
        if bad:
            lines.append("⚠️ Okunamayan kaynaklar: " + esc(", ".join(bad)))
        return "\n".join(lines)

    def sources_text(self) -> str:
        names = [s["name"] for s in self.cfg.sources]
        health = self.state.get("source_health", {})
        broken = [n for n in names if health.get(n, {}).get("fails", 0) >= 3]
        lines = [f"📡 <b>{len(names)} kaynak</b> · {len(names) - len(broken)} okunuyor"
                 + (f" · ⚠️ okunamayan: {esc(', '.join(broken))}" if broken else ""),
                 "", "🧭 <b>Kararların</b> (kaynak başına onay oranı; bilgi amaçlı, otomatik yayını etkilemez)"]
        rows = []
        for name in names:
            n, rate = policy.source_rate(self.stats, name)
            if n:
                rows.append((-n, f"▫️ {esc(name)}: {n} karar, %{rate * 100:.0f} onay"))
        lines += [r[1] for r in sorted(rows)[:40]] or ["Henüz karar yok."]
        lines.append(f"\nOtomatik yayın kaynağa değil habere bakar: en az {policy.min_sources(self.cfg)} farklı kaynakta "
                     f"çıkan, geniş kitleli ya da büyük markalı haberler.")
        return "\n".join(lines)[:4000]

    # ── bekleyen taslakları kurala göre yeniden değerlendir ─────────────
    def recheck_pending(self) -> int:
        """Onay bekleyen taslaklara yeni kaynak eklendiyse (ya da mod / fren değiştiyse) kuralı yeniden uygula:
        3. kaynağa ulaşan geniş kitleli haber kendiliğinden yayınlanır; Telegram'daki mesajı güncellenir."""
        if self.state.get("paused"):
            return 0
        done = 0
        for d in self.store.drafts("pending"):
            old = (d.get("policy_tier"), d.get("policy_reason"))
            decision, reason = policy.decide(self.cfg, self.state, self.stats, d)
            d["policy_reason"] = reason
            if decision == "drop":
                self._drop(d, reason)
                continue
            if decision == "auto":
                try:
                    if self._auto_promote(d):
                        done += 1
                except Exception as e:  # noqa: BLE001
                    log.exception("Bekleyen taslak otomatik yayınlanamadı (%s): %s", d.get("id"), e)
                continue
            if old != (d.get("policy_tier"), reason):
                self.store.save_draft(d)
                self._update_preview(d, "pending")
        if done:
            log.info("Bekleyen %d taslak kurala uyduğu için otomatik yayınlandı", done)
        return done

    def _auto_promote(self, d: dict) -> bool:
        d["auto_late"] = True
        log.info("Taslak %s sonradan kurala uydu → otomatik (%s)", d["id"], d.get("policy_reason"))
        if d.get("update_of"):
            new = self.apply_update(d)
            if not new:
                self.store.archive_draft(d, "expired")
                return False
            self._update_preview({**d, "slug": new["slug"], "path": self.cfg.post_path(new)}, "updated")
            return True
        post = self.publish(d, auto=True)
        self.store.bump(self.today(), "auto_late")
        self._update_preview(post, "auto")
        self._send_social(post)
        return True

    # ── bakım ───────────────────────────────────────────────
    def expire(self) -> None:
        st = self.store
        limit = self.cfg.get("editorial", "pending_expire_hours", 36)
        for d in st.drafts():
            if d.get("status") == "pending" and hours_since(d.get("created_at")) > limit:
                self._update_preview(d, "expired")
                st.bump(self.today(), "expired")
                st.archive_draft(d, "expired")
            elif d.get("status") == "rejected" and hours_since(d.get("rejected_at")) > 24:
                st.archive_draft(d, "rejected")

    URL_V = 1

    def migrate_urls(self) -> None:
        """Tek seferlik: otomotiv kategorisi ve yeni adres yapısı (kategori/yıl/ay/slug).

        Araba haberleri otomotive taşınır; her habere kalıcı adres yazılır, eski /haber/slug/ adresi yeni adrese yönlenir."""
        st = self.state
        if st.get("url_v") == self.URL_V:
            return
        moved = 0
        for p in self.store.posts():
            if p.get("category") in ("teknoloji", "inovasyon") and is_car_story(p):
                p["category"] = "otomotiv"
                moved += 1
            if not p.get("path"):
                p["path"] = self.cfg.post_path(p)
                self.queue_indexnow(self.cfg.post_url(p))
            self.store.save_post(p)
        for d in self.store.drafts("pending"):
            if d.get("category") in ("teknoloji", "inovasyon") and is_car_story(d):
                d["category"] = "otomotiv"
                self.store.save_draft(d)
        st["url_v"] = self.URL_V
        self.store.site_dirty = True
        log.info("Yeni adres yapısı: tüm haberlere kalıcı adres yazıldı, %d haber otomotive taşındı", moved)

    def more_photos(self, per_run: int = 3) -> None:
        """Tek seferlik: son 6 habere daha çok fotoğraf (haberin içine paragraf paragraf yerleşir)."""
        if self.cfg.mock or self.cfg.fixtures_dir or not self.cfg.get("images", "photos", True):
            return
        done = self.state.setdefault("more_photos", [])
        if len(done) >= 6:
            return
        for p in self.store.posts()[:6]:
            if p["id"] in done or per_run <= 0:
                continue
            done.append(p["id"])
            per_run -= 1
            if p.get("photos_removed") or (p.get("image") or {}).get("source") == "ai":
                continue
            before = len(p.get("photos") or [])
            try:
                got = photos.gather(p.get("sources") or [], limit=int(self.cfg.get("images", "photo_limit", 16) or 16),
                                    per_source=int(self.cfg.get("images", "photos_per_source", 12) or 12),
                                    skip_cover=self._no_cover_sources(), entities=self._photo_names(p))
            except Exception as e:  # noqa: BLE001
                log.warning("Fotoğraflar alınamadı (%s): %s", p["id"], e)
                continue
            if len(got) <= before:          # yeni fotoğraf yoksa mevcutlar korunur
                continue
            if self._attach_photos(p, draft=False, got=got):
                log.info("Daha çok fotoğraf: %s (%d → %d)", p["id"], before, len(p["photos"]))
                self.store.save_post(p)

    def reselect_pending(self) -> None:
        """Seçki ölçütleri değişince (tek seferlik): onay bekleyen yığını yeni ölçütlerle yeniden elden geçir;
        geniş okur kitlesine hitap etmeyenler "seçki dışı" olarak arşivlenir."""
        st = self.state
        if st.get("reselect_v") == RESELECT_V or not self.llm:
            return
        pend = [d for d in self.store.drafts("pending") if not d.get("update_of")]
        if len(pend) <= 5 or int(st.get("reselect_try", 0)) >= 3:
            st["reselect_v"] = RESELECT_V
            return
        st["reselect_try"] = int(st.get("reselect_try", 0)) + 1
        cfg = self.cfg
        min_score = int(cfg.get("editorial", "min_must_read", 8))
        covered = [c for c in self._covered(48) if c["status"] != "pending"]
        scores: dict[str, tuple[str, int, str]] = {}
        for i in range(0, len(pend), 45):
            chunk = pend[i:i + 45]
            cands = [{"cid": f"c{n + 1}", "category": d.get("category", ""), "importance": d.get("importance", 0),
                      "entities": list(d.get("entities") or (d.get("tags") or [])[:2]), "topic": d.get("title", ""),
                      "dup": "", "headlines": [clip(d.get("summary", ""), 200)]} for n, d in enumerate(chunk)]
            try:
                out = self.llm.json(cfg.get("ai", "editor_model", None) or cfg.get("ai", "writer_model", "gemini-flash-latest"),
                                    edit_system(self.brand, min_score, self._confirmed_only),
                                    edit_user(local(now_utc(), cfg.tz).strftime("%Y-%m-%d %H:%M"), len(chunk), covered[:90], cands), EDIT_SCHEMA, max_tokens=8000)
            except LLMError as e:
                log.warning("Bekleyen taslaklar yeniden seçilemedi (sonra denenecek): %s", str(e)[:160])
                return
            for x in out.get("decisions") or []:
                cid = str(x.get("cid") or "")
                if cid.startswith("c") and cid[1:].isdigit() and 0 < int(cid[1:]) <= len(chunk):
                    try:
                        mr = max(0, min(10, int(x.get("must_read") or 0)))
                    except (TypeError, ValueError):
                        mr = 0
                    scores[chunk[int(cid[1:]) - 1]["id"]] = (str(x.get("action") or ""), mr, clip(str(x.get("reason") or ""), 120))
        good = sorted((d for d in pend if d["id"] in scores and scores[d["id"]][0] in ("publish", "hold")
                       and scores[d["id"]][1] >= min_score), key=lambda d: -scores[d["id"]][1])
        keep = {d["id"] for d in good} | {d["id"] for d in pend if d["id"] not in scores}   # adet sınırı yok: eşiği geçen kalır
        culled = 0
        for d in pend:
            if d["id"] in keep:
                continue
            act, mr, why = scores[d["id"]]
            d["editor_note"] = clip(f"Seçki dışı: {why or f'önem {mr}/10'}", 140)
            self._update_preview(d, "culled")
            self.store.bump(self.today(), "culled")
            self.store.archive_draft(d, "expired")
            self._edit_log({"story": {"topic": d.get("title", "")}}, "skip",
                           {"must_read": mr, "reason": "yığın temizliği: " + why})
            culled += 1
            if not cfg.mock:
                time.sleep(0.4)   # Telegram hız sınırı
        st["reselect_v"] = RESELECT_V
        log.info("Bekleyen taslaklar yeni ölçütlerle elden geçirildi: %d kaldı, %d seçki dışı", len(pend) - culled, culled)
        if culled:
            self.notify(f"🧹 <b>Seçki daraltıldı</b>\nOnay bekleyen {len(pend)} haberden geniş okura hitap etmeyen {culled} "
                        f"tanesi elendi; {len(pend) - culled} haber onayında.", silent=True)

    # ── ARAMA MOTORLARI ─────────────────────────────────────
    def queue_indexnow(self, url: str) -> None:
        q = self.state.setdefault("indexnow_queue", [])
        if url not in q:
            q.append(url)

    def flush_indexnow(self) -> None:
        """Önceki turda yayınlanan adresleri Bing/Yandex'e bildir (IndexNow). Site o arada yayına girmiş olur."""
        q = self.state.get("indexnow_queue") or []
        if not q or self.cfg.mock or not (self.cfg.raw.get("seo") or {}).get("indexnow", True):
            return
        site = self.cfg.site_url
        if "localhost" in site:
            return
        key = indexnow_key(site)
        urls = list(dict.fromkeys(q + [site + "/"]))[:500]
        try:
            r = requests.post("https://api.indexnow.org/indexnow", timeout=20, json={
                "host": urlsplit(site).netloc, "key": key, "keyLocation": f"{site}/{key}.txt", "urlList": urls})
            log.info("IndexNow: %d adres bildirildi (HTTP %s)", len(urls), r.status_code)
            if r.status_code < 300 or r.status_code in (400, 403, 422):
                self.state["indexnow_queue"] = []
        except requests.RequestException as e:
            log.warning("IndexNow bildirimi başarısız: %s", e)

    # ── SÜREKLİ GÜNCEL REHBERLER ────────────────────────────
    def guides_tick(self) -> bool:
        """Rehberler (/rehber/…): ilgili yeni bir haber yayımlanınca (en sık min_hours_between saatte bir) yeniden
        yazılır. Bir turda en fazla bir rehber. Rakam doğrulamasından geçmeyen sürüm yayımlanmaz."""
        specs = guidesmod.guide_list(self.cfg)
        if not specs or not self.llm:
            return False
        gc = self.cfg.raw.get("guides") or {}
        lookback = float(gc.get("lookback_days", 75) or 75)
        limit = int(gc.get("max_posts", 14) or 14)
        gap = float(gc.get("min_hours_between", 24) or 24)
        posts = self.store.posts()   # related_posts lookback_days'te durur (eskiden ilk 1000 haberle sınırlıydı: 75 gün yerine ~27)
        tried = self.state.setdefault("guide_tried", {})
        wait = self.state.setdefault("guide_wait", {})
        for spec in specs:
            if hours_since(wait.get(spec["slug"])) < 3:
                continue        # az önce hata verdi (ör. yapay zeka kotası): bu arada sıradaki rehberler yazılsın
            rel = guidesmod.related_posts(spec, posts, float(spec.get("lookback_days") or lookback),
                                          int(spec.get("max_posts") or limit))
            if len(rel) < int(spec.get("min_posts") or gc.get("min_posts") or 2):
                continue
            sig = guidesmod.signature(rel)
            old = read_json(guidesmod.guide_path(self.cfg, spec["slug"]), None)
            if (old and old.get("sig") == sig) or tried.get(spec["slug"]) == sig:
                continue        # yeni bilgi yok ya da bu haberlerle denendi, olmadı: yeni haber gelince tekrar
            if old and hours_since(old.get("updated_at")) < gap:
                continue
            if old and spec.get("carry") and not any(
                    (p.get("refreshed_at") or p.get("published_at") or "") > (old.get("updated_at") or "") for p in rel):
                continue        # eskiyen haber listeden düştü diye elle doğrulanmış rehber yeniden yazılmaz
            try:
                return self._write_guide(spec, rel, old, sig)
            except Exception as e:  # noqa: BLE001
                log.exception("Rehber hatası (%s): %s", spec["slug"], e)
                self._guide_failed(spec["slug"], f"{type(e).__name__}: {e}")
                return False
        return False

    def _guide_failed(self, slug: str, err: str) -> None:
        """Hata veren rehber 3 saat bekler (diğerlerini tıkamasın); son hata durum dosyasında görünür."""
        self.state.setdefault("guide_wait", {})[slug] = iso(now_utc())
        self.state["guide_err"] = {"slug": slug, "at": iso(now_utc()), "err": clip(err, 300)}

    def _write_guide(self, spec: dict, rel: list[dict], old: dict | None, sig: list[str]) -> bool:
        cfg = self.cfg
        user = guidesmod.guide_user(spec, rel, self.today(), cfg.tz, old)
        carry = bool(spec.get("carry") and old and old.get("body"))     # elle doğrulanmış önceki sürüm de dayanak sayılır
        base = rel + ([{"title": old.get("summary", ""), "body": old["body"] + " " +
                        " ".join(f"{f.get('q')} {f.get('a')}" for f in old.get("faq") or [])}] if carry else [])
        for attempt in range(2):
            try:
                out = self.llm.json(cfg.get("ai", "writer_model", "claude-sonnet-5"), guidesmod.guide_system(self.brand),
                                    user, guidesmod.GUIDE_SCHEMA, max_tokens=12000,
                                    effort=cfg.get("ai", "writer_effort", "medium"))
            except LLMError as e:
                log.warning("Rehber yazılamadı (%s): %s", spec["slug"], str(e)[:160])
                self._guide_failed(spec["slug"], str(e))
                return False
            body = (out.get("body") or "").strip()
            faq = [{"q": clip(str(f.get("q", "")).strip(), 160), "a": clip(str(f.get("a", "")).strip(), 400)}
                   for f in (out.get("faq") or []) if f.get("q") and f.get("a")][:6]
            summary = clip((out.get("summary") or "").strip(), 280)
            bad = guidesmod.unsupported_numbers(" ".join([body, summary, out.get("seo_title") or "",
                                                          out.get("meta_description") or ""]
                                                         + [f"{f['q']} {f['a']}" for f in faq]), base)
            if not bad or attempt:
                break
            # bir kez düzelttir: rakamı haberdeki yazımıyla ver ya da çıkar (hesaplama, dönüştürme yok)
            user += ("\n\nCORRECTION: your previous draft contained numbers that do not appear in the RELATED ARTICLES "
                     f"with the same digits: {', '.join(bad[:12])}. Write every number exactly as it is written in the "
                     "articles, or leave it out. Do not compute, convert or round. Return the full guide again.")
        if carry and len(body) < 0.8 * len(old["body"]):
            bad = bad or ["önceki tablolar eksik"]
        if bad or len(body.split()) < 120:
            self.state.setdefault("guide_tried", {})[spec["slug"]] = sig
            log.warning("Rehber yayımlanmadı (%s): %s", spec["slug"],
                        f"haberlerde geçmeyen rakam: {', '.join(bad[:8])}" if bad else "metin çok kısa")
            return False
        now = iso(now_utc())
        ids = {p["id"] for p in rel}
        used = [i for i in dict.fromkeys(out.get("used") or []) if i in ids] or [p["id"] for p in rel]
        hist = [{"at": now, "note": clip((out.get("changes") or "").strip() or ("İlk sürüm." if not old else
                                                                                 "Yeni haberlerle güncellendi."), 200)}]
        hist += list((old or {}).get("history") or [])
        g = {"slug": spec["slug"], "title": spec["title"], "h1": spec.get("h1") or spec["title"],
             "category": spec.get("category") or DEFAULT_CATEGORY,
             "seo_title": clip((out.get("seo_title") or "").strip() or spec["title"], 70),
             "meta_description": clip((out.get("meta_description") or "").strip() or summary, 160),
             "summary": summary, "body": body, "faq": faq, "based_on": used, "sig": sig,
             "created_at": (old or {}).get("created_at") or now, "updated_at": now, "history": hist[:12]}
        if carry and old.get("checked"):
            g["checked"] = old["checked"]
        guidesmod.save_guide(cfg, g)
        self.state.get("guide_tried", {}).pop(spec["slug"], None)
        self.state.get("guide_wait", {}).pop(spec["slug"], None)
        self.store.site_dirty = True
        url = f"{cfg.site_url}/rehber/{spec['slug']}/"
        self.queue_indexnow(url)
        log.info("Rehber %s: %s", "güncellendi" if old else "yayımlandı", spec["slug"])
        self.notify(f"📘 <b>Rehber {'güncellendi' if old else 'yayında'}</b>: {esc(g['h1'])}\n{esc(hist[0]['note'])}\n{url}",
                    silent=True)
        return True

    def backfill_seo(self, limit: int = 3) -> None:
        """SEO bilgisi olmayan eski haberlere (metnine dokunmadan) arama başlığı ve açıklaması ekle."""
        if not self.llm:
            return
        todo = [p for p in self.store.posts() if not p.get("seo_title") and not p.get("seo_skip")][:limit]
        for p in todo:
            try:
                out = self.llm.json(self.cfg.get("ai", "triage_model", "gemini-flash-lite-latest"),
                                    seo_system(self.brand), seo_user(p), SEO_SCHEMA, max_tokens=2000)
            except LLMError as e:
                log.warning("SEO bilgisi üretilemedi (%s): %s", p["id"], e)
                p["seo_tries"] = int(p.get("seo_tries", 0)) + 1
                if p["seo_tries"] >= 3:
                    p["seo_skip"] = True
                self.store.save_post(p)
                return
            p["focus_keyword"] = clip((out.get("focus_keyword") or "").strip(), 60)
            p["seo_title"] = clip((out.get("seo_title") or "").strip().rstrip("."), 62) or p.get("short_title") or p["title"]
            p["meta_description"] = clip((out.get("meta_description") or "").strip(), 170)
            p["image_alt"] = clip((out.get("image_alt") or "").strip(), 125)
            tags = [clip(t, 30) for t in (out.get("tags") or []) if t and t.strip()][:6]
            if len(tags) >= 2:
                p["tags"] = tags
            self.store.save_post(p)
            self.store.site_dirty = True
            self.queue_indexnow(self.cfg.post_url(p))
            log.info("SEO bilgisi eklendi: %s → %s", p["id"], p["seo_title"])

    def refresh_covers(self, limit: int = 30) -> None:
        """Kapak tasarımı değişince yayındaki haberlerin görsellerini yeniden üret (yapay zeka görsellerine dokunmaz)."""
        if (self.cfg.get("images", "style", "kapak") or "kapak") != "kapak":
            return
        todo = [p for p in self.store.posts()
                if (p.get("image") or {}).get("source") in ("cover", "fallback", None)
                and (p.get("image") or {}).get("cover_v") != COVER_VERSION and self._cover_ready(p)][:limit]
        for p in todo:
            try:
                p["image"] = {**self.vis.make_hero(p, self.store.post_image(p["id"])), "cover_v": COVER_VERSION}
                self._make_og(p)
                self.store.save_post(p)
            except Exception as e:  # noqa: BLE001
                log.warning("Kapak yenilenemedi (%s): %s", p["id"], e)
                return
        if todo:
            log.info("Kapak yenilendi: %d haber", len(todo))

    def maybe_summary(self) -> None:
        now_l = local(now_utc(), self.cfg.tz)
        hour = self.cfg.get("schedule", "daily_summary_hour", 21)
        t = self.today()
        if hour is None or now_l.hour < hour or self.state.get("last_summary_date") == t:
            return
        self.state["last_summary_date"] = t
        c = self.state.get("day_counts", {}).get(t, {})
        if not any(c.get(k) for k in ("drafts", "published")):
            return
        text = (f"🌙 <b>Günün özeti</b>\n"
                f"Yayın: {c.get('published', 0)} ({c.get('auto', 0)} otomatik"
                f"{f', {x} tanesi sonradan 3. kaynak gelince' if (x := c.get('auto_late', 0)) else ''}, "
                f"{c.get('approved', 0)} senin onayınla)\n"
                f"Güncellenen haber: {c.get('updated', 0)}\n"
                f"Ret: {c.get('rejected', 0)} · Süresi dolan: {c.get('expired', 0)} · Kaldırılan: {c.get('removed', 0)}\n"
                + (f"Şüpheli olduğu için yayınlanmayan: {c['dropped']}\n" if c.get("dropped") else "") +
                f"Seçki: {sum(1 for x in self.state.get('edit_log') or [] if (x.get('t') or '')[:10] == iso(now_utc())[:10] and x['action'] == 'skip')} "
                f"aday elendi (/secki)\n"
                f"Instagram: {c.get('instagram', 0)} paylaşım\n"
                f"Tahmini maliyet: ${self._cost(c):.2f} ({c.get('images', 0)} yapay zeka görseli)\n"
                f"Mod: {policy.MODES[policy.current_mode(self.cfg, self.state)]}")
        self.notify(text, silent=True)

    # ── haftalık rapor ──────────────────────────────────────
    def _path_titles(self) -> dict[str, str]:
        """Sitedeki adres → başlık (raporda en çok okunanlar için)."""
        out = {"/": "Ana sayfa", "/haberler/": "Tüm haberler", "/rehber/": "Rehberler", "/ara/": "Arama",
               "/hakkinda/": "Hakkında", "/instagram/": "Instagram sayfası"}
        for k in CATEGORIES:
            out[f"/{k}/"] = f"{category_label(k)} (kategori)"
        for p in self.store.posts():
            out[f"/{self.cfg.post_path(p)}/"] = p.get("title", "")
            for old in p.get("old_paths") or []:
                out.setdefault(f"/{old.strip('/')}/", p.get("title", ""))
        for g in guidesmod.load_guides(self.cfg):
            out[f"/rehber/{g['slug']}/"] = f"Rehber: {g.get('h1') or g.get('title')}"
        return out

    def weekly_report_text(self) -> str:
        cfg = self.cfg
        rc = cfg.raw.get("report") or {}
        a, b = reportmod.week_range(local(now_utc(), cfg.tz).date())
        lines = [f"📊 <b>Haftalık rapor</b> · {reportmod.span(a, b)}", ""]
        tok = reportmod.cf_token()
        if tok and rc.get("cf_account_id") and rc.get("cf_site_tag"):
            try:
                cf = reportmod.fetch_cf(tok, str(rc["cf_account_id"]), str(rc["cf_site_tag"]), a, b)
                host = urlsplit(cfg.site_url).netloc.lower().removeprefix("www.")
                lines += reportmod.readers_block(cf, self._path_titles(), host, esc) + [""]
            except reportmod.ReportError as e:
                lines += [f"👥 Okur verisi alınamadı: {esc(str(e))}", ""]
        else:
            lines += ["👥 Okur verisi için Cloudflare anahtarı (CLOUDFLARE_API_TOKEN) tanımlı değil.", ""]
        if rc.get("gsc_site"):
            try:
                sa = reportmod.gsc_credentials()
                if sa:
                    g = reportmod.fetch_gsc(sa, str(rc["gsc_site"]), a, b)
                    lines += reportmod.search_block(g, self._path_titles(), cfg.site_url, esc) + [""]
            except reportmod.ReportError as e:
                lines += [f"🔎 Google arama verisi alınamadı: {esc(str(e))}", ""]

        def in_week(ts) -> bool:
            d = local(ts, cfg.tz)
            return bool(d) and a <= d.date() <= b
        posts = self.store.posts()
        pub = [p for p in posts if in_week(p.get("published_at"))]
        dc = self.state.get("day_counts") or {}
        upd = sum(int((dc.get((a + timedelta(days=i)).isoformat()) or {}).get("updated", 0)) for i in range(7))
        cats: dict[str, int] = {}
        for p in pub:
            cats[category_label(p.get("category", DEFAULT_CATEGORY))] = cats.get(category_label(p.get("category", DEFAULT_CATEGORY)), 0) + 1
        guides = guidesmod.load_guides(cfg)
        g_upd = sum(1 for g in guides for h in g.get("history") or [] if in_week(h.get("at")))
        ig = [x for x in self.state.get("ig_done") or [] if in_week(x.get("at"))]
        ig_posts = sum(1 for x in ig if x.get("format", "post") == "post")
        lines += ["<b>📰 Yayın</b>",
                  f"Yeni haber: <b>{len(pub)}</b>" + (f" ({', '.join(f'{k} {v}' for k, v in sorted(cats.items(), key=lambda t: -t[1])[:5])})"
                                                      if cats else ""),
                  f"Güncellenen haber: {upd}",
                  f"Rehber: {len(guides)} sayfa, bu hafta {g_upd} güncelleme",
                  f"Instagram: {ig_posts} gönderi, {len(ig)} hikâye"]
        return "\n".join(lines).strip()

    def maybe_weekly_report(self) -> None:
        """Her hafta (ayarlardaki gün ve saatte) bir kez rapor gönder."""
        rc = self.cfg.raw.get("report") or {}
        if not rc.get("weekly", True) or not self.tg or not self.chat_id:
            return
        now_l = local(now_utc(), self.cfg.tz)
        if now_l.weekday() != int(rc.get("weekday", 0)) or now_l.hour < int(rc.get("hour", 9)):
            return
        key = now_l.date().isoformat()
        if self.state.get("last_weekly") == key:
            return
        self.state["last_weekly"] = key
        try:
            text = self.weekly_report_text()
        except Exception as e:  # noqa: BLE001
            log.exception("Haftalık rapor hazırlanamadı: %s", e)
            return
        self.notify(text, silent=True)

    def listen(self, seconds: int) -> None:
        if not self.tg or seconds <= 0 or self.cfg.mock:
            return
        deadline = time.time() + seconds
        while time.time() < deadline - 3:
            if not self._should_listen():
                break
            self.process_updates(timeout=int(min(25, deadline - time.time())))
            if self.force_collect and not self.state.get("paused"):
                self.force_collect = False
                self.collect()

    def _should_listen(self) -> bool:
        """Telegram'ı her turda canlı dinle (gece de): düğmeler beklemeden işlensin."""
        return True

    # ── 5) INSTAGRAM ────────────────────────────────────────
    def _ig_cfg(self, key: str, default):
        return self.cfg.get("social", key, default)

    @property
    def ig_provider(self) -> str:
        """Paylaşım yolu: "zernio" ya da "meta". Ayarda "auto" ise anahtarın biçiminden anlaşılır."""
        p = str(self._ig_cfg("instagram_provider", "auto") or "auto").strip().lower()
        if p in ("zernio", "meta"):
            return p
        return "meta" if is_meta_token(self.cfg.instagram_token) else "zernio"

    @property
    def ig_enabled(self) -> bool:
        return self.cfg.instagram_auto and not self.state.get("ig_off")

    def _ig_kinds(self) -> list[str]:
        return list(self.vis.CAROUSEL) if self.vis.summary_style else ["post"]

    def _ig_urls(self, post: dict) -> dict:
        base = f"{self.cfg.site_url}/ig/{post['id']}"
        return {k: f"{base}-{k}.jpg" for k in self._ig_kinds() + ["story"]}

    def _ig_msg(self, it: dict, text: str, keyboard=None) -> None:
        if not (self.tg and self.chat_id):
            return
        if it.get("mid"):
            self.tg.edit_text(self.chat_id, it["mid"], text, keyboard)
        else:
            try:
                it["mid"] = self.tg.send_message(self.chat_id, text, keyboard, silent=True).get("message_id")
            except TelegramError as e:
                log.warning("Instagram bildirimi gönderilemedi: %s", e)

    def ig_enqueue(self, post: dict, mid: int | None = None, fmt: str = "post", note: str = "") -> bool:
        """Haberi Instagram sırasına ekler (kartlar site yayınlanırken _site/ig/ altına konur).
        fmt: "post" (kalıcı gönderi + aynı haberin hikâyesi) ya da "story" (yalnızca hikâye)."""
        q = self.state.setdefault("ig_queue", [])
        done = {x.get("id") for x in self.state.get("ig_done") or []}
        if post["id"] in done or any(x["id"] == post["id"] for x in q):
            return False
        it = {"id": post["id"], "queued_at": iso(now_utc()), "tries": 0, "format": fmt if fmt in IG_FORMATS else "post"}
        if note:
            it["note"] = clip(note, 300)
        if mid:
            it["mid"] = mid
        q.append(it)
        self.store.site_dirty = True
        self._ig_msg(it, *self._ig_queue_msg(post, it))
        return True

    def _ig_queue_msg(self, post: dict, it: dict) -> tuple[str, list]:
        """Sıradaki haberin Telegram mesajı: biçim, masanın gerekçesi, değiştir / paylaşma düğmeleri."""
        fmt = it.get("format", "post")
        where = "" if not self.state.get("ig_off") else " (Instagram şu an kapalı: /instagram ac)"
        vc = it.get("vcheck") or {}
        if it.get("vok") and vc.get("skipped"):
            vline = "\n🖼️ Görsel kontrolü senin onayınla atlandı"
        elif it.get("vok") and vc:
            look = f", {IG_VARIANTS[it['variant']]}" if it.get("variant") in IG_VARIANTS and it["variant"] != "auto" else ""
            vline = f"\n🖼️ Görsel kontrolü geçti ({vc.get('score')}/10{look})"
        elif self._ig_cfg("instagram_visual_check", True):
            vline = "\n🖼️ Görseller hazırlanınca görsel yönetmen kontrol edecek"
        else:
            vline = ""
        text = (f"📸 <b>Instagram: {IG_FORMATS[fmt]}</b>{where}\n{esc(post['title'])}"
                f"{chr(10) + '<i>' + esc(it['note']) + '</i>' if it.get('note') else ''}{vline}\n"
                f"<i>Birkaç dakika içinde paylaşılacak.</i>")
        switch = ({"text": "Sadece hikâye", "callback_data": f"y:{post['id']}"} if fmt == "post"
                  else {"text": "⬆️ Gönderi yap", "callback_data": f"b:{post['id']}"})
        return text, [[{"text": "🚫 Paylaşma", "callback_data": f"x:{post['id']}"}, switch]]

    # ── sosyal medya masası ─────────────────────────────────
    def _ig_day(self) -> list[dict]:
        """Bugün Instagram için seçilen haberler (gönderi / hikâye); günlük sınırlar buna göre hesaplanır."""
        book = self.state.setdefault("ig_log", {})
        for k in sorted(book)[:-7]:          # son 7 gün yeter
            book.pop(k, None)
        return book.setdefault(self.today(), [])

    def ig_budget(self) -> tuple[int, int]:
        """Bugün kalan (gönderi, hikâye) hakkı. Her gönderinin hikâyesi de atıldığı için hikâye sayısına dahildir."""
        day = self._ig_day()
        posts = sum(1 for x in day if x.get("format") == "post")
        stories = len(day) if self._ig_cfg("instagram_story", True) else sum(x.get("format") == "story" for x in day)
        return (max(0, int(self._ig_cfg("instagram_daily_posts", 4) or 0) - posts),
                max(0, int(self._ig_cfg("instagram_daily_stories", 7) or 0) - stories))

    def ig_pace(self) -> tuple[int, int]:
        """Şu saate kadar kullanılabilecek toplam (gönderi, hikâye) sayısı. Günün bütün hakkı sabah harcanmasın: haklar
        güne yayılır (Aralık 2026: paylaşımların üçte biri sabah 8'deydi, akşam 19'dan sonra hiç yer kalmıyordu)."""
        h = local(now_utc(), self.cfg.tz)
        t = h.hour + h.minute / 60

        def upto(key: str, total: int) -> int:
            plan = self._ig_cfg(key, None)
            return sum(1 for x in plan if float(x) <= t) if plan else total
        return (upto("instagram_post_hours", int(self._ig_cfg("instagram_daily_posts", 4) or 0)),
                upto("instagram_story_hours", int(self._ig_cfg("instagram_daily_stories", 7) or 0)))

    @staticmethod
    def _ig_huge(post: dict) -> bool:
        """Saatini beklemeyen haber: günün en büyüğü (önem 9+ ve en az 6 ayrı yayın)."""
        return int(post.get("importance") or 0) >= 9 and outlet_count(post) >= 6

    def social_tick(self) -> None:
        """Paylaşım saati gelince son 14 saatin henüz paylaşılmamış haberlerinden en büyüğü masaya gelir (kaç yayının
        verdiği o ana kadar belli olduğu için seçim daha isabetli olur). Her turda en fazla bir paylaşım seçilir."""
        if (not self._ig_cfg("instagram_story_hours", None) or not self.ig_enabled or self.state.get("ig_off")
                or self.state.get("ig_queue")):
            return
        day = self._ig_day()
        posts_ok, stories_ok = self.ig_pace()
        used_p = sum(x.get("format") == "post" for x in day)
        used_s = sum(x.get("format") == "story" for x in day)
        if used_p >= posts_ok and used_s >= stories_ok:
            return
        cands = []
        for p in self.store.posts():
            if hours_since(p.get("published_at")) > 14:
                break
            if (p.get("social") or {}).get("format") == "later" and hot(p) >= 0:
                cands.append(p)
        for p in sorted(cands, key=lambda p: -hot(p))[:3]:
            if self.social_desk(p, forced=True) in IG_FORMATS:
                return

    def _social_fallback(self, post: dict, has_photo: bool) -> dict:
        """Yapay zeka yanıt vermezse kaba kural: çok büyük haber gönderi, büyük haber hikâye, gerisi paylaşılmaz."""
        appeal = int(post.get("appeal") or max(1, int(post.get("importance") or 6) - 1))
        imp = int(post.get("importance") or 0)
        fmt = "post" if appeal >= 9 and imp >= 9 and has_photo else "story" if appeal >= 8 else "none"
        return {"format": fmt, "score": appeal, "reason": "Yapay zeka yanıt vermedi; ilgi puanına göre karar verildi.",
                "votes": []}

    def social_desk(self, post: dict, forced: bool = False) -> str:
        """Sosyal medya masası (haber editörü, sosyal medya editörü, görsel yönetmen) yayınlanan haberi değerlendirir:
        "post" (kalıcı gönderi + hikâye), "story" (yalnızca hikâye) ya da "none". Günlük sınırlar ve alt puanlar kodda da
        uygulanır; seçilen haber Instagram sırasına girer."""
        posts_left, stories_left = self.ig_budget()
        if self._ig_cfg("instagram_story_hours", None) and not self._ig_huge(post):
            if not forced:       # sırasını bekler: paylaşım saatinde günün haberleri arasından seçilir (social_tick)
                post["social"] = {"format": "later", "score": 0, "votes": [], "at": iso(now_utc()),
                                  "reason": "Paylaşım saatinde diğer haberlerle birlikte değerlendirilecek."}
                self.store.save_post(post)
                return "later"
            day, (pp, ps) = self._ig_day(), self.ig_pace()
            posts_left = max(0, min(posts_left, pp - sum(x.get("format") == "post" for x in day)))
            stories_left = max(0, min(stories_left, ps - sum(x.get("format") == "story" for x in day)))
        ph = self.vis.best_photo(post)
        if not (stories_left or posts_left):
            out = {"format": "none", "score": 0, "reason": "Bugünkü Instagram sınırı doldu.", "votes": []}
        else:
            photo = (f"real photo from {ph.get('credit') or 'the source'} ({ph.get('w')}x{ph.get('h')})"
                     f"{', a screenshot/graphic' if ph.get('graphic') else ''}" if ph else "none (only a colored background)")
            outlets = len({s.get("name") for s in (post.get("sources") or []) + (post.get("coverage") or []) if s.get("name")})
            shared = [{"time": local(x.get("at"), self.cfg.tz).strftime("%H:%M") if x.get("at") else "",
                       "format": x.get("format"), "title": x.get("title", "")} for x in self._ig_day()]
            now_l = local(now_utc(), self.cfg.tz)
            out = None
            if self.llm:
                try:
                    out = self.llm.json(self.cfg.get("ai", "writer_model", "gemini-flash-latest"),
                                        social_system(self.brand, int(self._ig_cfg("instagram_daily_posts", 4) or 0),
                                                      int(self._ig_cfg("instagram_daily_stories", 7) or 0)),
                                        social_user(post, photo, outlets, shared, posts_left, stories_left,
                                                    now_l.strftime("%H:%M")),
                                        SOCIAL_SCHEMA, max_tokens=1500)
                except LLMError as e:
                    log.warning("Sosyal medya masası yanıt vermedi: %s", e)
            if not isinstance(out, dict) or out.get("format") not in ("post", "story", "none"):
                out = self._social_fallback(post, bool(ph))
        fmt, score = out.get("format"), int(out.get("score") or 0)
        post_min = int(self._ig_cfg("instagram_post_min", 8) or 0)
        story_min = int(self._ig_cfg("instagram_story_min", 7) or 0)
        imp = int(post.get("importance") or 0)
        real_photo = bool(ph) and not ph.get("graphic")
        note = ""
        if fmt == "post" and (not posts_left or score < post_min or not real_photo):
            fmt = "story"
        if fmt == "story" and (not stories_left or score < story_min):
            fmt = "none"
        elif fmt == "story" and score < 8 and imp < 8:
            # hikâye de seçkidir: geniş kitleyi ilgilendirmeyen, orta önemdeki haber (ör. az bilinen bir yazılımın
            # güvenlik sorunu, sürücü hatası, küçük uygulama uyarısı) paylaşılmaz
            fmt, note = "none", "Önem ve ilgi puanı hikâye için yetersiz."
        if fmt in IG_FORMATS and not real_photo and score < 9:
            # fotoğrafsız (yalnızca yazılı) ya da ekran görüntülü kart Instagram'da zayıf durur
            fmt, note = "none", "Gerçek fotoğrafı olmadığı için Instagram'a gönderilmedi."
        reason = clip(str(out.get("reason") or "").strip(), 300)
        if note:
            reason = clip(f"{note} {reason}".strip(), 300)
        votes = [{"role": v.get("role"), "format": v.get("format"), "score": v.get("score"),
                  "reason": clip(str(v.get("reason") or ""), 200)} for v in out.get("votes") or [] if isinstance(v, dict)]
        post["social"] = {"format": fmt, "score": score, "reason": reason, "votes": votes, "at": iso(now_utc())}
        self.store.save_post(post)
        if fmt in IG_FORMATS:
            self._ig_day().append({"id": post["id"], "format": fmt, "at": iso(now_utc()), "title": clip(post["title"], 90)})
            self.ig_enqueue(post, fmt=fmt, note=reason)
        log.info("Sosyal medya masası: %s → %s (puan %s) %s", post["id"], fmt, score, reason)
        return fmt

    def _ig_drop(self, did: str, note: str = "", cancelled: bool = False, keyboard=None) -> bool:
        q = self.state.get("ig_queue") or []
        it = next((x for x in q if x["id"] == did), None)
        if not it:
            return False
        q.remove(it)
        if cancelled:
            post = self.store.load_post(did) or {}
            self._ig_msg(it, f"🚫 <b>Instagram'a gönderilmeyecek</b>\n{esc(post.get('title', ''))}",
                         [[{"text": "↩️ Yine de paylaş", "callback_data": f"q:{did}"}]])
        elif note:
            self._ig_msg(it, note, keyboard)
        return True

    def _ig_problem(self, text: str) -> None:
        """Aynı uyarıyı en fazla 12 saatte bir gönder."""
        plain = re.sub(r"<[^>]+>", "", text)
        self.state["ig_problem"] = {"at": iso(now_utc()), "text": clip(html.unescape(plain), 400)}  # /instagram'da görünür
        if hours_since(self.state.get("ig_warned_at")) >= 12:
            self.state["ig_warned_at"] = iso(now_utc())
            self.notify("⚠️ <b>Instagram</b>: " + text)
        log.warning("Instagram: %s", plain)

    def _ig_client(self):
        """Anahtarı (gerekirse yenileyip) hazırlar, hesabı tanır. Sorun varsa None."""
        if self._ig is not None:
            return self._ig or None
        self._ig = False
        secret = self.cfg.instagram_token
        data = self.store.ig
        # erişim reddedildiyse Meta'yı her turda (5 dk) yoklama: bekleme süresi dolana ya da anahtar değişene kadar dur
        pause = self.state.get("ig_pause") or {}
        if pause.get("fp") == fingerprint(secret) and hours_since(pause.get("until")) < 0:
            return None
        zern = self.ig_provider == "zernio"
        ts = TokenStore(secret, data)
        fb = zern or is_fb_token(ts.token)           # Zernio / yeni Meta kurulumu: süresi dolmayan anahtar, yenileme yok
        if not fb and ts.refresh_due():
            try:
                tok, exp = Instagram(ts.token).refresh()
                ts.save(tok, exp)
                data.pop("refresh_tried_at", None)
                log.info("Instagram anahtarı yenilendi (%d gün)", exp // 86400)
            except InstagramError as e:
                data["refresh_tried_at"] = iso(now_utc())
                log.info("Instagram anahtarı şimdilik yenilenemedi: %s", e)
        left = None if zern else ts.days_left()
        if left is not None and left < 5:
            self._ig_problem(f"erişim anahtarının süresi {max(0, left):.0f} gün içinde doluyor ve yenilenemedi. "
                             "Meta geliştirici panelinden yeni anahtar üretip GitHub'da <b>IG_ACCESS_TOKEN</b> değerini güncelle.")
        if zern:
            cli = Zernio(secret, account_id=str(self._ig_cfg("zernio_account_id", "") or "").strip())
        else:
            cli = Instagram(ts.token, self._ig_cfg("instagram_api_version", None) or "v25.0",
                            ig_id=str(self._ig_cfg("instagram_user_id", "") or "").strip())
        fp = fingerprint(secret)
        if data.get("me_fp") != fp or not data.get("id"):
            try:
                me = cli.me()
            except InstagramError as e:
                if hours_since((self.state.get("ig_diag") or {}).get("at")) >= 1:   # anahtarın ne gördüğünü kaydet
                    try:
                        self.state["ig_diag"] = {**cli.diagnose(), "at": iso(now_utc())}
                    except Exception as de:  # noqa: BLE001
                        log.warning("Instagram teşhisi yapılamadı: %s", de)
                if e.auth:
                    blocked = "blocked" in str(e).lower()
                    wait = float(self._ig_cfg("instagram_blocked_retry_hours", 3) or 3)
                    self.state["ig_pause"] = {"fp": fp, "until": iso(now_utc() + timedelta(hours=wait))}
                    if zern:
                        self._ig_problem(f"Zernio bağlantısı çalışmıyor ({esc(e)}). Zernio panelinde Instagram hesabının "
                                         "bağlı olduğunu ve GitHub'daki <b>IG_ACCESS_TOKEN</b> değerinin Zernio API anahtarı "
                                         f"olduğunu kontrol et. (Bot {wait:.0f} saatte bir yeniden dener.)")
                    elif blocked:   # Meta işletme hesabını kısıtladı: anahtar değil, hesap sorunu
                        self._ig_problem(f"Meta uygulamanın erişimini engelledi ({esc(e)}). Bu genellikle işletme "
                                         "hesabı kısıtlandığında olur: Meta'nın e-postasındaki <b>Sorunu düzelt</b> ile "
                                         f"inceleme iste. Kısıtlama kalkınca bot kendiliğinden paylaşır (her {wait:.0f} "
                                         "saatte bir dener).")
                    else:
                        self._ig_problem(f"erişim anahtarı çalışmıyor ({esc(e)}). Yeni anahtar üretip GitHub'da "
                                         f"<b>IG_ACCESS_TOKEN</b> değerini güncelle. (Bot {wait:.0f} saatte bir yeniden dener.)")
                else:
                    self.state["ig_problem"] = {"at": iso(now_utc()), "text": clip(f"hesap okunamadı: {e}", 400)}
                    log.warning("Instagram hesabı okunamadı: %s", e)
                return None
            self.state.pop("ig_pause", None)
            data.update({"me_fp": fp, "id": str(me.get("id") or ""), "user_id": str(me.get("user_id") or ""),
                         "username": me.get("username", "")})
            data.pop("target", None)
            data["provider"] = "zernio" if zern else "meta"
            if self.tg and self.chat_id:
                via = " (Zernio üzerinden)" if zern else ""
                self.notify(f"📸 Instagram bağlandı{via}: <b>@{esc(data['username'])}</b>. Sosyal medya masasının seçtiği "
                            f"haberler buraya gönderi ve hikâye olarak paylaşılacak.", silent=True)
        self._ig = cli
        return cli

    def _ig_targets(self) -> list[str]:
        d = self.store.ig
        if d.get("target"):
            return [d["target"]]
        # Facebook Graph'ta ve Zernio'da "me" Instagram hesabı değildir
        first = [] if getattr(self._ig, "fb", False) or getattr(self._ig, "kind", "") == "zernio" else ["me"]
        return [t for t in dict.fromkeys(first + [d.get("user_id"), d.get("id")]) if t]

    def _ig_run(self, fn, *a):
        """Paylaşım hedefini (me / hesap numarası) dener, çalışanı hatırlar."""
        last = None
        for t in self._ig_targets():
            try:
                res = fn(t, *a)
                self.store.ig["target"] = t
                return res
            except InstagramError as e:
                last = e
                if e.auth or e.transient or e.code not in (100, 3, 803):
                    raise
        raise last  # type: ignore[misc]

    def ig_tick(self) -> None:
        """Sıradaki haberi (kartları sitede yayındaysa) Instagram'da paylaşır. Her turda en fazla bir haber."""
        if not self.cfg.instagram_auto or self.state.get("paused"):
            return
        q = self.state.setdefault("ig_queue", [])
        max_wait = float(self._ig_cfg("instagram_max_wait_hours", 12) or 12)
        for it in list(q):
            post = self.store.load_post(it["id"])
            if not post:
                q.remove(it)
            elif hours_since(it["queued_at"]) > max_wait:
                self._ig_drop(it["id"], f"⌛ <b>Instagram'a gönderilmedi</b> ({max_wait:.0f} saatten uzun sırada kaldı)\n"
                                        f"{esc(post['title'])}")
        if not q or self.state.get("ig_off"):
            return
        now_l = local(now_utc(), self.cfg.tz)
        a, b = (self._ig_cfg("instagram_hours", IG_WINDOW_DEFAULT) or [0, 24])[:2]
        if not (a <= now_l.hour + now_l.minute / 60 < b):
            return
        gap = float(self._ig_cfg("instagram_min_gap_minutes", 15) or 0)
        if hours_since(self.state.get("ig_last_at")) * 60 < gap:
            return
        cap = int(self._ig_cfg("instagram_max_per_day", 0) or 0)
        if cap and self.store.count(self.today(), "instagram") >= cap:
            return
        it = q[0]
        fmt = it.get("format", "post")
        post = self.store.load_post(it["id"])
        urls = self._ig_urls(post)
        # görsel yönetmen kartları onaylamadan paylaşılmaz (onay, kartlar siteye konurken verilir)
        vetted = it.get("vok") or not self._ig_cfg("instagram_visual_check", True)
        code = head_ok(urls["post" if fmt == "post" else "story"]) if vetted else 0
        if code != 200:
            waited = hours_since(it["queued_at"]) * 60
            if waited > 15 and hours_since(it.get("restaged_at")) * 60 > 30:
                it["restaged_at"] = iso(now_utc())
                self.store.site_dirty = True  # site yeniden yayınlansın, kartlar eklensin
                log.info("Instagram kartı %s; site yeniden yayınlanacak",
                         f"sitede yok (HTTP {code})" if vetted else "görsel kontrolünü bekliyor")
            return
        cli = self._ig_client()
        if not cli:
            return
        if getattr(cli, "kind", "") == "zernio":   # aynı deneme tekrarlanırsa (zaman aşımı) Zernio ikinci kez paylaşmaz
            cli.ref = f"{post['id']}-{it.get('tries', 0)}"
        try:
            if fmt == "post" and not it.get("media_id"):
                caption = clip(self.instagram_caption(post), 2150)
                mid, link = self._ig_run(cli.carousel, [urls[k] for k in self._ig_kinds()], caption)
                it.update({"media_id": mid, "permalink": link})
                self.state["ig_last_at"] = iso(now_utc())
                self.store.bump(self.today(), "instagram")
            elif fmt == "story" and not it.get("story_id"):
                it["story_id"] = self._ig_run(cli.story, urls["story"])
                self.state["ig_last_at"] = iso(now_utc())
                self.store.bump(self.today(), "instagram_story")
        except InstagramError as e:
            if e.auth:
                self._ig_problem(f"paylaşım yapılamadı: {esc(e)}. Anahtarın <b>instagram_business_content_publish</b> "
                                 "izni olduğundan emin ol.")
                return
            it["tries"] = it.get("tries", 0) + (0 if e.transient else 1)
            it["last_error"] = str(e)[:300]
            log.warning("Instagram paylaşımı başarısız (%s): %s", post["id"], e)
            if it["tries"] >= 3:
                self._ig_drop(it["id"], f"⚠️ <b>Instagram'da paylaşılamadı</b>\n{esc(post['title'])}\n<i>{esc(e)}</i>")
            return
        if fmt == "post" and self._ig_cfg("instagram_story", True) and not it.get("story_id"):
            try:
                it["story_id"] = self._ig_run(cli.story, urls["story"])
                self.store.bump(self.today(), "instagram_story")
            except InstagramError as e:  # hikâye olmasa da gönderi paylaşıldı; sırayı tıkama
                log.warning("Instagram hikâyesi paylaşılamadı (%s): %s", post["id"], e)
                it["story_error"] = str(e)[:200]
        q.remove(it)
        self.state.pop("ig_problem", None)
        self.state.pop("ig_diag", None)
        done = self.state.setdefault("ig_done", [])
        done.append({"id": post["id"], "at": iso(now_utc()), "permalink": it.get("permalink", ""),
                     "story": bool(it.get("story_id")), "format": fmt})
        self.state["ig_done"] = done[-200:]
        # profildeki bağlantı sayfası (/instagram/) Instagram'da paylaşılan haberleri listeler
        post["ig"] = {"format": fmt, "at": iso(now_utc()), "permalink": it.get("permalink", "")}
        self.store.save_post(post)
        if fmt == "post":
            what = "gönderi" + (" + hikâye" if it.get("story_id") else (", hikâye paylaşılamadı" if it.get("story_error") else ""))
        else:
            what = "hikâye"
        kb = [[{"text": "📸 Instagram'da aç", "url": it["permalink"]}]] if it.get("permalink") else None
        self._ig_msg(it, f"✅ <b>Instagram'da paylaşıldı</b> ({what})\n{esc(post['title'])}", kb)
        log.info("Instagram'da paylaşıldı: %s %s", post["id"], it.get("permalink", ""))

    def stage_instagram(self, out) -> int:
        """Sıradaki haberlerin Instagram kartlarını sitenin ig/ klasörüne koyar (Instagram herkese açık adresten alır)."""
        q = self.state.get("ig_queue") or []
        if not (q and self.cfg.instagram_auto):
            return 0
        folder = out / "ig"
        folder.mkdir(parents=True, exist_ok=True)
        n, vets = 0, 0
        for it in list(q[:8]):
            post = self.store.load_post(it["id"])
            if not post:
                continue
            kinds = self._ig_kinds() + ["story"] if it.get("format", "post") == "post" else ["story"]
            if not it.get("vok") and self._ig_cfg("instagram_visual_check", True) and self.llm:
                if vets >= 4:                      # bir turda en fazla 4 haber kontrol edilir; gerisi sonraki turda
                    continue
                vets += 1
                try:
                    cards = self.ig_vet(post, it, kinds)
                except Exception as e:  # noqa: BLE001
                    log.warning("Görsel kontrolü yapılamadı (%s): %s", post["id"], e)
                    cards = None
                if not cards:
                    continue
            else:
                cards = {}
            for k in kinds:
                try:
                    shutil.copyfile(cards.get(k) or self._card(post, k, it.get("variant", "auto")),
                                    folder / f"{post['id']}-{k}.jpg")
                    n += 1
                except Exception as e:  # noqa: BLE001
                    log.warning("Instagram kartı hazırlanamadı (%s %s): %s", post["id"], k, e)
        if self._vis:
            self._vis.close()
            self._vis = None
        log.info("Instagram kartları siteye kondu: %d görsel", n)
        return n

    # ── görsel yönetmen: kartların son kontrolü ─────────────
    def _ig_variants(self, post: dict) -> list[str]:
        """Denenecek kart hâlleri, sırayla: fotoğraf tam ekran → kırpılmadan çerçevede → fotoğrafsız renkli zemin."""
        if self.vis.card_style != "manset":
            return ["auto"]
        ph = self.vis.best_photo(post)
        if not ph:
            return ["nophoto"]
        return (["auto"] if ph.get("graphic") else ["auto", "contain"]) + ["nophoto"]

    @staticmethod
    def _card_jpeg(path, width: int = 720) -> bytes:
        """Kartın küçültülmüş JPEG'i (yapay zekaya gönderilir; telefonda görülen boyuta yakın)."""
        import io
        from PIL import Image
        im = Image.open(path).convert("RGB")
        im.thumbnail((width, width * 2))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=84)
        return buf.getvalue()

    def ig_vet(self, post: dict, it: dict, kinds: list[str]) -> dict | None:
        """Görsel yönetmen, kartları Instagram'a gitmeden önce bitmiş hâlleriyle inceler: fotoğraf haberle ilgili mi,
        başlık okunuyor mu, taşan / kesilen yazı, kötü kırpma, hikâyede güvenli alan, uygunsuz ya da yanıltıcı görsel.
        Geçmezse önerdiği hâl denenir (fotoğraf kırpılmadan → fotoğrafsız); hiçbiri geçmezse haber Instagram'a gitmez.
        Onaylanan kartların yollarını döndürür; yapay zeka yanıt vermezse None (sonraki turda yeniden denenir)."""
        order = self._ig_variants(post)
        tried = it.setdefault("vtried", [])

        def pick(pref=None):
            if pref in order and pref not in tried:
                return pref
            return next((v for v in order if v not in tried), None)

        variant = pick(it.get("variant"))
        min_score = int(self._ig_cfg("instagram_visual_min", 7) or 0)
        model = self.cfg.get("ai", "visual_model", None) or self.cfg.get("ai", "writer_model", "gemini-flash-latest")
        while variant:
            cards = {k: self._card(post, k, variant) for k in kinds}
            ph = self.vis.best_photo(post) if variant != "nophoto" else None
            try:
                res = self.llm.json(model, visual_system(self.brand),
                                    visual_user(post, it.get("format", "post"), variant, kinds,
                                                (ph or {}).get("credit", "") if ph else ""),
                                    VISUAL_SCHEMA, max_tokens=900, images=[self._card_jpeg(cards[k]) for k in kinds])
            except Exception as e:  # noqa: BLE001
                it["variant"] = variant
                it["verr"] = it.get("verr", 0) + 1
                log.warning("Görsel yönetmen yanıt vermedi (%s), sonraki turda yeniden denenecek: %s",
                            post["id"], str(e)[:160])
                return None
            if not isinstance(res, dict):
                res = {}
            tried.append(variant)
            score = int(res.get("score") or 0)
            ok = bool(res.get("ok")) and score >= min_score
            issues = [clip(str(x).strip(), 160) for x in res.get("issues") or [] if str(x).strip()][:6]
            it["vcheck"] = {"variant": variant, "ok": ok, "score": score, "issues": issues,
                            "reason": clip(str(res.get("reason") or "").strip(), 300), "at": iso(now_utc())}
            log.info("Görsel yönetmen: %s %s → %s (puan %s) %s", post["id"], variant, "uygun" if ok else "uygun değil",
                     score, "; ".join(issues))
            if ok:
                it.update({"variant": variant, "vok": True})
                self._ig_msg(it, *self._ig_queue_msg(post, it))
                return cards
            fix = res.get("fix")
            if fix == "skip":
                break
            variant = pick({"contain_photo": "contain", "no_photo": "nophoto"}.get(fix))
        vc = it.get("vcheck") or {}
        detail = "; ".join(vc.get("issues") or []) or vc.get("reason") or ""
        post.setdefault("social", {})["vfail"] = {"format": it.get("format", "post"), "variant": vc.get("variant", "auto"),
                                                  "score": vc.get("score"), "issues": vc.get("issues") or [],
                                                  "at": iso(now_utc())}
        self.store.save_post(post)
        day = self._ig_day()
        day[:] = [x for x in day if x.get("id") != post["id"]]          # günlük hak geri döner
        self._ig_drop(post["id"], f"🖼️ <b>Instagram'a gönderilmedi</b>: görseller kontrolden geçmedi\n"
                                  f"{esc(post['title'])}\n<i>{esc(clip(detail, 400))}</i>",
                      keyboard=[[{"text": "↩️ Yine de paylaş", "callback_data": f"k:{post['id']}"}]])
        log.info("Görsel kontrolünden geçmedi, Instagram'a gönderilmeyecek: %s (%s)", post["id"], detail)
        return None

    def ig_try_latest(self) -> str:
        """/instagram dene: henüz paylaşılmamış en yeni haberi Instagram sırasına al (bağlantıyı denemek için)."""
        if not self.cfg.instagram_token:
            return self.instagram_status()
        self.state.pop("ig_pause", None)          # sahibi denemek istiyor: beklemeyi bırak, hemen yeniden dene
        done = {x.get("id") for x in self.state.get("ig_done") or []}
        queued = {x.get("id") for x in self.state.get("ig_queue") or []}
        post = next((p for p in self.store.posts() if p["id"] not in done | queued), None)
        if not post:
            return "📸 Paylaşılmamış haber yok."
        self.ig_enqueue(post)
        note = " Instagram şu an kapalı: <code>/instagram ac</code>" if self.state.get("ig_off") else \
            " Görseller sitede yayınlanınca (5–10 dk) paylaşılır."
        return f"📸 Deneme için sıraya alındı: <b>{esc(post['title'])}</b>.{note}"

    def instagram_status(self) -> str:
        if not self.cfg.instagram_token:
            return ("📸 <b>Instagram</b> henüz bağlı değil.\nGitHub'da <b>IG_ACCESS_TOKEN</b> gizli anahtarı eklenince "
                    "yayınlanan her haber otomatik paylaşılır.")
        d = self.store.ig
        c = self.state.get("day_counts", {}).get(self.today(), {})
        zern = self.ig_provider == "zernio"
        left = None if zern else TokenStore(self.cfg.instagram_token, d).days_left()
        lines = [f"📸 <b>Instagram</b> {'⏸ kapalı' if self.state.get('ig_off') else '▶️ açık'}"
                 f"{' · @' + esc(d['username']) if d.get('username') and d.get('provider', 'meta') == self.ig_provider else ''}"
                 f"{' · Zernio üzerinden' if zern else ''}",
                 f"Bugün: {c.get('instagram', 0)} gönderi, {c.get('instagram_story', 0)} hikâye · "
                 f"Sırada: {len(self.state.get('ig_queue') or [])}"]
        if not self._ig_cfg("instagram_every_post", True):
            pl, sl = self.ig_budget()
            lines.append(f"Sosyal medya masası seçiyor · bugün kalan hak: {pl} gönderi, {sl} hikâye")
        a, b = (self._ig_cfg("instagram_hours", IG_WINDOW_DEFAULT) or [0, 24])[:2]
        lines.append(f"Paylaşım saatleri: {a:02d}:00–{b:02d}:00 · en az {self._ig_cfg('instagram_min_gap_minutes', 15)} dk arayla")
        if left is not None:
            lines.append(f"Anahtar: {left:.0f} gün geçerli (bot kendisi yeniler)")
        prob = self.state.get("ig_problem") or {}
        if prob and hours_since(prob.get("at")) < 48:
            when = local(prob["at"], self.cfg.tz).strftime("%d.%m %H:%M")
            lines.append(f"⚠️ Son sorun ({when}): {esc(prob.get('text', ''))}")
        dg = self.state.get("ig_diag") or {}
        if prob and dg and dg.get("kind") == "zernio":
            accs = dg.get("accounts")
            lines.append("🔎 Zernio'daki hesaplar: " + (esc(", ".join(accs)) or "yok" if isinstance(accs, list)
                                                        else esc(str((accs or {}).get("error", "")))))
        elif prob and dg:
            me = dg.get("me") or {}
            perms = dg.get("perms")
            pages = dg.get("pages")
            lines.append("🔎 Anahtar: " + ("Facebook" if dg.get("kind") == "facebook" else "Instagram") +
                         (f" · {esc(me.get('name') or me.get('username') or '')}" if isinstance(me, dict) and not me.get("error") else ""))
            if isinstance(perms, list):
                lines.append("İzinler: " + (esc(", ".join(perms)) or "yok"))
            if isinstance(pages, list):
                lines.append("Erişilen sayfalar: " + (esc(", ".join(f"{p['name']} → {p['ig'] or 'Instagram bağlı değil'}"
                                                                   for p in pages)) or "yok"))
        waiting = [x for x in self.state.get("ig_queue") or [] if not x.get("vok")]
        if waiting and self._ig_cfg("instagram_visual_check", True):
            lines.append(f"🖼️ Görsel kontrolü bekleyen: {len(waiting)}")
        for x in (self.state.get("ig_done") or [])[-3:][::-1]:
            p = self.store.load_post(x["id"]) or {}
            if x.get("permalink"):
                lines.append(f'• <a href="{esc(x["permalink"])}">{esc(clip(p.get("title", x["id"]), 70))}</a>')
        lines.append("Durdur: <code>/instagram kapat</code> · Aç: <code>/instagram ac</code> · "
                     "Son haberi şimdi paylaş: <code>/instagram dene</code>")
        return "\n".join(lines)

    # ── manşet yönetimi (/manset) ───────────────────────────
    def _manset_posts(self) -> list[dict]:
        """Son 3 günün yayınları (en fazla 12), en yeni önce."""
        return [p for p in self.store.posts() if hours_since(p.get("published_at")) <= 72][:12]

    def _manset_text(self) -> str:
        from .site import hot
        n = int((self.cfg.raw.get("home") or {}).get("featured_count") or 10)
        ranked = sorted((p for p in self.store.posts() if hot(p) >= 0), key=lambda p: -hot(p))[:n]
        lines = [f"⭐ <b>Manşet</b> (sitede şu an ilk {n}):"]
        for i, p in enumerate(ranked, 1):
            pin = " 📌" if p.get("home") == "pin" else ""
            lines.append(f"{i}. {esc(clip(p.get('short_title') or p['title'], 60))}{pin}")
        lines += ["", "Aşağıdaki son haberlerden birine bas: ⭐ manşete alır (36 saat en başta), 📌 olanı manşetten çıkarır."]
        return "\n".join(lines)

    def _manset_keyboard(self) -> list[list[dict]]:
        rows = []
        for p in self._manset_posts():
            mark = "📌" if p.get("home") == "pin" else "🙈" if p.get("home") == "hide" else "⭐"
            rows.append([{"text": f"{mark} {clip(p.get('short_title') or p['title'], 48)}", "callback_data": f"m:{p['id']}"}])
        return rows

    def refresh_keyboards(self) -> None:
        """Düğmeler değişince son 3 günün yayın mesajlarına yeni düğmeleri bir kez ekle."""
        if not (self.tg and self.chat_id) or self.state.get("keyboard_v") == KEYBOARD_VERSION:
            return
        self.state["keyboard_v"] = KEYBOARD_VERSION
        n = 0
        for p in self.store.posts():
            if hours_since(p.get("published_at")) > 72:
                break
            if (p.get("telegram") or {}).get("message_id"):
                self._update_preview(p, "auto" if p.get("publish_mode") == "auto" else "published")
                n += 1
        for d in self.store.drafts("pending"):
            if (d.get("telegram") or {}).get("message_id"):
                self._update_preview(d, "pending")
                n += 1
        log.info("Telegram düğmeleri yenilendi: %d mesaj", n)

    # ── gerçek fotoğraflar ──────────────────────────────────
    # Düzen: fotoğraflar {id}-g0.webp, {id}-g1.webp … ; {id}.webp her zaman tasarımlı kapaktır:
    # anlamlı bir fotoğraf varsa fotoğraflı kapak, yoksa (ya da cover_mode "type" ise) tipografik kapak.
    PHOTOS_V = 2
    COVER_MIN_W = 900          # kapak için en az bu genişlikte gerçek fotoğraf gerekir

    def _visual_buttons(self, d: dict) -> list[dict]:
        did = d["id"]
        if not d.get("photos"):
            return [{"text": "🎨 Yeni görsel", "callback_data": f"v:{did}"}]
        good = [r for r in d["photos"] if r.get("file") and not r.get("graphic")]
        out = []
        if d.get("cover_mode") == "type" and any(self._coverable(r) for r in good):
            out.append({"text": "🖼 Fotoğraflı kapak", "callback_data": f"g:{did}"})
        elif sum(self._coverable(r) for r in good) > 1:
            out.append({"text": "🖼 Başka foto", "callback_data": f"g:{did}"})
        photo_cover = (d.get("image") or {}).get("source") == "photo"
        out.append({"text": "🎨 Yazılı kapak" if photo_cover else "🎨 Yeni kapak", "callback_data": f"v:{did}"})
        out.append({"text": "🚫 Fotoğrafsız", "callback_data": f"n:{did}"})
        return out

    def _photo_dir(self, draft: bool):
        return self.cfg.drafts_dir if draft else self.cfg.images_dir

    def _no_cover_sources(self) -> set[str]:
        """Paylaşım görseline yazı basan kaynaklar (ayarlarda photo_cover: false)."""
        return {x.get("name") for x in self.cfg.sources if x.get("photo_cover") is False}

    def _coverable(self, r: dict) -> bool:
        """Kapak olabilecek fotoğraf: gerçek fotoğraf, düz zeminli tanıtım görseli değil, yeterince büyük."""
        return bool(r.get("file")) and not r.get("graphic") and r.get("cover_ok", True) and (r.get("w") or 0) >= self.COVER_MIN_W

    def _cover_photo(self, d: dict, folder) -> dict | None:
        if d.get("cover_mode") == "type":
            return None
        return next((r for r in d.get("photos") or [] if self._coverable(r) and (folder / r["file"]).exists()), None)

    def _build_cover(self, d: dict, draft: bool) -> None:
        """Kapağı ({id}.webp) üret: fotoğraflı kapak ya da tipografik kapak."""
        folder = self._photo_dir(draft)
        hero = folder / f"{d['id']}.webp"
        r = self._cover_photo(d, folder)
        if r:
            try:
                self.vis.photo_cover(d, folder / r["file"], hero)
                d["image"] = {"source": "photo", "photo": r["file"], "credit": r.get("credit", ""),
                              "page": r.get("page", ""), "src": r.get("src", ""), "layout": photo_design(d)["layout"],
                              "cover_v": PHOTO_COVER_VERSION}
                return
            except Exception as e:  # noqa: BLE001
                log.warning("Fotoğraflı kapak üretilemedi (%s), yazılı kapak kullanılacak: %s", d.get("id"), e)
        d["image"] = self.vis.make_hero(d, hero)

    def _vet_photos(self, d: dict, got: list[dict], archive: bool = False) -> list[dict]:
        """Yapay zeka fotoğraf editörü: kaynak sayfadan gelen görsellerden habere ait olmayanları (reklam, alışveriş
        önerisi, başka haberin küçük resmi…) ve üstüne başlık / yazı basılmış olanları ayıklar, en iyi görseli başa alır.
        Yanıt alınamazsa liste olduğu gibi kalır."""
        if not got or not self.llm or not self.cfg.get("images", "vet_photos", True):
            return got
        try:
            thumbs = [photos.thumb_jpeg(g["image"]) for g in got]
            out = self.llm.json(self.cfg.get("ai", "triage_model", "gemini-flash-lite-latest"), photo_system(),
                                photo_user(d.get("title", ""), d.get("summary", ""), len(got), archive,
                                           [photos.file_label(g.get("src") or "", g.get("alt") or "") for g in got]), PHOTO_SCHEMA,
                                max_tokens=800, images=thumbs)
        except Exception as e:  # noqa: BLE001
            log.warning("Fotoğraf editörü yanıt vermedi, fotoğraflar ayıklanmadan kullanılacak: %s", str(e)[:160])
            return got
        idx = lambda xs: [int(i) for i in xs or [] if str(i).lstrip("-").isdigit() and 0 <= int(i) < len(got)]  # noqa: E731
        texty, wanted = set(idx(out.get("text"))), list(dict.fromkeys(idx(out.get("keep"))))
        keep = [i for i in wanted if i not in texty]
        if not keep:
            # Editör hiçbirini seçmediyse kaynak haberin bu haber için seçtiği ana görsel (og / besleme görseli) kalır:
            # yayıncının kendi kapağıdır, konuyla ilgisi kesindir. Üzerinde başlık yazısı olan yine kullanılmaz.
            keep = [i for i, g in enumerate(got) if g.get("kind") in ("og", "feed") and i not in texty][:1]
            if keep:
                log.info("Fotoğraf editörü görsel seçmedi; kaynağın ana görseli kullanılıyor (%s)", d.get("id"))
        if len(keep) < len(got):
            log.info("Fotoğraf editörü %d görseli ayıkladı: %d ilgisiz, %d üzerinde yazı var (%s)", len(got) - len(keep),
                     len(set(range(len(got))) - set(wanted) - texty), len(texty), d.get("id"))
        return [got[i] for i in keep]

    def vet_existing_photos(self, per_run: int = 10) -> None:
        """Son iki haftanın haberlerindeki fotoğrafları fotoğraf editöründen bir kez geçir (reklam / ilgisiz / yazılı görsel
        temizliği). En yeni haberler önce. Yazısız fotoğrafı kalmayan habere Wikipedia'da fotoğraf aranır."""
        if self.cfg.mock or not self.llm or not self.cfg.get("images", "vet_photos", True):
            return
        from PIL import Image
        folder = self.cfg.images_dir
        todo = [p for p in self.store.posts()
                if p.get("photos") and int(p.get("photos_vet_v") or 0) < PHOTO_VET_V
                and hours_since(p.get("published_at")) <= 24 * 14][:per_run]
        t0 = time.monotonic()
        for p in todo:
            if time.monotonic() - t0 > 150:      # turu uzatmasın; kalanlar sonraki turda
                break
            recs, ims = [], []
            for r in p["photos"]:
                im = None
                if r.get("file") and (folder / r["file"]).exists():
                    try:
                        im = Image.open(folder / r["file"]).convert("RGB")
                    except OSError:
                        im = None
                elif r.get("src"):
                    im = photos.fetch_image(r["src"], r.get("page") or "")
                if im is not None:
                    recs.append(r)
                    ims.append({"image": im})
            if not ims:
                p["photos_vetted"], p["photos_vet_v"] = iso(now_utc()), PHOTO_VET_V
                self.store.save_post(p)
                continue
            before = len(ims)
            kept = self._vet_photos(p, ims)
            if kept is ims:                  # editör yanıt vermedi: sonra tekrar denenir
                return
            keep_ids = {id(x) for x in kept}
            new = [r for r, x in zip(recs, ims) if id(x) in keep_ids]
            p["photos_vetted"], p["photos_vet_v"] = iso(now_utc()), PHOTO_VET_V
            if len(new) < before:
                gone = {r.get("file") for r in p["photos"] if r not in new and r.get("file")}
                for f in gone:
                    (folder / f).unlink(missing_ok=True)
                p["photos"] = new
                if not new:
                    p.pop("photos", None)
                    if self._attach_photos(p, draft=False, got=[]):     # yazısız fotoğraf kalmadı: Wikipedia'da ara
                        log.info("Yazılı görsellerin yerine Wikipedia fotoğrafı: %s", p["id"])
                        gone = set()
                if (p.get("image") or {}).get("photo") in gone or not p.get("photos"):
                    try:
                        self._build_cover(p, draft=False)
                        self._make_og(p)
                    except Exception as e:  # noqa: BLE001
                        log.warning("Kapak yenilenemedi (%s): %s", p["id"], e)
                p["updated_at"] = iso(now_utc())
                log.info("İlgisiz / yazılı fotoğraflar kaldırıldı: %s (%d → %d)", p["id"], before, len(p.get("photos") or []))
            self.store.save_post(p)

    @staticmethod
    def _photo_names(d: dict) -> list[str]:
        """Kaynaklarda fotoğraf yoksa Wikipedia'da aranacak adlar: haberin şirketi / ürünü / kişisi."""
        ents = [e for e in d.get("entities") or [] if e]      # yalnızca haberin asıl konusu (etiketteki yan şirketler değil)
        return ents or list((d.get("tags") or [])[:3])

    @staticmethod
    def _photo_sources(d: dict, draft: bool) -> list[dict]:
        """Fotoğraf aranacak sayfalar. Yayındaki haberde (yeniden deneme) resmi kaynak, sonra en yeni eklenen kaynaklar
        ve haberi sonradan veren siteler önce gelir: ilk kaynakta uygun fotoğraf yoksa aynı sayfalara tekrar bakılmaz."""
        src = list(d.get("sources") or [])
        if draft:
            return src
        seen, out = set(), []
        for s in ([s for s in src if s.get("kind") == "official"] + src[::-1] + (d.get("coverage") or [])[::-1]):
            if s.get("url") and s["url"] not in seen:
                seen.add(s["url"])
                out.append(s)
        return out

    @staticmethod
    def _has_display_photo(p: dict, folder) -> bool:
        return any(r.get("file") and (r.get("w") or 0) >= 600 and (folder / r["file"]).exists() for r in p.get("photos") or [])

    def recheck_wiki_photos(self) -> None:
        """Tek seferlik: Wikipedia görseli haberin asıl konusuyla eşleşmiyorsa (ör. Manus haberine Tencent logosu) kaldır."""
        if self.state.get("wiki_fix_v") == 1:
            return
        self.state["wiki_fix_v"] = 1
        for p in self.store.posts():
            ph = p.get("photos") or []
            ents = [e.lower() for e in p.get("entities") or [] if e]
            if not ph or not ents or any(r.get("credit") != "Wikipedia" for r in ph):
                continue
            alt = (ph[0].get("alt") or "").lower()
            if any(e in alt or alt in e for e in ents):
                continue
            for f in self.store.gallery_files(p["id"], draft=False):
                f.unlink(missing_ok=True)
            p.pop("photos", None)
            p["image"] = {"source": "cover"}
            p["photos_filled"] = iso(now_utc())
            try:
                self._make_og(p)                       # paylaşım görselinde de eski fotoğraf kalmasın
            except Exception as e:  # noqa: BLE001
                log.warning("Paylaşım görseli yenilenemedi (%s): %s", p["id"], e)
            self.store.save_post(p)
            log.info("Konuyla eşleşmeyen Wikipedia görseli kaldırıldı: %s (%s)", p["id"], ph[0].get("alt"))

    PHOTO_RETRY_V = 2

    def redo_recent_photos(self, per_run: int = 6) -> None:
        """Tek seferlik: "yalnızca basın görseli" kuralının açık olduğu dönemde (24 Kasım 2026'dan beri) fotoğrafsız kalan
        ya da Wikipedia yedeğiyle (logo, şirket binası…) yayımlanan haberlerin görselleri kaynaklarından yeniden seçilir."""
        if self.cfg.mock or self.cfg.fixtures_dir or not self.cfg.get("images", "photos", True):
            return
        since = str(self.cfg.get("images", "photo_redo_since", "") or "")
        if not since:
            return
        # 4: kaynakların özgün boyuttaki fotoğrafları alınabiliyor; fotoğrafsız, dikey kapaklı, yalnızca Wikipedia
        # görselli ya da küçük / bulanık kapaklı haberler yeniden denenir (haber çıktıktan 6 saat sonra: o zamana kadar
        # haberi veren başka kaynaklar da birikir, onların fotoğrafları da adaydır)
        done = self.state.setdefault("photo_redo4", [])
        folder = self.cfg.images_dir
        # photo_retry: ayarlarda adı geçen haberlerin görselleri koşula bakılmadan bir kez daha seçilir
        retry = [p for p in (self.store.load_post(str(x)) for x in self.cfg.get("images", "photo_retry", []) or [])
                 if p and f"{p['id']}:{self.PHOTO_RETRY_V}" not in done and not p.get("photos_removed")]
        for p in retry:
            done.append(f"{p['id']}:{self.PHOTO_RETRY_V}")
        todo = retry + [p for p in self.store.posts()
                if (p.get("published_at") or "") >= since and p["id"] not in done and not p.get("photos_removed")
                and hours_since(p.get("published_at")) >= 6
                and (p.get("image") or {}).get("source") != "ai"
                and (not self._has_display_photo(p, folder) or self._cover_portrait(p)
                     or all(r.get("credit") == "Wikipedia" for r in p.get("photos") or [])
                     or self._cover_blurry(p))][:per_run]
        for p in todo:
            done.append(p["id"])
            old = list(p.get("photos") or [])
            small = (self._has_display_photo(p, folder) and not self._cover_portrait(p)
                     and any(r.get("credit") != "Wikipedia" for r in old) and p not in retry)
            if self._attach_photos(p, draft=False, better_than=self._cover_width(p) if small else 0):
                p["updated_at"] = p.get("updated_at") or p.get("published_at")
                log.info("Görsel yeniden seçildi: %s (%d fotoğraf)", p["id"], len(p["photos"]))
            elif old and any(photos.wiki_bad(r.get("src", ""), r.get("alt", "")) for r in old):
                for f in self.store.gallery_files(p["id"], draft=False):
                    f.unlink(missing_ok=True)
                p.pop("photos", None)
                p["image"] = {"source": "cover"}
                try:
                    self._make_og(p)
                except Exception as e:  # noqa: BLE001
                    log.warning("Paylaşım görseli yenilenemedi (%s): %s", p["id"], e)
                log.info("Uygunsuz Wikipedia görseli kaldırıldı: %s", p["id"])
            self.store.save_post(p)
        del done[:-900]

    def _cover_width(self, p: dict) -> int:
        f = (p.get("image") or {}).get("photo")
        rec = next((r for r in p.get("photos") or [] if f and r.get("file") == f), {})
        return int(rec.get("w") or 0)

    def _cover_portrait(self, p: dict) -> bool:
        """Sitede kapak olarak gösterilen fotoğraf dikey mi (yatay alanda yalnızca bir şeridi görünür)."""
        f = (p.get("image") or {}).get("photo")
        rec = next((r for r in p.get("photos") or [] if f and r.get("file") == f), None)
        if rec is None:
            rec = next((r for r in p.get("photos") or [] if r.get("file")), None)
        return bool(rec) and photos.is_portrait(rec)

    def _cover_blurry(self, p: dict) -> bool:
        """Sitedeki kapak fotoğrafı bulanık ya da küçük mü (kayıtlı dosyadan ölçülür)."""
        f = (p.get("image") or {}).get("photo")
        if not f or not (self.cfg.images_dir / f).exists():
            return False
        try:
            from PIL import Image
            with Image.open(self.cfg.images_dir / f) as im:
                return im.width < photos.HERO_W or photos.sharpness(im) < photos.SHARP_MIN
        except Exception:  # noqa: BLE001
            return False

    def fill_missing_photos(self, per_run: int = 8) -> None:
        """Tek seferlik + sürekli: sitede fotoğrafsız görünen haberler için yeniden fotoğraf ara
        (kaynak sayfaları, yoksa Wikipedia). Bulunamayan haber 3 gün sonra tekrar denenir."""
        if self.cfg.mock or self.cfg.fixtures_dir or not self.cfg.get("images", "photos", True):
            return
        folder = self.cfg.images_dir

        def due(p: dict) -> bool:
            # son 2 günün haberi (ya da yeni güncellenen) 2 saatte bir, eskiler 3 günde bir yeniden denenir
            fresh = hours_since(p.get("refreshed_at") or p.get("published_at")) <= 48
            return hours_since(p.get("photos_filled")) > (2 if fresh else 72)
        todo = [p for p in self.store.posts()
                if not p.get("photos_removed") and (p.get("image") or {}).get("source") != "ai"
                and not self._has_display_photo(p, folder) and due(p)]
        todo = sorted(todo, key=lambda p: (
            hours_since(p.get("published_at")) > 48, -int(p.get("importance") or 0)))[:per_run]
        for p in todo:
            p["photos_filled"] = iso(now_utc())
            before = len(p.get("photos") or [])
            if self._attach_photos(p, draft=False):
                p["updated_at"] = p.get("updated_at") or p.get("published_at")
                log.info("Fotoğrafsız habere fotoğraf bulundu: %s (%d → %d)", p["id"], before, len(p["photos"]))
            self.store.save_post(p)

    def _recent_covers(self, skip: str = "", days: int = 10) -> list[int]:
        """Son günlerde yayımlanan haberlerin kapak fotoğraflarının parmak izleri (aynı fotoğraf üst üste kapak olmasın)."""
        cache = self.__dict__.setdefault("_cover_hashes", {})
        out = []
        for p in self.store.posts():
            if hours_since(p.get("published_at")) > 24 * days:
                break
            f = (p.get("image") or {}).get("photo")
            if p["id"] == skip or not f:
                continue
            if f not in cache:
                rec = next((r for r in p.get("photos") or [] if r.get("file") == f), {})
                cache[f] = int(rec["dh"], 16) if rec.get("dh") else photos.cover_hash(self.cfg.images_dir / f)
            if cache[f] is not None:
                out.append(cache[f])
        return out

    def _attach_photos(self, d: dict, draft: bool, got: list[dict] | None = None, better_than: int = 0) -> bool:
        """Kaynaklardan gerçek fotoğrafları al ve kapağı üret. Bulunamazsa False.
        better_than: mevcut kapağın genişliği; yeni kapak belirgin biçimde büyük değilse eskisi kalır."""
        cfg = self.cfg
        if not cfg.get("images", "photos", True) or cfg.mock or cfg.fixtures_dir:
            return False
        try:
            if got is None:
                got = photos.gather(self._photo_sources(d, draft), limit=int(cfg.get("images", "photo_limit", 16) or 16),
                                    per_source=int(cfg.get("images", "photos_per_source", 12) or 12),
                                    pages=3 if draft else 4,
                                    skip_cover=self._no_cover_sources(), entities=self._photo_names(d))
        except Exception as e:  # noqa: BLE001
            log.warning("Fotoğraflar alınamadı (%s): %s", d.get("id"), e)
            return False
        if str(cfg.get("images", "photo_policy", "any") or "any").lower() == "press":
            # yalnızca şirketlerin basın görselleri ve açık lisanslı görseller: haber sitelerinin fotoğrafları kullanılmaz
            hosts = list(cfg.get("images", "press_hosts", []) or [])
            n0 = len(got)
            got = [g for g in got if photos.press_ok(g, hosts)]
            if len(got) < n0:
                log.info("Fotoğraf: %d görsel haber sitesine ait olduğu için kullanılmadı (%s)", n0 - len(got), d.get("id"))
        vetted = self._vet_photos(d, got)
        if not vetted and not any(g.get("credit") == "Wikipedia" for g in got):
            # kaynaklardaki fotoğrafların hepsi ilgisiz ya da üstü yazılı: haberin konusunun Wikipedia fotoğrafı
            try:
                w = photos.wiki_photo(self._photo_names(d))
            except Exception as e:  # noqa: BLE001
                log.warning("Wikipedia fotoğrafı alınamadı (%s): %s", d.get("id"), e)
                w = None
            vetted = self._vet_photos(d, [w]) if w else []
        # başka modelin fotoğrafı ("Fit 4" haberinde Fit 3): uygun başka görsel varsa hiç kullanılmaz
        exact = [g for g in vetted if not photos.other_model(d.get("title", ""), photos.file_label(g.get("src") or "",
                                                                                                  g.get("alt") or ""))]
        if exact and len(exact) < len(vetted):
            log.info("Fotoğraf: %d görsel başka bir modele ait, kullanılmadı (%s)", len(vetted) - len(exact), d.get("id"))
            vetted = exact
        recent = self._recent_covers(d.get("id") or "") if len(vetted) > 1 else []
        got = photos_by_quality(vetted, (lambda g: bool(g.get("dh")) and any(photos.same_photo(int(g["dh"], 16), h)
                                                                            for h in recent)) if recent else None)
        if not got or all(not g.get("graphic") and photos.is_portrait(g) for g in got):
            # son çare: aynı konudaki yakın tarihli haberimizin net, yatay fotoğrafı (yalnızca dikey görsel varsa öne geçer)
            arch = self._archive_photo(d)
            got = ([arch] if arch else []) + got
        if not got:
            return False
        if better_than and (photos.hero_rank({**got[0], "w": got[0]["image"].width}) > 1
                            or got[0]["image"].width < better_than * 1.2):
            return False
        folder = self._photo_dir(draft)
        for f in self.store.gallery_files(d["id"], draft):
            f.unlink(missing_ok=True)
        # İlk birkaç fotoğraf siteye kopyalanır (kapak, Telegram, Instagram bunlardan); kalanlar haberin içinde
        # kaynaktaki adresinden gösterilir (depo ve site boyutu şişmesin).
        keep = int(cfg.get("images", "photo_local", 4) or 4)
        recs = []
        for i, p in enumerate(got):
            rec = {"src": p["src"], "credit": p["credit"], "page": p["page"], "alt": p["alt"], "kind": p.get("kind", ""),
                   "graphic": bool(p.get("graphic")), "cover_ok": bool(p.get("cover_ok", not p.get("graphic"))),
                   "sharp": p.get("sharp"), "src_w": p["image"].width}
            rec["dh"] = p.get("dh") or photos.fingerprint(p["image"])
            if p.get("archive"):
                rec["archive"] = True
            if len([r for r in recs if r.get("file")]) < keep:
                name = f"{d['id']}-g{len([r for r in recs if r.get('file')])}.webp"
                w, h = photos.save_webp(p["image"], folder / name, 1600, 80 if p.get("graphic") else 78)
                rec["file"] = name
            else:
                w, h = p["image"].size
                rec["remote"] = True
            rec.update({"w": w, "h": h})
            recs.append(rec)
        d["photos"] = recs
        d["photos_v"] = self.PHOTOS_V
        d.pop("cover_mode", None)
        self._build_cover(d, draft)
        if not draft:
            self._make_og(d)
        return True

    def _archive_photo(self, d: dict, days: int = 120, limit: int = 4) -> dict | None:
        """Kaynaklarda da Wikipedia'da da uygun görsel yoksa: aynı şirket / ürün / kişi hakkındaki yakın tarihli
        haberlerimizin net, yatay, yazısız fotoğrafları aday olur (arşiv görseli; sitede "arşiv" notuyla, sahibi yine
        belirtilir). Fotoğraf editörü yalnızca bu haberin asıl konusunu gösteren adayı seçer (ör. PlayStation 5 haberine
        aynı marketin drone fotoğrafı ya da Telegram haberine HomePod fotoğrafı gelmez); uygun aday yoksa hiçbiri."""
        from PIL import Image
        keys = [guidesmod._low(n).strip() for n in self._photo_names(d)[:2] if n and len(n.strip()) >= 3]
        if not keys:
            return None
        folder = self.cfg.images_dir
        found: list[tuple[int, dict, dict]] = []
        for p in self.store.posts():
            if p["id"] == d.get("id"):
                continue
            if hours_since(p.get("published_at")) > 24 * days or len(found) >= 12:
                break
            ents = {guidesmod._low(e).strip() for e in p.get("entities") or []}
            title = guidesmod._low(p.get("title", ""))
            rank = next((i for i, k in enumerate(keys)
                         if k in ents or re.search(r"(?<![\w])" + re.escape(k) + r"(?![\w])", title)), None)
            if rank is None:
                continue
            for r in p.get("photos") or []:
                w, h = r.get("w") or 0, r.get("h") or 0
                if (not r.get("file") or r.get("graphic") or r.get("archive") or not r.get("cover_ok", True)
                        or w < photos.HERO_W or not h or w < h * 1.3
                        or (r.get("sharp") is not None and r["sharp"] < photos.SHARP_MIN)
                        or (r.get("credit") == "Wikipedia" and photos.wiki_bad(r.get("src", ""), r.get("alt", "")))
                        or not (folder / r["file"]).exists()):
                    continue
                found.append((rank, r, p))
                break
        found.sort(key=lambda x: x[0])              # kararlı: aynı sırada en yeni haber önce
        cands = []
        for rank, r, p in found[:limit]:
            try:
                im = Image.open(folder / r["file"]).convert("RGB")
            except OSError:
                continue
            cands.append({"image": im, "src": r.get("src") or "", "credit": r.get("credit") or "",
                          "page": r.get("page") or "", "alt": r.get("alt") or "", "kind": "archive", "graphic": False,
                          "cover_ok": True, "sharp": r.get("sharp"), "archive": True, "from": p["id"]})
        if not cands or not self.llm:
            return None                      # arşiv görseli editör onayı olmadan kullanılmaz
        kept = self._vet_photos(d, cands, archive=True)
        if kept is cands or not kept:
            return None
        log.info("Fotoğraf: arşivden kullanıldı (%s ← %s, %s)", d.get("id"), kept[0]["from"], kept[0]["credit"])
        return kept[0]

    def _reorder_photos(self, d: dict, where: str, order: list[dict]) -> None:
        """Fotoğraf sırasını değiştir (dosyalar yeniden adlandırılır, yeniden sıkıştırılmaz) ve kapağı yenile."""
        draft = where == "draft"
        folder = self._photo_dir(draft)
        remote = [r for r in d.get("photos") or [] if not r.get("file")]
        moved = []
        for i, rec in enumerate(order):
            f = folder / rec["file"] if rec.get("file") else None
            if f and f.exists():
                t = folder / f"{d['id']}-t{i}.webp"
                f.rename(t)
                moved.append((dict(rec), t))
        for f in self.store.gallery_files(d["id"], draft):
            f.unlink(missing_ok=True)
        recs = []
        for rec, t in moved:
            rec["file"] = f"{d['id']}-g{len(recs)}.webp"
            t.rename(folder / rec["file"])
            recs.append(rec)
        d["photos"] = recs + remote
        d["photos_v"] = self.PHOTOS_V
        self._build_cover(d, draft)

    def _drop_photos(self, d: dict, where: str) -> None:
        for f in self.store.gallery_files(d["id"], where == "draft"):
            f.unlink(missing_ok=True)
        d.pop("photos", None)
        d.pop("cover_mode", None)
        d["photos_removed"] = True
        d["image"] = {"source": "cover"}

    def _make_og(self, p: dict) -> None:
        """Paylaşım görseli: fotoğraflı kapak (logo, kategori ve fotoğraf kredisiyle) ya da özet kartı."""
        st = self.store
        img = p.get("image") or {}
        p["og_v"] = OG_VERSION
        if img.get("source") != "ai":
            self.vis.render_card(p, "og", st.post_image(p["id"]), st.post_og(p["id"]))
            return
        photo = self.cfg.images_dir / img["photo"] if img.get("photo") else None
        if photo is not None and photo.exists():
            try:
                self.vis.photo_cover(p, photo, st.post_og(p["id"]), size=(1200, 630), brand=True, kicker=True,
                                     credit=img.get("credit", ""))
                return
            except Exception as e:  # noqa: BLE001
                log.warning("Fotoğraflı paylaşım görseli üretilemedi (%s): %s", p["id"], e)
                from PIL import Image
                photos.og_crop(Image.open(photo).convert("RGB"), st.post_og(p["id"]))
                return
        self.vis.render_card(p, "og", st.post_image(p["id"]), st.post_og(p["id"]))

    def _migrate_photos(self, p: dict) -> None:
        """Eski düzen (ilk fotoğraf {id}.webp) → yeni düzen ({id}-gN.webp, grafik/fotoğraf ayrımı).

        Paylaşım görseline yazı basan kaynakların (photo_cover: false) ilk fotoğrafı o kaynağın paylaşım
        görseliydi; o fotoğraf atılır.
        """
        from PIL import Image
        folder, pid = self.cfg.images_dir, p["id"]
        no_cover, seen, keep = self._no_cover_sources(), set(), []
        for r in p.get("photos") or []:
            c = r.get("credit")
            if c in no_cover and c not in seen:
                seen.add(c)
                continue
            seen.add(c)
            keep.append(dict(r))
        tmp = []
        for i, r in enumerate(keep):
            f = folder / r["file"] if r.get("file") else None
            if f and f.exists():
                t = folder / f"{pid}-t{i}.webp"
                f.rename(t)
                with Image.open(t) as im:
                    r.update(photos.classify(im.convert("RGB")))
                    r["w"], r["h"] = im.size
                tmp.append((r, t))
        for f in self.store.gallery_files(pid, draft=False):
            f.unlink(missing_ok=True)
        tmp.sort(key=lambda x: bool(x[0]["graphic"]))
        recs = []
        for r, t in tmp:
            r["file"] = f"{pid}-g{len(recs)}.webp"
            t.rename(folder / r["file"])
            recs.append(r)
        if recs:
            p["photos"] = recs
        else:
            p.pop("photos", None)
        p["photos_v"] = self.PHOTOS_V

    def refresh_og(self, limit: int = 20, days: int = 7) -> None:
        """Paylaşım görselinin tasarımı değişince son günlerin haberlerini yenile (eskiler olduğu gibi kalır: depo şişmesin)."""
        n = 0
        for p in self.store.posts():
            if n >= limit or hours_since(p.get("published_at")) > 24 * days:
                break
            if p.get("og_v") == OG_VERSION:
                continue
            try:
                self._make_og(p)
            except Exception as e:  # noqa: BLE001
                log.warning("Paylaşım görseli yenilenemedi (%s): %s", p["id"], e)
                return
            self.store.save_post(p)
            n += 1
        if n:
            log.info("Paylaşım görselleri yenilendi: %d", n)

    def upgrade_photos(self, limit: int = 30) -> None:
        """Fotoğraflı haberleri yeni düzene geçir; fotoğraflı kapak tasarımı değişince kapakları yenile."""
        def due(p: dict) -> bool:
            if not p.get("photos"):
                return False
            img = p.get("image") or {}
            return p.get("photos_v") != self.PHOTOS_V or (img.get("source") == "photo" and img.get("cover_v") != PHOTO_COVER_VERSION
                                                          and self._cover_ready(p))
        todo = [p for p in self.store.posts() if due(p)][:limit]
        for p in todo:
            try:
                if p.get("photos_v") != self.PHOTOS_V:
                    self._migrate_photos(p)
                self._build_cover(p, draft=False)
                self._make_og(p)
                self.store.save_post(p)
            except Exception as e:  # noqa: BLE001
                log.warning("Fotoğraflı kapak yenilenemedi (%s): %s", p["id"], e)
                return
        if todo:
            log.info("Fotoğraflı kapaklar yenilendi: %d", len(todo))

    def backfill_photos(self, limit: int = 5) -> None:
        """Eski haberlere gerçek fotoğraf ekle (her turda birkaç tane; bulunamayanlar 3 gün sonra tekrar denenir)."""
        if not self.cfg.get("images", "photos", True) or self.cfg.mock or self.cfg.fixtures_dir:
            return
        todo = [p for p in self.store.posts()
                if not p.get("photos") and not p.get("photos_removed") and (p.get("image") or {}).get("source") != "ai"
                and hours_since(p.get("photos_tried")) > 72][:limit]
        for p in todo:
            p["photos_tried"] = iso(now_utc())
            if self._attach_photos(p, draft=False):
                p["updated_at"] = p.get("updated_at") or p.get("published_at")
                log.info("Fotoğraf eklendi: %s (%d)", p["id"], len(p["photos"]))
            self.store.save_post(p)

    # ── tek çalışma ─────────────────────────────────────────
    def run(self) -> bool:
        """Bir tur: Telegram → süre dolanlar → toplama → özet → dinleme. Site değiştiyse True döner."""
        if self.tg and self.state.get("commands_version") != COMMANDS_VERSION:
            self.tg.delete_webhook()
            self.tg.set_commands(COMMANDS)
            self.state["commands_version"] = COMMANDS_VERSION
        if not self.tg:
            log.warning("TELEGRAM_BOT_TOKEN tanımlı değil; onay mekanizması kapalı.")
        elif not self.chat_id:
            log.warning("TELEGRAM_CHAT_ID tanımlı değil; bota /start yaz, numaranı söyleyecek.")

        self.flush_indexnow()
        self.process_updates()
        self.expire()
        try:
            self.migrate_urls()
        except Exception as e:  # noqa: BLE001
            log.exception("Adres geçişi hatası: %s", e)
        try:
            self.apply_maintenance()
        except Exception as e:  # noqa: BLE001
            log.exception("Bakım listesi hatası: %s", e)
        try:
            self.reselect_pending()
            self.fix_english_titles()
        except Exception as e:  # noqa: BLE001
            log.exception("Bekleyen taslak seçkisi hatası: %s", e)
        every = self.cfg.get("schedule", "collect_every_minutes", 60)
        due = hours_since(self.state.get("last_collect")) * 60 >= every - 2
        if not self.state.get("paused") and (due or self.force_collect):
            self.force_collect = False
            try:
                self.collect()
            except Exception as e:  # noqa: BLE001
                log.exception("Toplama hatası: %s", e)
                self.notify_error(f"Toplama sırasında hata: {type(e).__name__}: {e}")
        if not self.state.get("paused"):
            try:
                self.recheck_pending()
            except Exception as e:  # noqa: BLE001
                log.exception("Bekleyen taslak kontrolü hatası: %s", e)
            self.backfill_seo()
            try:
                self.guides_tick()
            except Exception as e:  # noqa: BLE001
                log.exception("Rehber hatası: %s", e)
            try:
                self.fix_texts()
                self.backfill_appeal()
                self.backfill_cover_lines()
            except Exception as e:  # noqa: BLE001
                log.exception("Metin/ilgi puanı hatası: %s", e)
            try:
                self.vet_existing_photos()
                self.more_photos()
                self.recheck_wiki_photos()
                self.redo_recent_photos()
                self.fill_missing_photos()
                self.backfill_photos(int(self.cfg.get("images", "photo_backfill_per_run", 5) or 0))
            except Exception as e:  # noqa: BLE001
                log.exception("Fotoğraf işlemi hatası: %s", e)
        try:
            self.upgrade_photos()
            self.refresh_og()
        except Exception as e:  # noqa: BLE001
            log.exception("Fotoğraflı kapak hatası: %s", e)
        try:
            self.social_tick()
            self.ig_tick()
        except Exception as e:  # noqa: BLE001
            log.exception("Instagram hatası: %s", e)
        try:
            self.channel_tick()
        except Exception as e:  # noqa: BLE001
            log.exception("Telegram kanalı hatası: %s", e)
        self.refresh_covers()
        try:
            self.refresh_keyboards()
        except Exception as e:  # noqa: BLE001
            log.warning("Telegram düğmeleri yenilenemedi: %s", e)
        self.maybe_summary()
        self.maybe_weekly_report()
        self.listen(int(self.cfg.get("schedule", "listen_seconds", 120) or 0))
        if not (self.cfg.mock or self.cfg.fixtures_dir):
            try:
                marketsmod.update(self.state)       # ana sayfadaki piyasa şeridi sayfaya gerçek değerlerle basılsın
            except Exception as e:  # noqa: BLE001
                log.warning("Piyasa verisi güncellenemedi: %s", e)
        self.store.save()
        if self._vis:
            self._vis.close()
        return self.store.site_dirty


def write_github_output(key: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{key}={value}\n")

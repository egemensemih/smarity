"""Seçki (yayın yönetmeni), mevcut haberi güncelleme, kapak başlığı ve ana sayfa çeşitliliği testleri."""
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haberbot.site import SiteBuilder  # noqa: E402
from haberbot.telegram import MockTelegram  # noqa: E402
from haberbot.util import hours_since, iso, now_utc  # noqa: E402
from tests.test_home import _App, _post  # noqa: E402


def _q(topic, imp, ents, dup="", cat="teknoloji"):
    it = {"key": topic, "url": f"https://k.com/{abs(hash(topic))}", "credit": "Kaynak", "title": topic, "kind": "media",
          "source": "Kaynak", "summary": ""}
    return {"story": {"topic": topic, "importance": imp, "entities": ents, "category": cat, "duplicate_of": dup},
            "items": [it], "at": iso(now_utc())}


def test_guard_rules():
    with _App() as (cfg, a):
        cfg.raw.setdefault("editorial", {})["min_outlets"] = 0   # tek kaynak kuralı ayrıca sınanır
        a.store.save_post(_post(1, 3, tags=["Honor"], entities=["Honor", "Honor Magic9"], title="Honor Magic9 tanıtıldı"))
        queue = [_q("Honor Watch 6 Pro launched", 8, ["Honor"]),           # aynı şirketten ikinci haber: sorun değil
                 _q("Starship reaches orbit", 9, ["SpaceX", "Starship"]),   # yayınla
                 _q("Falcon 9 retirement date", 8, ["SpaceX"]),             # yer yok → beklet
                 _q("Minor app update", 6, ["Foo"]),                        # eşik altı → geç
                 _q("Big AI launch", 9, ["Anthropic"]),                     # yayınla
                 _q("Honor Magic9 price in Europe", 8, ["Honor"], dup="s:p01"),   # yayındaki haberin devamı → güncelle
                 ]
        dec = lambda: {i: {"action": "publish", "target": "", "must_read": q["story"]["importance"], "reason": ""}  # noqa: E731
                       for i, q in enumerate(queue)}
        out = a._guard(queue, dec(), slots=3, min_score=7, covered=a._covered(48))
        acts = [out[i]["action"] for i in range(len(queue))]
        assert acts[1] == "publish" and acts[4] == "publish" and acts[0] == "publish"
        assert acts[2] == "hold" and acts[3] == "skip"
        assert acts[5] == "update" and out[5]["target"] == "p01"
        # ön izlemesi yayınlanmış etkinlikte ürünler resmen tanıtıldı: yönetmen 9+ "yeni haber" dediyse yeni haber olur
        launch = [_q("Apple unveils new HomePod at Welcome Home event", 9, ["Apple"], dup="s:p01")]
        out = a._guard(launch, {0: {"action": "publish", "target": "", "must_read": 9, "reason": ""}}, slots=3,
                       min_score=7, covered=a._covered(48))
        assert out[0]["action"] == "publish"
        # ayarlardan şirket sınırı açılırsa: aynı şirketten 24 saatte ikinci haber (9 altı) elenir
        cfg.raw.setdefault("editorial", {})["max_per_company_per_day"] = 1
        out = a._guard(queue, dec(), slots=3, min_score=7, covered=a._covered(48))
        assert out[0]["action"] == "skip" and "24 saat" in out[0]["reason"]


def test_single_source_waits_for_second_outlet():
    with _App() as (cfg, a):
        cfg.raw.setdefault("editorial", {})["min_outlets"] = 2
        two = _q("Galaxy S27 Türkiye fiyatı", 8, ["Samsung"])
        two["items"].append({**two["items"][0], "url": "https://b.com/1", "credit": "Başka Yayın"})
        off = _q("Apple iOS 27.2 yayınlandı", 8, ["Apple"])
        off["items"][0]["kind"] = "official"
        queue = [_q("Tek kaynaklı söylenti", 8, ["Foo"]), two, off, _q("Dev tanıtım", 9, ["Bar"])]
        dec = {i: {"action": "publish", "target": "", "must_read": q["story"]["importance"], "reason": ""}
               for i, q in enumerate(queue)}
        out = a._guard(queue, dec, slots=5, min_score=7, covered=a._covered(48))
        assert out[0]["action"] == "hold" and out[0]["reason"].startswith("tek kaynak")
        assert out[1]["action"] == "publish"     # iki ayrı yayın
        assert out[2]["action"] == "publish"     # şirketin kendi duyurusu
        assert out[3]["action"] == "publish"     # 9+ önemli haber beklemez


def test_related_coverage_finds_earlier_posts():
    with _App() as (cfg, a):
        a.store.save_post(_post(1, 30, tags=["Togg"], entities=["Togg", "Togg T10F"], title="Togg T10F satışa çıktı"))
        a.store.save_post(_post(2, 40, tags=["Apple"], entities=["Apple"], title="Apple yeni iPad'i tanıttı"))
        src = [{"title": "Togg T10F fiyatı güncellendi", "text": "Togg T10F için yeni fiyat listesi yayımlandı.",
                "url": "https://x.com/a", "name": "X"}]
        rel = a._related_coverage(src)
        assert rel and rel[0]["title"] == "Togg T10F satışa çıktı"
        assert all("Apple" not in r["title"] for r in rel)


def test_big_news_passes_full_daily_cap(monkeypatch):
    """Günlük sınır dolu: Apple'ın sürpriz ürünü yine de yazılır; sıradan haber sırada bekler."""
    import haberbot.app as appmod
    with _App() as (cfg, a):
        ed = cfg.raw.setdefault("editorial", {})
        ed.update({"max_drafts_per_day": 10, "big_news_extra": 1, "min_outlets": 0})
        a.store.bump(a.today(), "drafts", 10)
        assert a.draft_budget() == 0 and a.big_extra_left() == 1

        def item(i, title):
            return {"key": f"k{i}", "url": f"https://k.com/{i}", "title": title, "kind": "media", "source": "Kaynak",
                    "credit": "Kaynak", "summary": "", "published": iso(now_utc()), "html_source": False}
        items = [item(1, "Apple surprise launches new iPad"), item(2, "Minor brand launches cable")]
        a.state["seeded_sources"] = ["Kaynak"]
        monkeypatch.setattr(appmod, "fetch_all", lambda *_: items)

        class LLM:
            def json(self, *_a, **_k):
                return {"stories": [
                    {"item_ids": ["i1"], "topic": "Apple new iPad", "importance": 8, "entities": ["Apple"],
                     "category": "teknoloji", "on_topic": True, "duplicate_of": ""},
                    {"item_ids": ["i2"], "topic": "Cable launch", "importance": 8, "entities": ["Foo"],
                     "category": "teknoloji", "on_topic": True, "duplicate_of": ""}]}
        a.llm = LLM()
        monkeypatch.setattr(a, "_edit", lambda queue, slots: {
            i: {"action": "publish", "target": "", "must_read": 8, "reason": "",
                "big_brand": "Apple" in q["story"]["topic"]} for i, q in enumerate(queue)})
        made = []
        monkeypatch.setattr(a, "create_draft", lambda story, its: made.append(story["topic"]))
        a.collect()
        assert made == ["Apple new iPad"]
        assert [q["story"]["topic"] for q in a.state["queue"]] == ["Cable launch"]   # kaybolmaz, sıra bekler
        assert a.big_extra_left() == 0
        assert a.is_big_news({"must_read": 9}) and not a.is_big_news({"must_read": 8})


def test_launch_replaces_its_preview_story():
    with _App() as (cfg, a):
        from haberbot.telegram import MockTelegram
        a.tg = a.tg or MockTelegram(cfg.root / "tg")
        prev = _post(1, 20, entities=["Tesla", "Tesla Roadster"], topic="Tesla Roadster unveiling event scheduled",
                     telegram={"message_id": 77}, title="Tesla Roadster'ın tanıtım tarihi açıklandı")
        a.store.save_post(prev)
        a.store.save_post(_post(2, 20, entities=["Apple", "iPhone Duo"], topic="Apple launches iPhone Duo", preview=False))
        launch = [_q("Tesla unveils Roadster with SpaceX thrusters", 9, ["Tesla", "Tesla Roadster"], dup="s:p01"),
                  _q("Tesla Roadster event moved to Friday", 8, ["Tesla"], dup="s:p01"),
                  _q("iPhone Duo Türkiye fiyatı", 8, ["Apple"], dup="s:p02")]
        dec = {0: {"action": "update", "target": "p01", "must_read": 8, "reason": "", "preview": False},
               1: {"action": "update", "target": "p01", "must_read": 8, "reason": "", "preview": True},
               2: {"action": "update", "target": "p02", "must_read": 8, "reason": "", "preview": False}}
        out = a._guard(launch, dec, slots=3, min_score=7, covered=a._covered(48))
        assert out[0]["action"] == "publish" and out[0]["replaces"] == "p01"          # asıl tanıtım: yeni haber
        assert out[1]["action"] == "update"                                            # yine ön izleme: güncelleme
        assert out[2]["action"] == "update" and not out[2].get("replaces")             # ön izleme olmayan haber
        # yayınlanınca ön izleme haberi kalkar, adresi yeni habere yönlenir, Telegram mesajı güncellenir
        d = {**_post(3, 0), "status": "pending", "replaces": "p01", "preview": False, "title": "Tesla Roadster tanıtıldı"}
        d.pop("published_at")
        d.pop("slug")
        post = a.publish(d, auto=True)
        assert not a.store.load_post("p01") and cfg.post_path(prev) in post["old_paths"]
        out = (a.tg.dir / "outbox.jsonl").read_text(encoding="utf-8")
        assert "YERİNİ ASIL HABERE BIRAKTI" in out and "Tesla Roadster tanıtıldı" in out
        assert not a._is_preview(post["id"])
        # ön izleme olarak açılıp güncellenmiş eski haber: yeni haber olarak yeniden yayınlanır (bir kez)
        old = {**_post(4, 50, title="Tesla Roadster roket iticileriyle tanıtıldı"), "updates": [{"at": "x", "note": "n"}],
               "refreshed_at": iso(now_utc()), "telegram": {"message_id": 5}}
        a.store.save_post(old)
        old_path = cfg.post_path(old)
        cfg.raw["maintenance"] = {"relaunch": ["p04"]}
        a.apply_maintenance()
        p = a.store.load_post("p04")
        assert p["slug"].startswith("tesla-roadster-roket") and old_path in p["old_paths"] and "updates" not in p
        assert hours_since(p["published_at"]) < 0.1 and p["relaunched"] and p["telegram"]["message_id"] != 5
        a.apply_maintenance()
        assert a.store.load_post("p04")["slug"] == p["slug"]

def test_same_event_check_blocks_duplicates_and_retires_preview():
    """14 Aralık: "ChatGPT Skydive duyuruldu" yayındayken aynı haber Bloomberg'den ikinci kez yayınlanmıştı."""
    with _App() as (cfg, a):
        a.store.save_post(_post(1, 2, entities=["OpenAI", "ChatGPT"], topic="OpenAI Skydive computer control",
                                title="ChatGPT Skydive duyuruldu: Bilgisayarlar sesle kontrol edilecek"))
        a.store.save_post(_post(2, 5, entities=["OpenAI"], topic="OpenAI livestream announcement", preview=True,
                                title="OpenAI yeni bir duyuru için canlı yayın düzenliyor"))
        a.store.save_post(_post(3, 3, entities=["Apple"], topic="Apple Watch update", title="Apple Watch güncellendi"))
        queue = [_q("OpenAI ChatGPT voice computer control feature", 8, ["OpenAI", "ChatGPT"]),
                 _q("OpenAI unveils GPT-7", 9, ["OpenAI", "GPT-7"]),
                 _q("Apple Vision Air launched", 9, ["Apple"]),
                 _q("Samsung Galaxy Ring 2", 8, ["Samsung"]),
                 _q("OpenAI hires new CFO", 6, ["OpenAI"])]
        dec = lambda: {0: {"action": "publish", "target": "", "must_read": 8, "reason": "yeni"},  # noqa: E731
                       1: {"action": "publish", "target": "", "must_read": 9, "reason": "yeni"},
                       2: {"action": "publish", "target": "", "must_read": 9, "reason": "yeni"},
                       3: {"action": "publish", "target": "", "must_read": 8, "reason": "yeni"},
                       4: {"action": "skip", "target": "", "must_read": 6, "reason": "küçük"}}
        seen = {}

        def fake(model, system, user, schema, **k):
            assert "checks" in schema["properties"]
            seen["user"] = user
            return {"checks": [{"cid": "c1", "same_as": "p01", "fulfils": "", "reason": "Aynı Skydive duyurusu."},
                               {"cid": "c2", "same_as": "", "fulfils": "p02", "reason": "Canlı yayında duyurulan model."},
                               {"cid": "c3", "same_as": "p09", "fulfils": "", "reason": "listede olmayan id"}]}
        a.llm.json = fake
        out = a._same_event(queue, dec(), a._covered(48))
        assert "CANDIDATE c1" in seen["user"] and "p01" in seen["user"] and "CANDIDATE c4" not in seen["user"]
        assert "CANDIDATE c5" not in seen["user"]                          # yalnızca "yeni haber" kararları sorulur
        assert out[0]["action"] == "skip" and out[0]["target"] == "p01" and "aynı olay" in out[0]["reason"]
        assert [c["name"] for c in a.store.load_post("p01")["coverage"]] == ["Kaynak"]   # veren site haberi büyütür
        assert out[1]["action"] == "publish" and out[1]["replaces"] == "p02"            # ön izlemenin asıl olayı
        assert out[2]["action"] == "publish" and out[3]["action"] == "publish"          # bilinmeyen id / ilgisiz şirket
        from haberbot.llm import LLMError

        def boom(*a_, **k):
            raise LLMError("HTTP 503")
        a.llm.json = boom
        assert a._same_event(queue, dec(), a._covered(48)) == dec()       # yapay zeka yoksa yönetmenin kararı geçerli
        cfg.raw["editorial"]["same_event_check"] = False
        a.llm.json = fake
        assert a._same_event(queue, dec(), a._covered(48)) == dec()


def test_edit_uses_llm_and_falls_back():
    with _App() as (cfg, a):
        queue = [_q("Starship reaches orbit", 9, ["SpaceX"]), _q("Vivo unboxing", 6, ["Vivo"])]
        dec = a._edit(queue, slots=2)                                      # test modu yönetmeni: masa puanı ≥8 → yayınla
        assert dec[0]["action"] == "publish" and dec[1]["action"] == "skip"
        for i, q in enumerate(queue):
            a._edit_log(q, dec[i]["action"], dec[i])
        txt = a.edit_text()
        assert "Starship" in txt and "elendi" in txt
        from haberbot.llm import LLMError

        def boom(*a_, **k):
            raise LLMError("HTTP 503")
        a.llm.json = boom
        dec = a._edit(queue, slots=2)                                      # yönetmen yoksa masa puanı + eşik
        assert dec[0]["action"] == "publish" and dec[1]["action"] == "hold"


def test_update_story_in_place():
    with _App() as (cfg, a):
        a.tg = a.tg or MockTelegram(cfg.root / "tg")
        post = _post(1, 5, publish_mode="manual", telegram={"message_id": 5}, entities=["OpenAI", "Florida OpenAI"], title="Florida OpenAI modelini inceliyor")
        a.store.save_post(post)
        it = {"key": "k2", "url": "https://new.com/x", "credit": "The Verge", "title": "Florida asks OpenAI to halt model",
              "kind": "media", "source": "The Verge", "summary": "", "published": iso(now_utc())}
        d = a.create_update(a.store.load_post("p01"), {"must_read": 8, "entities": ["OpenAI", "Florida"], "topic": "Florida asks OpenAI to halt model"}, [it])
        assert d["update_of"] == "p01" and a.store.load_draft(d["id"])["status"] == "pending"
        kb = a._keyboard(d, "pending")
        assert kb[0][0]["text"].startswith("🔄") and "GÜNCELLEME" in a._caption(d, "pending")
        assert a._on_button("p", d["id"]).startswith("🔄")
        p = a.store.load_post("p01")
        assert p["slug"] == "haber-1" and len(p["sources"]) == 2 and p["updates"][0]["sources"] == ["The Verge"]
        assert p.get("refreshed_at") and not a.store.load_draft(d["id"])
        assert p["title"] != post["title"]                                  # metin yeni gelişmeyle yenilendi
        sb = SiteBuilder(cfg)
        sb.build()
        art = (cfg.out_dir / cfg.post_path(p) / "index.html").read_text(encoding="utf-8")
        assert 'class="upd"' in art and "Güncellendi" in art


def test_recently_rejected_is_remembered():
    with _App() as (cfg, a):
        d = {**_post(3, 1), "status": "rejected", "created_at": iso(now_utc())}
        a.store.save_draft(d)
        a.store.archive_draft(d, "rejected")
        rec = a.store.recent_archive(72)
        assert rec and rec[0]["id"] == "p03"
        cov = a._covered(48)
        assert any(c["id"] == "p03" and c["status"] == "rejected" for c in cov)


def test_cover_lines_backfill_and_gating():
    with _App() as (cfg, a):
        a.store.save_post(_post(1, 2, image={"source": "cover", "cover_v": 1}))
        assert not a._cover_ready(a.store.load_post("p01"))
        a.backfill_cover_lines()
        p = a.store.load_post("p01")
        assert p["cover_headline"] and a._cover_ready(p)
        assert a._cover_line("OpenAI", "") == {}                           # tek sözcük kapak başlığı olmaz
        assert a._cover_line("Apple'a 5,7 milyar dolar ceza", "yok") == {"cover_headline": "Apple'a 5,7 milyar dolar ceza",
                                                                         "cover_highlight": ""}


def test_home_one_story_per_company_in_showcase():
    with _App() as (cfg, a):
        for i, ent in enumerate(["Honor", "Honor", "Honor", "OpenAI", "OpenAI", "Apple", "Tesla", "Sony", "Xbox", "Google",
                                 "Meta", "Nvidia", "BYD", "Samsung", "Nintendo", "Rivian", "Valve", "AMD", "Intel", "Epic",
                                 "Uber", "Spotify"]):
            a.store.save_post(_post(i, hours=i, appeal=8, tags=[ent], entities=[ent]))
        SiteBuilder(cfg).build()
        home = (cfg.out_dir / "index.html").read_text(encoding="utf-8")
        slider = re.findall(r'class="slide[^"]*"[^>]*data-id="(p\d+)"', home)
        top = re.findall(r'data-id="(p\d+)"', re.search(r'data-top>(.*?)</div>\s*</section>', home, re.S).group(1))
        shown = slider + top
        ents = [json.loads((cfg.posts_dir / f"{pid}.json").read_text())["entities"][0] for pid in shown]
        assert len(ents) == len(set(ents)), ents                          # vitrinde her şirketten tek haber
        assert ents.count("Honor") == 1


def test_no_daily_quota_and_backlog_reselection():
    with _App() as (cfg, a):
        a.store.bump(a.today(), "drafts", 40)                              # bugün çok haber geldi: adet sınırı yok
        queue = [_q("Starship reaches orbit", 9, ["SpaceX"]), _q("New Sony camera", 8, ["Sony"]),
                 _q("Minor app update", 7, ["Foo"]), _q("Big launch", 8, ["Bar"])]
        dec = {i: {"action": "publish", "target": "", "must_read": q["story"]["importance"], "reason": ""}
               for i, q in enumerate(queue)}
        out = a._guard(queue, dec, slots=2, min_score=8, covered=a._covered(48))
        assert out[0]["action"] == "publish" and out[1]["action"] == "publish"   # eşiği geçen gelir
        assert out[2]["action"] == "skip"                                         # eşiğin altı gelmez
        assert out[3]["action"] == "hold"                                         # turda yer yoksa sonraki tura kalır
        # onay bekleyen yığın yeni ölçütlerle bir kez elden geçer
        for i in range(8):
            d = {**_post(10 + i, 1, entities=[f"E{i}"]), "status": "pending", "created_at": iso(now_utc()),
                 "importance": 9 if i < 3 else 6, "telegram": {"message_id": 100 + i}}
            a.store.save_draft(d)
        a.reselect_pending()
        left = a.store.drafts("pending")
        assert len(left) == 3 and all(d["importance"] == 9 for d in left)   # eşiği geçenlerin hepsi kalır
        assert a.state["reselect_v"] and a.store.count(a.today(), "culled") == 5
        outbox = (cfg.data_dir / "_mock" / "outbox.jsonl").read_text(encoding="utf-8")
        assert "SEÇKİ DIŞI" in outbox and "Seçki daraltıldı" in outbox
        a.reselect_pending()                                               # ikinci kez çalışmaz
        assert len(a.store.drafts("pending")) == 3


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


def test_turkish_press_boost_and_credible_leaks():
    from haberbot import policy
    with _App() as (cfg, a):
        cfg.raw.setdefault("editorial", {}).update({"tr_press_boost": True, "allow_leaks": True})
        q = _q("Opel Combo Türkiye'de satışa sunuldu", 7, ["Opel"])
        q["items"] = [{**q["items"][0], "credit": "LOG"}, {**q["items"][0], "url": "https://sdn/1", "credit": "ShiftDelete.Net"}]
        lone = _q("Yerel bir duyuru", 7, ["Foo"])
        dec = {0: {"action": "skip", "target": "", "must_read": 6, "reason": "rutin"},
               1: {"action": "skip", "target": "", "must_read": 6, "reason": "rutin"}}
        out = a._guard([q, lone], dec, slots=4, min_score=7, covered=a._covered(48))
        assert out[0]["action"] == "publish" and "Türk teknoloji basını" in out[0]["reason"]
        assert out[1]["action"] == "skip"                                  # tek ve yabancı kaynak: yükseltilmez
        leak = {"flags": ["iddia"], "confidence": "orta", "importance": 8}
        assert policy.hard_reason(cfg, leak) is None                       # güvenilir sızıntı yayınlanabilir
        assert policy.hard_reason(cfg, {**leak, "confidence": "dusuk"})    # güveni düşük: yayınlanmaz
        assert policy.hard_reason(cfg, {**leak, "flags": ["iddia", "hassas"]})
        cfg.raw["editorial"]["allow_leaks"] = False
        assert policy.hard_reason(cfg, leak)

def test_unrelated_story_never_updates_published_article():
    with _App() as (cfg, a):
        car = _post(12, 3, cat="otomotiv", title="Ford Ranger Raptor Türkiye'de satışta",
                    entities=["Ford", "Ford Ranger Raptor"], hero_stat="7.669.000 TL", hero_stat_label="Fiyat")
        a.store.save_post(car)
        wrong = _q("Gemini 4 Live Translate launched", 9, ["Google", "Gemini"], dup="s:p12", cat="super-zeka")
        cfg.raw["editorial"]["min_outlets"] = 0
        for action in ("publish", "update"):
            dec = {0: {"action": action, "target": "p12" if action == "update" else "", "must_read": 9, "reason": ""}}
            assert a._guard([wrong], dec, slots=2, min_score=7, covered=a._covered())[0]["action"] == "publish"
        assert a.create_update(car, wrong["story"], wrong["items"]) is None
        assert a.apply_update({"id": "x", "update_of": "p12", "title": "Google Gemini çıktı",
                               "category": "otomotiv", "entities": ["Ford"]}) is None
        assert a.store.load_post("p12")["hero_stat"] == "7.669.000 TL"

def test_same_brand_different_product_is_not_the_same_story():
    old = {"title": "Apple AirPods Pro 4 tanıtıldı", "entities": ["Apple"], "category": "teknoloji"}
    assert not _AppSubject(old, {"topic": "Apple iPhone Duo launch", "entities": ["Apple"], "category": "teknoloji"})
    assert _AppSubject(old, {"topic": "Apple AirPods Pro 4 price update", "entities": ["Apple"], "category": "teknoloji"})

def _AppSubject(old, new):
    from haberbot.app import App
    return App._same_update_subject(old, new)


def test_mid_level_foreign_single_source_waits():
    """Orta önemdeki yabancı haberi tek site yazmışsa ikinci yayın beklenir; Türkiye haberi, resmi duyuru ve 8+ beklemez."""
    with _App() as (cfg, a):
        cfg.raw["editorial"].update({"min_outlets": 0, "single_source_min": 8})
        queue = [_q("Anker MagGo Power Bank 2 appears at FCC", 7, ["Anker"]),
                 _q("Turkcell 5G tarifeleri Türkiye'de başladı", 7, ["Turkcell", "Türkiye"]),
                 _q("Nintendo unveils new console", 8, ["Nintendo"]),
                 _q("Apple releases update", 7, ["Apple"]),
                 _q("Bluetooth 7 announced", 7, ["Bluetooth"])]
        queue[3]["items"][0]["kind"] = "official"
        queue[4]["items"].append({**queue[4]["items"][0], "credit": "İkinci", "url": "https://i.com/1"})
        dec = {i: {"action": "publish", "target": "", "must_read": q["story"]["importance"], "reason": ""} for i, q in enumerate(queue)}
        out = a._guard(queue, dec, slots=9, min_score=7, covered=[])
        assert [out[i]["action"] for i in range(5)] == ["hold", "publish", "publish", "publish", "publish"]
        assert out[0]["reason"].startswith("tek kaynak")            # tur sınırına takılmadan bekler


def test_collapsed_body_is_rewritten_then_split():
    """Aralık 2026: 31 haberde satır sonları kaybolmuş, alt başlıklar "## " diye paragrafın içinde kalmıştı."""
    from haberbot.textfix import collapsed, reflow
    lead = "Şirket yeni aracını duyurdu ve ayrıntıları paylaştı. " * 4
    flat = f"{lead}## Neler değişiyor? {lead}Seçenekler şöyle: * Birinci * İkinci Bu liste büyüyecek. **Neden önemli?** Fiyat düşüyor."
    assert collapsed(flat)
    out = reflow(flat, ["Neler değişiyor?", "¶Bu liste"])
    assert "\n\n## Neler değişiyor?\n\nŞirket" in out and "\n* Birinci\n* İkinci\n\nBu liste" in out
    assert out.endswith("\n\n**Neden önemli?** Fiyat düşüyor.") and not collapsed(out)
    assert not collapsed("Kısa haber.\n\n## Başlık\n\nMetin.")
    with _App() as (cfg, a):
        bodies = [flat, "Giriş cümlesi.\n\n## Başlık\n\nDüzgün metin.\n\n**Neden önemli?** Fiyat düşüyor."]
        real, asked = a.llm.json, []

        def fake(model, system, user, schema, **k):
            res = real(model, system, user, schema, **k)
            if "body" in schema["properties"]:
                asked.append(user)
                res["body"] = bodies[min(len(asked) - 1, 1)]
            return res
        a.llm.json = fake
        src = [{"credit": "K", "kind": "media", "title": "Yeni araç", "url": "https://k.com/1", "text": "Metin"}]
        assert a._write(src)["body"] == bodies[1] and len(asked) == 2 and "satır sonuyla" in asked[1]

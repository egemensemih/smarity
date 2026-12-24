"""Instagram otomatik paylaşım testleri (ağ yok: Instagram istemcisi sahte)."""
import re
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haberbot import app as appmod  # noqa: E402
from haberbot import instagram as ig  # noqa: E402
from haberbot.config import ROOT, Config  # noqa: E402
from haberbot.util import iso, now_utc  # noqa: E402


def test_seal_roundtrip_and_tamper():
    blob = ig.seal("secret-A", "IGAAT-refreshed-token")
    assert ig.unseal("secret-A", blob) == "IGAAT-refreshed-token"
    assert ig.unseal("secret-B", blob) is None           # başka anahtarla açılmaz
    raw = bytearray(ig.base64.urlsafe_b64decode(blob))
    raw[20] ^= 1
    assert ig.unseal("secret-A", ig.base64.urlsafe_b64encode(bytes(raw)).decode()) is None  # değişiklik fark edilir
    assert "IGAAT" not in blob


def test_token_store():
    data = {}
    ts = ig.TokenStore("secret-A", data)
    assert ts.token == "secret-A" and ts.refresh_due()
    ts.save("new-token", 60 * 86400)
    assert ig.TokenStore("secret-A", data).token == "new-token"
    assert 59 < ts.days_left() <= 60 and not ts.refresh_due()
    # kullanıcı gizli anahtarı değiştirdi → yeni anahtar kullanılır
    assert ig.TokenStore("secret-B", data).token == "secret-B"
    assert ig.TokenStore("secret-B", data).days_left() is None


def test_error_classification():
    assert ig.InstagramError("x", 190).auth
    assert not ig.InstagramError("x", 100).auth
    assert ig.InstagramError("x", 100, 33).auth


class FakeIG:
    calls = []

    def __init__(self, token, version="v25.0", timeout=60, ig_id=""):
        self.token = token
        self.fb = ig.is_fb_token(token)

    def me(self):
        return {"id": "178", "user_id": "178", "username": "smarity"}

    def refresh(self):
        raise ig.InstagramError("too new", 190)

    def carousel(self, target, urls, caption):
        FakeIG.calls.append(("carousel", target, tuple(urls), caption))
        if target == "me":
            raise ig.InstagramError("Unsupported post request", 100)
        return "M1", "https://www.instagram.com/p/abc/"

    def story(self, target, url):
        FakeIG.calls.append(("story", target, url))
        return "S1"


def _app(tmp: Path):
    raw = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    raw["social"]["instagram_hours"] = [0, 24]
    raw["social"]["instagram_every_post"] = True
    raw["social"]["instagram_visual_check"] = False   # görsel kontrolü ayrı testte
    raw["social"]["instagram_provider"] = "meta"      # test anahtarı Meta biçiminde değil; Zernio ayrı testte
    cfg = Config(raw=raw, root=tmp, site_url="https://example.github.io/smarity", mock=True,
                 instagram_token="SECRET-TOKEN", telegram_chat_id="1")
    return appmod.App(cfg)


def test_queue_and_publish_flow():
    FakeIG.calls = []
    appmod.Instagram, appmod.head_ok = FakeIG, (lambda url: 200)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        post = {"id": "p1", "slug": "ornek-haber", "title": "Örnek haber başlığı", "summary": "Kısa özet.",
                "category": "teknoloji", "tags": ["Apple"], "body": "Metin.", "sources": [{"name": "Apple", "url": "https://a"}],
                "published_at": iso(now_utc())}
        a.store.save_post(post)
        assert a.ig_enabled
        a._send_social(post)                          # otomatik modda sıraya girer
        assert [x["id"] for x in a.state["ig_queue"]] == ["p1"]
        assert not a.ig_enqueue(post)                 # iki kez girmez
        a.ig_tick()
        assert a.state["ig_queue"] == []
        assert a.state["ig_done"][-1]["permalink"].endswith("/p/abc/")
        assert a.store.count(a.today(), "instagram") == 1
        assert a.store.ig["target"] == "178"          # "me" desteklenmeyince hesap numarasına geçti
        kinds = [c[0] for c in FakeIG.calls]
        assert kinds == ["carousel", "carousel"]
        assert FakeIG.calls[1][2][0] == "https://example.github.io/smarity/ig/p1-post.jpg"
        assert "profildeki bağlantıda" in FakeIG.calls[1][3]
        # aynı turda ikinci haber boşluk süresi dolmadan paylaşılmaz
        post2 = {**post, "id": "p2", "slug": "ikinci"}
        a.store.save_post(post2)
        a.ig_enqueue(post2)
        a.ig_tick()
        assert [x["id"] for x in a.state["ig_queue"]] == ["p2"]
        # iptal ve geri alma düğmeleri
        assert a._on_button("x", "p2").startswith("🚫")
        assert a.state["ig_queue"] == []
        assert a._on_button("q", "p2").startswith("📸")
        # siteden kaldırılan haber sıradan düşer
        a._on_button("d", "p2")
        assert a.state["ig_queue"] == []
        out = (Path(t) / "data" / "_mock" / "outbox.jsonl").read_text(encoding="utf-8")
        assert "Instagram&#x27;da paylaşıldı" in out or "Instagram'da paylaşıldı" in out
        a.store.save()
        assert "SECRET-TOKEN" not in (Path(t) / "data" / "instagram.json").read_text()


def test_fb_system_user_token():
    """Meta'nın yeni "Unified login" kurulumu: EAA… anahtarı graph.facebook.com'da, hesap numarasıyla çalışır."""
    cli = ig.Instagram("EAAtest", ig_id="1784")
    assert cli.fb and cli.base.startswith("https://graph.facebook.com/")
    assert not ig.Instagram("IGAAtest").fb and ig.Instagram("IGAAtest").base.startswith("https://graph.instagram.com/")
    seen = []
    cli._req = lambda method, path, **params: seen.append(path) or {"id": "1784", "username": "smarityco"}
    assert cli.me() == {"id": "1784", "user_id": "1784", "username": "smarityco"} and seen == ["1784"]
    try:
        cli.refresh()
        raise AssertionError("sistem kullanıcısı anahtarı yenilenmemeli")
    except ig.InstagramError:
        pass
    FakeIG.calls = []
    appmod.Instagram, appmod.head_ok = FakeIG, (lambda url: 200)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a.cfg.instagram_token = "EAA-SECRET-TOKEN"
        post = {"id": "p1", "slug": "ornek-haber", "title": "Örnek haber başlığı", "summary": "Kısa özet.",
                "category": "teknoloji", "tags": ["Apple"], "body": "Metin.", "sources": [{"name": "Apple", "url": "https://a"}],
                "published_at": iso(now_utc())}
        a.store.save_post(post)
        a.ig_enqueue(post)
        a.ig_tick()
        assert a.state["ig_queue"] == [] and FakeIG.calls[0][1] == "178"   # "me" denenmeden doğrudan hesap numarası
        a.store.save()
        assert "EAA-SECRET-TOKEN" not in (Path(t) / "data" / "instagram.json").read_text()


def test_try_latest_command():
    FakeIG.calls = []
    appmod.Instagram, appmod.head_ok = FakeIG, (lambda url: 200)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        for i, h in ((1, 5), (2, 1)):
            a.store.save_post({"id": f"p{i}", "slug": f"haber-{i}", "title": f"Haber {i}", "summary": "Özet.",
                               "category": "teknoloji", "tags": [], "body": "Metin.", "sources": [{"name": "A", "url": "https://a"}],
                               "published_at": iso(now_utc() - timedelta(hours=h))})
        a.cfg.raw["social"]["instagram_every_post"] = False
        a._send_social(a.store.load_post("p2"))                     # her haber otomatik sıraya girmez
        assert not a.state.get("ig_queue")
        assert "Haber 2" in a.ig_try_latest()                       # en yeni haber
        assert [x["id"] for x in a.state["ig_queue"]] == ["p2"]
        assert "Haber 1" in a.ig_try_latest()                       # sıradaki atlanır, bir öncekine geçer
        a.cfg.instagram_token = ""
        assert "bağlı değil" in a.ig_try_latest()


def _pub(i, hours, appeal, photo=True, **kw):
    return {"id": f"s{i}", "slug": f"sosyal-{i}", "title": f"Sosyal haber {i}", "summary": "Kısa özet.",
            "category": "teknoloji", "tags": [], "body": "Metin.", "sources": [{"name": "A", "url": "https://a"}],
            "published_at": iso(now_utc() - timedelta(hours=hours)), "appeal": appeal, "importance": appeal, **kw}


def test_social_desk_selects_and_limits():
    """Sosyal medya masası: her haber paylaşılmaz; gönderi ve hikâye günlük sınırları ve alt puanlar uygulanır."""
    FakeIG.calls = []
    appmod.Instagram, appmod.head_ok = FakeIG, (lambda url: 200)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a.cfg.raw["social"].update({"instagram_every_post": False, "instagram_daily_posts": 1, "instagram_daily_stories": 3,
                                    "instagram_post_hours": None, "instagram_story_hours": None})
        a.vis.best_photo = lambda d: {"credit": "Kaynak", "w": 1600, "h": 900} if d.get("photo") else None
        posts = [_pub(1, 1, 9, photo=True), _pub(2, 1, 9, photo=True), _pub(3, 1, 5), _pub(4, 1, 8), _pub(5, 1, 8)]
        for p in posts:
            p["photo"] = True
            a.store.save_post(p)
            a._send_social(p)
        q = {x["id"]: x["format"] for x in a.state["ig_queue"]}
        assert q == {"s1": "post", "s2": "story", "s4": "story", "s5": "story"}            # 1 gönderi hakkı; ilgisiz haber elendi
        assert a.store.load_post("s5")["social"]["reason"]                   # hikâye hakkı doldu: gerekçe yazıldı
        assert a.store.load_post("s3")["social"]["format"] == "none"
        assert a.ig_budget() == (0, 0)
        # düğmeler: gönderiyi hikâyeye indir, hikâyeyi paylaşma (hak geri döner)
        assert "Hikâye" in a._on_button("y", "s1")
        assert a._on_button("x", "s4").startswith("🚫") and a.ig_budget() == (1, 0)
        # sıradaki hikâye yalnızca hikâye olarak paylaşılır; profil sayfası için haberde işaret kalır
        a.ig_tick()
        assert [c[0] for c in FakeIG.calls] == ["story", "story"][:len(FakeIG.calls)] and FakeIG.calls[0][0] == "story"
        assert a.store.load_post("s1")["ig"]["format"] == "story"


def test_manset_cards_and_instagram_page():
    """Manşet tarzı kartlar doğru boyutta üretilir; /instagram/ sayfası paylaşılan haberleri listeler."""
    from PIL import Image
    from haberbot.site import SiteBuilder
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a.cfg.raw["social"]["card_style"] = "manset"
        a.cfg.images_dir.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1600, 900), (40, 90, 160)).save(a.cfg.images_dir / "m1-g0.webp")
        post = _pub(1, 1, 9, image={"source": "photo", "photo": "m1-g0.webp"},
                    photos=[{"file": "m1-g0.webp", "credit": "Apple", "w": 1600, "h": 900}],
                    carousel_points=["Birinci madde.", "İkinci madde.", "Üçüncü madde."])
        post["id"] = "m1"
        a.store.save_post(post)
        assert a.vis.best_photo(post)["credit"] == "Apple"
        sizes = {k: Image.open(a._card(post, k)).size for k in ("post", "c2", "c3", "story")}
        assert sizes == {"post": (1080, 1350), "c2": (1080, 1350), "c3": (1080, 1350), "story": (1080, 1920)}
        post2 = {**_pub(2, 2, 8), "ig": {"format": "story", "at": iso(now_utc())}}
        a.store.save_post(post2)
        if a._vis:
            a._vis.close()
            a._vis = None
        SiteBuilder(a.cfg).build()
        page = (a.cfg.out_dir / "instagram" / "index.html").read_text(encoding="utf-8")
        assert "Sosyal haber 2" in page and "Sosyal haber 1" not in page


class Director:
    """Görsel yönetmen yerine sırayla verilen yanıtları döndürür (yanıt kalmazsa hata verir)."""
    def __init__(self, answers):
        self.answers, self.seen = list(answers), []

    def json(self, model, system, user, schema, max_tokens=4000, effort=None, images=None):
        self.seen.append((user, len(images or [])))
        if not self.answers:
            raise RuntimeError("yanıt yok")
        return self.answers.pop(0)


def test_visual_check_variants():
    """Görsel yönetmen: kartlar onaylanmadan paylaşılmaz; önerdiği hâl denenir; hiçbiri geçmezse haber düşer."""
    from PIL import Image
    FakeIG.calls = []
    appmod.Instagram, appmod.head_ok = FakeIG, (lambda url: 200)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a.cfg.raw["social"].update({"card_style": "manset", "instagram_visual_check": True})
        a.cfg.images_dir.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1600, 900), (40, 90, 160)).save(a.cfg.images_dir / "v-g0.webp")
        photo = {"image": {"source": "photo", "photo": "v-g0.webp"},
                 "photos": [{"file": "v-g0.webp", "credit": "Apple", "w": 1600, "h": 900}],
                 "carousel_points": ["Birinci madde.", "İkinci madde.", "Üçüncü madde."]}
        posts = []
        for i in (1, 2, 3):
            p = {**_pub(i, 1, 9, **photo), "id": f"v{i}"}
            a.store.save_post(p)
            posts.append(p)
        out = Path(t) / "_site"
        # 1) tam ekran fotoğraf geçmez, yönetmen "kırpmadan göster" der → ikinci hâl geçer
        a.llm = Director([{"ok": False, "score": 4, "issues": ["Kapak: başlık fotoğraftaki yazıyla çakışıyor"],
                           "fix": "contain_photo", "reason": "Kırpma kötü"},
                          {"ok": True, "score": 8, "issues": [], "fix": "none", "reason": "Uygun"}])
        a.ig_enqueue(posts[0])
        a.ig_tick()
        assert FakeIG.calls == [] and a.state["ig_queue"][0].get("vok") is None   # onaysız paylaşılmaz
        assert a.stage_instagram(out) == 4
        it = a.state["ig_queue"][0]
        assert it["vok"] and it["variant"] == "contain" and it["vtried"] == ["auto", "contain"]
        assert a.llm.seen[0][1] == 4 and "full width" in a.llm.seen[0][0] and "uncropped" in a.llm.seen[1][0]
        assert sorted(x.name for x in (out / "ig").iterdir()) == ["v1-c2.jpg", "v1-c3.jpg", "v1-post.jpg", "v1-story.jpg"]
        a.ig_tick()
        assert a.state["ig_queue"] == [] and FakeIG.calls[0][0] == "carousel"
        # 2) hikâye: fotoğraf ilgisiz → fotoğrafsız hâl de geçmez → paylaşılmaz, günlük hak geri döner
        a.llm = Director([{"ok": False, "score": 3, "issues": ["Hikâye: fotoğraf haberle ilgisiz"], "fix": "no_photo",
                           "reason": "Fotoğraf yanlış"},
                          {"ok": False, "score": 5, "issues": ["Hikâye: zemin boş duruyor"], "fix": "skip", "reason": "Zayıf"}])
        a.ig_enqueue(posts[1], fmt="story")
        a._ig_day().append({"id": "v2", "format": "story", "at": iso(now_utc()), "title": "x"})
        assert a.stage_instagram(out) == 0
        assert a.state["ig_queue"] == [] and not any(x["id"] == "v2" for x in a._ig_day())
        assert a.llm.seen[1][1] == 1 and "no photo" in a.llm.seen[1][0]
        assert a.store.load_post("v2")["social"]["vfail"]["format"] == "story"
        outbox = (Path(t) / "data" / "_mock" / "outbox.jsonl").read_text(encoding="utf-8")
        assert "kontrolden geçmedi" in outbox and "zemin boş duruyor" in outbox
        # sahibi "Yine de paylaş" derse kontrol atlanır
        assert "atlanarak" in a._on_button("k", "v2")
        assert a.state["ig_queue"][0]["vok"] and a.state["ig_queue"][0]["format"] == "story"
        a._on_button("x", "v2")
        # 3) yapay zeka yanıt vermezse kart siteye konmaz, haber sırada kalır (sonraki turda yeniden denenir)
        a.llm = Director([])
        a.ig_enqueue(posts[2], fmt="story")
        assert a.stage_instagram(out) == 0
        it = a.state["ig_queue"][0]
        assert it["id"] == "v3" and not it.get("vok") and it["verr"] == 1 and it["vtried"] == []
        assert "Görsel kontrolü bekleyen: 1" in a.instagram_status()


def test_fb_me_falls_back_to_pages():
    """Ayardaki hesap numarası okunamazsa anahtarın eriştiği sayfalardaki Instagram hesabı bulunur."""
    cli = ig.Instagram("EAAtest", ig_id="999")

    def req(method, path, **params):
        if path == "999":
            raise ig.InstagramError("Object does not exist", 100, 33)
        if path == "me/accounts":
            return {"data": [{"id": "p1"}, {"id": "p2", "instagram_business_account": {"id": "1784"}}]}
        return {"id": path, "username": "smarityco"}
    cli._req = req
    assert cli.me()["id"] == "1784"
    cli2 = ig.Instagram("EAAtest", ig_id="999")
    cli2._req = lambda method, path, **params: (_ for _ in ()).throw(ig.InstagramError("Invalid token", 190))
    try:
        cli2.me()
        raise AssertionError("hata yutulmamalı")
    except ig.InstagramError as e:
        assert e.code == 190
    # teşhis: anahtarın kimliği, izinleri ve eriştiği sayfalar (anahtarın kendisi yazılmaz)
    cli3 = ig.Instagram("EAAsecret", ig_id="999")
    answers = {"me": {"id": "5", "name": "Smarity Bot"},
               "me/permissions": {"data": [{"permission": "instagram_basic", "status": "granted"},
                                           {"permission": "pages_show_list", "status": "declined"}]},
               "me/accounts": {"data": [{"name": "Smarity", "instagram_business_account": {"id": "1", "username": "smarityco"}},
                                        {"name": "Boş sayfa"}]}}
    cli3._req = lambda method, path, **params: answers[path]
    dg = cli3.diagnose()
    assert dg["perms"] == ["instagram_basic"] and dg["pages"][0]["ig"] == "smarityco" and dg["pages"][1]["ig"] == ""
    assert "EAAsecret" not in str(dg)
    # sorun /instagram durumunda görünür
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a._ig_problem("erişim anahtarı çalışmıyor (Invalid token)")
        assert "Son sorun" in a.instagram_status() and "Invalid token" in a.instagram_status()
        a.state["ig_diag"] = {**dg, "at": iso(now_utc())}
        st = a.instagram_status()
        assert "İzinler: instagram_basic" in st and "Boş sayfa → Instagram bağlı değil" in st


class BlockedIG(FakeIG):
    tries = 0

    def me(self):
        BlockedIG.tries += 1
        raise ig.InstagramError("API access blocked.", 200)


def test_blocked_access_backs_off():
    """Meta erişimi engellediğinde bot her turda yoklamaz; bekler, anahtar değişince ya da /instagram dene ile yeniden dener."""
    BlockedIG.tries = 0
    appmod.Instagram, appmod.head_ok = BlockedIG, (lambda url: 200)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a.cfg.instagram_token = "EAA-TOKEN-1"
        post = _pub(1, 1, 9)
        a.store.save_post(post)
        a.ig_enqueue(post)
        a.ig_tick()
        assert BlockedIG.tries == 1 and a.state["ig_pause"]["until"]
        assert "Sorunu düzelt" in a.state["ig_problem"]["text"]
        for _ in range(3):                     # sonraki turlar: Meta'ya istek gitmez
            a._ig = None
            a.ig_tick()
        assert BlockedIG.tries == 1 and a.state["ig_queue"]
        a._ig = None
        a.cfg.instagram_token = "EAA-TOKEN-2"   # yeni anahtar: hemen denenir
        a.ig_tick()
        assert BlockedIG.tries == 2
        a._ig = None
        a.ig_try_latest()                       # /instagram dene: bekleme biter
        a.ig_tick()
        assert BlockedIG.tries == 3


class _Resp:
    def __init__(self, code, body):
        self.status_code, self._b = code, body

    def json(self):
        return self._b


def test_zernio_client():
    """Zernio: hesap bulunur; carousel ve hikâye doğru gövdeyle, tekrar anahtarıyla gönderilir; hatalar sınıflandırılır."""
    cli = ig.Zernio("zk_SECRET", account_id="")
    sent = []

    def fake(method, url, json=None, params=None, headers=None, timeout=None):
        sent.append((method, url, json, headers or {}))
        if url.endswith("/accounts"):
            return _Resp(200, {"accounts": [{"_id": "a1", "platform": "twitter", "username": "x"},
                                            {"_id": "a2", "platform": "instagram", "username": "smarityco"}]})
        if json and json["platforms"][0].get("platformSpecificData"):
            return _Resp(201, {"post": {"_id": "p2", "status": "published",
                                        "platforms": [{"platform": "instagram", "status": "published"}]}})
        return _Resp(201, {"post": {"_id": "p1", "status": "published",
                                    "platforms": [{"platform": "instagram", "status": "published",
                                                   "platformPostUrl": "https://www.instagram.com/p/X/"}]}})
    cli.s.request = fake
    assert cli.me() == {"id": "a2", "user_id": "a2", "username": "smarityco"}
    cli.ref = "h1-0"
    assert cli.carousel("a2", ["https://s/1.jpg", "https://s/2.jpg", "https://s/3.jpg"], "Başlık") == \
        ("p1", "https://www.instagram.com/p/X/")
    body, hdr = sent[-1][2], sent[-1][3]
    assert sent[-1][1].endswith("/api/v1/posts") and body["publishNow"] and body["content"] == "Başlık"
    assert [m["url"] for m in body["mediaItems"]] == ["https://s/1.jpg", "https://s/2.jpg", "https://s/3.jpg"]
    assert body["platforms"] == [{"platform": "instagram", "accountId": "a2"}] and hdr["Idempotency-Key"]
    key1 = hdr["Idempotency-Key"]
    assert cli.story("a2", "https://s/st.jpg") == "p2"
    sb = sent[-1][2]
    assert sb["platforms"][0]["platformSpecificData"] == {"contentType": "story"} and "content" not in sb
    cli.ref = "h1-1"                                     # yeni deneme: yeni tekrar anahtarı
    cli.carousel("a2", ["https://s/1.jpg"], "x")
    assert sent[-1][3]["Idempotency-Key"] != key1
    # hatalar: başarısız paylaşım, yetki, geçici
    cli.s.request = lambda *a, **k: _Resp(207, {"post": {"_id": "p3", "platforms": [
        {"status": "failed", "platformError": "Media download failed"}]}})
    try:
        cli.carousel("a2", ["https://s/1.jpg"], "x")
        raise AssertionError("başarısız paylaşım hata vermeli")
    except ig.InstagramError as e:
        assert "Media download failed" in str(e) and not e.auth
    cli.s.request = lambda *a, **k: _Resp(401, {"error": {"message": "Invalid API key zk_SECRET", "type": "authentication_error"}})
    try:
        cli.me()
        raise AssertionError
    except ig.InstagramError as e:
        assert e.auth and "zk_SECRET" not in str(e)
    cli.s.request = lambda *a, **k: _Resp(429, {"error": {"message": "Too many"}})
    try:
        cli.story("a2", "https://s/st.jpg")
        raise AssertionError
    except ig.InstagramError as e:
        assert e.transient and not e.auth


class FakeZernio(FakeIG):
    kind, fb, ref = "zernio", False, ""
    refs = []

    def __init__(self, key, account_id="", timeout=90):
        self.key = key

    def me(self):
        return {"id": "z9", "user_id": "z9", "username": "smarityco"}

    def carousel(self, target, urls, caption):
        FakeZernio.refs.append(self.ref)
        FakeIG.calls.append(("carousel", target, tuple(urls), caption))
        return "ZP1", "https://www.instagram.com/p/z/"


def test_zernio_provider_in_app():
    """IG_ACCESS_TOKEN'da Zernio anahtarı varsa bot paylaşımı Zernio üzerinden yapar; Meta anahtarıysa Meta'dan."""
    FakeIG.calls, FakeZernio.refs = [], []
    appmod.Instagram, appmod.Zernio, appmod.head_ok = FakeIG, FakeZernio, (lambda url: 200)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a.cfg.raw["social"]["instagram_story"] = True
        a.cfg.raw["social"]["instagram_provider"] = "auto"
        a.cfg.instagram_token = "EAA-meta"
        assert a.ig_provider == "meta"
        a.cfg.instagram_token = "zk_live_123"
        assert a.ig_provider == "zernio"
        post = _pub(1, 1, 9)
        a.store.save_post(post)
        a.ig_enqueue(post)
        a.ig_tick()
        assert a.state["ig_queue"] == [] and a.state["ig_done"][-1]["permalink"] == "https://www.instagram.com/p/z/"
        assert [c[0] for c in FakeIG.calls] == ["carousel", "story"] and FakeIG.calls[0][1] == "z9"
        assert FakeZernio.refs == ["s1-0"] and a.store.ig["provider"] == "zernio"
        st = a.instagram_status()
        assert "Zernio üzerinden" in st and "@smarityco" in st
        out = (Path(t) / "data" / "_mock" / "outbox.jsonl").read_text(encoding="utf-8")
        assert "Zernio üzerinden" in out


def test_missing_card_triggers_rebuild():
    appmod.Instagram, appmod.head_ok = FakeIG, (lambda url: 404)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        post = {"id": "p9", "slug": "x", "title": "T", "summary": "S", "category": "gaming", "tags": [],
                "body": "B", "sources": [], "published_at": iso(now_utc())}
        a.store.save_post(post)
        a.ig_enqueue(post)
        a.store.site_dirty = False
        a.state["ig_queue"][0]["queued_at"] = "2020-01-01T00:00:00+00:00"
        a.cfg.raw["social"]["instagram_max_wait_hours"] = 10 ** 6
        a.ig_tick()
        assert a.store.site_dirty and a.state["ig_queue"][0].get("restaged_at")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


def test_social_desk_shares_only_broad_stories_with_real_photos():
    """Hikâye de seçkidir: düşük puanlı, orta önemli ya da gerçek fotoğrafı olmayan haber Instagram'a gitmez."""
    appmod.Instagram, appmod.head_ok = FakeIG, (lambda url: 200)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a.cfg.raw["social"].update({"instagram_every_post": False, "instagram_daily_posts": 4, "instagram_daily_stories": 9,
                                    "instagram_post_hours": None, "instagram_story_hours": None})
        a.vis.best_photo = lambda d: d.get("ph")

        class Desk:
            def json(self, model, system, user, schema, max_tokens=0, effort=None, images=None):
                assert "Webtekno" in system
                score = int(re.search(r"Sosyal haber \d+ \[(\d+)\]", user).group(1))
                return {"format": "story", "score": score, "reason": "Gerekçe.", "votes": []}
        a.llm = Desk()
        photo, shot = {"credit": "K", "w": 1600, "h": 900}, {"credit": "K", "w": 1600, "h": 900, "graphic": True}
        cases = [(1, 6, 8, photo), (2, 7, 7, photo), (3, 7, 8, photo), (4, 8, 7, photo), (5, 8, 8, None),
                 (6, 8, 8, shot), (7, 9, 9, None)]
        for i, score, imp, ph in cases:
            p = _pub(i, 1, imp, ph=ph)
            p["title"] = f"Sosyal haber {i} [{score}]"
            a.store.save_post(p)
            a.social_desk(p)
        got = {x["id"]: x["format"] for x in a.state["ig_queue"]}
        assert got == {"s3": "story", "s4": "story", "s7": "story"}
        assert "fotoğraf" in a.store.load_post("s5")["social"]["reason"]
        assert "yetersiz" in a.store.load_post("s2")["social"]["reason"]


def test_social_budget_is_spread_over_the_day(monkeypatch):
    """Hak sabahtan bitmesin: haber paylaşım saatini bekler, saat gelince en çok yayının verdiği seçilir; dev haber beklemez."""
    FakeIG.calls = []
    monkeypatch.setattr(appmod, "Instagram", FakeIG)
    with tempfile.TemporaryDirectory() as t:
        a = _app(Path(t))
        a.cfg.raw["social"].update({"instagram_every_post": False, "instagram_daily_posts": 2, "instagram_daily_stories": 2,
                                    "instagram_post_hours": [9, 18], "instagram_story_hours": [8, 19]})
        a.vis.best_photo = lambda d: {"credit": "K", "w": 1600, "h": 900}
        clock = {"h": 7}
        real = appmod.local
        monkeypatch.setattr(appmod, "local", lambda d, tz: real(d, tz).replace(hour=clock["h"], minute=30))
        cov = [{"name": f"Y{i}", "url": f"https://y{i}.com/a"} for i in range(9)]
        small, big = _pub(1, 1, 9), {**_pub(2, 1, 9), "coverage": cov, "importance": 8}
        for p in (small, big):
            a.store.save_post(p)
            a._send_social(p)
        assert not a.state.get("ig_queue") and a.store.load_post("s1")["social"]["format"] == "later"
        a.social_tick()
        assert not a.state.get("ig_queue")                       # 07.30: henüz hak yok
        clock["h"] = 9
        a.social_tick()
        assert [x["id"] for x in a.state["ig_queue"]] == ["s2"]   # 09.30: çok yayının verdiği haber
        a.state["ig_queue"] = []
        huge = {**_pub(3, 0, 9), "coverage": cov, "importance": 9}
        a.store.save_post(huge)
        a._send_social(huge)
        assert [x["id"] for x in a.state["ig_queue"]] == ["s3"]   # dev haber saatini beklemez

"""Yazı işleri masası: yazılan haber yayından önce kaynaklarla karşılaştırılır, düzeltilir ya da geri çevrilir."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haberbot.textfix import copy_notes, drop_lead_heading, unsourced_numbers  # noqa: E402
from tests.test_home import _App  # noqa: E402

SRC = [{"credit": "Kaynak", "kind": "media", "title": "Figure AI trains 400 robots", "url": "https://k.com/1", "summary": "",
        "text": "Figure AI said 400 humanoid robots learn dishwashing. The loop takes 5 minutes and the battery is 5,200 mAh."}]
PARA = "Robotlar ev işlerini deneme yanılmayla öğreniyor ve topladıkları veriyi merkeze gönderiyor. "
BODY = "Figure AI 400 insansı robotu aynı merkezde eğitiyor. " + PARA * 6 + "\n\n## Döngü nasıl işliyor?\n\n" + PARA * 8


def _draft(**kw):
    return {"title": "Figüre AI 400 robotu eğitiyor", "summary": "Kaynak'ın aktardığına göre robotlar öğreniyor.", "body": BODY,
            "short_title": "x", "seo_title": "x", "meta_description": "x", "carousel_points": [], "flags": [], **kw}


def _out(**kw):
    return {"problems": ["Ad düzeltildi"], "verdict": "yayinla", "hold_reason": "", "score": 8,
            "title": "Figure AI 400 insansı robotu eğitiyor", "summary": "Robotlar bulaşık yerleştirmeyi öğreniyor.",
            "body": "## Giriş\n\n" + BODY, "short_title": "Figure AI 400 robotu eğitiyor", "seo_title": "", "meta_description": "",
            "cover_headline": "400 robot bulaşık yıkamayı öğreniyor", "cover_highlight": "400 robot",
            "carousel_points": ["a b", "c d", "e f"], "is_claim": False, **kw}


class _Desk:
    def __init__(self, out):
        self.out, self.users = out, []

    def json(self, model, system, user, schema, **_k):
        self.users.append(user)
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


def test_helpers():
    assert unsourced_numbers("5.200 mAh, 3,5 milyar, 2027'de yüzde 40", "5,200 mAh, 3.5 billion in 2027") == ["40"]
    assert unsourced_numbers("5.000 kişi", "5 thousand people") == []
    assert drop_lead_heading("## Başlık\n\nMetin.\n\n## İkinci\n\nSon.") == "Metin.\n\n## İkinci\n\nSon."
    assert drop_lead_heading("Metin.\n\n## İkinci") == "Metin.\n\n## İkinci"
    notes = " ".join(copy_notes({"title": "T", "summary": "X'in aktardığına göre oldu.",
                                 "body": "Yeni telefon geçici geçici 9.999 TL ve merakla beklenen adım adım."}, "5 TL"))
    assert "9.999" in notes and "geçici geçici" in notes and "merakla beklenen" in notes and "adım adım" not in notes
    assert "The summary opens" in notes


def test_desk_corrects_the_draft():
    with _App() as (cfg, a):
        cfg.mock = False
        a.llm = _Desk(_out())
        w = a._desk(SRC, _draft())
        assert w["title"] == "Figure AI 400 insansı robotu eğitiyor" and not w["body"].startswith("#")
        assert w["seo_title"] == "x" and w["cover_highlight"] == "400 robot" and len(w["carousel_points"]) == 3
        assert w["desk"]["score"] == 8 and "The summary opens" in a.llm.users[0] and a._desk_veto({**w, "importance": 7}) == ""


def test_unsafe_corrections_are_ignored():
    with _App() as (cfg, a):
        cfg.mock = False
        bad = (_out(body="Çok kısa."), _out(title=""), _out(body=BODY + " Fiyatı 48.750 TL."), _out(body=BODY * 6),
               RuntimeError("meşgul"))
        for out in bad:
            a.llm = _Desk(out)
            w = a._desk(SRC, _draft())
            assert w["title"] == "Figüre AI 400 robotu eğitiyor" and w["body"] == BODY, out
        cfg.raw["editorial"]["quality_desk"] = False
        a.llm = _Desk(_out())
        assert "desk" not in a._desk(SRC, _draft()) and not a.llm.users


def test_desk_veto():
    with _App() as (cfg, a):
        cfg.mock = False
        v = lambda imp, **k: a._desk_veto({"importance": imp, "desk": {"score": 7, "verdict": "yayinla", "hold": "", **k}})  # noqa: E731
        assert v(7) == "" and "düşük" in v(7, score=4) and v(9, score=4) == ""
        assert v(7, verdict="yayinlama", hold="haber_degil") and not v(9, verdict="yayinlama", hold="haber_degil")
        assert v(10, verdict="yayinlama", hold="kaynak_desteklemiyor")
        assert a._desk_veto({"importance": 7}) == ""

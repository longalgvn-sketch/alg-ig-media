"""`kieu` = how the picture of a trending video was made (01/01/2027)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import video_hot  # noqa: E402

CFG = {"ig": {"so_video": 1}}


def du_lieu(**doi):
    v = {"link": "https://www.youtube.com/shorts/VdcPviYbBqs", "xem": "anh_bia", "mo_dau": "laser on plate", "do_dai": "0-20 s",
         "cach_dung": "CHƯA XEM", **doi}
    return {"ngay": "2027-01-08", "kenh": {"ig": {"video": [v], "rut_ra": "x", "thu": "y"}}}


def test_xem_saves_kieu_and_old_answers_become_unclear():
    tra = {"mo_dau": "a", "canh": 1, "chu": "none", "loi": "none", "am": "a", "ket": "a", "dung": "fixed camera"}
    for them, mong in (({"kieu": "render_3d"}, "render_3d"), ({}, "unclear")):
        d = du_lieu()
        video_hot.xem(d, lambda links: [{**tra, **them} for _ in links], nghi=0)
        assert d["kenh"]["ig"]["video"][0]["kieu"] == mong
        assert video_hot.kiem(d, CFG) == []


def test_kiem_refuses_unknown_kieu_and_kieu_without_watching():
    assert any("kieu" in b for b in video_hot.kiem(du_lieu(xem="video", cach_dung="cuts", kieu="magic"), CFG))
    assert any("kieu" in b for b in video_hot.kiem(du_lieu(kieu="render_3d"), CFG))
    assert video_hot.kiem(du_lieu(), CFG) == []


def test_gemini_is_asked_for_kieu():
    assert video_hot.KHUON["kieu"]["enum"] == list(video_hot.KIEU) and "kieu:" in video_hot.HOI

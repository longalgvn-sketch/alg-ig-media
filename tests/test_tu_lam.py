"""tu_lam: weekly gap planner, topic banks and captions (no ffmpeg/piper needed; the full build is checked by hand)."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ig_reel  # noqa: E402
import tu_lam  # noqa: E402

MON = dt.date(2026, 12, 21)


def ig(day, **kw):
    return {"publish_date": day, "status": "approved", **kw}


def fb(day, **kw):
    return {"publish_date": day, "status": "approved", "instagram": False,
            "buffer": {"channel_id": tu_lam.CHANNELS["giuong_sat"]["buffer"]["channel_id"], "service": "facebook"}, **kw}


def test_empty_week_gets_3_per_channel_one_per_day():
    slots = tu_lam.plan_week([], MON)
    assert sum(1 for k, _ in slots if k == "ig") == 3
    assert sum(1 for k, _ in slots if k == "giuong_sat") == 3
    assert [d.weekday() for k, d in slots if k == "tro_ly_ai"] == [6]
    days = [d for _, d in slots]
    assert len(days) == len(set(days))
    assert all(d.weekday() in tu_lam.CHANNELS[k]["days"] for k, d in slots)


def test_existing_posts_count_and_vetoed_do_not():
    q = [ig("2026-12-21"), ig("2026-12-23"), ig("2026-12-25"), fb("2026-12-22"), fb("2026-12-24", buffer_status="vetoed")]
    slots = tu_lam.plan_week(q, MON)
    assert [k for k, _ in slots] == ["giuong_sat", "giuong_sat", "tro_ly_ai"]
    assert "2026-12-22" not in [d.isoformat() for _, d in slots]  # day already taken by a live item


def test_anh_clip_on_a_day_blocks_that_day():
    slots = tu_lam.plan_week([ig("2026-12-23")], MON)
    ig_days = [d.isoformat() for k, d in slots if k == "ig"]
    assert ig_days == ["2026-12-21", "2026-12-25"]


def test_not_monday_refused():
    with pytest.raises(tu_lam.TuLamError):
        tu_lam.week_of(dt.date(2026, 12, 22))


@pytest.mark.parametrize("kenh", list(tu_lam.CHANNELS))
def test_bank_valid_captions_pass_and_slides_draw(kenh):
    bank = json.loads((tu_lam.BANKS / tu_lam.CHANNELS[kenh]["bank"]).read_text(encoding="utf-8"))
    ids = [t["id"] for t in bank]
    assert len(ids) == len(set(ids)) and len(ids) >= 6
    for t in bank:
        assert t.get("source"), t["id"]
        cap, checks = tu_lam.caption_for(t, kenh)
        assert all(v["ok"] for v in checks.values()), (t["id"], checks)
        assert tu_lam.wrong_product(t, kenh) == [], t["id"]
        assert len(cap) <= ig_reel.IG_CAPTION_MAX
        for s in t["slides"]:
            assert len(s["say"].split()) <= 13, (t["id"], s["say"])
            # lam_reel wraps at 26 chars; ffmpeg on GitHub runners draws the newline as a box glyph
            assert len(s["text"]) <= 26, (t["id"], s["text"])
            im = tu_lam.draw(s)
            assert im.size == (1080, 1920)


def test_queue_item_passes_ig_reel_checks():
    for kenh in tu_lam.CHANNELS:
        it = tu_lam.queue_item("20261221-x", kenh, MON, "Tip. 🎙️ Voiceover generated with AI. #a")
        assert ig_reel.check_item(it) == []
        assert it["is_ai_generated"] is True and it["approved"] is True
        assert tu_lam.channel_of(it) == kenh
    z = tu_lam.queue_item("20261227-x", "tro_ly_ai", MON, "x")
    assert z["zernio"]["platform"] == "facebook" and z["instagram"] is False and "buffer" not in z


def test_used_topics_never_repeat():
    bank = [{"id": "a"}, {"id": "b"}]
    assert tu_lam.next_topic(bank, {"a"})["id"] == "b"
    with pytest.raises(tu_lam.TuLamError):
        tu_lam.next_topic(bank, {"a", "b"})


def test_vi_caption_blocks_price_words():
    t = {"caption": {"hook": "Giá chỉ 2 triệu", "body": "x", "share_who": "ai đó", "hashtags": ["#a"]}}
    _, checks = tu_lam.caption_vi(t)
    assert not checks["never_on_post"]["ok"]


MD = "kenh: giuong_sat\nai: true\n\nTopic: x\n\n## Caption\nGiường tầng mới 🛏️\n\n📩 Nhắn tin cho Page.\n\n🔁 Chia sẻ cho bạn.\n\n🎙️ Giọng đọc AI.\n\n#giuongsat\n\n## Sources\nKATO\n"


def test_parse_inbox_header_and_caption():
    info = tu_lam.parse_inbox(MD)
    assert info["kenh"] == "giuong_sat" and info["ai"] is True
    assert info["caption"].startswith("Giường tầng mới") and "Sources" not in info["caption"]
    assert all(v["ok"] for v in tu_lam.check_vi(info["caption"]).values())


def test_studio_inbox_preferred_over_diagram(tmp_path, monkeypatch):
    (tmp_path / "inbox").mkdir()
    (tmp_path / "queue").mkdir()
    (tmp_path / "inbox" / "20261228-studio.md").write_text(MD, encoding="utf-8")
    monkeypatch.setattr(tu_lam, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(tu_lam, "QUEUE", tmp_path / "queue")
    monkeypatch.setattr(tu_lam, "LEDGER", tmp_path / "led.json")
    monkeypatch.setattr(tu_lam, "check_inbox", lambda info, mp4: {"x": {"ok": True, "got": 1}})
    monkeypatch.setattr(tu_lam, "DIAGRAM_FILLER", True)  # fallback logic, used when diagrams are re-enabled

    class A:
        tuan, dry = "2026-12-28", True
    rc, out = tu_lam.cmd_lap(A())
    gs = [m["topic"] for m in out["made"] if m["kenh"] == "giuong_sat"]
    assert gs[0] == "inbox:20261228-studio" and gs[1:] and not gs[1].startswith("inbox:")
    assert rc == 0


def test_bad_studio_item_falls_back_and_is_reported(tmp_path, monkeypatch):
    (tmp_path / "inbox").mkdir()
    (tmp_path / "queue").mkdir()
    (tmp_path / "inbox" / "20261228-bad.md").write_text(MD, encoding="utf-8")
    monkeypatch.setattr(tu_lam, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(tu_lam, "QUEUE", tmp_path / "queue")
    monkeypatch.setattr(tu_lam, "LEDGER", tmp_path / "led.json")
    monkeypatch.setattr(tu_lam, "check_inbox", lambda info, mp4: {"len_3_60s": {"ok": False, "got": 75}})
    monkeypatch.setattr(tu_lam, "DIAGRAM_FILLER", True)

    class A:
        tuan, dry = "2026-12-28", True
    rc, out = tu_lam.cmd_lap(A())
    bad = [m for m in out["made"] if m["topic"] == "inbox:20261228-bad"]
    assert rc == 1 and bad[0]["caption_fail"] == {"len_3_60s": 75}
    assert sum(1 for m in out["made"] if m["kenh"] == "giuong_sat" and not m["topic"].startswith("inbox:")) == 3


def test_steel_bed_never_bunk_beds():  # anh 22/12: only one hotel bed model
    t = {"slides": [{"say": "Giường tầng cho bé"}], "caption": {}}
    assert tu_lam.wrong_product(t, "giuong_sat")
    assert "tầng" not in tu_lam.CHANNELS["giuong_sat"]["cta"]


def test_ig_needs_crawled_url_source():  # anh 23/12: no tips from our own unapproved rules
    bank = [{"id": "a", "source": "skill thiet-ke-kim-loai-tam A4"}, {"id": "b", "source": "https://www.xometry.com/x"}]
    assert [x["id"] for x in tu_lam.sourced(bank, "ig")] == ["b"]
    assert len(tu_lam.sourced(bank, "giuong_sat")) == 2


def test_diagram_filler_paused_only_studio_videos(tmp_path, monkeypatch):  # anh 23/12: no voice+text-only fillers
    assert tu_lam.DIAGRAM_FILLER is False
    (tmp_path / "inbox").mkdir()
    (tmp_path / "queue").mkdir()
    (tmp_path / "inbox" / "20261228-studio.md").write_text(MD, encoding="utf-8")
    monkeypatch.setattr(tu_lam, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(tu_lam, "QUEUE", tmp_path / "queue")
    monkeypatch.setattr(tu_lam, "LEDGER", tmp_path / "led.json")
    monkeypatch.setattr(tu_lam, "check_inbox", lambda info, mp4: {"x": {"ok": True, "got": 1}})

    class A:
        tuan, dry = "2026-12-28", True
    rc, out = tu_lam.cmd_lap(A())
    assert [m["topic"] for m in out["made"]] == ["inbox:20261228-studio"]

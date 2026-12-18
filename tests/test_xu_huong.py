import copy
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import tu_lam  # noqa: E402
import xu_huong  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _gs_topic():
    bank = json.load(open(os.path.join(ROOT, "noi_dung", "giuong_sat_vi.json"), encoding="utf-8"))
    return copy.deepcopy(next(t for t in bank if all(s["draw"] in ("big", "list") for s in t["slides"])))


def test_repo_banks_pass():
    r = xu_huong.kiem()
    assert r["ok"], r["bad"]


def test_trend_topic_needs_source_and_signal():
    t = _gs_topic()
    t["xu_huong"] = {"ngay": "2026-12-25", "tin_hieu": "x"}
    t["source"] = "general care"
    bad = " ".join(xu_huong.check_topic(t, "giuong_sat"))
    assert "source" in bad and "tin_hieu" in bad
    t["source"] = "https://www.cpsc.gov/Business--Manufacturing/Business-Education/Business-Guidance/Bunk-Beds"
    t["xu_huong"]["tin_hieu"] = "many parents ask about bunk bed rail height https://example.org"
    assert xu_huong.check_topic(t, "giuong_sat") == []


def test_trend_topic_generic_slides_short_text_and_banned_words():
    t = _gs_topic()
    t["xu_huong"] = {"ngay": "2026-12-25", "tin_hieu": "signal with a link https://example.org"}
    t["source"] = "https://example.org/page"
    t["slides"][0]["draw"] = "bed"
    t["slides"][1]["text"] = "x" * 27
    t["caption"]["body"] += " Báo giá rẻ."
    bad = " ".join(xu_huong.check_topic(t, "giuong_sat"))
    assert "big|list" in bad and "text >" in bad and "never_on_post" in bad
    t2 = _gs_topic()
    del t2["loai"]
    assert any("loai" in b for b in xu_huong.check_topic(t2, "giuong_sat"))


def test_con_counts_left():
    r = xu_huong.con()
    assert set(r) == set(tu_lam.CHANNELS) and all(v["left"] >= 0 for v in r.values())


def test_next_topic_prefers_best_kind_and_tries_new_kinds():
    bank = [{"id": "a", "loai": "dfm_rule"}, {"id": "b", "loai": "cost"}, {"id": "c", "loai": "moi"}]
    assert tu_lam.next_topic(bank, set())["id"] == "a"  # no numbers: bank order
    assert tu_lam.next_topic(bank, set(), {"dfm_rule": 10, "cost": 50})["id"] == "b"
    # unknown kind 'moi' gets the average (30) -> beats dfm_rule (10) once cost is used
    assert tu_lam.next_topic(bank, {"b"}, {"dfm_rule": 10, "cost": 50})["id"] == "c"

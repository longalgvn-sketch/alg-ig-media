import copy
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import tu_lam  # noqa: E402
import video_hot  # noqa: E402

CFG = {"ig": {"tim": ["a", "b"], "vung": "US", "ngon_ngu": "en", "so_video": 2}}
V = {"link": "https://www.youtube.com/shorts/VdcPviYbBqs", "xem": "anh_bia", "mo_dau": "laser on plate",
     "do_dai": "10-20 s", "cach_dung": "CHƯA XEM"}
GOOD = {"ngay": "2027-01-01", "kenh": {"ig": {"video": [V, {**V, "link": "https://www.youtube.com/watch?v=jCtou-RHGA4"}],
                                              "rut_ra": ["x"], "thu": ["y"]}}}


def test_every_channel_has_a_niche():
    """A new channel cannot be added without the words its weekly trend look searches for."""
    n = video_hot.ngach()
    assert set(tu_lam.CHANNELS) <= set(n)
    assert all(len(c["tim"]) >= 3 and c["so_video"] == 20 and c["vung"] and c["ngon_ngu"] for c in n.values())


def test_tim_sorts_drops_long_and_hides_numbers():
    def get(path, p):
        if path == "search":
            assert p["order"] == "viewCount" and p["publishedAfter"] == "2026-10-31T00:00:00Z"
            return {"items": [{"id": {"videoId": i}} for i in ("low", "top", "long")]}
        return {"items": [{"id": i, "contentDetails": {"duration": d}, "statistics": {"viewCount": n},
                           "snippet": {"channelTitle": "c", "publishedAt": "2026-12-01T00:00:00Z", "title": "t"}}
                          for i, d, n in (("low", "PT20S", "5"), ("top", "PT1M2S", "77123"), ("long", "PT3M30S", "99999"))]}
    r = video_hot.tim(CFG["ig"], dt.date(2026, 12, 30), get)
    assert [(v["id"], v["giay"]) for v in r] == [("top", 62), ("low", 20)]
    assert "77123" not in json.dumps(r)


def test_kiem():
    assert video_hot.kiem(GOOD, CFG) == []
    for change, word in (({"xem": "anh_bia", "cach_dung": "fast cuts"}, "not watched"), ({"link": "https://x.com/a"}, "bad link"),
                         ({"mo_dau": ""}, "missing"), ({"mo_dau": "9 views"}, "numbers")):
        d = copy.deepcopy(GOOD)
        d["kenh"]["ig"]["video"][0].update(change)
        assert any(word in b for b in video_hot.kiem(d, CFG)), word
    d = copy.deepcopy(GOOD)
    d["kenh"]["ig"]["video"].pop()
    assert any("1/2" in b for b in video_hot.kiem(d, CFG))
    d["kenh"]["ig"]["thieu"] = "only 1 on topic"
    assert video_hot.kiem(d, CFG) == []
    assert video_hot.kiem({"ngay": "2027-01-01", "kenh": {}}, CFG) == ["ig: missing"]


def test_so_sanh(tmp_path):
    q = tmp_path / "reels" / "queue"
    q.mkdir(parents=True)
    diem = {"a": 10, "b": 20, "c": 30, "t1": 100, "t2": 200}
    for i in diem:
        (q / f"{i}.json").write_text(json.dumps({"id": i, **({"thu_xu_huong": "opens on the laser"} if i[0] == "t" else {})}))
    (tmp_path / "reels" / "so_lieu.json").write_text(json.dumps({"posts": {k: {"diem": v} for k, v in diem.items()}}))
    r = video_hot.so_sanh(tmp_path)["ig"]
    assert r["thu"] == {"bai": 2, "giua": 150} and r["thuong"]["giua"] == 20 and r["ket_luan"] == "bài thử cao hơn"
    (q / "t2.json").unlink()
    assert "chưa đủ" in video_hot.so_sanh(tmp_path)["ig"]["ket_luan"]


def test_doc_log():
    log = '2026-12-30T00:54:12.1Z HOT {"k": "ig", "hang": 1, "id": "a"}\n2026Z noise HOT x\n2026Z HOT_LOI na: e\n2026Z HOT {"k": "na", "hang": 1, "id": "b"}\n'
    assert {k: [v["id"] for v in x] for k, x in video_hot.doc_log(log).items()} == {"ig": ["a"], "na": ["b"]}


def test_saved_notes_pass():
    for p in (video_hot.ROOT / "noi_dung" / "xu_huong" / "video").glob("*.json"):
        assert video_hot.kiem(json.loads(p.read_text(encoding="utf-8")), video_hot.ngach()) == [], p.name


def test_xem_fills_and_stops_when_free_quota_ends(monkeypatch):
    monkeypatch.setattr(video_hot, "LO", 2)
    d = {"kenh": {"ig": {"video": [{**V, "link": x} for x in ("a", "b", "bad", "c", "end", "d", "after")]}}}
    asked = []

    def hoi(links):
        asked.append(links)
        if "bad" in links:
            raise RuntimeError("private")
        if "end" in links:
            raise video_hot.HetMienPhi("HTTP 429")
        return [{"mo_dau": x, "canh": 3, "chu": "none", "loi": "none", "am": "x", "ket": "y", "dung": "fixed camera"} for x in links]
    r = video_hot.xem(d, hoi, nghi=0)
    vs = d["kenh"]["ig"]["video"]
    assert asked == [["a", "b"], ["bad", "c"], ["end", "d"]] and (r["da_xem"], r["con_lai"], r["dung_vi"]) == (2, 5, "HTTP 429")
    assert [v["mo_dau"] for v in vs[:2]] == ["a", "b"] and vs[0]["cach_dung"] == "fixed camera"
    assert all(v["xem"] == "anh_bia" and v["cach_dung"] == "CHƯA XEM" for v in vs[2:])


def test_xem_gives_up_after_two_failures_in_a_row(monkeypatch):
    monkeypatch.setattr(video_hot, "LO", 1)
    d = {"kenh": {"ig": {"video": [{**V, "link": x} for x in "abcd"]}}}
    asked = []

    def hoi(links):
        asked.append(links)
        raise RuntimeError("HTTP 503")
    r = video_hot.xem(d, hoi, nghi=0)
    assert len(asked) == 2 and r["con_lai"] == 4 and r["dung_vi"]


def test_xem_takes_channels_in_turn(monkeypatch):
    monkeypatch.setattr(video_hot, "LO", 3)
    d = {"kenh": {k: {"video": [{**V, "link": k + str(i)} for i in range(n)]} for k, n in (("a", 3), ("b", 1), ("c", 2))}}
    asked = []

    def hoi(links):
        asked.extend(links)
        raise video_hot.HetMienPhi("429")
    video_hot.xem(d, hoi, nghi=0)
    assert asked == ["a0", "b0", "c0"]

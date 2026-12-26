"""anh 26/12: he approves every post before it goes out -> the weekly filler may never write an approved item."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ig_reel  # noqa: E402
import tu_lam  # noqa: E402

MD = "kenh: giuong_sat\nai: true\n\nTopic: x\n\n## Caption\nGiường 🛏️ Giọng đọc AI.\n"


def _run(tmp_path, monkeypatch, filler):
    for d in ("reels/inbox", "reels/queue"):
        (tmp_path / d).mkdir(parents=True)
    monkeypatch.setattr(tu_lam, "ROOT", tmp_path)
    monkeypatch.setattr(tu_lam, "INBOX", tmp_path / "reels/inbox")
    monkeypatch.setattr(tu_lam, "QUEUE", tmp_path / "reels/queue")
    monkeypatch.setattr(tu_lam, "LEDGER", tmp_path / "led.json")
    monkeypatch.setattr(tu_lam, "check_inbox", lambda info, mp4: {"x": {"ok": True, "got": 1}})
    monkeypatch.setattr(tu_lam, "DIAGRAM_FILLER", filler)

    def fake_reel(t, kenh, out):
        (out / f"{t['id']}.mp4").write_bytes(b"x")
        return {"ok": True, "checks": {}}
    monkeypatch.setattr(tu_lam, "make_reel", fake_reel)

    class A:
        tuan, dry = "2026-12-28", False
    if not filler:
        (tmp_path / "reels/inbox/20261228-studio.md").write_text(MD, encoding="utf-8")
    tu_lam.cmd_lap(A())
    return ig_reel.load_queue(tmp_path / "reels/queue")


def test_studio_item_waits_for_owner(tmp_path, monkeypatch):
    q = _run(tmp_path, monkeypatch, False)
    assert [i["id"] for _, i in q] == ["20261228-studio"]
    assert q[0][1]["approved"] is False
    assert ig_reel.due_item(q, "2027-01-31") == (None, None)


def test_diagram_filler_waits_for_owner(tmp_path, monkeypatch):
    q = _run(tmp_path, monkeypatch, True)
    assert q and all(i["approved"] is False for _, i in q)
    assert ig_reel.due_item(q, "2027-01-31") == (None, None)

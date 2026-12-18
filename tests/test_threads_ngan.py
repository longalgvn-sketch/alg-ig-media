"""Threads text <= 500 UTF-8 bytes (official Threads Posts docs, emoji counted as UTF-8 bytes): per-entry caption,
check_block refuses a long Threads text, tu_lam gives Threads its own short text (anh 18/12, 6 ALG channels)."""
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import kenh_them  # noqa: E402
import tu_lam  # noqa: E402

TH = {"via": "buffer", "channel_id": "th1", "platform": "threads", "key": "BUFFER_API_KEY_2"}
LONG = "Hook 📐\n\n" + "body " * 100 + "\n\n✅ a\n✅ b\n\nSend 👉 alg-sourcing.com\n\n🔁 Share this.\n\n🎙️ Voiceover generated with AI.\n\n#a #b #c"
ITEM = {"id": "x", "video_url": "https://raw.githubusercontent.com/a/b/main/x.mp4", "caption": LONG,
        "publish_date": "2000-01-01", "status": "approved", "approved": True, "instagram": False, "kenh_them": [TH]}


def test_long_threads_text_refused_short_caption_ok():
    assert len(LONG.encode()) > 500
    assert any("Threads text" in e for e in kenh_them.check_block(ITEM))
    ok = {**ITEM, "kenh_them": [{**TH, "caption": "short 👉 alg-sourcing.com"}]}
    assert kenh_them.check_block(ok) == []
    assert kenh_them.check_block({**ITEM, "kenh_them": [{**TH, "caption": "  "}]})


def test_entry_caption_is_what_gets_posted():
    t = {**TH, "caption": "only threads"}
    assert kenh_them.buffer_input(ITEM, t, "a1")["text"] == "only threads"
    li = {"via": "zernio", "account_id": "li1", "platform": "linkedin"}
    assert kenh_them.zernio_body(ITEM, li)["content"] == LONG  # other targets keep the full caption


def test_short_threads_keeps_contact_and_ai_label():
    s = kenh_them.short_threads(LONG)
    assert s and len(s.encode()) <= 500
    assert "alg-sourcing.com" in s and "🎙️ Voiceover generated with AI." in s and "✅" not in s


def test_tu_lam_queue_item_gets_short_threads():
    it = tu_lam.queue_item("x", "ig", dt.date(2027, 1, 4), LONG)
    th = [t for t in it["kenh_them"] if t["platform"] == "threads"][0]
    assert len(th["caption"].encode()) <= 500 and kenh_them.check_block(it) == []
    assert all("caption" not in t for t in it["kenh_them"] if t["platform"] != "threads")


def test_real_queue_threads_fit():
    for p in sorted((ROOT / "reels" / "queue").glob("*.json")):
        it = json.loads(p.read_text(encoding="utf-8"))
        for t in it.get("kenh_them") or []:
            if t["platform"] == "threads" and it.get("kenh_them_status") != "vetoed":
                assert len(kenh_them.text_for(it, t).encode()) <= 500, p.name

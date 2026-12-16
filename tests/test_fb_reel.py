"""K2-K5: Facebook Page Reel flow with fake HTTP (no network, no tokens)."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import fb_reel  # noqa: E402
import ig_reel  # noqa: E402

CAP = "Trợ lý AI cho xưởng. Giọng đọc AI. Không liên kết với Anthropic hay Dassault Systèmes."
ITEM = {"id": "f", "video_url": "https://raw.githubusercontent.com/a/b/main/f.mp4", "caption": CAP,
        "publish_date": "2026-12-18", "status": "approved", "approved": True, "is_ai_generated": True}


def test_real_fb_queue_items_valid_and_separate_from_ig():
    q = fb_reel.ig_reel.load_queue(fb_reel.QUEUE_FB)
    assert q
    for p, it in q:
        assert fb_reel.check_fb_item(it) == [], p.name
    ig_ids = {it["id"] for _, it in ig_reel.load_queue()}
    assert not ig_ids & {it["id"] for _, it in q}
    wf = (ROOT / ".github/workflows/ig-reel.yml").read_text()
    assert "queue_fb" not in wf and "fb_reel" not in wf


@pytest.mark.parametrize("bad", ["Claude thiết kế giúp", "Giá chỉ 5 triệu", "Phí 200$", "ALUGOS", "anthropic partner"])
def test_banned_text(bad):
    assert fb_reel.check_fb_item({**ITEM, "caption": CAP + " " + bad})


def test_normal_words_not_banned():
    assert fb_reel.check_fb_item({**ITEM, "caption": CAP + " Từ 1 đến 3 ngày, mâm 18 × 2.5 này"}) == []


def test_label_and_disclaimer_required():
    assert fb_reel.check_fb_item({**ITEM, "caption": "Trợ lý AI. Không liên kết với Anthropic hay Dassault Systèmes."})
    assert fb_reel.check_fb_item({**ITEM, "caption": "Giọng đọc AI."})
    assert fb_reel.check_fb_item({**ITEM, "is_ai_generated": False})


def test_veto_words():
    u = lambda t: [{"message": {"chat": {"id": 5}, "date": 100, "text": t}}]
    assert fb_reel.is_vetoed_fb(u("HUY"), 5, 50)
    assert fb_reel.is_vetoed_fb(u(" huy  fb. "), 5, 50)
    assert not ig_reel.is_vetoed(u("HUY FB"), 5, 50)  # FB-only veto leaves IG alone
    assert not fb_reel.is_vetoed_fb(u("ok"), 5, 50)


def test_daily_limit_count():
    now = fb_reel.datetime.fromisoformat("2026-12-18T09:00+07:00")
    q = [(None, {"status": "published", "published_at": "2026-12-17T10:00+07:00"}),
         (None, {"status": "published", "published_at": "2026-12-16T09:00+07:00"})]
    assert fb_reel.published_last_24h(q, now) == 1


class FakeFB:
    def __init__(self, statuses, upload_ok=True):
        self.statuses, self.upload_ok, self.calls = list(statuses), upload_ok, []

    def __call__(self, method, url, data=None, headers=None):
        self.calls.append((method, url, data, headers))
        assert "access_token=" not in url and "tok" not in url
        if url.endswith("/video_reels") and data["upload_phase"] == "start":
            return {"video_id": "V1", "upload_url": "x"}
        if "rupload" in url:
            assert headers["file_url"] == ITEM["video_url"] and headers["Authorization"] == "OAuth tok"
            return {"success": self.upload_ok}
        if url.endswith("/video_reels") and data["upload_phase"] == "finish":
            assert data["video_state"] == "PUBLISHED" and data["description"] == CAP
            return {"success": True}
        if "fields=status" in url:
            return {"status": self.statuses.pop(0)}
        raise AssertionError(url)


def test_publish_flow():
    f = FakeFB([{"video_status": "processing"}, {"video_status": "ready"}])
    assert fb_reel.fb_publish("P1", "tok", ITEM, call=f, sleep=lambda s: None) == "V1"
    assert [c[2].get("upload_phase") for c in f.calls if c[1].endswith("/video_reels")] == ["start", "finish"]


def test_publish_stops_without_finish_when_upload_fails():
    f = FakeFB([], upload_ok=False)
    with pytest.raises(RuntimeError):
        fb_reel.fb_publish("P1", "tok", ITEM, call=f, sleep=lambda s: None)
    assert not any((c[2] or {}).get("upload_phase") == "finish" for c in f.calls)


def test_publish_error_status():
    f = FakeFB([{"video_status": "error"}])
    with pytest.raises(RuntimeError):
        fb_reel.fb_publish("P1", "tok", ITEM, call=f, sleep=lambda s: None)


def test_fb_workflow_secrets_only():
    wf = (ROOT / ".github/workflows/fb-reel.yml").read_text()
    assert "secrets.FB_PAGE_TOKEN" in wf and "secrets.FB_PAGE_ID" in wf and "uses:" not in wf
    assert "echo $FB_PAGE_TOKEN" not in wf and 'echo "$FB_PAGE_TOKEN' not in wf
    assert '"30 0 * * *"' in wf and '"30 2 * * *"' in wf


def test_fb_video_specs():
    for _, it in fb_reel.ig_reel.load_queue(fb_reel.QUEUE_FB):
        f = ROOT / it["video_url"].split("/main/", 1)[1]
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                              "stream=width,height:format=duration", "-of", "csv=p=0", str(f)],
                             capture_output=True, text=True, check=True).stdout.split()
        w, h = map(int, out[0].split(",")[:2])
        assert (w, h) == (1080, 1920) and 3 <= float(out[1]) <= 90


def test_fb_gate_fail_closed_and_fb_veto():
    it = {**ITEM, "preview_date": "2026-12-18", "preview_sent_at": 1000}
    ok_time = 1000 + ig_reel.MIN_VETO_MINUTES * 60
    hf = [{"message": {"chat": {"id": 5}, "date": 1001, "text": "HUY FB"}}]
    assert fb_reel.fb_gate(it, "2026-12-18", ok_time, "5", [], True)[0] == "publish"
    assert fb_reel.fb_gate(it, "2026-12-18", ok_time, "5", hf, True)[0] == "veto"
    assert fb_reel.fb_gate(it, "2026-12-18", ok_time, "", [], True)[0] == "fail"
    assert fb_reel.fb_gate(it, "2026-12-18", ok_time, "5", [], False)[0] == "fail"
    assert fb_reel.fb_gate(it, "2026-12-18", 1010, "5", [], True)[0] == "skip"
    assert fb_reel.fb_gate(ITEM, "2026-12-18", ok_time, "5", [], True)[0] == "skip"  # no preview recorded
    old = [{"message": {"chat": {"id": 5}, "date": 900, "text": "HUY FB"}}]
    assert fb_reel.fb_gate(it, "2026-12-18", ok_time, "5", old, True)[0] == "publish"  # before preview

"""F11.1/F11.2: Reel auto-post logic with fake HTTP (no network, no tokens)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ig_reel  # noqa: E402

ITEM = {"id": "x", "video_url": "https://raw.githubusercontent.com/a/b/main/x.mp4", "caption": "Hi. Voice generated with AI.",
        "publish_date": "2026-12-17", "status": "approved", "approved": True, "is_ai_generated": True}


def test_real_queue_items_are_valid():
    q = ig_reel.load_queue()
    assert q, "queue must hold at least the first approved Reel"
    for p, it in q:
        assert ig_reel.check_item(it) == [], p.name


def test_check_item_catches_bad_fields():
    assert ig_reel.check_item({**ITEM, "video_url": "http://x"})
    assert ig_reel.check_item({**ITEM, "is_ai_generated": False})  # AI voice must be labeled
    assert ig_reel.check_item({**ITEM, "publish_date": "17/12/2026"})
    assert ig_reel.check_item({k: v for k, v in ITEM.items() if k != "approved"})


def test_due_item_only_approved_and_due(tmp_path):
    q = [(tmp_path / "a", {**ITEM, "approved": False}), (tmp_path / "b", {**ITEM, "status": "published"}),
         (tmp_path / "c", {**ITEM, "publish_date": "2026-12-18"}), (tmp_path / "d", ITEM)]
    assert ig_reel.due_item(q, "2026-12-17")[0].name == "d"
    assert ig_reel.due_item(q[:3], "2026-12-17") == (None, None)


def test_veto_only_huy_from_anh_after_preview():
    ups = [{"message": {"chat": {"id": 5}, "date": 100, "text": "HUY"}}]
    assert ig_reel.is_vetoed(ups, 5, 50)
    assert ig_reel.is_vetoed([{"message": {"chat": {"id": 5}, "date": 100, "text": " huy. "}}], 5, 50)
    assert not ig_reel.is_vetoed(ups, 5, 200)          # before preview time
    assert not ig_reel.is_vetoed(ups, 6, 50)           # other chat
    assert not ig_reel.is_vetoed([{"message": {"chat": {"id": 5}, "date": 100, "text": "ok"}}], 5, 50)


class FakeIG:
    def __init__(self, statuses):
        self.statuses, self.calls = list(statuses), []

    def __call__(self, method, url, data=None, headers=None):
        self.calls.append((method, url, data))
        assert "access_token=" not in url  # token goes in the header, never the URL
        if "/me?" in url:
            return {"user_id": "17841", "username": "algsourcing"}
        if url.endswith("/media"):
            return {"id": "C1"}
        if "status_code" in url:
            return {"status_code": self.statuses.pop(0)}
        if url.endswith("/media_publish"):
            assert data == {"creation_id": "C1"}
            return {"id": "M9"}
        raise AssertionError(url)


def test_publish_flow_reels_ai_label():
    f = FakeIG(["IN_PROGRESS", "FINISHED"])
    assert ig_reel.ig_publish("tok", ITEM, call=f, sleep=lambda s: None) == "M9"
    create = [c for c in f.calls if c[1].endswith("/media")][0][2]
    assert create["media_type"] == "REELS" and create["is_ai_generated"] == "true"
    assert create["video_url"] == ITEM["video_url"]


def test_publish_stops_on_error_and_never_publishes():
    f = FakeIG(["ERROR"])
    with pytest.raises(RuntimeError):
        ig_reel.ig_publish("tok", ITEM, call=f, sleep=lambda s: None)
    assert not any(c[1].endswith("/media_publish") for c in f.calls)
    f = FakeIG(["IN_PROGRESS"] * 3)
    with pytest.raises(RuntimeError):
        ig_reel.ig_publish("tok", ITEM, call=f, sleep=lambda s: None, polls=3)
    assert not any(c[1].endswith("/media_publish") for c in f.calls)


def test_refresh_requires_long_token():
    assert ig_reel.refresh_token("t", call=lambda *a: {"access_token": "n", "expires_in": 5183944}) == ("n", 5183944)
    with pytest.raises(RuntimeError):
        ig_reel.refresh_token("t", call=lambda *a: {"access_token": "n", "expires_in": 3600})


def test_workflows_use_secrets_only_and_schedule():
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    assert '"0 0 * * *"' in wf and '"0 2 * * *"' in wf
    assert "secrets.IG_ACCESS_TOKEN" in wf and "uses:" not in wf
    rf = (ROOT / ".github" / "workflows" / "ig-token-refresh.yml").read_text()
    assert "gh secret set IG_ACCESS_TOKEN" in rf and "uses:" not in rf
    for text in (wf, rf):
        assert "echo $IG_ACCESS_TOKEN" not in text and "echo \"$IG_ACCESS_TOKEN" not in text

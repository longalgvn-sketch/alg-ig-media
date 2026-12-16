"""LinkedIn personal-profile video post: same fail-closed gate, fake HTTP only (no network, no tokens)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ig_reel  # noqa: E402
import li_post  # noqa: E402
import yt_short  # noqa: E402

ITEM = {"id": "x", "video_url": "https://raw.githubusercontent.com/a/b/main/x.mp4", "caption": "Sheet metal. Voice made with AI.",
        "publish_date": "2000-01-01", "status": "published", "approved": True, "is_ai_generated": True,
        "linkedin": {"visibility": "PUBLIC"}}
ENV = {"LI_ACCESS_TOKEN": "litok-SECRET", "LI_CLIENT_ID": "cid", "LI_CLIENT_SECRET": "csec-SECRET",
       "TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "42"}
T0 = 1_800_000_000


class FakeLinkedIn:
    def __init__(self, put_status=None, expires_in_days=50, fail=None):
        self.calls, self.put_status, self.days, self.fail = [], put_status, expires_in_days, fail

    def __call__(self, method, url, body=None, headers=None):
        self.calls.append((method, url.split("?")[0], body, headers or {}))
        if self.fail and self.fail in url:
            raise RuntimeError(f"HTTP 401 {url.split('?')[0]}: expired")
        if url.endswith("/userinfo"):
            return 200, {}, {"sub": "abc123", "name": "Long"}
        if "registerUpload" in url:
            return 200, {}, {"value": {"asset": "urn:li:digitalmediaAsset:A1", "uploadMechanism": {
                "com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest": {"uploadUrl": "https://api.linkedin.com/mediaUpload/A1/x"}}}}
        if "mediaUpload" in url:
            if method == "PUT" and self.put_status:
                raise RuntimeError(f"HTTP {self.put_status} {url}: no")
            return 201, {}, {}
        if url.endswith("/ugcPosts"):
            return 201, {"X-RestLi-Id": "urn:li:share:999"}, {}
        if url == li_post.INTROSPECT:
            return 200, {}, {"active": True, "expires_at": int(1e10) if self.days is None else int(__import__("time").time()) + self.days * 86400 + 60}
        raise AssertionError(url)


def test_check_block():
    assert li_post.check_block({**ITEM, "linkedin": None}) == []
    assert li_post.check_block(ITEM) == []
    assert li_post.check_block({**ITEM, "linkedin": "yes"})
    assert li_post.check_block({**ITEM, "linkedin": {"visibility": "FRIENDS"}})
    assert li_post.check_block({**ITEM, "linkedin_status": "maybe"})
    assert ig_reel.check_item({**ITEM, "linkedin": {"visibility": "x"}})  # wired into the queue check


def test_publish_flow_video_share_as_member():
    fake, sent = FakeLinkedIn(), []
    item = dict(ITEM)
    assert li_post.publish(item, ENV, sent.append, lambda it: b"mp4", fake) == 0
    assert item["linkedin_post_id"] == "urn:li:share:999" and item["linkedin_status"] == "posted"
    reg = json.loads(next(c[2] for c in fake.calls if "registerUpload" in c[1] or c[1].endswith("/assets")))
    assert reg["registerUploadRequest"]["recipes"] == ["urn:li:digitalmediaRecipe:feedshare-video"]
    assert reg["registerUploadRequest"]["owner"] == "urn:li:person:abc123"
    post_call = next(c for c in fake.calls if c[1].endswith("/ugcPosts"))
    post = json.loads(post_call[2])
    assert post["author"] == "urn:li:person:abc123" and post["lifecycleState"] == "PUBLISHED"
    content = post["specificContent"]["com.linkedin.ugc.ShareContent"]
    assert content["shareMediaCategory"] == "VIDEO" and content["media"][0]["media"] == "urn:li:digitalmediaAsset:A1"
    assert content["shareCommentary"]["text"] == ITEM["caption"]
    assert post_call[3]["X-Restli-Protocol-Version"] == "2.0.0"
    assert any(m == "PUT" and "mediaUpload" in u for m, u, *_ in fake.calls)
    assert "linkedin.com/feed/update/urn:li:share:999" in sent[-1]
    assert not li_post.pending(item)


def test_upload_falls_back_to_post_only_on_405():
    fake = FakeLinkedIn(put_status=405)
    assert li_post.publish(dict(ITEM), ENV, lambda t: None, lambda it: b"mp4", fake) == 0
    assert any(m == "POST" and "mediaUpload" in u for m, u, *_ in fake.calls)
    fake = FakeLinkedIn(put_status=500)
    item = dict(ITEM)
    assert li_post.publish(item, ENV, lambda t: None, lambda it: b"mp4", fake) == 1
    assert li_post.pending(item)  # stays pending, no post created
    assert not any(u.endswith("/ugcPosts") for _, u, *_ in fake.calls)


def test_errors_keep_item_pending_and_never_leak_secrets(capsys):
    sent, item = [], dict(ITEM)
    assert li_post.publish(item, ENV, sent.append, lambda it: b"mp4", FakeLinkedIn(fail="userinfo")) == 1
    out = capsys.readouterr().out + " ".join(sent)
    assert "litok-SECRET" not in out and "csec-SECRET" not in out and "tạo khoá mới" in sent[-1]
    assert li_post.pending(item)
    assert li_post.publish(dict(ITEM), {}, sent.append, lambda it: b"", FakeLinkedIn()) == 1
    assert "thiếu khoá LI_ACCESS_TOKEN" in sent[-1]


def test_expiry_warning_only_within_7_days():
    assert li_post.expiry_warning(ENV, call=FakeLinkedIn(expires_in_days=50)) is None
    assert "còn 5 ngày" in li_post.expiry_warning(ENV, call=FakeLinkedIn(expires_in_days=5))
    expired = lambda *a: (200, {}, {"active": False})  # noqa: E731
    assert "HẾT HẠN" in li_post.expiry_warning(ENV, call=expired)
    assert li_post.days_left({"LI_ACCESS_TOKEN": "t"}) is None  # no client id/secret -> no call, no warning


def _queue(monkeypatch, tmp_path, item, ups, fake):
    q = tmp_path / "q"
    q.mkdir(exist_ok=True)
    (q / "x.json").write_text(json.dumps(item))
    monkeypatch.setattr(ig_reel, "load_queue", lambda qdir=q: [(p, json.loads(p.read_text())) for p in q.glob("*.json")])
    monkeypatch.setattr(ig_reel, "tg", lambda tok, method, data=None, call=None: {"result": ups} if method == "getUpdates" else {})
    monkeypatch.setattr(li_post, "request", fake)
    monkeypatch.setattr(yt_short, "video_bytes", lambda it, fetch=None: b"mp4")
    monkeypatch.setattr(ig_reel.time, "time", lambda: T0 + 2 * 3600)
    return q / "x.json"


def _env(monkeypatch, env):
    for k in ("IG_ACCESS_TOKEN", "YT_PAUSED", "LI_ACCESS_TOKEN", "LI_CLIENT_ID", "LI_CLIENT_SECRET",
              "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_PAIR_CODE"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)


def test_main_linkedin_needs_same_gate(monkeypatch, tmp_path):
    fake = FakeLinkedIn()
    _env(monkeypatch, ENV)
    _queue(monkeypatch, tmp_path, ITEM, [], fake)  # no preview recorded today
    assert ig_reel.main("publish") == 0
    assert not any(u.endswith("/ugcPosts") for _, u, *_ in fake.calls)


def test_main_posts_linkedin_after_preview_and_huy_cancels(monkeypatch, tmp_path):
    from datetime import datetime
    today = datetime.fromtimestamp(T0 + 2 * 3600, ig_reel.VN).strftime("%Y-%m-%d")
    monkeypatch.setattr(ig_reel, "datetime", type("D", (), {"now": staticmethod(lambda tz=None: datetime.fromtimestamp(T0 + 2 * 3600, tz)),
                                                         "strptime": staticmethod(datetime.strptime)}))
    prev = {**ITEM, "preview_date": today, "preview_sent_at": T0}
    _env(monkeypatch, ENV)
    fake = FakeLinkedIn()
    path = _queue(monkeypatch, tmp_path, prev, [], fake)
    assert ig_reel.main("publish") == 0
    saved = json.loads(path.read_text())
    assert saved["linkedin_status"] == "posted" and saved["status"] == "published"  # Instagram state untouched
    huy = [{"message": {"chat": {"id": 42}, "date": T0 + 60, "text": "huy"}}]
    fake2 = FakeLinkedIn()
    path = _queue(monkeypatch, tmp_path, prev, huy, fake2)
    assert ig_reel.main("publish") == 0
    assert json.loads(path.read_text())["linkedin_status"] == "vetoed"
    assert not any(u.endswith("/ugcPosts") for _, u, *_ in fake2.calls)


def test_preview_text_names_linkedin_state():
    t = ig_reel.preview_caption(ITEM, False, False, True)
    assert "KHÔNG đăng lại" in t and "huỷ LinkedIn" in t and "LinkedIn (hồ sơ anh): tự đăng lúc 9h (PUBLIC)" in t
    assert "YouTube" not in t  # no youtube block -> no YouTube line, no KeyError
    assert "thiếu khoá LI_ACCESS_TOKEN" in ig_reel.preview_caption(ITEM, False, False, False)


def test_licheck_and_workflow_secrets(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, ENV)
    _queue(monkeypatch, tmp_path, ITEM, [], FakeLinkedIn())
    assert ig_reel.main("licheck") == 0
    out = capsys.readouterr().out
    assert "LinkedIn OK" in out and "litok-SECRET" not in out
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    for k in ("LI_ACCESS_TOKEN", "LI_CLIENT_ID", "LI_CLIENT_SECRET"):
        assert f"secrets.{k}" in wf and f"echo ${k}" not in wf


def test_preview_warns_before_token_expiry(monkeypatch, tmp_path):
    _env(monkeypatch, ENV)
    sent = []
    _queue(monkeypatch, tmp_path, {**ITEM, "approved": False}, [], FakeLinkedIn(expires_in_days=3))
    monkeypatch.setattr(ig_reel, "tg", lambda tok, method, data=None, call=None:
                        sent.append(data["text"]) or {} if method == "sendMessage" else {"result": []})
    assert ig_reel.main("preview") == 0
    assert any("còn 3 ngày" in t for t in sent)

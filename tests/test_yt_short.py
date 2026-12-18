"""YouTube Shorts: same fail-closed gate as Instagram, fake HTTP only (no network, no tokens)."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ig_reel  # noqa: E402
import yt_short  # noqa: E402

YT = {"title": "No drawing? We model it in 3D #Shorts", "privacy": "public"}
ITEM = {"id": "x", "video_url": "https://raw.githubusercontent.com/a/b/main/x.mp4", "caption": "Hi <b>. Voice generated with AI.",
        "publish_date": "2000-01-01", "status": "approved", "approved": True, "is_ai_generated": True, "youtube": YT}
ENV_YT = {"YT_CLIENT_ID": "cid", "YT_CLIENT_SECRET": "csecret-XYZ", "YT_REFRESH_TOKEN": "rtok-SECRET"}


class FakeGoogle:
    def __init__(self, privacy="public", fail_token=False):
        self.calls, self.privacy, self.fail_token = [], privacy, fail_token

    def __call__(self, method, url, body=None, headers=None):
        self.calls.append((method, url.split("?")[0], body, headers or {}))
        if url == yt_short.TOKEN_URL:
            if self.fail_token:
                raise RuntimeError('HTTP 400 https://oauth2.googleapis.com/token: {"error": "invalid_grant"}')
            return 200, {}, {"access_token": "acc"}
        if method == "POST" and url.startswith(yt_short.UPLOAD):
            return 200, {"Location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=U"}, {}
        if method == "PUT":
            return 200, {}, {"id": "VID1", "status": {"privacyStatus": self.privacy}}
        if "/videos?part=status" in url:
            return 200, {}, {"items": [{"status": {"privacyStatus": self.privacy, "uploadStatus": "uploaded"}}]}
        if "/channels" in url:
            return 200, {}, {"items": [{"snippet": {"title": "ALG Sourcing"}}]}
        raise AssertionError(url)


def test_check_block():
    assert yt_short.check_block({**ITEM, "youtube": None}) == []
    assert yt_short.check_block(ITEM) == []
    assert yt_short.check_block({**ITEM, "youtube": {"title": "a" * 101}})
    assert yt_short.check_block({**ITEM, "youtube": {"title": "a<b"}})
    assert yt_short.check_block({**ITEM, "youtube": {"title": "a", "privacy": "secret"}})
    assert ig_reel.check_item({**ITEM, "youtube": {"title": ""}})        # wired into the queue check


def test_metadata_labels_ai_and_strips_angle_brackets():
    m = yt_short.metadata(ITEM)
    assert m["status"] == {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    assert "<" not in m["snippet"]["description"] and len(m["snippet"]["title"]) <= 100
    assert "containsSyntheticMedia" not in yt_short.metadata({**ITEM, "is_ai_generated": False})["status"]


def test_due_item_youtube_only_after_manual_instagram(tmp_path):
    manual = {**ITEM, "status": "published"}
    assert ig_reel.due_item([(tmp_path / "a", manual)], "2026-12-17")[0] is not None
    done = {**manual, "youtube_video_id": "V"}
    no_yt = {k: v for k, v in manual.items() if k != "youtube"}
    vetoed = {**ITEM, "status": "vetoed"}
    assert ig_reel.due_item([(tmp_path / "b", done), (tmp_path / "c", no_yt), (tmp_path / "d", vetoed)], "2026-12-17") == (None, None)


def test_upload_flow_resumable_and_reads_privacy_back():
    g, notes = FakeGoogle(), []
    item = dict(ITEM)
    assert yt_short.publish(item, ENV_YT, notes.append, call=g, fetch=lambda u: b"mp4") == 0
    methods = [(m, u) for m, u, _, _ in g.calls]
    assert methods[0] == ("POST", yt_short.TOKEN_URL)
    assert methods[1] == ("POST", yt_short.UPLOAD) and methods[2][0] == "PUT"
    assert g.calls[1][3]["X-Upload-Content-Length"] == "3" and g.calls[2][2] == b"mp4"
    assert item["youtube_video_id"] == "VID1" and item["youtube_privacy"] == "public" and item["youtube_status"] == "uploaded"
    assert not yt_short.pending(item) and "CẢNH BÁO" not in notes[-1]


def test_private_lock_is_reported_to_anh():
    notes, item = [], dict(ITEM)
    yt_short.publish(item, ENV_YT, notes.append, call=FakeGoogle(privacy="private"), fetch=lambda u: b"x")
    assert item["youtube_privacy"] == "private" and "CẢNH BÁO" in notes[-1]


def test_errors_keep_item_pending_and_never_leak_secrets(capsys):
    notes, item = [], dict(ITEM)
    assert yt_short.publish(item, ENV_YT, notes.append, call=FakeGoogle(fail_token=True), fetch=lambda u: b"x") == 1
    assert yt_short.pending(item) and "yt_login" in notes[-1]
    out = capsys.readouterr().out + " ".join(notes)
    for v in ENV_YT.values():
        assert v not in out
    assert yt_short.publish(dict(ITEM), {}, notes.append) == 1 and "thiếu khoá YouTube" in notes[-1]


def _queue(monkeypatch, tmp_path, item, ups, google):
    q = tmp_path / "q"
    q.mkdir(exist_ok=True)
    (q / "x.json").write_text(json.dumps(item))
    monkeypatch.setattr(ig_reel, "load_queue", lambda qdir=q: [(p, json.loads(p.read_text())) for p in q.glob("*.json")])
    monkeypatch.setattr(ig_reel, "tg", lambda tok, method, data=None, call=None: {"result": ups} if method == "getUpdates" else {})
    monkeypatch.setattr(yt_short, "request", google)
    monkeypatch.setattr(yt_short, "video_bytes", lambda it, fetch=None: b"mp4")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "b")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5")
    monkeypatch.delenv("IG_ACCESS_TOKEN", raising=False)
    for k, v in ENV_YT.items():
        monkeypatch.setenv(k, v)
    return q / "x.json"


def _today():
    return ig_reel.datetime.now(ig_reel.VN).strftime("%Y-%m-%d")


def test_main_youtube_needs_same_gate(monkeypatch, tmp_path):
    g = FakeGoogle()
    f = _queue(monkeypatch, tmp_path, {**ITEM, "status": "published"}, [], g)
    assert ig_reel.main("publish") == 0 and g.calls == []          # no preview today -> nothing uploaded
    sent = int(time.time()) - 600
    f.write_text(json.dumps({**ITEM, "status": "published", "preview_date": _today(), "preview_sent_at": sent}))
    assert ig_reel.main("publish") == 0 and g.calls == []          # < 60 min since preview -> nothing uploaded


def test_main_huy_cancels_youtube_and_keeps_instagram_state(monkeypatch, tmp_path):
    sent = int(time.time()) - 7200
    ups = [{"message": {"chat": {"id": 5, "type": "private"}, "date": sent + 60, "text": "HUY"}}]
    g = FakeGoogle()
    f = _queue(monkeypatch, tmp_path, {**ITEM, "status": "published", "preview_date": _today(), "preview_sent_at": sent}, ups, g)
    assert ig_reel.main("publish") == 0 and g.calls == []
    saved = json.loads(f.read_text())
    assert saved["youtube_status"] == "vetoed" and saved["status"] == "published"


def test_main_uploads_youtube_even_without_ig_token(monkeypatch, tmp_path):
    sent = int(time.time()) - 7200
    g = FakeGoogle()
    f = _queue(monkeypatch, tmp_path, {**ITEM, "preview_date": _today(), "preview_sent_at": sent}, [], g)
    assert ig_reel.main("publish") == 1                            # IG token missing -> still reported as failure
    saved = json.loads(f.read_text())
    assert saved["youtube_video_id"] == "VID1" and saved["status"] == "approved"
    assert ig_reel.main("publish") == 1 and sum(1 for c in g.calls if c[0] == "PUT") == 1   # never uploads twice


def test_preview_text_names_youtube_state():
    manual = {**ITEM, "status": "published"}
    t = ig_reel.preview_caption(manual, False, True)
    assert "KHÔNG đăng lại" in t and "YouTube Shorts: tự đăng lúc 9h (public)" in t
    assert "CHƯA đăng được, thiếu khoá YouTube" in ig_reel.preview_caption(ITEM, True, False)


def test_ytcheck_and_workflow_secrets(monkeypatch, tmp_path, capsys):
    _queue(monkeypatch, tmp_path, ITEM, [], FakeGoogle())
    assert ig_reel.main("ytcheck") == 0 and "ALG Sourcing" in capsys.readouterr().out
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    for k in yt_short.SECRETS:
        assert f"secrets.{k}" in wf and f"echo ${k}" not in wf


def test_login_tool_never_prints_tokens():
    src = (ROOT / "tools" / "yt_login.py").read_text()
    assert "print(refresh" not in src and "print(tok" not in src and "print(client_secret" not in src
    assert "access_type" in src and "code_challenge_method" in src


def test_status_read_error_keeps_video_id():
    g = FakeGoogle()

    def flaky(method, url, body=None, headers=None):
        if "/videos?part=status" in url:
            raise RuntimeError("HTTP 500")
        return g(method, url, body, headers)
    item = dict(ITEM)
    assert yt_short.publish(item, ENV_YT, [].append, call=flaky, fetch=lambda u: b"x") == 0
    assert item["youtube_video_id"] == "VID1" and not yt_short.pending(item)


def test_queue_commit_runs_even_when_run_fails():
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    step = wf.split("- name: Commit queue status", 1)[1].split("- name:", 1)[0]
    assert "if: always()" in step


# --- second channel (anh 16/12 «kênh công nghệ ai … làm song song») ---------------------------------
AI_ITEM = {**ITEM, "id": "ai", "instagram": False, "youtube": {"title": "Trợ lý AI thiết kế SolidWorks", "privacy": "public",
                                                               "channel": "ai_vi"}}


def test_channel_uses_its_own_refresh_token():
    g, notes = FakeGoogle(), []
    env = {**ENV_YT, "YT_REFRESH_TOKEN_AI_VI": "rtok-AI"}
    item = dict(AI_ITEM)
    assert yt_short.publish(item, env, notes.append, call=g, fetch=lambda u: b"x") == 0
    assert b"rtok-AI" in g.calls[0][2] and b"rtok-SECRET" not in g.calls[0][2]
    assert yt_short.publish(dict(AI_ITEM), ENV_YT, notes.append) == 1 and "YT_REFRESH_TOKEN_AI_VI" in notes[-1]
    assert yt_short.check_block({**AI_ITEM, "youtube": {"title": "a", "channel": "other"}})


def test_youtube_only_item_never_goes_to_instagram(monkeypatch, tmp_path):
    sent = int(time.time()) - 7200
    g = FakeGoogle()
    f = _queue(monkeypatch, tmp_path, {**AI_ITEM, "preview_date": _today(), "preview_sent_at": sent}, [], g)
    monkeypatch.setenv("YT_REFRESH_TOKEN_AI_VI", "rtok-AI")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    ig = []
    monkeypatch.setattr(ig_reel, "ig_publish", lambda *a, **k: ig.append(1) or "M")
    assert ig_reel.due_item([(f, AI_ITEM)], "2026-12-17")[0] is not None
    assert ig_reel.main("publish") == 0 and ig == []
    saved = json.loads(f.read_text())
    assert saved["youtube_video_id"] == "VID1" and saved["status"] == "approved"
    assert ig_reel.due_item([(f, saved)], "2026-12-17") == (None, None)
    t = ig_reel.preview_caption(AI_ITEM, True, True)
    assert "không dành cho Instagram" in t and "kênh ai_vi" in t


def test_instagram_flag_must_be_bool():
    assert ig_reel.check_item({**AI_ITEM, "instagram": "false"})
    assert ig_reel.check_item(AI_ITEM) == []


def test_login_shows_channel_and_asks_before_saving():
    src = (ROOT / "tools" / "yt_login.py").read_text()
    assert src.index("channel_title(tok") < src.index('refresh = tok.get("refresh_token")') < src.index("secret\", \"set\"")
    assert 'YT_REFRESH_TOKEN_{channel.upper()}' in src   # --channel never writes YT_REFRESH_TOKEN (ALG)


def test_login_refuses_other_projects_client(tmp_path):
    import subprocess
    f = tmp_path / "client_secret_999.json"
    f.write_text(json.dumps({"installed": {"client_id": "999-x.apps.googleusercontent.com", "client_secret": "s"}}))
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "yt_login.py"), str(f), "--channel", "ai_vi"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode != 0 and "Sai tệp JSON" in (r.stderr + r.stdout)


# --- AI channel on its own Google account (Personal mode refuses brand channels, 403 client_user_mismatch) ---
def test_channel_own_client_is_used_and_alg_client_untouched():
    g = FakeGoogle()
    env = {**ENV_YT, "YT_CLIENT_ID_AI_VI": "cid-AI", "YT_CLIENT_SECRET_AI_VI": "cs-AI", "YT_REFRESH_TOKEN_AI_VI": "rtok-AI"}
    yt_short.publish(dict(AI_ITEM), env, [].append, call=g, fetch=lambda u: b"x")
    form = g.calls[0][2]
    assert b"cid-AI" in form and b"cs-AI" in form and b"csecret-XYZ" not in form
    g2 = FakeGoogle()
    yt_short.publish(dict(ITEM), env, [].append, call=g2, fetch=lambda u: b"x")
    assert b"cid-AI" not in g2.calls[0][2] and b"rtok-SECRET" in g2.calls[0][2]


def test_login_channel_mode_never_writes_alg_secrets(tmp_path):
    import subprocess
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"installed": {"client_id": "202450617280-x.apps.googleusercontent.com", "client_secret": "s"}}))
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "yt_login.py"), str(f), "--channel", "ai_vi"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode != 0 and "client của kênh ALG" in (r.stderr + r.stdout)
    src = (ROOT / "tools" / "yt_login.py").read_text()
    block = src[src.index("    if channel:  # channel on its OWN"):src.index("    else:\n        values")]
    assert '"YT_CLIENT_ID"' not in block and '"YT_CLIENT_SECRET"' not in block and '"YT_REFRESH_TOKEN"' not in block


# --- anh 16/12: YouTube paused (terminated-creator rule); Instagram unchanged ---------------------------
def test_workflow_keeps_youtube_paused():
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    assert 'YT_PAUSED: "true"' in wf


def test_paused_uploads_nothing_and_youtube_only_item_not_due(monkeypatch, tmp_path):
    sent = int(time.time()) - 7200
    g = FakeGoogle()
    f = _queue(monkeypatch, tmp_path, {**ITEM, "status": "published", "preview_date": _today(), "preview_sent_at": sent}, [], g)
    monkeypatch.setenv("YT_PAUSED", "true")
    try:
        assert ig_reel.main("publish") == 0 and g.calls == []
        assert "youtube_video_id" not in json.loads(f.read_text())
    finally:
        yt_short.PAUSED = False


# --- anh 18/12 «ok bật lại YouTube kênh ALG»: only ALG resumed, ai_vi stays paused ---------------------
def test_only_alg_channel_resumed():
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    assert 'YT_RESUMED_CHANNELS: "alg"' in wf
    yt_short.PAUSED, yt_short.RESUMED = True, {"alg"}
    try:
        assert yt_short.pending(dict(ITEM))                      # ALG (no channel) uploads
        assert not yt_short.pending(dict(AI_ITEM))               # ai_vi stays paused
        assert yt_short.publish(dict(AI_ITEM), {**ENV_YT, "YT_REFRESH_TOKEN_AI_VI": "r"}, [].append) == 0
    finally:
        yt_short.PAUSED, yt_short.RESUMED = False, set()


def test_caption_max_5_hashtags():
    assert ig_reel.check_item({**ITEM, "caption": ITEM["caption"] + " #a #b #c #d #e #f"})
    assert ig_reel.check_item({**ITEM, "caption": ITEM["caption"] + " #a #b #c #d #e"}) == []

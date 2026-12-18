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


# --- review fixes 16/12 (anh's paste): fail closed, veto from preview time, pairing -------------
T0 = 1_800_000_000
PREVIEWED = {**ITEM, "preview_date": "2026-12-17", "preview_sent_at": T0}


def test_gate_no_preview_today_never_publishes():
    assert ig_reel.publish_gate(ITEM, "2026-12-17", T0 + 7200, 5, [], True)[0] == "skip"
    stale = {**PREVIEWED, "preview_date": "2026-12-16"}
    assert ig_reel.publish_gate(stale, "2026-12-17", T0 + 7200, 5, [], True)[0] == "skip"


def test_gate_fails_without_chat_id_or_updates():
    assert ig_reel.publish_gate(PREVIEWED, "2026-12-17", T0 + 7200, "", [], True)[0] == "fail"
    assert ig_reel.publish_gate(PREVIEWED, "2026-12-17", T0 + 7200, 5, [], False)[0] == "fail"


def test_gate_counts_huy_from_preview_time_and_needs_window():
    huy_after = [{"message": {"chat": {"id": 5}, "date": T0 + 60, "text": "HUY"}}]
    huy_before = [{"message": {"chat": {"id": 5}, "date": T0 - 60, "text": "HUY"}}]
    assert ig_reel.publish_gate(PREVIEWED, "2026-12-17", T0 + 7200, 5, huy_after, True)[0] == "veto"
    assert ig_reel.publish_gate(PREVIEWED, "2026-12-17", T0 + 7200, 5, huy_before, True)[0] == "publish"
    late = T0 + (ig_reel.MIN_VETO_MINUTES * 60) - 1   # cron ran late: window too short
    assert ig_reel.publish_gate(PREVIEWED, "2026-12-17", late, 5, [], True)[0] == "skip"
    assert ig_reel.publish_gate(PREVIEWED, "2026-12-17", T0 + 7200, 5, [], True)[0] == "publish"


def test_pairing_needs_exact_code_never_last_chat():
    ups = [{"message": {"chat": {"id": 5, "type": "private"}, "text": "alg-pair-7Q2"}},
           {"message": {"chat": {"id": 9, "type": "private"}, "text": "hello"}}]
    assert ig_reel.pair_chat_id(ups, "alg-pair-7Q2") == 5
    assert ig_reel.pair_chat_id(ups, "") is None and ig_reel.pair_chat_id(ups, "abc") is None
    assert ig_reel.pair_chat_id(ups + [{"message": {"chat": {"id": 7, "type": "private"}, "text": "alg-pair-7Q2"}}],
                                "alg-pair-7Q2") is None  # two chats sent it: ambiguous -> refuse


def test_main_publish_without_chat_or_preview_posts_nothing(monkeypatch, tmp_path):
    q = tmp_path / "q"
    q.mkdir()
    (q / "x.json").write_text(json.dumps({**ITEM, "publish_date": "2000-01-01"}))
    monkeypatch.setattr(ig_reel, "QUEUE", q)
    monkeypatch.setattr(ig_reel, "load_queue", lambda qdir=q: [(p, json.loads(p.read_text())) for p in q.glob("*.json")])
    published = []
    monkeypatch.setattr(ig_reel, "ig_publish", lambda *a, **k: published.append(1) or "M")
    monkeypatch.setattr(ig_reel, "tg", lambda tok, method, data=None, call=None: {"result": []})
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "b")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert ig_reel.main("publish") == 1                     # no chat id -> fail
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5")
    assert ig_reel.main("publish") == 0                     # chat ok but no preview today -> skip
    assert published == []
    assert json.loads((q / "x.json").read_text())["status"] == "approved"


def test_main_preview_pairs_by_code_only(monkeypatch, tmp_path):
    q = tmp_path / "q"
    q.mkdir()
    (q / "x.json").write_text(json.dumps({**ITEM, "publish_date": "2000-01-01"}))
    monkeypatch.setattr(ig_reel, "load_queue", lambda qdir=q: [(p, json.loads(p.read_text())) for p in q.glob("*.json")])
    sent = []
    ups = [{"message": {"chat": {"id": 9, "type": "private"}, "text": "hello"}}]

    def fake_tg(tok, method, data=None, call=None):
        if method == "getUpdates":
            return {"result": ups}
        sent.append((method, data["chat_id"]))
        return {"ok": True}
    monkeypatch.setattr(ig_reel, "tg", fake_tg)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "b")
    monkeypatch.setenv("TELEGRAM_PAIR_CODE", "alg-pair-7Q2")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert ig_reel.main("preview") == 1 and sent == []      # stranger's chat is never used
    ups.append({"message": {"chat": {"id": 5, "type": "private"}, "text": "alg-pair-7Q2"}})
    assert ig_reel.main("preview") == 0 and sent == [("sendVideo", "5")]
    assert (tmp_path / "tg_chat_id").read_text() == "5"
    saved = json.loads((q / "x.json").read_text())
    assert isinstance(saved["preview_sent_at"], int) and saved["preview_date"]


# --- pairing diagnostics 16/12 (anh's paste): public-log safe, one specific cause -----------------
CODE = "Zq7-k2Lm9x"


def _pm(cid, text):
    return {"message": {"chat": {"id": cid, "type": "private", "username": "someone"}, "text": text}}


def test_diagnostics_only_counts_and_booleans():
    d = ig_reel.pair_diagnostics([_pm(5, CODE), _pm(9, "hi")], CODE, "alg_ig_preview_bot", "")
    assert d["updates"] == 2 and d["private_messages"] == 2 and d["distinct_private_chats"] == 2
    assert d["exact_matches"] == 1 and d["loose_match"] and d["code_len_ge_10"] and d["bot_username_ok"]
    assert not d["webhook_set"]
    dump = repr(d)
    for secret in (CODE, "hi", "5", "9", "someone"):
        assert f"'{secret}'" not in dump and f"={secret}" not in dump
    assert all(isinstance(v, (bool, int)) for v in d.values())


def test_pair_cause_names_one_specific_cause():
    ok = [_pm(5, CODE)]
    assert "another bot" in ig_reel.pair_cause(ig_reel.pair_diagnostics(ok, CODE, "other_bot", ""))
    assert "webhook" in ig_reel.pair_cause(ig_reel.pair_diagnostics(ok, CODE, "alg_ig_preview_bot", "https://x"))
    assert "shorter than 10" in ig_reel.pair_cause(ig_reel.pair_diagnostics(ok, "short", "alg_ig_preview_bot", ""))
    assert "no pending updates" in ig_reel.pair_cause(ig_reel.pair_diagnostics([], CODE, "alg_ig_preview_bot", ""))
    loose = [_pm(5, CODE.lower() + " ")]
    assert "case/spaces" in ig_reel.pair_cause(ig_reel.pair_diagnostics(loose, CODE, "alg_ig_preview_bot", ""))
    assert "differ" in ig_reel.pair_cause(ig_reel.pair_diagnostics([_pm(5, "nope")], CODE, "alg_ig_preview_bot", ""))
    assert ig_reel.pair_cause(ig_reel.pair_diagnostics(ok, CODE, "alg_ig_preview_bot", "")) is None
    assert ig_reel.pair_chat_id(loose, CODE) is None   # pairing itself stays exact-match


def test_main_pair_prints_no_secrets(monkeypatch, tmp_path, capsys):
    q = tmp_path / "q"
    q.mkdir()
    monkeypatch.setattr(ig_reel, "load_queue", lambda qdir=q: [])

    def fake_tg(tok, method, data=None, call=None):
        return {"getUpdates": {"result": [_pm(123456, "wrong text here")]}, "getMe": {"result": {"username": "alg_ig_preview_bot"}},
                "getWebhookInfo": {"result": {"url": ""}}}[method]
    monkeypatch.setattr(ig_reel, "tg", fake_tg)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-secret-token")
    monkeypatch.setenv("TELEGRAM_PAIR_CODE", CODE)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    assert ig_reel.main("pair") == 1
    out = capsys.readouterr().out
    assert "differ" in out and "diag exact_matches=0" in out
    for secret in (CODE, "123456", "wrong text", "bot-secret-token", "someone"):
        assert secret not in out


def test_publish_without_ig_token_still_records_huy(monkeypatch, tmp_path):
    q = tmp_path / "q"
    q.mkdir()
    import time as _t
    today = ig_reel.datetime.now(ig_reel.VN).strftime("%Y-%m-%d")
    sent = int(_t.time()) - 7200
    (q / "x.json").write_text(json.dumps({**ITEM, "publish_date": "2000-01-01", "preview_date": today, "preview_sent_at": sent}))
    monkeypatch.setattr(ig_reel, "load_queue", lambda qdir=q: [(p, json.loads(p.read_text())) for p in q.glob("*.json")])
    ups = [{"message": {"chat": {"id": 5, "type": "private"}, "date": sent + 60, "text": "HUY"}}]
    monkeypatch.setattr(ig_reel, "tg", lambda tok, method, data=None, call=None: {"result": ups} if method == "getUpdates" else {})
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "b")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5")
    monkeypatch.delenv("IG_ACCESS_TOKEN", raising=False)
    assert ig_reel.main("publish") == 0
    assert json.loads((q / "x.json").read_text())["status"] == "vetoed"
    ups.clear()
    (q / "x.json").write_text(json.dumps({**ITEM, "publish_date": "2000-01-01", "preview_date": today, "preview_sent_at": sent}))
    assert ig_reel.main("publish") == 1   # no HUY, no token -> fail, nothing published
    assert json.loads((q / "x.json").read_text())["status"] == "approved"


def test_http_errors_never_carry_tokens():
    u = "https://api.telegram.org/bot123456:ABC-secret/getMe"
    assert "ABC-secret" not in ig_reel.safe_url(u) and ig_reel.safe_url(u).endswith("/bot***/getMe")
    assert "SECRETVAL" not in ig_reel.safe_url("https://graph.instagram.com/refresh_access_token?access_token=SECRETVAL")
    import urllib.error
    import urllib.request

    def boom(*a, **k):
        raise urllib.error.HTTPError(u, 401, "x", {}, __import__("io").BytesIO(b"unauthorized"))
    orig = urllib.request.urlopen
    urllib.request.urlopen = boom
    try:
        with pytest.raises(RuntimeError) as e:
            ig_reel.http("GET", u)
        assert "ABC-secret" not in str(e.value)
    finally:
        urllib.request.urlopen = orig


def test_preview_text_never_promises_post_without_ig_token():
    no = ig_reel.preview_caption(ITEM, False)
    assert "CHƯA đăng được, thiếu khoá Instagram" in no and "tự đăng lúc 9h" not in no
    yes = ig_reel.preview_caption(ITEM, True)
    assert "tự đăng lúc 9h" in yes and "CHƯA" not in yes
    assert no.endswith(ITEM["caption"]) and yes.endswith(ITEM["caption"])


# --- 18/12: GitHub schedules ran 3.5 h and 6 h late on 17/12 -> hourly cron + auto mode ---------------
def _vn(h):
    return ig_reel.datetime(2026, 12, 17, h, 30, tzinfo=ig_reel.VN)


def test_auto_mode_preview_then_publish_whatever_the_delay(tmp_path):
    p = tmp_path / "x.json"
    item = {**ITEM, "publish_date": "2026-12-17"}
    q = [(p, item)]
    assert ig_reel.auto_mode(q, "2026-12-17", _vn(6), 0)[0] == "wait"
    assert ig_reel.auto_mode(q, "2026-12-17", _vn(7), 0)[0] == "preview"
    assert ig_reel.auto_mode(q, "2026-12-17", _vn(13), 0)[0] == "preview"   # very late run still previews first
    sent = int(_vn(7).timestamp())
    q = [(p, {**item, "preview_date": "2026-12-17", "preview_sent_at": sent})]
    assert ig_reel.auto_mode(q, "2026-12-17", _vn(8), sent + 3600)[0] == "wait"      # never before 9h
    assert ig_reel.auto_mode(q, "2026-12-17", _vn(9), sent + 7200)[0] == "publish"
    late = [(p, {**item, "preview_date": "2026-12-17", "preview_sent_at": int(_vn(12).timestamp())})]
    assert ig_reel.auto_mode(late, "2026-12-17", _vn(12), int(_vn(12).timestamp()) + 600)[0] == "wait"  # 60-min window


def test_schedule_runs_auto_hourly():
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    assert '"23 0-6 * * *"' in wf and "MODE=auto" in wf

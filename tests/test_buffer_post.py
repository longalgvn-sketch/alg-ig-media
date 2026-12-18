"""Buffer hand-off: same fail-closed gate, fake GraphQL only (no network, no keys)."""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import buffer_post  # noqa: E402
import ig_reel  # noqa: E402

ITEM = {"id": "x", "video_url": "https://raw.githubusercontent.com/a/b/main/x.mp4", "caption": "Rope sofa. Voice made with AI.",
        "publish_date": "2000-01-01", "status": "approved", "approved": True, "is_ai_generated": True,
        "instagram": False, "buffer": {"channel_id": "ch1", "service": "instagram"}}
ENV = {"BUFFER_API_KEY": "bufkey-SECRET", "TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "42"}
T0 = 1_800_000_000

SCHEMA = {
    "CreatePostInput": {"inputFields": [{"name": n, "type": {"name": t}} for n, t in
                                        (("text", "String"), ("channelId", "ChannelId"), ("mode", "ShareMode"),
                                         ("schedulingType", "SchedulingType"), ("assets", "AssetInput"),
                                         ("metadata", "PostInputMetaData"))]},
    "ShareMode": {"enumValues": [{"name": "shareNow"}, {"name": "customScheduled"}]},
    "AssetInput": {"inputFields": [{"name": "video", "type": {"name": "VideoAssetInput"}}]},
    "VideoAssetInput": {"inputFields": [{"name": "id", "type": {"name": "AssetId"}}]},
    "PostInputMetaData": {"inputFields": [{"name": "instagram", "type": {"name": "InstagramPostMetadataInput"}},
                                          {"name": "facebook", "type": {"name": "FacebookPostMetadataInput"}}]},
    "InstagramPostMetadataInput": {"inputFields": [{"name": n, "type": {"name": "X"}} for n in ("type", "shouldShareToFeed", "isAiGenerated")]},
    "FacebookPostMetadataInput": {"inputFields": [{"name": "type", "type": {"name": "PostTypeFacebook"}}]},
    "Query": {"fields": [{"name": "channels"}]},
    "Mutation": {"fields": [{"name": "createPost", "type": {"kind": "NON_NULL", "ofType": {"name": "PostActionPayload"}}}]},
    "PostActionPayload": {"possibleTypes": [{"name": "PostActionSuccess", "fields": [{"name": "post"}]},
                                            {"name": "InvalidInputError", "fields": [{"name": "message"}]}]},
}


class FakeBuffer:
    def __init__(self, schema=SCHEMA, result=None, fail=False):
        self.schema, self.calls, self.fail = schema, [], fail
        self.result = result if result is not None else {"__typename": "PostActionSuccess", "post": {"id": "p9"}}

    def __call__(self, key, query, variables=None, call=None):
        assert key == "bufkey-SECRET"
        self.calls.append((query, variables))
        if self.fail:
            raise RuntimeError("Buffer HTTP 401: unauthorized")
        if "account" in query:
            return {"account": {"organizations": [{"id": "o1", "name": "ALG"}]}}
        if "channels(" in query:
            return {"channels": [{"id": "ch1", "name": "algsourcing", "service": "instagram", "isDisconnected": False}]}
        if "__type(" in query:
            t = self.schema.get(variables["n"])
            return {"__type": {"name": variables["n"], **t} if t else None}
        return {"createPost": self.result}


def test_check_block():
    assert buffer_post.check_block(ITEM) == []
    assert ig_reel.check_item(ITEM) == []
    assert buffer_post.check_block({**ITEM, "instagram": True})  # would double-post
    assert buffer_post.check_block({**ITEM, "buffer": {"channel_id": "c", "service": "tiktok"}})
    assert buffer_post.check_block({**ITEM, "buffer": {"service": "facebook"}})
    assert buffer_post.check_block({k: v for k, v in ITEM.items() if k != "instagram"} | {"buffer": {"channel_id": "c", "service": "facebook"}}) == []


def test_schema_report_passes_and_fails(monkeypatch):
    monkeypatch.setattr(buffer_post, "gql", FakeBuffer())
    ok, lines = buffer_post.schema_report("bufkey-SECRET")
    assert ok and any("enum ShareMode: shareNow" in ln for ln in lines) and any("PostActionSuccess" in ln for ln in lines)
    bad = {**SCHEMA, "CreatePostInput": {"inputFields": [{"name": "text", "type": {"name": "String"}}]}}
    monkeypatch.setattr(buffer_post, "gql", FakeBuffer(schema=bad))
    ok, lines = buffer_post.schema_report("bufkey-SECRET")
    assert not ok and any("MISSING" in ln for ln in lines)


def fake_raw(log=None, fail=False):
    def raw(method, url, key, body=b"", headers=None):
        assert key == "bufkey-SECRET"
        if log is not None:
            log.append((method, url, headers or {}))
        if method == "POST":
            return 201, {"Location": "https://uploads.buffer.com/uploads/U1"}, ""
        return (500, {}, "boom") if fail else (200, {}, '{"id": "asset9", "status": "ready"}')
    return raw


def test_publish_sends_reel_share_now(monkeypatch):
    fake = FakeBuffer()
    monkeypatch.setattr(buffer_post, "gql", fake)
    monkeypatch.setattr(buffer_post, "_raw", fake_raw())
    import yt_short
    monkeypatch.setattr(yt_short, "video_bytes", lambda it, fetch=None: b"mp4")
    it, said = dict(ITEM), []
    assert buffer_post.publish(it, ENV, said.append) == 0
    q, v = fake.calls[-1]
    assert "... on PostActionSuccess { post { id } }" in q and "... on InvalidInputError { message }" in q
    inp = v["input"]
    assert inp["mode"] == "shareNow" and inp["channelId"] == "ch1" and inp["assets"] == {"video": {"id": "asset9"}}
    assert inp["metadata"]["instagram"] == {"type": "reel", "shouldShareToFeed": True, "isAiGenerated": True}
    assert inp["text"] == ITEM["caption"] and inp["schedulingType"] == "automatic"
    assert it["buffer_status"] == "sent" and it["buffer_post_id"] == "p9"
    fb = {**ITEM, "buffer": {"channel_id": "ch2", "service": "facebook"}}
    assert buffer_post.publish(fb, ENV, said.append) == 0
    assert fake.calls[-1][1]["input"]["metadata"] == {"facebook": {"type": "reel"}}


def test_upload_sends_org_metadata_and_fails_closed():
    log = []
    assert buffer_post.upload("bufkey-SECRET", "o1", b"abc", fake_raw(log)) == "asset9"
    assert log[0][2]["Upload-Length"] == "3" and "organizationId bzE=" in log[0][2]["Upload-Metadata"]
    assert "filename " in log[0][2]["Upload-Metadata"]  # live server 18/12: 400 «Expected "filename"» without it
    assert log[1][0] == "PATCH" and log[1][1].endswith("/U1")
    import pytest
    with pytest.raises(RuntimeError):
        buffer_post.upload("bufkey-SECRET", "o1", b"abc", fake_raw(fail=True))


def test_errors_keep_item_pending_and_never_leak_key(monkeypatch, capsys):
    said = []
    monkeypatch.setattr(buffer_post, "_raw", fake_raw())
    import yt_short
    monkeypatch.setattr(yt_short, "video_bytes", lambda it, fetch=None: b"mp4")
    for fake in (FakeBuffer(fail=True), FakeBuffer(result={"__typename": "InvalidInputError", "message": "video too long"})):
        monkeypatch.setattr(buffer_post, "gql", fake)
        it = dict(ITEM)
        assert buffer_post.publish(it, ENV, said.append) == 1
        assert buffer_post.pending(it)
    assert any("video too long" in s for s in said)
    out = capsys.readouterr().out + " ".join(said)
    assert "bufkey-SECRET" not in out
    it = dict(ITEM)
    assert buffer_post.publish(it, {}, said.append) == 1 and "thiếu BUFFER_API_KEY" in said[-1]


def _queue(monkeypatch, tmp_path, item, ups, fake):
    q = tmp_path / "q"
    q.mkdir(exist_ok=True)
    (q / "x.json").write_text(json.dumps(item))
    monkeypatch.setattr(ig_reel, "load_queue", lambda qdir=q: [(p, json.loads(p.read_text())) for p in q.glob("*.json")])
    monkeypatch.setattr(ig_reel, "tg", lambda tok, method, data=None, call=None: {"result": ups} if method == "getUpdates" else {})
    monkeypatch.setattr(buffer_post, "gql", fake)
    monkeypatch.setattr(buffer_post, "_raw", fake_raw())
    import yt_short
    monkeypatch.setattr(yt_short, "video_bytes", lambda it, fetch=None: b"mp4")
    monkeypatch.setattr(ig_reel.time, "time", lambda: T0 + 2 * 3600)
    return q / "x.json"


def _env(monkeypatch, env):
    for k in ("IG_ACCESS_TOKEN", "BUFFER_API_KEY", "LI_ACCESS_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_PAIR_CODE"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)


def test_main_buffer_needs_same_gate_and_huy_cancels(monkeypatch, tmp_path):
    _env(monkeypatch, ENV)
    fake = FakeBuffer()
    _queue(monkeypatch, tmp_path, ITEM, [], fake)  # no preview today -> nothing sent
    assert ig_reel.main("publish") == 0
    assert not fake.calls
    today = datetime.fromtimestamp(T0 + 2 * 3600, ig_reel.VN).strftime("%Y-%m-%d")
    monkeypatch.setattr(ig_reel, "datetime", type("D", (), {"now": staticmethod(lambda tz=None: datetime.fromtimestamp(T0 + 2 * 3600, tz)),
                                                         "strptime": staticmethod(datetime.strptime)}))
    prev = {**ITEM, "preview_date": today, "preview_sent_at": T0}
    path = _queue(monkeypatch, tmp_path, prev, [], fake)
    assert ig_reel.main("publish") == 0
    saved = json.loads(path.read_text())
    assert saved["buffer_status"] == "sent" and saved["status"] == "approved"  # no direct Instagram post
    huy = [{"message": {"chat": {"id": 42}, "date": T0 + 60, "text": "HUY"}}]
    fake2 = FakeBuffer()
    path = _queue(monkeypatch, tmp_path, prev, huy, fake2)
    assert ig_reel.main("publish") == 0
    assert json.loads(path.read_text())["buffer_status"] == "vetoed" and not fake2.calls


def test_preview_and_buffercheck_and_workflow(monkeypatch, tmp_path, capsys):
    t = ig_reel.preview_caption(ITEM, False, has_buffer=True)
    assert "Buffer → Instagram: gửi lúc 9h" in t and "huỷ Buffer" in t
    assert "thiếu BUFFER_API_KEY" in ig_reel.preview_caption(ITEM, False)
    _env(monkeypatch, ENV)
    _queue(monkeypatch, tmp_path, {**ITEM, "approved": False}, [], FakeBuffer())
    assert ig_reel.main("buffercheck") == 0
    out = capsys.readouterr().out
    assert "Buffer schema OK" in out and "bufkey-SECRET" not in out
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    assert "secrets.BUFFER_API_KEY" in wf and "buffercheck" in wf


def test_probe_never_posts(monkeypatch):
    seen = []
    monkeypatch.setattr(buffer_post, "gql", FakeBuffer())
    monkeypatch.setattr(buffer_post, "_raw", lambda m, u, k, b=b"", h=None: seen.append((m, u)) or
                        (201, {"Location": "/uploads/abc"}, '{"id": "a1"}'))
    lines = buffer_post.probe("bufkey-SECRET", b"mp4")
    assert [m for m, _ in seen] == ["POST", "PATCH", "HEAD"] and all("uploads.buffer.com" in u for _, u in seen)
    assert not any("createPost" in q for q, _ in FakeBuffer().calls) and "bufkey-SECRET" not in " ".join(lines)


def test_short_veto_window_needs_a_note():
    today = "2026-12-18"
    base = {**ITEM, "preview_date": today, "preview_sent_at": T0}
    gate = lambda it: ig_reel.publish_gate(it, today, T0 + 180, "42", [], True)[0]  # noqa: E731
    assert gate(base) == "skip"  # default 60 min
    assert gate({**base, "min_veto_minutes": 2}) == "skip"  # no note -> default kept
    assert gate({**base, "min_veto_minutes": 2, "min_veto_note": "anh asked"}) == "publish"
    assert gate({**base, "min_veto_minutes": -5, "min_veto_note": "x"}) == "skip"


def test_in_item_limits_manual_run_to_one_item(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, {**ENV, "IN_ITEM": "second"})
    q = tmp_path / "q2"
    q.mkdir()
    (q / "a.json").write_text(json.dumps({**ITEM, "id": "first"}))
    (q / "b.json").write_text(json.dumps({**ITEM, "id": "second"}))
    monkeypatch.setattr(ig_reel, "load_queue", lambda qdir=q: [(p, json.loads(p.read_text())) for p in sorted(q.glob("*.json"))])
    monkeypatch.setattr(ig_reel, "tg", lambda tok, method, data=None, call=None: {"result": []} if method == "getUpdates" else {})
    assert ig_reel.main("preview", dry_run=True) == 0
    out = capsys.readouterr().out
    assert "due: second" in out and "due: first" not in out
    monkeypatch.delenv("IN_ITEM")

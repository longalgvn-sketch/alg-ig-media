"""Extra channels (TikTok via Buffer, LinkedIn via Zernio): same gate, HUY cancels, a retry never re-posts (no network)."""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import ig_reel  # noqa: E402
import kenh_them  # noqa: E402
import zernio_post  # noqa: E402
from test_buffer_post import ENV, T0, FakeBuffer, _env, _queue  # noqa: E402

TT = {"via": "buffer", "channel_id": "tt1", "platform": "tiktok"}
LI = {"via": "zernio", "account_id": "li1", "platform": "linkedin"}
ITEM = {"id": "x", "video_url": "https://raw.githubusercontent.com/a/b/main/x.mp4", "caption": "Steel bed. Voice made with AI.",
        "publish_date": "2000-01-01", "status": "approved", "approved": True, "is_ai_generated": True,
        "instagram": False, "kenh_them": [TT, LI]}
ENV2 = {**ENV, "ZERNIO_API_KEY": "zkey-SECRET"}


def fake_post(log, status=201):
    def post(url, key, body, idem):
        assert key == "zkey-SECRET"
        log.append((url, body, idem))
        return status, json.dumps({"post": {"_id": "z7"}}) if status == 201 else '{"error": "bad"}'
    return post


def test_check_block():
    assert kenh_them.check_block(ITEM) == [] and ig_reel.check_item(ITEM) == []
    assert kenh_them.check_block({**ITEM, "kenh_them": []})
    assert kenh_them.check_block({**ITEM, "kenh_them": [{**TT, "platform": "myspace"}]})
    assert kenh_them.check_block({**ITEM, "kenh_them": [{"via": "buffer", "platform": "tiktok"}]})  # no id
    assert kenh_them.check_block({**ITEM, "kenh_them": [TT, TT]})  # would double-post
    assert kenh_them.check_block({k: v for k, v in ITEM.items() if k != "kenh_them"}) == []


def test_publish_each_target_once(monkeypatch):
    fake, zlog, said = FakeBuffer(), [], []
    _queue(monkeypatch, Path(__import__("tempfile").mkdtemp()), ITEM, [], fake)
    it = json.loads(json.dumps(ITEM))
    assert kenh_them.publish(it, ENV2, said.append, post=fake_post(zlog)) == 0
    q, v = fake.calls[-1]
    assert v["input"]["channelId"] == "tt1" and v["input"]["mode"] == "shareNow"
    assert v["input"]["metadata"] == {"tiktok": {"isAiGenerated": True}}
    assert v["input"]["assets"] == {"video": {"id": "asset9"}}
    url, body, idem = zlog[0]
    assert body["platforms"] == [{"platform": "linkedin", "accountId": "li1"}] and body["publishNow"] is True
    assert idem == "alg-x-linkedin-li1"
    assert it["kenh_them_sent"] == {"buffer:tt1": "p9", "zernio:li1": "z7"} and not kenh_them.pending(it)
    n = len(fake.calls)
    assert kenh_them.publish(it, ENV2, said.append, post=fake_post(zlog)) == 0  # retry: nothing new
    assert len(fake.calls) == n and len(zlog) == 1


def test_one_failure_does_not_block_other(monkeypatch):
    fake, zlog, said = FakeBuffer(), [], []
    _queue(monkeypatch, Path(__import__("tempfile").mkdtemp()), ITEM, [], fake)
    it = json.loads(json.dumps(ITEM))
    assert kenh_them.publish(it, ENV2, said.append, post=fake_post(zlog, status=400)) == 1
    assert it["kenh_them_sent"] == {"buffer:tt1": "p9"} and kenh_them.pending(it)
    assert any("LỖI" in s and "LinkedIn" in s for s in said)
    it2 = json.loads(json.dumps(ITEM))
    assert kenh_them.publish(it2, ENV, said.append, post=fake_post(zlog)) == 1  # no Zernio key: refuse, say so
    assert any("thiếu ZERNIO_API_KEY" in s for s in said)


def test_main_same_gate_and_huy(monkeypatch, tmp_path):
    _env(monkeypatch, ENV2)
    monkeypatch.setenv("ZERNIO_API_KEY", "zkey-SECRET")
    zlog = []
    monkeypatch.setattr(zernio_post, "_post", fake_post(zlog))
    fake = FakeBuffer()
    _queue(monkeypatch, tmp_path, ITEM, [], fake)  # no preview today -> nothing sent
    assert ig_reel.main("publish") == 0
    assert not fake.calls and not zlog
    today = datetime.fromtimestamp(T0 + 2 * 3600, ig_reel.VN).strftime("%Y-%m-%d")
    monkeypatch.setattr(ig_reel, "datetime", type("D", (), {"now": staticmethod(lambda tz=None: datetime.fromtimestamp(T0 + 2 * 3600, tz)),
                                                         "strptime": staticmethod(datetime.strptime)}))
    prev = {**ITEM, "preview_date": today, "preview_sent_at": T0}
    path = _queue(monkeypatch, tmp_path, prev, [], fake)
    assert ig_reel.main("publish") == 0
    assert set(json.loads(path.read_text())["kenh_them_sent"]) == {"buffer:tt1", "zernio:li1"}
    huy = [{"message": {"chat": {"id": 42}, "date": T0 + 60, "text": "HUY"}}]
    fake2, zlog[:] = FakeBuffer(), []
    path = _queue(monkeypatch, tmp_path, prev, huy, fake2)
    assert ig_reel.main("publish") == 0
    assert json.loads(path.read_text())["kenh_them_status"] == "vetoed" and not fake2.calls and not zlog


def test_preview_lines():
    t = ig_reel.preview_caption(ITEM, False, env=ENV)
    assert "Buffer → TikTok: gửi lúc 9h" in t and "Zernio → LinkedIn: CHƯA gửi được" in t and "HUY" in t


def test_second_buffer_key_and_facebook(monkeypatch):
    """anh 18/12: Page Ná + Threads live in a 2nd Buffer account -> entry names BUFFER_API_KEY_2."""
    na = {"via": "buffer", "channel_id": "na1", "platform": "facebook", "key": "BUFFER_API_KEY_2"}
    th = {"via": "buffer", "channel_id": "th1", "platform": "threads", "key": "BUFFER_API_KEY_2"}
    it = {**ITEM, "kenh_them": [na, th]}
    assert kenh_them.check_block(it) == []
    assert kenh_them.check_block({**ITEM, "kenh_them": [{**na, "key": "IG_ACCESS_TOKEN"}]})  # only Buffer key names
    assert kenh_them.check_block({**ITEM, "kenh_them": [{**na, "key": "bufkey-SECRET"}]})  # never a key value
    said = []
    assert kenh_them.publish(json.loads(json.dumps(it)), ENV, said.append) == 1  # key 2 missing -> refuse, name it
    assert any("thiếu BUFFER_API_KEY_2" in s for s in said)
    fake = FakeBuffer()  # asserts every call uses bufkey-SECRET
    _queue(monkeypatch, Path(__import__("tempfile").mkdtemp()), it, [], fake)
    it2, saved = json.loads(json.dumps(it)), []
    assert kenh_them.publish(it2, {"BUFFER_API_KEY_2": "bufkey-SECRET"}, said.append, save=lambda: saved.append(1)) == 0
    posts = [v["input"] for q, v in fake.calls if v and "input" in v]
    assert posts[0]["metadata"] == {"facebook": {"type": "reel"}} and posts[1]["channelId"] == "th1"
    assert "metadata" not in posts[1] and len(saved) == 2
    assert sum(1 for q, v in fake.calls if "account" in q) == 1  # one upload per account per run
    assert "Buffer → Page Facebook: CHƯA gửi được, thiếu BUFFER_API_KEY_2." in ig_reel.preview_caption(it, False, env=ENV)


def test_kenhcheck_lists_every_key(monkeypatch, capsys):
    fake = FakeBuffer()
    monkeypatch.setattr(kenh_them.buffer_post, "gql", fake)
    ok, lines = kenh_them.accounts({"BUFFER_API_KEY_2": "bufkey-SECRET", "OTHER": "x"},
                                   get=lambda url, key: (200, '{"accounts": []}'))
    assert ok and lines == ["BUFFER_API_KEY_2: buffer channel ch1 instagram algsourcing disconnected=False"]
    ok, lines = kenh_them.accounts({"ZERNIO_API_KEY": "z"}, get=lambda url, key: (200, '{"accounts": [{"_id": "a1", "platform": "linkedin", "name": "Long"}]}'))
    assert ok and lines == ["ZERNIO_API_KEY: zernio account a1 linkedin Long"]
    assert kenh_them.accounts({})[0] is False
    assert not any("bufkey-SECRET" in ln for ln in lines)


def test_key_expiry_warnings(tmp_path):
    f = tmp_path / "h.json"
    f.write_text(json.dumps({"_note": "x", "BUFFER_API_KEY": "2027-01-17", "BUFFER_API_KEY_2": "2027-12-18"}))
    env = {"BUFFER_API_KEY": "k", "BUFFER_API_KEY_2": "k2"}
    assert kenh_them.expiry_warnings("2027-01-09", f, env) == []
    w = kenh_them.expiry_warnings("2027-01-10", f, env)
    assert len(w) == 1 and "BUFFER_API_KEY còn 7 ngày" in w[0]
    assert "đã hết hạn" in kenh_them.expiry_warnings("2027-01-18", f, env)[0]
    assert kenh_them.expiry_warnings("2027-12-11", f, {"BUFFER_API_KEY_2": "k2"})[0].startswith("⚠️ Khoá BUFFER_API_KEY_2 còn 7 ngày")
    assert kenh_them.expiry_warnings("2027-12-11", f, {}) == []  # key not set: no nag
    f.write_text("{bad")
    assert "lỗi" in kenh_them.expiry_warnings("2027-01-01", f, env)[0]
    real = json.loads((ROOT / "docs" / "HAN_KHOA.json").read_text())  # the real file parses and has dates
    assert all(len(v) == 10 for k, v in real.items() if not k.startswith("_"))

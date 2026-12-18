import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import dem_tin  # noqa: E402

SECRET = "Hello I want a quote for 500 parts"


def test_shape_never_leaks_values():
    s = json.dumps(dem_tin.shape({"data": [{"text": SECRET, "from": {"name": "Bob"}, "unread": 3}]}))
    assert SECRET not in s and "Bob" not in s and "3" not in s.replace("[1", "")


def test_probe_prints_shapes_only():
    def zget(url, key=None):
        if "openapi" in url:
            return 200, json.dumps({"paths": {"/v1/inbox/conversations": {"get": {"summary": "List"}}}})
        return 200, json.dumps({"conversations": [{"lastMessage": SECRET}]})
    out = "\n".join(dem_tin.probe({"ZERNIO_API_KEY": "k"}, zget=zget))
    assert "/v1/inbox/conversations" in out and SECRET not in out


def _fake_buffer(count):
    def gcall(query, variables):
        if "organizations" in query:
            return {"account": {"organizations": [{"id": "o1"}]}}
        if "channels(" in query:
            return {"channels": [{"id": "c1", "name": "Giường", "service": "facebook"}]}
        assert variables["i"]["engagementType"] == "comment" and variables["i"]["filters"] == {"status": "unreplied"}
        return {"engagementCountsByChannelIds": {"counts": [{"channelId": "c1", "count": count, "limit": 99}]}}
    return gcall


def _fake_zernio(n):
    def zget(url, key=None):
        if url.endswith("/v1/accounts"):
            return 200, json.dumps({"accounts": [{"_id": "z1", "platform": "facebook"}, {"_id": "z2", "platform": "linkedin"}]})
        assert "unread-count?accountId=z1" in url
        return 200, json.dumps({"data": {"unreadConversations": n, "capped": False}})
    return zget


def test_dem_alerts_only_on_rise_and_keeps_counts_only(tmp_path):
    st = tmp_path / "s.json"
    sent = []
    env = {"BUFFER_API_KEY": "b", "ZERNIO_API_KEY": "z"}
    assert dem_tin.run_dem(env, str(st), sent.append, _fake_buffer(2), _fake_zernio(1))
    assert len(sent) == 1 and "+2 bình luận" in sent[0] and "+1 tin nhắn" in sent[0]
    assert json.loads(st.read_text()) == {"buffer:c1:comment": 2, "zernio:z1:dm": 1}
    assert dem_tin.run_dem(env, str(st), sent.append, _fake_buffer(2), _fake_zernio(0)) == []
    assert len(sent) == 1  # no rise -> no message
    dem_tin.run_dem(env, str(st), sent.append, _fake_buffer(3), _fake_zernio(0))
    assert len(sent) == 2 and "+1 bình luận" in sent[1]


def test_dem_error_sends_nothing_and_keeps_state(tmp_path):
    st = tmp_path / "s.json"
    st.write_text(json.dumps({"buffer:c1:comment": 5}))

    def bad(query, variables):
        raise RuntimeError("Buffer HTTP 500")
    sent = []
    assert dem_tin.run_dem({"BUFFER_API_KEY": "b"}, str(st), sent.append, bad) == []
    assert sent == [] and json.loads(st.read_text()) == {"buffer:c1:comment": 5}


def test_dry_run_sends_and_writes_nothing(tmp_path):
    st = tmp_path / "s.json"
    sent = []
    dem_tin.run_dem({"BUFFER_API_KEY": "b"}, str(st), sent.append, _fake_buffer(4), dry=True)
    assert sent == [] and not st.exists()

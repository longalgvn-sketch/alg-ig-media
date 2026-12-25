import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import so_lieu  # noqa: E402


def test_shape_hides_values():
    s = so_lieu.shape({"views": 123, "text": "secret comment", "items": [{"a": 1.5}]})
    assert s == {"views": "int", "text": "str", "items": [1, {"a": "float"}]}
    assert "secret" not in json.dumps(s) and "123" not in json.dumps(s)


def test_probe_prints_no_values():
    def gcall(q, v):
        if v and v.get("n") == "Query":
            return {"__type": {"fields": [{"name": "aggregatedPostMetrics", "args": [{"name": "input", "type": {"kind": "NON_NULL", "ofType": {"kind": "INPUT_OBJECT", "name": "AggIn"}}}],
                                           "type": {"kind": "OBJECT", "name": "AggOut"}}]}}
        n = (v or {}).get("n")
        return {"__type": {"kind": "OBJECT", "fields": [{"name": "views", "type": {"kind": "SCALAR", "name": "Int"}}] if n else []}}

    def zget(url, key=None):
        return (200, json.dumps({"paths": {"/v1/analytics": {"get": {"summary": "Post analytics"}}}})) if key is None \
            else (200, json.dumps({"views": 999, "caption": "hello buyer"}))

    out = "\n".join(so_lieu.probe({"BUFFER_API_KEY": "k", "ZERNIO_API_KEY": "z"}, gcall=gcall, zget=zget))
    assert "aggregatedPostMetrics" in out and "AggOut" in out and "/v1/analytics" in out
    assert "999" not in out and "hello buyer" not in out


def test_numbers_keep_only_numbers():
    n = so_lieu.numbers({"views": 10, "title": "x", "stats": {"likes": 2, "ok": True},
                         "metrics": [{"name": "reach", "value": 7}, {"name": "label", "value": "t"}]})
    assert n == {"views": 10, "stats.likes": 2, "metrics.reach": 7}


def test_diem_uses_views_else_engagement():
    assert so_lieu.diem({"ig": {"views": 100, "likes": 5}, "threads": {"likes": 3, "comments": 1}}) == 104


def test_targets_from_queue_item():
    item = {"buffer_post_id": "p1", "buffer": {"service": "instagram"},
            "kenh_them": [{"via": "buffer", "channel_id": "c2", "platform": "threads", "key": "BUFFER_API_KEY_2"},
                          {"via": "zernio", "account_id": "z1", "platform": "linkedin"}],
            "kenh_them_sent": {"buffer:c2": "p2"}, "youtube_video_id": "v1"}
    assert so_lieu.targets(item) == [("buffer:instagram", "buffer", "BUFFER_API_KEY", "p1"),
                                     ("buffer:threads", "buffer", "BUFFER_API_KEY_2", "p2"),
                                     ("youtube", "youtube", "YT_REFRESH_TOKEN", "v1")]


def test_run_dem_writes_scores_per_kind(tmp_path):
    import datetime as dt
    (tmp_path / "noi_dung").mkdir()
    (tmp_path / "reels" / "queue").mkdir(parents=True)
    (tmp_path / "noi_dung" / "dfm_en.json").write_text(json.dumps([{"id": "t1", "loai": "dfm_rule"}, {"id": "t2", "loai": "cost"}]))
    (tmp_path / "noi_dung" / "da_dung.json").write_text(json.dumps({"used": [
        {"topic": "t1", "kenh": "ig", "date": "2026-12-21", "id": "i1"}, {"topic": "t2", "kenh": "ig", "date": "2026-12-23", "id": "i2"}]}))
    for iid, d in (("i1", "2026-12-21"), ("i2", "2026-12-23"), ("i3", "2026-12-30")):
        (tmp_path / "reels" / "queue" / f"{iid}.json").write_text(json.dumps(
            {"id": iid, "publish_date": d, "zernio_post_id": f"z{iid}", "zernio": {"platform": "facebook"}}))
    seen = []

    def zget(url, key=None):
        seen.append(url)
        return 200, json.dumps({"analytics": {"views": 40 if "zi1" in url else 90}, "content": "never kept"})

    state, errors = so_lieu.run_dem(tmp_path, {"ZERNIO_API_KEY": "k"}, dt.date(2026, 12, 28), zget=zget)
    assert errors == [] and len(seen) == 2  # i3 is too new (<3 days)
    assert state["diem_loai"] == {"ig": {"dfm_rule": 40.0, "cost": 90.0}}
    assert "never kept" not in (tmp_path / "reels" / "so_lieu.json").read_text()


def test_buffer_post_query_from_schema():
    S = lambda n: {"kind": "SCALAR", "name": n}  # noqa: E731
    O = lambda n: {"kind": "OBJECT", "name": n}  # noqa: E731
    types = {
        "Query": [{"name": "post", "args": [{"name": "input"}], "type": {"kind": "NON_NULL", "ofType": O("Post")}}],
        "Post": [{"name": "id", "args": [], "type": S("ID")}, {"name": "text", "args": [], "type": S("String")},
                 {"name": "metrics", "args": [], "type": {"kind": "LIST", "ofType": O("PostMetric")}}],
        "PostMetric": [{"name": "type", "args": [], "type": S("String")}, {"name": "value", "args": [], "type": S("Float")}],
    }

    def gcall(q, v):
        if v and "n" in v:
            return {"__type": {"fields": types.get(v["n"], [])}}
        return {"__type": {"fields": [{"name": "post", "args": [{"name": "input", "type": {"kind": "NON_NULL", "ofType": {"kind": "INPUT_OBJECT", "name": "PostInput"}}}]}]}}

    q = so_lieu.buffer_post_query("k", gcall)
    assert q == "query($i: PostInput!) { post(input: $i) { metrics { type value } } }"


def test_buffer_metric_list_and_follows_weight():
    n = so_lieu.numbers({"metrics": [{"name": "Views", "type": "views", "value": 50.0, "description": "d"},
                                     {"name": "Follows", "type": "follows", "value": 2.0}]})
    assert n == {"metrics.views": 50.0, "metrics.follows": 2.0}
    assert so_lieu.diem({"buffer:instagram": n}) == 50 + 2 * so_lieu.FOLLOW_W


def test_followers_numbers_only():
    def zget(url, key=None):
        return 200, json.dumps({"accounts": [{"_id": "a1", "platform": "facebook", "currentFollowers": 12, "displayName": "x"}]})
    assert so_lieu.followers({"ZERNIO_API_KEY": "k"}, zget=zget) == {"zernio:facebook:a1": 12}


def test_diem_ignores_watch_time_and_profile_views():
    # real shape of 20261221-ai-sw-vi-fb: 6 views were scored 15682 (total watch time)
    n = {"analytics.views": 6, "analytics.impressions": 6, "analytics.reach": 2, "analytics.replays": 9,
         "analytics.profileViews": 50, "analytics.igReelsAvgWatchTime": 3136, "analytics.igReelsVideoViewTotalTime": 15682,
         "platformAnalytics.0.analytics.views": 6, "platformAnalytics.0.analytics.igReelsVideoViewTotalTime": 15682}
    assert so_lieu.diem({"zernio:facebook": n}) == 6

"""28/12: `so_lieu.py link ITEM` reads each channel's public post link from the schedulers, and only reads."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import so_lieu  # noqa: E402

ITEM = {"buffer": {"service": "instagram"}, "buffer_post_id": "b1", "youtube_video_id": "y1",
        "kenh_them": [{"via": "zernio", "account_id": "z", "platform": "linkedin"},
                      {"via": "buffer", "channel_id": "t", "platform": "threads", "key": "BUFFER_API_KEY_2"}],
        "kenh_them_sent": {"zernio:z": "z1", "buffer:t": "b2"}}


def test_one_line_per_channel_and_failures_are_said():
    def gcall(q, v):
        assert "mutation" not in q
        if v["i"]["id"] == "b2":
            raise RuntimeError("Buffer HTTP 500")
        return {"post": {"status": "sent", "externalLink": "https://www.instagram.com/reel/x/"}}

    def zget(url, key):
        return 200, json.dumps({"post": {"status": "published", "platforms": [{"platformPostUrl": "https://www.linkedin.com/x"}]}})

    assert so_lieu.link_lines(ITEM, {}, gcall, zget) == [
        "buffer:instagram: sent https://www.instagram.com/reel/x/",
        "zernio:linkedin: published https://www.linkedin.com/x",
        "buffer:threads: could not read (Buffer HTTP 500)",
        "youtube: uploaded https://www.youtube.com/shorts/y1"]


def test_missing_link_and_bad_item_id():
    assert so_lieu.link_lines({"buffer_post_id": "b"}, {}, lambda q, v: {"post": {"status": "error", "externalLink": None}}) == [
        "buffer:?: error no link"]
    assert so_lieu.main(["link", "../x"], {}) == 2

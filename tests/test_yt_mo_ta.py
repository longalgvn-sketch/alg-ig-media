"""26/12 #2105: each channel's link has its own tag, so YouTube may carry its own description."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ig_reel  # noqa: E402
import kenh_them  # noqa: E402
import yt_short  # noqa: E402

TAG = {"tiktok": "tt", "linkedin": "li", "facebook": "fb"}


def test_tagged_items_use_the_right_tag_per_channel():
    n = 0
    for _, it in ig_reel.load_queue():
        if "?tu=" not in it["caption"]:
            continue
        n += 1
        assert ig_reel.check_item(it) == [], it["id"]
        assert "?tu=ig" in it["caption"] and "?tu=yt" in it["youtube"]["description"], it["id"]
        for t in it["kenh_them"]:
            if t["platform"] in TAG:
                assert f"?tu={TAG[t['platform']]}\n" in kenh_them.text_for(it, t) + "\n", (it["id"], t["platform"])
    assert n >= 3


def test_youtube_description_overrides_caption_only_when_given():
    it = {"caption": "main", "youtube": {"title": "t"}}
    assert yt_short.metadata(it)["snippet"]["description"] == "main"
    it["youtube"]["description"] = "own"
    assert yt_short.metadata(it)["snippet"]["description"] == "own"

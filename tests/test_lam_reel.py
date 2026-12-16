"""Tests for tools/lam_reel.py. Pure parts always run; the full build runs only where ffmpeg + piper exist."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("lam_reel", ROOT / "tools" / "lam_reel.py")
lr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lr)


def test_load_example_and_total():
    s = lr.load_script(ROOT / "tests" / "vi_du_reel.json")
    assert lr.total_seconds(s) == 10.0
    assert s["clip"].endswith("tests/clip.mp4")


def test_overlapping_scenes_rejected(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"clip": "c.mp4", "out": "o.mp4",
                             "scenes": [{"start": 0, "end": 5}, {"start": 4, "end": 8}]}))
    with pytest.raises(lr.ReelError):
        lr.load_script(p)


def test_parse_old_vo_txt():
    txt = "0–5s:   Have an idea?\n5-11s: We build it.\n20–23s: (silence, end card)\n"
    sc = lr.parse_vo_txt(txt)
    assert [(x["start"], x["end"], x["say"]) for x in sc] == [(0, 5, "Have an idea?"), (5, 11, "We build it."), (20, 23, "")]


def test_place_never_overlaps_never_early():
    assert lr.place(5.0, 2.8, 0.4) == 5.0       # previous line ended early: start at scene
    assert lr.place(11.0, 12.09, 0.4) == pytest.approx(12.49)  # ran long: wait, never speed up
    assert lr.place(0.0, 0.0, 0.4) == 0.0


def test_audio_filter_uses_adelay_and_loudnorm_no_stretch():
    f = lr.audio_filter([0.0, 5.0], 10.0)
    assert "adelay=5000|5000" in f and "loudnorm=I=-16" in f
    assert "atempo" not in f and "rubberband" not in f


def test_video_filter_has_crop_label_and_end_card():
    s = lr.load_script(ROOT / "tests" / "vi_du_reel.json")
    v = lr.video_filter(s, ["/t/a.txt", ""], "/t/l.txt", ["/t/e0.txt", "/t/e1.txt"])
    assert "crop=1080:1920" in v and "concat=n=2" in v
    assert "l.txt" in v  # AI label always drawn
    assert v.count("between(t,") == 1  # empty text scene draws nothing


@pytest.mark.skipif(not shutil.which("ffmpeg") or importlib.util.find_spec("piper") is None,
                    reason="needs ffmpeg + piper-tts")
def test_full_build(tmp_path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=8",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp_path / "clip.mp4")], check=True)
    shutil.copy(ROOT / "tests" / "vi_du_reel.json", tmp_path / "r.json")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "lam_reel.py"), str(tmp_path / "r.json")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    rep = json.loads((tmp_path / "out" / "reel.mp4.report.json").read_text())
    assert rep["ok"] and all(l["fits"] for l in rep["lines"])

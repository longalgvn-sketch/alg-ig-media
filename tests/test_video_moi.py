"""Tests for tools/video_moi.py. Pure parts always run; full build only where ffmpeg + piper exist."""
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("video_moi", ROOT / "tools" / "video_moi.py")
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)

CAP = {"hook": "From flat sheet to part", "body": "Laser cut, then bent.", "share_who": "sources sheet metal",
       "hashtags": ["#sheetmetal", "metalfabrication"]}


def test_new_ids_skips_ledger_and_dupes():
    led = {"used": [{"drive_id": "a"}]}
    assert vm.new_ids(["a", "b", "b", "c"], led) == ["b", "c"]


def test_ledger_add_refuses_duplicate(tmp_path):
    p = tmp_path / "l.json"
    vm.add_to_ledger(p, {"drive_id": "x"})
    with pytest.raises(vm.VideoMoiError):
        vm.add_to_ledger(p, {"drive_id": "x"})
    assert json.loads(p.read_text())["used"] == [{"drive_id": "x"}]


def test_scene_times_even_and_end_exact():
    assert vm.scene_times(3, 16.93) == [(0.0, 5.64), (5.64, 11.29), (11.29, 16.93)]
    with pytest.raises(vm.VideoMoiError):
        vm.scene_times(0, 10)


def test_is_wide():
    assert vm.is_wide(854, 480) and not vm.is_wide(1080, 1920) and not vm.is_wide(720, 1280)


def test_reel_script_caps_body_at_25s_and_labels():
    plan = {"scenes": [{"text": "a", "say": "a"}, {"text": "b", "say": "b"}], "label_extra": "3D render"}
    s = vm.reel_script(plan, "c.mp4", "o.mp4", 41.5)
    assert s["scenes"][-1]["end"] == 25.0 and s["ai_label"] == "AI voiceover · 3D render"
    assert s["end_card"]["lines"][-1] == "alg-sourcing.com"
    with pytest.raises(vm.VideoMoiError):
        vm.reel_script(plan, "c", "o", 2.0)


def test_caption_good_passes_all():
    c = vm.build_caption(CAP)
    assert all(v["ok"] for v in vm.check_caption(c).values())
    assert "#metalfabrication" in c


@pytest.mark.parametrize("bad", ["Only $5 per part", "Lead time 10 days", "ISO 9001 certified shop",
                                 "made by ALUGOS", "best price in Vietnam"])
def test_caption_never_on_post(bad):
    c = vm.build_caption(dict(CAP, body=bad))
    assert not vm.check_caption(c)["never_on_post"]["ok"]


def test_iso_2768_allowed_and_banned_names():
    assert vm.banned_hits("Tolerances per ISO 2768-m") == []
    assert vm.banned_hits("Parts for Acme Corp", ["acme corp"]) == ["banned name"]


def test_too_many_hashtags_fails():
    c = vm.build_caption(dict(CAP, hashtags=[f"#t{i}" for i in range(6)]))
    assert not vm.check_caption(c)["hashtags_max_5"]["ok"]


def test_cli_moi_and_bo_qua(tmp_path, capsys):
    led = tmp_path / "l.json"
    assert vm.main(["--ledger", str(led), "bo-qua", "a", "--kenh", "giuong_sat"]) == 0
    capsys.readouterr()
    assert vm.main(["--ledger", str(led), "moi", "a", "b"]) == 0
    assert json.loads(capsys.readouterr().out) == {"new": ["b"]}


def _has_piper():
    return subprocess.run(["python3", "-c", "import piper"], capture_output=True).returncode == 0


@pytest.mark.skipif(not (shutil.which("ffmpeg") and _has_piper()), reason="needs ffmpeg + piper-tts")
def test_full_run_on_synthetic_wide_clip(tmp_path, capsys):
    clip = tmp_path / "wide.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=854x480:d=14:r=30",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    led = tmp_path / "l.json"
    base = ["--ledger", str(led), "lam", str(clip), "--id", "z", "--slug", "Test Clip", "--date", "20990101",
            "--out-root", str(tmp_path / "out"), "--work", str(tmp_path / "w")]
    assert vm.main(base) == 3
    capsys.readouterr()
    # voice must fill most of the clip, as in real Reels: loudness is measured over the whole file
    plan = {"scenes": [{"text": "Test", "say": "This is a test of the new video command for our Reels."},
                       {"text": "Two", "say": "Second line, also long enough to carry the sound of the clip."}],
            "caption": CAP}
    (tmp_path / "p.json").write_text(json.dumps(plan))
    assert vm.main(base + ["--plan", str(tmp_path / "p.json")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["vertical_pad"] and out["ledger_updated"] and all(out["checks_5"].values())
    assert vm.main(base + ["--plan", str(tmp_path / "p.json")]) == 2  # already in ledger

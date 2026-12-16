#!/usr/bin/env python3
"""lam_reel.py - one command: clip + script -> voiced vertical Reel.

Replaces the hand-typed steps done 4 times on 16/12/2026:
  crop to 1080x1920, per-scene on-screen text, end card, AI-voice label,
  Piper TTS per line placed at its scene start (adelay, NO time-stretch),
  loudnorm to -16 LUFS, then machine checks + a JSON report.

Usage:
  python3 tools/lam_reel.py reel.json            # build + check
  python3 tools/lam_reel.py reel.json --plan     # print the ffmpeg plan, run nothing
  python3 tools/lam_reel.py --from-vo VO.txt clip.mp4 out.mp4 > reel.json   # old "0-5s: line" file -> JSON
Script contract (JSON) - see docs/LAM_REEL.md and tests/vi_du_reel.json.
Free tools only: ffmpeg, piper-tts (pip), voices from huggingface.co/rhasspy/piper-voices.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

W, H, FPS = 1080, 1920, 30
TARGET_LUFS = -16.0
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"  # has Vietnamese glyphs
VOICE_DIR = Path(os.environ.get("PIPER_VOICE_DIR", Path.home() / ".cache" / "piper-voices"))


class ReelError(Exception):
    pass


# ---------- script ----------
def load_script(path: Path) -> dict:
    s = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    for k in ("clip", "out"):
        if k not in s:
            raise ReelError(f"script missing '{k}'")
        p = Path(s[k])
        s[k] = str(p if p.is_absolute() else base / p)
    s.setdefault("voice", "en_US-ryan-high")
    s.setdefault("ai_label", "AI voiceover")
    s.setdefault("end_card", None)
    scenes = s.get("scenes") or []
    if not scenes:
        raise ReelError("script has no scenes")
    last = 0.0
    for i, sc in enumerate(scenes):
        a, b = float(sc["start"]), float(sc["end"])
        if a < last - 1e-6 or b <= a:
            raise ReelError(f"scene {i}: times must be increasing and non-overlapping ({a}-{b})")
        sc["start"], sc["end"] = a, b
        sc.setdefault("text", "")
        sc.setdefault("say", "")
        last = b
    return s


def parse_vo_txt(text: str) -> list[dict]:
    """Turn the old hand format '0-5s: line' / '0–5s: line' into scenes (text = say)."""
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*s\s*:\s*(.*)$", line)
        if not m:
            continue
        say = m.group(3).strip()
        if say.startswith("("):  # "(silence, end card)"
            say = ""
        out.append({"start": float(m.group(1)), "end": float(m.group(2)), "text": say, "say": say})
    return out


def wrap(text: str, width: int = 26) -> str:
    return "\n".join(textwrap.wrap(text, width=width)) if text else ""


def total_seconds(s: dict) -> float:
    end = s["scenes"][-1]["end"]
    ec = s.get("end_card")
    return end + (float(ec["seconds"]) if ec else 0.0)


# ---------- ffmpeg plan (pure, unit-tested) ----------
def _esc(p: str) -> str:
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def video_filter(s: dict, textfiles: list[str], label_file: str, end_files: list[str]) -> str:
    body = s["scenes"][-1]["end"]
    v = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
         f"fps={FPS},setsar=1,trim=0:{body},setpts=PTS-STARTPTS")
    for sc, tf in zip(s["scenes"], textfiles):
        if not tf:
            continue
        v += (f",drawtext=fontfile='{_esc(FONT)}':textfile='{_esc(tf)}':fontsize=64:fontcolor=white:"
              f"line_spacing=12:box=1:boxcolor=black@0.55:boxborderw=24:x=(w-text_w)/2:y=h*0.70:"
              f"enable='between(t,{sc['start']},{sc['end']})'")
    v += "[body]"
    parts = ["[body]"]
    ec = s.get("end_card")
    if ec:
        e = f";color=c={ec.get('color', '0x10233f')}:s={W}x{H}:r={FPS}:d={ec['seconds']}"
        n = len(end_files)
        for i, tf in enumerate(end_files):
            y = f"h/2-{(n - 1) * 70}+{i * 140}-text_h/2"
            e += (f",drawtext=fontfile='{_esc(FONT)}':textfile='{_esc(tf)}':fontsize={84 if i == 0 else 60}:"
                  f"fontcolor=white:x=(w-text_w)/2:y={y}")
        e += ",setsar=1[card]"
        v += e
        parts.append("[card]")
        v += f";{''.join(parts)}concat=n=2:v=1:a=0[cat]"
    else:
        v += ";[body]null[cat]"
    # AI label on every frame (Meta/IG asks to label realistic AI content; our rule: AI voice MUST be labeled)
    v += (f";[cat]drawtext=fontfile='{_esc(FONT)}':textfile='{_esc(label_file)}':fontsize=40:fontcolor=white:"
          f"box=1:boxcolor=black@0.5:boxborderw=12:x=w-text_w-40:y=80[v]")
    return v


def audio_filter(starts: list[float], total: float) -> str:
    """Input i+1 = voice line i. Place each at its scene start; no tempo change."""
    if not starts:
        return f"anullsrc=r=48000:cl=stereo,atrim=0:{total},loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11[a]"
    f = ""
    for i, t in enumerate(starts):
        ms = int(round(t * 1000))
        f += f"[{i + 1}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[d{i}];"
    f += "".join(f"[d{i}]" for i in range(len(starts)))
    f += (f"amix=inputs={len(starts)}:normalize=0:dropout_transition=0,apad,atrim=0:{total},"
          f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11,aresample=48000[a]")
    return f


def place(scene_start: float, prev_end: float, gap: float) -> float:
    """A line starts at its scene start, or right after the previous line (+gap) if that ran long.
    Lines never overlap and are never sped up."""
    return max(scene_start, prev_end + gap if prev_end else 0.0)


# ---------- side effects ----------
def run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise ReelError(f"command failed: {' '.join(cmd[:3])} ...\n{r.stderr[-1500:]}")
    return r.stdout + r.stderr


def duration(path: str) -> float:
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
    return float(out.strip().splitlines()[0])


def voice_model(name: str) -> Path:
    m = VOICE_DIR / f"{name}.onnx"
    if not m.exists():
        VOICE_DIR.mkdir(parents=True, exist_ok=True)
        run([sys.executable, "-m", "piper.download_voices", "--download-dir", str(VOICE_DIR), name])
    if not m.exists():
        raise ReelError(f"voice model not found: {m}")
    return m


def tts(model: Path, text: str, out_wav: Path) -> None:
    r = subprocess.run([sys.executable, "-m", "piper", "-m", str(model), "-f", str(out_wav)],
                       input=text, capture_output=True, text=True)
    if r.returncode or not out_wav.exists():
        raise ReelError(f"piper failed: {r.stderr[-800:]}")


def loudness(path: str) -> float:
    out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"])
    m = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", out)
    return float(m[-1]) if m else float("nan")


def build(s: dict, plan_only: bool = False) -> dict:
    t0 = time.time()
    total = total_seconds(s)
    body = s["scenes"][-1]["end"]
    clip_len = duration(s["clip"]) if not plan_only else None
    if clip_len is not None and clip_len + 0.05 < s["scenes"][-1]["end"]:
        raise ReelError(f"clip is {clip_len:.2f}s, scenes need {s['scenes'][-1]['end']}s")
    report = {"script": s.get("_path"), "out": s["out"], "checks": {}, "lines": []}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        textfiles = []
        for i, sc in enumerate(s["scenes"]):
            if sc["text"]:
                p = td / f"t{i}.txt"
                p.write_text(wrap(sc["text"]), encoding="utf-8")
                textfiles.append(str(p))
            else:
                textfiles.append("")
        label = td / "label.txt"
        label.write_text(s["ai_label"], encoding="utf-8")
        end_files = []
        for i, line in enumerate((s.get("end_card") or {}).get("lines", [])):
            p = td / f"e{i}.txt"
            p.write_text(wrap(line, 24), encoding="utf-8")
            end_files.append(str(p))
        wavs, starts = [], []
        if not plan_only:
            model = voice_model(s["voice"])
            gap = float(s.get("gap", 0.4))
            prev_end = 0.0
            for i, sc in enumerate(s["scenes"]):
                if not sc["say"]:
                    continue
                w = td / f"v{i}.wav"
                tts(model, sc["say"], w)
                d = duration(str(w))
                start = place(sc["start"], prev_end, gap)
                prev_end = start + d
                report["lines"].append({"scene": i, "start": round(start, 2), "end": round(prev_end, 2),
                                        "fits": prev_end <= body + 0.05})
                wavs.append(str(w))
                starts.append(start)
        vf = video_filter(s, textfiles, str(label), end_files)
        af = audio_filter(starts, total)
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", s["clip"]]
        for w in wavs:
            cmd += ["-i", w]
        cmd += ["-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
                "-t", f"{total}", "-movflags", "+faststart", s["out"]]
        if plan_only:
            return {"cmd": cmd}
        too_long = [l for l in report["lines"] if not l["fits"]]
        if too_long:
            raise ReelError(f"voice runs past the last scene (no time-stretch allowed): {too_long}"
                            " -> shorten 'say' or lengthen the scenes")
        Path(s["out"]).parent.mkdir(parents=True, exist_ok=True)
        run(cmd)
    report["checks"] = check(s["out"], total)
    report["seconds_to_build"] = round(time.time() - t0, 1)
    report["ok"] = all(c["ok"] for c in report["checks"].values())
    return report


def check(out: str, total: float) -> dict:
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", out]))
    v = next(x for x in info["streams"] if x["codec_type"] == "video")
    a = [x for x in info["streams"] if x["codec_type"] == "audio"]
    dur = float(info["format"]["duration"])
    lufs = loudness(out)
    return {
        "size_1080x1920": {"ok": (v["width"], v["height"]) == (W, H), "got": f"{v['width']}x{v['height']}"},
        "duration": {"ok": abs(dur - total) <= 0.15, "got": round(dur, 2), "want": total},
        "has_audio": {"ok": bool(a), "got": len(a)},
        "loudness_-16": {"ok": abs(lufs - TARGET_LUFS) <= 1.5, "got": lufs},
        "reel_len_3_90s": {"ok": 3 <= dur <= 90, "got": round(dur, 2)},
    }


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--from-vo"] and len(argv) == 4:  # old VO.txt -> starter JSON on stdout
        vo, clip, out = argv[1:]
        print(json.dumps({"clip": clip, "out": out, "voice": "en_US-ryan-high", "ai_label": "AI voiceover",
                          "scenes": [x for x in parse_vo_txt(Path(vo).read_text(encoding="utf-8")) if x["say"]],
                          "end_card": {"seconds": 3, "lines": ["alg-sourcing.com"]}}, indent=1, ensure_ascii=False))
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script", type=Path)
    ap.add_argument("--plan", action="store_true", help="print ffmpeg command, run nothing")
    a = ap.parse_args(argv)
    try:
        s = load_script(a.script)
        s["_path"] = str(a.script)
        r = build(s, plan_only=a.plan)
    except (ReelError, KeyError, ValueError) as e:
        print(f"LOI: {e}", file=sys.stderr)
        return 2
    if a.plan:
        print(" ".join(repr(c) if " " in c else c for c in r["cmd"]))
        return 0
    Path(s["out"] + ".report.json").write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(r, indent=2, ensure_ascii=False))
    print("DAT" if r["ok"] else "KHONG DAT")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

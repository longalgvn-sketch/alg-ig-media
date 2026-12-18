#!/usr/bin/env python3
"""video_moi.py - one command for "anh dropped a new clip in Drive VIDEO_THO -> draft EN Reel".

Replaces the hand steps of 16/12 and 18/12/2026 (probe clip, 16:9 -> 9:16 pad, write reel.json,
run lam_reel, check, write caption, update the used-clips ledger).

The Drive part stays with Claude's Google Drive connector (no service account, no new secret):
  1. search_files  parentId = '<VIDEO_THO id>'          -> file ids
  2. python3 tools/video_moi.py moi ID ID ...            -> prints the ids NOT in the ledger
  3. download_file_content <id>                          -> connector saves the mp4 to /tmp/...
  4. python3 tools/video_moi.py lam CLIP --id ID --slug SLUG
       first run (no plan): writes stills sheet + plan template, exit 3
       Claude looks at the sheet, fills plan.json (scene text/voice + caption parts)
     Stills show another channel's product (e.g. a steel bed -> giuong_sat, VI)?
       python3 tools/video_moi.py bo-qua ID --kenh giuong_sat   and stop.
  5. python3 tools/video_moi.py lam CLIP --id ID --slug SLUG --plan plan.json
       -> 9:16 clip, reel.json, lam_reel (5 checks), caption checks, ledger, ONE JSON summary.

Raw clips stay in /tmp or the private project folder; never commit them to this public repo.
Exit codes: 0 DAT, 1 KHONG DAT (checks failed), 2 error, 3 plan needed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LEDGER = Path(os.environ.get("VIDEO_MOI_LEDGER", "/mnt/project-files/video_tho/da_dung.json"))
DEFAULT_OUT_ROOT = Path(os.environ.get("VIDEO_MOI_OUT", "/mnt/project-files/video_tho"))
W, H = 1080, 1920
MAX_BODY = 25.0          # seconds of clip used; + end card stays inside 15-30 s
END_CARD_S = 2.5
MAX_HASHTAGS = 5
AI_LINE = "🎙️ Voiceover generated with AI."
CONTACT = "alg-sourcing.com"

# NEVER ON A POST (project rule §CAM_TREN_BAI). Technical standards like ISO 2768 are allowed.
BANNED = [
    (r"[$€£¥₫]|\b(usd|vnd|eur)\b", "price/currency"),
    (r"\bprice[sd]?\b|\bpricing\b|\bcheap(est)?\b|\bcost[s]? (only|from)\b|\bgiá\b", "price"),
    (r"\blead[- ]?times?\b|\b\d+\s*(working\s*)?(days?|weeks?)\b|\bdelivery in\b", "lead time"),
    (r"\biso\s*(9001|14001|45001|13485|3834|50001)\b|\bcertif(ied|icate|ication)s?\b|\bIATF\b", "ALG certificate"),
    (r"alugos", "word ALUGOS"),
]


class VideoMoiError(Exception):
    pass


# ---------- ledger ----------
def load_ledger(path: Path) -> dict:
    if not path.exists():
        return {"used": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("used", [])
    return data


def used_ids(ledger: dict) -> set[str]:
    return {u["drive_id"] for u in ledger["used"]}


def new_ids(ids: list[str], ledger: dict) -> list[str]:
    seen, out = used_ids(ledger), []
    for i in ids:
        if i not in seen and i not in out:
            out.append(i)
    return out


def add_to_ledger(path: Path, entry: dict) -> None:
    data = load_ledger(path)
    if entry["drive_id"] in used_ids(data):
        raise VideoMoiError(f"{entry['drive_id']} already in ledger {path}")
    data["used"].append(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


# ---------- pure helpers (unit-tested) ----------
def slugify(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    if not s:
        raise VideoMoiError("empty slug")
    return s[:40]


def is_wide(w: int, h: int) -> bool:
    """Wider than ~9:16 by a margin -> pad on blurred background instead of a centre crop."""
    return w / h > (9 / 16) * 1.15


def scene_times(n: int, body: float) -> list[tuple[float, float]]:
    if n < 1:
        raise VideoMoiError("plan needs at least one scene")
    step = body / n
    return [(round(i * step, 2), round(body if i == n - 1 else (i + 1) * step, 2)) for i in range(n)]


def banned_hits(text: str, extra_names: list[str] | None = None) -> list[str]:
    hits = [why for rx, why in BANNED if re.search(rx, text, re.I)]
    for name in extra_names or []:
        if name and re.search(re.escape(name), text, re.I):
            hits.append("banned name")
    return hits


def banned_names_from_env() -> list[str]:
    raw = os.environ.get("BANNED_NAMES", "")
    return [x.strip() for x in re.split(r"[,\n;]", raw) if x.strip()]


def build_caption(cap: dict, label_extra: str = "") -> str:
    tags = [t if t.startswith("#") else "#" + t for t in cap.get("hashtags", [])]
    parts = [cap["hook"].strip(), cap["body"].strip(),
             "✅ Metal fabrication & sheet metal sourcing in Vietnam\n✅ Built to your drawing",
             f"Have a design in mind? Send your drawing 👉 {CONTACT}",
             f"🔁 Share this with someone who {cap['share_who'].strip().rstrip('.')}.",
             AI_LINE + (f" Video: {label_extra}." if label_extra else ""),
             " ".join(tags)]
    return "\n\n".join(p for p in parts if p)


def check_caption(text: str, extra_names: list[str] | None = None) -> dict:
    tags = re.findall(r"(?<!\w)#\w+", text)
    hits = banned_hits(text, extra_names)
    return {
        "hashtags_max_5": {"ok": 1 <= len(tags) <= MAX_HASHTAGS, "got": len(tags)},
        "share_cta": {"ok": bool(re.search(r"\bshare\b", text, re.I)), "got": "share" in text.lower()},
        "ai_label": {"ok": AI_LINE in text, "got": AI_LINE in text},
        "contact": {"ok": CONTACT in text, "got": CONTACT in text},
        "never_on_post": {"ok": not hits, "got": hits},
    }


def reel_script(plan: dict, clip: str, out: str, clip_len: float) -> dict:
    body = round(min(float(plan.get("body_seconds", MAX_BODY)), MAX_BODY, clip_len - float(plan.get("clip_start", 0))), 2)
    if body < 3:
        raise VideoMoiError(f"usable clip is {body}s, need >= 3s")
    times = scene_times(len(plan["scenes"]), body)
    label = "AI voiceover" + (f" · {plan['label_extra']}" if plan.get("label_extra") else "")
    return {
        "clip": clip, "out": out, "voice": "en_US-ryan-high", "ai_label": label,
        "scenes": [{"start": a, "end": b, "text": sc.get("text", ""), "say": sc.get("say", "")}
                   for (a, b), sc in zip(times, plan["scenes"])],
        "end_card": {"seconds": END_CARD_S, "lines": [plan.get("end_line", "Send your drawing"), CONTACT]},
    }


PLAN_TEMPLATE = {
    "_help": "Look at stills.jpg, then fill this. 3-5 scenes; each 'say' <= ~12 words (must fit its scene). "
             "No prices, lead times, ALG certificates, customer or workshop names (KATO ok).",
    "label_extra": "",
    "clip_start": 0,
    "scenes": [{"text": "On-screen line 1", "say": "Voice line 1."},
               {"text": "On-screen line 2", "say": "Voice line 2."},
               {"text": "On-screen line 3", "say": "Voice line 3."}],
    "end_line": "Send your drawing",
    "caption": {"hook": "Hook line with one emoji", "body": "2 short sentences on what the clip shows.",
                "share_who": "sources sheet metal parts", "hashtags": ["#sheetmetal", "#metalfabrication",
                                                                       "#vietnammanufacturing"]},
}


# ---------- side effects ----------
def run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise VideoMoiError(f"command failed: {' '.join(cmd[:4])} ...\n{r.stderr[-1200:]}")
    return r.stdout


def probe(path: str) -> dict:
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if not v:
        raise VideoMoiError(f"{path}: no video stream")
    return {"w": int(v["width"]), "h": int(v["height"]), "seconds": round(float(info["format"]["duration"]), 2),
            "audio": any(s["codec_type"] == "audio" for s in info["streams"])}


def stills_sheet(clip: str, seconds: float, out: Path) -> None:
    # 4 stills in one small image: cheap to look at (one image read instead of four)
    ts = [seconds * f for f in (0.1, 0.35, 0.6, 0.85)]
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for t in ts:
        cmd += ["-ss", f"{t:.2f}", "-i", clip]
    cmd += ["-filter_complex", "".join(f"[{i}:v]scale=360:-2,setsar=1[s{i}];" for i in range(4))
            + "".join(f"[s{i}]" for i in range(4)) + "hstack=inputs=4", "-frames:v", "1", str(out)]
    run(cmd)


def make_vertical(clip: str, start: float, seconds: float, out: Path) -> None:
    """16:9 -> 1080x1920: blurred copy as background (blur at quarter size), sharp video 1080 wide at y=620."""
    fc = ("[0:v]split[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=10:2,"
          f"scale={W}:{H}[bg];[b]scale={W}:-2[fg];[bg][fg]overlay=0:620,setsar=1[v]")
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), "-t", str(seconds), "-i", clip,
         "-filter_complex", fc, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p", str(out)])


def load_lam_reel():
    spec = importlib.util.spec_from_file_location("lam_reel", ROOT / "tools" / "lam_reel.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cmd_lam(a) -> tuple[int, dict]:
    t0 = time.time()
    slug = slugify(a.slug)
    date = a.date or dt.date.today().strftime("%Y%m%d")
    name = f"{date}-{slug}"
    ledger = load_ledger(a.ledger)
    if a.id in used_ids(ledger) and not a.no_ledger:
        raise VideoMoiError(f"{a.id} is already in the ledger (used before)")
    clip = str(Path(a.clip).resolve())
    info = probe(clip)
    work = Path(a.work or f"/tmp/video_moi/{name}")
    work.mkdir(parents=True, exist_ok=True)
    out_dir = a.out_root / f"nhap_{date}_{slug.replace('-', '_')}"
    if not a.plan:
        stills_sheet(clip, info["seconds"], work / "stills.jpg")
        (work / "plan.json").write_text(json.dumps(PLAN_TEMPLATE, indent=1, ensure_ascii=False), encoding="utf-8")
        return 3, {"ok": False, "need": "plan", "stills": str(work / "stills.jpg"),
                   "plan_template": str(work / "plan.json"), "clip": info}
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    names = banned_names_from_env()
    screen = " ".join(f"{s.get('text', '')} {s.get('say', '')}" for s in plan["scenes"]) + " " + plan.get("end_line", "")
    screen_hits = banned_hits(screen, names)
    if screen_hits:
        raise VideoMoiError(f"on-screen/voice text breaks NEVER-ON-A-POST: {screen_hits}")
    start = float(plan.get("clip_start", 0))
    script = reel_script(plan, "", "", info["seconds"])
    body = script["scenes"][-1]["end"]
    src = clip
    if is_wide(info["w"], info["h"]):
        src = str(work / "vertical.mp4")
        make_vertical(clip, start, body + 0.5, Path(src))
    elif start:
        src = str(work / "trimmed.mp4")
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), "-t", str(body + 0.5), "-i", clip,
             "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", src])
    out_dir.mkdir(parents=True, exist_ok=True)
    script["clip"] = src
    script["out"] = str(out_dir / f"{name}.mp4")
    rj = out_dir / "reel.json"
    rj.write_text(json.dumps(script, indent=1, ensure_ascii=False), encoding="utf-8")
    lr = load_lam_reel()
    s = dict(script, _path=str(rj), scenes=[dict(x) for x in script["scenes"]])
    try:
        rep = lr.build(s)
    except lr.ReelError as e:
        raise VideoMoiError(f"lam_reel: {e}") from e
    Path(script["out"] + ".report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    caption = build_caption(plan["caption"], plan.get("label_extra", ""))
    (out_dir / "CAPTION_EN.txt").write_text(caption, encoding="utf-8")
    cap_checks = check_caption(caption, names)
    stills_sheet(script["out"], lr.total_seconds(s), work / "reel_stills.jpg")
    ok = rep["ok"] and all(c["ok"] for c in cap_checks.values())
    ledger_done = False
    if ok and not a.no_ledger:
        add_to_ledger(a.ledger, {"drive_id": a.id, "date": dt.date.today().isoformat(), "reel": name,
                                 "status": "draft_ready_for_anh", "note": "made by video_moi; anh posts by hand"})
        ledger_done = True
    return (0 if ok else 1), {
        "ok": ok, "reel": name, "mp4": script["out"], "caption": str(out_dir / "CAPTION_EN.txt"),
        "reel_stills": str(work / "reel_stills.jpg"), "clip": info, "vertical_pad": src != clip and is_wide(info["w"], info["h"]),
        "checks_5": {k: v["ok"] for k, v in rep["checks"].items()},
        "caption_checks": {k: v["ok"] if v["ok"] else v["got"] for k, v in cap_checks.items()},
        "voice_lines": rep["lines"], "ledger_updated": ledger_done, "seconds": round(time.time() - t0, 1),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("moi", help="print Drive ids not yet in the ledger")
    m.add_argument("ids", nargs="+")
    b = sub.add_parser("bo-qua", help="mark a clip used/skipped without a Reel (e.g. it belongs to another channel)")
    b.add_argument("id")
    b.add_argument("--kenh", required=True, help="channel or reason, e.g. giuong_sat")
    b.add_argument("--note", default="")
    lm = sub.add_parser("lam", help="clip -> draft Reel + caption + ledger")
    lm.add_argument("clip")
    lm.add_argument("--id", required=True, help="Drive file id of the clip")
    lm.add_argument("--slug", required=True)
    lm.add_argument("--plan")
    lm.add_argument("--date", help="yyyymmdd in the output name (default today)")
    lm.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)
    lm.add_argument("--work")
    lm.add_argument("--no-ledger", action="store_true", help="test runs: do not read/write the ledger")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "moi":
            print(json.dumps({"new": new_ids(a.ids, load_ledger(a.ledger))}))
            return 0
        if a.cmd == "bo-qua":
            add_to_ledger(a.ledger, {"drive_id": a.id, "date": dt.date.today().isoformat(), "reel": None,
                                     "status": f"skipped:{a.kenh}", "note": a.note})
            print(json.dumps({"ok": True, "skipped": a.id}))
            return 0
        code, out = cmd_lam(a)
    except (VideoMoiError, KeyError, ValueError, OSError) as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 2
    print(json.dumps(out, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())

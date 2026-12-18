#!/usr/bin/env python3
"""xu_huong.py - gate for the Friday trend-research run (anh 18/12 «ok làm cả 2», procedure docs/XU_HUONG.md).

The Friday Claude run adds new topics to noi_dung/<bank>.json from this week's trends. This tool is the machine
check it must pass before its PR can merge:
  python3 tools/xu_huong.py kiem      # every bank topic valid; trend topics carry a public source + trend note
  python3 tools/xu_huong.py con       # unused topics left per bank (how many weeks of posts are in stock)
One JSON summary on stdout. Exit 0 ok / 1 a check failed.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tu_lam  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LOAI = re.compile(r"^[a-z_]{2,20}$")
TEXT_MAX = 26          # scene text: GitHub ffmpeg wraps longer lines into a box (tu-lam note 18/12)
SAY_MAX_WORDS = 22
NEW_DRAW = ("big", "list")  # trend topics use the generic slides only: no new drawing code per topic


def bank_of() -> dict[str, str]:
    return {c["bank"]: k for k, c in tu_lam.CHANNELS.items()}


def check_topic(t: dict, kenh: str) -> list[str]:
    bad = []
    tid = t.get("id", "?")
    if not LOAI.match(str(t.get("loai", ""))):
        bad.append(f"{tid}: loai missing or not a-z_")
    slides = t.get("slides") or []
    if not 3 <= len(slides) <= 6:
        bad.append(f"{tid}: {len(slides)} slides (need 3-6)")
    for i, s in enumerate(slides):
        if "xu_huong" in t and s.get("draw") not in NEW_DRAW:
            bad.append(f"{tid} slide {i}: draw {s.get('draw')} (trend topics: big|list only)")
        if len(s.get("text", "")) > TEXT_MAX:
            bad.append(f"{tid} slide {i}: text > {TEXT_MAX} chars")
        if not s.get("say") or len(s["say"].split()) > SAY_MAX_WORDS:
            bad.append(f"{tid} slide {i}: say empty or > {SAY_MAX_WORDS} words")
        if s.get("draw") == "list" and not 1 <= len(s.get("items") or []) <= 4:
            bad.append(f"{tid} slide {i}: list needs 1-4 items")
    if "xu_huong" in t:
        x = t["xu_huong"]
        if not str(t.get("source", "")).startswith("https://"):
            bad.append(f"{tid}: trend topic needs source = https:// page the facts come from")
        try:
            dt.date.fromisoformat(str(x.get("ngay")))
        except ValueError:
            bad.append(f"{tid}: xu_huong.ngay not YYYY-MM-DD")
        if not 10 <= len(str(x.get("tin_hieu", ""))) <= 200:
            bad.append(f"{tid}: xu_huong.tin_hieu (the trend signal, 10-200 chars) missing")
    try:
        _, checks = tu_lam.caption_for(t, kenh)
        bad += [f"{tid}: caption {k} = {v['got']}" for k, v in checks.items() if not v["ok"]]
    except (KeyError, TypeError) as e:
        bad.append(f"{tid}: caption fields missing ({e})")
    return bad


def kiem(root: Path = ROOT) -> dict:
    bad, ids, n = [], set(), 0
    for bank, kenh in bank_of().items():
        for t in json.loads((root / "noi_dung" / bank).read_text(encoding="utf-8")):
            n += 1
            if t.get("id") in ids:
                bad.append(f"{t.get('id')}: duplicate id")
            ids.add(t.get("id"))
            bad += check_topic(t, kenh)
    return {"ok": not bad, "topics": n, "bad": bad}


def con(root: Path = ROOT) -> dict:
    used = {u["topic"] for u in json.loads((root / "noi_dung" / "da_dung.json").read_text(encoding="utf-8"))["used"]}
    out = {}
    for bank, kenh in bank_of().items():
        left = sum(1 for t in json.loads((root / "noi_dung" / bank).read_text(encoding="utf-8")) if t["id"] not in used)
        per = tu_lam.CHANNELS[kenh].get("per_week", tu_lam.POSTS_PER_WEEK)
        out[kenh] = {"left": left, "per_week": per, "weeks": round(left / per, 1)}
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    mode = argv[0] if argv else "kiem"
    if mode == "con":
        print(json.dumps(con(), ensure_ascii=False))
        return 0
    r = kiem()
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

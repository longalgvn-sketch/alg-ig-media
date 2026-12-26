#!/usr/bin/env python3
"""tu_lam.py - keep each channel at 3 posts/week when anh sends no new clips (anh 18/12 «ok làm 1 + 2»).

For the coming week (Mon..Sun, VN dates) it counts queue items per channel; for every missing slot it takes the
next unused topic from noi_dung/<bank>.json, draws diagram slides (Pillow, no paid service, 0 Comfy credits),
turns them into a voiced Reel with lam_reel (AI voice + on-screen AI label), checks the caption, and writes
reels/<id>.mp4 + reels/queue/<id>.json (approved, Buffer block). The normal ig-reel gate still applies:
7h Telegram preview, anh writes HUY to cancel, silence = posted at 9h.

Usage:
  python3 tools/tu_lam.py lap [--tuan YYYY-MM-DD] [--dry]   # fill next week (or the week of that Monday)
  python3 tools/tu_lam.py ve TOPIC_ID --kenh ig|giuong_sat --out DIR   # one draft, no queue (preview)
One JSON summary on stdout. Exit 0 ok / 1 a check failed / 2 bad input.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "reels" / "queue"
BANKS = ROOT / "noi_dung"
LEDGER = BANKS / "da_dung.json"
RAW = "https://raw.githubusercontent.com/longalgvn-sketch/alg-ig-media/main/reels/"
W, H = 1080, 1920
POSTS_PER_WEEK = 3
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BG, INK, ACC, OK, BAD, DIM = (14, 42, 71), (255, 255, 255), (245, 158, 11), (34, 197, 94), (239, 68, 68), (90, 120, 150)

# One channel per weekday: ig_reel.py posts ONE due item per day, so channels never share a day
# (3 + 3 + 1 = 7 days; more posts/week for «Trợ lý AI» needs ig_reel to post several items a day).
CHANNELS = {
    "ig": {"bank": "dfm_en.json", "voice": "en_US-ryan-high", "days": (0, 2, 4), "lang": "en",
           "label": "AI voiceover · diagram", "end": ["Send your drawing", "alg-sourcing.com"],
           "buffer": {"channel_id": "6b24a1c9b77058c04007b1ae", "service": "instagram"}, "instagram": False,
           # anh 18/12: same ALG EN video also to TikTok @algsourcing (Buffer), anh's personal LinkedIn (Zernio), Threads
           "kenh_them": [{"via": "buffer", "channel_id": "6b24ba7eb77058c04008e873", "platform": "tiktok"},
                         {"via": "zernio", "account_id": "6b24ba3db86b6f37c8cd4513", "platform": "linkedin"},
                         # Threads @algsourcing lives in the 2nd Buffer account (anh 18/12)
                         {"via": "buffer", "channel_id": "6b24bc8bb77058c04008f578", "platform": "threads",
                          "key": "BUFFER_API_KEY_2"},
                         # FB Page «ALG Sourcing Vietnam» (EN), 2nd Buffer account (anh 18/12)
                         {"via": "buffer", "channel_id": "6b24c8d6b77058c0400a0d1a", "platform": "facebook",
                          "key": "BUFFER_API_KEY_2"}]},
    "giuong_sat": {"bank": "giuong_sat_vi.json", "voice": "vi_VN-vais1000-medium", "days": (1, 3, 5), "lang": "vi",
                   "label": "Giọng đọc AI · hình minh hoạ", "end": ["Cần giường sắt?", "Nhắn tin cho Page"],
                   "buffer": {"channel_id": "6b24a23eb77058c04007c77f", "service": "facebook"},
                   "cta": "📩 Cần giường sắt cho khách sạn? Nhắn tin cho Page.",
                   # anh 22/12: ONE product, a hotel steel bed. No bunk beds / other bed types, ever.
                   "never": r"giường\s*tầng|giuongtang|bunk|trẻ em|tre em|cho bé"},
    # anh 18/12: Page «Trợ lý AI» (AI setup service, VN) via Zernio. Never the Claude name/logo (Anthropic trademark).
    "tro_ly_ai": {"bank": "tro_ly_ai_vi.json", "voice": "vi_VN-vais1000-medium", "days": (6,), "per_week": 1,
                  "lang": "vi", "label": "Giọng đọc AI · hình minh hoạ", "end": ["Cài AI cho xưởng?", "Nhắn tin cho Page"],
                  "zernio": {"account_id": "6b24b2e8b3fab7293d031e2c", "platform": "facebook"}, "instagram": False,
                  "cta": "📩 Cần cài hệ thống AI cho xưởng? Nhắn tin cho Page."},
}
AI_LINE_VI = "🎙️ Giọng đọc tạo bằng AI. Hình: minh hoạ."
BANNED_VI = [(r"\bgiá\b|\bđồng\b|\bk\b|\btriệu\b|\bnghìn\b", "giá"), (r"\b\d+\s*ngày\b|giao trong", "thời gian giao"),
             (r"alugos", "ALUGOS")]


class TuLamError(Exception):
    pass


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "tools"))
    spec.loader.exec_module(m)
    return m


# ---------- planning (pure) ----------
def week_of(monday: dt.date) -> list[dt.date]:
    if monday.weekday() != 0:
        raise TuLamError(f"{monday} is not a Monday")
    return [monday + dt.timedelta(days=i) for i in range(7)]


def next_monday(today: dt.date) -> dt.date:
    return today + dt.timedelta(days=7 - today.weekday())


def channel_of(item: dict) -> str | None:
    b, z = item.get("buffer") or {}, item.get("zernio") or {}
    for name, c in CHANNELS.items():
        if b and b.get("channel_id") == (c.get("buffer") or {}).get("channel_id"):
            return name
        if z and z.get("account_id") == (c.get("zernio") or {}).get("account_id"):
            return name
    if item.get("instagram", True) is not False:
        return "ig"
    return None


def live(item: dict) -> bool:
    return item.get("status") not in ("vetoed", "rejected") and item.get("buffer_status") != "vetoed"


def plan_week(queue: list[dict], monday: dt.date) -> list[tuple[str, dt.date]]:
    """Slots (channel, date) to fill so each channel has POSTS_PER_WEEK live items this week, one item per day."""
    days = week_of(monday)
    taken = {i["publish_date"] for i in queue if live(i)}
    out = []
    for name, c in CHANNELS.items():
        have = sum(1 for i in queue if live(i) and channel_of(i) == name and i["publish_date"] in {d.isoformat() for d in days})
        free = [d for d in days if d.weekday() in c["days"] and d.isoformat() not in taken]
        for d in free[:max(0, c.get("per_week", POSTS_PER_WEEK) - have)]:
            out.append((name, d))
            taken.add(d.isoformat())
    return sorted(out, key=lambda x: x[1])


# anh 23/12 «video e làm chỉ thấy giọng nói và chữ»: voice + text diagram fillers are paused on every channel.
# Only studio/inbox videos are queued until the new moving-visual style is approved; set True to re-enable.
DIAGRAM_FILLER = False

# anh 23/12 «video không đúng quy trình, cào lại dữ liệu»: technical tips must rest on a crawled, opened public source
# (https URL in "source"), not on our own unapproved skill rules. Topics without one are skipped (filler slot stays empty).
NEED_URL_SOURCE = {"ig"}


def sourced(bank: list[dict], kenh: str) -> list[dict]:
    if kenh not in NEED_URL_SOURCE:
        return bank
    return [t for t in bank if "https://" in str(t.get("source", "")) and not t.get("hold")]


def next_topic(bank: list[dict], used: set[str], diem: dict | None = None) -> dict:
    """Next unused topic. With diem (reels/so_lieu.json diem_loai[kenh], anh 18/12 «ok làm cả 2») the topic whose
    «loai» scored best goes first; a loai with no numbers yet gets the average, so new kinds still get tried."""
    free = [t for t in bank if t["id"] not in used]
    if not free:
        raise TuLamError("topic bank used up - add topics to noi_dung/ (no repeats)")
    if diem:
        avg = sum(diem.values()) / len(diem)
        free.sort(key=lambda t: -diem.get(t.get("loai", "khac"), avg))  # stable: bank order breaks ties
    return free[0]


def load_diem(kenh: str, path: Path = ROOT / "reels" / "so_lieu.json") -> dict:
    if not path.exists():
        return {}
    return (json.loads(path.read_text(encoding="utf-8")).get("diem_loai") or {}).get(kenh) or {}


# ---------- captions ----------
def caption_en(t: dict, vm) -> tuple[str, dict]:
    cap = vm.build_caption(t["caption"], "diagram")
    return cap, vm.check_caption(cap, vm.banned_names_from_env())


def caption_vi(t: dict, cta: str = CHANNELS["giuong_sat"]["cta"]) -> tuple[str, dict]:
    c = t["caption"]
    tags = [x if x.startswith("#") else "#" + x for x in c["hashtags"]]
    cap = "\n\n".join([c["hook"].strip(), c["body"].strip(),
                       cta,
                       f"🔁 Chia sẻ cho {c['share_who'].strip().rstrip('.')}.", AI_LINE_VI, " ".join(tags)])
    return cap, check_vi(cap)


def wrong_product(t: dict, kenh: str) -> list[str]:
    rx = CHANNELS[kenh].get("never")
    if not rx:
        return []
    return sorted(set(m.group(0) for m in re.finditer(rx, json.dumps(t, ensure_ascii=False), re.I)))


def check_vi(cap: str, need_ai: bool = True) -> dict:
    n = len(re.findall(r"(?<!\w)#\w+", cap))
    hits = [why for rx, why in BANNED_VI if re.search(rx, cap, re.I)]
    return {"hashtags_max_5": {"ok": 1 <= n <= 5, "got": n},
            "share_cta": {"ok": "Chia sẻ" in cap, "got": "Chia sẻ" in cap},
            "ai_label": {"ok": (not need_ai) or "AI" in cap, "got": "AI" in cap},
            "contact": {"ok": "Nhắn tin cho Page" in cap, "got": "Nhắn tin cho Page" in cap},
            "never_on_post": {"ok": not hits, "got": hits}}


# ---------- studio inbox (QS_PHIM, anh 18/12 «xưởng phim nếu cần thì tận dụng») ----------
INBOX = ROOT / "reels" / "inbox"


def parse_inbox(text: str) -> dict:
    """reels/inbox/<id>.md header lines `kenh: ig|giuong_sat|tro_ly_ai`, `ai: true|false`, then `## Caption` section."""
    head = dict(re.findall(r"(?m)^(kenh|ai):\s*(\S+)\s*$", text.split("## Caption")[0]))
    cap = text.split("## Caption", 1)[1].split("\n## ", 1)[0].strip() if "## Caption" in text else ""
    return {"kenh": head.get("kenh"), "ai": head.get("ai", "true").lower() != "false", "caption": cap}


def check_inbox(info: dict, mp4: Path) -> dict:
    """Caption rules + video spec (9:16 1080x1920, 3-60 s, audio). Pure except ffprobe."""
    if info["kenh"] not in CHANNELS:
        return {"kenh": {"ok": False, "got": info["kenh"]}}
    if not info["caption"]:
        return {"caption": {"ok": False, "got": "missing ## Caption"}}
    if CHANNELS[info["kenh"]]["lang"] == "en":
        vm = _load("video_moi")
        ch = vm.check_caption(info["caption"], vm.banned_names_from_env())
        if not info["ai"]:
            ch["ai_label"]["ok"] = True
    else:
        ch = check_vi(info["caption"], info["ai"])
    if not mp4.exists():
        ch["video"] = {"ok": False, "got": "mp4 missing"}
        return ch
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)],
                                   capture_output=True, text=True, check=True).stdout)
    v = next((x for x in pr["streams"] if x["codec_type"] == "video"), {})
    dur = float(pr["format"]["duration"])
    ch["size_1080x1920"] = {"ok": (v.get("width"), v.get("height")) == (W, H), "got": f"{v.get('width')}x{v.get('height')}"}
    ch["len_3_60s"] = {"ok": 3 <= dur <= 60, "got": round(dur, 1)}
    ch["has_audio"] = {"ok": any(x["codec_type"] == "audio" for x in pr["streams"]), "got": True}
    return ch


def inbox_for(kenh: str, used: set[str], queued: set[str]) -> list[tuple[str, dict]]:
    out = []
    for p in sorted(INBOX.glob("*.md")):
        iid = p.stem
        if f"inbox:{iid}" in used or iid in queued:
            continue
        info = parse_inbox(p.read_text(encoding="utf-8"))
        if info["kenh"] == kenh:
            out.append((iid, info))
    return out


# ---------- drawing ----------
def font(size, bold=True):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)


def _wrap(d, text, f, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        nxt = (cur + " " + w).strip()
        if d.textlength(nxt, font=f) <= width:
            cur = nxt
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def _center(d, y, text, f, fill=INK, width=900):
    for ln in _wrap(d, text, f, width):
        d.text(((W - d.textlength(ln, font=f)) / 2, y), ln, font=f, fill=fill)
        y += f.size + 18
    return y


def _arrow(d, a, b, fill=ACC, w=6):
    d.line([a, b], fill=fill, width=w)
    for p, q in ((a, b), (b, a)):
        dx, dy = q[0] - p[0], q[1] - p[1]
        n = max((dx * dx + dy * dy) ** 0.5, 1)
        ux, uy = dx / n, dy / n
        d.polygon([q, (q[0] - 26 * ux + 13 * uy, q[1] - 26 * uy - 13 * ux), (q[0] - 26 * ux - 13 * uy, q[1] - 26 * uy + 13 * ux)], fill=fill)


def _mark(d, x, y, good):
    if good:
        d.line([(x - 30, y), (x - 8, y + 24), (x + 34, y - 28)], fill=OK, width=12)
    else:
        d.line([(x - 28, y - 28), (x + 28, y + 28)], fill=BAD, width=12)
        d.line([(x - 28, y + 28), (x + 28, y - 28)], fill=BAD, width=12)


def draw(slide: dict) -> Image.Image:
    """One 1080x1920 slide. Content stays in y 180..1250 (lam_reel puts scene text at 0.70*H, AI label top right)."""
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for x in range(0, W, 60):
        d.line([(x, 0), (x, H)], fill=(20, 52, 84), width=1)
    for y in range(0, H, 60):
        d.line([(0, y), (W, y)], fill=(20, 52, 84), width=1)
    kind, title = slide["draw"], slide.get("title", "")
    if title:
        _center(d, 190, title, font(64), ACC)
    L = slide.get("labels", {})
    if kind == "big":
        _center(d, 520, slide["big"], font(96), INK, 940)
    elif kind == "list":
        y = 420
        for it in slide["items"]:
            _mark(d, 130, y + 30, True)
            for ln in _wrap(d, it, font(52, False), 800):
                d.text((200, y), ln, font=font(52, False), fill=INK)
                y += 70
            y += 40
    elif kind == "bend":  # L cross-section: quarter arc, inside radius R, thickness t
        cx, cy, r, t = 420, 900, 110, 60
        d.rectangle([cx - r - t, 420, cx - r, cy], fill=INK)
        d.rectangle([cx, cy + r, 920, cy + r + t], fill=INK)
        d.arc([cx - r - t, cy - r - t, cx + r + t, cy + r + t], 90, 180, fill=INK, width=t)
        _arrow(d, (cx - r - t - 10, 560), (cx - r + 10, 560))
        d.text((cx - r - t - 110, 450), L.get("t", "t"), font=font(56), fill=ACC)
        _arrow(d, (cx, cy), (cx - int(r * 0.7), cy + int(r * 0.7)))
        d.text((cx + 30, cy - 90), L.get("r", "R = t"), font=font(56), fill=ACC)
    elif kind == "hole_bend":  # flat flange seen from above: bend line + hole, distance >= 2t + R
        d.rectangle([150, 420, 930, 1150], outline=INK, width=8)
        d.line([(150, 560), (930, 560)], fill=DIM, width=6)
        d.text((160, 480), L.get("bend", "bend line"), font=font(40, False), fill=DIM)
        hy = 560 + slide.get("gap_px", 300)
        d.ellipse([480, hy - 70, 620, hy + 70], outline=INK, width=8)
        _arrow(d, (720, 560), (720, hy - 70))
        d.text((750, (560 + hy - 70) / 2 - 30), L.get("gap", "≥ 2t + R"), font=font(56), fill=ACC)
        if "good" in slide:
            _mark(d, 860, 1080, slide["good"])
    elif kind == "hole_edge":
        d.rectangle([150, 420, 930, 1150], outline=INK, width=8)
        d.ellipse([200 + slide.get("gap_px", 160), 700, 340 + slide.get("gap_px", 160), 840], outline=INK, width=8)
        _arrow(d, (150, 900), (200 + slide.get("gap_px", 160), 900))
        d.text((170, 930), L.get("gap", "≥ 1.5t"), font=font(56), fill=ACC)
        if "good" in slide:
            _mark(d, 860, 1080, slide["good"])
    elif kind == "corner":  # sharp vs rounded laser-cut corner
        d.polygon([(150, 450), (480, 450), (480, 1050), (150, 1050)], outline=INK, width=8)
        _mark(d, 315, 1150, False)
        d.rounded_rectangle([600, 450, 930, 1050], radius=60, outline=INK, width=8)
        d.text((800, 380), L.get("r", "R3"), font=font(56), fill=ACC)
        _mark(d, 765, 1150, True)
    elif kind == "relief":  # flange end with a small relief cut at the bend
        d.rectangle([200, 500, 880, 1100], outline=INK, width=8)
        d.line([(200, 700), (880, 700)], fill=DIM, width=6)
        d.rectangle([820, 660, 880, 740], fill=ACC)
        d.text((560, 760), L.get("relief", "relief cut"), font=font(48), fill=ACC)
    elif kind == "press":  # press brake side view: punch above, sheet on a V-die, hole inside the die opening
        y = 760
        d.polygon([(540, y - 20), (470, 430), (610, 430)], fill=DIM)  # punch
        d.text((640, 440), L.get("punch", "punch"), font=font(44, False), fill=DIM)
        d.polygon([(250, y + 30), (830, y + 30), (830, 1100), (250, 1100)], fill=(60, 90, 120))
        d.polygon([(420, y + 30), (660, y + 30), (540, y + 170)], fill=BG)  # V opening
        d.rectangle([120, y - 10, 960, y + 20], fill=INK)  # sheet
        hx = slide.get("hole_x", 470)
        d.rectangle([hx - 22, y - 12, hx + 22, y + 22], fill=BAD if slide.get("bad", True) else OK)
        _arrow(d, (420, y + 230), (660, y + 230))
        d.text((430, y + 250), L.get("v", "die opening"), font=font(44), fill=ACC)
        d.text((hx - 60, y - 90), L.get("hole", "hole"), font=font(44), fill=BAD if slide.get("bad", True) else OK)
    elif kind == "teardrop":  # round hole before bending vs stretched hole after
        d.ellipse([200, 600, 400, 800], outline=INK, width=10)
        d.text((215, 840), L.get("a", "before"), font=font(48), fill=OK)
        d.ellipse([640, 560, 820, 860], outline=BAD, width=10)
        d.text((660, 900), L.get("b", "after"), font=font(48), fill=BAD)
    elif kind == "bed":  # side view of a steel bed frame, joints circled
        d.rectangle([140, 760, 940, 800], fill=INK)
        for x in (150, 900):
            d.rectangle([x, 600, x + 30, 1100], fill=INK)
        d.rectangle([140, 600, 180, 640], fill=INK)
        for x, y in ((165, 780), (915, 780)):
            d.ellipse([x - 55, y - 55, x + 55, y + 55], outline=ACC, width=8)
        if slide.get("floor"):
            d.line([(80, 1100), (1000, 1100)], fill=DIM, width=6)
    else:
        raise TuLamError(f"unknown draw kind {kind}")
    return im


# ---------- build ----------
def make_reel(t: dict, kenh: str, out_dir: Path, lam=None) -> dict:
    c = CHANNELS[kenh]
    lam = lam or _load("lam_reel")
    out_dir.mkdir(parents=True, exist_ok=True)
    sec = float(t.get("seconds_per_slide", 5))
    with tempfile.TemporaryDirectory() as td:
        lst = Path(td) / "list.txt"
        lines = []
        for i, s in enumerate(t["slides"]):
            p = Path(td) / f"s{i}.png"
            draw(s).save(p)
            lines += [f"file '{p}'", f"duration {sec}"]
        lines.append(f"file '{Path(td) / f's{len(t['slides']) - 1}.png'}'")
        lst.write_text("\n".join(lines))
        clip = Path(td) / "clip.mp4"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "20", str(clip)], check=True)
        n = len(t["slides"])
        script = {"clip": str(clip), "out": str(out_dir / f"{t['id']}.mp4"), "voice": c["voice"], "ai_label": c["label"],
                  "scenes": [{"start": round(i * sec, 2), "end": round((i + 1) * sec, 2), "text": s.get("text", ""),
                              "say": s.get("say", "")} for i, s in enumerate(t["slides"])],
                  "end_card": {"seconds": 2.5, "lines": c["end"]}}
        if n * sec < 3:
            raise TuLamError("too short")
        rep = lam.build(script)
    return rep


def caption_for(t, kenh):
    if CHANNELS[kenh]["lang"] == "en":
        return caption_en(t, _load("video_moi"))
    return caption_vi(t, CHANNELS[kenh]["cta"])


def queue_item(item_id: str, kenh: str, day: dt.date, caption: str) -> dict:
    c = CHANNELS[kenh]
    it = {"id": item_id, "video_url": RAW + f"{item_id}.mp4", "caption": caption, "publish_date": day.isoformat(),
          "status": "approved", "approved": True, "is_ai_generated": True,
          "approved_note": "tu_lam auto filler (anh 18/12 «ok làm 1 + 2»): 7h Telegram preview, HUY cancels",
          "source": "tu_lam"}
    for k in ("buffer", "zernio"):
        if k in c:
            it[k] = dict(c[k])
    if "instagram" in c:
        it["instagram"] = c["instagram"]
    if "kenh_them" in c:
        it["kenh_them"] = [dict(t) for t in c["kenh_them"]]
        kt = _load("kenh_them")
        for t in it["kenh_them"]:  # Threads max 500 UTF-8 bytes (official docs) -> own short text
            if t["platform"] == "threads" and len(caption.encode("utf-8")) > kt.THREADS_MAX_BYTES:
                short = kt.short_threads(caption)
                if not short:
                    raise TuLamError(f"{item_id}: caption too long for Threads even after shortening")
                t["caption"] = short
    return it


def load_used(path=LEDGER) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"used": []}


def cmd_lap(a) -> tuple[int, dict]:
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=7))).date()
    monday = dt.date.fromisoformat(a.tuan) if a.tuan else next_monday(today)
    queue = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(QUEUE.glob("*.json"))]
    slots = plan_week(queue, monday)
    led = load_used()
    used = {u["topic"] for u in led["used"]}
    made, ok = [], True
    queued = {q["id"] for q in queue}
    for kenh, day in slots:
        took = False
        for iid, info in inbox_for(kenh, used, queued):
            used.add(f"inbox:{iid}")
            checks = check_inbox(info, ROOT / "reels" / f"{iid}.mp4")
            good = all(v["ok"] for v in checks.values())
            row = {"kenh": kenh, "date": day.isoformat(), "topic": f"inbox:{iid}", "caption_ok": good,
                   "caption_fail": {k: v["got"] for k, v in checks.items() if not v["ok"]}}
            made.append(row)
            if not good:
                ok = False  # reported, the slot falls back to the next inbox item or a diagram
                continue
            if not a.dry:
                it = queue_item(iid, kenh, day, info["caption"])
                it["is_ai_generated"] = info["ai"]
                it["approved_note"] = "QS_PHIM studio video via reels/inbox, rules checked by tu_lam; waits for anh's approval"
                it["approved"] = False  # anh 26/12: he approves every post before it goes out
                (QUEUE / f"{iid}.json").write_text(json.dumps(it, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                led["used"].append({"topic": f"inbox:{iid}", "kenh": kenh, "date": day.isoformat(), "id": iid})
                LEDGER.write_text(json.dumps(led, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            took = True
            break
        if took or not DIAGRAM_FILLER:
            continue
        bank = sourced(json.loads((BANKS / CHANNELS[kenh]["bank"]).read_text(encoding="utf-8")), kenh)
        try:
            t = next_topic(bank, used, load_diem(kenh))
        except TuLamError as e:  # no sourced topic left for this channel: skip the slot, keep the others going
            made.append({"kenh": kenh, "date": day.isoformat(), "topic": None, "caption_ok": False,
                         "caption_fail": {"bank": str(e)}})
            continue
        item_id = f"{day.strftime('%Y%m%d')}-{t['id']}"
        cap, checks = caption_for(t, kenh)
        bad = wrong_product(t, kenh)
        checks["product"] = {"ok": not bad, "got": bad}
        cap_ok = all(v["ok"] for v in checks.values())
        row = {"kenh": kenh, "date": day.isoformat(), "topic": t["id"], "caption_ok": cap_ok,
               "caption_fail": {k: v["got"] for k, v in checks.items() if not v["ok"]}}
        if a.dry or not cap_ok:
            ok = ok and cap_ok
            made.append(row)
            used.add(t["id"])
            continue
        rep = make_reel(t, kenh, ROOT / "reels")
        (ROOT / "reels" / f"{t['id']}.mp4").rename(ROOT / "reels" / f"{item_id}.mp4")
        row["reel_ok"] = rep["ok"]
        row["checks"] = {k: v["got"] for k, v in rep["checks"].items()}
        if rep["ok"]:
            it = queue_item(item_id, kenh, day, cap)
            it["approved"] = False  # anh 26/12: he approves every post before it goes out
            it["approved_note"] = "tu_lam auto filler; waits for anh's approval"
            (QUEUE / f"{item_id}.json").write_text(json.dumps(it, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            led["used"].append({"topic": t["id"], "kenh": kenh, "date": day.isoformat(), "id": item_id})
            LEDGER.write_text(json.dumps(led, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        ok = ok and rep["ok"]
        used.add(t["id"])
        made.append(row)
    return (0 if ok else 1), {"ok": ok, "week": monday.isoformat(), "slots": len(slots), "made": made, "dry": a.dry}


def cmd_ve(a) -> tuple[int, dict]:
    bank = json.loads((BANKS / CHANNELS[a.kenh]["bank"]).read_text(encoding="utf-8"))
    t = next((x for x in bank if x["id"] == a.topic), None)
    if not t:
        raise TuLamError(f"no topic {a.topic}")
    out = Path(a.out)
    rep = make_reel(t, a.kenh, out)
    cap, checks = caption_for(t, a.kenh)
    (out / f"{t['id']}_CAPTION.txt").write_text(cap, encoding="utf-8")
    for i, s in enumerate(t["slides"]):
        draw(s).save(out / f"{t['id']}_slide{i + 1}.png")
    ok = rep["ok"] and all(v["ok"] for v in checks.values())
    return (0 if ok else 1), {"ok": ok, "mp4": rep["out"], "checks": {k: v["got"] for k, v in rep["checks"].items()},
                              "caption": {k: v["ok"] for k, v in checks.items()}}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("lap")
    lp.add_argument("--tuan")
    lp.add_argument("--dry", action="store_true")
    ve = sub.add_parser("ve")
    ve.add_argument("topic")
    ve.add_argument("--kenh", choices=CHANNELS, required=True)
    ve.add_argument("--out", required=True)
    a = p.parse_args(argv)
    try:
        rc, out = cmd_lap(a) if a.cmd == "lap" else cmd_ve(a)
    except (TuLamError, ValueError, KeyError) as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 2
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return rc


if __name__ == "__main__":
    sys.exit(main())

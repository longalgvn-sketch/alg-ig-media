"""Reel auto-post for anh's Vietnamese Facebook Page (AI-setup service), separate from @algsourcing.

Queue: reels/queue_fb/<id>.json  same fields as reels/queue (see ig_reel.py) + caption rules below.
Flow per Meta Reels Publishing API (Page): start -> hosted upload (file_url) -> finish(PUBLISHED) -> status.
  Docs: developers.facebook.com/docs/video-api/guides/reels-publishing (blocked in cloud net; flow taken
  from search results 16/12/2026 = CHƯA KIỂM until anh opens the page; run --dry-run until then).
Limits from the same source: 30 API reels / 24 h per Page, 9:16, 3-90 s.
Veto: Telegram «HUY» (cancels IG and FB) or «HUY FB» (FB only) after 07:00 VN.
Secrets (GitHub Secrets only): FB_PAGE_ID, FB_PAGE_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.
"""
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ig_reel  # noqa: E402  (shared queue/Telegram helpers)

ROOT = ig_reel.ROOT
QUEUE_FB = ROOT / "reels" / "queue_fb"
GRAPH = "https://graph.facebook.com"
RUPLOAD = "https://rupload.facebook.com/video-upload"
API_VERSION = ig_reel.API_VERSION
MAX_PER_DAY = 30
# Anthropic trademark guidelines: no Claude name/logo in ads without approval. Never on a post: prices, ALUGOS.
BANNED = [r"\bclaude\b", r"\banthropic\b", r"alugos", r"\d[\d.,]*\s*((đ|vnd|vnđ|triệu|usd)\b|\$)", r"\$\s*\d"]
AI_LABEL = "Giọng đọc AI"
DISCLAIMER = "Không liên kết với Anthropic hay Dassault Systèmes"


def check_fb_item(item):
    errs = ig_reel.check_item(item)
    cap = item.get("caption", "")
    low = cap.replace(DISCLAIMER, "").lower()
    errs += [f"banned text {p}" for p in BANNED if re.search(p, low)]
    if AI_LABEL not in cap:
        errs.append(f"caption must contain «{AI_LABEL}»")
    if DISCLAIMER not in cap:
        errs.append(f"caption must contain «{DISCLAIMER}»")
    if item.get("is_ai_generated") is not True:
        errs.append("is_ai_generated must be true (AI voice)")
    return errs


def is_vetoed_fb(updates, chat_id, since_unix):
    if ig_reel.is_vetoed(updates, chat_id, since_unix):
        return True
    for u in updates:
        m = u.get("message") or {}
        if str(m.get("chat", {}).get("id")) == str(chat_id) and m.get("date", 0) >= since_unix \
                and " ".join((m.get("text") or "").upper().split()).rstrip(".!") == "HUY FB":
            return True
    return False


def published_last_24h(queue, now):
    n = 0
    for _, it in queue:
        if it.get("status") == "published" and it.get("published_at"):
            if (now - datetime.fromisoformat(it["published_at"])).total_seconds() < 86400:
                n += 1
    return n


def fb_publish(page_id, token, item, call=ig_reel.http, sleep=time.sleep, polls=10, wait=30):
    """start -> upload by file_url -> finish PUBLISHED -> poll status. Token only in body/header, never URL."""
    edge = f"{GRAPH}/{API_VERSION}/{page_id}/video_reels"
    vid = call("POST", edge, {"upload_phase": "start", "access_token": token})["video_id"]
    up = call("POST", f"{RUPLOAD}/{API_VERSION}/{vid}", {},
              {"Authorization": f"OAuth {token}", "file_url": item["video_url"]})
    if not up.get("success"):
        raise RuntimeError("upload not accepted")
    fin = call("POST", edge, {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                              "description": item["caption"], "access_token": token})
    if not fin.get("success"):
        raise RuntimeError("finish not accepted")
    st = None
    for _ in range(polls):
        st = call("GET", f"{GRAPH}/{API_VERSION}/{vid}?fields=status", None,
                  {"Authorization": f"Bearer {token}"}).get("status", {})
        vs = st.get("video_status")
        if vs in ("ready", "published") or (st.get("publishing_phase") or {}).get("status") == "complete":
            return vid
        if vs == "error" or (st.get("processing_phase") or {}).get("status") == "error":
            raise RuntimeError(f"video error: {st}")
        sleep(wait)
    raise RuntimeError(f"not published after {polls} polls: {st}")


def main(mode, dry_run=False):
    env = os.environ
    now = datetime.now(ig_reel.VN)
    today = now.strftime("%Y-%m-%d")
    queue = ig_reel.load_queue(QUEUE_FB)
    for p, it in queue:
        errs = check_fb_item(it)
        if errs:
            print(f"FAIL {p.name}: {errs}")
            return 1
    tg_token, chat = env.get("TELEGRAM_BOT_TOKEN", ""), env.get("TELEGRAM_CHAT_ID", "")
    updates = ig_reel.tg(tg_token, "getUpdates").get("result", []) if tg_token else []
    if tg_token and not chat:
        chat = ig_reel.private_chat_id(updates) or ""
    if chat:
        print(f"::add-mask::{chat}")

    def notify(text):
        if tg_token and chat and not dry_run:
            ig_reel.tg(tg_token, "sendMessage", {"chat_id": chat, "text": text})

    path, item = ig_reel.due_item(queue, today)
    if not item:
        print(f"no approved FB Reel due on {today}")
        return 0
    print(f"due: {item['id']} ({mode}, dry_run={dry_run})")
    if mode == "preview":
        cap = f"[FB - XEM TRƯỚC 9h] {item['id']}\nTrả lời «HUY FB» trước 9h để huỷ bài Facebook. Im lặng = 9h tự đăng.\n\n{item['caption']}"
        if dry_run:
            print("preview dry-run OK")
            return 0
        if not (tg_token and chat):
            print("FAIL: TELEGRAM_BOT_TOKEN or chat id missing")
            return 1
        ig_reel.tg(tg_token, "sendVideo", {"chat_id": chat, "video": item["video_url"], "caption": cap[:ig_reel.TG_CAPTION_MAX]})
        print("preview sent")
        return 0
    if mode == "publish":
        since = int(now.replace(hour=7, minute=0, second=0, microsecond=0).timestamp())
        if is_vetoed_fb(updates, chat, since):
            item["status"] = "vetoed"
            ig_reel._save(path, item)
            notify(f"Đã HUỶ đăng Facebook {item['id']}.")
            print("vetoed by anh")
            return 0
        if published_last_24h(queue, now) >= MAX_PER_DAY:
            print("FAIL: 30 reels / 24 h limit reached")
            return 1
        if dry_run:
            print("publish dry-run OK (no API call)")
            return 0
        try:
            vid = fb_publish(env["FB_PAGE_ID"], env["FB_PAGE_TOKEN"], item)
        except Exception as e:
            notify(f"LỖI đăng Facebook {item['id']}: {str(e)[:300]}")
            raise
        item.update(status="published", video_id=vid, published_at=now.isoformat(timespec="minutes"))
        ig_reel._save(path, item)
        notify(f"Đã đăng Reel {item['id']} lên Facebook Page.")
        print(f"published video_id={vid}")
        return 0
    print(f"unknown mode {mode}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], dry_run="--dry-run" in sys.argv))

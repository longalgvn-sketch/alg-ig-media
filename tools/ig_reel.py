"""Reel auto-post for @algsourcing (Instagram API with Instagram Login, graph.instagram.com).

Queue: reels/queue/<id>.json  {id, video_url, caption, publish_date (YYYY-MM-DD, VN), status, is_ai_generated, approved}
  status: approved -> (preview) -> published | vetoed | error.  Only approved=true items are ever published.
Modes (stdlib only, no third-party code):
  preview  07:00 VN: send today's due Reel to anh's Telegram, ask «HUY» to cancel.
  publish  09:00 VN: skip if anh wrote HUY after the preview; else container REELS -> poll -> media_publish.
  refresh  weekly: GET /refresh_access_token, print new token to a file for `gh secret set` (never to the log).
Secrets come only from env (GitHub Secrets): IG_ACCESS_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (optional).
Docs (opened 16/12/2026): developers.facebook.com/docs/instagram-platform/content-publishing,
  .../reference/refresh_access_token, .../reference/access_token.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "reels" / "queue"
IG = "https://graph.instagram.com"
API_VERSION = "v27.0"  # version used in the official doc examples, 16/12/2026
VN = timezone(timedelta(hours=7))
TG_CAPTION_MAX = 1024
IG_CAPTION_MAX = 2200
REQUIRED = ("id", "video_url", "caption", "publish_date", "status", "approved")


def http(method, url, data=None, headers=None):
    """Return parsed JSON. Errors raise with the body but never the URL query (it may hold a token)."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {url.split('?')[0]}: {e.read().decode()[:500]}") from None


def check_item(item):
    errs = [f"missing {k}" for k in REQUIRED if k not in item]
    if errs:
        return errs
    if not item["video_url"].startswith("https://"):
        errs.append("video_url must be public https")
    if len(item["caption"]) > IG_CAPTION_MAX:
        errs.append(f"caption > {IG_CAPTION_MAX} chars")
    if item["caption"].count("#") > 30:
        errs.append("more than 30 hashtags")
    if item["status"] not in ("approved", "published", "vetoed", "error"):
        errs.append(f"bad status {item['status']}")
    if item.get("is_ai_generated") is not True and "AI" in item["caption"]:
        errs.append("caption says AI but is_ai_generated is not true")
    try:
        datetime.strptime(item["publish_date"], "%Y-%m-%d")
    except ValueError:
        errs.append("publish_date must be YYYY-MM-DD")
    return errs


def load_queue(qdir=QUEUE):
    return [(p, json.loads(p.read_text(encoding="utf-8"))) for p in sorted(qdir.glob("*.json"))]


def due_item(queue, today):
    """Oldest approved, unpublished item whose publish_date <= today (VN date string)."""
    for path, item in queue:
        if item.get("approved") is True and item.get("status") == "approved" and item["publish_date"] <= today:
            return path, item
    return None, None


def is_vetoed(updates, chat_id, since_unix):
    """True if anh's chat sent a message whose text is HUY (any case) at/after the preview time."""
    for u in updates:
        m = u.get("message") or {}
        if str(m.get("chat", {}).get("id")) != str(chat_id) or m.get("date", 0) < since_unix:
            continue
        if (m.get("text") or "").strip().upper().rstrip(".!") == "HUY":
            return True
    return False


def private_chat_id(updates):
    ids = [u["message"]["chat"]["id"] for u in updates if u.get("message", {}).get("chat", {}).get("type") == "private"]
    return ids[-1] if ids else None


def tg(token, method, data=None, call=http):
    return call("POST" if data else "GET", f"https://api.telegram.org/bot{token}/{method}", data)


def ig_publish(token, item, call=http, sleep=time.sleep, polls=10, wait=30):
    """Create REELS container, wait until FINISHED, publish. Returns media id."""
    auth = {"Authorization": f"Bearer {token}"}
    me = call("GET", f"{IG}/{API_VERSION}/me?fields=user_id,username", None, auth)
    uid = me["user_id"]
    data = {"media_type": "REELS", "video_url": item["video_url"], "caption": item["caption"], "share_to_feed": "true"}
    if item.get("is_ai_generated"):
        data["is_ai_generated"] = "true"
    cid = call("POST", f"{IG}/{API_VERSION}/{uid}/media", data, auth)["id"]
    status = None
    for _ in range(polls):
        status = call("GET", f"{IG}/{API_VERSION}/{cid}?fields=status_code", None, auth).get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"container {status}")
        sleep(wait)
    if status != "FINISHED":
        raise RuntimeError(f"container not ready after {polls} polls: {status}")
    return call("POST", f"{IG}/{API_VERSION}/{uid}/media_publish", {"creation_id": cid}, auth)["id"]


def refresh_token(token, call=http):
    r = call("GET", f"{IG}/refresh_access_token?grant_type=ig_refresh_token&access_token={urllib.parse.quote(token)}")
    if not r.get("access_token") or int(r.get("expires_in", 0)) < 30 * 86400:
        raise RuntimeError("refresh returned no token or < 30 days")
    return r["access_token"], int(r["expires_in"])


def _save(path, item):
    path.write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(mode, dry_run=False):
    env = os.environ
    now = datetime.now(VN)
    today = now.strftime("%Y-%m-%d")
    queue = load_queue()
    for p, it in queue:
        errs = check_item(it)
        if errs:
            print(f"FAIL {p.name}: {errs}")
            return 1
    tg_token = env.get("TELEGRAM_BOT_TOKEN", "")
    chat = env.get("TELEGRAM_CHAT_ID", "")
    updates = []
    if tg_token:
        updates = tg(tg_token, "getUpdates").get("result", [])
        chat = chat or private_chat_id(updates) or ""
        if chat:
            print(f"::add-mask::{chat}")
            Path(env.get("RUNNER_TEMP", "/tmp"), "tg_chat_id").write_text(str(chat))

    def notify(text):
        if tg_token and chat:
            tg(tg_token, "sendMessage", {"chat_id": chat, "text": text})

    if mode == "refresh":
        new, secs = refresh_token(env["IG_ACCESS_TOKEN"])
        Path(env.get("RUNNER_TEMP", "/tmp"), "ig_token_new").write_text(new)
        print(f"token refreshed, valid {secs // 86400} days")
        return 0

    path, item = due_item(queue, today)
    if not item:
        print(f"no approved Reel due on {today}")
        return 0
    print(f"due: {item['id']} ({mode}, dry_run={dry_run})")
    if mode == "preview":
        cap = f"[XEM TRƯỚC 9h] {item['id']}\nTrả lời HUY trước 9h để huỷ. Im lặng = 9h tự đăng.\n\n{item['caption']}"
        if not dry_run and not (tg_token and chat):
            print("FAIL: TELEGRAM_BOT_TOKEN or chat id missing")
            return 1
        if not dry_run:
            tg(tg_token, "sendVideo", {"chat_id": chat, "video": item["video_url"], "caption": cap[:TG_CAPTION_MAX]})
        print("preview sent" if not dry_run else "preview dry-run OK")
        return 0
    if mode == "publish":
        since = int(now.replace(hour=7, minute=0, second=0, microsecond=0).timestamp())
        if is_vetoed(updates, chat, since):
            item["status"] = "vetoed"
            _save(path, item)
            notify(f"Đã HUỶ đăng {item['id']} theo lệnh HUY.")
            print("vetoed by anh")
            return 0
        if dry_run:
            print("publish dry-run OK (no API call)")
            return 0
        try:
            media_id = ig_publish(env["IG_ACCESS_TOKEN"], item)
        except Exception as e:  # report, keep approved so the next run retries
            notify(f"LỖI đăng {item['id']}: {str(e)[:300]}")
            raise
        item.update(status="published", media_id=media_id, published_at=now.isoformat(timespec="minutes"))
        _save(path, item)
        notify(f"Đã đăng Reel {item['id']} lên @algsourcing.")
        print(f"published media_id={media_id}")
        return 0
    print(f"unknown mode {mode}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], dry_run="--dry-run" in sys.argv))

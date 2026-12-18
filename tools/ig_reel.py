"""Reel auto-post for @algsourcing (Instagram API with Instagram Login, graph.instagram.com).

Queue: reels/queue/<id>.json  {id, video_url, caption, publish_date (YYYY-MM-DD, VN), status, is_ai_generated, approved}
  status: approved -> (preview) -> published | vetoed | error.  Only approved=true items are ever published.
Modes (stdlib only, no third-party code):
  pair     one-time: the private chat that sent TELEGRAM_PAIR_CODE becomes TELEGRAM_CHAT_ID (saved by the workflow).
  preview  07:00 VN: send today's due Reel to anh's Telegram, record preview_date + preview_sent_at in the queue JSON.
  publish  09:00 VN, FAIL CLOSED (publish_gate): needs chat id, working getUpdates, today's recorded preview,
           >= MIN_VETO_MINUTES since it and no HUY since it; else nothing is posted.
  refresh  weekly: GET /refresh_access_token, print new token to a file for `gh secret set` (never to the log).
  ytcheck  one-time: prove the YouTube secrets work (channels.list mine=true), no upload.
YouTube Shorts (anh 16/12 «YouTube Shorts trước»): an item with a "youtube" block {title, privacy} is also uploaded
  by tools/yt_short.py after the SAME gate (preview today, >= 60 min, no HUY). It is optional per item.
LinkedIn (anh 16/12, personal profile): an item with a "linkedin" block {visibility} is also posted by tools/li_post.py
  after the SAME gate. licheck = prove LI_ACCESS_TOKEN works + show its days left, no post.
Buffer (anh 18/12 «Ok làm Buffer», no Meta developer account): an item with a "buffer" block {channel_id, service} is
  handed to Buffer by tools/buffer_post.py after the SAME gate. buffercheck = introspect Buffer's schema, no post.
Extra channels (anh 18/12): an item with a "kenh_them" list (TikTok via Buffer, LinkedIn via Zernio, ...) is posted by
  tools/kenh_them.py after the SAME gate; each target is recorded in kenh_them_sent, so a retry never re-posts it.
Secrets come only from env (GitHub Secrets): IG_ACCESS_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TELEGRAM_PAIR_CODE,
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN,
  LI_ACCESS_TOKEN, LI_CLIENT_ID, LI_CLIENT_SECRET, BUFFER_API_KEY.
Docs (opened 16/12/2026): developers.facebook.com/docs/instagram-platform/content-publishing,
  .../reference/refresh_access_token, .../reference/access_token.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import buffer_post
import li_post
import yt_short
import zernio_post
import kenh_them

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "reels" / "queue"
IG = "https://graph.instagram.com"
API_VERSION = "v27.0"  # version used in the official doc examples, 16/12/2026
VN = timezone(timedelta(hours=7))
TG_CAPTION_MAX = 1024
IG_CAPTION_MAX = 2200
MAX_HASHTAGS = 5  # anh 18/12 «ok sửa còn 5 hashtag»: every queue caption, every platform
REQUIRED = ("id", "video_url", "caption", "publish_date", "status", "approved")


def http(method, url, data=None, headers=None):
    """Return parsed JSON. Errors raise with the body but never the URL query (it may hold a token)."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {safe_url(url)}: {e.read().decode()[:500]}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"network error {safe_url(url)}: {e.reason}") from None


def safe_url(url):
    """Drop the query (may hold a token) and the Telegram bot token in the path (/bot<TOKEN>/method)."""
    return re.sub(r"/bot[^/]+/", "/bot***/", url.split("?")[0])


def check_item(item):
    errs = [f"missing {k}" for k in REQUIRED if k not in item]
    if errs:
        return errs
    if not item["video_url"].startswith("https://"):
        errs.append("video_url must be public https")
    if len(item["caption"]) > IG_CAPTION_MAX:
        errs.append(f"caption > {IG_CAPTION_MAX} chars")
    if len(re.findall(r"#\w+", item["caption"])) > MAX_HASHTAGS:
        errs.append(f"more than {MAX_HASHTAGS} hashtags (anh 18/12)")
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
    if "instagram" in item and not isinstance(item["instagram"], bool):
        errs.append("instagram must be true or false")
    errs += yt_short.check_block(item)
    errs += li_post.check_block(item)
    errs += buffer_post.check_block(item)
    errs += zernio_post.check_block(item)
    errs += kenh_them.check_block(item)
    return errs


def load_queue(qdir=QUEUE):
    return [(p, json.loads(p.read_text(encoding="utf-8"))) for p in sorted(qdir.glob("*.json"))]


def ig_pending(item):
    return item.get("status") == "approved" and item.get("instagram", True) is not False


def due_item(queue, today):
    """Oldest approved item due by today (VN date string) with a platform still to post:
    Instagram (status approved) or YouTube (youtube block, not yet uploaded, not vetoed)."""
    for path, item in queue:
        if item.get("approved") is not True or item["publish_date"] > today:
            continue
        other = yt_short.pending(item) or li_post.pending(item) or buffer_post.pending(item) or zernio_post.pending(item) \
            or kenh_them.pending(item)
        if ig_pending(item) or (item.get("status") in ("approved", "published") and other):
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


MIN_VETO_MINUTES = 60  # anh always gets >=1 h after the preview to answer HUY; GitHub cron can start late


def pair_chat_id(updates, code):
    """One-time pairing: the private chat that sent exactly the secret pairing code. Never 'the last chat'."""
    if not code or len(code) < 10:  # bot name is public: code must not be guessable
        return None
    ids = {u["message"]["chat"]["id"] for u in updates
           if u.get("message", {}).get("chat", {}).get("type") == "private" and (u["message"].get("text") or "").strip() == code}
    return ids.pop() if len(ids) == 1 else None


EXPECTED_BOT = "alg_ig_preview_bot"


def preview_caption(item, has_ig_token, has_yt=False, has_li=False, has_buffer=False, has_zernio=False, env=None):
    """Never promise an auto-post that cannot happen."""
    lines = []
    if yt_short.pending(item):
        lines.append(yt_short.preview_line(item, has_yt))
    if li_post.pending(item):
        lines.append(li_post.preview_line(item, has_li))
    if buffer_post.pending(item):
        lines.append(buffer_post.preview_line(item, has_buffer))
    if zernio_post.pending(item):
        lines.append(zernio_post.preview_line(item, has_zernio))
    lines += kenh_them.preview_lines(item, env or {})
    yt = "".join(f"\n{x}" for x in lines)
    if not ig_pending(item):  # Instagram done by hand, or this video is not for Instagram: only other platforms left
        ig = "KHÔNG đăng (video này không dành cho Instagram)" if item.get("instagram") is False else "đã đăng rồi, KHÔNG đăng lại"
        where = "/".join(n for n, f in (("YouTube", yt_short.pending), ("LinkedIn", li_post.pending), ("Buffer", buffer_post.pending), ("Zernio", zernio_post.pending),
                                               ("kênh thêm", kenh_them.pending)) if f(item))
        head = (f"[XEM TRƯỚC] {item['id']}\nInstagram: {ig}. "
                f"Trả lời HUY để huỷ {where} (có ít nhất {MIN_VETO_MINUTES} phút).")
        return f"{head}{yt}\n\n{item['caption']}"
    if has_ig_token:
        head = (f"[XEM TRƯỚC] {item['id']}\nTrả lời HUY để huỷ (có ít nhất {MIN_VETO_MINUTES} phút). "
                "Im lặng = tự đăng lúc 9h.")
    else:
        head = (f"[XEM TRƯỚC] {item['id']}\nCHƯA đăng được, thiếu khoá Instagram (IG_ACCESS_TOKEN). "
                "9h máy sẽ KHÔNG đăng. Anh đăng tay thì báo em đánh dấu đã đăng.")
    return f"{head}{yt}\n\n{item['caption']}"


def _norm(t):
    return "".join((t or "").split()).casefold()


def pair_diagnostics(updates, code, bot_username, webhook_url):
    """Safe for public logs: only counts and booleans. Never message text, code, chat id, usernames or token."""
    msgs = [u.get("message") or u.get("edited_message") or {} for u in updates]
    private = [m for m in msgs if m.get("chat", {}).get("type") == "private"]
    return {
        "bot_username_ok": bot_username == EXPECTED_BOT,
        "webhook_set": bool(webhook_url),
        "updates": len(updates),
        "update_kinds_other_than_message": sum(1 for u in updates if "message" not in u),
        "private_messages": len(private),
        "distinct_private_chats": len({m["chat"].get("id") for m in private}),
        "code_len_ge_10": len(code or "") >= 10,
        "exact_matches": sum(1 for m in private if code and (m.get("text") or "").strip() == code),
        "loose_match": any(code and _norm(m.get("text")) == _norm(code) for m in private),
    }


def pair_cause(d):
    """One specific cause from the diagnostics, or None when pairing can work."""
    if not d["bot_username_ok"]:
        return "TELEGRAM_BOT_TOKEN belongs to another bot (not @alg_ig_preview_bot)"
    if d["webhook_set"]:
        return "a webhook is set on the bot, so getUpdates gets nothing - remove it (deleteWebhook)"
    if not d["code_len_ge_10"]:
        return "TELEGRAM_PAIR_CODE missing or shorter than 10 characters"
    if d["updates"] == 0:
        return "bot has no pending updates: send the code to the bot again (Telegram keeps them 24 h)"
    if d["private_messages"] == 0:
        return "updates exist but none is a private message to the bot"
    if d["exact_matches"] == 0 and d["loose_match"]:
        return "a message matches only after ignoring case/spaces: retype the code exactly as the secret"
    if d["exact_matches"] == 0:
        return "no private message equals the code: secret and sent text differ"
    if d["distinct_private_chats"] > 1 and d["exact_matches"] > 1:
        return "code sent from more than one chat - refused as ambiguous"
    return None


def publish_gate(item, today, now_unix, chat, updates, updates_ok):
    """Fail closed. Returns (action, reason): action in publish | veto | skip | fail.
    publish only if: chat id known, getUpdates succeeded, today's preview was sent and recorded,
    >= MIN_VETO_MINUTES passed since it, and no HUY from anh's chat since the preview."""
    if not chat:
        return "fail", "TELEGRAM_CHAT_ID missing - HUY cannot be checked"
    if not updates_ok:
        return "fail", "Telegram getUpdates failed - HUY cannot be checked"
    sent = item.get("preview_sent_at")
    if item.get("preview_date") != today or not isinstance(sent, int):
        return "skip", "no preview sent today"
    if is_vetoed(updates, chat, sent):
        return "veto", "HUY received"
    wait = item.get("min_veto_minutes", MIN_VETO_MINUTES)  # per-item override only when anh asks to post now (noted in the item)
    if not isinstance(wait, int) or wait < 0 or (wait < MIN_VETO_MINUTES and not item.get("min_veto_note")):
        wait = MIN_VETO_MINUTES
    if now_unix - sent < wait * 60:
        return "skip", f"veto window < {wait} min since preview"
    return "publish", "preview sent, window passed, no HUY"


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


PREVIEW_HOUR, PUBLISH_HOUR = 7, 9  # VN


def veto_wait_minutes(item):
    wait = item.get("min_veto_minutes", MIN_VETO_MINUTES)
    if not isinstance(wait, int) or wait < 0 or (wait < MIN_VETO_MINUTES and not item.get("min_veto_note")):
        wait = MIN_VETO_MINUTES
    return wait


def auto_mode(queue, today, now_vn, now_unix):
    """Pick the step for an hourly run: preview once a day from 07:00 VN; publish from 09:00 VN and after the
    item's veto window since the recorded preview (publish_gate still checks everything again)."""
    _, item = due_item(queue, today)
    if not item:
        return "preview", "nothing due"  # preview path prints 'no approved Reel due' and exits
    if item.get("preview_date") != today:
        if now_vn.hour < PREVIEW_HOUR:
            return "wait", "before 07:00 VN"
        return "preview", "no preview yet today"
    if now_vn.hour < PUBLISH_HOUR:
        return "wait", "before 09:00 VN"
    sent = item.get("preview_sent_at")
    if isinstance(sent, int) and now_unix - sent < veto_wait_minutes(item) * 60:
        return "wait", "veto window still open"
    return "publish", "preview sent, after 09:00"


def main(mode, dry_run=False):
    auto = mode == "auto"
    env = os.environ
    now = datetime.now(VN)
    today = now.strftime("%Y-%m-%d")
    queue = load_queue()
    yt_short.PAUSED = env.get("YT_PAUSED", "").strip().lower() == "true"
    yt_short.RESUMED = {c.strip() for c in env.get("YT_RESUMED_CHANNELS", "").split(",") if c.strip()}
    if yt_short.PAUSED:
        print(f"YouTube PAUSED (YT_PAUSED=true) except resumed channels: {sorted(yt_short.RESUMED) or 'none'}")
    for p, it in queue:
        errs = check_item(it)
        if errs:
            print(f"FAIL {p.name}: {errs}")
            return 1
    if mode == "refresh":
        new, secs = refresh_token(env["IG_ACCESS_TOKEN"])
        Path(env.get("RUNNER_TEMP", "/tmp"), "ig_token_new").write_text(new)
        print(f"token refreshed, valid {secs // 86400} days")
        return 0

    tg_token = env.get("TELEGRAM_BOT_TOKEN", "")
    chat = env.get("TELEGRAM_CHAT_ID", "").strip()
    updates, updates_ok = [], False
    if tg_token:
        try:
            updates = tg(tg_token, "getUpdates").get("result", [])
            updates_ok = True
        except Exception as e:
            print(f"getUpdates failed: {str(e)[:200]}")

    if mode == "pair":
        code = env.get("TELEGRAM_PAIR_CODE", "").strip()
        if not (tg_token and updates_ok):
            print("FAIL: TELEGRAM_BOT_TOKEN missing or getUpdates failed")
            return 1
        try:
            username = tg(tg_token, "getMe").get("result", {}).get("username")
            webhook = tg(tg_token, "getWebhookInfo").get("result", {}).get("url", "")
        except Exception as e:
            print(f"FAIL: getMe/getWebhookInfo error {str(e)[:120]}")
            return 1
        d = pair_diagnostics(updates, code, username, webhook)
        for k, v in d.items():
            print(f"diag {k}={v}")
        cid = pair_chat_id(updates, code)
        if not cid:
            print(f"FAIL: {pair_cause(d) or 'unknown - see diag lines'}")
            return 1
        print(f"::add-mask::{cid}")
        Path(env.get("RUNNER_TEMP", "/tmp"), "tg_chat_id").write_text(str(cid))
        tg(tg_token, "sendMessage", {"chat_id": cid, "text": "ALG_IG: đã ghép đôi. Từ nay bot chỉ nghe HUY từ chat này."})
        print("paired")
        return 0
    if not chat and mode in ("preview", "publish"):  # first run after setup: pair by code, never by "last chat"
        cid = pair_chat_id(updates, env.get("TELEGRAM_PAIR_CODE", "").strip())
        if cid:
            chat = str(cid)
            Path(env.get("RUNNER_TEMP", "/tmp"), "tg_chat_id").write_text(chat)
    if chat:
        print(f"::add-mask::{chat}")

    def notify(text):
        if tg_token and chat:
            try:
                tg(tg_token, "sendMessage", {"chat_id": chat, "text": text})
            except Exception as e:
                print(f"notify failed: {str(e)[:200]}")

    if mode == "auto":  # hourly cron, robust to GitHub's late schedules (17/12 runs started 3.5 h and 6 h late)
        mode, why = auto_mode(queue, today, now, int(time.time()))
        print(f"auto -> {mode} ({why})")
        if mode == "wait":
            return 0
    if mode == "preview" and not dry_run and li_post.has_creds(env) and (not auto or now.hour == PREVIEW_HOUR):  # daily: warn anh 7 days before the 60-day LinkedIn token ends
        warn = li_post.expiry_warning(env)
        if warn:
            print("linkedin token: expiry warning sent")
            notify(warn)
    if mode == "preview" and not dry_run:  # Buffer/Zernio keys: no API reports expiry -> dates in docs/HAN_KHOA.json
        for warn in kenh_them.expiry_warnings(today, ROOT / "docs" / "HAN_KHOA.json", env):
            print("api key: expiry warning sent")
            notify(warn)
    if mode == "licheck":
        if not li_post.has_creds(env):
            print("FAIL: LI_ACCESS_TOKEN missing")
            return 1
        try:
            _, name = li_post.person(env["LI_ACCESS_TOKEN"])
            left = li_post.days_left(env)
        except Exception as e:
            print(f"FAIL linkedin: {str(e)[:200]}")
            notify(f"LinkedIn CHƯA nối được: {str(e)[:200]}")
            return 1
        days = "chưa đọc được hạn (thiếu LI_CLIENT_ID/LI_CLIENT_SECRET)" if left is None else f"còn {left} ngày"
        print(f"LinkedIn OK, token {days}")
        notify(f"LinkedIn đã nối: hồ sơ «{name}», khoá {days}. Reel có khối linkedin sẽ tự đăng lúc 9h.")
        return 0
    if mode == "buffercheck":
        if not buffer_post.has_creds(env):
            print("FAIL: BUFFER_API_KEY missing")
            return 1
        try:
            ok, lines = buffer_post.schema_report(env["BUFFER_API_KEY"].strip())
        except Exception as e:
            print(f"FAIL buffer: {str(e)[:300]}")
            notify(f"Buffer CHƯA nối được: {str(e)[:200]}")
            return 1
        for ln in lines:
            print(ln)
        print("Buffer schema OK" if ok else "FAIL: Buffer schema differs - fix tools/buffer_post.py before any post")
        notify("Buffer đã nối (khoá đúng)." if ok else "Buffer: khoá đúng nhưng cấu trúc API khác dự kiến, em sửa trước khi đăng.")
        return 0 if ok else 1
    if mode == "zerniocheck":
        ok, lines = zernio_post.check(env.get("ZERNIO_API_KEY", "").strip() or None)
        for ln in lines:
            print(ln)
        if ok and zernio_post.has_creds(env):
            notify("Zernio đã nối (khoá đúng).")
        return 0 if ok else 1
    if mode == "zernioprobe":  # diagnostics only (public OpenAPI spec + account list), never a post
        for ln in zernio_post.probe(env.get("ZERNIO_API_KEY", "").strip() or None):
            print(ln)
        return 0
    if mode == "kenhcheck":  # list channel/account ids for every Buffer/Zernio key, never a post or upload
        ok, lines = kenh_them.accounts(env)
        for ln in lines:
            print(ln)
        return 0 if ok else 1
    if mode == "bufferprobe":  # diagnostics only: channel types + one upload of a repo video, never a post
        if not buffer_post.has_creds(env):
            print("FAIL: BUFFER_API_KEY missing")
            return 1
        data = (ROOT / "reels" / "20261216-custom-design.mp4").read_bytes()
        for ln in buffer_post.probe(env["BUFFER_API_KEY"].strip(), data):
            print(ln)
        return 0
    if mode == "ytcheck":
        if not yt_short.has_creds(env):
            print("FAIL: YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN missing")
            return 1
        for ch in (None,) + yt_short.CHANNELS:  # every channel whose token is set
            if ch and not yt_short.has_creds(env, ch):
                print(f"skip channel {ch}: {yt_short.token_key(ch)} not set")
                continue
            title = yt_short.channel_title(yt_short.access_token(env, channel=ch))
            print(f"YouTube OK: {ch or 'default'} -> channel {title}")
            notify(f"YouTube đã nối ({ch or 'mặc định'}): kênh «{title}». Reel có khối youtube sẽ tự lên Shorts lúc 9h.")
        return 0

    only = env.get("IN_ITEM", "").strip()  # manual dispatch only: test one named item without touching the others
    if only:
        queue = [(p, it) for p, it in queue if it.get("id") == only]
        print(f"only item: {only} ({'found' if queue else 'NOT in queue'})")
    path, item = due_item(queue, today)
    if not item:
        print(f"no approved Reel due on {today}")
        return 0
    print(f"due: {item['id']} ({mode}, dry_run={dry_run})")
    if mode == "preview":
        cap = preview_caption(item, bool(env.get("IG_ACCESS_TOKEN")), yt_short.has_creds(env, yt_short.channel_of(item)),
                              li_post.has_creds(env), buffer_post.has_creds(env),
                              zernio_post.has_creds(env), env)
        if dry_run:
            print("preview dry-run OK")
            return 0
        if not (tg_token and chat):
            print("FAIL: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing")
            return 1
        tg(tg_token, "sendVideo", {"chat_id": chat, "video": item["video_url"], "caption": cap[:TG_CAPTION_MAX]})
        item.update(preview_date=today, preview_sent_at=int(time.time()))
        _save(path, item)
        print("preview sent")
        return 0
    if mode == "publish":
        action, reason = publish_gate(item, today, int(time.time()), chat, updates, updates_ok)
        print(f"gate: {action} ({reason})")
        if action == "fail":
            notify(f"KHÔNG đăng {item['id']}: {reason}")
            return 1
        if action == "skip":
            notify(f"Hoãn đăng {item['id']}: {reason}. Sẽ xem trước lại hôm sau.")
            return 0
        if action == "veto":
            if yt_short.pending(item):
                item["youtube_status"] = "vetoed"
            if li_post.pending(item):
                item["linkedin_status"] = "vetoed"
            if buffer_post.pending(item):
                item["buffer_status"] = "vetoed"
            if zernio_post.pending(item):
                item["zernio_status"] = "vetoed"
            kenh_them.veto(item)
            if ig_pending(item):
                item["status"] = "vetoed"
            _save(path, item)
            notify(f"Đã HUỶ đăng {item['id']} theo lệnh HUY.")
            return 0
        if dry_run:
            print("publish dry-run OK (no API call)")
            return 0
        yt_rc = 0
        if yt_short.pending(item):  # YouTube first and independent: a missing IG token must not block it
            yt_rc = yt_short.publish(item, env, notify)
            _save(path, item)
        if li_post.pending(item):  # independent too: its own token, its own failure
            yt_rc = max(yt_rc, li_post.publish(item, env, notify, yt_short.video_bytes))
            _save(path, item)
        if buffer_post.pending(item):  # independent: its own key, its own failure
            yt_rc = max(yt_rc, buffer_post.publish(item, env, notify))
            _save(path, item)
        if zernio_post.pending(item):
            yt_rc = max(yt_rc, zernio_post.publish(item, env, notify))
            _save(path, item)
        if kenh_them.pending(item):  # TikTok/LinkedIn/Threads (anh 18/12): own keys, own failures
            yt_rc = max(yt_rc, kenh_them.publish(item, env, notify, save=lambda: _save(path, item)))
            _save(path, item)
        if not ig_pending(item):
            return yt_rc
        if not env.get("IG_ACCESS_TOKEN"):  # checked after the gate, so a HUY is still recorded
            notify(f"KHÔNG đăng {item['id']}: thiếu IG_ACCESS_TOKEN")
            print("FAIL: IG_ACCESS_TOKEN missing - nothing published")
            return 1
        try:
            media_id = ig_publish(env["IG_ACCESS_TOKEN"], item)
        except Exception as e:  # report, keep approved so the next run retries
            notify(f"LỖI đăng {item['id']}: {str(e)[:300]}")
            raise
        item.update(status="published", media_id=media_id, published_at=now.isoformat(timespec="minutes"))
        _save(path, item)
        notify(f"Đã đăng Reel {item['id']} lên @algsourcing.")
        print(f"published media_id={media_id}")
        return yt_rc
    print(f"unknown mode {mode}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], dry_run="--dry-run" in sys.argv))

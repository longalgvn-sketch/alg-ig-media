"""YouTube Shorts upload for the Reel queue (stdlib only; called by ig_reel.py after its fail-closed gate).

Queue item opt-in block:  "youtube": {"title": "<1..100 chars, no < >>", "privacy": "public|unlisted|private",
  "channel": "<optional key, e.g. ai_vi>"}  no channel = the ALG channel (YT_REFRESH_TOKEN);
  channel "ai_vi" = YT_REFRESH_TOKEN_AI_VI (same Google client, anh picked that channel at login: yt_login.py --channel ai_vi).
Written back: youtube_video_id, youtube_privacy (what YouTube reports after upload), youtube_upload_status,
  youtube_status = uploaded | vetoed.
Secrets (GitHub Secrets, env only, never printed): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
  (made once on anh's PC by tools/yt_login.py; scopes youtube.upload + youtube.readonly).
Facts (YouTube Data API v3 discovery document, revision 20261215, read 16/12/2026 from
  https://www.googleapis.com/discovery/v1/apis/youtube/v3/rest):
  videos.insert = dedicated "Video Uploads" quota bucket, default 100 uploads/day/project; privacyStatus defaults to public;
  "Videos uploaded from unverified API projects are not restricted to private viewing mode" -> we still read the
  real privacyStatus back after every upload and tell anh if it differs from what the queue asked for;
  title <= 100 chars, description <= 5000, both without < and >; status.containsSyntheticMedia = disclose realistic
  altered/synthetic content (set when is_ai_generated, our voice is AI).
Token endpoint from https://accounts.google.com/.well-known/openid-configuration: https://oauth2.googleapis.com/token
"""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
PRIVACY = ("public", "unlisted", "private")
TITLE_MAX = 100
DESC_MAX = 5000
SECRETS = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
CHANNELS = ("ai_vi",)  # extra channels; each needs secret YT_REFRESH_TOKEN_<KEY upper> and a line in ig-reel.yml


def token_key(channel=None):
    return f"YT_REFRESH_TOKEN_{channel.upper()}" if channel else "YT_REFRESH_TOKEN"


def client_creds(env, channel=None):
    """(client_id, client_secret) for a channel: its own YT_CLIENT_ID_<KEY>/YT_CLIENT_SECRET_<KEY> when set
    (a channel on another Google account has its own Personal-mode client), else the shared ALG client."""
    if channel and env.get(f"YT_CLIENT_ID_{channel.upper()}"):
        return env.get(f"YT_CLIENT_ID_{channel.upper()}"), env.get(f"YT_CLIENT_SECRET_{channel.upper()}")
    return env.get("YT_CLIENT_ID"), env.get("YT_CLIENT_SECRET")


def check_block(item):
    yt = item.get("youtube")
    if yt is None:
        return []
    if not isinstance(yt, dict):
        return ["youtube must be an object {title, privacy}"]
    errs = []
    title = yt.get("title") or ""
    if not 1 <= len(title) <= TITLE_MAX:
        errs.append(f"youtube.title must be 1..{TITLE_MAX} chars")
    if "<" in title or ">" in title:
        errs.append("youtube.title must not contain < or >")
    if yt.get("channel") not in (None,) + CHANNELS:
        errs.append(f"youtube.channel must be one of {CHANNELS} or absent")
    if yt.get("privacy", "public") not in PRIVACY:
        errs.append(f"youtube.privacy must be one of {PRIVACY}")
    if item.get("youtube_status") not in (None, "uploaded", "vetoed", "error"):
        errs.append(f"bad youtube_status {item.get('youtube_status')}")
    return errs


PAUSED = False  # set from env YT_PAUSED by ig_reel.main; when True nothing is due or uploaded on YouTube ...
RESUMED = set()  # ... except channels anh resumed by name (env YT_RESUMED_CHANNELS, "alg" = default ALG channel)


def paused_for(item):
    return PAUSED and ((item.get("youtube") or {}).get("channel") or "alg") not in RESUMED


def pending(item):
    if paused_for(item):
        return False
    return (isinstance(item.get("youtube"), dict) and not item.get("youtube_video_id")
            and item.get("youtube_status") not in ("vetoed", "uploaded"))


def has_creds(env, channel=None):
    return all(client_creds(env, channel)) and bool(env.get(token_key(channel)))


def channel_of(item):
    return (item.get("youtube") or {}).get("channel")


def preview_line(item, has_yt):
    privacy = item["youtube"].get("privacy", "public")
    ch = f" kênh {channel_of(item)}" if channel_of(item) else ""
    if has_yt:
        return f"YouTube Shorts{ch}: tự đăng lúc 9h ({privacy})."
    return f"YouTube Shorts{ch}: CHƯA đăng được, thiếu khoá YouTube ({token_key(channel_of(item))}). 9h máy sẽ KHÔNG đăng YouTube."


def metadata(item):
    clean = lambda t: re.sub(r"[<>]", "", t)  # noqa: E731
    status = {"privacyStatus": item["youtube"].get("privacy", "public"), "selfDeclaredMadeForKids": False}
    if item.get("is_ai_generated"):
        status["containsSyntheticMedia"] = True
    return {"snippet": {"title": clean(item["youtube"]["title"])[:TITLE_MAX],
                        "description": clean(item["youtube"].get("description") or item["caption"])[:DESC_MAX]},
            "status": status}


def request(method, url, body=None, headers=None):
    """Return (status, headers, parsed JSON or {}). Errors never carry the URL query or request headers."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read().decode() or "{}"
            return r.status, dict(r.headers), json.loads(raw)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {url.split('?')[0]}: {e.read().decode()[:300]}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"network error {url.split('?')[0]}: {e.reason}") from None


def access_token(env, call=None, channel=None):
    call = call or request
    cid, csecret = client_creds(env, channel)
    form = urllib.parse.urlencode({"client_id": cid, "client_secret": csecret,
                                   "refresh_token": env[token_key(channel)], "grant_type": "refresh_token"}).encode()
    _, _, r = call("POST", TOKEN_URL, form, {"Content-Type": "application/x-www-form-urlencoded"})
    if not r.get("access_token"):
        raise RuntimeError("token endpoint returned no access_token")
    return r["access_token"]


def channel_title(token, call=None):
    call = call or request
    _, _, r = call("GET", f"{API}/channels?part=snippet&mine=true", None, {"Authorization": f"Bearer {token}"})
    items = r.get("items") or []
    if not items:
        raise RuntimeError("this Google login has no YouTube channel")
    return items[0]["snippet"]["title"]


def video_bytes(item, fetch=None):
    """Our own file in this repo when video_url points at it, else download the public URL."""
    m = re.match(r"https://raw\.githubusercontent\.com/[^/]+/[^/]+/[^/]+/(.+)$", item["video_url"])
    if m:
        local = (ROOT / m.group(1)).resolve()
        if ROOT in local.parents and local.is_file():
            return local.read_bytes()
    fetch = fetch or (lambda u: urllib.request.urlopen(u, timeout=300).read())
    return fetch(item["video_url"])


def upload(token, item, data, call=None):
    """Resumable upload: POST metadata -> Location, PUT the bytes. Returns the video resource."""
    call = call or request
    meta = json.dumps(metadata(item)).encode()
    auth = {"Authorization": f"Bearer {token}"}
    _, hdrs, _ = call("POST", f"{UPLOAD}?uploadType=resumable&part=snippet,status", meta,
                      {**auth, "Content-Type": "application/json; charset=UTF-8",
                       "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(data))})
    loc = {k.lower(): v for k, v in hdrs.items()}.get("location")
    if not loc or not loc.startswith("https://www.googleapis.com/"):
        raise RuntimeError("resumable upload: no session Location")
    _, _, video = call("PUT", loc, data, {**auth, "Content-Type": "video/mp4"})
    if not video.get("id"):
        raise RuntimeError("upload finished without a video id")
    return video


def read_status(token, vid, call=None):
    call = call or request
    _, _, r = call("GET", f"{API}/videos?part=status&id={urllib.parse.quote(vid)}", None,
                   {"Authorization": f"Bearer {token}"})
    items = r.get("items") or []
    return items[0]["status"] if items else {}


def publish(item, env, notify, call=None, fetch=None):
    """Upload one item, record the result in item. Returns 0 ok / 1 failed (item stays pending for a retry)."""
    if paused_for(item):
        print("YouTube PAUSED for this channel - nothing uploaded")
        return 0
    ch = channel_of(item)
    if not has_creds(env, ch):
        notify(f"KHÔNG đăng YouTube {item['id']}: thiếu khoá YouTube (YT_CLIENT_ID/SECRET/{token_key(ch)})")
        print("FAIL: YouTube secrets missing - nothing uploaded")
        return 1
    try:
        token = access_token(env, call, ch)
        video = upload(token, item, video_bytes(item, fetch), call)
    except Exception as e:
        msg = str(e)[:300]
        hint = " Khoá YouTube hết hạn/bị thu hồi: chạy lại tools/yt_login.py." if "invalid_grant" in msg else ""
        notify(f"LỖI đăng YouTube {item['id']}: {msg}{hint}")
        print(f"FAIL youtube: {msg}")
        return 1
    vid = video["id"]
    item.update(youtube_video_id=vid, youtube_status="uploaded")  # recorded first: a later error never re-uploads
    try:
        st = read_status(token, vid, call) or video.get("status", {})
    except Exception as e:
        print(f"youtube status read failed: {str(e)[:200]}")
        st = video.get("status", {})
    want = item["youtube"].get("privacy", "public")
    got = st.get("privacyStatus", "unknown")
    item.update(youtube_privacy=got,
                youtube_upload_status=st.get("uploadStatus", "unknown"))
    print(f"youtube uploaded id={vid} privacy={got} (asked {want}) upload_status={item['youtube_upload_status']}")
    text = f"Đã đăng YouTube Shorts {item['id']}: https://youtube.com/shorts/{vid} (chế độ: {got})."
    if got != want:
        text += f" CẢNH BÁO: đã xin «{want}» nhưng YouTube để «{got}». Anh mở YouTube Studio đổi tay, em sẽ báo lại."
    notify(text)
    return 0


if __name__ == "__main__":  # manual check of one queue file: python3 tools/yt_short.py reels/queue/x.json
    import sys
    it = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps({"errors": check_block(it), "pending": pending(it), "has_creds": has_creds(os.environ, channel_of(it))}))

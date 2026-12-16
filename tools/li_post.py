"""LinkedIn video post on anh's PERSONAL profile (stdlib only; called by ig_reel.py after its fail-closed gate).

Queue item opt-in block:  "linkedin": {"visibility": "PUBLIC" | "CONNECTIONS"}   (default PUBLIC)
Written back: linkedin_post_id, linkedin_status = posted | vetoed.
Secrets (GitHub Secrets, env only, never printed):
  LI_ACCESS_TOKEN   member token, scopes openid profile w_member_social, made by anh in the LinkedIn Developer Portal
                    Token Generator (app with products «Share on LinkedIn» + «Sign In with LinkedIn using OpenID Connect»).
  LI_CLIENT_ID, LI_CLIENT_SECRET  optional, only to read the token's expiry (introspectToken) and warn anh 7 days ahead.
Facts (learn.microsoft.com, opened 16/12/2026 in anh's browser; cloud network cannot reach that host):
  share-on-linkedin: POST /v2/ugcPosts, header X-Restli-Protocol-Version 2.0.0; video = POST /v2/assets?action=registerUpload
    with recipe urn:li:digitalmediaRecipe:feedshare-video, owner urn:li:person:<id>, serviceRelationships OWNER /
    urn:li:userGeneratedContent; upload the bytes to uploadUrl (official sample = curl --upload-file, i.e. PUT);
    shareMediaCategory VIDEO; 201 + X-RestLi-Id header = post id; member limit 150 requests/day.
  sign-in-with-linkedin-v2: GET https://api.linkedin.com/v2/userinfo -> "sub" (person id for the author URN).
  programmatic-refresh-tokens: refresh tokens only for approved Marketing Developer Platform partners; access tokens
    last 60 days -> a self-serve app cannot refresh: anh re-generates the token (~every 55 days), we warn him first.
  token-introspection: POST https://www.linkedin.com/oauth/v2/introspectToken {client_id, client_secret, token}
    -> active, status, expires_at (epoch seconds).
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.linkedin.com/v2"
INTROSPECT = "https://www.linkedin.com/oauth/v2/introspectToken"
VISIBILITY = ("PUBLIC", "CONNECTIONS")
TEXT_MAX = 3000  # ĐOÁN: LinkedIn post text limit; the IG caption limit (2200) is lower anyway
WARN_DAYS = 7
RESTLI = {"X-Restli-Protocol-Version": "2.0.0"}


def check_block(item):
    li = item.get("linkedin")
    if li is None:
        return []
    if not isinstance(li, dict):
        return ["linkedin must be an object {visibility}"]
    errs = []
    if li.get("visibility", "PUBLIC") not in VISIBILITY:
        errs.append(f"linkedin.visibility must be one of {VISIBILITY}")
    if item.get("linkedin_status") not in (None, "posted", "vetoed"):
        errs.append(f"bad linkedin_status {item.get('linkedin_status')}")
    if len(item.get("caption", "")) > TEXT_MAX:
        errs.append(f"caption > {TEXT_MAX} chars for LinkedIn")
    return errs


def pending(item):
    return (isinstance(item.get("linkedin"), dict) and not item.get("linkedin_post_id")
            and item.get("linkedin_status") not in ("posted", "vetoed"))


def has_creds(env):
    return bool(env.get("LI_ACCESS_TOKEN"))


def preview_line(item, has_li):
    vis = item["linkedin"].get("visibility", "PUBLIC")
    if has_li:
        return f"LinkedIn (hồ sơ anh): tự đăng lúc 9h ({vis})."
    return "LinkedIn: CHƯA đăng được, thiếu khoá LI_ACCESS_TOKEN. 9h máy sẽ KHÔNG đăng LinkedIn."


def request(method, url, body=None, headers=None):
    """Return (status, headers, parsed JSON or {}). Errors never carry the URL query or request headers."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read().decode() or "{}"
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = {}
            return r.status, dict(r.headers), parsed
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {url.split('?')[0]}: {e.read().decode()[:300]}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"network error {url.split('?')[0]}: {e.reason}") from None


def _auth(token, json_body=False):
    h = {"Authorization": f"Bearer {token}", **RESTLI}
    if json_body:
        h["Content-Type"] = "application/json"
    return h


def person(token, call=None):
    """(urn, name) of the member who owns the token."""
    call = call or request
    _, _, r = call("GET", f"{API}/userinfo", None, {"Authorization": f"Bearer {token}"})
    if not r.get("sub"):
        raise RuntimeError("userinfo returned no sub (token needs scopes openid profile)")
    return f"urn:li:person:{r['sub']}", r.get("name", "")


def days_left(env, now=None, call=None):
    """Days until LI_ACCESS_TOKEN expires, via introspectToken; None if client id/secret are not set."""
    if not (env.get("LI_CLIENT_ID") and env.get("LI_CLIENT_SECRET") and env.get("LI_ACCESS_TOKEN")):
        return None
    call = call or request
    form = urllib.parse.urlencode({"client_id": env["LI_CLIENT_ID"], "client_secret": env["LI_CLIENT_SECRET"],
                                   "token": env["LI_ACCESS_TOKEN"]}).encode()
    _, _, r = call("POST", INTROSPECT, form, {"Content-Type": "application/x-www-form-urlencoded"})
    if not r.get("active"):
        return 0
    return int((int(r.get("expires_at", 0)) - (now or time.time())) // 86400)


def expiry_warning(env, call=None):
    """Vietnamese reminder text when the token is expired or ends within WARN_DAYS, else None."""
    try:
        left = days_left(env, call=call)
    except Exception as e:
        return f"Không đọc được hạn khoá LinkedIn: {str(e)[:150]}"
    if left is None or left > WARN_DAYS:
        return None
    if left <= 0:
        return "Khoá LinkedIn đã HẾT HẠN: LinkedIn sẽ không tự đăng. Anh làm lại bước tạo khoá trong docs/HUONG_DAN_LINKEDIN.md."
    return (f"Khoá LinkedIn còn {left} ngày. Anh tạo khoá mới (2 phút, docs/HUONG_DAN_LINKEDIN.md) "
            "rồi dán vào LI_ACCESS_TOKEN.")


def upload_video(token, owner, data, call=None, sleep=time.sleep):
    """registerUpload (feedshare-video) -> PUT bytes to uploadUrl. Returns the asset URN."""
    call = call or request
    body = {"registerUploadRequest": {
        "recipes": ["urn:li:digitalmediaRecipe:feedshare-video"], "owner": owner,
        "serviceRelationships": [{"relationshipType": "OWNER", "identifier": "urn:li:userGeneratedContent"}]}}
    _, _, r = call("POST", f"{API}/assets?action=registerUpload", json.dumps(body).encode(), _auth(token, True))
    val = r.get("value") or {}
    mech = (val.get("uploadMechanism") or {}).get("com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest") or {}
    url, asset = mech.get("uploadUrl"), val.get("asset")
    if not url or not asset or not url.startswith("https://"):
        raise RuntimeError("registerUpload returned no uploadUrl/asset")
    hdrs = {"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream", **(mech.get("headers") or {})}
    try:
        call("PUT", url, data, hdrs)  # official sample: curl --upload-file (PUT)
    except RuntimeError as e:
        if not str(e).startswith("HTTP 405"):
            raise
        call("POST", url, data, hdrs)  # the page text says POST: try it only when PUT is refused as a method
    return asset


def create_post(token, owner, asset, item, call=None):
    call = call or request
    body = {"author": owner, "lifecycleState": "PUBLISHED",
            "specificContent": {"com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": item["caption"]}, "shareMediaCategory": "VIDEO",
                "media": [{"status": "READY", "media": asset}]}},
            "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": item["linkedin"].get("visibility", "PUBLIC")}}
    _, hdrs, r = call("POST", f"{API}/ugcPosts", json.dumps(body).encode(), _auth(token, True))
    pid = {k.lower(): v for k, v in hdrs.items()}.get("x-restli-id") or r.get("id")
    if not pid:
        raise RuntimeError("ugcPosts returned no post id")
    return pid


def publish(item, env, notify, data_of, call=None):
    """Post one item, record the result in item. Returns 0 ok / 1 failed (item stays pending for a retry).
    data_of(item) -> mp4 bytes (same helper as YouTube)."""
    if not has_creds(env):
        notify(f"KHÔNG đăng LinkedIn {item['id']}: thiếu khoá LI_ACCESS_TOKEN")
        print("FAIL: LinkedIn token missing - nothing posted")
        return 1
    token = env["LI_ACCESS_TOKEN"]
    try:
        owner, _ = person(token, call)
        asset = upload_video(token, owner, data_of(item), call)
        pid = create_post(token, owner, asset, item, call)
    except Exception as e:
        msg = str(e)[:300]
        hint = " Khoá LinkedIn hết hạn/bị thu hồi: tạo khoá mới (docs/HUONG_DAN_LINKEDIN.md)." if "HTTP 401" in msg else ""
        notify(f"LỖI đăng LinkedIn {item['id']}: {msg}{hint}")
        print(f"FAIL linkedin: {msg}")
        return 1
    item.update(linkedin_post_id=pid, linkedin_status="posted")
    print(f"linkedin posted id={pid}")
    notify(f"Đã đăng LinkedIn {item['id']}: https://www.linkedin.com/feed/update/{pid}/")
    return 0

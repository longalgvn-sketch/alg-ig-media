"""Extra channels for one queue item: TikTok via Buffer, LinkedIn via Zernio (anh 18/12 card «Ná→TikTok, Zernio→LinkedIn»).
Stdlib only. Called by ig_reel.py after the SAME fail-closed gate (7h Telegram preview, >= 60 min, no HUY).

Queue item opt-in list (the old single "buffer"/"zernio" blocks stay as they are):
  "kenh_them": [{"via": "buffer", "channel_id": "<Buffer channel id>", "platform": "tiktok"|"threads"|"linkedin"},
                {"via": "zernio", "account_id": "<Zernio account id>", "platform": "linkedin"|"tiktok"|"threads"}]
Optional per entry: "caption": "<text>" replaces the item caption for that target only (e.g. a short Threads text).
  Threads text must be <= 500 UTF-8 bytes (official Threads Posts docs: 500-char limit, emoji counted as UTF-8 bytes);
  check_block refuses a longer one so the item never fails at 9h.
Written back: kenh_them_sent = {"<via>:<id>": "<post id>"} after EACH success (a retry never re-posts a sent target),
              kenh_them_status = "vetoed" on HUY.

Facts, ĐÃ KIỂM on GitHub Actions 18/12/2026 (buffercheck + zernioprobe logs):
  - Buffer PostInputMetaData has tiktok: TikTokPostMetadataInput {isAiGenerated, isBrandedContent, isBrandOrganic, title},
    threads: ThreadsPostMetadataInput {type: PostType, ...}, linkedin: LinkedInPostMetadataInput (all optional fields).
  - Zernio openapi media "target" enum lists tiktok, threads, linkedin.
CHƯA KIỂM: the first real post on each platform; whether TikTok needs more fields (privacy/consent) through Zernio.
"""
import json
import re
import time

import buffer_post
import zernio_post

PLATFORMS = ("tiktok", "threads", "linkedin", "facebook")
NAME = {"tiktok": "TikTok", "threads": "Threads", "linkedin": "LinkedIn", "facebook": "Page Facebook"}
# anh 18/12: a 2nd Buffer Free account (Page Ná In 3D + Threads) -> entry "key": "BUFFER_API_KEY_2". Only these
# secret NAMES are accepted (never a key value); default = BUFFER_API_KEY / ZERNIO_API_KEY.
THREADS_MAX_BYTES = 500
KEY_RE = {"buffer": re.compile(r"^BUFFER_API_KEY(_[2-9])?$"), "zernio": re.compile(r"^ZERNIO_API_KEY(_[2-9])?$")}


def key_name(t):
    return t.get("key") or f"{t['via'].upper()}_API_KEY"


def _id(t):
    return t.get("channel_id") if t.get("via") == "buffer" else t.get("account_id")


def _key(t):
    return f"{t.get('via')}:{_id(t)}"


def check_block(item):
    lst = item.get("kenh_them")
    if lst is None:
        return []
    if not isinstance(lst, list) or not lst:
        return ["kenh_them must be a non-empty list"]
    errs, seen = [], set()
    for t in lst:
        if not isinstance(t, dict) or t.get("via") not in ("buffer", "zernio") or not _id(t) \
                or t.get("platform") not in PLATFORMS:
            errs.append('kenh_them entry must be {"via": "buffer", "channel_id": ...} or {"via": "zernio", "account_id": ...}'
                        ' with platform tiktok|threads|linkedin|facebook')
            continue
        if "key" in t and not KEY_RE[t["via"]].match(str(t["key"])):
            errs.append(f"kenh_them key must name a secret like {t['via'].upper()}_API_KEY_2, got {str(t['key'])[:20]!r}")
        if "caption" in t and (not isinstance(t["caption"], str) or not t["caption"].strip()):
            errs.append(f"kenh_them {_key(t)} caption must be non-empty text")
        elif t["platform"] == "threads" and len(text_for(item, t).encode("utf-8")) > THREADS_MAX_BYTES:
            errs.append(f"kenh_them {_key(t)}: Threads text is {len(text_for(item, t).encode('utf-8'))} bytes, max "
                        f"{THREADS_MAX_BYTES}; add a short \"caption\" to this entry")
        if _key(t) in seen:
            errs.append(f"kenh_them lists {_key(t)} twice")
        seen.add(_key(t))
    return errs


def text_for(item, t):
    """Text posted to one target: the entry's own caption if set, else the item caption."""
    return t.get("caption") or item.get("caption", "")


def short_threads(caption):
    """Shorten a caption for Threads (<= THREADS_MAX_BYTES): drop the ✅ selling lines, then the 🔁 share line, then
    hashtags from the end, then body paragraphs from the end (the first, the contact and the AI-label lines stay).
    Returns None if it still does not fit."""
    def size(ps):
        return len("\n\n".join(ps).encode("utf-8"))
    ps = [p for p in caption.split("\n\n") if p.strip()]
    for drop in ("✅", "🔁"):
        if size(ps) > THREADS_MAX_BYTES:
            ps = [p for p in ps if not p.lstrip().startswith(drop)]
    if size(ps) > THREADS_MAX_BYTES and ps and ps[-1].lstrip().startswith("#"):
        tags = ps[-1].split()
        while tags and size(ps[:-1] + [" ".join(tags)]) > THREADS_MAX_BYTES:
            tags.pop()
        ps = ps[:-1] + ([" ".join(tags)] if tags else [])
    keep = ("👉", "🎙️", "#", "✉")
    i = len(ps) - 1
    while size(ps) > THREADS_MAX_BYTES and i > 0:
        if not ps[i].lstrip().startswith(keep) and "alg-sourcing.com" not in ps[i]:
            ps.pop(i)
        i -= 1
    return "\n\n".join(ps) if size(ps) <= THREADS_MAX_BYTES else None


def todo(item):
    if item.get("kenh_them_status") == "vetoed" or not isinstance(item.get("kenh_them"), list):
        return []
    sent = item.get("kenh_them_sent") or {}
    return [t for t in item["kenh_them"] if isinstance(t, dict) and _key(t) not in sent]


def pending(item):
    return bool(todo(item))


def has_creds(env, t):
    return bool(env.get(key_name(t), "").strip())


def preview_lines(item, env):
    out = []
    for t in todo(item):
        via = t["via"].capitalize()
        if has_creds(env, t):
            out.append(f"{via} → {NAME[t['platform']]}: gửi lúc 9h nếu không HUY.")
        else:
            out.append(f"{via} → {NAME[t['platform']]}: CHƯA gửi được, thiếu {key_name(t)}.")
    return out


def veto(item):
    if pending(item):
        item["kenh_them_status"] = "vetoed"


def buffer_input(item, t, asset_id):
    meta = {}
    if t["platform"] == "tiktok":
        meta = {"tiktok": {"isAiGenerated": item.get("is_ai_generated") is True}}
    elif t["platform"] == "facebook":
        meta = {"facebook": {"type": "reel"}}
    return {"text": text_for(item, t), "channelId": t["channel_id"], "mode": "shareNow", "schedulingType": "automatic",
            "assets": {"video": {"id": asset_id}}, **({"metadata": meta} if meta else {})}


def zernio_body(item, t):
    plat = {"platform": t["platform"], "accountId": t["account_id"]}
    if t["platform"] == "facebook":
        plat["platformSpecificData"] = {"contentType": "reel", "isAiGenerated": item.get("is_ai_generated") is True}
    return {"content": text_for(item, t), "mediaItems": [{"type": "video", "url": item["video_url"]}],
            "platforms": [plat], "publishNow": True}


def _buffer_one(item, t, key, state, call=None, data_of=None, raw=None):
    state = state.setdefault(key_name(t), {})  # one upload + schema read per Buffer account per run
    if "asset" not in state:
        if not data_of:
            import yt_short
            data_of = yt_short.video_bytes
        state["asset"] = buffer_post.upload(key, buffer_post.organization_id(key, call), data_of(item), raw)
    if "frags" not in state:  # select only union members the live schema has (same as buffer_post.publish)
        ret = next((buffer_post._base(f["type"]) for f in (buffer_post.describe(key, "Mutation", call) or {}).get("fields") or []
                    if f["name"] == "createPost"), None)
        frags = []
        for p in ((buffer_post.describe(key, ret, call) or {}).get("possibleTypes") or []) if ret else []:
            names = {x["name"] for x in p.get("fields") or []}
            sel = " ".join(s for s, k in (("post { id }", "post"), ("message", "message")) if k in names)
            if sel:
                frags.append(f"... on {p['name']} {{ {sel} }}")
        state["frags"] = " ".join(frags)
    q = buffer_post.CREATE % state["frags"]
    data = buffer_post.gql(key, q, {"input": buffer_input(item, t, state["asset"])}, call)
    res = data.get("createPost") or {}
    pid = (res.get("post") or {}).get("id")
    if not pid:
        raise RuntimeError(res.get("message") or res.get("__typename") or "no post id")
    return pid


def _zernio_one(item, t, key, post=None):
    st, txt = (post or zernio_post._post)(zernio_post.BASE + "/v1/posts", key, zernio_body(item, t),
                                          f"alg-{item['id']}-{t['platform']}-{t['account_id']}")
    try:
        pid = (json.loads(txt).get("post") or {}).get("_id")
    except ValueError:
        pid = None
    if st not in (200, 201) or not pid:
        raise RuntimeError(f"HTTP {st} {txt[:200]}")
    return pid


def publish(item, env, notify, call=None, data_of=None, raw=None, post=None, save=None):
    """Post every unsent target. Returns 0 if all ok, 1 if any failed (the others still post)."""
    rc, state = 0, {}
    for t in todo(item):
        where = f"{t['via'].capitalize()} → {NAME[t['platform']]}"
        if not has_creds(env, t):
            notify(f"KHÔNG gửi {item['id']} {where}: thiếu {key_name(t)}")
            print(f"FAIL kenh_them {where}: key missing")
            rc = 1
            continue
        try:
            if t["via"] == "buffer":
                pid = _buffer_one(item, t, env[key_name(t)].strip(), state, call, data_of, raw)
            else:
                pid = _zernio_one(item, t, env[key_name(t)].strip(), post)
        except Exception as e:
            notify(f"LỖI gửi {item['id']} {where}: {str(e)[:300]}")
            print(f"FAIL kenh_them {where}: {str(e)[:300]}")
            rc = 1
            continue
        item.setdefault("kenh_them_sent", {})[_key(t)] = pid
        item["kenh_them_sent_at"] = int(time.time())
        if save:  # on disk before the next target: a killed run never forgets a sent post
            save()
        notify(f"Đã gửi Reel {item['id']} {where}, đăng ngay.")
        print(f"kenh_them {where} post {pid}")
    return rc


def accounts(env, call=None, get=None):
    """kenhcheck (no post, no upload): for every Buffer/Zernio key present, list the channel/account ids to put in
    kenh_them entries. Returns (ok, lines); never prints a key."""
    lines, ok = [], True
    for name in sorted(k for k in env if KEY_RE["buffer"].match(k) and env[k].strip()):
        try:
            key = env[name].strip()
            oid = buffer_post.organization_id(key, call)
            q = "query($i: ChannelsInput!) { channels(input: $i) { id name service isDisconnected } }"
            for c in buffer_post.gql(key, q, {"i": {"organizationId": oid}}, call).get("channels") or []:
                lines.append(f"{name}: buffer channel {c['id']} {c['service']} {c['name']} disconnected={c['isDisconnected']}")
        except Exception as e:
            ok = False
            lines.append(f"FAIL {name}: {str(e)[:200]}")
    for name in sorted(k for k in env if KEY_RE["zernio"].match(k) and env[k].strip()):
        st, txt = (get or zernio_post._get)(zernio_post.BASE + "/v1/accounts", env[name].strip())
        if st != 200:
            ok = False
            lines.append(f"FAIL {name}: /v1/accounts -> {st} {txt[:200]}")
            continue
        data = json.loads(txt)
        for a in (data.get("accounts", data) if isinstance(data, dict) else data) or []:
            lines.append(f"{name}: zernio account {a.get('_id')} {a.get('platform')} "
                         f"{a.get('displayName') or a.get('username') or a.get('name')}")
    if not lines:
        ok, lines = False, ["FAIL: no BUFFER_API_KEY* / ZERNIO_API_KEY* secret set"]
    return ok, lines


def expiry_warnings(today, path, env=None, days=7):
    """Keys whose expiry no API reports (docs/HAN_KHOA.json, dates YYYY-MM-DD). Returns Telegram lines for keys that end
    within `days` (or already ended); a key never set in env is skipped. Bad file -> one warning line, never a crash."""
    import datetime as dt
    try:
        data = json.loads(open(path, encoding="utf-8").read())
        out = []
        for name, d in sorted(data.items()):
            if name.startswith("_") or (env is not None and not str(env.get(name, "")).strip()):
                continue
            left = (dt.date.fromisoformat(d) - dt.date.fromisoformat(today)).days
            if left <= days:
                out.append(f"⚠️ Khoá {name} {'đã hết hạn' if left < 0 else f'còn {left} ngày'} ({d}). Anh tạo khoá mới, "
                           f"dán vào GitHub Secrets cùng tên, rồi báo em sửa ngày trong docs/HAN_KHOA.json.")
        return out
    except Exception as e:
        return [f"⚠️ docs/HAN_KHOA.json lỗi: {str(e)[:100]}"]

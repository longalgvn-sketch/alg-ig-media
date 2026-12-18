"""Extra channels for one queue item: TikTok via Buffer, LinkedIn via Zernio (anh 18/12 card «Ná→TikTok, Zernio→LinkedIn»).
Stdlib only. Called by ig_reel.py after the SAME fail-closed gate (7h Telegram preview, >= 60 min, no HUY).

Queue item opt-in list (the old single "buffer"/"zernio" blocks stay as they are):
  "kenh_them": [{"via": "buffer", "channel_id": "<Buffer channel id>", "platform": "tiktok"|"threads"|"linkedin"},
                {"via": "zernio", "account_id": "<Zernio account id>", "platform": "linkedin"|"tiktok"|"threads"}]
Written back: kenh_them_sent = {"<via>:<id>": "<post id>"} after EACH success (a retry never re-posts a sent target),
              kenh_them_status = "vetoed" on HUY.

Facts, ĐÃ KIỂM on GitHub Actions 18/12/2026 (buffercheck + zernioprobe logs):
  - Buffer PostInputMetaData has tiktok: TikTokPostMetadataInput {isAiGenerated, isBrandedContent, isBrandOrganic, title},
    threads: ThreadsPostMetadataInput {type: PostType, ...}, linkedin: LinkedInPostMetadataInput (all optional fields).
  - Zernio openapi media "target" enum lists tiktok, threads, linkedin.
CHƯA KIỂM: the first real post on each platform; whether TikTok needs more fields (privacy/consent) through Zernio.
"""
import json
import time

import buffer_post
import zernio_post

PLATFORMS = ("tiktok", "threads", "linkedin")
NAME = {"tiktok": "TikTok", "threads": "Threads", "linkedin": "LinkedIn"}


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
                        ' with platform tiktok|threads|linkedin')
            continue
        if _key(t) in seen:
            errs.append(f"kenh_them lists {_key(t)} twice")
        seen.add(_key(t))
    return errs


def todo(item):
    if item.get("kenh_them_status") == "vetoed" or not isinstance(item.get("kenh_them"), list):
        return []
    sent = item.get("kenh_them_sent") or {}
    return [t for t in item["kenh_them"] if isinstance(t, dict) and _key(t) not in sent]


def pending(item):
    return bool(todo(item))


def has_creds(env, t):
    return buffer_post.has_creds(env) if t["via"] == "buffer" else zernio_post.has_creds(env)


def preview_lines(item, env):
    out = []
    for t in todo(item):
        via = t["via"].capitalize()
        if has_creds(env, t):
            out.append(f"{via} → {NAME[t['platform']]}: gửi lúc 9h nếu không HUY.")
        else:
            out.append(f"{via} → {NAME[t['platform']]}: CHƯA gửi được, thiếu {t['via'].upper()}_API_KEY.")
    return out


def veto(item):
    if pending(item):
        item["kenh_them_status"] = "vetoed"


def buffer_input(item, t, asset_id):
    meta = {}
    if t["platform"] == "tiktok":
        meta = {"tiktok": {"isAiGenerated": item.get("is_ai_generated") is True}}
    return {"text": item["caption"], "channelId": t["channel_id"], "mode": "shareNow", "schedulingType": "automatic",
            "assets": {"video": {"id": asset_id}}, **({"metadata": meta} if meta else {})}


def zernio_body(item, t):
    return {"content": item["caption"], "mediaItems": [{"type": "video", "url": item["video_url"]}],
            "platforms": [{"platform": t["platform"], "accountId": t["account_id"]}], "publishNow": True}


def _buffer_one(item, t, key, state, call=None, data_of=None, raw=None):
    if "asset" not in state:  # one upload per run, reused for every Buffer target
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
            notify(f"KHÔNG gửi {item['id']} {where}: thiếu {t['via'].upper()}_API_KEY")
            print(f"FAIL kenh_them {where}: key missing")
            rc = 1
            continue
        try:
            if t["via"] == "buffer":
                pid = _buffer_one(item, t, env["BUFFER_API_KEY"].strip(), state, call, data_of, raw)
            else:
                pid = _zernio_one(item, t, env["ZERNIO_API_KEY"].strip(), post)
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

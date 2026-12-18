"""Zernio (free: 2 accounts, API) for the 4th FB Page (anh 18/12 card «Ok Zernio»). Stdlib only.
Step 1 (this file now): `zernioprobe` = diagnostics only, NEVER posts. zernio.com is blocked in the cloud session, so the
GitHub runner reads the public OpenAPI spec and (with ZERNIO_API_KEY) lists connected accounts. The post step is written
only after this output is read (snippets 18/12, CHƯA KIỂM: base https://zernio.com/api, Bearer key, GET /v1/accounts,
POST /v1/posts with publishNow, media via presigned upload).
"""
import json
import time
import urllib.error
import urllib.request

BASE = "https://zernio.com/api"
SPEC = "https://zernio.com/openapi.json"


def _get(url, key=None):
    h = {"Accept": "application/json", "User-Agent": "alg-ig-media"}
    if key:
        h["Authorization"] = f"Bearer {key}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
            return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:500]
    except urllib.error.URLError as e:
        return 0, str(e.reason)


def _resolve(spec, node, depth=0):
    if depth > 6 or not isinstance(node, (dict, list)):
        return node
    if isinstance(node, list):
        return [_resolve(spec, x, depth + 1) for x in node]
    if "$ref" in node:
        tgt = spec
        for part in node["$ref"].lstrip("#/").split("/"):
            tgt = tgt.get(part, {})
        return _resolve(spec, tgt, depth + 1)
    return {k: _resolve(spec, v, depth + 1) for k, v in node.items() if k not in ("example", "examples")}


def spec_lines(spec, words=("media", "/v1/posts", "/v1/accounts")):
    lines = [f"servers: {spec.get('servers')}"]
    for path, ops in (spec.get("paths") or {}).items():
        if not any(w in path for w in words) or "{" in path and "media" not in path:
            continue
        for method, op in ops.items():
            if method not in ("get", "post", "put"):
                continue
            body = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema")
            params = [p.get("name") for p in _resolve(spec, op.get("parameters") or [])]
            lines.append(f"{method.upper()} {path} params={params}")
            if body:
                lines.append("  body=" + json.dumps(_resolve(spec, body), ensure_ascii=False)[:3000])
    return lines


def _short(props):
    return "; ".join(f"{k}:{v.get('type', '?')}{('=' + str(v['enum'])) if v.get('enum') else ''} {(v.get('description') or '')[:140]}"
                     for k, v in (props or {}).items())


def post_lines(spec):
    """Top-level fields of POST /v1/posts, the platforms[] entry, and every Facebook schema."""
    out = []
    op = ((spec.get("paths") or {}).get("/v1/posts") or {}).get("post") or {}
    body = _resolve(spec, (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema") or {})
    props = body.get("properties") or {}
    out.append("posts fields: " + _short({k: v for k, v in props.items() if k != "platforms"}))
    plat = ((props.get("platforms") or {}).get("items")) or {}
    out.append("platforms[]: " + _short(plat.get("properties")))
    for name, sch in ((spec.get("components") or {}).get("schemas") or {}).items():
        if "facebook" in name.lower():
            out.append(f"schema {name}: " + _short(_resolve(spec, sch).get("properties")))
    resp = (op.get("responses") or {}).get("201") or (op.get("responses") or {}).get("200") or {}
    rs = _resolve(spec, ((resp.get("content") or {}).get("application/json") or {}).get("schema") or {})
    out.append("response: " + json.dumps(rs, ensure_ascii=False)[:800])
    return [ln[:4000] for ln in out]


def probe(key=None, get=None):
    get = get or _get
    lines = []
    st, txt = get(SPEC)
    lines.append(f"GET openapi.json -> {st}")
    if st == 200:
        try:
            spec = json.loads(txt)
            lines += spec_lines(spec) + post_lines(spec)
        except ValueError:
            lines.append("openapi.json is not JSON: " + txt[:200])
    if key:
        st, txt = get(BASE + "/v1/accounts", key)
        lines.append(f"GET /v1/accounts -> {st} {txt[:1500]}")
    else:
        lines.append("ZERNIO_API_KEY not set: accounts not listed")
    return lines


# ---- post step (anh 18/12 «Ok Zernio»): Facebook Page Reels only -------------------------------------------------
# Spec facts read on the runner 18/12 (zernioprobe): POST /v1/posts {content, mediaItems[{type, url (public https)}],
# platforms[{platform, accountId, platformSpecificData}]}; FacebookPlatformData.contentType reel, isAiGenerated;
# header Idempotency-Key. publishNow: snippet only -> `zerniocheck` requires it to appear in the live spec.


def check_block(item):
    z = item.get("zernio")
    if z is None:
        return []
    if not isinstance(z, dict) or not z.get("account_id") or z.get("platform") != "facebook":
        return ['zernio must be {"account_id": "...", "platform": "facebook"}']
    return []


def pending(item):
    return isinstance(item.get("zernio"), dict) and item.get("zernio_status") not in ("sent", "vetoed")


def has_creds(env):
    return bool(env.get("ZERNIO_API_KEY", "").strip())


def preview_line(item, has_key):
    return ("Zernio → Page Facebook: gửi lúc 9h nếu không HUY." if has_key
            else "Zernio → Page Facebook: CHƯA gửi được, thiếu ZERNIO_API_KEY.")


def spec_ok(spec):
    """Every field post_body sends must exist in the live spec."""
    op = ((spec.get("paths") or {}).get("/v1/posts") or {}).get("post") or {}
    blob = json.dumps(_resolve(spec, op))
    fb = json.dumps(_resolve(spec, ((spec.get("components") or {}).get("schemas") or {}).get("FacebookPlatformData") or {}))
    miss = [w for w in ("mediaItems", "platforms", "accountId", "platformSpecificData", "publishNow", "Idempotency-Key")
            if f'"{w}"' not in blob]
    miss += [f"FacebookPlatformData.{w}" for w in ("contentType", "isAiGenerated", '"reel"') if w.strip('"') not in fb]
    return miss


def post_body(item):
    return {"content": item["caption"], "mediaItems": [{"type": "video", "url": item["video_url"]}],
            "platforms": [{"platform": "facebook", "accountId": item["zernio"]["account_id"],
                           "platformSpecificData": {"contentType": "reel",
                                                    "isAiGenerated": item.get("is_ai_generated") is True}}],
            "publishNow": True}


def _post(url, key, body, idem):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "Idempotency-Key": idem,
        "User-Agent": "alg-ig-media"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:500]
    except urllib.error.URLError as e:
        return 0, str(e.reason)


def publish(item, env, notify, post=None):
    if not has_creds(env):
        notify(f"KHÔNG gửi {item['id']} sang Zernio: thiếu ZERNIO_API_KEY")
        print("FAIL: ZERNIO_API_KEY missing")
        return 1
    # Idempotency-Key = item id: a retried run can never create a second post.
    st, txt = (post or _post)(BASE + "/v1/posts", env["ZERNIO_API_KEY"].strip(), post_body(item), f"alg-{item['id']}")
    try:
        pid = ((json.loads(txt).get("post") or {}).get("_id"))
    except ValueError:
        pid = None
    if st not in (200, 201) or not pid:
        notify(f"Zernio từ chối {item['id']}: HTTP {st} {txt[:200]}")
        print(f"FAIL zernio: HTTP {st} {txt[:300]}")
        return 1
    item.update(zernio_post_id=pid, zernio_status="sent", zernio_sent_at=int(time.time()))
    notify(f"Đã gửi Reel {item['id']} sang Zernio (Page Facebook), Zernio đăng ngay.")
    print(f"zernio post {pid}")
    return 0


def check(key=None, get=None):
    """zerniocheck: live spec has every field we send; with a key, the account list (ids to put in queue items)."""
    get = get or _get
    st, txt = get(SPEC)
    if st != 200:
        return False, [f"FAIL: openapi.json -> {st}"]
    spec = json.loads(txt)
    op = ((spec.get("paths") or {}).get("/v1/posts") or {}).get("post") or {}
    body = _resolve(spec, (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema") or {})
    lines = [f"posts body keys: {sorted(body.keys())} props: {sorted((body.get('properties') or {}).keys())}"]
    miss = spec_ok(spec)
    lines.append(f"MISSING: {miss}" if miss else "Zernio spec OK")
    ok = not miss
    if key:
        st, txt = get(BASE + "/v1/accounts", key)
        if st != 200:
            return False, lines + [f"FAIL: /v1/accounts -> {st} {txt[:200]}"]
        data = json.loads(txt)
        accs = data.get("accounts", data) if isinstance(data, dict) else data
        for a in accs or []:
            lines.append(f"account {a.get('_id')} {a.get('platform')} {a.get('displayName') or a.get('username') or a.get('name')}")
    return ok, lines

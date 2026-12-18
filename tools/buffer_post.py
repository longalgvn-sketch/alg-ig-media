"""Hand a Reel to Buffer (Free plan) so Buffer publishes it to Instagram / a Facebook Page (stdlib only).
Why (anh 18/12 «Ok làm Buffer»): Meta developer signup keeps failing; Buffer connects IG/FB with a normal login.
Called by ig_reel.py after its fail-closed gate (7h Telegram preview, >= 60 min, no HUY), mode shareNow.

Queue item opt-in block:  "buffer": {"channel_id": "<Buffer channel id>", "service": "instagram" | "facebook"}
  service instagram -> the item must also say "instagram": false (no second post through graph.instagram.com).
Written back: buffer_post_id, buffer_status = sent | vetoed.
Secret (GitHub Secrets, env only, never printed): BUFFER_API_KEY (Buffer → Settings → API, made by anh).

Facts and their state (18/12/2026; developers.buffer.com / api.buffer.com are blocked in the cloud session, so
everything below comes from search snippets of Buffer's own pages = CHƯA KIỂM until `buffercheck` prints the schema):
  - GraphQL API at https://api.buffer.com, on all plans incl. Free (support.buffer.com/article/859).
  - createPost with mode customScheduled + dueAt (developers.buffer.com/guides/your-first-post.html).
  - video = an entry in assets with a public URL, fetched at publish time (developers.buffer.com/examples/create-video-post.html).
  - Instagram reel = metadata.instagram.type reel, shouldShareToFeed (third-party guides only).
  - Free: 150 requests / 15 min, 600 / 24 h (buffer.com/api).
  - Facebook: since 06/2025 every Facebook video is shown as a Reel (Meta help 2683452421955589, text pasted by anh 18/12).
So: `buffercheck` (no post) introspects the schema and FAILS unless every field this file sends exists. No queue item
gets a "buffer" block before buffercheck has passed on GitHub Actions.
"""
import base64
import json
import urllib.error
import urllib.request

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"  # buffer.com/resources/api-media-uploads (snippet): POST with Upload-Length
SERVICES = ("instagram", "facebook")
# Field paths this file sends; buffercheck proves each exists before the first real post.
NEEDED = {
    "CreatePostInput": ("text", "channelId", "mode", "assets", "metadata"),
}


def check_block(item):
    b = item.get("buffer")
    if b is None:
        return []
    if not isinstance(b, dict) or not b.get("channel_id") or b.get("service") not in SERVICES:
        return ['buffer must be {"channel_id": "...", "service": "instagram"|"facebook"}']
    if b["service"] == "instagram" and item.get("instagram") is not False:
        return ['buffer service instagram needs "instagram": false (no double post)']
    return []


def pending(item):
    return isinstance(item.get("buffer"), dict) and item.get("buffer_status") not in ("sent", "vetoed")


def preview_line(item, has_key):
    where = "Instagram" if item["buffer"]["service"] == "instagram" else "Page Facebook"
    if has_key:
        return f"Buffer → {where}: gửi lúc 9h nếu không HUY."
    return f"Buffer → {where}: CHƯA gửi được, thiếu BUFFER_API_KEY."


def has_creds(env):
    return bool(env.get("BUFFER_API_KEY", "").strip())


def gql(key, query, variables=None, call=None):
    """POST one GraphQL request. Errors never include the key."""
    if call:
        return call(query, variables)
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Buffer HTTP {e.code}: {e.read().decode()[:400]}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Buffer network error: {e.reason}") from None
    if out.get("errors"):
        raise RuntimeError(f"Buffer GraphQL error: {json.dumps(out['errors'])[:400]}")
    return out.get("data") or {}


TYPE_Q = """query($n: String!) { __type(name: $n) { name kind
  inputFields { name type { kind name ofType { kind name ofType { kind name ofType { name } } } } }
  fields { name args { name type { kind name ofType { kind name ofType { name } } } } type { kind name ofType { kind name ofType { name } } } }
  enumValues { name } possibleTypes { name fields { name } } } }"""


def _base(t):
    while t and t.get("ofType"):
        t = t["ofType"]
    return (t or {}).get("name")


def describe(key, name, call=None):
    return gql(key, TYPE_Q, {"n": name}, call).get("__type")


def schema_report(key, call=None):
    """Return (ok, lines): the input types createPost needs, two levels deep, plus Query root fields."""
    lines, ok, seen = [], True, set()
    todo = ["CreatePostInput"]
    depth = {"CreatePostInput": 0}
    types = {}
    while todo:
        n = todo.pop(0)
        if n in seen:
            continue
        seen.add(n)
        t = describe(key, n, call)
        if not t:
            lines.append(f"type {n}: NOT FOUND")
            ok = ok and n not in NEEDED
            continue
        types[n] = t
        if t.get("enumValues"):
            lines.append(f"enum {n}: {', '.join(v['name'] for v in t['enumValues'])}")
            continue
        fields = t.get("inputFields") or []
        lines.append(f"input {n}: " + ", ".join(f"{f['name']}:{_base(f['type'])}" for f in fields))
        for f in fields:
            b = _base(f["type"])
            if b and b not in seen and depth[n] < 3 and b not in ("String", "Boolean", "Int", "Float", "ID", "DateTime"):
                depth[b] = depth[n] + 1
                todo.append(b)
    for n, want in NEEDED.items():
        have = {f["name"] for f in (types.get(n) or {}).get("inputFields") or []}
        miss = [w for w in want if w not in have]
        if miss:
            ok = False
            lines.append(f"MISSING in {n}: {miss}")
    q = describe(key, "Query", call) or {}
    lines.append("Query fields: " + ", ".join(f["name"] for f in q.get("fields") or []))
    for f in q.get("fields") or []:
        if f["name"] in ("channels", "channel", "account", "assets"):
            lines.append(f"Query {f['name']}({', '.join(x['name'] + ':' + str(_base(x['type'])) for x in f.get('args') or [])}) -> {_base(f.get('type'))}")
    m = describe(key, "Mutation", call) or {}
    lines.append("Mutation fields: " + ", ".join(f["name"] for f in m.get("fields") or []))
    extra = []
    for f in m.get("fields") or []:
        if any(w in f["name"].lower() for w in ("upload", "asset")):
            args = ", ".join(x["name"] + ":" + str(_base(x["type"])) for x in f.get("args") or [])
            lines.append(f"Mutation {f['name']}({args}) -> {_base(f.get('type'))}")
            extra += [_base(x["type"]) for x in f.get("args") or []] + [_base(f.get("type"))]
    for n in dict.fromkeys(t for t in extra if t and t not in seen):
        t = describe(key, n, call) or {}
        flds = t.get("inputFields") or t.get("fields") or []
        lines.append(f"{t.get('kind', '?')} {n}: " + ", ".join(x["name"] + ":" + str(_base(x["type"])) for x in flds)
                     + " | " + ", ".join(p["name"] for p in t.get("possibleTypes") or []))
    for f in m.get("fields") or []:
        if f["name"] == "createPost":
            ret = _base(f["type"])
            lines.append(f"createPost returns {ret}")
            rt = describe(key, ret, call) or {}
            for p in rt.get("possibleTypes") or []:
                lines.append(f"  {p['name']}: {', '.join(x['name'] for x in p.get('fields') or [])}")
    return ok, lines


def post_input(item):
    b = item["buffer"]
    inp = {"text": item["caption"], "channelId": b["channel_id"], "mode": "shareNow",
           "assets": {"videos": [{"url": item["video_url"]}]}}
    if b["service"] == "instagram":
        inp["metadata"] = {"instagram": {"type": "reel", "shouldShareToFeed": True}}
    return inp


CREATE = "mutation($input: CreatePostInput!) { createPost(input: $input) { __typename %s } }"


def publish(item, env, notify, call=None):
    """Create the Buffer post (share now). Returns 0 ok / 1 failed; writes buffer_status on success."""
    if not has_creds(env):
        notify(f"KHÔNG gửi {item['id']} sang Buffer: thiếu BUFFER_API_KEY")
        print("FAIL: BUFFER_API_KEY missing")
        return 1
    key = env["BUFFER_API_KEY"].strip()
    try:
        # Select only fields the live schema has (union members found by introspection).
        ret = None
        for f in (describe(key, "Mutation", call) or {}).get("fields") or []:
            if f["name"] == "createPost":
                ret = _base(f["type"])
        frags = []
        for p in (describe(key, ret, call) or {}).get("possibleTypes") or [] if ret else []:
            names = {x["name"] for x in p.get("fields") or []}
            sel = " ".join(s for s, k in (("post { id }", "post"), ("message", "message")) if k in names)
            if sel:
                frags.append(f"... on {p['name']} {{ {sel} }}")
        data = gql(key, CREATE % " ".join(frags), {"input": post_input(item)}, call)
    except Exception as e:
        notify(f"LỖI gửi {item['id']} sang Buffer: {str(e)[:300]}")
        print(f"FAIL buffer: {str(e)[:300]}")
        return 1
    res = data.get("createPost") or {}
    post_id = (res.get("post") or {}).get("id")
    if not post_id:
        msg = res.get("message") or res.get("__typename")
        notify(f"Buffer từ chối {item['id']}: {msg}")
        print(f"FAIL buffer: {msg}")
        return 1
    item.update(buffer_post_id=post_id, buffer_status="sent")
    notify(f"Đã gửi Reel {item['id']} sang Buffer ({item['buffer']['service']}), Buffer đăng ngay.")
    print(f"buffer post {post_id}")
    return 0


def _raw(method, url, key, body=b"", headers=None):
    """One HTTP call; returns (status, headers dict, text). Never raises on HTTP errors, never prints the key."""
    h = {"Authorization": f"Bearer {key}", **(headers or {})}
    req = urllib.request.Request(url, data=body if method != "HEAD" else None, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, dict(r.headers), r.read().decode(errors="replace")[:800]
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode(errors="replace")[:800]


SHOW = ("location", "upload-offset", "upload-length", "tus-resumable", "tus-version", "tus-extension", "content-type")


def probe(key, data):
    """Diagnostics, NO post: types needed to list channels, then the upload step (TUS 1.0.0 style: POST Upload-Length,
    PATCH offset+octet-stream). An upload never attached to a post is deleted by Buffer after 7 days."""
    lines = []
    for n in ("ChannelsInput", "Account", "Organization", "Channel", "AssetsInput"):
        t = describe(key, n) or {}
        flds = t.get("inputFields") or t.get("fields") or []
        lines.append(f"{t.get('kind', 'NOT FOUND')} {n}: " + ", ".join(x["name"] + ":" + str(_base(x["type"])) for x in flds))
    org = (gql(key, "{ account { organizations { id name } } }").get("account") or {}).get("organizations") or []
    lines.append(f"organizations: {[(o['id'], o['name']) for o in org]}")
    if not org:
        return lines
    oid = org[0]["id"]
    chans = gql(key, "query($i: ChannelsInput!) { channels(input: $i) { id name service isDisconnected } }",
                {"i": {"organizationId": oid}}).get("channels") or []
    for c in chans:
        lines.append(f"channel {c['id']} {c['service']} {c['name']} disconnected={c['isDisconnected']}")
    b64 = lambda v: base64.b64encode(v.encode()).decode()  # noqa: E731  (TUS Upload-Metadata: key base64value)
    tus = {"Tus-Resumable": "1.0.0", "Upload-Length": str(len(data)),
           "Upload-Metadata": f"organizationId {b64(oid)},filename {b64('probe.mp4')},filetype {b64('video/mp4')}"}
    st, h, txt = _raw("POST", UPLOADS, key, b"", tus)
    lines.append(f"POST uploads -> {st} {[(k, v) for k, v in h.items() if k.lower() in SHOW]} body={txt}")
    loc = next((v for k, v in h.items() if k.lower() == "location"), None)
    if st in (200, 201) and loc:
        url = loc if loc.startswith("http") else "https://uploads.buffer.com" + loc
        st, h, txt = _raw("PATCH", url, key, data, {"Tus-Resumable": "1.0.0", "Upload-Offset": "0",
                                                    "Content-Type": "application/offset+octet-stream"})
        lines.append(f"PATCH -> {st} {[(k, v) for k, v in h.items() if k.lower() in SHOW]} body={txt}")
        st, h, txt = _raw("HEAD", url, key)
        lines.append(f"HEAD -> {st} {[(k, v) for k, v in h.items() if k.lower() in SHOW]}")
    return lines

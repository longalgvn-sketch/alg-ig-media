"""Zernio (free: 2 accounts, API) for the 4th FB Page (anh 18/12 card «Ok Zernio»). Stdlib only.
Step 1 (this file now): `zernioprobe` = diagnostics only, NEVER posts. zernio.com is blocked in the cloud session, so the
GitHub runner reads the public OpenAPI spec and (with ZERNIO_API_KEY) lists connected accounts. The post step is written
only after this output is read (snippets 18/12, CHƯA KIỂM: base https://zernio.com/api, Bearer key, GET /v1/accounts,
POST /v1/posts with publishNow, media via presigned upload).
"""
import json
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

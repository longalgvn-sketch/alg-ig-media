"""dem_tin: tell anh on Telegram how many NEW customer messages/comments arrived, never reading them (anh 18/12).

Project rule: customer DMs are only counted, never read. This tool therefore
- prints/logs/stores only counts, ids-free channel names and JSON *shapes* (field names + value types), never values;
- keeps only a per-channel number + latest timestamp in state (no text, no sender, no ids of people).

Step 1 (this commit): mode `probe` = discovery only on the GitHub runner (zernio.com / buffer.com are blocked in the cloud
session): Zernio OpenAPI inbox paths, Buffer GraphQL type names about comments/messages, and the SHAPE of one inbox call.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zernio_post  # noqa: E402
import buffer_post  # noqa: E402

WORDS = re.compile(r"inbox|comment|message|conversation|unread|notif|engag|review|mention", re.I)
ZBASE = "https://zernio.com/api"


def shape(v, depth=0):
    """Field names and value types only: no value ever leaves this function."""
    if depth > 6:
        return "…"
    if isinstance(v, dict):
        return {k: shape(x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        return [len(v), shape(v[0], depth + 1)] if v else [0]
    return type(v).__name__


def zernio_spec_lines(spec):
    out = []
    for path, ops in (spec.get("paths") or {}).items():
        if not WORDS.search(path):
            continue
        for m, op in ops.items():
            if m not in ("get", "post", "put", "patch", "delete") or not isinstance(op, dict):
                continue
            params = [p.get("name") for p in zernio_post._resolve(spec, op.get("parameters") or []) if isinstance(p, dict)]
            resp = ((op.get("responses") or {}).get("200") or {})
            rs = zernio_post._resolve(spec, ((resp.get("content") or {}).get("application/json") or {}).get("schema") or {})
            desc = (op.get("summary") or op.get("description") or "")[:160].replace("\n", " ")
            out.append(f"{m.upper()} {path} params={params} | {desc}")
            if m == "get":
                out.append("   200=" + json.dumps(_props(rs), ensure_ascii=False)[:1500])
    return out


def _props(s, depth=0):
    if depth > 4 or not isinstance(s, dict):
        return "?"
    if s.get("type") == "array" or "items" in s:
        return [_props(s.get("items") or {}, depth + 1)]
    if s.get("properties"):
        return {k: _props(v, depth + 1) for k, v in s["properties"].items()}
    return s.get("type") or "?"


SCHEMA_Q = "query { __schema { queryType { fields { name args { name } } } types { name } } }"


def probe(env, zget=None, gcall=None):
    lines = []
    st, txt = (zget or zernio_post._get)(zernio_post.SPEC)
    lines.append(f"Zernio openapi.json -> {st}")
    if st == 200:
        try:
            lines += zernio_spec_lines(json.loads(txt))
        except ValueError:
            lines.append("openapi.json not JSON")
    for kname in ("ZERNIO_API_KEY", "ZERNIO_API_KEY_2"):
        key = env.get(kname, "").strip()
        if not key:
            lines.append(f"{kname}: missing")
            continue
        for path in ("/v1/inbox/conversations?limit=1", "/v1/inbox/comments?limit=1"):
            st, txt = (zget or zernio_post._get)(ZBASE + path, key)
            try:
                lines.append(f"{kname} GET {path} -> {st} shape=" + json.dumps(shape(json.loads(txt)))[:1500])
            except ValueError:
                lines.append(f"{kname} GET {path} -> {st} (not JSON)")
    for kname in ("BUFFER_API_KEY", "BUFFER_API_KEY_2"):
        key = env.get(kname, "").strip()
        if not key:
            lines.append(f"{kname}: missing")
            continue
        try:
            sch = buffer_post.gql(key, SCHEMA_Q, call=gcall).get("__schema") or {}
            q = [f"{f['name']}({','.join(a['name'] for a in f.get('args') or [])})" for f in sch["queryType"]["fields"]]
            lines.append(f"{kname} Query fields: {q}")
            lines.append(f"{kname} matching types: {[t['name'] for t in sch['types'] if WORDS.search(t['name'] or '')]}")
        except RuntimeError as e:
            lines.append(f"{kname} schema error: {str(e)[:300]}")
    return lines


def main(mode, env=None):
    env = env if env is not None else os.environ
    if mode == "probe":
        for line in probe(env):
            print(line)
        return 0
    print(f"unknown mode {mode}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "probe"))

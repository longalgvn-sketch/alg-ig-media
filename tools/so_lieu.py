#!/usr/bin/env python3
"""so_lieu.py - weekly per-post numbers (views, likes, followers) so tu_lam makes more of what works (anh 18/12 «ok làm cả 2»).

Counts only: this tool reads NUMBERS about our own posts and channels. It never reads comment or message text
(project rule: customer messages are only counted).

Modes:
  probe   discovery on the runner: Buffer schema around post metrics, Zernio analytics/follower endpoints,
          YouTube channel statistics. Prints field names, value TYPES and HTTP codes only, never values.
One line per finding on stdout. Exit 0.
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import buffer_post  # noqa: E402
import zernio_post  # noqa: E402

METRIC = re.compile(r"metric|statist|insight|analytic|follower|audience|view|impression|reach", re.I)
ZBASE = "https://zernio.com/api"
YT_API = "https://www.googleapis.com/youtube/v3"


def shape(v, depth=0):
    """Field names and value types only: no value ever leaves this function."""
    if depth > 6:
        return "…"
    if isinstance(v, dict):
        return {k: shape(x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        return [len(v), shape(v[0], depth + 1)] if v else [0]
    return type(v).__name__


def _tname(t):
    if not t:
        return "?"
    if t.get("kind") == "NON_NULL":
        return _tname(t.get("ofType")) + "!"
    if t.get("kind") == "LIST":
        return "[" + _tname(t.get("ofType")) + "]"
    return t.get("name") or "?"


def buffer_schema_lines(key, gcall=None, cap=30):
    """Types reachable from Query.aggregatedPostMetrics / posts and from metric-like fields of Post and Channel."""
    lines, todo, seen = [], [], set()
    q = buffer_post.describe(key, "Query", gcall) or {}
    for f in q.get("fields") or []:
        if f["name"] in ("aggregatedPostMetrics", "posts", "post", "channel"):
            args = [(a["name"], _tname(a["type"])) for a in f.get("args") or []]
            lines.append(f"Query.{f['name']}{args} -> {_tname(f['type'])}")
            todo += [buffer_post._base(a["type"]) for a in f.get("args") or []]
            if f["name"] == "aggregatedPostMetrics":
                todo.append(buffer_post._base(f["type"]))
    todo += ["Post", "Channel"]
    while todo and len(seen) < cap:
        n = todo.pop(0)
        if not n or n in seen or n in ("String", "Int", "Float", "Boolean", "ID", "DateTime"):
            continue
        seen.add(n)
        t = buffer_post.describe(key, n, gcall) or {}
        flds = t.get("inputFields") or t.get("fields") or []
        lines.append(f"type {n} ({t.get('kind')}): {[(x['name'], _tname(x['type'])) for x in flds]}"
                     f"{[e['name'] for e in t.get('enumValues') or []] or ''}{[p['name'] for p in t.get('possibleTypes') or []] or ''}")
        for x in flds:
            b = buffer_post._base(x["type"])
            # follow everything below the metrics query; on Post/Channel only metric-like fields
            if n not in ("Post", "Channel") or METRIC.search(x["name"]) or METRIC.search(b or ""):
                todo.append(b)
        todo += [p["name"] for p in t.get("possibleTypes") or []]
    return lines


def zernio_lines(key, zget=None):
    zget = zget or zernio_post._get
    lines = []
    st, txt = zget(zernio_post.SPEC)
    if st == 200:
        try:
            spec = json.loads(txt)
            for path, ops in (spec.get("paths") or {}).items():
                if not METRIC.search(path):
                    continue
                for m, op in ops.items():
                    if isinstance(op, dict) and m in ("get", "post"):
                        ps = [p.get("name") for p in zernio_post._resolve(spec, op.get("parameters") or []) if isinstance(p, dict)]
                        lines.append(f"Zernio {m.upper()} {path} params={ps} | {(op.get('summary') or '')[:120]}")
        except ValueError:
            lines.append("Zernio spec not JSON")
    else:
        lines.append(f"Zernio spec -> {st}")
    if key:
        for path in ("/v1/analytics?limit=1", "/v1/accounts/follower-stats"):
            st, txt = zget(ZBASE + path, key)
            try:
                lines.append(f"Zernio GET {path} -> {st} shape=" + json.dumps(shape(json.loads(txt)))[:1500])
            except ValueError:
                lines.append(f"Zernio GET {path} -> {st} (not JSON)")
    return lines


def youtube_lines(env, call=None):
    if not env.get("YT_REFRESH_TOKEN"):
        return ["YouTube: no YT_REFRESH_TOKEN"]
    import yt_short
    call = call or yt_short.request
    try:
        tok = yt_short.access_token(env, call)
        _, _, r = call("GET", f"{YT_API}/channels?part=statistics&mine=true", None, {"Authorization": f"Bearer {tok}"})
        return ["YouTube channels.statistics shape=" + json.dumps(shape(r))[:800]]
    except RuntimeError as e:
        return [f"YouTube error: {str(e)[:200]}"]


def probe(env, gcall=None, zget=None, ycall=None):
    lines = []
    key = env.get("BUFFER_API_KEY", "").strip()  # both Buffer accounts share one schema (probe 18/12)
    if not key:
        lines.append("BUFFER_API_KEY: missing")
    else:
        try:
            lines += buffer_schema_lines(key, gcall)
        except RuntimeError as e:
            lines.append(f"Buffer error: {str(e)[:300]}")
    lines += zernio_lines(env.get("ZERNIO_API_KEY", "").strip(), zget)
    lines += youtube_lines(env, ycall)
    return lines


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    mode = argv[0] if argv else "probe"
    if mode == "probe":
        for ln in probe(env):
            print(ln)
        return 0
    if mode == "dem":
        print("dem: not built yet (needs probe results)")
        return 0
    print(f"unknown mode {mode}")
    return 2


if __name__ == "__main__":
    sys.exit(main())

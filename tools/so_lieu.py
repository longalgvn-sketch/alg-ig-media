#!/usr/bin/env python3
"""so_lieu.py - weekly per-post numbers (views, likes, followers) so tu_lam makes more of what works (anh 18/12 «ok làm cả 2»).

Counts only: this tool reads NUMBERS about our own posts and channels. It never reads comment or message text
(project rule: customer messages are only counted).

Modes:
  dem     weekly (so-lieu.yml): for every posted queue item 3..60 days old, read its numbers per platform and write
          reels/so_lieu.json = {posts: {item: {kenh, topic, loai, so: {target: {metric: n}}, diem}}, diem_loai: {kenh: {loai: avg}}}.
          tu_lam then picks unused topics of the best-scoring «loai» first (tools/tu_lam.py next_topic).
          Sources (probe on the runner 18/12, ĐÃ KIỂM field names): Buffer GraphQL post(input) { metrics { type value } }
          (types incl. views, reach, impressions, likes, comments, shares, saves, follows), Zernio GET /v1/analytics?postId=, YouTube videos.list part=statistics.
  link    read-only: `link ITEM_ID` prints per channel the scheduler's state and public post link (28/12: a post counts as
          published only after someone opened it on the channel; a link here is not that proof).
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


DEEP_T = "{ kind name ofType { kind name ofType { kind name ofType { kind name } } } }"
FIELDS_Q = "query($n: String!) { __type(name: $n) { name kind inputFields { name type " + DEEP_T + " } fields { name args { name } type " + DEEP_T + " } } }"
# Whole field name only: a loose match took watch time (igReelsVideoViewTotalTime) and profileViews as views (25/12)
VIEW = re.compile(r"(?:^|\.)(?:views?|viewCount|videoViews|impressions|reach|plays)$", re.I)
SCALAR = ("SCALAR", "ENUM")


def _leaf(t):
    while t.get("ofType"):
        t = t["ofType"]
    return t


def _ftype(key, name, gcall):
    return buffer_post.gql(key, FIELDS_Q, {"n": name}, gcall).get("__type") or {}


def _selection(key, tname, gcall, depth=0, only_metric=False):
    """Scalar leaves under tname (3 levels), only metric-like fields at the top of Post. '' when none."""
    if depth > 3:
        return ""
    parts = []
    for f in _ftype(key, tname, gcall).get("fields") or []:
        if f.get("args"):
            continue
        lf = _leaf(f["type"])
        if only_metric and not (METRIC.search(f["name"]) or METRIC.search(lf.get("name") or "")):
            continue
        if lf["kind"] in SCALAR:
            if lf.get("name") in ("Int", "Float") or depth:
                parts.append(f["name"])
        elif lf["kind"] == "OBJECT":
            sub = _selection(key, lf["name"], gcall, depth + 1)
            if sub:
                parts.append(f"{f['name']} {{ {sub} }}")
    return " ".join(parts)


def buffer_post_query(key, gcall=None):
    """(query, input type) to read one post's metrics, built from the live schema; None if nothing metric-like."""
    q = _ftype(key, "Query", gcall)
    f = next((x for x in q.get("fields") or [] if x["name"] == "post"), None)
    if not f:
        return None
    raw = buffer_post.gql(key, "query { __type(name: \"Query\") { fields { name args { name type " + DEEP_T + " } } } }", None, gcall)
    arg = next((a for x in raw["__type"]["fields"] if x["name"] == "post" for a in x["args"] if a["name"] == "input"), None)
    sel = _selection(key, _leaf(f["type"])["name"], gcall, only_metric=True)
    if not arg or not sel:
        return None
    return f"query($i: {_tname(arg['type'])}) {{ post(input: $i) {{ {sel} }} }}"


def numbers(v, prefix=""):
    """Flatten every int/float leaf to {path: n}; strings are dropped (no text is ever kept)."""
    out = {}
    if isinstance(v, dict):
        for k, x in v.items():
            out.update(numbers(x, f"{prefix}{k}." if not isinstance(x, (int, float)) or isinstance(x, bool) else f"{prefix}{k}"))
    elif isinstance(v, list):
        for i, x in enumerate(v[:20]):
            lab = x.get("type") or x.get("name") or x.get("key") if isinstance(x, dict) else None
            if isinstance(lab, str) and isinstance(x.get("value"), (int, float)):  # Buffer PostMetric {type, value}
                out[f"{prefix}{lab}"] = x["value"]
            else:
                out.update(numbers(x, f"{prefix}{i}."))
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        out[prefix.rstrip(".")] = v
    return out


FOLLOW_W = 20  # ý của em: anh's goal is followers, so one new follow counts as 20 views


def diem(so: dict) -> float:
    """One score per post: per platform its best view-like number (else likes+comments+shares), plus 20 x new follows."""
    total = 0.0
    for nums in so.values():
        views = [n for k, n in nums.items() if VIEW.search(k)]
        total += max(views) if views else sum(n for k, n in nums.items() if re.search(r"like|comment|share|save|reaction", k, re.I))
        total += FOLLOW_W * sum(n for k, n in nums.items() if re.search(r"follow", k, re.I) and not re.search(r"rate|percent", k, re.I))
    return total


def followers(env, zget=None, ycall=None):
    """Channel follower totals (numbers only): Zernio /v1/accounts/follower-stats currentFollowers, YouTube subscriberCount."""
    out = {}
    key = env.get("ZERNIO_API_KEY", "").strip()
    if key:
        st, txt = (zget or zernio_post._get)(f"{ZBASE}/v1/accounts/follower-stats", key)
        if st == 200:
            for a in json.loads(txt).get("accounts") or []:
                if isinstance(a.get("currentFollowers"), int):
                    out[f"zernio:{a.get('platform')}:{a.get('_id')}"] = a["currentFollowers"]
    if env.get("YT_REFRESH_TOKEN"):
        import yt_short
        call = ycall or yt_short.request
        try:
            tok = yt_short.access_token(env, call)
            _, _, r = call("GET", f"{YT_API}/channels?part=statistics&mine=true", None, {"Authorization": f"Bearer {tok}"})
            sc = ((r.get("items") or [{}])[0].get("statistics") or {}).get("subscriberCount")
            if str(sc).isdigit():
                out["youtube:alg"] = int(sc)
        except RuntimeError:
            pass
    return out


def targets(item):
    """[(label, how, key-env, post id)] for every platform this item was posted to."""
    out = []
    if item.get("buffer_post_id"):
        out.append((f"buffer:{(item.get('buffer') or {}).get('service', '?')}", "buffer", "BUFFER_API_KEY", item["buffer_post_id"]))
    for t in item.get("kenh_them") or []:
        pid = (item.get("kenh_them_sent") or {}).get(f"{t['via']}:{t.get('channel_id') or t.get('account_id')}")
        if pid:
            out.append((f"{t['via']}:{t['platform']}", t["via"], t.get("key") or ("BUFFER_API_KEY" if t["via"] == "buffer" else "ZERNIO_API_KEY"), pid))
    if item.get("zernio_post_id"):
        out.append((f"zernio:{(item.get('zernio') or {}).get('platform', '?')}", "zernio", "ZERNIO_API_KEY", item["zernio_post_id"]))
    if item.get("youtube_video_id"):
        out.append(("youtube", "youtube", "YT_REFRESH_TOKEN", item["youtube_video_id"]))
    return out


def read_numbers(how, key, pid, env, gcall=None, zget=None, ycall=None, cache=None):
    cache = {} if cache is None else cache
    if how == "buffer":
        if ("q", key) not in cache:
            cache[("q", key)] = buffer_post_query(key, gcall)
        q = cache[("q", key)]
        return numbers(buffer_post.gql(key, q, {"i": {"id": pid}}, gcall).get("post") or {}) if q else {}
    if how == "zernio":
        st, txt = (zget or zernio_post._get)(f"{ZBASE}/v1/analytics?postId={pid}", key)
        if st != 200:
            raise RuntimeError(f"Zernio analytics HTTP {st}")
        return numbers(json.loads(txt))
    if how == "youtube":
        import yt_short
        call = ycall or yt_short.request
        if "yt" not in cache:
            cache["yt"] = yt_short.access_token(env, call)
        _, _, r = call("GET", f"{YT_API}/videos?part=statistics&id={pid}", None, {"Authorization": f"Bearer {cache['yt']}"})
        st = ((r.get("items") or [{}])[0]).get("statistics") or {}
        return {k: int(v) for k, v in st.items() if str(v).isdigit()}
    return {}


def _find(v, name):
    """First non-empty string under `name` anywhere in the answer."""
    for k, x in v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ():
        if k == name and isinstance(x, str) and x:
            return x
        if r := _find(x, name):
            return r
    return None


def read_link(how, key, pid, gcall=None, zget=None):
    """(scheduler state, public post link or None) of one post. Only reads."""
    if how == "youtube":
        return "uploaded", f"https://www.youtube.com/shorts/{pid}"
    if how == "buffer":
        r = buffer_post.gql(key, "query($i: PostInput!) { post(input: $i) { status externalLink } }", {"i": {"id": pid}}, gcall)
        return _find(r, "status"), _find(r, "externalLink")
    st, txt = (zget or zernio_post._get)(f"{ZBASE}/v1/posts/{pid}", key)
    if st != 200:
        raise RuntimeError(f"Zernio posts HTTP {st}")
    r = json.loads(txt)
    return _find(r, "status"), _find(r, "platformPostUrl")


def link_lines(item, env, gcall=None, zget=None):
    out = []
    for label, how, key_env, pid in targets(item):
        try:
            state, link = read_link(how, env.get(key_env, ""), pid, gcall, zget)
            out.append(f"{label}: {state or '?'} {link or 'no link'}")
        except (RuntimeError, ValueError) as e:
            out.append(f"{label}: could not read ({str(e)[:200]})")
    return out


def ledger_topics(root):
    led = json.loads((root / "noi_dung" / "da_dung.json").read_text(encoding="utf-8")).get("used", [])
    by_id = {u["id"]: u for u in led}
    loai = {}
    for p in (root / "noi_dung").glob("*.json"):
        if p.name == "da_dung.json":
            continue
        for t in json.loads(p.read_text(encoding="utf-8")):
            loai[t["id"]] = t.get("loai", "khac")
    return by_id, loai


def run_dem(root, env, today, gcall=None, zget=None, ycall=None):
    import datetime as dt
    by_id, loai = ledger_topics(root)
    out_p = root / "reels" / "so_lieu.json"
    state = json.loads(out_p.read_text(encoding="utf-8")) if out_p.exists() else {"posts": {}}
    errors, cache = [], {}
    for p in sorted((root / "reels" / "queue").glob("*.json")):
        item = json.loads(p.read_text(encoding="utf-8"))
        age = (today - dt.date.fromisoformat(item["publish_date"])).days
        if not 3 <= age <= 60:
            continue
        so = {}
        for label, how, kname, pid in targets(item):
            key = env.get(kname, "").strip()
            if how != "youtube" and not key:
                continue
            try:
                so[label] = read_numbers(how, key, pid, env, gcall, zget, ycall, cache)
            except (RuntimeError, ValueError, KeyError) as e:
                errors.append(f"{item['id']} {label}: {str(e)[:120]}")
        if not so:
            continue
        u = by_id.get(item["id"], {})
        topic = u.get("topic", "")
        state["posts"][item["id"]] = {"kenh": u.get("kenh", "khac"), "topic": topic, "loai": loai.get(topic, "khac"),
                                      "date": item["publish_date"], "so": so, "diem": diem(so)}
    agg = {}
    for v in state["posts"].values():
        agg.setdefault(v["kenh"], {}).setdefault(v["loai"], []).append(v["diem"])
    state["diem_loai"] = {k: {l: round(sum(x) / len(x), 1) for l, x in d.items()} for k, d in agg.items()}
    state["updated"] = today.isoformat()
    out_p.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return state, errors


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    mode = argv[0] if argv else "probe"
    if mode == "probe":
        for ln in probe(env):
            print(ln)
        return 0
    if mode == "dem":
        import datetime as dt
        from pathlib import Path
        today = dt.datetime.now(dt.timezone(dt.timedelta(hours=7))).date()
        root = Path(__file__).resolve().parents[1]
        state, errors = run_dem(root, env, today)
        try:  # channel follower totals per week (numbers only), next to the per-post scores
            f = followers(env)
            if f:
                state.setdefault("nguoi_theo_doi", {})[today.isoformat()] = f
                (root / "reels" / "so_lieu.json").write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        except (RuntimeError, ValueError) as e:
            errors.append(f"followers: {str(e)[:120]}")
        print(json.dumps({"posts": len(state["posts"]), "diem_loai": state["diem_loai"], "followers": state.get("nguoi_theo_doi", {}).get(today.isoformat()), "errors": errors}, ensure_ascii=False))
        return 0
    if mode == "link":
        from pathlib import Path
        name = argv[1] if len(argv) > 1 else ""
        f = Path(__file__).resolve().parents[1] / "reels" / "queue" / f"{name}.json"
        if not re.fullmatch(r"[\w-]+", name) or not f.is_file():
            print("link: give a queue item id")
            return 2
        print("\n".join(link_lines(json.loads(f.read_text(encoding="utf-8")), env)))
        return 0
    print(f"unknown mode {mode}")
    return 2


if __name__ == "__main__":
    sys.exit(main())

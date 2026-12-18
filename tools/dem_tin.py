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


def _tname(t):
    """Type ref -> 'Name!' / '[Name]' text."""
    if not t:
        return "?"
    if t.get("kind") == "NON_NULL":
        return _tname(t.get("ofType")) + "!"
    if t.get("kind") == "LIST":
        return "[" + _tname(t.get("ofType")) + "]"
    return t.get("name") or "?"


def probe2(env, zget=None, gcall=None):
    """Exact Buffer engagement-count types + Zernio unread-count numbers (integers and platform names only)."""
    lines = []
    for kname in ("ZERNIO_API_KEY", "ZERNIO_API_KEY_2"):
        key = env.get(kname, "").strip()
        if not key:
            continue
        st, txt = (zget or zernio_post._get)(ZBASE + "/v1/inbox/unread-count", key)
        try:
            j = json.loads(txt)
            d, m = j.get("data") or {}, j.get("meta") or {}
            lines.append(f"{kname} unread-count -> {st} unread={d.get('unreadConversations')} capped={d.get('capped')} "
                         f"queried={m.get('accountsQueried')} skippedPlatforms={[a.get('platform') for a in m.get('accountsSkipped') or []]}"
                         + ("" if st == 200 else f" err={str(j.get('error') or j.get('message'))[:200]}"))
        except ValueError:
            lines.append(f"{kname} unread-count -> {st} (not JSON)")
        st, txt = (zget or zernio_post._get)(ZBASE + "/v1/accounts", key)
        try:
            lines.append(f"{kname} accounts: {[(a.get('_id') or a.get('id'), a.get('platform')) for a in json.loads(txt).get('accounts') or []]}")
        except (ValueError, AttributeError):
            lines.append(f"{kname} accounts -> {st}")
    key = env.get("BUFFER_API_KEY", "").strip()
    if key:
        try:
            q = buffer_post.describe(key, "Query", gcall) or {}
            todo = []
            for f in q.get("fields") or []:
                if f["name"].startswith("engagement") and "Count" in f["name"]:
                    args = [(a["name"], _tname(a["type"])) for a in f.get("args") or []]
                    lines.append(f"Query.{f['name']}{args} -> {_tname(f['type'])}")
                    todo += [buffer_post._base(a["type"]) for a in f.get("args") or []] + [buffer_post._base(f["type"])]
            seen = set()
            while todo:
                n = todo.pop(0)
                if not n or n in seen or len(seen) > 25:
                    continue
                seen.add(n)
                t = buffer_post.describe(key, n, gcall) or {}
                flds = t.get("inputFields") or t.get("fields") or []
                lines.append(f"type {n} ({t.get('kind')}): {[(x['name'], _tname(x['type'])) for x in flds]}"
                             f"{[e['name'] for e in t.get('enumValues') or []] or ''}{[p['name'] for p in t.get('possibleTypes') or []] or ''}")
                todo += [buffer_post._base(x["type"]) for x in flds] + [p["name"] for p in t.get("possibleTypes") or []]
        except RuntimeError as e:
            lines.append(f"Buffer describe error: {str(e)[:300]}")
    return lines


DEEP_T = "{ kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name } } } } }"
FIELDS_Q = "query($n: String!) { __type(name: $n) { name kind fields { name type " + DEEP_T + " } } }"
SCALARS = {"SCALAR", "ENUM"}


def _leaf(t):
    while t.get("ofType"):
        t = t["ofType"]
    return t


def count_selection(key, gcall=None):
    """Selection set for one element of EngagementCountsByChannelIdsResponse.counts: its scalar fields only."""
    resp = buffer_post.gql(key, FIELDS_Q, {"n": "EngagementCountsByChannelIdsResponse"}, gcall)["__type"]
    el = _leaf(next(f for f in resp["fields"] if f["name"] == "counts")["type"])
    if el["kind"] in SCALARS:
        return el["name"], ""
    et = buffer_post.gql(key, FIELDS_Q, {"n": el["name"]}, gcall)["__type"]
    return el["name"], " ".join(f["name"] for f in et["fields"] if _leaf(f["type"])["kind"] in SCALARS)


def probe3(env, gcall=None):
    """Call engagementCountsByChannelIds for every channel: channel ids/services and integers only."""
    lines = []
    for kname in ("BUFFER_API_KEY", "BUFFER_API_KEY_2"):
        key = env.get(kname, "").strip()
        if not key:
            continue
        try:
            oid = buffer_post.organization_id(key, gcall)
            chans = buffer_post.gql(key, "query($i: ChannelsInput!) { channels(input: $i) { id name service } }",
                                    {"i": {"organizationId": oid}}, gcall).get("channels") or []
            lines.append(f"{kname} channels: {[(c['id'], c['service'], c['name']) for c in chans]}")
            ename, sel = count_selection(key, gcall)
            lines.append(f"{kname} counts element {ename}: {sel or '(scalar)'}")
            q = ("query($i: EngagementCountsByChannelIdsInput!) { engagementCountsByChannelIds(input: $i) { counts"
                 + (" { " + sel + " }" if sel else "") + " } }")
            for et in ("comment", "directMessage", "mention"):
                for status in (None, "unreplied"):
                    inp = {"organizationId": oid, "channelIds": [c["id"] for c in chans], "engagementType": et}
                    if status:
                        inp["filters"] = {"status": status}
                    try:
                        r = buffer_post.gql(key, q, {"i": inp}, gcall)
                        lines.append(f"  {et} status={status}: {json.dumps(r)[:800]}")
                    except RuntimeError as e:
                        lines.append(f"  {et} status={status}: error {str(e)[:300]}")
        except (RuntimeError, KeyError, StopIteration) as e:
            lines.append(f"{kname} error: {str(e)[:300]}")
    return lines


def main(mode, env=None):
    env = env if env is not None else os.environ
    if mode == "probe3":
        for line in probe3(env):
            print(line)
        return 0
    if mode == "probe2":
        for line in probe2(env):
            print(line)
        return 0
    if mode == "probe":
        for line in probe(env):
            print(line)
        return 0
    print(f"unknown mode {mode}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "probe"))

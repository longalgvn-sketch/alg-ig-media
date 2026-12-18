"""zernioprobe: reads spec + accounts only, never posts, never leaks the key."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import zernio_post  # noqa: E402

SPEC = {"servers": [{"url": "https://zernio.com/api"}], "components": {"schemas": {"P": {"type": "object", "properties": {"content": {"type": "string"}}}}},
        "paths": {"/v1/posts": {"post": {"requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/P"}}}}}},
                  "/v1/media/presign": {"post": {}}, "/v1/other": {"get": {}}}}


def test_probe_reads_spec_and_accounts_only():
    calls = []

    def get(url, key=None):
        calls.append((url, key))
        return (200, json.dumps(SPEC)) if url.endswith("openapi.json") else (200, '{"accounts": []}')
    lines = zernio_post.probe("zkey-SECRET", get)
    assert [u for u, _ in calls] == [zernio_post.SPEC, zernio_post.BASE + "/v1/accounts"]
    txt = "\n".join(lines)
    assert "POST /v1/posts" in txt and '"content"' in txt and "/v1/media/presign" in txt and "/v1/other" not in txt
    assert "zkey-SECRET" not in txt
    assert "not set" in zernio_post.probe(None, get)[-1]


def test_workflow_passes_key():
    wf = (ROOT / ".github" / "workflows" / "ig-reel.yml").read_text()
    assert "secrets.ZERNIO_API_KEY" in wf and "zernioprobe" in wf


import ig_reel  # noqa: E402

ITEM = {"id": "z1", "video_url": "https://raw.githubusercontent.com/a/b/main/z.mp4", "caption": "AI setup. Giọng đọc AI.",
        "publish_date": "2000-01-01", "status": "approved", "approved": True, "is_ai_generated": True,
        "instagram": False, "zernio": {"account_id": "acc1", "platform": "facebook"}}
ENV = {"ZERNIO_API_KEY": "zkey-SECRET"}


def test_block_and_body():
    assert zernio_post.check_block(ITEM) == [] and ig_reel.check_item(ITEM) == []
    assert zernio_post.check_block({**ITEM, "zernio": {"account_id": "a", "platform": "instagram"}})
    b = zernio_post.post_body(ITEM)
    assert b["publishNow"] is True and b["mediaItems"] == [{"type": "video", "url": ITEM["video_url"]}]
    assert b["platforms"] == [{"platform": "facebook", "accountId": "acc1",
                               "platformSpecificData": {"contentType": "reel", "isAiGenerated": True}}]


def test_publish_uses_idempotency_and_fails_closed():
    seen, said = [], []

    def ok(url, key, body, idem):
        seen.append(idem)
        assert key == "zkey-SECRET"
        return 201, '{"post": {"_id": "p1"}}'
    it = dict(ITEM)
    assert zernio_post.publish(it, ENV, said.append, ok) == 0
    assert it["zernio_status"] == "sent" and it["zernio_post_id"] == "p1" and seen == ["alg-z1"]
    it = dict(ITEM)
    assert zernio_post.publish(it, ENV, said.append, lambda *a: (400, '{"error": "bad"}')) == 1 and zernio_post.pending(it)
    assert zernio_post.publish(dict(ITEM), {}, said.append, ok) == 1
    assert not any("zkey-SECRET" in s for s in said)


SPEC_OK = {"paths": {"/v1/posts": {"post": {"parameters": [{"name": "Idempotency-Key"}], "requestBody": {"content": {"application/json": {"schema": {
    "properties": {"mediaItems": {}, "publishNow": {}, "platforms": {"items": {"properties": {"accountId": {}, "platformSpecificData": {}}}}}}}}}}}},
    "components": {"schemas": {"FacebookPlatformData": {"properties": {"contentType": {"enum": ["story", "reel"]}, "isAiGenerated": {}}}}}}


def test_check_requires_fields_and_lists_accounts():
    def get(url, key=None):
        if url.endswith("openapi.json"):
            return 200, json.dumps(SPEC_OK)
        return 200, '{"accounts": [{"_id": "acc1", "platform": "facebook", "displayName": "AI Page"}]}'
    ok, lines = zernio_post.check("zkey-SECRET", get)
    assert ok and any("account acc1 facebook AI Page" in ln for ln in lines)
    bad = json.loads(json.dumps(SPEC_OK))
    del bad["paths"]["/v1/posts"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]["publishNow"]
    ok, lines = zernio_post.check(None, lambda u, k=None: (200, json.dumps(bad)))
    assert not ok and any("publishNow" in ln for ln in lines)


def test_preview_line():
    t = ig_reel.preview_caption(ITEM, False, has_zernio=True)
    assert "Zernio → Page Facebook: gửi lúc 9h" in t and "huỷ Zernio" in t

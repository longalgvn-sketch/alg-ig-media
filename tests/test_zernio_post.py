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

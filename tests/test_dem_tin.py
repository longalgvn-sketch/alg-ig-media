import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import dem_tin  # noqa: E402

SECRET = "Hello I want a quote for 500 parts"


def test_shape_never_leaks_values():
    s = json.dumps(dem_tin.shape({"data": [{"text": SECRET, "from": {"name": "Bob"}, "unread": 3}]}))
    assert SECRET not in s and "Bob" not in s and "3" not in s.replace("[1", "")


def test_probe_prints_shapes_only():
    def zget(url, key=None):
        if "openapi" in url:
            return 200, json.dumps({"paths": {"/v1/inbox/conversations": {"get": {"summary": "List"}}}})
        return 200, json.dumps({"conversations": [{"lastMessage": SECRET}]})
    out = "\n".join(dem_tin.probe({"ZERNIO_API_KEY": "k"}, zget=zget))
    assert "/v1/inbox/conversations" in out and SECRET not in out

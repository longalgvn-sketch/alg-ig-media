import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import so_lieu  # noqa: E402


def test_shape_hides_values():
    s = so_lieu.shape({"views": 123, "text": "secret comment", "items": [{"a": 1.5}]})
    assert s == {"views": "int", "text": "str", "items": [1, {"a": "float"}]}
    assert "secret" not in json.dumps(s) and "123" not in json.dumps(s)


def test_probe_prints_no_values():
    def gcall(q, v):
        if v and v.get("n") == "Query":
            return {"__type": {"fields": [{"name": "aggregatedPostMetrics", "args": [{"name": "input", "type": {"kind": "NON_NULL", "ofType": {"kind": "INPUT_OBJECT", "name": "AggIn"}}}],
                                           "type": {"kind": "OBJECT", "name": "AggOut"}}]}}
        n = (v or {}).get("n")
        return {"__type": {"kind": "OBJECT", "fields": [{"name": "views", "type": {"kind": "SCALAR", "name": "Int"}}] if n else []}}

    def zget(url, key=None):
        return (200, json.dumps({"paths": {"/v1/analytics": {"get": {"summary": "Post analytics"}}}})) if key is None \
            else (200, json.dumps({"views": 999, "caption": "hello buyer"}))

    out = "\n".join(so_lieu.probe({"BUFFER_API_KEY": "k", "ZERNIO_API_KEY": "z"}, gcall=gcall, zget=zget))
    assert "aggregatedPostMetrics" in out and "AggOut" in out and "/v1/analytics" in out
    assert "999" not in out and "hello buyer" not in out

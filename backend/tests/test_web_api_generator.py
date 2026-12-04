def test_v2_operations_only_and_referenced_components(monkeypatch):
    import sys
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from generate_web_api_types import render
    ref = {"$ref": "#/components/schemas/M"}
    op = {"get": {"responses": {"200": {"content": {"application/json": {"schema": ref}}}}}}
    spec = {"paths": {"/api/old": op, "/api/v2/one": op}, "components": {"schemas": {"M": {"type": "integer"}}}}
    first = render(spec)
    assert "export type M = number" in first and '"200": M' in first
    assert "/api/old" not in first and render(spec) == first


def test_multipart_blob(monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from generate_web_api_types import web_type
    assert web_type({"type": "array", "items": {"type": "string", "format": "binary"}}) == "Array<Blob>"

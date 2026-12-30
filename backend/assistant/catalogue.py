"""OpenAPI extensions shared by route declarations and the assistant."""

from .route_policy import classify


def expanded(schema, defs):
    if isinstance(schema, list):
        return [expanded(v, defs) for v in schema]
    if not isinstance(schema, dict):
        return schema
    if "$ref" in schema:
        return expanded(defs[schema["$ref"].split("/")[-1]], defs)
    return {k: expanded(v, defs) for k, v in schema.items() if k != "$defs"}


def policy(risk, body=None, role="member", upload=None):
    meta = {
        "x-assistant": {"risk": risk, "role": role, "approval": risk == "destructive"}
    }
    if upload:
        binary = {"type": "string", "format": "binary"}
        fields = {upload: binary}
        if upload == "files":
            fields = {
                "files": {"type": "array", "items": binary},
                "relativePaths": {"type": "array", "items": {"type": "string"}},
                "label": {"type": "string"},
            }
        meta["requestBody"] = {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": [upload],
                        "properties": fields,
                    }
                }
            },
        }
    if body:
        schema = body.model_json_schema()
        meta["requestBody"] = {
            "required": True,
            "content": {
                "application/json": {
                    "schema": expanded(schema, schema.get("$defs", {}))
                }
            },
        }
    return meta


def operation_coverage(spec):
    from backend.api.v2.access import ROUTES

    for path, methods in spec["paths"].items():
        if path != "/api/v2" and not path.startswith("/api/v2/"):
            continue
        for method, op in methods.items():
            if method not in {"get", "post", "put", "patch", "delete", "head", "options", "trace"}:
                continue
            declared = op["x-assistant"]
            name = op["operationId"].split("_api_v2_")[0]
            coverage = dict(classify(name, path, declared, method), action=ROUTES.get(name))
            if name == "patch_project":
                from backend.api.v2.access import PATCH_MANAGED_FIELDS
                coverage["reason"] = ", ".join(sorted(PATCH_MANAGED_FIELDS)) + " 변경은 담당자 권한이 필요합니다."
            yield name, method, path, op, coverage


def catalogue(spec):
    entries = {}
    defs = spec.get("components", {}).get("schemas", {})
    for name, method, path, op, policy in operation_coverage(spec):
        if not policy["exposed"]:
            continue
        if name in entries:
            raise ValueError(name)
        schema = {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        }
        for p in op.get("parameters", []):
            if p["in"] in ("query", "path"):
                field = expanded(p["schema"], defs)
                if "description" in p:
                    field["description"] = p["description"]
                schema["properties"][p["name"]] = field
                if p.get("required"):
                    schema["required"].append(p["name"])
        request = op.get("requestBody", {})
        content = request.get("content", {})
        if "application/json" in content:
            schema["properties"]["body"] = expanded(
                content["application/json"]["schema"], defs
            )
            if name == "patch_project":
                # No page offers it on a project that exists, so there is no card for it either.
                schema["properties"]["body"]["properties"].pop("variant")
            if request.get("required"):
                schema["required"].append("body")
        if "multipart/form-data" in content:
            schema["properties"]["handle"] = {
                "type": "string",
                "pattern": "^[a-f0-9]{32}$",
                "description": "Server-side upload handle for this operation.",
            }
            schema["required"].append("handle")
        if name == "import_labels":
            from backend.api.v2.label_exchange import LabelImport

            options = LabelImport.model_json_schema()
            # The upload stage may only preview. Applying the prepared token
            # is a separate tool with a human approval card.
            for field in ("previewToken", "folder"):
                options["properties"].pop(field)
            schema["properties"]["options"] = options
        if name == "review_action":
            # The page reports the scale at which a person saw the photo; no card can state it for them.
            schema["properties"]["body"]["properties"].pop("reducedScale")
        entries[name] = dict(
            policy, path=path, method=method.upper(), schema=schema, id=op["operationId"]
        )
    return entries

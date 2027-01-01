"""The human-only card must be complete for the whole live catalogue, not just the current examples."""

from copy import deepcopy
import json
import re

from fastapi import HTTPException
import pytest

from backend.assistant import approval_values, card_names, settings_preview
from backend.assistant.approval_labels import display
from backend.assistant.catalogue import catalogue
from backend.assistant.route_policy import APPROVAL_FIELDS
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_crosscheck_security_2026_12_17 import two_classes
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


def shape(schema):
    return next((s for s in schema.get("anyOf", ()) if s.get("type") != "null"), schema)


def fill(schema):
    """Use *all* request fields, even optional ones, and more than one element per list."""
    spec = shape(schema)
    if spec.get("enum"):
        return spec["enum"][-1]
    if spec.get("type") == "object":
        if isinstance(spec.get("additionalProperties"), dict):
            return {"종류 가": fill(spec["additionalProperties"]), "종류 나": fill(spec["additionalProperties"])}
        return {k: fill(v) for k, v in spec["properties"].items()}
    if spec.get("type") == "array":
        if "prefixItems" in spec:
            return [fill(s) for s in spec["prefixItems"]]
        return [fill(spec["items"]), fill(spec["items"])]
    return {"number": .41, "integer": 17, "string": "지정한 값", "boolean": not spec.get("default")}[spec["type"]]


def leaves(schema, value, path="", key=""):
    spec = shape(schema)
    if isinstance(value, dict):
        for field, v in value.items():
            if field in spec.get("properties", {}):
                child = spec["properties"][field]
                yield from leaves(child, v, f"{path}.{field}".lstrip("."), field)
            else:
                yield from leaves(spec["additionalProperties"], v, f"{path}[{json.dumps(field, ensure_ascii=False)}]", key)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            child = spec["prefixItems"][i] if "prefixItems" in spec else spec["items"]
            yield from leaves(child, item, f"{path}[{i}]", key)
    else:
        yield path, key, spec, value


def test_every_write_binds_each_displayed_value_to_the_dispatched_payload(server):  # noqa: F811
    """A missing row, stale value or new unlabelled field anywhere in the request must fail."""
    app, _ = server
    entries = catalogue(app.openapi())
    tools = {k: e for k, e in entries.items() if e["approval"]}
    # The catalogue includes tools registered when the project routes are installed.
    from backend.assistant.approval_loss import LOSS

    assert tools.keys() == APPROVAL_FIELDS.keys() == LOSS.keys()
    # These routes have no assistant card. They remain direct even with a concurrency guard.
    direct = {
        "set_acceleration": {"body.expectedRuntime", "body.expectedCheckId"},
        "stop_unseen": {"body.runId"},
        "update_user": {"body.expected_display_name"},
        "set_upgrade_reference": {"body.expectedRunId"},
        "set_copy_retention": {"body.expectedDays", "body.expectedDaysSource"},
        "set_backup_keep": {"body.expectedCount", "body.expectedCountSource"},
        "resume_inference_key": {"expectedError"},
        "confirm_output_folder": {"expectedDirectory"},
    }
    assert not direct.keys() & tools.keys()
    assert {k: v for k, v in approval_values._PRECONDITIONS.items() if k not in tools} == direct
    for tool, entry in tools.items():
        schema = entry["schema"]
        args = fill(schema)
        expected = deepcopy(args)
        target = {}
        if tool in settings_preview.SETTINGS:
            requested = dict(args["body"])
            previous = requested.pop("expected", requested.copy())
            target = {"previousSettings": previous, "requestedSettings": requested, "nextSettings": requested}
            if tool == "field_settings":
                expected["body"]["expected"] = previous
            elif tool == "review_settings":   # compared before the card is shown; the write is bound by the project's revision
                del expected["body"]["expected"]
        if tool == "review_inspection":
            target["review"] = {k: args["body"][k] for k in ("revision", "policyRevision")}
        review = approval_values.ReviewedWrite.prepare(tool, schema, args, target)
        card = review.fields
        event = {"type": "approval", "tool": tool, "writeValues": card}
        review.check(tool, expected, event)
        assert card["tool"] == tool
        rows = {row["path"]: row for row in card["rows"]}
        assert len(rows) == card["count"] == len(card["rows"])
        required = set()
        guards = approval_values._PRECONDITIONS.get(tool, set())
        for path, key, spec, value in leaves(schema, expected):
            if any(path == g or path.startswith(g + ".") or path.startswith(g + "[") for g in guards):
                assert path not in rows
                continue
            required.add(path)
            assert path in rows, (tool, path)
            row = rows[path]
            if kind := card_names.kind(tool, key):   # a thing with a name: the number is only in the technical details
                assert (row["id"], row["value"]) == (value, card_names.unknown(kind)), (tool, path)
                continue
            assert row["label"] and row["value"] == display(key, value, spec), (tool, path)
            if "default" in spec:
                assert row.get("defaultValue") == display(key, spec["default"], spec), (tool, path)
        assert required == rows.keys(), (tool, required ^ rows.keys())
        for row in card["rows"]:
            original = row["value"]
            row["value"] = original + " 변경"
            with pytest.raises(HTTPException, match=approval_values.CHANGED):
                review.check(tool, expected, event)
            row["value"] = original
        for lost in ("writeValues", "tool", "type"):
            with pytest.raises(HTTPException, match=approval_values.CHANGED):
                review.check(tool, expected, {k: v for k, v in event.items() if k != lost})
        for key in expected:
            changed = dict(expected)
            del changed[key]
            with pytest.raises(HTTPException, match=approval_values.CHANGED):
                review.check(tool, changed, event)


@pytest.mark.parametrize("tool", ["set_recipe", "audit_enhancement"])
def test_recipe_values_follow_the_selected_methods_defaults(server, tool):  # noqa: F811
    from backend.api.v2 import enhancement

    app, _ = server
    schema = catalogue(app.openapi())[tool]["schema"]
    path = "body.recipe." if tool == "set_recipe" else "body."

    def preview(method, options):
        recipe = {"name": "작업 설정", "method": method, **options}
        args = {"project_id": "p"}
        if tool == "set_recipe":
            args["body"] = {"recipe": recipe}
        else:
            args.update(model_id="model", body=recipe)
        actual = approval_values.canonical_body(tool, args)
        review = approval_values.ReviewedWrite.prepare(tool, schema, actual, {})
        event = {"type": "approval", "tool": tool, "writeValues": review.fields}
        review.check(tool, actual, event)
        return {row["path"]: row for row in review.fields["rows"]}

    for entry in enhancement.catalogue()["models"]:
        method = entry["model"]
        if entry["parameterScope"] != "recipe":
            continue
        supplied = {"referenceGrid": [100] * 9} if method == "flat_field" else {}
        rows = preview(method, supplied)
        saved = enhancement.EnhancementRecipe(name="작업 설정", method=method, **supplied).resolved()
        for key, value in {**entry["defaults"], "scale": saved["scale"]}.items():
            assert saved[key] == value
            assert rows[path + key]["value"] == rows[path + key]["defaultValue"] == display(key, value, {})
    for method, key, requested, default in (
        ("denoise", "strength", 6, 4), ("sharpen", "strength", 1.5, .5),
        ("illumination", "gamma", 1.2, .7), ("bicubic", "scale", 3, 2),
    ):
        row = preview(method, {key: requested})[path + key]
        assert row["value"] == str(requested)
        assert row["defaultValue"] == str(default)
        standard = preview(method, {key: None})[path + key]
        assert standard["value"] == standard["defaultValue"] == str(default)


def test_approved_recipe_matches_the_saved_method_and_can_be_cleared(session):  # noqa: F811
    _, client = session
    project = client.post(API, json={"name": "검사 전처리"}).json()["id"]
    url = f"{API}/{project}/enhancement/recipe"
    recipe = {"name": "경계 확인", "method": "sharpen", "strength": 1.5}
    rid, _ = start_journey(session, "강도 1.5로 선명화 전처리를 설정한 뒤 해제하십시오.", [
        ("set_enhancement_recipe", dict(project_id=project, body={"recipe": recipe})),
        ("set_enhancement_recipe", dict(project_id=project, body={"recipe": None})),
        ("final", {"text": "설정을 확인하십시오."}),
    ], project=project)
    card = wait(client, rid, "approval")["events"][-1]
    assert client.get(url).json()["recipe"] is None
    rows = {row["path"]: row for row in card["writeValues"]["rows"]}
    assert rows["body.recipe.strength"]["defaultValue"] == "0.5"
    assert rows["body.recipe.sigma"]["defaultValue"] == "1"
    respond(client, rid, "approval", card, approve=True)
    clear = wait(client, rid, "approval")["events"][-1]
    stored = client.get(url).json()["recipe"]
    assert stored == {**recipe, "sigma": 1, "scale": 1, "version": 1}
    for key in ("name", "strength", "sigma", "scale"):
        assert rows["body.recipe." + key]["value"] == display(key, stored[key], {})
    assert rows["body.recipe.method"]["value"] == "선명화"
    assert next(row for row in clear["writeValues"]["rows"] if row["path"] == "body.recipe")["value"] == "없음"
    respond(client, rid, "approval", clear, approve=True)
    wait(client, rid, "done")
    assert client.get(url).json()["recipe"] is None


def test_nested_write_cannot_gain_hide_or_change_an_option(server):  # noqa: F811
    app, _ = server
    schema = catalogue(app.openapi())["start_training"]["schema"]
    args = {"project_id": "p", "body": {"advanced": {"epochs": 7, "pretrained": False}, "candidateBudget": 2}}
    review = approval_values.ReviewedWrite.prepare("start_training", schema, args, {})
    event = {"type": "approval", "tool": "start_training", "writeValues": review.fields}
    rows = {row["path"]: row for row in review.fields["rows"]}
    assert rows["body.advanced.epochs"]["value"] == "7"
    assert rows["body.advanced.pretrained"]["value"] == "사용 안 함"
    assert rows["body.candidateBudget"]["defaultValue"] == "1"
    assert rows["body.candidateBudget"]["value"] == "2"
    assert rows["body.speed"]["defaultValue"] == rows["body.speed"]["value"] == "빠르게"
    assert rows["body.confirmations"]["defaultValue"] == rows["body.confirmations"]["value"] == "없음"
    for replacement in (True, 0, None):
        changed = deepcopy(args)
        changed["body"]["advanced"]["pretrained"] = replacement
        with pytest.raises(HTTPException, match=approval_values.CHANGED):
            review.check("start_training", changed, event)
    changed = deepcopy(args)
    changed["body"]["advanced"]["futureOption"] = True
    with pytest.raises(HTTPException, match=approval_values.UNAVAILABLE):
        approval_values.ReviewedWrite.prepare("start_training", schema, changed, {})
    review.fields["rows"].pop()
    with pytest.raises(HTTPException, match=approval_values.CHANGED):
        review.check("start_training", args, event)


@pytest.mark.parametrize("mutation", ["none", "missing-card", "missing-value", "changed-value", "changed-call"])
def test_only_the_snapshot_with_the_exact_values_shown_can_reach_storage(session, monkeypatch, mutation):  # noqa: F811
    app, client = session
    runtime = app.state.assistant
    invoke = runtime.invoke
    dispatched = []

    async def interfere(run, name, args):
        if name == "create_snapshot":
            event = run["pending_event"]
            if mutation == "missing-card":
                del event["writeValues"]
            elif mutation == "missing-value":
                event["writeValues"]["rows"].pop()
            elif mutation == "changed-value":
                event["writeValues"]["rows"][-1]["value"] = "다른 메모"
            elif mutation == "changed-call":
                args["body"]["note"] = "다른 메모"
            try:
                return await invoke(run, name, args)
            finally:
                dispatched.append(bool(run.get("operation_requested")))
        return await invoke(run, name, args)

    monkeypatch.setattr(runtime, "invoke", interfere)
    project, _, _ = two_classes(session)
    path = f"{API}/{project}/snapshots"
    rid, _ = start_journey(session, "교대 전 자료 시점을 저장해 주십시오.", [
        ("create_snapshot", dict(project_id=project, body={"name": "  교대   전 ", "note": "첫  점검"})),
        ("final", {"text": "마쳤습니다."}),
    ], project=project)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    values = card["writeValues"]
    assert values["tool"] == "create_snapshot" and values["count"] == 3
    assert {row["path"]: row.get("id", row["value"]) for row in values["rows"]} == {
        "project_id": project, "body.name": "교대 전", "body.note": "첫 점검"}
    assert not client.get(path).json()["items"]
    respond(client, rid, "approval", card, approve=True)
    end = wait(client, rid, "done", "failed")
    saved = client.get(path).json()["items"]
    assert dispatched == [mutation == "none"]
    if mutation == "none":
        assert end["state"] == "done"
        assert [(item["name"], item["note"]) for item in saved] == [("교대 전", "첫 점검")]
    else:
        assert end["state"] == "failed"
        assert end["events"][-1]["status"] == 412
        assert not saved


@pytest.mark.parametrize("change", ["rename", "delete", "decline", "concurrent"])
def test_empty_label_approval_is_about_that_label_and_protects_the_reviewed_revision(session, monkeypatch, change):  # noqa: F811
    from backend.api.v2 import routes, store
    from backend.tests.test_crosscheck_security_2026_12_17 import labels

    _, client = session
    project, before, _ = two_classes(session)
    path = f"{API}/{project}"
    client.post(path + "/labels", json={"name": "A/표면"}).raise_for_status()
    rename = change in {"rename", "concurrent"}
    tool = "rename_label" if rename else "delete_label"
    args = dict(project_id=project, label="a/표면")
    if rename:
        args["body"] = {"name": "B/표면"}
    prompt = "A/표면 이름표를 B/표면으로 바꾸십시오." if rename else "A/표면 이름표를 삭제하십시오."
    rid, _ = start_journey(session, prompt, [(tool, args), ("final", {"text": "마쳤습니다."})], project=project)
    card = wait(client, rid, "approval", "failed")["events"][-1]
    assert card["type"] == "approval"
    assert card["target"]["label"] == "A/표면"
    assert card["target"]["writeChange"]["lines"] == (
        ["이름표 이름 · ‘A/표면’ → ‘B/표면’", "이름표가 바뀌는 사진 0장"] if rename else
        ["빈 이름표 ‘A/표면’을 삭제합니다.", "이 이름표를 쓰는 사진은 0장입니다. 사진은 삭제하지 않습니다."])
    assert next(r for r in card["writeValues"]["rows"] if r["path"] == "label")["value"] == "A/표면"
    assert "A/표면" in client.get(path).json()["labels"]
    if change == "concurrent":
        original = routes._rename_label

        def concurrent(request, selected, label, name):
            with store.transaction(selected) as state:
                state["labels"].append("추가 이름표")
            return original(request, selected, label, name)

        monkeypatch.setattr(routes, "_rename_label", concurrent)
    respond(client, rid, "approval", card, approve=change != "decline")
    end = wait(client, rid, "done", "failed")
    current = client.get(path).json()["labels"]
    assert labels(client, project) == before
    assert ("A/표면" in current) == (change in {"decline", "concurrent"})
    assert ("B/표면" in current) == (change == "rename")
    if change == "concurrent":
        assert "추가 이름표" in current
        assert end["state"] == "failed" and end["events"][-1]["status"] == 412
    elif change != "decline":
        assert end["state"] == "done"


def test_used_label_cannot_reach_deletion_approval(session):  # noqa: F811
    from backend.tests.test_crosscheck_security_2026_12_17 import labels

    _, client = session
    project, before, _ = two_classes(session)
    rid, _ = start_journey(session, "불량 이름표를 삭제하십시오.", [
        ("delete_label", dict(project_id=project, label="불량")),
    ], project=project)
    view = wait(client, rid, "approval", "failed")
    assert view["state"] == "failed" and view["events"][-1]["reason"] == "assistant_label_in_use"
    assert not any(event["type"] == "approval" for event in view["events"])
    assert labels(client, project) == before


def defaulted_objects(schema, path=""):
    """Every object in a request schema with a field that has a default, by path with [] for list items."""
    spec = shape(schema)
    if spec.get("type") == "object":
        fields = {k for k, v in spec.get("properties", {}).items() if "default" in shape(v) or "default" in v}
        if fields:
            yield path, fields
        for k, v in spec.get("properties", {}).items():
            yield from defaulted_objects(v, f"{path}.{k}" if path else k)
        if isinstance(spec.get("additionalProperties"), dict):
            yield from defaulted_objects(spec["additionalProperties"], path + "[]")
    elif spec.get("type") == "array" and isinstance(spec.get("items"), dict):
        yield from defaulted_objects(spec["items"], path + "[]")


def objects_at(value, path):
    """The request objects at a path with [] for list items."""
    if not path:
        yield value
        return
    head, _, rest = path.partition(".")
    name, many = (head[:-2], True) if head.endswith("[]") else (head, False)
    child = value.get(name) if isinstance(value, dict) else None
    for item in (child if many and isinstance(child, list) else [child]):
        if isinstance(item, dict):
            yield from objects_at(item, rest)


def test_a_left_out_field_shows_a_default_only_where_the_route_stores_it(server):  # noqa: F811
    """A partial update keeps a left-out value, so its schema default must never appear on the card.

    Each object with a default must be reviewed into exactly one list. A new nested field with a default
    fails here until someone checks what its route stores for a left-out value.
    """
    app, _ = server
    entries = catalogue(app.openapi())
    partial, applied = approval_values.PARTIAL_UPDATES, approval_values.APPLIED_DEFAULTS
    seen = set()
    for tool, entry in entries.items():
        if not entry["approval"]:
            continue
        guards = approval_values._PRECONDITIONS.get(tool, set())
        for path, fields in defaulted_objects(entry["schema"]):
            fields = {f for f in fields if (f"{path}.{f}" if path else f) not in guards}
            if not fields or path in guards:
                continue
            seen.add((tool, path))
            kinds = (path in partial.get(tool, ()), path in applied.get(tool, ()))
            assert kinds in {(True, False), (False, True)}, (tool, path, "classify in approval_values")
            args = fill(entry["schema"])
            for obj in objects_at(args, path):
                for field in fields:
                    obj.pop(field, None)
            target = {}
            if tool in settings_preview.SETTINGS:
                requested = dict(args["body"])
                previous = requested.pop("expected", requested.copy())
                target = {"previousSettings": previous, "requestedSettings": requested, "nextSettings": requested}
            if tool == "review_inspection":
                target["review"] = {k: args["body"][k] for k in ("revision", "policyRevision")}
            rows = approval_values.ReviewedWrite.prepare(tool, entry["schema"], args, target).fields["rows"]
            shown = {}
            for row in rows:
                shown.setdefault(re.sub(r"\[\d+\]", "[]", row["path"]), []).append(row)
            for field in fields:
                location = f"{path}.{field}" if path else field
                if kinds[0]:
                    assert location not in shown, (tool, location, "a left-out value is kept, not defaulted")
                else:
                    assert location in shown, (tool, location, "the stored default must be shown")
                    # A value nobody asked for must not read as a change from the default.
                    for row in shown[location]:
                        assert row.get("defaultValue", row["value"]) == row["value"], (tool, location, row)
    listed = {(tool, path) for tool, paths in applied.items() for path in paths}
    listed |= {("patch_project", "body.fieldSettings")}
    assert listed <= seen, listed - seen

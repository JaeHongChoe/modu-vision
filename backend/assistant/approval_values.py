"""Bind the operator's card to the final request, including values nested inside lists and maps.

Every argument is bound, including concurrency checks. Credentials and preconditions are not settings
and must never be copied to the user-visible field list. The list belongs to the operator's event only:
it is never part of the provider's result, prompt or history.
"""

from dataclasses import dataclass
import hashlib
import json
import math
import re

from fastapi import HTTPException
from pydantic import ValidationError

from . import card_names, settings_preview
from .approval_labels import FIELDS, display


# Objects that a route applies as a partial update. A field left out keeps its stored value, so its
# schema default is not what will be stored and must never be shown. Paths use [] for list items.
PARTIAL_UPDATES = {
    "patch_project": frozenset({"body", "body.fieldSettings"}),
    **{name: frozenset({"body"}) for name in settings_preview.SETTINGS},
}
# Objects whose left-out fields take the schema default when the route stores or uses the request.
# Each entry was checked against its route. Every object with a default must be in exactly one of the two
# lists (test_assistant_write_values), so a new nested field cannot bring back a default the route ignores.
APPLIED_DEFAULTS = {
    "apply_photo_info": frozenset({"body.selection.filter", "body.lot", "body.camera", "body.taken"}),
    "assign_photos": frozenset({"", "body.selection.filter"}),
    # The part statement is made on the review screen only; the card shows that this decision has none.
    "confirm_line": frozenset({"body"}),
    "create_project": frozenset({"body"}),
    "create_reader": frozenset({"body"}),
    "create_smart_proposal": frozenset({"body"}),
    "delete_photos": frozenset({"body"}),
    "exclude_photos": frozenset({"body.filter"}),
    "fine_tune": frozenset({"body"}),
    "generate_synthetic_preview": frozenset({"body", "body.options"}),
    "import_labels_folder": frozenset({"body"}),
    "import_staged_labels": frozenset({"body"}),
    "paired_training": frozenset({"body", "body.degradation"}),
    "patch_photo": frozenset({"body"}),
    "put_region_draft": frozenset({"body.draft"}),
    "review_action": frozenset({"body"}),
    "review_prelabel": frozenset({"body"}),
    "search_models": frozenset({"body", "body.candidates[].synthesis"}),
    "send_candidate": frozenset({"body"}),
    "start_training": frozenset({"body", "body.advanced.synthesis", "body.restoration", "body.restoration.degradation"}),
    "start_watch": frozenset({"body"}),
}

UNAVAILABLE = "실행할 값을 모두 확인할 수 없습니다. 설정과 대상을 확인한 뒤 다시 요청하십시오."
CHANGED = "승인한 값과 실행할 값이 달라 작업하지 않았습니다. 내용을 다시 확인하십시오."

# Exact locations, not a filter by field name. An OCR rule's 'expected' is a stored value, for example.
_PRECONDITIONS = {
    "delete_inspection": {"expectedReviewCount"},
    "update_user": {"body.expected_display_name"},
    "set_upgrade_reference": {"body.expectedRunId"},
    "set_copy_retention": {"body.expectedDays", "body.expectedDaysSource"},
    "set_backup_keep": {"body.expectedCount", "body.expectedCountSource"},
    "resume_inference_key": {"expectedError"},
    "watch_control": {"expectedStop"},
    "confirm_output_folder": {"expectedDirectory"},
    "stop_unseen": {"body.runId"},
    "set_acceleration": {"body.expectedRuntime", "body.expectedCheckId"},
    "delete_model": {"expectedName", "expectedNote"},
    "delete_project": {"expectedName", "expectedPhotos", "expectedExcluded", "expectedModels", "expectedHolds",
                       "expectedUndeliveredCorrections", "expectedCorrectionIds"},
    "set_recipe": {"body.expectedRecipe"},
    "purge_excluded": {"body.revisions"},
    "restore_photos": {"body.revisions"},
    "delete_photo": {"revision"},
    "field_settings": {"body.expected"},
    "confirm_line": {"body.expectedClaim", "body.revision"},
    "send_candidate": {"body.decisionRevision"},
    "freeze_holdout": {"body.decisionRevisions"},
    "drift_thresholds": {"body.revision"},
    "review_action": {"body.expectedClaim"},
    "delete_photos": {"body.revisions", "body.duplicateChecks"},
    "patch_photo": {"body.expectedNormal", "body.revision", "body.expectedGroupKey"},
    "bulk_move": {"body.expectedNormal", "body.revisions"},
    "put_annotation": {"body.revision"},
    "anomaly_auto_ok": {"body.expectedRegionRevision"},
    "patch_project": {"body.expectedName", "body.expectedVariant", "body.expectedDirectionEnabled", "body.fieldSettings.expected"},
    "activate_model": {"body.expectedActiveModelId", "body.expectedNormalRevision", "body.expectedRegionRevision"},
    "review_prelabel": {"body.revision", "body.photoVersion"},
    "reevaluate": {"expectedRegionRevision"},
    "inspect_uploaded": {"handle"},
    "review_region": {"body.evidenceHash", "body.expectedDecision"},
    # ``override`` says only that something is recorded on the photo already. From a reader who is not told that a first
    # opinion waits (``access.plain_reader``) it would be the one line that tells it.
    "review_inspection": {"body.revision", "body.policyRevision", "body.override"},
    "undo_inspection": {"revision", "policyRevision", "records"},
    "delete_region_draft": {"revision"},
    "inspect_folder": {"body.folderMark"},
    "copy_inspection": {"body.folderMark"},
    "start_watch": {"body.folderMark", "body.copyToMark"},
    "import_labels_folder": {"body.expectedNormalLabel", "body.previewToken", "body.folderMark"},
    "import_staged_labels": {"body.expectedNormalLabel", "body.previewToken", "body.folderMark"},
    "accept": {"body.revision"},
    "exclude_photos": {"body.revisions", "body.selectionRevision"},
    "apply_photo_info": {"body.selection.selectionRevision", "body.expectedInfo", "body.expectedOverwritten"},
    "assign_photos": {"body.selection.selectionRevision", "body.expectedAssigned"},
    "describe_model": {"body.expectedName", "body.expectedNote"},
    "put_region_draft": {"body.revision"},
    "import_photos": {"expectedNormalLabel", "handle"},
}
_ABSENT = object()
# Decisions that record how long the photo was on screen. The screen measures it, never the tool.
SCREEN_MEASURED = frozenset({"review_inspection", "confirm_line", "review_action"})


def _encoded(value):
    try:
        return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    except (ValueError, TypeError, OverflowError):
        raise HTTPException(422, UNAVAILABLE) from None


def _concrete(schema):
    # The catalogue has expanded references. Optional properties use a union with null.
    variants = [s for s in schema.get("anyOf", []) if s.get("type") != "null"]
    return {**schema, **variants[0]} if len(variants) == 1 else schema


def _default(name, path, schema, task, known):
    if path in known:
        return known[path]
    if path in ("body.missRateTarget", "body.targetReviewShare", "body.reviewThreshold"):
        from backend.api.v2.verdict import DEFAULT_REVIEW_THRESHOLD
        return {"body.missRateTarget": .05, "body.targetReviewShare": .10,
                "body.reviewThreshold": None if task == "anomaly" else DEFAULT_REVIEW_THRESHOLD}[path]
    if name in {"create_project", "patch_project"} and path in ("body.variant", "body.normalLabel"):
        return None
    if name == "review_settings" and path == "body.secondCheckPercent":
        return 0
    if name == "set_access" and path == "body.defaultRole":
        return "viewer"
    if path in {"body.fieldAuditPercent", "body.fieldSettings.fieldAuditPercent",
                "body.goodOnlyStartingMode", "body.fieldSettings.goodOnlyStartingMode"}:
        from backend.api.v2.field_evidence import DEFAULT_AUDIT_PERCENT, DEFAULT_GOOD_ONLY_MODE
        return DEFAULT_AUDIT_PERCENT if path.endswith(".fieldAuditPercent") else DEFAULT_GOOD_ONLY_MODE
    if name == "set_retention" and path == "body.keepRecentModels":
        return None
    return schema.get("default", _ABSENT)


def _rows(name, schema, args, task, known=None, names=None, stored=None):
    """Traverse the schema *and* the actual request. An unlabelled or undeclared value blocks approval.

    ``known``: defaults that depend on the project, by path, as the route itself works them out. ``names``: what the pages
    call the things that the call names by a number (``card_names``). The number stays in ``id``, for the technical details.
    ``stored``: the values in force now, by path, of a call that changes settings."""
    protected = _PRECONDITIONS.get(name, ())
    rows = []

    def walk(spec, data, path, title, key, optional=False):
        if path in protected:
            return
        spec = _concrete(spec)
        kind = spec.get("type")
        if kind == "object" and isinstance(data, dict):
            props = spec.get("properties", {})
            dynamic = spec.get("additionalProperties")
            supplied = dict(data)
            if ((name == "set_recipe" and path == "body.recipe")
                    or (name == "audit_enhancement" and path == "body")):
                # The JSON schema alone cannot express defaults that vary by method. The
                # resolved scale also applies to methods for which the caller cannot set it.
                from backend.api.v2.enhancement_options import default_scale, recipe_defaults

                try:
                    defaults = recipe_defaults(data["method"])
                    defaults["scale"] = default_scale(data["method"])
                    props = {**props, **{field: {**props[field], "default": value}
                                         for field, value in defaults.items() if value is not None}}
                except (KeyError, TypeError):
                    raise HTTPException(422, UNAVAILABLE) from None
            if re.sub(r"\[\d+\]", "[]", path) not in PARTIAL_UPDATES.get(name, ()):
                for field, child in props.items():
                    if "default" in child:
                        supplied.setdefault(field, child["default"])
            # Keep project, target and requested values in a stable order, even if the provider
            # happened to append the project number after a long list of files.
            ordered = [field for field in props if field in supplied]
            ordered.extend(field for field in supplied if field not in props)
            for field in ordered:
                value = supplied[field]
                location = f"{path}.{field}" if path else field
                if location in protected:
                    continue
                if field in props:
                    child, label = props[field], FIELDS.get(field)
                    if field == "body" and not path:
                        walk(child, value, location, "", field)
                        continue
                    if not label:
                        raise HTTPException(422, UNAVAILABLE)
                    walk(child, value, location, f"{title} · {label}" if title else label, field,
                         field not in spec.get("required", ()))
                elif isinstance(dynamic, dict) and not props:
                    walk(dynamic, value, f"{path}[{json.dumps(field, ensure_ascii=False)}]", f"{title} · ‘{field}’", key)
                else:
                    raise HTTPException(422, UNAVAILABLE)
            if supplied or path in ("", "body"):
                return
        elif kind == "array" and isinstance(data, list) and data:
            fixed = spec.get("prefixItems", [])
            for i, value in enumerate(data):
                item = fixed[i] if i < len(fixed) else spec.get("items")
                if not isinstance(item, dict):
                    raise HTTPException(422, UNAVAILABLE)
                label = f"{title} {i + 1}"
                if name in {"create_reader", "put_region_draft"} and key == "box":
                    if len(data) != 4:
                        raise HTTPException(422, UNAVAILABLE)
                    edge = ("왼쪽", "위", "오른쪽", "아래")[i]
                    label = f"{title} · {edge}(픽셀)"
                walk(item, value, f"{path}[{i}]", label, key)
            return
        elif isinstance(data, (list, dict)) and not (kind == "array" and data == []):
            raise HTTPException(422, UNAVAILABLE)
        elif data is not None and (
            (kind == "boolean" and type(data) is not bool)
            or (kind == "integer" and type(data) is not int)
            or (kind == "number" and (type(data) not in (int, float)
                                      or (type(data) is float and not math.isfinite(data))))
            or (kind == "string" and not isinstance(data, str))
            or (kind in {"array", "object"} and data != [])
        ):
            raise HTTPException(422, UNAVAILABLE)
        default = _default(name, path, spec, task, known or {})
        what = card_names.kind(name, key)
        def shown(value):
            if what and isinstance(value, str) and value:
                return (names or {}).get((what, value)) or card_names.unknown(what)
            # An empty list or object reads the same whether it was sent or is the default.
            return "없음" if value in ([], {}) else display(key, value, spec)

        if name in {"create_project", "patch_project"} and data is None and default is not _ABSENT:
            data = default  # an explicit null returns a project setting to its default
        row = {"path": path, "label": title, "value": shown(data)}
        if what and isinstance(data, str) and data:
            row["id"] = data
        elif key in card_names.TECHNICAL:
            row["technical"] = True
        if stored and path in stored:
            now = stored[path]
            row["storedValue"] = shown(default if now is None and default is not _ABSENT else now)
        if default is not _ABSENT:
            row["defaultValue"] = shown(default)
        elif (optional and data is not None and any(s.get("type") == "null" for s in spec.get("anyOf", ()))
              and name in {"start_training", "search_models", "start_prelabel", "create_reader", "put_region_draft", "set_recipe",
                           "generate_synthetic_preview", "fine_tune", "paired_training", "start_watch"}):
            # Training may choose a value at run time. The product default here is no manual override.
            row["defaultValue"] = "직접 지정하지 않음"
        rows.append(row)

    walk(schema, args, "", "", "")
    return rows


def _wire_args(name, args, target):
    """The same protocol fields that settings_preview and decision_preview put on the outgoing call."""
    if name in settings_preview.SETTINGS:
        return {**args, "body": settings_preview.write_options(name, target)["json"]}
    if name == "review_inspection":
        review = target["review"]
        return {**args, "body": {**args["body"], "revision": review["revision"],
                                 "policyRevision": review["policyRevision"]}}
    return args


def canonical_body(name, args):
    """Apply the destination's normalization before both the approval and the call."""
    body = args.get("body")
    if not isinstance(body, dict):
        return args
    values = dict(body)
    if name in SCREEN_MEASURED:
        # Only the person approving the decision supplies the elapsed time.
        values.pop("visibleMs", None)
    elif name in {"patch_project", "patch_photo", "bulk_move"}:
        # The number of missed defects is what a person confirms after reading it on the page (R145, R148).
        values.pop("unsettledMisses", None)
    elif name == "review_prelabel":
        from backend.api.v2.prelabel import PrelabelReview

        try:
            review = PrelabelReview.model_validate(values, strict=True)
            if review.action == "edit_accept":
                # The editor's temporary ID is replaced by the proposal ID when saved.
                review.box.id = review.proposalId
            values = review.model_dump(mode="json", exclude_none=True)
            # Labelling time is measured by the labelling screen. The tool has nothing to report.
            values.pop("activeMs", None)
        except ValidationError:
            raise HTTPException(422, UNAVAILABLE) from None
    elif name in {"put_region_draft", "create_reader"}:
        from backend.api.v2.ocr_family import Reader
        from backend.api.v2.region_drafts import RegionDraftUpdate

        model = Reader if name == "create_reader" else RegionDraftUpdate
        # The destination's default_factory lists do not have JSON Schema defaults. These
        # omitted values can clear the operator's existing answers on a whole-draft write.
        try:
            values = model.model_validate_json(_encoded(values), strict=True).model_dump(mode="json")
        except ValidationError:
            raise HTTPException(422, UNAVAILABLE) from None
    elif name == "audit_enhancement" or (name == "set_recipe" and values.get("recipe") is not None):
        from backend.api.v2.enhancement_options import EnhancementRecipe

        raw = values if name == "audit_enhancement" else values["recipe"]
        try:
            recipe = EnhancementRecipe.model_validate(raw).model_dump(exclude_none=True)
        except ValidationError:
            raise HTTPException(422, UNAVAILABLE) from None
        if name == "audit_enhancement":
            values = recipe
        else:
            values["recipe"] = recipe
    elif name in {"apply_photo_info", "assign_photos", "exclude_photos", "restore_photos", "purge_excluded"}:
        from backend.api.v2 import photo_tags, photo_work
        from backend.api.v2.errors import ApiV2Error

        schema = {"apply_photo_info": photo_tags.PhotoInfoChange, "assign_photos": photo_work.PhotoAssign,
                  "exclude_photos": photo_work.ExcludeSelection}.get(name, photo_work.PhotoIds)
        try:
            values = schema.model_validate(values, strict=True).model_dump(exclude_unset=True)
            selection = values.get("selection") or values
            if selection.get("ids"):
                selection["ids"] = list(dict.fromkeys(selection["ids"]))
            for key in ("addTags", "removeTags"):
                if key in values:
                    tags = {}
                    for raw in values[key]:
                        tag, folded = photo_tags.clean_tag(raw)
                        tags.setdefault(folded, tag)
                    values[key] = list(tags.values())
            for key in ("camera", "lot", "taken"):
                field = values.get(key)
                if field and field.get("mode") == "set":
                    raw = field.get("value")
                    field["value"] = (photo_tags.parse_taken(raw) if key == "taken"
                                      else photo_tags.clean_text(raw, "카메라" if key == "camera" else "LOT"))
                    if not field["value"]:
                        raise HTTPException(422, UNAVAILABLE)
                elif field:
                    field.pop("value", None)
        except (ApiV2Error, ValidationError):
            raise HTTPException(422, UNAVAILABLE) from None
    elif name == "create_snapshot":
        for key in ("name", "note"):
            if isinstance(values.get(key), str):
                values[key] = " ".join(values[key].split())
    elif name in {"create_label", "rename_label", "patch_project", "describe_model"}:
        for key in ("name", "note") if name == "describe_model" else ("name",):
            if isinstance(values.get(key), str):
                values[key] = values[key].strip()
    return {**args, "body": values}


def _card(name, schema, args, target, task, known=None, names=None):
    if name == "create_project":
        task = args["body"].get("task", "classification")
    if name in settings_preview.SETTINGS:
        # Partial edits retain the previous values of omitted fields, not their schema defaults.
        args = {**args, "body": target["nextSettings"]}
    previous = dict(target.get("previousSettings") or target.get("previousProject") or {})
    fields = previous.pop("fieldSettings", None) or {}
    stored = {**{"body." + key: value for key, value in previous.items()},
              **{"body.fieldSettings." + key: value for key, value in fields.items()}}
    rows = _rows(name, schema, args, task, known, names, stored)
    return {"tool": name, "count": len(rows), "rows": rows}


@dataclass(frozen=True)
class ReviewedWrite:
    tool: str
    fields: dict
    digest: bytes

    @classmethod
    def prepare(cls, name, schema, args, target, task=None, known=None, names=None):
        payload = _wire_args(name, args, target)
        fields = _card(name, schema, payload, target, task, known, names)
        return cls(name, fields, hashlib.sha256(_encoded([name, payload, fields])).digest())

    def check(self, name, payload, event):
        """Called inside the existing write guards, after the last request transformation."""
        if (not event or event.get("type") != "approval" or event.get("tool") != name
                or self.digest != hashlib.sha256(_encoded([name, payload, event.get("writeValues")])).digest()):
            raise HTTPException(412, CHANGED)

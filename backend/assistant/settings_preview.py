"""Review the setting values an assistant request will actually apply."""

import asyncio
import json
import math
from contextlib import contextmanager

from fastapi import HTTPException, Request
from pydantic import ValidationError

from . import own_page

SETTINGS = {
    "field_settings": "/review/field-settings",
    "review_settings": "/review/settings",
    "drift_thresholds": "/drift?days=1",
    "set_retention": "/retention",
}
UNAVAILABLE = "적용할 설정을 확인할 수 없습니다. 화면에서 항목과 값을 확인한 뒤 다시 요청하십시오."


WAITING = "두 사람 확인을 기다리는 판정"


# Every project setting that decides how easily a part passes, and whether ``after`` makes it easier than ``before``. A
# card stores the other direction only: the easier one is a person's act on the setting's own page (AD-14).
# ``reviewThreshold`` and ``normalLabel`` need the model and its evaluation: api.check_pass_rule. The start of a model
# that was trained with good photos only is refused by the server on every page (exception_policy).
EASIER = {
    "missRateTarget": lambda before, after: after > before,
    "targetReviewShare": lambda before, after: after < before,
    "secondCheckPercent": lambda before, after: after < before,
    "secondCheckBlind": lambda before, after: before and not after,
    "partCheckAllowed": lambda before, after: after and not before,
    "fieldAuditPercent": lambda before, after: after < before,
    "fieldPendingHours": lambda before, after: after > before,
    "reviewRate": lambda before, after: after > before,
    "passToFailRate": lambda before, after: after > before,
    "inputRelativeChange": lambda before, after: after > before,
}
RESET = {"missRateTarget": .05, "targetReviewShare": .10}   # what null returns to
SECOND_CHECK = {"secondCheckPercent", "secondCheckBlind", "partCheckAllowed"}


def refuse_easier(before, after):
    """``before``: the values in force. ``after``: the values that the request would store."""
    from backend.api.v2 import approval_revision

    easier = [key for key, looser in EASIER.items() if key in after and key in before
              and looser(before[key], RESET[key] if after[key] is None else after[key])]
    if not easier:
        return
    watch = {"reviewRate", "passToFailRate", "inputRelativeChange"}
    screen = (own_page.DRIFT if watch.intersection(easier) else
              own_page.SECOND_CHECK if SECOND_CHECK.intersection(easier) else own_page.PASS_TARGETS)
    names = ["driftThresholds" if key in watch else key for key in easier]
    raise own_page.easier_setting([approval_revision.FIELDS[key] for key in dict.fromkeys(names)], screen)


def changed(name, before=None, after=None):
    from backend.api.v2 import approval_revision

    labels = {"review_settings": "두 사람 확인", "field_settings": "현장 표본 확인 설정",
              "set_retention": "최근 모델 보관 수", "drift_thresholds": "변화 감지 기준"}
    names = [approval_revision.FIELDS[key] for key in (before or {})
             if key in approval_revision.FIELDS and before[key] != after.get(key)]
    return approval_revision.message(names or [labels[name]])


def _schema(name):
    from backend.api.v2.drift import Thresholds
    from backend.api.v2.lifecycle import RetentionSettings
    from backend.api.v2.review_queue import FieldSettings, Settings

    return {"field_settings": FieldSettings, "review_settings": Settings,
            "drift_thresholds": Thresholds, "set_retention": RetentionSettings}[name]


def _checked(schema, values, *, complete=False):
    fields = schema.model_fields
    if (not isinstance(values, dict) or not values or not fields.keys() >= values.keys()
            or (complete and fields.keys() != values.keys())
            or any(isinstance(value, float) and not math.isfinite(value) for value in values.values())):
        raise HTTPException(422, UNAVAILABLE)
    try:
        checked = schema.model_validate(values, strict=True).model_dump(exclude_unset=True)
    except (ValidationError, OverflowError):
        raise HTTPException(422, UNAVAILABLE) from None
    if any(isinstance(value, float) and not math.isfinite(value) for value in checked.values()):
        raise HTTPException(422, UNAVAILABLE)
    return checked


def request_settings(name, body):
    schema = _schema(name)
    values = dict(body)
    target = {}
    if name == "field_settings":
        expected = values.pop("expected", None)
        if expected is not None:
            target["expectedSettings"] = _checked(schema, expected, complete=True)
    if name == "review_settings":
        from backend.api.v2.errors import ApiV2Error
        from backend.api.v2.review_queue import SettingsRead, require_check_value

        # Only what is named changes, and what the caller says it read has to stand (``preview_settings``).
        expected = values.pop("expected", None)
        if None in values.values() or isinstance(expected, dict) and None in expected.values():
            raise HTTPException(422, UNAVAILABLE)
        if expected is not None:
            target["expectedSettings"] = _checked(SettingsRead, expected)
        target["requestedSettings"] = _checked(SettingsRead, values)
        try:
            require_check_value(target["requestedSettings"].get("secondCheckPercent", 0))
        except ApiV2Error as exc:  # as the route: off or every pass, before a card is shown
            raise HTTPException(exc.status, exc.message) from None
        return target
    target["requestedSettings"] = _checked(schema, values)
    if name == "drift_thresholds":
        if "revision" not in values or len(values) < 2:
            raise HTTPException(422, UNAVAILABLE)
        # A partial edit keeps omitted limits. Never silently substitute schema defaults.
        target["defaultedThresholds"] = []
    return target


async def current(run, base, name):
    response = await run["client"].get(base + SETTINGS[name])
    if not response.is_success:
        raise HTTPException(response.status_code, "현재 설정을 읽지 못했습니다.")
    schema = _schema(name)
    payload = response.json()
    if name == "drift_thresholds" and isinstance(payload, dict):
        payload = payload.get("thresholds")
    if not isinstance(payload, dict):
        raise HTTPException(422, UNAVAILABLE)
    return _checked(schema, {key: payload[key] for key in schema.model_fields if key in payload}, complete=True)


def waiting_checks(core, user, project_id, percent=None, state=None):
    """Decisions that wait for their second person now, whoever made them, by the definition of the decision records.
    ``waitingChecks``: inspected photos, which wait while the check is on and no longer once it is off, and photo labels,
    which are drawn again with the new setting. ``checkChange``: those of the inspected photos whose original is gone,
    so no screen can show them; the decisions that turning the check on would newly send to a second person; line
    records, which keep waiting whatever the setting becomes."""
    from contextlib import closing

    from backend.api.v2 import decision_records, photo_pages, read_form, review_queue

    app = {"type": "http", "app": core}
    project = core.state.context_registry.local_project(project_id, Request({**app, "state": {"team_actor": user}}))
    # The queue leaves out what the reader decided. The setting concerns everybody's decisions, so read it as nobody.
    everyone = Request({**app, "state": {"team_actor": {"id": "", "username": "", "administrator": True}}})
    with read_form.collecting(), photo_pages.connection(project) as db:
        if state is None:
            state = photo_pages.metadata(db)[0]
            state = dict(state, photos=photo_pages.records(db, "photos"))
        records = decision_records.second_check_counts(project, state, percent)
        with closing(review_queue.entries(project, state, everyone, catalog=db)) as queue:
            labels = sum(item["kind"] == "second" and item.get("source") != "inspection" for item in queue)
    return {"waitingChecks": {"inspections": records.pop("waiting"), "labels": labels}, "checkChange": records}


def _sample_scope(task, variant):
    if task == "anomaly":
        return "anomaly"
    if task == "classification" and variant != "goodbad":
        return "sorting"
    if task in ("classification", "detection", "segmentation"):
        return "inspection"
    if task in ("text_reading", "image_enhancement"):
        return "stored"
    raise HTTPException(422, UNAVAILABLE)


async def preview_settings(run, base, name, target, project):
    previous = await current(run, base, name)
    expected = target.get("expectedSettings", {})
    if any(previous[key] != value for key, value in expected.items()):
        raise HTTPException(412, changed(name, expected, previous))
    preview = {"previousSettings": previous, "nextSettings": {**previous, **target["requestedSettings"]}}
    if name == "drift_thresholds":
        requested = target["requestedSettings"]
        if requested["revision"] != previous["revision"]:
            raise HTTPException(412, changed(name))
        schema = _schema(name)
        preview["nextSettings"] = schema(**previous).applying(schema(**requested)).model_dump()
    # The operating sample floor uses the higher of the two percentages.
    if name == "field_settings":
        preview["sampleScope"] = _sample_scope(project.get("task"), run.get("project_settings", {}).get("variant"))
        preview["otherSamplePercent"] = (await current(run, base, "review_settings"))["secondCheckPercent"]
    elif name == "review_settings":
        preview["otherSamplePercent"] = (await current(run, base, "field_settings"))["fieldAuditPercent"]
        preview.update(await asyncio.to_thread(
            run["check_waiting"], run["project"], preview["nextSettings"]["secondCheckPercent"]))
        waiting = preview["waitingChecks"]["inspections"]
        if waiting and not preview["nextSettings"]["secondCheckPercent"]:
            raise own_page.second_check_off(waiting)   # each of them would be a pass from then on (R148)
    refuse_easier(previous, preview["nextSettings"])
    return preview


def write_options(name, target):
    previous = target["previousSettings"]
    body = dict(target["requestedSettings"])
    headers = {}
    if name == "field_settings":
        body["expected"] = previous
    elif name == "set_retention":
        headers["X-Modu-Retention-Previous"] = json.dumps(previous["keepRecentModels"])
    return {"json": body, "headers": headers}


# These routes replace a stored value without comparing it with what the approver saw.
STATE_WRITES = {"activate_model", "describe_model", "patch_photo", "review_action", "set_recipe"}


@contextmanager
def guard_update(name, project_id, revision, waiting=None, count=None, percent=None):
    """Carry the reviewed revision into the local ASGI transaction, so a change after the last check is kept.

    ``waiting``: the decisions that the card of ``review_settings`` said were waiting or would start to wait at
    ``percent``; ``count`` counts them again.
    Decisions are saved under the same project lock, so none can start to wait between this check and the write."""
    if name not in SETTINGS and name not in STATE_WRITES:
        yield
        return
    from backend.api.v2 import approval_revision, store
    from backend.api.v2.errors import ApiV2Error

    if not revision:
        raise HTTPException(412, changed(name) if name in SETTINGS else approval_revision.message([]))

    def check(project, state):
        current_revision = approval_revision.revision(state)
        if project.get("id") != project_id or current_revision != revision:
            names = approval_revision.changed(revision, current_revision)
            raise ApiV2Error(412, "revision_changed", approval_revision.message(names or ["프로젝트"]))
        if waiting is not None and count(project_id, percent, state) != waiting:
            raise ApiV2Error(412, "revision_changed", approval_revision.message([WAITING]))

    token = store.check_before_update.set(check)
    try:
        yield
    finally:
        store.check_before_update.reset(token)


@contextmanager
def guard_default(name, reviewed, read):
    """A reset stores no number: the criterion becomes the model's own. The number that the card showed is compared
    with it once more under the project lock, before the change is stored."""
    if name != "patch_project" or not reviewed:
        yield
        return
    from backend.api.v2 import approval_revision, store
    from backend.api.v2.errors import ApiV2Error

    known, changes = reviewed
    checked = []

    def check(project, state):
        if checked:
            return  # the same request may store twice; the approval is for its first change
        if read(project["id"], changes, state) != known["body.reviewThreshold"]:
            raise ApiV2Error(412, "revision_changed",
                             approval_revision.message([approval_revision.FIELDS["review_threshold"]]))
        checked.append(True)

    token = store.check_before_update.set(check)
    try:
        yield
    finally:
        store.check_before_update.reset(token)

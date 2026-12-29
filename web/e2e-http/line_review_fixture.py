"""Record line photos the model left to a person, so the line review screen can be opened on the real backend.

The keyed line endpoint needs the team server; this writes the same decision records `record_line` writes for it.
Arguments: projects folder, project id, number of photos and, optionally, the number of records whose photo
was not kept (a line pass taken back after the decision it followed changed) and the number of records whose
kept photo can no longer be read (its stored bytes are damaged afterwards; these carry the line key that sent
them) and the number of records whose
photo is not proven to show their part (every second one of these was kept without its photo) and the number of
records without a photo that another person rejected. Prints the decision ids in arrival order: the photos, the records without a photo, the damaged ones, the unproven ones, the rejected ones.
"""
import hashlib
import json
import sys
from uuid import uuid4

from backend.api.v2 import carried, decision_records, line_inference, store
from backend.tests.line_photos import damage
from backend.tests.test_api_v2 import png

from .evaluation_charts_fixture import project_of


def policy():
    """What a scored answer was judged by. The line never stored an empty one."""
    return dict(automaticPassSuspended=False)


def record(project, item, data=None):
    """Keep an answer that was given before: no line waits for it."""
    line_inference.record_line(project, item, data=data, wait_limit=None, deadline=None, answering=False,
                               region_revision=line_inference._region_revision(store.metadata(project)[0]))


def seed(project_dir, project_id, count, without_photo=0, damaged=0, unproven=0, rejected=0):
    project = project_of(project_dir, project_id)
    with store.transaction(project) as state:
        # A line answers with a model of the project: a catalogue without one reads as settings that are lost, and no
        # pass is shown as one then.
        if "line-model" not in state["jobs"]:
            store.add_job(state, "line-model", "training", last_state="done")
    ids = []
    for i in range(count):
        data = png(40 + i * 30, i)
        decision = uuid4().hex
        record(project, dict(
            decisionId=decision, source="api", project=project_id, time=f"2026-02-01T00:00:0{i}+00:00",
            modelId="line-model", modelVersion=None, policyVersion=None, name=f"line-review-{i}.png",
            photoHash=hashlib.sha256(data).hexdigest(), overrideHistory=[], policy=policy(), regions=[],
            reasons=["low_confidence"], verdict="재검", fieldScoreValid=True, modelVerdict="REVIEW"), data=data)
        ids.append(decision)
    for i in range(without_photo):
        decision = uuid4().hex
        at = f"2026-02-01T00:01:0{i}+00:00"
        record(project, dict(
            decisionId=decision, source="api", project=project_id, time=at, modelId="line-model",
            modelVersion=None, policyVersion=None, name=f"line-part-{i}.png", partId=f"PART-{i}",
            photoHash=hashlib.sha256(png(20 + i, 7)).hexdigest(), overrideHistory=[], policy=policy(), regions=[],
            reasons=["source_decision_changed"], verdict="재검",
            sourceDecisionChanged=dict(reason="source_decision_changed", at=at, carriedDecision=dict(
                sourceRun="earlier-inspection", decision="OK", reviewer="earlier-reviewer", reviewedAt=at))))
        ids.append(decision)
    for i in range(damaged):
        data = png(60 + i, 11)
        digest = hashlib.sha256(data).hexdigest()
        decision = uuid4().hex
        record(project, dict(
            decisionId=decision, source="api", project=project_id, time=f"2026-02-01T00:02:0{i}+00:00",
            modelId="line-model", modelVersion=None, policyVersion=None, name=f"line-damaged-{i}.png",
            partId=f"DAMAGED-{i}", lineKey=dict(id=f"{i:032x}", name=f"검사 라인 {i + 1}"),
            photoHash=digest, overrideHistory=[], policy=policy(), regions=[],
            reasons=["low_confidence"], verdict="재검", fieldScoreValid=True, modelVerdict="REVIEW"), data=data)
        damage(project, digest, b"damaged")
        ids.append(decision)
    for i in range(unproven):
        data = png(80 + i, 13)
        decision = uuid4().hex
        kept = i % 2 == 0
        at = f"2026-02-01T00:03:0{i}+00:00"
        changed = {} if kept else dict(sourceDecisionChanged=dict(reason="source_decision_changed", at=at, carriedDecision=dict(
            sourceRun="earlier-inspection", decision="OK", reviewer="earlier-reviewer", reviewedAt=at)))
        record(project, dict(
            decisionId=decision, source="api", project=project_id, time=at, **changed,
            modelId="line-model", modelVersion=None, policyVersion=None, name=f"line-unproven-{i}.png",
            photoHash=hashlib.sha256(data).hexdigest(), overrideHistory=[], policy=policy(), regions=[], capture="unproven",
            reasons=["low_confidence"], verdict="재검", fieldScoreValid=True, modelVerdict="REVIEW"), data=data if kept else None)
        ids.append(decision)
    for i in range(rejected):
        decision = uuid4().hex
        record(project, dict(
            decisionId=decision, source="api", project=project_id, time=f"2026-02-01T00:04:0{i}+00:00", modelId="line-model",
            modelVersion=None, policyVersion=None, name=f"line-rejected-{i}.png", partId=f"REJECTED-{i}",
            photoHash=hashlib.sha256(png(30 + i, 17)).hexdigest(), overrideHistory=[], policy=policy(), regions=[],
            reasons=["source_decision_changed"], verdict="재검",
            sourceDecisionChanged=dict(reason="source_decision_changed", at=f"2026-02-01T00:04:0{i}+00:00", carriedDecision=dict(
                sourceRun="earlier-inspection", decision="OK", reviewer="earlier-reviewer", reviewedAt="2026-02-01T00:00:00+00:00"))))
        with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
            db.execute("begin immediate")
            item = json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])
            carried.keep_line_base(item)
            carried.freeze_line(item)
            item["overrideHistory"].append(line_inference.line_action(item, "inspector-1", "NG", decision_id=decision))
            out, _ = carried.derive_line(db, item, task=project.get("task"))
            carried.store_line(db, project, item, out)
        ids.append(decision)
    return ids


if __name__ == "__main__":
    print(json.dumps(seed(sys.argv[1], sys.argv[2], int(sys.argv[3]), *map(int, sys.argv[4:8]))))

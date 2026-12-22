"""Line photos in the states a person meets, written by the product's own ``record_line`` on the real backend.

Arguments: projects folder, project id, then ``seed`` or ``lose <decision id>``. ``seed`` prints the decision ids
by name: two scored rechecks to decide, a third that came without a part number, one request that timed out, one reject, one pass, one recheck that arrived
while the store was full, and one pass that arrived while the disk was short of space. ``lose`` takes the stored file of a decision away."""
import hashlib
import json
import sys
from datetime import datetime, timezone
from uuid import uuid4

from backend.api.v2 import decision_records, lifecycle, line_inference, line_originals, store
from backend.tests.line_photos import lose, record_pass
from backend.tests.test_api_v2 import png

from .evaluation_charts_fixture import project_of


def send(project, name, number, **fields):
    data = png(40 + number * 30, number)
    item = dict(decisionId=uuid4().hex, source="api", project=project["id"], time=datetime.now(timezone.utc).isoformat(),
                modelId="line-model", modelVersion=None, policyVersion=None, name=name,
                photoHash=hashlib.sha256(data).hexdigest(), overrideHistory=[], policy={}, regions=[],
                reasons=["low_confidence"], verdict="재검", fieldScoreValid=True, modelVerdict="REVIEW")
    item.update(fields)
    line_inference.record_line(project, item, data=data)
    return item["decisionId"]


def passed(project, name, number):
    return record_pass(project, uuid4().hex, png(40 + number * 30, number), name, partId=f"PART-{number + 1}")["decisionId"]


def seed(project):
    # The machine that runs this may be nearly full. The product's own answer to that is in the backend tests.
    lifecycle.capacity = lambda *_: (1000 * 1024**3, 600 * 1024**3, 5 * 1024**3)
    ids = dict(
        first=send(project, "line-first.png", 0, partId="PART-1"),
        second=send(project, "line-second.png", 1, partId="PART-2"),
        timeout=send(project, "line-timeout.png", 2, partId="PART-3", reasons=["timeout"], fieldScoreValid=False,
                     modelVerdict=None),
        reject=send(project, "line-reject.png", 3, partId="PART-4", verdict="불합격", reasons=["low_confidence"],
                    modelVerdict="NG"),
        unnumbered=send(project, "line-unnumbered.png", 7),
        passed=passed(project, "line-pass.png", 5))
    assert line_originals.drain()
    real, line_originals.limit_bytes = line_originals.limit_bytes, lambda *_, **__: 1
    ids["refused"] = send(project, "line-refused.png", 4, partId="PART-5")
    assert line_originals.drain()
    line_originals.limit_bytes = real
    room, line_originals._make_room = line_originals._make_room, lambda *_: "disk_low"
    ids["passRefused"] = passed(project, "line-pass-refused.png", 6)
    assert line_originals.drain()
    line_originals._make_room = room
    return ids


if __name__ == "__main__":
    target = project_of(sys.argv[1], sys.argv[2])
    if sys.argv[3] == "lose":
        with decision_records.connection(store.v2_dir(target)) as db:
            row = db.execute("select body from mes.decisions where id=?", (sys.argv[4],)).fetchone()
        lose(target, json.loads(row[0])["photoHash"])
        print("{}")
    else:
        print(json.dumps(seed(target)))

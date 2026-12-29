"""What tests do to the kept photo of a line record, on the disk (backend/api/v2/line_originals.py)."""
from datetime import datetime, timezone
import hashlib
from unittest import mock

from backend import kept_line_photos
from backend.api.v2 import carried, designation, line_answers, line_inference, line_originals, store


def record(project, item, data=None):
    """Keep an answer that was given before by the product's own ``record_line``: no line waits for it."""
    line_inference.record_line(project, item, data=data, wait_limit=None, deadline=None, answering=False,
                               region_revision=line_inference._region_revision(store.metadata(project)[0]))


def _judged_by(project):
    """The model files the pass names (``test_operating_model.judged_by``). Without them no exit shows it as a pass."""
    from backend.tests.test_operating_model import named_files
    model = store.metadata(project)[0].get("activeModelId")
    return named_files(project, model) if model else dict(modelFingerprint="f" * 64, designationRevision=0)


def record_pass(project, identifier, data, name="part.png", **fields):
    """A part that the product passed by itself, written by its own ``record_line``. The model's evaluation is the
    only stand-in: without a sufficient one ``record_line`` itself turns the pass into a recheck. No version releases
    such a pass to a line yet (``line_answers.PASS_RELEASED``): it is on for this one record."""
    fields = {**_judged_by(project), **fields}
    item = dict(decisionId=identifier, source="api", project=project["id"], time=datetime.now(timezone.utc).isoformat(),
                modelId=store.metadata(project)[0].get("activeModelId"), modelVersion=None, policyVersion=None, name=name,
                photoHash=hashlib.sha256(data).hexdigest(), overrideHistory=[], regions=[], reasons=["OK"], policy=dict(automaticPassSuspended=False),
                verdict="합격", fieldScoreValid=True, modelVerdict="OK", **fields)
    allowed = dict(rule="stored_evaluation", reason=None, minimumDefects=0, facts=None, ruleRevision=0,
                   certification=dict(met=True, cohort="test", reason=None), exceptionEnabled=False, exceptionReason=None)
    carried.ensure(project)   # as every request has it: nothing is passed in a project nobody compared yet
    with (mock.patch.object(designation, "pass_criterion", return_value=allowed),
          mock.patch.object(line_answers, "PASS_RELEASED", True)):
        record(project, item, data)
    assert item["verdict"] == "합격", item["reasons"]
    return item


def file_of(project, digest):
    assert line_originals.drain()
    home = store.v2_dir(project)
    passed = line_originals.folder(home, line_originals.PASSES) / digest
    return passed if passed.exists() else line_originals.folder(home) / digest


def damage(project, digest, data=None):
    """Other bytes in the place of the kept ones; without ``data``, as many zeros (only reading them tells)."""
    path = file_of(project, digest)
    path.write_bytes(bytes(path.stat().st_size) if data is None else data)


def lose(project, digest):
    file_of(project, digest).unlink()


def lose_all(project):
    """An earlier version kept no file of the photos it answered."""
    assert line_originals.drain()
    for name in kept_line_photos.FOLDERS.values():
        for path in (store.v2_dir(project) / name).glob("*"):
            if kept_line_photos.DIGEST.fullmatch(path.name):
                path.unlink()

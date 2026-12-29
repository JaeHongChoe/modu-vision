"""What many passes rest on together has changed: their files are compared in the next round (R200, letter f).

A round compares the files of the passes for no more than a twentieth of the time. That interval is for a server on which
nothing happened. A pass that ended lies in the pass folder until the comparison, so a change does not wait for it."""
import time

import pytest

from backend.api.v2 import live_copies as copies, model_binding, store
from backend.tests.test_copy_folder_mark_2026_12_24 import again
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import isolated, local  # noqa: F401
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import line, sorted_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_inspection_region import LEFT_HALF, put
from backend.tests.test_pass_copy_place_2026_12_22 import no_round_by_itself  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def weights(project):
    return model_binding.folder(project, "model") / "weights.bin"


def far_from_due(project):
    """The files were compared just now, and that took long."""
    again(project)
    key = str(store.v2_dir(project))
    copies._compare_at[key] = time.monotonic() + 3600, copies._compare_at[key][1]


def files_by_hand(api, project, run):
    weights(project).write_bytes(b"other files")


def files_on_record(api, project, run):
    """The files are the old ones again, and the difference that was seen meanwhile is on record."""
    original = weights(project).read_bytes()
    weights(project).write_bytes(b"other files")
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, "model")
    weights(project).write_bytes(original)


def stop(api, project, run):
    hold(project)


def designation(api, project, run):
    with store.transaction(project) as state:
        state["activeModelId"] = None


def region(api, project, run):
    put(api, run.split("/inspections")[0], 0, include=[LEFT_HALF], outside="mask", outsideReason="지그와 배경").raise_for_status()


@pytest.mark.parametrize("change", [files_by_hand, files_on_record, stop, designation, region])
def test_a_pass_that_ended_leaves_the_pass_folder_in_the_next_round(sorted_pass, change):  # noqa: F811
    api, project, run, _, _, _, path = sorted_pass
    far_from_due(project)
    assert path.exists()
    change(api, project, run)
    again(project)
    assert not path.exists() and (path.parents[1] / copies.REVIEW / path.name).exists()


def test_a_round_compares_nothing_while_nothing_changed(sorted_pass, monkeypatch):  # noqa: F811
    _, project, _, _, _, _, path = sorted_pass
    far_from_due(project)
    real, compared = copies._compare, []
    monkeypatch.setattr(copies, "_compare", lambda *args, **kwargs: compared.append(args) or real(*args, **kwargs))
    for _ in range(3):
        again(project)
    assert not compared and path.exists()
    weights(project).write_bytes(b"other files")
    again(project)
    assert len(compared) == 1 and not path.exists()


def test_files_replaced_during_the_rename_are_found_in_the_next_round(sorted_pass, monkeypatch):  # noqa: F811
    """After the last question nothing keeps a person from replacing the files. The copy that went back leaves again."""
    _, project, _, _, _, _, path = sorted_pass
    original, held = weights(project).read_bytes(), path.parents[1] / copies.REVIEW / path.name
    weights(project).write_bytes(b"other files")
    again(project)
    assert held.exists() and not path.exists()
    replace, done = copies._rename, []

    def renamed(src, src_dir_fd, dst, dst_dir_fd, file=None):
        if str(dst) == path.name and not done:
            done.append(True)
            weights(project).write_bytes(b"third")
        replace(src, src_dir_fd, dst, dst_dir_fd, file)

    weights(project).write_bytes(original)
    with monkeypatch.context() as patch:
        patch.setattr(copies, "_rename", renamed)
        again(project)
    assert done and path.exists()
    key = str(store.v2_dir(project))
    copies._compare_at[key] = time.monotonic() + 3600, copies._compare_at[key][1]
    again(project)
    assert held.exists() and not path.exists()


def test_a_line_rejection_withdraws_the_model_pass_of_its_picture_before_the_next_round(sorted_pass):  # noqa: F811
    import hashlib

    from backend.api.v2 import inspection, line_inference
    from backend.tests.test_crosscheck_paths import until

    api, project, run, share, _, _, path = sorted_pass
    api.post(run + "/copy", json={"folder": "검사"}).raise_for_status()
    exported, = [copy for copy in (share / "out").glob("*/합격/*.png")]
    base = run.split("/inspections/")[0]
    data = path.read_bytes()
    line_inference.record_line(project, dict(
        decisionId="line-1", source="api", project=project["id"], time="2026-12-23T00:00:00+00:00", modelId="model",
        modelVersion=None, policyVersion=None, name="line.png", photoHash=hashlib.sha256(data).hexdigest(),
        linePixels=inspection.carry.pixel_identity(data),
        overrideHistory=[], policy={}, regions=[], reasons=["low_confidence"], verdict=copies.REVIEW, fieldScoreValid=True,
        modelVerdict="REVIEW"), data=data, region_revision=None, wait_limit=None, deadline=None, answering=False)
    far_from_due(project)
    assert path.exists() and exported.exists()
    api.put(base + "/line-decisions/line-1/confirmation", json=dict(revision=0, verdict="NG")).raise_for_status()
    until(lambda: not path.exists() and not exported.exists(), 10)
    for copy in (path, exported):
        assert (copy.parents[1] / copies.REVIEW / copy.name).read_bytes() == data

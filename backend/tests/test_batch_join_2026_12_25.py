"""Where the assistant's questions meet the line path: what is asked before a card stays right while a decision is being
stored, for records of more than one time, and for a model whose files are bound to the project record."""
from contextlib import nullcontext
import json
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records, line_inference, line_stops, model_binding, pass_releases, pass_stops, read_form, store
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import receiver, sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass, recorded  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release", "line_passes")  # the pass path, which the product does not release yet


@pytest.mark.parametrize("announced", [False, True], ids=["quiet", "announced"])
def test_an_act_names_the_line_pass_it_lets_count_while_it_is_being_stored(sender, announced):  # noqa: F811
    """An undo is announced to the line before it is stored (``line_stops``), and no pass is given meanwhile. The question
    what will count after it must not take that for a stop that stays."""
    _, _, project, infer, _ = sender
    answer = infer("part").raise_for_status().json()
    assert answer["verdict"] == "합격"
    with decision_records.connection(store.v2_dir(project)) as db:
        passes, = db.execute("""select count(*) from mes.decisions where json_extract(body,'$.source')='api'
                                and json_extract(body,'$.verdict')='합격'""").fetchone()   # those of the fixtures too
        db.execute("insert into mes.unlinked_words values('lost',null,null,'part.png','unreadable','2026-12-01T00:00:00+00:00')")

    def released():
        with decision_records.connection(store.v2_dir(project)) as db:
            return pass_releases.released(project, db, lambda: db.execute("delete from mes.unlinked_words"))

    if announced:
        with line_stops.writing(project):
            found = released()
            state = store.metadata(project)[0]
            with decision_records.connection(store.v2_dir(project)) as db:   # at every exit it is a stop
                assert pass_stops.Stops(project, state, db).reason(recorded(project, answer))
    else:
        found = released()
    assert found == dict(photos=0, inspections=0, here=0, lines=passes, total=passes) and passes


def test_a_setting_that_brings_a_line_pass_back_is_seen_beside_older_records(sender, monkeypatch):  # noqa: F811
    """Two passes of one model and one policy, one of them given before the criterion was changed. That one stays held
    whatever the settings are, and it does not answer for the other."""
    _, _, project, infer, _ = sender
    old, new = (infer(key).raise_for_status().json() for key in ("old", "new"))
    state = store.metadata(project)[0]
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.passRuleRevision',-1) where id=?", (old["decisionId"],))
    monkeypatch.setattr(line_inference, "automatic_pass_held",
                        lambda _project, now, *_: None if now.get("review_threshold") == .2 else "pass_candidate_held")
    assert recorded(project, new)["passRuleRevision"] != -1
    assert pass_stops.line_passes_return(project, state, dict(state, review_threshold=.2))
    assert not pass_stops.line_passes_return(project, state, dict(state, review_threshold=.3))
    with decision_records.connection(store.v2_dir(project)) as db:
        number, = db.execute("select count(*) from mes.decisions").fetchone()
    for bound, yes in ((number, False), (number - 1, True)):   # a longer ledger is not read, and the answer is yes
        monkeypatch.setattr(pass_releases, "BOUND", bound)
        assert pass_stops.line_passes_return(project, state, dict(state, review_threshold=.3)) == yes


@pytest.mark.parametrize("fault", ["after", "both", "folder"])
def test_what_cannot_be_read_after_a_change_is_yes_rather_than_no(sender, monkeypatch, fault):  # noqa: F811
    """R307. A condition that cannot be read, or a model folder that cannot be read for a moment, holds no pass for longer
    than that moment: the assistant does not offer the change on the strength of it."""
    _, _, project, infer, _ = sender
    assert infer("part").raise_for_status().json()["verdict"] == "합격"
    state = store.metadata(project)[0]

    def held(_project, now, *_):
        later = now.get("review_threshold") == .2
        if fault == "both" or fault == "after" and later:
            raise OSError("busy")
        return None if later else "pass_candidate_held"

    monkeypatch.setattr(line_inference, "automatic_pass_held", held)
    if fault == "folder":
        monkeypatch.setattr(model_binding, "fingerprint", lambda *_: None)
    assert pass_stops.line_passes_return(project, state, dict(state, review_threshold=.2))


@pytest.mark.parametrize("reading", [True, False], ids=["card", "page"])
def test_a_card_measures_the_operating_detector_and_keeps_nothing(sender, monkeypatch, reading):  # noqa: F811
    """At another threshold than its own the counts of the operating detector are kept in the project record. A reading
    for the assistant leaves the record as it was."""
    _, _, project, _, _ = sender
    with store.transaction(project) as state:
        model = state["activeModelId"]
        model_binding.record(state, model, dict(digest="files", files={}), "designation")
    monkeypatch.setattr(model_binding, "matches", lambda *_: True)
    before = store.metadata(project)[0]
    measured = dict(perClass={"NG": dict(found=3, missed=1, false=0)}, countsComplete=True, confidenceThreshold=.7,
                    inclusiveCutoff=True, defectivePhotos=4, photosWithMatchedDefect=3)
    with read_form.reading() if reading else nullcontext():
        model_binding.note_measurement(project, model, "evaluation", measured)
    after = store.metadata(project)[0]
    if reading:
        assert after == before
    else:
        kept = after[model_binding.KEY]
        assert kept["measurement"] == "evaluation" and kept["thresholdEvaluation"]["confidenceThreshold"] == .7
        assert kept["thresholdEvaluation"]["perClass"]["NG"]["missed"] == 1

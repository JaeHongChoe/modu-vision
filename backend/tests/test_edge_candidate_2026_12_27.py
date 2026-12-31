"""When only a damaged assignment named the part, its photo cannot be a training candidate."""
import json

import pytest

from backend.api.v2 import calibration, decision_records, field_learning, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.photo_shown import look_line
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_unmatched_records_2026_12_23 import line_record, room  # noqa: F401


def lose_part(body):
    body["fieldAssignment"].update(approximate=False, group="part")
    del body["fieldAssignment"]["key"]


def write(project, body):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(body),))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("lost", [True, False])
def test_part_lost_or_never_sent(room, reviewers, line, lost):
    api, _, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    body = dict(line_record(project), fieldImageAvailable=True)
    assert not body.get("partId")
    if lost:
        lose_part(body)
    write(project, body)
    look_line(api, base, "line-pass")
    api.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    saved = line_record(project)
    assert bool(saved["overrideHistory"][-1]["act"].get("sampleUnreadable")) == lost
    result = api.post(base + "/field/candidates", json=dict(decisionId="line-pass", decisionRevision=1, flagged=True))
    if lost:
        assert (result.status_code, result.json().get("code")) == (409, "part_unnumbered")
    else:
        result.raise_for_status()


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("before", ("nobody decided it", "a person had rejected it"))
def test_what_is_left_of_an_assignment_holds_up_nothing_once_a_person_rejected(room, reviewers, line, before):
    """R468 keeps it for the count of its rule. Every training asks for the parts of the proposed and the frozen photos
    (``field_learning.shares_a_part``) and a proposal of the pass line for the region of every confirmed photo: a refusal
    there could be ended by nobody, since every further reject keeps the assignment as well."""
    api, _, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    state = store.read_state(project)
    good, revision = store.normal_label(state), 0
    if before == "a person had rejected it":
        look_line(api, base, "line-pass")
        api.put(url, json=dict(revision=revision, verdict="NG")).raise_for_status()
        revision = 1
    body = dict(line_record(project), prediction=good, score=.6)
    lose_part(body)
    write(project, body)
    digest = body["photoHash"]

    def asked():
        """``(what a training is told of the part, the photos that stop a proposal, the confirmed photos it counts)``"""
        try:
            told = field_learning._sent_parts(project, {digest})
        except ApiV2Error as error:
            told = error.code
        conflicts = set()
        with decision_records.connection(store.v2_dir(project)) as db:
            rows, _ = calibration.confirmed_rows(db, body["modelId"], {good}, state, conflicts=conflicts)
        return told, conflicts, [row["truth"] for row in rows]

    assert asked() == ("record_damaged", {digest} if revision else set(), [])
    if revision:   # that reject says nothing of the damage: its author takes it back and gives it again
        api.put(url, json=dict(revision=revision, verdict=None)).raise_for_status()
        revision += 1
        assert asked()[0] == "record_damaged"
    look_line(api, base, "line-pass")
    api.put(url, json=dict(revision=revision, verdict="NG")).raise_for_status()
    assert line_record(project)["fieldAssignment"]["group"] == "part"
    assert asked() == ({digest: set()}, set(), ["NG"])

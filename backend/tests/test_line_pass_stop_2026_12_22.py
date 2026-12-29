"""One list decides whether a stored pass of a line may still be handed out (``pass_stops.CONDITIONS``, asked by
``line_inference.automatic_pass_stop``). Under every kind of stop a resend is HTTP 200 with a re-check and one reason code, and
every list, file and notice says the same, with what was answered first beside it. The ledger keeps the first answer. A stop
that is lifted later does not bring the pass back."""
from __future__ import annotations

from contextlib import closing, contextmanager
import sqlite3

import pytest

from backend.api.v2 import (
    decision_reasons, decision_records, designation, drift_watch, inspection_region, line_answers, line_inference, line_keys,
    line_stops, pass_stops, store,
)
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import notices, outputs, receiver, sender, vote  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import check, must, own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")

RAISED = {"rule": ("passRuleRevision", "pass_rule_changed"), "good label": ("normalRevision", "normal_label_changed")}
REASONS = {**{name: reason for name, (_, reason) in RAISED.items()}, "region": "inspection_region_changed",
           "another model": "model_not_designated", "designated again": "redesignation_confirmation_required",
           "hold": "drift_hold", "hold already released": "drift_hold", "criterion": "pass_candidate_held",
           "region not evaluated": "inspection_region_changed", "stop being written": "stop_unconfirmed"}


@contextmanager
def stopped(project, monkeypatch, kind):
    """The project as it is while ``kind`` stops the pass; afterwards what can be lifted is lifted."""
    if kind == "stop being written":
        with line_stops.writing(project):
            yield
        return
    with monkeypatch.context() as patch:
        before = store.metadata(project)[0]
        if kind == "criterion":
            patch.setattr(designation, "stored_pass_facts", lambda *_: {"defects": 30, "missed": 1, "split": "test"})
        elif kind == "region not evaluated":
            patch.setattr(inspection_region, "held", lambda *_: True)
        elif kind == "designated again":
            patch.setattr(designation, "reentry_at", lambda *_: drift_watch.datetime.now().timestamp() + 60)
        else:
            with store.transaction(project) as state:
                if kind in RAISED:
                    key = RAISED[kind][0]
                    state[key] = state.get(key, 0) + 1
                elif kind == "region":
                    state[inspection_region.KEY] = dict(revision=1)
                elif kind == "another model":
                    state["activeModelId"] = "other"
                else:
                    hold = dict(modelId="model", holdId="h", level=2, placedAt=drift_watch.now_iso(), measures=["brightness"])
                    drift_watch._record(state, event="placed", modelId="model", level=2, measures=["brightness"])
                    if kind == "hold":
                        state[drift_watch.HOLD] = hold
                    else:
                        drift_watch._record(state, event="released", modelId="model", holdId="h")
        yield
        if kind in ("hold", "another model"):
            with store.transaction(project) as state:
                state.pop(drift_watch.HOLD, None)
                state["activeModelId"] = before["activeModelId"]


def listed(api, base, answer):
    rows = api.get(base + "/decisions?limit=1000").raise_for_status().json()["items"]
    return next(row for row in rows if row["decisionId"] == answer["decisionId"])


@pytest.mark.parametrize("kind", list(REASONS))
def test_a_resend_under_a_stop_is_a_recheck_and_every_output_agrees(sender, monkeypatch, kind):  # noqa: F811
    api, base, project, infer, _ = sender
    receiver(project)
    first = infer("part").raise_for_status().json()
    must(first["verdict"] == "합격" and recorded(project, first)["verdict"] == "합격", first["reasons"])
    must(line_inference.automatic_pass_stop(project, store.metadata(project)[0], recorded(project, first)) is None,
         "stopped before anything happened")
    expected = "재검", [REASONS[kind]]
    with stopped(project, monkeypatch, kind):
        reason = line_inference.automatic_pass_stop(project, store.metadata(project)[0], recorded(project, first))
        check(reason == REASONS[kind], reason)
        # One current verdict at every exit: the row says what a resend would, before anybody asks again.
        row = listed(api, base, first)
        check(outputs(api, base, first["decisionId"]) == ("재검", "재검"), "a stopped pass is shown as one")
        check((row["handoutStop"]["code"], row["reasons"], row["recordedVerdict"]) == (reason, [reason], "합격"), row)
        again = infer("part")
        check(again.status_code == 200, again.text[:300])
        answer = again.json()
        check((answer["verdict"], answer["reasons"]) == expected, (answer["verdict"], answer["reasons"]))
        check(answer["changedAfterFirstReply"]["firstVerdict"] == "합격", answer["changedAfterFirstReply"])
    check(answer["reasonDetails"][0]["message"] == decision_reasons.MESSAGES[REASONS[kind]], answer["reasonDetails"])
    record = recorded(project, first)
    check((record["verdict"], record["reasons"]) == ("합격", first["reasons"]), "the stop rewrote the first answer")
    check(record["passStopped"]["reason"] == REASONS[kind] and record["fieldAssignment"]["automaticPass"], record)
    told = notices(project, first["decisionId"])
    # The resend stores the derived form of the record once, which repeats the notice of the answer; the re-check is the last word.
    said = [verdict for verdict, _ in told]
    check(said[-1] == "재검" and set(said[:-1]) == {"합격"}, told)
    # The row goes on saying what the line was told after the stop has ended.
    check(outputs(api, base, first["decisionId"]) == ("재검", "재검"), "shown as a pass again")
    check(listed(api, base, first)["handoutStop"]["code"] == REASONS[kind], listed(api, base, first)["handoutStop"])
    later = infer("part").raise_for_status().json()  # nothing stops it any more, or still
    check((later["verdict"], later["reasons"]) == expected, (later["verdict"], later["reasons"]))
    check(notices(project, first["decisionId"]) == told, "told again")


@pytest.mark.parametrize("now", ["other", None])
def test_a_resend_that_names_a_former_model_is_answered_from_its_record(sender, now):  # noqa: F811
    """A new request for a model that no longer runs is refused; the resend of an answered one is a re-check."""
    api, base, project, infer, _ = sender
    first = infer("part", model="model").raise_for_status().json()
    follows = infer("follows").raise_for_status().json()
    must(first["verdict"] == follows["verdict"] == "합격", first["reasons"])
    with store.transaction(project) as state:
        state.setdefault(designation.HISTORY, []).append(dict(modelId="model", at=drift_watch.now_iso()))
        state["activeModelId"] = now
    for key, answer in (("part", infer("part", model="model")), ("follows", infer("follows"))):
        check(answer.status_code == 200, answer.text[:300])
        said = answer.json()["verdict"], answer.json()["reasons"]
        check(said == ("재검", ["model_not_designated"]), (key, said))
    refused = infer("new", model="model")
    check((refused.status_code, refused.json()["code"]) == (409, "model_not_designated"), refused.text[:300])


@pytest.mark.parametrize("kind", ["rule", "hold", "stop being written"])
def test_a_persons_pass_on_the_record_stays_theirs(sender, monkeypatch, kind):  # noqa: F811
    """The line gets the re-check; what a person decided is not rewritten by a stop of automatic pass."""
    api, base, project, infer, _ = sender
    first = infer("part").raise_for_status().json()
    vote(api, base, first, "OK").raise_for_status()
    must(infer("part").raise_for_status().json()["verdict"] == "합격", "a person's pass is not answered")
    before = recorded(project, first)
    with stopped(project, monkeypatch, kind):
        answer = infer("part").raise_for_status().json()
    check((answer["verdict"], answer["reasons"]) == ("재검", [REASONS[kind]]), answer["reasons"])
    after = recorded(project, first)
    check(after.pop("passStopped")["reason"] == REASONS[kind] and after == before, "what the person decided changed")
    # Told a re-check once, the line gets no pass until somebody decides the record again.
    check(infer("part").raise_for_status().json()["verdict"] == "재검", "the pass came back by itself")
    check(outputs(api, base, first["decisionId"]) == ("재검", "재검"), "a refused pass is shown as one")
    for revision, verdict in ((1, "NG"), (2, "OK")):
        vote(api, base, first, verdict, revision).raise_for_status()
    if kind == "stop being written":  # the others go on: another rule number, a hold placed since the photo arrived
        later = infer("part").raise_for_status().json()
        check(later["verdict"] == "합격", later["reasons"])


def test_the_answer_is_a_recheck_also_when_the_record_cannot_be_written(sender, monkeypatch):  # noqa: F811
    _, _, project, infer, _ = sender
    infer("part").raise_for_status()

    def locked(*_):
        raise OSError("storage interrupted")

    with stopped(project, monkeypatch, "criterion"), monkeypatch.context() as patch:
        patch.setattr(line_answers, "_write", locked)
        answer = infer("part").raise_for_status().json()
    check((answer["verdict"], answer["reasons"]) == ("재검", ["pass_candidate_held"]), answer["reasons"])


# ------------------------------------------------------------------ what the question is asked with

def change_record(project, decision, change):
    """The ledger's record is changed; the copy kept with the request key is not."""
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute(f"update mes.decisions set body={change} where id=?", (decision,))


@pytest.mark.parametrize("missing", ["$.lineKey", "$.regionRevision", "$.passRuleRevision", "$.normalRevision"])
def test_a_record_that_does_not_say_what_it_was_judged_with_is_no_pass(sender, missing):  # noqa: F811
    """What was read at intake is stored and never read again: a record without it answers re-check, and it is the ledger's
    record that is asked, not the copy of the request."""
    api, base, project, infer, _ = sender
    first = infer("part").raise_for_status().json()
    must(first["verdict"] == "합격", first["reasons"])
    change_record(project, first["decisionId"], f"json_remove(body,'{missing}')")
    row = listed(api, base, first)
    check((row["verdict"], row["handoutStop"]["code"], row["recordedVerdict"]) == ("재검", "stop_unconfirmed", "합격"), row["handoutStop"])
    answer = infer("part").raise_for_status().json()
    check((answer["verdict"], answer["reasons"]) == ("재검", ["stop_unconfirmed"]), answer["reasons"])
    check(recorded(project, first)["verdict"] == "합격", "the first answer was rewritten")


def test_what_cannot_be_read_is_no_pass_at_any_exit(sender, monkeypatch):  # noqa: F811
    api, base, project, infer, _ = sender
    first = infer("part").raise_for_status().json()

    def unreadable(*_):
        raise OSError("storage interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(designation, "stored_pass_facts", unreadable)
        check(line_inference.automatic_pass_stop(project, store.metadata(project)[0], recorded(project, first))
              == pass_stops.UNREADABLE, "an error is read as nothing in the way")
        check(outputs(api, base, first["decisionId"]) == ("재검", "재검"), "shown as a pass")
        answer = infer("part")
        check(answer.status_code == 200 and answer.json()["reasons"] == [pass_stops.UNREADABLE], answer.text[:300])


def test_a_record_of_another_input_is_never_the_answer(sender, monkeypatch):  # noqa: F811
    """The row of the request key and the answer kept with it both name the line key; both must be the one that asks."""
    _, _, project, infer, _ = sender
    infer("part").raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.line_requests set decision=json_set(decision,'$.lineKey.id','another') where key='part'")
    answer = infer("part")
    check((answer.status_code, answer.json()["code"]) == (409, "idempotency_conflict"), answer.text[:300])


def test_a_listing_asks_once_for_each_input_and_again_for_the_next_page(sender, monkeypatch):  # noqa: F811
    _, _, project, infer, _ = sender
    first = recorded(project, infer("part").raise_for_status().json())
    other = dict(first, lineKey=dict(id="another", name="다른 라인"))
    asked = []

    def held(project, state, record, ledger):
        asked.append(record["lineKey"]["id"])
        return "pass_candidate_held" if record["lineKey"]["id"] == "another" else None

    monkeypatch.setattr(line_inference, "automatic_pass_held", held)

    def page(*rows):
        with decision_records.connection(store.v2_dir(project)) as db:
            stops = pass_stops.Stops(project, store.metadata(project)[0], db)
            return [stops.reason(dict(row)) for row in rows]

    said = page(first, first, other)
    check(said == [None, None, "pass_candidate_held"], said)
    check(asked == [first["lineKey"]["id"], "another"], asked)
    page(first)
    check(len(asked) == 3, "an answer of the earlier page is reused")


def test_a_withheld_pass_keeps_the_evidence_of_the_models_answer(sender):  # noqa: F811
    """Not a delivered pass (``automaticPass``), and not a photo the model held either (``passWithheld``, ``wouldPass``)."""
    _, _, project, infer, _ = sender
    given = recorded(project, infer("given").raise_for_status().json())["fieldAssignment"]
    must(given["automaticPass"] and given.get("wouldPass"), given)
    with line_stops.writing(project):
        left = recorded(project, infer("withheld").raise_for_status().json())["fieldAssignment"]
    check((left["automaticPass"], left["passWithheld"], left["wouldPass"], left["stream"])
          == (False, True, True, given["stream"]), left)


def test_an_error_table_with_only_one_of_the_two_added_columns_is_completed(tmp_path):
    folder = tmp_path / "projects"
    folder.mkdir()
    for left in ("number integer not null default 0", "found real", None):
        (tmp_path / "line-keys.sqlite").unlink(missing_ok=True)
        with closing(sqlite3.connect(tmp_path / "line-keys.sqlite")) as db, db:
            db.execute(f"create table key_errors(id text primary key, at real, message text{', ' + left if left else ''})")
            db.execute("insert into key_errors(id,at,message) values('k',1,'before')")
        with line_keys.connect(folder) as db:
            check(db.execute("select id,at,message,found,number from key_errors").fetchall() == [("k", 1., "before", None, 0)], left)


@pytest.mark.parametrize("part", ["basis_changed", "automatic_pass_held", "held_since_time"])
@pytest.mark.parametrize("error", [OSError("storage interrupted"), sqlite3.OperationalError("disk I/O error"), TypeError("no such field"),
                                   AttributeError("a field of another kind")], ids=["storage", "ledger", "record", "kind"])
def test_a_list_that_cannot_read_what_it_asks_shows_no_pass(sender, monkeypatch, part, error):  # noqa: F811
    """Whatever fails, and wherever: what is not known is never shown as a pass."""
    api, base, project, infer, _ = sender
    first = infer("part").raise_for_status().json()
    must(first["verdict"] == "합격", first["reasons"])

    def broken(*_, **__):
        raise error

    monkeypatch.setattr(line_inference, part, broken)
    row = listed(api, base, first)
    check((row["verdict"], row["reasons"]) == ("재검", [pass_stops.UNREADABLE]), row["reasons"])


def test_a_record_that_names_no_decision_has_no_reject_to_take_over(sender):  # noqa: F811
    _, _, project, infer, _ = sender
    infer("part").raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        check(line_answers.take(db, {}) is False, "something was taken over")

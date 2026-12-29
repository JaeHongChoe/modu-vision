"""What was seen when a photo came in is stored with its record and never read again."""
import inspect
import json

import pytest

from backend.api.v2 import decision_records as ledger, drift_watch as watch, field_evidence as field, store
from backend.tests.drift_seed import WATCH_OFF, found
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_assistant_product_journeys import result, session, start_journey, wait  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_drift_round3_2026_12_22 import line, place, ready
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in, terminal, upload
from backend.tests.test_review_claude_drift_2026_12_22 import earn, records, release, watching  # noqa: F401  (fixture)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# "line_passes": the pass path of a line, which the product does not release yet
pytestmark = pytest.mark.usefixtures("opened_release", "real_watch", "line_passes")


def test_a_resend_is_asked_with_the_arrival_the_record_kept(team, monkeypatch):  # noqa: F811
    api, base, project, streams, send = line(team, monkeypatch)
    first = send().json()
    assert first["verdict"] == "합격" and send().json()["verdict"] == "합격"
    record, = (row for row in records(project) if row.get("name") == "first.png")
    assert record["intake"] == dict(modelId="model", input=streams[0], driftSeen=dict(held=None, holds=0))
    place(project)
    held = send()     # a stopped pass is told as a re-check with its reason, like every other stop of a line
    assert (held.status_code, held.json()["verdict"], held.json()["reasons"]) == (200, "재검", [field.DRIFT_HOLD])
    api.headers.update(login(api, "admin"))
    release(api, base + "/drift/watch")
    api.cookies.clear()
    earn(project, streams[0])                 # the input is confirmed again: a new photo may pass, the old pass may not
    assert send(name="second").json()["verdict"] == "합격"
    again = send()
    assert (again.status_code, again.json()["verdict"], again.json()["reasons"]) == (200, "재검", [field.DRIFT_HOLD])


@pytest.mark.parametrize("missing", ["all", "input", "driftSeen", "modelId"])
def test_a_line_record_that_does_not_say_how_it_came_in_is_not_repeated(team, monkeypatch, missing):  # noqa: F811
    """A record of an earlier version: nobody can tell what happened since."""
    _, _, project, _, send = line(team, monkeypatch)
    assert send().json()["verdict"] == "합격"
    path = "$.intake" + ("" if missing == "all" else "." + missing)
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("update mes.line_requests set decision=json_remove(decision,?)", (path,))
        db.execute("update mes.decisions set body=json_remove(body,?)", (path,))
    assert send().raise_for_status().json()["verdict"] == "재검"


def test_every_photo_of_a_live_folder_keeps_the_arrival_it_had(watching, monkeypatch):  # noqa: F811
    api, base, project, start, drop, _ = watching
    ready(project, monkeypatch)
    run = start()

    def intakes(name, count):
        until(lambda: api.get(run).json()["processed"] == count)
        return [row["intake"] for row in records(project) if row["name"] == name]

    drop("one.png", 120)
    first, = intakes("one.png", 1)
    assert first["input"].startswith("folder:") and first["driftSeen"] == dict(held=None, holds=0)
    drop("two.png", 130)
    assert intakes("two.png", 2) == [first]
    place(project)
    release(api, base + "/drift/watch")
    drop("three.png", 140)                                  # the look before it may still have been the one of before
    until(lambda: api.get(run).json()["processed"] == 3)
    drop("one.png", 150)                                    # another photo in the place of the first
    kept = intakes("one.png", 4)
    assert kept[0] == first and len(kept) == 2
    assert kept[1]["driftSeen"] == dict(held=None, holds=1) and kept[1]["input"] == first["input"]


def test_an_upload_keeps_the_arrival_of_the_request(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    _, base, project = goodbad(app, api, "올린 사진")
    ready(project, monkeypatch)
    terminal(api, upload(api, base, ["a.png"]))
    record, = records(project)
    assert record["intake"] == dict(modelId="model", input="run", driftSeen=dict(held=None, holds=0))
    state = store.metadata(project)[0]
    assert watch.closed_since_intake(state, record) is None
    assert watch.closed_since_intake(state, dict(record, modelId="other")) == field.DRIFT_HOLD
    assert watch.closed_since_intake(state, dict(record, intake=json.dumps(record["intake"]))) == field.DRIFT_HOLD


@pytest.mark.parametrize("question", [field.current_controls, watch.unwatched])
def test_a_question_about_an_input_names_it(question):
    """Without a name one confirmed input answered for the whole project."""
    assert inspect.signature(question).parameters["stream"].default is inspect.Parameter.empty


def test_an_input_without_a_name_has_earned_nothing(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    _, _, project = goodbad(app, api, "이름 없는 입력")
    ready(project, monkeypatch)
    state = store.metadata(project)[0]
    assert watch.unwatched(state, "model", watch.ANY_INPUT) is None and watch.unwatched(state, "model", "run") is None
    assert watch.unwatched(state, "model", None) == watch.unwatched(state, "model", "line:9") == watch.COLLECTING
    assert watch.unwatched(state.extended(**WATCH_OFF), "model", None) is None


@pytest.mark.parametrize("lost", ["table drift_note", "index drift_order_input", "trigger drift_order_record", "nothing"])
def test_a_ledger_that_lost_one_part_of_its_order_gets_that_part_back(tmp_path, lost):
    """A partial restore: every part is looked at by itself, and what is numbered keeps its number and its mark."""
    kind, _, name = lost.partition(" ")

    def add(db, ident):
        db.execute("insert into mes.decisions values(?,?,?)",
                   (ident, "2026-01-01", json.dumps(dict(source="api", modelId="m", lineKey=dict(id=1)))))

    with ledger.connection(tmp_path) as db:
        watch.ordered(db, tmp_path)
        add(db, "a")
        add(db, "b")
        db.execute("update mes.drift_order set aside=1 where id='a'")
        parts = db.execute("select type,name from mes.sqlite_master where name like 'drift_order%' or name='drift_note' "
                           "order by 1,2").fetchall()
        if name:
            if kind == "table":
                db.execute("drop trigger mes.drift_order_record")     # it names the table: both are gone with it
            db.execute(f"drop {kind} mes.{name}")
            if kind != "index":
                add(db, "meanwhile")
    with ledger.connection(tmp_path) as db:
        for _ in range(2):
            watch.ordered(db, tmp_path)
        add(db, "z")
        meanwhile = ["meanwhile"] if name and kind != "index" else []
        rows = db.execute("select id,aside,stream from mes.drift_order order by seq").fetchall()
        assert rows == [(ident, int(ident == "a"), "line:1") for ident in ("a", "b", *meanwhile, "z")]
        assert db.execute("select type,name from mes.sqlite_master where name like 'drift_order%' or name='drift_note' "
                          "order by 1,2").fetchall() == parts


def test_a_project_without_an_operating_model_is_looked_at_without_an_error(server):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "지정 전", designated=False)
    for _ in range(2):
        watch.tick(store.v2_dir(project), force=True)
    assert api.get(base + "/drift/watch").raise_for_status().json()["modelId"] is None


def test_a_change_being_stored_is_not_called_a_failed_calculation(team, monkeypatch):  # noqa: F811
    from backend.api.v2.decision_reasons import MESSAGES
    _, _, project, streams, send = line(team, monkeypatch)
    found(project)
    state = store.metadata(project)[0]
    assert watch.unwatched(state, "model", streams[0]) == watch.unwatched(state, "model", watch.ANY_INPUT) == "stop_unconfirmed"
    assert not watch.blind(state, "model") and MESSAGES["stop_unconfirmed"]
    answer = send().json()
    assert (answer["verdict"], answer["reasons"]) == ("재검", ["stop_unconfirmed"])


def test_a_persons_pass_of_a_photo_from_an_ended_hold_stands_and_proves_nothing(team, monkeypatch):  # noqa: F811
    """The hold stops automatic passes, never a person's verdict; the photo came in while the model was in doubt."""
    api, base, project, streams, send = line(team, monkeypatch)
    place(project)
    answer = send().json()
    assert answer["verdict"] == "재검"
    api.headers.update(login(api, "admin"))
    release(api, base + "/drift/watch")
    record, = (row for row in records(project) if row.get("name") == "first.png")

    def favourable():
        with ledger.connection(store.v2_dir(project)) as db:
            counted = field.read(db, record["fieldAssignment"]["key"])
        return {name: counted[name] for name in ("confirmedGood", "auditGood", "unsampledGood", "caught", "auditCaught")}

    before = favourable()
    look_line(api, base, answer["decisionId"])
    api.put(f"{base}/line-decisions/{answer['decisionId']}/confirmation",
            json=dict(revision=0, verdict="OK", visibleMs=800)).raise_for_status()
    record, = (row for row in records(project) if row.get("name") == "first.png")
    assert (record["verdict"], record["humanVerdict"]) == ("합격", "OK")
    assert favourable() == before
    api.cookies.clear()
    assert send().json()["verdict"] == "재검"      # the line gets a person's pass only while nothing changed since the photo


def test_every_reason_that_closes_a_gate_has_its_sentence_in_the_report():
    from backend.api.v2 import report_cover
    assert set(field.AUTHORITY_REASONS) - {field.REENTRY_REASON} <= set(report_cover.HELD_REASONS)


def test_the_assistant_lists_earlier_passes_without_a_name(session):  # noqa: F811
    """What leaves the server for a language model: how many, which records and when. Names stay here."""
    app, api = session
    _, base, project = goodbad(app.state.core, api, "보류 전 합격")
    with ledger.connection(store.v2_dir(project)) as db:
        ledger.save(db, dict(decisionId="earlier", source="api", project=project["id"], modelId="model", name="secret-part.png",
                             partId="secret-lot", time=watch.now_iso(), verdict="합격", modelVerdict="OK", reasons=["OK"],
                             lineKey=dict(id="1", name="secret-line"), overrideHistory=[], fieldImageAvailable=True))
    watch.position(store.v2_dir(project))      # what a look does before it can place a hold
    place(project)
    with store.transaction(project) as state:
        state[watch.HOLD]["inputs"] = [dict(key="line:1", name="secret-line", measures=["brightness"], startedSeq=1)]
    direct = api.get(base + "/drift/watch/passes").raise_for_status().json()
    observed = []

    def capture(ctx):
        observed.append(result(ctx, "drift_earlier_passes"))
        return dict(text="확인할 합격을 찾았습니다.")

    rid, _ = start_journey(session, "보류 전에 합격한 사진을 확인하십시오.", [
        ("drift_earlier_passes", dict(project_id=project["id"])), ("final", capture)], project=project["id"])
    assert wait(api, rid, "done", "failed")["state"] == "done"
    assert direct["total"] == observed[0]["total"] == 1 and "secret" in json.dumps(direct)
    assert observed[0]["photos"] == [{k: direct["photos"][0][k] for k in ("decisionId", "time")}]
    assert "secret" not in json.dumps(observed)

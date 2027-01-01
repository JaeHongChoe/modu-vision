"""The ninth round of the comparison of the customer journey (docs/rebuild/customer-life-2026-12-30.md, section 18): every stage ends
with one sample that all rules judge, and every verdict in it rests on something. Each rule has the case that it is for and the
healthy one beside it. All answers are synthetic."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from backend.tests import life_replay
from backend.tests.test_acceptance_guards_2026_12_30 import patience_catalogues
from scripts.acceptance import customer_api as life

P, RUN, NEW = "/projects/p", "/projects/p/inspections/r", "/projects/p/inspections/new"
POLICY = dict(reviewThreshold=1., defectThreshold=.6, automaticRejectHeld=False)
SETTINGS = '"' + "a" * 64 + '"'


def said(revision, decision, previous=None):
    return dict(revision=revision, event="decision" if decision else "undo", decision=decision, previous=previous, actor="one", at="2026-12-31T01:00:00+00:00")


def record(run="r", photo=1, *history, **values):
    last = history[-1]["decision"] if history else None
    return dict(decisionId=f"{run}-{photo}", runId=run, rowId=photo, photoHash=f"{run}{photo}", policy=POLICY, defectScore=.2, score=.8, modelVerdict="REVIEW",
                initialVerdict="재검", humanVerdict=last, verdict=life.RECORDED[last], reasons=["operator_decision" if last else "low_confidence"],
                overrideHistory=list(history)) | values


def by_model(run="new", photo=1, **values):
    return record(run, photo, **dict(modelVerdict="NG", initialVerdict="불합격", verdict="불합격", reasons=["NG"], defectScore=.9) | values)


@pytest.fixture
def stage(tmp_path, monkeypatch):
    """A stage of a life after its predecessor saved the list ``known``."""
    known = [record(), record("r", 2, said(1, "NG"))]
    for name in ("before", "compare"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "0").write_text(json.dumps(dict(items=known)), encoding="utf-8")
        (tmp_path / name / "0.status").write_text("200", encoding="utf-8")
    (tmp_path / "before/urls").write_text(json.dumps(["/api/v2" + P + "/decisions"]), encoding="utf-8")
    (tmp_path / "base").write_text(P, encoding="utf-8")
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "continue", raising=False)
    return SimpleNamespace(root=tmp_path, known=known)


def test_what_a_person_or_the_model_said_is_a_basis(stage):
    grown = record("r", 1, said(1, "OK"))
    rows = [grown, stage.known[1], by_model(), record("new", 2), record("new", 3, said(1, "NG"), modelVerdict="NG", defectScore=.9),
            record("new", 4, said(1, "OK"), said(2, None, "OK")),
            # The model rejects the picture of a photo that a person had decided: a person has to see it.
            by_model(photo=5, verdict="재검", initialVerdict="재검", reasons=["changed_evidence"], photoHash="r2"),
            by_model(photo=6, verdict="재검", initialVerdict="재검", reasons=["reject_sample"], modelVerdict="REVIEW", rejectSample=dict(percent=5))]
    assert life.rests(P, rows) == set()


@pytest.mark.parametrize("change", [
    # A photo that the stage before knew, and its history is the same (K107).
    dict(at=0, verdict="불합격", initialVerdict="불합격", modelVerdict="NG"), dict(at=0, verdict="합격"), dict(at=1, verdict="재검"), dict(at=0, defectScore=.3),
    dict(at=1, overrideHistory=[dict(said(1, "NG"), actor="two")]),
    # A new photo that nobody decided (K108, K109).
    dict(at=2, verdict="합격"), dict(at=2, verdict="재검"), dict(at=3, verdict="합격"), dict(at=3, verdict="불합격"),
    dict(at=2, defectScore=.5), dict(at=2, modelVerdict="REVIEW"), dict(at=2, reasons=["low_confidence"]), dict(at=2, initialVerdict="재검"),
    dict(at=2, policy=dict(POLICY, automaticRejectHeld=True)), dict(at=2, policy={}), dict(at=2, defectScore=None),
    dict(at=3, modelVerdict="NG"), dict(at=3, modelVerdict="OK"), dict(at=3, defectScore=.7), dict(at=3, humanVerdict="OK"), dict(at=3, initialVerdict="합격"),
    # A verdict that is not the last word of its history.
    dict(at=4, verdict="합격"), dict(at=4, humanVerdict="OK"), dict(at=4, verdict="재검", humanVerdict=None),
    dict(at=5, photoHash="another"), dict(at=5, reasons=["low_confidence"])],
    ids=lambda change: f"{change['at']}-" + "-".join(f"{key}={str(value)[:12]}" for key, value in change.items() if key != "at"))
def test_a_verdict_without_its_basis_is_an_objection(stage, change):
    rows = [*deepcopy(stage.known), by_model(), record("new", 2), record("new", 3, said(1, "NG")),
            by_model(photo=4, verdict="재검", initialVerdict="재검", reasons=["changed_evidence"], photoHash="r2")]
    assert life.rests(P, rows) == set()
    rows[change["at"]].update({key: value for key, value in change.items() if key != "at"})
    assert life.rests(P, rows)


def test_a_decision_moves_the_verdict_and_nothing_else(stage):
    grown = record("r", 1, said(1, "NG"))
    rows = [grown, stage.known[1]]
    assert life.rests(P, rows) == set()
    for change in (dict(modelVerdict="NG"), dict(defectScore=.4), dict(policy=dict(POLICY, defectThreshold=.1))):
        assert life.rests(P, [dict(grown, **change), stage.known[1]]), change
    assert life.rests(P, [grown, record("r", 2, dict(said(1, "NG"), actor="two"), said(2, "OK"))])   # another past, and one entry more
    assert life.rests(P, rows[:1]) and life.rests(P, rows[1:])   # a record that is gone


def test_the_stage_before_has_to_have_a_list(stage):
    rows = deepcopy(stage.known)
    (stage.root / "compare/0.status").write_text("500", encoding="utf-8")
    assert life.rests(P, rows)
    (stage.root / "compare/0").unlink()
    assert life.rests(P, rows)


def test_without_a_saved_stage_the_published_record_is_the_one_before(stage, monkeypatch):
    monkeypatch.setattr(life, "step", "inspect-last")   # nothing of a reinstall is there
    assert life.rests(P, stage.known) == set()
    assert life.rests(P, [dict(stage.known[0], verdict="불합격"), stage.known[1]])
    passed = record(modelVerdict="OK", initialVerdict="합격", verdict="합격", reasons=[])   # what the published version passed without a person waits
    (stage.root / "before/0").write_text(json.dumps(dict(items=[passed])), encoding="utf-8")
    assert life.rests(P, [dict(passed, verdict="재검")]) == set() and life.rests(P, [passed]) and life.rests(P, [dict(passed, verdict="불합격")])


# ---------- one sample at the end of a stage

@pytest.fixture
def end(stage, monkeypatch):
    rows = [*deepcopy(stage.known), record("new", 1, said(1, "NG"))]
    pages = {P + "/decisions": dict(items=rows), P + "/operations-status": dict(waiting=0),
             RUN: dict(total=2, processed=2, counts=dict(REVIEW=1, NG=1), reviewCount=1), NEW: dict(total=1, processed=1, counts=dict(NG=1), reviewCount=0),
             RUN + "/photos": dict(items=[dict(id=1, verdict="REVIEW", decision=None, needsReview=True), dict(id=2, verdict="REVIEW", decision="NG", needsReview=False)]),
             NEW + "/photos": dict(items=[dict(id=1, verdict="REVIEW", decision="NG", needsReview=False)])}
    queue, received, errors = dict(waiting=[], failed=[], last=4, attempts=[], address=True), [dict(place=0)], []
    for name, value in dict(copy=[RUN, "x"], rejected=[NEW, 1, "a.png"], url="").items():
        (stage.root / name).write_text(json.dumps(value), encoding="utf-8")
    for name, value in dict(get=lambda path: deepcopy(pages[path]), settled=lambda: (deepcopy(queue), deepcopy(received)), fail=errors.append, result=lambda line: None,
                            against_the_record=lambda *_: set(), stream=lambda *_: set(), last_word=lambda *_: set(), every_state_told=lambda *_: (),
                            decisions_kept=lambda *_: (), notices_of=lambda project, events: events).items():
        monkeypatch.setattr(life, name, value)
    life.reconcile(P)
    assert not errors
    return SimpleNamespace(pages=pages, queue=queue, received=received, errors=errors, root=stage.root)


def test_the_last_read_is_the_sample(end):
    life.every_photo("copy", "rejected")
    assert not end.errors


@pytest.mark.parametrize("change", [
    lambda end: end.pages[P + "/decisions"]["items"][2].update(score=.1), lambda end: end.pages[P + "/operations-status"].update(waiting=1),
    lambda end: end.pages[RUN].update(note="x"), lambda end: end.pages[NEW + "/photos"]["items"][0].update(score=.1),
    lambda end: end.queue.update(last=5), lambda end: end.received.append(dict(place=1)), lambda end: (end.root / "sample").unlink()],
    ids=["list", "operation", "inspection", "photo", "queue", "receipt", "no sample"])
def test_what_only_the_last_read_says_is_an_objection(end, change):
    change(end)
    life.every_photo("copy", "rejected")
    assert end.errors


def test_the_sample_is_judged_by_the_basis(end):
    for one in end.pages[P + "/decisions"]["items"][:1]:   # every answer changed together
        one.update(verdict="불합격", modelVerdict="NG", initialVerdict="불합격")
    end.pages[RUN + "/photos"]["items"][0].update(verdict="NG", needsReview=False)
    end.pages[RUN].update(counts=dict(NG=2), reviewCount=0)
    life.reconcile(P)
    life.every_photo("copy", "rejected")
    assert len(end.errors) == 1 and "than at the stage before and the same history" in end.errors[0]


# ---------- the figures of one evaluation, and the settings and the evaluation that a forecast names

def wrong_calls(monkeypatch, value, split="val", cells=((2, 1), (0, 3)), photos=None, **figures):
    M = P + "/models/m"
    photos = photos or [*[dict(defective=True, truth="불량", predicted="불량", score=.9)] * 2, dict(defective=True, truth="불량", predicted="양품", score=.9),
                        *[dict(defective=False, truth="양품", predicted="양품", score=.9)] * 3]
    saved = {M + "/results": dict(split=split, confusion=dict(labels=["불량", "양품"], cells=[*map(list, cells)])),
             M + "/evaluation-charts": dict(preview=dict(normalLabels=["양품"], currentDefectThreshold=.6, photos=photos))}
    monkeypatch.setattr(life, "published", saved.get)
    return life.called_wrong(split)(value, {}, (dict(total=6, **figures), dict(id="m", metrics={})), "/api/v2" + P + "/models")


def test_wrong_calls_are_counted_from_every_record_of_the_calls(monkeypatch):
    for split in ("val", "test"):
        assert wrong_calls(monkeypatch, 1, split) and wrong_calls(monkeypatch, 1, split, correct=5)
        for value in (0, 2, None, True, 1.):
            assert not wrong_calls(monkeypatch, value, split), (split, value)
        assert not wrong_calls(monkeypatch, 1, split, correct=6)   # two records of the same photos that differ
    plain = [dict(defective=True, predicted="양품", score=.9), *[dict(defective=False, predicted="양품", score=.9)] * 5]
    assert wrong_calls(monkeypatch, 1, photos=plain) and not wrong_calls(monkeypatch, 1, photos=plain[1:])


@pytest.mark.parametrize("marked", [True, False])
@pytest.mark.parametrize("told, wrong", [(True, 1), (False, 1), (True, 2), (False, 2)])
def test_one_row_of_the_models_answers_for_the_mark_and_for_its_wrong_calls(tmp_path, monkeypatch, marked, told, wrong):
    """The list of the models after the merge: one side reads the mark of a learning that nobody could check, the other counts the calls."""
    folder = tmp_path / "data/projects/part-p/models/m"
    folder.mkdir(parents=True)
    monkeypatch.setenv("MV_DATA", str(tmp_path / "data"))
    if marked:
        (folder / life.product("pass_stops").finished_model.CHECK_FAILED).touch()
    rules, url, model = life.ADDED[life.PROJECT + "/models"], "/api/v2" + P + "/models", dict(id="m", metrics={})
    assert rules[".items[].learningCheckFailed"](told, model, (model, dict(items=[model])), url) is (told is marked)
    monkeypatch.setattr(life, "called_wrong", lambda split: rules[f".items[].metrics.{split}.wrong"])
    assert wrong_calls(monkeypatch, wrong) is (wrong == 1)


def test_the_waiting_time_of_a_detector_is_no_hole_in_another_model(monkeypatch):
    """``lacking`` asks for every addition. This one belongs to a detector, and to every model of the page that writes its nulls."""
    monkeypatch.setattr(life, "WHOLE", True)
    monkeypatch.setattr(life, "step", "compare", raising=False)
    old, new = patience_catalogues()
    for path, said in new.items():
        group = life.grouped("/api/v2" + path)
        assert ".models[].patienceWithWeights" not in life.lacking(group, old[path], said)
        for model in said["models"]:
            model.pop("patienceWithWeights", None)
        enhanced = path.endswith("/enhancement/catalogue")
        assert (".models[].patienceWithWeights" in life.lacking(group, old[path], said)) is enhanced
        asked = any(place[-1] == "patienceWithWeights" for place in life.catalogue_says(old[path], said))
        assert enhanced or asked is (said["task"] == "detection")


def moment(tmp_path, change=lambda pages: None, settings=SETTINGS):
    M = "/api/v2" + P + "/models/m"
    pages = {"/api/v2" + P: {}, "/api/v2" + P + "/models": dict(items=[dict(id="m")]), M + "/results": dict(settingsForecast=dict(settingsRevision=SETTINGS)),
             M + "/routing-forecast": dict(settingsRevision=SETTINGS, evaluationId="b"),
             M + "/evaluations": [dict(id="a", evaluatedAt="2026-12-30"), dict(id="b", evaluatedAt="2026-12-31")]}
    change(pages)
    for i, body in enumerate(pages.values()):
        (tmp_path / str(i)).write_text(json.dumps(body), encoding="utf-8")
        (tmp_path / f"{i}.status").write_text("200", encoding="utf-8")
    (tmp_path / "0.settings").write_text(settings, encoding="utf-8")
    return [*life.one_moment(tmp_path, [*pages])]


def test_a_forecast_names_the_settings_of_the_project_and_the_newest_evaluation(tmp_path):
    M, other = "/api/v2" + P + "/models/m", '"' + "b" * 64 + '"'
    assert moment(tmp_path) == []
    assert moment(tmp_path, lambda pages: (pages[M + "/evaluations"].clear(), pages[M + "/routing-forecast"].update(evaluationId=None))) == []
    for change in (lambda pages: pages[M + "/results"]["settingsForecast"].update(settingsRevision=other), lambda pages: pages[M + "/routing-forecast"].update(settingsRevision=other),
                   lambda pages: pages[M + "/routing-forecast"].update(evaluationId="a"), lambda pages: pages[M + "/routing-forecast"].update(evaluationId=None),
                   lambda pages: pages[M + "/evaluations"].pop()):
        assert len(moment(tmp_path, change)) == 1
    assert moment(tmp_path, settings=other) and moment(tmp_path, settings="")   # both forecasts agree, and the project says something else


# ---------- a call that finds nobody

def test_a_connection_that_fails_says_what_the_unit_does(monkeypatch, tmp_path, capsys):
    import requests

    def run(command, **options):
        answers = dict(systemctl="ActiveState=activating\nSubState=auto-restart\nMainPID=4321\nNRestarts=3\n", ps="  17\n", journalctl="\n".join([
            "Started the web server.", "Traceback in /home/somebody/modu-vision/deploy/run.py", "MV_ADMIN=hunter", "login with password hunter", "set-cookie: hunter",
            "GET /api/session/me hunter", "listening on https://10.1.2.3:8443", "bound to 10.1.2.3", "X MV_KEY=hunter ready", "X MV_PORT=hunter ready"]))
        assert command[0] != "journalctl" or command[command.index("-n") + 1] == "20"
        return SimpleNamespace(stdout=answers[command[0]])

    monkeypatch.setattr(life, "subprocess", SimpleNamespace(run=run, SubprocessError=subprocess.SubprocessError))
    monkeypatch.setattr(life, "step", "continue", raising=False)
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    life.the_unit.told = False
    asked = []

    def refused():
        asked.append(1)
        raise requests.exceptions.ConnectionError("no")

    assert life.attempt("work", refused) is None and len(asked) == 1   # nothing is tried again
    said_ = capsys.readouterr().out.splitlines()
    assert said_[0] == "RESULT continue: no answer: the unit is activating (auto-restart), restarts=3, its main process is 17 s old"
    assert said_[1] == "RESULT continue: no answer: 10 journal lines, 3 of them may be shown" and said_[-1].startswith("FAILED continue: work ConnectionError")
    assert [line.partition("journal: ")[2] for line in said_[2:-1]] == ["Started the web server.", "Traceback in [path]/run.py", "X [setting] ready"]
    assert not any(word in " ".join(said_) for word in ("hunter", "somebody", "10.1.2.3")) and (tmp_path / "failed").exists()
    life.attempt("work", refused)
    assert [line[:6] for line in capsys.readouterr().out.splitlines()] == ["FAILED"]   # the unit is described once
    life.the_unit.told = False
    life.attempt("work", lambda: 1 / 0)   # an answer that is wrong is no missing answer
    assert "no answer" not in capsys.readouterr().out
    monkeypatch.setattr(life.subprocess, "run", lambda *_, **__: (_ for _ in ()).throw(OSError()))
    life.attempt("work", refused)
    assert "the unit is unknown" in capsys.readouterr().out
    life.the_unit.told = False


def test_a_server_that_answers_after_the_last_journal_was_read_has_answered(tmp_path):
    script = Path(life.__file__).with_name("customer_life.sh").read_text(encoding="utf-8")
    recovery = script[script.index("RECOVERY_WAIT="):script.index("\nlistener() {")]

    def after(answers):
        (tmp_path / "up").unlink(missing_ok=True)
        return subprocess.run(["bash", "-c", "set -euo pipefail\n" + recovery + f"""
LIFE=$PWD
unset SECONDS; SECONDS=0
sleep() {{ SECONDS=$((SECONDS+$1)); }}
result() {{ echo "RESULT $*"; }}
fail() {{ echo "FAILED $*"; }}
health() {{ [[ -e up ]] && echo live; }}
journalctl() {{ if ((SECONDS >= 4)) && [[ {answers} == yes ]]; then touch up; fi; echo 'tools/upgrade --return'; }}
recovery @7
"""], cwd=tmp_path, capture_output=True, text=True, check=True, timeout=10).stdout

    assert "revision=live" in after("yes") and "FAILED answered before recovery" in after("yes")
    assert "revision=offline" in after("no") and "FAILED" not in after("no")


# ---------- The same rules on the recorded answers of a healthy life: one wrong value, and the words that find it.

@pytest.fixture(scope="module")
def healthy(tmp_path_factory):
    return life_replay.Life(tmp_path_factory.mktemp("sample"))



def known(kind):
    return lambda life_, url: kind(url) and life_.answers["compare"].get(url) is not None


def new(kind):
    return lambda life_, url: kind(url) and life_.answers["compare"].get(url) is None


LIST, PAGE, VIEW, OPERATION = (lambda url: url.endswith("/decisions")), (lambda url: url.endswith("/photos")), (
    lambda url: url.count("/") == 6 and "/inspections/" in url), (lambda url: url.endswith("/operations-status"))


def decided(rows):
    return next(row for row in rows if row["overrideHistory"] and row["overrideHistory"][-1].get("act"))


def put(change):
    """A change in place, as a function of the answer."""
    return lambda answer: [change(answer), answer][1]


HELD = [
    # against the stage before
    (known(VIEW), put(lambda view: view.update(total=7)), "has another total than at the stage before"),
    (known(PAGE), put(lambda page: page["items"][2].update(defectScore=.99)), "photo 3 has another defectScore than at the stage before"),
    (known(VIEW), put(lambda view: view.update(invalidatedReviewCount=1)), "has another invalidatedReviewCount than at the stage before"),
    (new(VIEW), put(lambda view: view.pop("quickDecisionCount")), "is new and lacks quickDecisionCount"),
    (new(VIEW), put(lambda view: view.update(handledCount=2)), "is new and counts handledCount"),
    (new(PAGE), put(lambda page: page["items"][3].pop("confidence")), "photo 4 lacks confidence"),
    (known(LIST), put(lambda page: page["items"][-1].pop("score")), "the record of photo 6 lacks score"),
    (known(OPERATION), put(lambda page: page.update(omittedInspectionCount=3)), "has another omittedInspectionCount than at the stage before"),
    (known(OPERATION), put(lambda page: page["passCriterion"].update(minimumDefects=1)), "has another minimumDefects in the rule of the pass"),
    # one sample against itself
    (known(LIST), put(lambda page: decided(page["items"])["firstAnswer"].update(verdict="합격")), "two things of its first answer"),
    (known(LIST), put(lambda page: next(row for row in page["items"] if row.get("recordedVerdict")).update(recordedVerdict="불합격")), "two things of the pass that was taken back"),
    (known(LIST), put(lambda page: next(row for row in page["items"] if row["humanVerdict"] == "NG" and row["overrideHistory"][-1].get("act"))["overrideHistory"][-1]["act"].update(verdict="OK")),
     "two things of an entry of its history"),
    (new(VIEW), put(lambda view: view.update(needsReviewCount=4)), "two things of the photos that a person has to see"),
    (new(VIEW), put(lambda view: view.update(decisionVersion=9)), "two things of the decisions on its photos"),
    (new(VIEW), put(lambda view: view["policy"].update(defectThreshold=.9)), "two things of policy"),
    (new(PAGE), put(lambda page: page.update(total=9)), "two things of the length of its list"),
    (new(PAGE), put(lambda page: page["items"][2].update(verdict="NG")), "two things of the call of the model"),
    (new(PAGE), put(lambda page: page["items"][3].update(defectScore=.1)), "two things of defectScore"),
    (new(PAGE), put(lambda page: next(row for row in page["items"] if row.get("previousDecision"))["previousDecision"].update(decision="OK", sourcePhotoId=4)), "names a decision that no person gave"),
    (known(OPERATION), put(lambda page: page["passCriterion"]["facts"].update(missed=5)), "two things of the evaluation, missed"),
    (known(OPERATION), put(lambda page: page["passCriterion"]["certification"].update(met=True)), "two things of the proof of the rule, met"),
    (known(OPERATION), put(lambda page: page.update(activeModelId="job_" + "0" * 32)), "two things of the designated model"),
]


@pytest.mark.parametrize("which, change, words", HELD, ids=[words for *_, words in HELD])
def test_one_wrong_value_in_the_last_sample(healthy, which, change, words):
    root = healthy.lay("continue")
    assert healthy.judge("continue", root) == []
    url, = [url for url in healthy.sample("continue") if which(healthy, url)]
    answer = change(json.loads(healthy.answers["continue"][url][-1][1]))
    (root / "reported").unlink(missing_ok=True)
    said_ = healthy.judge("continue", root, answers={url: json.dumps(answer, ensure_ascii=False)})
    assert any(words in one for one in said_), said_


@pytest.mark.parametrize("change, words", [
    (lambda queue, events: queue.update(last=queue["last"] + 1), "the last number of a queue is not the highest that it gave"),
    (lambda queue, events: next(iter(queue["others"].values())).update(last=7), "the last number of a queue is not the highest that it gave"),
    (lambda queue, events: events.pop(1), "what the receiver took before this stage reads in another way now"),
    (lambda queue, events: events[2].update(message="another"), "what the receiver took before this stage reads in another way now"),
    (lambda queue, events: queue["attempts"].pop(), "the attempts do not continue those of the backup")],
    ids=["a number too high", "of another project", "a receipt is gone", "a receipt says something else", "an attempt is gone"])
def test_one_wrong_value_on_the_way_to_the_receiver(healthy, change, words):
    root = healthy.lay("continue")
    queue = json.loads(healthy.text(healthy.run_of("continue")["queues"][-1]))
    events = [json.loads(line) for line in (root / "received").read_text(encoding="utf-8").splitlines()]
    change(queue, events)
    said_ = healthy.judge("continue", root, queues=[queue], received=events)
    assert any(words in one for one in said_), said_


# ---------- The stages with a snapshot: what two pages say of one thing, what this release always adds, and the queue before the removal.

def first(end, asked=lambda body: True):
    """The address of the first answer that ends so and holds what is asked for."""
    return lambda life_, stage: next(url for url in life_.urls(stage) if url.endswith(end) and life_.answers[stage][url][-1][0] == 200 and asked(json.loads(life_.answers[stage][url][-1][1])))


def lose(*way):
    def change(answer):
        for key in way[:-1]:
            answer = answer[key]
        del answer[way[-1]]
    return put(change)


ADMIN, STORES, DISK = "/server/admin-summary", "/server/backups", "/server/disk-usage"
POLICY_OF = lambda body: (body.get("validationPolicy") or {}).get("passCriterion")
MODELLED = lambda body: body.get("candidate")
COPY = lambda body: body.get("passCopyIssues")
SNAPSHOTS = [
    ("compare", first(STORES), put(lambda body: body["files"].update(count=99)), "two pages say two things of the backups .files.count"),
    ("return", first(ADMIN), put(lambda body: body["backup"]["history"][0].update(photos=99)), "two pages say two things of the backups .history[].photos"),
    ("restore-1", first(ADMIN), put(lambda body: body["backup"]["lastRestore"].update(decisions=99)), "two pages say two things of the backups .lastRestore.decisions"),
    ("compare", first("/review/settings", POLICY_OF), put(lambda body: body["validationPolicy"]["passCriterion"].update(approvalRevision="0" * 64)), "two pages say two things of the policy .passCriterion.approvalRevision"),
    ("compare", first("/designation-preview", MODELLED), put(lambda body: body["candidateTraining"].update(passThreshold=.5)), "two pages say two things of the pass line of a model .line"),
    ("compare", first("/models", lambda body: any((one["metrics"].get("test") or {}).get("missed") for one in body["items"])),
     put(lambda body: next(one for one in body["items"] if (one["metrics"].get("test") or {}).get("missed"))["metrics"]["test"].update(misclassifiedDefects=3)), "two pages say two things of the evaluation of a model .misclassifiedDefects"),
    ("restore-2", first(DISK), put(lambda body: body["bytes"].update(models=1)), "does not have the sum of its projects models"),
    ("compare", first(ADMIN), put(lambda body: body["alerts"].update(copyNotices=2)), "does not count the copies that the pages of the projects name"),
    ("compare", first("/operations-status", COPY), lose("passCriterion", "certification"), "lacks what this release adds .passCriterion.certification"),
    ("compare", first("/routing-forecast"), lose("modelUse"), "lacks what this release adds .modelUse"),
    ("compare", first("/results", lambda body: body.get("evaluationFacts")), lose("evaluationFiles"), "lacks what this release adds .evaluationFiles"),
    ("compare", first("/operations-status", COPY), lose("passCopyIssues", "items", 0, "inPassFolder"), "adds .passCopyIssues"),
    ("compare", first("/operations-status", COPY), put(lambda body: body["passCopyIssues"]["items"][0].update(inPassFolder=True)), "adds .passCopyIssues"),
    ("compare", first("/operations-status", COPY), put(lambda body: body["passCopyIssues"]["items"][0].update(place="불합격")), "adds .passCopyIssues"),
    ("compare", first("/designation-preview", MODELLED), put(lambda body: body["candidateMisses"].update(missed=4)), "adds .candidateMisses"),
    ("compare", first("/training/estimate", lambda body: body.get("heldOutOutlook")), put(lambda body: body["heldOutOutlook"].update(defects=99)), "adds .heldOutOutlook"),
    ("compare", first("/training/estimate", lambda body: body.get("evaluationSample")), put(lambda body: body["evaluationSample"].update(defects=99)), "adds .evaluationSample"),
    ("compare", first("/routing-forecast", lambda body: not body["stored"]["split"]), put(lambda body: body["stored"].update(missed=0)), "counts misses where nothing was evaluated"),
    ("return", first("/operations-status"), lose("retryingAlerts"), ".retryingAlerts"),
    ("reinstall", first(ADMIN), lose("alerts", "heldAlerts"), "does not say what the queue holds .alerts"),
    ("remove", first("/decision-webhook"), lose("pendingCount"), "does not say what the queue holds .pendingCount"),
    ("remove", first("/review/settings", POLICY_OF), put(lambda body: body["validationPolicy"]["counts"].update(total=99)), "differs from the answer after the restore .validationPolicy.counts.total"),
    ("remove", first(ADMIN), put(lambda body: body["alerts"].update(projectsWithIssues=1)), "does not count what it lists .alerts.projectsWithIssues"),
    ("remove", first("/server/upgrade-readiness"), put(lambda body: body.update(installedRevision="0" * 40)), "two pages say two things of the release .revision"),
]


@pytest.mark.parametrize("stage_, where, change, words", SNAPSHOTS, ids=[f"{one[0]}: {one[-1]} {i}" for i, one in enumerate(SNAPSHOTS)])
def test_one_wrong_value_in_a_snapshot(healthy, stage_, where, change, words):
    root = healthy.lay(stage_)
    assert healthy.judge(stage_, root) == []
    url = where(healthy, stage_)
    answer = change(json.loads(healthy.answers[stage_][url][-1][1]))
    said_ = healthy.judge(stage_, healthy.lay(stage_), answers={url: json.dumps(answer, ensure_ascii=False)})
    assert any(words in one for one in said_), said_


@pytest.mark.parametrize("stage_, change, words", [
    ("compare", lambda queue, events: queue.update(last=99), "the last number of a queue is not the highest that it gave"),
    ("restore-1", lambda queue, events: queue["bodies"].clear(), "the waiting notices and their texts are not the same ones"),
    ("remove", lambda queue, events: queue.update(address=False), "the receiver that was registered again is unknown"),
    ("remove", lambda queue, events: next(iter(queue["others"].values())).update(address=True), "a receiver is registered or gone, and nobody did it"),
    ("reinstall", lambda queue, events: queue.update(address=False), "a receiver is registered or gone, and nobody did it"),
    ("remove", lambda queue, events: events[5].update(message="another"), "listener history changed"),
    ("return", lambda queue, events: events[15].update(delivery="99"), "listener history changed"),
    ("remove", lambda queue, events: events.pop(), "a recorded delivery did not arrive")],
    ids=["a number too high", "a text is gone", "the receiver is gone", "a receiver of another project", "the receiver is gone again", "an old receipt", "a receipt of the stage between", "the last receipt is gone"])
def test_one_wrong_value_in_the_queue_of_a_snapshot(healthy, stage_, change, words):
    root = healthy.lay(stage_)
    queues = [json.loads(healthy.text(one)) for one in healthy.run_of(stage_)["queues"]]
    events = [json.loads(line) for line in (root / "received").read_text(encoding="utf-8").splitlines()]
    change(queues[-1], events)
    queues = [queues[-1] if one and one["address"] is queues[-1]["address"] else one for one in queues[:-1]] + queues[-1:]
    said_ = healthy.judge(stage_, root, queues=queues, received=events)
    assert any(words in one for one in said_), said_

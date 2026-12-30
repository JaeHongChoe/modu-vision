"""The notices and the write restriction in the customer journey (scripts/acceptance/customer_api.py).

Both move without the release: a notice that nobody took is tried again, and the restriction is measured when a service is
registered. So they are held against the queue in the backup and against the running service, and these cases say what refuses."""
from copy import deepcopy
import json
from pathlib import Path
import tarfile
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records
from backend.tests.test_closed_release_answers_2026_12_30 import comparison
from scripts.acceptance import customer_api as journey

WEBHOOK, STATUS, SERVER = journey.NOTICES


def at(second):
    return f"2026-12-30T00:{second // 60:02}:{second % 60:02}+00:00"


def tried(number, second, attempt, status=None, error="timeout", kind="decision"):
    return [number, at(second), attempt, status, error, kind]


# Before the backup: the test notice arrived, two decisions and an alert did not.
BACKUP = dict(address=True, last=4, failed=[], retried=[4],
              waiting=[[2, "decision", 2, "p2"], [3, "decision", 1, "p3"], [4, "drift_alert", 1, None]],
              attempts=[tried(2, 9, 2), tried(4, 7, 1, kind="drift_alert"), tried(3, 5, 1), tried(2, 3, 1),
                        tried(1, 1, 1, 204, None, "test")])
# After the update: the first decision arrived, the rest was tried again, and a notice of the certificate was written.
LATER = dict(address=True, last=5, failed=[], retried=[4, 5],
             waiting=[[3, "decision", 2, "p3"], [4, "drift_alert", 2, None], [5, "certificate_ending", 1, None]],
             attempts=[tried(5, 40, 1, kind="certificate_ending"), tried(4, 35, 2, kind="drift_alert"), tried(3, 33, 2),
                       tried(2, 30, 3, 204, None), *BACKUP["attempts"]])
RECEIVED = [dict(delivery="1", type="test", arrivedAt=1.), dict(delivery="2", decisionId="p2", arrivedAt=30.)]
# A restore of the backup has no address. The certificate of the restored server is one alert more.
RESTORED = BACKUP | dict(address=False, last=9, waiting=[*BACKUP["waiting"], [9, "certificate_ending", 0, None]])


def changed(queue, change):
    out = deepcopy(queue)
    change(out)
    return out


def test_attempts_go_on_after_the_backup_and_stand_still_without_an_address():
    assert journey.notices_follow(BACKUP, BACKUP, RECEIVED[:1]) == set()
    assert journey.notices_follow(BACKUP, LATER, RECEIVED) == set()
    assert journey.notices_follow(BACKUP, RESTORED, RECEIVED) == set()


REFUSED = {
    "an attempt of the backup is gone": (LATER, lambda q: q["attempts"].pop(-2), "do not continue"),
    "two attempts changed places": (LATER, lambda q: q["attempts"].insert(5, q["attempts"].pop(6)), "do not continue"),
    "a later attempt is older than the backup": (LATER, lambda q: q["attempts"].__setitem__(3, tried(2, 2, 3, 204, None)), "do not continue"),
    "an attempt was left out": (LATER, lambda q: q["attempts"].__setitem__(1, tried(4, 35, 3, kind="drift_alert")), "do not continue"),
    "an attempt was counted twice": (LATER, lambda q: q["attempts"].__setitem__(1, tried(4, 35, 1, kind="drift_alert")), "do not continue"),
    "a delivered notice was sent again": (LATER, lambda q: q["attempts"].insert(0, tried(1, 50, 2, 204, None, "test")), "do not continue"),
    "one delivered since was sent again": (LATER, lambda q: q["attempts"].insert(0, tried(2, 50, 4, 204, None)), "do not continue"),
    "a delivered notice waits": (LATER, lambda q: q["waiting"].append([1, "test", 1, None]), "delivered notice waits again"),
    "a waiting decision vanished": (LATER, lambda q: q["waiting"].pop(0), "waiting notice is lost"),
    "a waiting alert vanished": (LATER, lambda q: q["waiting"].pop(1), "waiting notice is lost"),
    "the attempts of a waiting notice went back": (LATER, lambda q: q["waiting"][0].__setitem__(2, 0), "waiting notice changed"),
    "a restore forgot an attempt": (RESTORED, lambda q: q["attempts"].pop(), "not those of the backup"),
    "a restore sent something": (RESTORED, lambda q: q["attempts"].insert(0, tried(3, 60, 2)), "not those of the backup"),
    "a restore lost a held decision": (RESTORED, lambda q: q["waiting"].pop(0), "does not wait"),
    "a restore wrote a decision": (RESTORED, lambda q: q["waiting"].append([10, "decision", 0, "p1"]), "no alert"),
}


@pytest.mark.parametrize("queue, change, said", REFUSED.values(), ids=REFUSED)
def test_what_a_queue_must_not_do(queue, change, said):
    assert any(said in wrong for wrong in journey.notices_follow(BACKUP, changed(queue, change), RECEIVED))


def test_a_number_that_had_left_the_queue_before_the_backup_does_not_come_back():
    backup = BACKUP | dict(last=8)
    for change in (lambda q: q["waiting"].append([7, "decision", 0, "p7"]), lambda q: q["attempts"].insert(0, tried(7, 50, 1))):
        assert "a notice that had left the queue is there again" in journey.notices_follow(
            backup, changed(BACKUP | dict(last=8), change), RECEIVED)


def test_a_decision_may_go_out_under_a_later_number_or_with_the_notice_of_the_update():
    gone = changed(LATER, lambda q: q["waiting"].pop(0))
    assert journey.notices_follow(BACKUP, gone, RECEIVED)
    later = changed(gone, lambda q: q["waiting"].append([6, "decision", 0, "p3"]))
    assert "a waiting notice is lost" in journey.notices_follow(BACKUP, later, RECEIVED)   # nothing says that it replaced number 3
    replaced = changed(later, lambda q: q["attempts"].insert(0, tried(3, 70, 3, None, "superseded")))
    assert not journey.notices_follow(BACKUP, replaced, RECEIVED)
    # The one notice of an update excuses the decisions it counts, and says how many these are.
    told = dict(delivery="6", type="passes_changed", change="closed", ended=1, standing=0)
    counted = gone | dict(covered=[["closed", "p3"]], summaries=[])
    assert not journey.notices_follow(BACKUP, counted, [*RECEIVED, told])
    for queue, event in ((gone, told), (counted, told | dict(ended=0)), (counted, told | dict(change="another")),
                         (counted | dict(covered=[["closed", "p2"]]), told)):
        assert "a waiting notice is lost" in journey.notices_follow(BACKUP, queue, [*RECEIVED, event])


def test_a_number_goes_on_for_the_one_it_replaced():
    """A notice that says something else now leaves under a new number, with the attempts of the old one."""
    replaced = [tried(6, 60, 3), tried(2, 50, 3, None, "superseded"), *BACKUP["attempts"]]
    assert journey.continued(BACKUP["attempts"], replaced, BACKUP["waiting"])
    assert not journey.continued(BACKUP["attempts"], [tried(6, 60, 4), *replaced[1:]], BACKUP["waiting"])
    now = changed(BACKUP, lambda q: q["waiting"].__setitem__(0, [6, "decision", 3, "p2"])) | dict(last=6, attempts=replaced)
    assert journey.notices_follow(BACKUP, now, RECEIVED[:1]) == set()


def test_more_attempts_than_the_list_shows_still_keep_their_order():
    """Nothing of the list in the backup is left when more than 20 attempts followed."""
    many = [tried(3, 100 + n, 5 + n) for n in reversed(range(20))]
    assert journey.continued(BACKUP["attempts"], many, BACKUP["waiting"])
    assert not journey.continued(BACKUP["attempts"], [*many[:4], many[5], many[4], *many[6:]], BACKUP["waiting"])
    assert not journey.continued(BACKUP["attempts"], [*many[:-1], tried(3, 100, 1)], BACKUP["waiting"])
    assert not journey.continued(BACKUP["attempts"], many[:19], BACKUP["waiting"])


def answers(queue):
    """What the server says of a queue, on the three pages that show it."""
    alerts = [row for row in queue["waiting"] if row[1] not in ("decision", "test")]
    retried = [row for row in alerts if queue["address"] and row[0] in queue["retried"]]
    numbers = dict(retryingAlerts=len(retried), heldAlerts=0 if queue["address"] else len(alerts))
    named = {name: ["project1"] for name, count in numbers.items() if count}
    keys = "deliveryId", "attemptedAt", "attempt", "status", "error", "type"
    status = dict(retryingAlerts=[dict(deliveryId=row[0], type=row[1], attempts=row[2]) for row in retried])
    if not queue["address"]:
        status["receiverReentry"] = dict(heldCount=len(queue["waiting"]))
    return {WEBHOOK: dict(pendingCount=len(queue["waiting"]), attempts=[dict(zip(keys, row)) for row in queue["attempts"]]),
            STATUS: status,
            SERVER: dict(alerts=dict(numbers, projectIdsByAlert=named, projectsWithIssues=len(named),
                                     affectedProjects=[dict(id="project1")] if named else []))}


@pytest.fixture
def base(tmp_path, monkeypatch):
    (tmp_path / "base").write_text("/projects/project1", encoding="utf-8")
    monkeypatch.setattr(journey, "root", tmp_path, raising=False)
    return tmp_path


@pytest.mark.parametrize("queue, now", [(BACKUP, BACKUP), (BACKUP, LATER), (LATER, LATER), (RESTORED, RESTORED)])
def test_an_answer_between_two_looks_at_the_queue_says_what_it_holds(base, queue, now):
    for group, answer in answers(queue).items():
        assert journey.notices_told(group, answer, BACKUP, now) == set(), group


def test_what_arrived_is_what_the_server_sent():
    alert = [dict(delivery=str(number), type=kind) for number, kind in ((4, "drift_alert"),)]
    assert journey.receipts_match(BACKUP, LATER, RECEIVED, 1) == set()
    assert journey.receipts_match(BACKUP, LATER, [*RECEIVED, *alert], 1) == set()   # it arrived, the answer was lost
    assert journey.receipts_match(BACKUP, LATER, RECEIVED[:1], 1)   # the delivery of number 2 is recorded
    assert journey.receipts_match(BACKUP, LATER, [*RECEIVED, *[dict(alert[0], type="test")]], 1)


FALSE = {
    "an attempt is not shown": (LATER, WEBHOOK, lambda a: a["attempts"].pop(1), ".attempts"),
    "another kind": (LATER, WEBHOOK, lambda a: a["attempts"][0].update(type="test"), ".attempts"),
    "fewer wait": (LATER, WEBHOOK, lambda a: a.update(pendingCount=1), ".pendingCount"),
    "a held one is not counted": (RESTORED, WEBHOOK, lambda a: a.update(pendingCount=3), ".pendingCount"),
    "a retried alert is not named": (LATER, STATUS, lambda a: a["retryingAlerts"].pop(0), ".retryingAlerts"),
    "a decision is named as an alert": (
        LATER, STATUS, lambda a: a["retryingAlerts"].append(dict(deliveryId=3, type="drift_alert", attempts=2)), ".retryingAlerts"),
    "a restore says that it tries again": (
        RESTORED, STATUS, lambda a: a["retryingAlerts"].append(dict(deliveryId=4, type="drift_alert", attempts=1)), ".retryingAlerts"),
    "the notices to take over": (RESTORED, STATUS, lambda a: a["receiverReentry"].update(heldCount=0), ".receiverReentry.heldCount"),
    "no alert is tried again": (LATER, SERVER, lambda a: a["alerts"].update(retryingAlerts=0), ".alerts.retryingAlerts"),
    "no alert is held": (RESTORED, SERVER, lambda a: a["alerts"].update(heldAlerts=0), ".alerts.heldAlerts"),
    "the project is not named": (
        RESTORED, SERVER, lambda a: a["alerts"]["projectIdsByAlert"].clear(), ".alerts.projectIdsByAlert.heldAlerts"),
}


@pytest.mark.parametrize("queue, group, change, place", FALSE.values(), ids=FALSE)
def test_an_answer_that_the_queue_contradicts(base, queue, group, change, place):
    answer = answers(queue)[group]
    change(answer)
    assert place in journey.notices_told(group, answer, BACKUP, queue)


def test_only_what_the_queue_proves_leaves_the_comparison():
    for group in journey.NOTICES:
        later, restored = (journey.still(group, answers(queue)[group]) for queue in (LATER, RESTORED))
        later.pop("receiverReentry", None), restored.pop("receiverReentry", None)
        assert later == restored
    other = answers(LATER)[SERVER]
    other["alerts"]["projectIdsByAlert"]["failedAlerts"] = ["project1"]
    assert journey.still(SERVER, other)["alerts"]["affectedProjects"] == [dict(id="project1")]


@pytest.mark.parametrize("address", [True, False, None])   # None: a backup of the published version, without the row
def test_the_queue_is_read_from_a_folder_and_from_a_backup(base, address):
    """Another project has a queue of its own."""
    tmp_path = base
    for name in ("설치본-project1", "another-project2"):
        folder = tmp_path / "data/projects" / name / "v2"
        folder.mkdir(parents=True)
        with decision_records.connection(folder) as db:
            if name == "another-project2":
                db.execute("insert into mes.outbox(body) values(?)", (json.dumps(dict(type="drift_alert")),))
            else:
                if address is not None:
                    db.execute("insert into mes.hook values(1,?,'secret')", ("https://receiver.invalid" if address else None,))
                for number, kind, attempts, decision in BACKUP["waiting"]:
                    body = dict(decisionId=decision) if kind == "decision" else dict(type=kind)
                    db.execute("insert into mes.outbox(id,body,attempts) values(?,?,?)", (number, json.dumps(body), attempts))
                db.execute("insert into mes.alert_first_failure values(4,0)")
                db.executemany("""insert into mes.delivery_attempts(outbox_id,at,attempt,http_status,error,kind)
                                  values(?,?,?,?,?,?)""", reversed(BACKUP["attempts"]))
            db.commit()
    with tarfile.open(tmp_path / "backup.tar.gz", "w:gz") as archive:
        archive.add(tmp_path / "data/projects", "projects")
    for source in (tmp_path / "data", tmp_path / "backup.tar.gz"):
        queue = journey.notices_in(source)
        assert {name: queue[name] for name in BACKUP} == BACKUP | dict(address=bool(address))
        assert [number for number, _ in queue["bodies"]] == [2, 3, 4] and queue["covered"] == queue["summaries"] == []


MOUNTS = """21 1 8:1 / / {root} - ext4 /dev/root rw
22 21 8:1 /home /home {home} - ext4 /dev/root rw
23 22 8:1 /home/site/my\\040data /home/site/my\\040data {data} - ext4 /dev/root rw
"""


@pytest.mark.parametrize("held, told, program, data, right", [
    ("applied", "applied", False, True, True), ("unrestricted", "unrestricted", True, True, True),
    ("disabled", "disabled", True, True, True), (None, "unknown", False, True, True), (None, "unknown", True, True, True),
    ("applied", "unknown", False, True, False), (None, "applied", False, True, False),
    ("applied", "applied", True, True, False),   # says that it is confined and is not
    ("unrestricted", "unrestricted", False, True, False), ("applied", "applied", False, False, False)])
def test_the_write_restriction_is_that_of_the_running_service(held, told, program, data, right):
    wrong = journey.restriction_told(dict(writeRestriction=told), dict(held=held, program=program, data=data))
    assert (wrong == set()) is right


def test_a_server_started_by_hand_knows_no_restriction():
    assert journey.restriction_told(dict(writeRestriction="unknown"), None) == set()
    assert journey.restriction_told(dict(writeRestriction="applied"), None)


def test_what_the_service_can_write_is_read_from_its_mounts(tmp_path, monkeypatch):
    confined = MOUNTS.format(root="ro,relatime", home="ro", data="rw,relatime")
    assert not journey.writable(confined, journey.Path("/home/site/program"))
    assert journey.writable(confined, journey.Path("/home/site/my data"))
    assert journey.writable(confined + "24 22 8:1 / /home rw - ext4 /dev/root rw\n", journey.Path("/home/site/program"))
    shown = "MainPID=1\nEnvironment=LANG=C MODU_SERVICE_WRITE_RESTRICTION=applied OTHER=1\n"
    monkeypatch.setattr(journey.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=shown.replace("=1\n", "=0\n", 1)))
    assert journey.service() is None   # it does not run


def test_a_service_that_cannot_be_read_is_not_a_missing_one(monkeypatch):
    def refused(*args, **options):
        raise journey.subprocess.CalledProcessError(1, "systemctl")

    monkeypatch.setattr(journey.subprocess, "run", refused)
    monkeypatch.delenv("MV_TEAM_UNIT", raising=False)
    assert journey.service() is None   # no service manager: started by hand
    monkeypatch.setenv("MV_TEAM_UNIT", "modu-team.service")   # the journey registered it
    assert journey.restriction_told(dict(writeRestriction="unknown"), journey.service())


def test_the_reasons_of_a_hold_are_those_of_the_product(monkeypatch):
    """The product puts the first one together by the release, so it is asked for it (test_life_sentences_2026_12_30.py)."""
    from backend.api.v2 import designation
    from backend.tests.test_upgrade_report_words_2026_12_30 import _upgrade_notice

    nothing = designation.model_criterion({}, dict(activeModelId=None), None, None)
    assert (_upgrade_notice(monkeypatch), nothing["certification"]["notice"]) == journey.UNPROVEN


@pytest.fixture
def journeyed(tmp_path, monkeypatch, capsys):
    """The whole comparison, as the journey runs it: the queue beside the answers, and a page about the gates before them."""
    def said(queue, url="https://receiver.invalid", **more):
        told = answers(queue)
        receiver = dict(enabled=bool(url), url=url, configuredBy="admin" if url else None, **more)
        return {"/projects": dict(items=[]), "/home": dict(items=[]), "/projects/project1/decision-webhook": told[WEBHOOK] | receiver,
                "/server/admin-summary": told[SERVER]}

    read = comparison(said(BACKUP), tmp_path, monkeypatch, capsys)
    (tmp_path / "before.notices").write_text(json.dumps(dict(BACKUP, at=10)), encoding="utf-8")
    (tmp_path / "received").write_text("".join(json.dumps(event) + "\n" for event in RECEIVED), encoding="utf-8")
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    monkeypatch.setattr(journey, "service", lambda: None)

    def step(name, queue, change=lambda told: None):
        told = said(queue, reentryRequired=False) if queue["address"] else said(queue, None, reentryRequired=True)
        change(told)
        monkeypatch.setattr(journey, "notices_in", lambda source: queue)
        return read(name, told)
    return step


def test_the_whole_comparison_holds_the_notices_against_their_queue(journeyed):
    for name, queue in (("compare", LATER), ("restore-1", RESTORED), ("restore-2", RESTORED)):
        assert journeyed(name, queue) == []


@pytest.mark.parametrize("name, queue", [("compare", LATER), ("restore-1", RESTORED)])
@pytest.mark.parametrize("path, change", [
    ("/projects/project1/decision-webhook", lambda told: told.update(pendingCount=9)),
    ("/projects/project1/decision-webhook", lambda told: told["attempts"].pop()),
    ("/server/admin-summary", lambda told: told["alerts"].update(heldAlerts=7))])
def test_the_whole_comparison_refuses_what_the_queue_does_not_hold(journeyed, name, queue, path, change):
    assert journeyed("compare", LATER) == []
    assert any("does not say what the queue holds" in line for line in journeyed(name, queue, lambda told: change(told[path])))


@pytest.mark.parametrize("name, queue, held, refused", [
    ("compare", LATER, None, False),   # an update keeps the unit of the published version, which holds no measurement
    ("restore-1", RESTORED, None, True), ("restore-2", RESTORED, "unknown", True), ("restore-1", RESTORED, "unrestricted", False)])
def test_only_a_unit_of_the_published_version_may_not_know_its_restriction(journeyed, monkeypatch, name, queue, held, refused):
    def told(value):
        return lambda answers: answers["/server/admin-summary"].update(writeRestriction=value)

    monkeypatch.setattr(journey, "service", lambda: dict(held=None, program=True, data=True))
    assert journeyed("compare", LATER, told("unknown")) == []
    monkeypatch.setattr(journey, "service", lambda: dict(held=held, program=True, data=True))
    failed = [line for line in journeyed(name, queue, told(held or "unknown")) if "measured nothing" in line]
    assert bool(failed) is refused

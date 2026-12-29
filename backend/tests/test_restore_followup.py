"""After a restore nothing may stay silent: verdict notices, operating models, live inspections (review F-03, F-04, F-08)."""
from contextlib import closing
from datetime import datetime
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request

from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest

from backend import team_restore
from backend.api.v2 import decision_records, inspection, notice_follow, operations_status, restored_passes, unread_notices
from backend.main import create_app
from backend.tests.folder_admin import admin_client, grant
from backend.tests.test_api_v2 import create, png
from backend.tests.test_crosscheck_verdict import decide as answer, stored_evaluation_pass, terminal, upload  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, later
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_deleted_reject_2026_12_23 import CODE as DELETED_REJECT, deleted
from backend.tests.test_notice_follow_2026_12_23 import announced, drain, told
from backend.tests.test_one_verdict_at_every_exit import PASS, REJECT, Case, _undo, rejected_elsewhere
from backend.tests.test_operating_model import mark_designated
from backend.tests.test_record_recovery_2026_12_23 import answer as word, key, kept_bytes, receipt, spoil, two_passes
from backend.tests.test_review_verdict_fixes_2026_12_18 import other_photo
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import percent

SENTENCE = "판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오."
STOPPED = "복원 또는 데이터 폴더 이동 뒤 중지되었습니다. 폴더 승인을 다시 받은 뒤 시작하십시오."
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name in ("MODU_INSPECTION_ROOTS", "MODU_INSPECTION_FOLDERS", "PRETRAINED_WEIGHTS_CACHE_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))


@pytest.fixture
def receiver(monkeypatch):
    """A listener of our own. Only the address rule and TLS are replaced; the notice goes over a real connection."""
    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            got.append((int(self.headers["X-Modu-Delivery-Id"]), json.loads(body)))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(url, data, headers):
        assert url == "https://receiver.test/mes"
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/", data=data, headers=headers)
        return urllib.request.urlopen(request, timeout=5).status

    monkeypatch.setattr(decision_records.webhook_transport, "destination", lambda url: None)
    monkeypatch.setattr(decision_records.webhook_transport, "post", post)
    yield got
    server.shutdown()
    server.server_close()


def client(root):
    app = create_app(project_dir=str(root / "projects"))
    return TestClient(app, headers={"X-Vision-Token": app.state.api_token})


def store_of(root, pid):
    return next((root / "projects").glob(f"*-{pid}/v2"))


def decide(root, pid, name, at="2026-06-03T01:01:02+09:00"):
    with decision_records.connection(store_of(root, pid)) as db:
        decision_records.save(db, dict(decisionId=name, time=at, modelId="a", source="run", verdict="불합격",
                                       initialVerdict="불합격", overrideHistory=[]))


def queued(root, pid):
    with closing(sqlite3.connect(store_of(root, pid) / decision_records.FILE)) as db:
        return [(number, json.loads(body).get("decisionId")) for number, body in
                db.execute("select id,body from outbox order by id")]


def moved(source, tmp_path, name="restored", **kwargs):
    archive = tmp_path / f"{name}.tar.gz"
    team_restore.backup(source, archive)
    team_restore.restore(tmp_path / name, archive, **kwargs)
    return tmp_path / name


@pytest.fixture
def two_projects(tmp_path, receiver):
    root = tmp_path / "source"
    with client(root) as api:
        notified, quiet = create(api, "통보"), create(api, "통보 없음")
        saved = api.put(f"/api/v2/projects/{notified}/decision-webhook", json={"url": "https://receiver.test/mes"})
        assert saved.status_code == 200
    decide(root, notified, "before")
    decide(root, quiet, "before")
    return root, notified, quiet, saved.json()["secret"]


def test_a_restored_project_holds_its_notices_until_a_receiver_is_registered(two_projects, tmp_path, receiver):
    source, pid, quiet, secret = two_projects
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(source, archive)
    with tarfile.open(archive) as tar:
        content = b"".join(tar.extractfile(item).read() for item in tar if item.isfile())
        receivers = json.loads(tar.extractfile(team_restore.MANIFEST).read())["receivers"]
    assert receivers == [str((store_of(source, pid) / decision_records.FILE).relative_to(source))]
    assert b"receiver.test" not in content and secret.encode() not in content
    # The original server went on after the backup; the receiver knows the numbers it used.
    for number in range(5):
        decide(source, pid, f"after-{number}")
    known = {number for number, _ in queued(source, pid)}
    root = tmp_path / "restored"
    team_restore.restore(root, archive)

    base = f"/api/v2/projects/{pid}"
    with client(root) as api:
        status = api.get(base + "/operations-status").json()
        assert status["receiverReentry"] == {"message": SENTENCE, "heldCount": 1}
        state = api.get(base + "/decision-webhook").json()
        assert state["reentryRequired"] and not state["enabled"] and state["url"] is None
        assert api.post(base + "/decision-webhook/test").json()["code"] == "webhook_disabled"

        decide(root, pid, "one", "2026-06-04T09:00:00+09:00")
        decide(root, pid, "two", "2026-06-04T09:05:00+09:00")
        decision_records.deliver(store_of(root, pid))
        assert not receiver
        rows = queued(root, pid)
        assert [name for _, name in rows] == ["before", "one", "two"]
        assert not known & {number for number, name in rows if name != "before"}, "the receiver would drop these"
        assert api.get(base + "/operations-status").json()["receiverReentry"]["heldCount"] == 3

        assert api.put(base + "/decision-webhook", json={"url": "https://receiver.test/mes"}).status_code == 200
        deadline = time.monotonic() + 20
        while len(receiver) < 3 and time.monotonic() < deadline:
            decision_records.deliver(store_of(root, pid))
        assert [body["decisionId"] for _, body in receiver] == ["before", "one", "two"]
        assert [body["time"] for _, body in receiver][1:] == ["2026-06-04T09:00:00+09:00", "2026-06-04T09:05:00+09:00"]
        assert [number for number, _ in receiver][1:] == [number for number, _ in rows][1:]
        # The one that waited in the backup can have been delivered since: it says so again under a number of its own.
        assert receiver[0][0] not in known and receiver[0][0] > rows[-1][0]
        assert api.get(base + "/operations-status").json()["receiverReentry"] is None
        assert not api.get(base + "/decision-webhook").json()["reentryRequired"]


def test_a_notice_the_original_server_could_not_compare_is_only_held_for_the_receiver_after_a_restore(two_projects, tmp_path):
    """The original server held a pass because it could not read the project. The restored project can be read, and
    nothing is sent before a receiver is registered: only that reason is shown."""
    source, pid, _, _ = two_projects
    with decision_records.connection(store_of(source, pid)) as db:
        db.execute("update mes.outbox set held=3")
        assert decision_records.held_notices(db) == 1
    root = moved(source, tmp_path)
    with client(root) as api:
        status = api.get(f"/api/v2/projects/{pid}/operations-status").json()
        assert status["receiverReentry"]["heldCount"] == 1 and status["heldNotices"] is None
        assert api.get("/api/v2/server/admin-summary").json()["alerts"]["heldNotices"] == 0
    with decision_records.connection(store_of(source, pid)) as db:
        assert decision_records.held_notices(db) == 1, "a backup changes nothing in its source"


def test_only_the_last_word_of_a_decision_leaves_after_a_restore(two_projects, tmp_path, receiver):
    """What was queued before the backup, and changed again before the receiver came back, is not sent."""
    source, pid, _, _ = two_projects
    root = moved(source, tmp_path)
    base = f"/api/v2/projects/{pid}"
    with client(root) as api:
        with decision_records.connection(store_of(root, pid)) as db:
            db.execute("begin immediate")
            body = db.execute("select body from mes.decisions where id='before'").fetchone()[0]
            decision_records.queue_notice(db, "before", body)
        assert len(queued(root, pid)) == 2
        assert api.put(base + "/decision-webhook", json={"url": "https://receiver.test/mes"}).status_code == 200
        deadline = time.monotonic() + 20
        while queued(root, pid) and time.monotonic() < deadline:
            decision_records.deliver(store_of(root, pid))
        attempts = api.get(base + "/decision-webhook").json()["attempts"]
    assert [body["decisionId"] for _, body in receiver] == ["before"]
    assert receiver[0][1]["noticeRevision"] > 0
    assert [row["error"] for row in attempts if row["error"]] == ["superseded"]


def test_a_reject_that_waited_in_the_backup_is_newer_than_what_the_receiver_got_since(two_projects, tmp_path, receiver):
    """The original server delivered the reject after the backup and then a pass. The receiver follows the highest
    revision, so the reject of the restored server needs one of its own."""
    source, pid, _, _ = two_projects
    archive = tmp_path / "backup.tar.gz"
    old, = queued(source, pid)
    with decision_records.connection(store_of(source, pid)) as db:
        revision = decision_records._notice_revision(db, "before")
    team_restore.backup(source, archive)
    with decision_records.connection(store_of(source, pid)) as db:
        since = decision_records._new_revision(db, "before")   # the last one the original server used
    time.sleep(.01)
    root = tmp_path / "restored"
    team_restore.restore(root, archive)
    with decision_records.connection(store_of(root, pid)) as db:
        assert tuple(db.execute("select id,revision from mes.outbox").fetchone()) == (old[0], revision)
    with client(root) as api:
        api.put(f"/api/v2/projects/{pid}/decision-webhook", json={"url": "https://receiver.test/mes"}).raise_for_status()
        until(lambda: decision_records.deliver(store_of(root, pid)) is False and receiver)
    (number, sent), = receiver
    # A receiver that already accepted the original number must see this correction.
    assert number > old[0] + 10_000_000
    assert sent["decisionId"] == "before" and sent["verdict"] == "불합격" and sent["noticeRevision"] > since


def test_a_held_reject_that_cannot_be_read_is_queued_anew_when_the_receiver_is_back(two_projects, tmp_path, receiver):
    """Registering the address takes damaged entries out of the queue. After a restore the queue is kept, so what such an
    entry was about still has to be told."""
    source, pid, _, _ = two_projects
    root = moved(source, tmp_path)
    with decision_records.connection(store_of(root, pid)) as db:
        assert db.execute("update mes.outbox set body='{\"dec'").rowcount == 1
    with client(root) as api:
        api.put(f"/api/v2/projects/{pid}/decision-webhook", json={"url": "https://receiver.test/mes"}).raise_for_status()
        until(lambda: decision_records.deliver(store_of(root, pid)) is False and receiver)
    (_, sent), = receiver
    assert sent["decisionId"] == "before" and sent["verdict"] == "불합격"


def test_a_record_told_as_no_pass_is_told_again_after_a_restore(two_projects, tmp_path, receiver):
    source, pid, _, _ = two_projects
    with decision_records.connection(store_of(source, pid)) as db:
        db.execute("delete from mes.outbox")   # delivered; a pass of it had been told before
        db.execute("insert into mes.notice_told(id,verdict,sure) values('before','불합격',1)")
        since = decision_records._notice_revision(db, "before")
    root = moved(source, tmp_path)
    with client(root) as api:
        api.put(f"/api/v2/projects/{pid}/decision-webhook", json={"url": "https://receiver.test/mes"}).raise_for_status()
        until(lambda: decision_records.deliver(store_of(root, pid)) is False and receiver)
        for _ in range(5):
            decision_records.deliver(store_of(root, pid))
    (_, sent), = receiver   # once
    assert sent["verdict"] == "불합격" and sent["noticeRevision"] > since


def restored_ledger(case):
    """The steps of a restore that concern the notices, on the ledger of the case, and the receiver registered again."""
    ledger = case.receiver.directory / decision_records.FILE
    root = Path(case.project["project_dir"]).parent.parent
    with closing(sqlite3.connect(ledger)) as db, db:
        db.execute("delete from hook")
    assert team_restore._hold_notifications(root, {"receivers": [str(ledger.relative_to(root))]})
    team_restore._mark_restored(root)
    team_restore._tell_again(root)
    drain(case)   # nothing leaves without an address
    count = len(told(case))
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.hook set url='',secret=''")
    return count


@pytest.mark.parametrize("sure", (1, 0), ids=("confirmed", "not confirmed"))
def test_a_told_pass_is_not_sent_again_after_a_restore(sure, reviewers, monkeypatch):  # noqa: F811
    """The receiver can have got a reject of it since the backup, which a new notice of the pass would overwrite."""
    case = Case(reviewers, monkeypatch).by_person()
    case.record_id = case.id
    announced(case)
    with decision_records.connection(case.receiver.directory) as db:
        assert db.execute("update mes.notice_told set sure=? where id=? and verdict='합격'", (sure, case.id)).rowcount == 1
    before = restored_ledger(case)
    drain(case)
    assert told(case, before) == []
    # A person's later word leaves as always: as on the screen, they take the pass back and decide the photo again.
    _undo(case.api, case, 1)
    photo, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    assert photo["decision"] is None and (photo["needsReview"] or photo["verdict"] == "REVIEW"), photo   # isPending
    answer(case.api, case.run, case.api.get(case.run).json(), 1, "NG", photo["decisionRevision"]).raise_for_status()
    drain(case)
    later = told(case, before)
    assert later[-1] == REJECT and PASS not in later


def test_a_told_pass_that_stands_no_more_is_corrected_after_a_restore(reviewers, monkeypatch):  # noqa: F811
    case = Case(reviewers, monkeypatch).by_person()
    case.record_id = case.id
    announced(case)
    monkeypatch.setattr(decision_records.webhook_transport, "post", lambda *_: 503)
    rejected_elsewhere(case)
    monkeypatch.setattr(decision_records.webhook_transport, "post", case.receiver.post)
    before = restored_ledger(case)
    drain(case)
    verdicts = told(case, before)
    assert verdicts and PASS not in verdicts


def waiting_pass(reviewers, monkeypatch):
    """A person's pass is sent once. The receiver has it and does not confirm it: the notice waits to be tried again."""
    case = Case(reviewers, monkeypatch).by_person()
    case.record_id = case.id
    case.receiver.status = 503
    drain(case)
    assert told(case) == [PASS]
    return case


def tried_again(case):
    """The receiver answers, and what waits is due."""
    case.receiver.status = 204
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.outbox set due=0")
    drain(case)


def restored_elsewhere(case, archive, target):
    """A real restore of the archive. The receiver is registered again, and the case goes on on the restored server."""
    root = Path(case.project["project_dir"]).parent.parent
    team_restore.restore(target, archive)
    case.receiver.directory = target / case.receiver.directory.relative_to(root)
    _restart(decision_records._manifest(case.receiver.directory))   # what was told is compared only in a started project
    drain(case)   # nothing leaves without an address
    with decision_records.connection(case.receiver.directory) as db:
        assert db.execute("update mes.hook set url='',secret=''").rowcount == 1


def held_by_receiver(case, *, start=0, numbers=True, revisions=True):
    """What a receiver holds of the record. As docs/manual/administrator.md asks, it drops a delivery number it has seen
    (``numbers``), and of a decision it follows the highest ``noticeRevision`` (``revisions``). ``start``: one that got
    nothing before."""
    seen, newest = set(), None
    for number, notice in list(zip(case.receiver.numbers, case.receiver.sent, strict=True))[start:]:
        if notice.get("decisionId") != case.id or numbers and number in seen:
            continue
        seen.add(number)
        if newest is None or not revisions or notice["noticeRevision"] > newest["noticeRevision"]:
            newest = notice
    return newest and newest["verdict"]


def said_under(case):
    """``{delivery number: everything that was sent under it}``."""
    said = {}
    for number, notice in zip(case.receiver.numbers, case.receiver.sent, strict=True):
        said.setdefault(number, set()).add(json.dumps(notice, sort_keys=True))
    return said


@pytest.mark.parametrize("left", ("same text", "another text", "no number"))
def test_a_pass_that_waited_in_the_backup_does_not_replace_a_reject_told_since(left, reviewers, monkeypatch, tmp_path_factory):  # noqa: F811
    case, folder = waiting_pass(reviewers, monkeypatch), tmp_path_factory.mktemp("elsewhere")
    with decision_records.connection(case.receiver.directory) as db:
        if left == "another text":   # an earlier version tried it, and this one writes the notice otherwise
            db.execute("update mes.outbox set sent='text of an earlier version'")
        elif left == "no number":   # a version that numbered nothing
            db.execute("update mes.outbox set sent=null,revision=null")
            db.execute("delete from mes.decision_revisions")
    team_restore.backup(Path(case.project["project_dir"]).parent.parent, folder / "backup.tar.gz")

    tried_again(case)   # the original server goes on: the pass arrives, then a person rejects the photo
    assert held_by_receiver(case) == PASS
    _undo(case.api, case, 1)
    photo, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    answer(case.api, case.run, case.api.get(case.run).json(), 1, "NG", photo["decisionRevision"]).raise_for_status()
    drain(case)
    assert held_by_receiver(case) == REJECT

    before = len(case.receiver.sent)
    restored_elsewhere(case, folder / "backup.tar.gz", folder / "restored")
    assert len(case.receiver.sent) == before
    case.receiver.status = 503   # tried more than once, and the text changes in between
    for text in ("first", "second"):   # what may differ is named at ``decision_records._waited_pass``
        with decision_records.connection(case.receiver.directory) as db:
            db.execute("update mes.outbox set due=0")
            db.execute("update mes.decisions set body=json_set(body,'$.modelDisplayName',?) where id=?", (text, case.id))
        drain(case)
    tried_again(case)
    late = case.receiver.sent[before:]
    assert held_by_receiver(case) == REJECT, late
    assert held_by_receiver(case, revisions=False) == REJECT, "it only drops the numbers it knows"
    assert held_by_receiver(case, numbers=False) == REJECT, "it only follows the revision"
    assert held_by_receiver(case, start=before) == PASS, "it never got the number"
    assert [n["verdict"] for n in late] == [PASS] * 3 and len({n["noticeRevision"] for n in late}) == 1
    assert set(case.receiver.numbers[before:]) == {case.receiver.numbers[0]}, "a receiver that has it drops it by its number too"
    with decision_records.connection(case.receiver.directory) as db:
        assert not db.execute("select count(*) from mes.outbox").fetchone()[0]


@pytest.mark.parametrize("since", ("a restore", "a retry", "an upgrade"))
@pytest.mark.parametrize("stopped", (rejected_elsewhere, lambda case: percent(case.api, case.base, 100)),
                         ids=("the picture is rejected", "a second person is asked"))
def test_a_waiting_pass_that_stands_no_more_corrects_the_receiver(stopped, since, reviewers, monkeypatch, tmp_path_factory):  # noqa: F811
    """The receiver has the pass, and its answer was lost. What leaves now is no pass: under the delivery number or the
    revision of the pass the receiver would drop it. The same whether the notice waited here, in a backup, or was tried
    by a version that did not note what it sent."""
    case, folder = waiting_pass(reviewers, monkeypatch), tmp_path_factory.mktemp("elsewhere")
    stopped(case)
    with decision_records.connection(case.receiver.directory) as db:
        number, = {n["noticeRevision"] for n in case.receiver.sent if n.get("decisionId") == case.id}
        assert db.execute("select count(*) from mes.outbox where revision=? and json_extract(body,'$.decisionId')=?",
                          (number, case.id)).fetchone()[0] == 1, "the notice of the pass is still the one that waits"
    assert held_by_receiver(case) == PASS
    if since == "a restore":
        team_restore.backup(Path(case.project["project_dir"]).parent.parent, folder / "backup.tar.gz")
        restored_elsewhere(case, folder / "backup.tar.gz", folder / "restored")
    elif since == "an upgrade":
        with decision_records.connection(case.receiver.directory) as db:
            db.execute("delete from mes.decision_revisions")
            for column in ("sent", "revision"):
                db.execute(f"alter table mes.outbox drop column {column}")
    before = len(told(case))
    with decision_records.connection(case.receiver.directory) as db:   # refused once more, then accepted
        db.execute("update mes.outbox set due=0")
    drain(case)
    tried_again(case)
    assert held_by_receiver(case) == "재검"
    late = [(number, n["verdict"]) for number, n in zip(case.receiver.numbers, case.receiver.sent, strict=True)
            if n.get("decisionId") == case.id][before:]
    assert [verdict for _, verdict in late] == ["재검"] * 2
    assert len({number for number, _ in late}) == 1, "the same content is tried again under the same number"
    assert all(len(contents) == 1 for contents in said_under(case).values()), said_under(case)
    with decision_records.connection(case.receiver.directory) as db:
        assert not db.execute("select count(*) from mes.outbox").fetchone()[0]
        old = db.execute("select error from mes.delivery_attempts where outbox_id=? order by id desc limit 1",
                         (int(case.receiver.numbers[0]),)).fetchone()
    assert old == ("superseded",), "the delivery record says what became of the old number"


@pytest.mark.parametrize("field", ("photoHash", "modelId"))
def test_a_waiting_pass_of_another_photo_or_model_is_another_content(field, reviewers, monkeypatch):  # noqa: F811
    """The exception for a restored pass is for the same record, the same photo and the same model, and nothing wider: this
    one is held for a person (``restored_passes``)."""
    case = waiting_pass(reviewers, monkeypatch)
    (number,), (notice,) = case.receiver.numbers, case.receiver.sent
    assert notice[field]
    restored_ledger(case)
    with decision_records.connection(case.receiver.directory) as db:
        assert db.execute(f"update mes.outbox set body=json_set(body,'$.{field}','another')").rowcount == 1
    tried_again(case)
    assert (case.receiver.numbers, case.receiver.sent) == ([number], [notice])
    with decision_records.connection(case.receiver.directory) as db:
        assert [item["decisionId"] for item in restored_passes.listed(db)["items"]] == [case.id]
        assert not db.execute("select count(*) from mes.outbox").fetchone()[0]


def test_a_number_that_last_said_no_pass_is_not_used_for_the_pass_after_a_restore(reviewers, monkeypatch):  # noqa: F811
    """The pass was held back for a second person, the receiver was told so under this number, and then the check was
    switched off again. Under a new number it would stand above a reject told since: it leaves under none."""
    case = waiting_pass(reviewers, monkeypatch)
    percent(case.api, case.base, 100)
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.outbox set due=0")
    drain(case)
    assert case.receiver.sent[-1]["verdict"] == "재검"
    percent(case.api, case.base, 0)
    before = len(case.receiver.sent)
    restored_ledger(case)
    tried_again(case)
    assert case.receiver.sent[before:] == []
    with decision_records.connection(case.receiver.directory) as db:
        assert [item["decisionId"] for item in restored_passes.listed(db)["items"]] == [case.id]


@pytest.mark.parametrize("broken", ("cut off", "its name"))
def test_a_waiting_pass_that_cannot_be_read_after_a_restore_is_named_and_not_told_anew(broken, reviewers, monkeypatch):  # noqa: F811
    """Told anew it would get the highest revision, and stand above a reject that the original server told since."""
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    case = waiting_pass(reviewers, monkeypatch)
    with decision_records.connection(case.receiver.directory) as db:
        body = "substr(body,1,length(body)/2)" if broken == "cut off" else "json_set(body,'$.decisionId','damaged')"
        assert db.execute(f"update mes.outbox set body={body}").rowcount == 1
    before = len(case.receiver.sent)
    restored_ledger(case)
    tried_again(case)
    drain(case)
    assert case.receiver.sent[before:] == []
    with decision_records.connection(case.receiver.directory) as db:
        named = unread_notices.listed(db)
        assert not db.execute("select count(*) from mes.outbox").fetchone()[0]
    assert named["count"] == 1 and named["items"][0]["decisionId"] == case.id


# ------------------------------------------------ what a receiver that follows the revision holds after a restore

def said_by_a_person(case, verdict):
    """The person takes back what they said of the photo, and decides it."""
    photo, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    if photo["decision"] in ("OK", "NG"):
        _undo(case.api, case, photo["decisionRevision"])
    word(case.api, case.run, "OK" if verdict == PASS else "NG").raise_for_status()


@pytest.mark.parametrize("backup,arrived,first,since,holds", (
    (PASS, False, None, PASS, PASS),
    (PASS, False, None, REJECT, REJECT),
    (PASS, True, None, PASS, PASS),
    (PASS, True, None, REJECT, REJECT),
    (REJECT, False, None, PASS, REJECT),
    (REJECT, False, None, REJECT, REJECT),
    (REJECT, True, PASS, PASS, REJECT),
    (REJECT, True, PASS, REJECT, REJECT),
    (REJECT, True, None, REJECT, REJECT),
    (REJECT, True, None, PASS, PASS),   # the one case in which it keeps a pass the server does not hold
), ids=lambda value: {True: "arrived", False: "waits", None: "-", PASS: "pass", REJECT: "reject"}[value])
def test_what_a_receiver_that_follows_the_revision_holds_after_a_restore(
        backup, arrived, first, since, holds, reviewers, monkeypatch, tmp_path_factory):  # noqa: F811
    """``backup``: the verdict in the backup, and whether its notice had arrived. ``first``: what had been told before it.
    ``since``: what the original server told between the backup and the restore."""
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)   # what was told is compared at every step, not every two seconds
    case, folder = Case(reviewers, monkeypatch), tmp_path_factory.mktemp("elsewhere")
    case.run = upload(case.api, case.base, ["part.png"])
    case.summary = terminal(case.api, case.run)
    case.record_id = case.id
    drain(case)
    if first:
        said_by_a_person(case, first)
        drain(case)
    case.receiver.status = 204 if arrived else 503
    said_by_a_person(case, backup)
    drain(case)
    team_restore.backup(Path(case.project["project_dir"]).parent.parent, folder / "backup.tar.gz")

    tried_again(case)
    said_by_a_person(case, since)
    drain(case)
    follows = lambda: held_by_receiver(case, numbers=False)  # noqa: E731
    assert follows() == since
    before = len(case.receiver.sent)
    between = max(n["noticeRevision"] for n in case.receiver.sent if n.get("decisionId") == case.id)
    restored_elsewhere(case, folder / "backup.tar.gz", folder / "restored")
    tried_again(case)
    with decision_records.connection(case.receiver.directory) as db:
        assert json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])["verdict"] == backup
    late = [n for n in case.receiver.sent[before:] if n.get("decisionId") == case.id]
    assert follows() == holds, late
    # A pass never leaves above what was told in between; a reject that leaves always does.
    assert all((n["noticeRevision"] > between) == (n["verdict"] != PASS) for n in late), (between, late)
    assert held_by_receiver(case) == holds


@pytest.mark.parametrize("indexed", (True, False), ids=("this version", "an earlier version"))
def test_a_reject_of_a_deleted_inspection_still_holds_after_a_restore(indexed, reviewers, tmp_path_factory):  # noqa: F811
    """A restore empties the index of the standing decisions. The first start reads the deleted inspections as well,
    whether the backup already knew their rejects or not."""
    api, other, base, project = reviewers
    first = later(api, base, "first.png")
    word(other, first, "NG").raise_for_status()
    deleted(api, first)
    if not indexed:
        with decision_records.connection(Path(project["project_dir"]) / "v2") as db:
            for table in ("deleted_words", "deleted_read"):
                assert db.execute(f"delete from mes.{table}").rowcount
    folder = tmp_path_factory.mktemp("elsewhere")
    team_restore.backup(Path(project["project_dir"]).parent.parent, folder / "backup.tar.gz")
    team_restore.restore(folder / "restored", folder / "backup.tar.gz")
    book, = (folder / "restored" / "projects").glob("*/v2/" + decision_records.FILE)
    with closing(sqlite3.connect(book)) as db:
        assert not db.execute("select count(*) from carry_runs").fetchone()[0]
    with client(folder / "restored") as there:
        run = later(there, base)
        word(there, run, "OK").raise_for_status()   # somebody else's pass does not end it
        row, record = photo(there, run), ledger(there, base)[f"{run_id(run)}-1"]
    assert (row["decision"], row["reasonCode"]) == ("REVIEW", DELETED_REJECT), row
    assert record["verdict"] == "재검" and record["reasons"][-1] == DELETED_REJECT, record


def entries(root, base):
    with client(root) as there:
        return ledger(there, base)


@pytest.mark.parametrize("gone", (True, False), ids=("its inspection is lost", "its inspection is there"))
@pytest.mark.parametrize("made", ("backup", "by hand"))
def test_one_record_that_is_no_text_does_not_stop_a_restore(made, gone, reviewers, tmp_path_factory, capsys):  # noqa: F811
    """One byte that no UTF-8 has makes Python refuse the whole answer of SQLite. The restore names the row and goes on,
    and the first start sets it aside: written again from its inspection, or a re-check where that is lost."""
    api, _, base, project = reviewers
    run, other, folder = two_passes(reviewers), other_photo(api, base, 3), tmp_path_factory.mktemp("elsewhere")
    terminal(api, other)
    word(api, other, "NG").raise_for_status()
    source = Path(project["project_dir"]).parent.parent
    with decision_records.connection(Path(project["project_dir"]) / "v2") as db:   # a path that a restore elsewhere rewrites
        body, = db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()
        db.execute("update mes.decisions set body=? where id=?", (
            json.dumps({**json.loads(body), "file_path": str(source / "projects" / "part.png")}, ensure_ascii=False), key(run)))
    before = {name: record["verdict"] for name, record in ledger(api, base).items()}
    assert before[key(run)] == PASS
    spoiled = spoil(project, key(run))
    if gone:
        receipt(project, run).unlink()
    archive, root = folder / "backup.tar.gz", folder / "restored"
    team_restore.backup(source, archive)
    if made == "by hand":   # an archive without a manifest, of the folder as it is
        team_restore.restore(folder / "first", archive)
        with tarfile.open(folder / "manual.tar.gz", "w:gz") as tar:
            tar.add(folder / "first", "data")
        archive = folder / "manual.tar.gz"
    capsys.readouterr()
    team_restore.restore(root, archive)

    line, = (line for line in capsys.readouterr().out.splitlines() if "읽을 수 없는 결정 기록" in line)
    assert "1건" in line and key(run) in line and key(run, 2) not in line and key(other) not in line
    status = json.loads(next(root.rglob(team_restore.RESTORE_STATUS)).read_text())
    if made == "backup":   # the time of that row is not known, so none is given as the latest
        assert (status["undatedDecisions"], status["latestDecisionAt"]) == (1, None)
    after = {name: record["verdict"] for name, record in entries(root, base).items()}
    # Of a lost inspection the other photo says no pass either (``record_recovery.UNAVAILABLE``), with the row or without.
    expected = {**before, key(run): "재검", key(run, 2): "재검"} if gone else before
    assert after == expected
    there, = (root / "projects").glob("*/project.json")
    assert kept_bytes(dict(project_dir=str(there.parent)), key(run)) == spoiled


def test_a_restore_names_twenty_unreadable_records_and_counts_the_others(two_projects, tmp_path, capsys):
    source, pid, _, _ = two_projects
    for number in range(22):
        decide(source, pid, f"part-{number:02d}")
    with closing(sqlite3.connect(store_of(source, pid) / decision_records.FILE)) as db, db:
        db.execute("update decisions set body=cast(replace(cast(body as blob),'\"verdict\"',x'22ff22') as text) "
                   "where id like 'part-%'")
    capsys.readouterr()
    moved(source, tmp_path)
    line, = (line for line in capsys.readouterr().out.splitlines() if "읽을 수 없는 결정 기록" in line)
    assert "22건" in line and "part-19 외 2건" in line and "part-20" not in line


def test_an_alert_raised_before_the_receiver_is_back_is_kept(two_projects, tmp_path, monkeypatch):
    source, pid, _, _ = two_projects
    root = moved(source, tmp_path)
    with client(root) as api:
        monkeypatch.setattr(operations_status, "storage_issues", lambda *_, **__: ["low_disk_space"])
        folder = store_of(root, pid)
        manifest = json.loads((folder.parent / "project.json").read_text(encoding="utf-8"))
        project = dict(id=pid, task=manifest["task"], project_dir=str(folder.parent))
        for _ in range(2):
            operations_status.queue_alerts(project)
        with decision_records.connection(folder) as db:
            kinds = [json.loads(body).get("type") for body, in db.execute("select body from mes.outbox order by id")]
            assert not decision_records._anything_due(db, time.time()), "nothing can leave, so no write lock is taken"
        assert kinds == [None, "low_disk_space"]
        assert api.get(f"/api/v2/projects/{pid}/operations-status").json()["receiverReentry"]["heldCount"] == 2


def test_the_restore_names_the_time_after_which_decisions_are_missing(two_projects, tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    source, _, _, _ = two_projects
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(source, archive)
    with tarfile.open(archive) as tar:
        taken = json.loads(tar.extractfile(team_restore.MANIFEST).read())["snapshot_at"]
    capsys.readouterr()
    team_restore.restore(tmp_path / "restored", archive)
    line, = [line for line in capsys.readouterr().out.splitlines() if line.startswith("확인 필요 · 이 백업은 ")]
    assert datetime.fromisoformat(taken).astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S (UTC%z)") in line
    assert datetime.now(ZoneInfo("Asia/Seoul")).strftime("이 서버의 시각은 %Y-%m-%d %H:") in line
    assert "불합격을 포함해 이 서버에 없습니다" in line and "그 시스템의 기록으로 확인하십시오" in line
    assert "입력 폴더 밖으로 옮기고" in line and "그 시스템의 불합격은 그대로 유효합니다" in line
    assert "이미 들어 있던 사진은 모두 사람의 확인을 기다립니다" in line and "그 뒤에 복사하거나" in line
    assert "기준 시각이 기록되어 있지 않습니다" in team_restore._newer_decisions(None)


def test_a_project_without_a_receiver_is_unchanged_by_a_restore(two_projects, tmp_path):
    source, _, quiet, _ = two_projects
    root = moved(source, tmp_path)
    with client(root) as api:
        base = f"/api/v2/projects/{quiet}"
        assert api.get(base + "/operations-status").json()["receiverReentry"] is None
        assert not api.get(base + "/decision-webhook").json()["reentryRequired"]
        decide(root, quiet, "later")
    assert not queued(root, quiet)


def test_an_administrator_records_that_the_project_no_longer_notifies(two_projects, tmp_path, receiver):
    source, pid, _, _ = two_projects
    # The state is still there after a second backup and restore that nobody acted on.
    root = moved(moved(source, tmp_path, "first"), tmp_path, "second")
    base = f"/api/v2/projects/{pid}"
    with client(root) as api:
        decide(root, pid, "held")
        assert api.get(base + "/operations-status").json()["receiverReentry"]["heldCount"] == 2
        ended = api.put(base + "/decision-webhook", json={"url": None})
        assert ended.status_code == 200 and not ended.json()["enabled"]
        assert api.get(base + "/operations-status").json()["receiverReentry"] is None
        decide(root, pid, "later")
        assert not queued(root, pid)
        # Recorded once, with the person and the number of notices given up; a normal switch-off is as before.
        assert api.put(base + "/decision-webhook", json={"url": None}).status_code == 200
    with closing(sqlite3.connect(store_of(root, pid) / "catalog.sqlite")) as db:
        state = json.loads(db.execute("select body from meta where id=1").fetchone()[0])
    entry, = [row for row in state["accessHistory"] if row["event"] == "notifications_ended_after_restore"]
    assert entry["actor"] and entry["at"] and entry["discarded"] == 2
    assert not receiver


def test_an_archive_made_before_the_list_still_holds_the_notices(two_projects, tmp_path):
    from backend.tests.test_team_restore_photos import replace_member

    source, pid, quiet, _ = two_projects
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(source, archive)

    def earlier(data):
        manifest = json.loads(data)
        for key in ("receivers", "pretrained_outside"):
            manifest.pop(key, None)
        return json.dumps(manifest).encode()

    replace_member(archive, tmp_path / "old.tar.gz", team_restore.MANIFEST, earlier)
    root = tmp_path / "restored"
    team_restore.restore(root, tmp_path / "old.tar.gz")
    with client(root) as api:
        assert api.get(f"/api/v2/projects/{pid}/operations-status").json()["receiverReentry"]
        assert api.get(f"/api/v2/projects/{quiet}/operations-status").json()["receiverReentry"] is None


# --- F-04: pretrained weights outside the data folder ------------------------------------------------------------------

@pytest.fixture
def dense(tmp_path, monkeypatch):
    root, cache = tmp_path / "source", tmp_path / "weights-disk"
    with client(root) as api:
        pid = api.post("/api/v2/projects", json=dict(name="검출", task="detection")).json()["id"]
    mark_designated(root / "projects", pid, "trained")
    folder = store_of(root, pid).parent
    model = folder / "models/trained"
    model.mkdir(parents=True)
    weights = hashlib.sha256(b"weights").hexdigest()
    (model / "model.onnx").write_bytes(b"model")
    (model / "model_meta.json").write_text(json.dumps(dict(pretrained=True, initialWeightsSha256=weights)))
    cache.mkdir()
    (cache / "weights.safetensors").write_bytes(b"weights")
    (cache / f"{weights}.approval.json").write_text(json.dumps(dict(sha256=weights, licenceNote="승인 확인")))
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(cache))
    return root, cache, folder.name


def restore_command(root, archive, *options, **env):
    return subprocess.run([sys.executable, "-m", "backend.team_restore", "restore", str(root), str(archive), *options],
                          cwd=ROOT, capture_output=True, text=True, env={**os.environ, **env}, timeout=120)


def test_a_restore_without_the_weight_folder_waits_for_the_administrator(dense, tmp_path, capsys):
    source, cache, project = dense
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(source, archive)
    assert f"{cache} 항목은 데이터 폴더 밖에 있어 백업에 포함하지 않았습니다" in capsys.readouterr().out
    root, elsewhere = tmp_path / "restored", str(tmp_path / "new-disk")
    first = restore_command(root, archive, PRETRAINED_WEIGHTS_CACHE_DIR=elsewhere)
    assert first.returncode == 3, first.stderr
    assert f"지정 해제 예정 | {project} | trained" in first.stderr
    for text in (str(cache), elsewhere, "--ack-pretrained-removal", "복원 보류"):
        assert text in first.stderr
    assert "복원 완료" not in first.stdout
    from backend.team_server import make_app

    with pytest.raises(RuntimeError):  # no server starts on a folder that waits
        make_app(root, tmp_path / "no-web", "https://localhost:8443")
    # The same question again, without unpacking again: a file of the finished restore stays the same file.
    catalogue = next((root / "projects").glob("*/v2/catalog.sqlite"))
    before = catalogue.stat().st_ino
    assert restore_command(root, archive, PRETRAINED_WEIGHTS_CACHE_DIR=elsewhere).returncode == 3
    accepted = restore_command(root, archive, "--ack-pretrained-removal", PRETRAINED_WEIGHTS_CACHE_DIR=elsewhere)
    assert accepted.returncode == 0, accepted.stderr
    assert "복원 완료" in accepted.stdout and f"운영 모델 지정 해제 | {project} | trained" in accepted.stdout
    assert catalogue.stat().st_ino == before
    assert not [name for name in (team_restore.INCOMPLETE, team_restore.AWAITING) if (root / name).exists()]


def test_bringing_the_weight_folder_finishes_the_restore(dense, tmp_path):
    source, cache, _ = dense
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(source, archive)
    root, disk = tmp_path / "restored", tmp_path / "new-disk"
    env = dict(PRETRAINED_WEIGHTS_CACHE_DIR=str(disk))
    assert restore_command(root, archive, **env).returncode == 3
    disk.symlink_to(cache)
    done = restore_command(root, archive, **env)
    assert done.returncode == 0 and "복원 완료" in done.stdout, done.stderr
    assert "지정 해제" not in done.stdout


def test_a_weight_folder_inside_the_data_folder_needs_no_answer(dense, tmp_path, monkeypatch, capsys):
    source, cache, _ = dense
    inside = source / "state/getitune-weights"
    inside.parent.mkdir(exist_ok=True)
    cache.rename(inside)
    # The service names it; this process, an administrator's shell, does not.
    settings = tmp_path / "service-env"
    settings.write_text(f"MV_DATA={source}\nPRETRAINED_WEIGHTS_CACHE_DIR={inside}\n")
    monkeypatch.delenv("PRETRAINED_WEIGHTS_CACHE_DIR")
    monkeypatch.setenv("MODU_SERVICE_ENV", str(settings))
    moved(source, tmp_path)
    notices = capsys.readouterr().out
    assert team_restore.REENTER_OUTSIDE in notices
    assert "데이터 폴더 밖에" not in notices.replace(team_restore.REENTER_OUTSIDE, "")


def test_an_archive_cannot_bring_the_waiting_mark(tmp_path):
    with tarfile.open(tmp_path / "a.tar", "w") as tar:
        tar.addfile(tarfile.TarInfo("projects/" + team_restore.AWAITING), io.BytesIO())
    with tarfile.open(tmp_path / "a.tar") as tar, pytest.raises(ValueError):
        team_restore.check_members(tar)


# --- F-08: live inspections ---------------------------------------------------------------------------------------------

def until(predicate):
    deadline = time.monotonic() + 20
    while not predicate():
        assert time.monotonic() < deadline
        time.sleep(.05)


@pytest.fixture
def camera(tmp_path, monkeypatch):
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **k: None)
    monkeypatch.setattr(inspection, "classifier", lambda *args: object())
    seen = []

    def predict(request, project, model, data, name, **kwargs):
        seen.append(name)
        return dict(prediction="x", confidence=1, verdict="NG")

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    source, share = tmp_path / "source", tmp_path / "share"
    (source / "projects").mkdir(parents=True)
    (share / "in").mkdir(parents=True)
    app = create_app(project_dir=str(source / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        admin = admin_client(app)
        assert grant(admin, share).status_code == 201
        added = admin.post("/api/v2/server/inspection-folders", json=dict(name="카메라", input=str(share / "in")))
        assert added.status_code == 201, added.text
        pid = create(api)
        mark_designated(source / "projects", pid, "test")
        started = api.post(f"/api/v2/projects/{pid}/models/test/inspections/watch",
                           json={"folder": "카메라", "quietSeconds": .1})
        assert started.status_code == 202, started.text
        run = f"/api/v2/projects/{pid}/inspections/{started.json()['id']}"
        (share / "in/first.png").write_bytes(png())
        until(lambda: api.get(run).json()["processed"] == 1)
    until(lambda: not inspection._workers)
    # The state folder of this test process is not part of the data folder; the service sets it to DATA/state.
    archive = tmp_path / "backup.tar.gz"
    (source / "state/jobs").mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(tmp_path / "state/jobs/ledger.sqlite3")) as old, \
            closing(sqlite3.connect(source / "state/jobs/ledger.sqlite3")) as new:
        old.backup(new)
    team_restore.backup(source, archive)
    root = tmp_path / "restored"
    team_restore.restore(root, archive)
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(root / "state"))
    return root, share, pid, run, seen


def test_a_restored_live_inspection_says_why_it_stopped_and_starts_only_by_a_person(camera):
    root, share, pid, run, seen = camera
    status = f"/api/v2/projects/{pid}/operations-status"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        admin = admin_client(app)
        (share / "in/second.png").write_bytes(png(9))
        stopped = api.get(run).json()
        assert stopped["state"] == "failed" and stopped["stopReason"] == STOPPED
        row, = api.get(status).json()["watches"]
        assert row["stopReason"] == STOPPED and row["canResume"]
        early = api.post(run + "/watch/resume")
        assert early.status_code == 409 and early.json()["message"] == STOPPED

        pending, = admin.get("/api/v2/server/inspection-folders").json()["allowedFolders"]
        assert grant(admin, share, pendingId=pending["id"]).status_code == 201
        time.sleep(1)
        assert api.get(run).json()["state"] == "failed" and seen == ["first.png"], "it started by itself"
    until(lambda: not inspection._workers)
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:  # nor at the next service start
        time.sleep(1)
        assert api.get(run).json()["state"] == "failed" and seen == ["first.png"]
        resumed = api.post(run + "/watch/resume")
        assert resumed.status_code == 200, resumed.text
        until(lambda: api.get(run).json()["processed"] == 2)
        assert api.get(run).json()["state"] == "running" and seen == ["first.png", "second.png"]
        assert not api.get(status).json()["watches"][0]["stopReason"]


def test_a_restored_live_inspection_can_be_ended_instead(camera):
    root, _, pid, run, _ = camera
    with client(root) as api:
        ended = api.post(run + "/cancel")
        assert ended.status_code == 200 and ended.json()["state"] == "aborted"
        assert not api.get(f"/api/v2/projects/{pid}/operations-status").json()["watches"]
        assert api.post(run + "/watch/resume").json()["code"] == "job_finished"


# --- F-01 part 6: the address check between an upgrade and the start ------------------------------------------------------

def test_an_unreadable_ledger_does_not_stop_the_address_check(two_projects):
    source, pid, quiet, _ = two_projects
    (store_of(source, quiet) / decision_records.FILE).write_bytes(b"not a database at all, but a file" * 40)
    empty = source / "projects/oldest/v2"
    empty.mkdir(parents=True)
    with closing(sqlite3.connect(empty / decision_records.FILE)) as db:
        db.execute("create table decisions(id)")
    with closing(sqlite3.connect(store_of(source, pid) / decision_records.FILE)) as db, db:
        db.execute("update hook set url='https://127.0.0.1/mes'")
    reply = subprocess.run([sys.executable, "-m", "backend.webhook_transport", str(source)], cwd=ROOT,
                           capture_output=True, text=True, timeout=60)
    assert reply.returncode == 0, reply.stderr
    lines = reply.stdout.splitlines()
    assert len(lines) == 2, reply.stdout
    assert any(quiet in line and "could not be checked" in line for line in lines)
    assert any(pid in line and "127.0.0.1" in line for line in lines)


def test_the_two_sentences_are_the_agreed_ones():
    assert operations_status.RECEIVER_REENTRY == SENTENCE and inspection.RESTORED_WATCH == STOPPED

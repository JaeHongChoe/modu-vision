"""Black-box checks for customer_life.sh. Only names of fields, never response bodies, go to stdout."""
import contextlib
import csv
import hashlib
import html
import importlib
import io
import json
import locale
import math
import os
import re
import secrets
import shlex
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo


def product(name):
    """A module of this release. What the product can be asked is asked here, at the moment it is needed, and never written
    down a second time (docs/rebuild/customer-life-2026-12-30.md, section 12). It is found beside this file, whichever version
    is installed; ``listen`` runs with the Python of the machine and asks nothing."""
    return importlib.import_module("backend.api.v2." + name)


def listen(root, host):
    place = len((root / "received").read_text(encoding="utf-8").splitlines()) if (root / "received").exists() else 0

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            nonlocal place   # the order of arrival, given here: nothing that is sent can say it
            payload.update(delivery=self.headers.get("X-Modu-Delivery-Id"), arrivedAt=time.time(), place=place)
            place += 1
            silent = (root / "silent").exists() and payload.get("type", "decision") == "decision"
            payload.update(answered=not silent)
            if silent:   # asked for once by ``inspect_last``: the notice is kept, and the server hears nothing
                (root / "silent").unlink()
            with (root / "received").open("a", encoding="utf-8") as stream:
                print(json.dumps(payload), file=stream)
            if silent:
                self.close_connection = True
                return
            self.send_response(204)
            self.end_headers()

    server = HTTPServer((host, 9443), Receiver)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(root / "ca.crt", root / "key")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    (root / "listener.pid").write_text(str(os.getpid()), encoding="utf-8")
    server.serve_forever()


def result(fact):
    print(f"RESULT {step}: {fact}", flush=True)


def fail(fact):
    print(f"FAILED {step}: {fact}", flush=True)
    (root / "failed").touch()


# The connection errors of the client (requests, urllib3, http.client): no answer came. What the server refuses is an answer.
NO_ANSWER = ("ConnectionError", "ConnectTimeout", "ReadTimeout", "Timeout", "SSLError", "ProxyError", "ChunkedEncodingError", "ProtocolError",
             "RemoteDisconnected", "ConnectError", "ReadError", "RemoteProtocolError", "TransportError")
UNSPOKEN = re.compile(r"onnxruntime:Default|RuntimeWarning|://|[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+|password|token|secret|cookie|session|authorization|bearer|key=|^\w+=", re.I)


def the_unit():
    """Said once in a stage where the server has to answer and a call found nobody: is the unit active, how old is its main process,
    and its last 20 lines. The log is public, so a line that can hold a sign-in value, an address or a path is left out or cut
    (as ``said`` in customer_life.sh). Nothing is tried again, and the FAILED line of the call stays."""
    if getattr(the_unit, "told", False):
        return
    the_unit.told = True
    unit = os.environ.get("MV_TEAM_UNIT", "modu-team.service")

    def asked(*command):
        try:
            return subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", timeout=20, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    shown = dict(line.partition("=")[::2] for line in asked("systemctl", "--user", "show", unit, "-p", "ActiveState", "-p", "SubState", "-p", "MainPID", "-p", "NRestarts").splitlines())
    pid = shown.get("MainPID", "")
    age = asked("ps", "-o", "etimes=", "-p", pid).strip() if re.fullmatch("[1-9][0-9]*", pid) else ""
    result(f"no answer: the unit is {shown.get('ActiveState') or 'unknown'} ({shown.get('SubState') or 'unknown'}), restarts={shown.get('NRestarts') or 'unknown'}, "
           + (f"its main process is {age} s old" if age.isdigit() else "no main process is known"))
    lines = asked("journalctl", "--user", "-u", unit, "-n", "20", "--no-pager", "-o", "cat").splitlines()
    told = [line for line in lines if line.strip() and not UNSPOKEN.search(line)]
    result(f"no answer: {len(lines)} journal lines, {len(told)} of them may be shown")
    for line in told:
        line = re.sub(r"\b[A-Z][A-Z_0-9]*=\S+", "[setting]", line)
        result("no answer: journal: " + re.sub(r"(?:~|/)?(?:[^/\s]+/|/)+(?=[^/\s])", "[path]/", line)[:280])


def attempt(name, action):
    try:
        return action()
    except Exception as exc:
        if isinstance(exc, (ConnectionError, TimeoutError)) or type(exc).__name__ in NO_ANSWER:
            the_unit()
        # Smoke exceptions can include the response, with site paths or secrets.
        frames = traceback.extract_tb(exc.__traceback__)
        code = re.search(r'"code"\s*:\s*"([a-z_]+)"', str(exc))
        fail(f"{name} {type(exc).__name__} {code[1] if code else ''} at " +
             " ".join(f"{f.name}:{f.lineno}" for f in frames[-4:]))


def seed(method):
    # The polygon and two photos per class from upgrade_fixture, without requiring pytest in the installation.
    from PIL import Image, ImageDraw
    base = "/projects/" + api.project(method)
    files, paths = [], []
    for i in range(4 if method == "anomaly" else 16):
        if method == "anomaly":
            kind = "good" if i < 2 else "defect"
            name = f"{kind}-{i % 2}.png"
            paths.append(f"data/{kind}/{name}")
            im = Image.new("RGB", (64, 64), (100, 120, 60))
            im.putpixel((i, 0), (0, 0, 0))
        else:
            im = Image.new("RGB", (96, 96), (20 + i, 25, 25))
            x, y = 12 + i % 14 * 2, 15 + i % 10
            points = [(x, y), (x + 34, y), (x + 34, y + 34), (x, y + 34)]
            ImageDraw.Draw(im).polygon(points, (230, 50, 25))
            name = f"{i}.png"
            doc = dict(imageWidth=96, imageHeight=96, imagePath=name,
                       shapes=[dict(label="pit", points=points, shape_type="polygon")])
            files.append((f"{i}.json", json.dumps(doc), "application/json"))
        buf = io.BytesIO()
        im.save(buf, "PNG")
        files.append((name, buf.getvalue(), "image/png"))
    api.import_photos(base, files, paths)
    count = len(get(base + "/photos")["items"])
    result(f"{method} photos={count}")
    assert count == (len(paths) or 16)


def numbered():
    """Kinds that are named by whole numbers. The board of a browser shows them first and by value, the counts hold them by
    name, and a number key means the place on the board: here the two orders differ (``board_order``)."""
    base = "/projects/" + api.v2("POST", "/projects", json=dict(
        name=f"설치본 연기 시험 numbers {secrets.token_hex(3)}", task="classification", variant="kinds"))["id"]
    files, paths = [], []
    for i in range(12):
        kind = ("dent", "10", "2")[i % 3]
        files.append((f"{kind}-{i}.png", photo(500 + i, "dent")[0], "image/png"))
        paths.append(f"사진/{kind}/{kind}-{i}.png")
    api.import_photos(base, files, paths)
    api.v2("POST", base + "/labels", json=dict(name="02"))
    labels = get(base + "/photos/counts")["counts"]["labels"]
    assert labels == {"02": 0, "10": 4, "2": 4, "dent": 4} and [*labels] != board_order(labels) == ["2", "10", "02", "dent"]
    result("numbers photos=12 kinds=4, the board shows them in another order than the counts")
    return base


def get(path):
    return api.v2("GET", path)


def notices():
    path = root / "received"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


# ---------- What the journey did, in the order of the listener (docs/rebuild/customer-life-2026-12-30.md, section 14, rule 1).
# Each act is noted when it starts and when it is done, with the number of notices that had arrived by then. The listener gives
# each notice its place in the same count. So whether a notice came before an act is read from these two numbers, and from no
# word of the notice. ``serving``: which release runs the server that knows the receiver. "none": no server knows it.
PUBLISHED, RELEASED, NOBODY = "published", "this release", "none"
LISTENER = ("delivery", "arrivedAt", "place", "answered")   # what the listener adds to a notice


def mark(act, phase, **facts):
    now = dict(act=act, phase=phase, at=time.time(), place=len(notices()), **facts)
    with (root / "acts").open("a", encoding="utf-8") as stream:
        print(json.dumps(now), file=stream)


@contextlib.contextmanager
def acting(act, **facts):
    mark(act, "start", **facts)
    try:
        yield
    finally:
        mark(act, "end", **facts)


def acts(act):
    """[(its facts, the mark of its start, the one of its end)]. An act that never ended has no end."""
    folder = globals().get("root")
    file, found = folder and folder / "acts", []
    for line in file.read_text(encoding="utf-8").splitlines() if file and file.exists() else ():
        one = json.loads(line)
        if one["act"] != act:
            continue
        facts = {key: value for key, value in one.items() if key not in ("act", "phase", "at", "place", "opened")}
        if one["phase"] == "start":
            found.append([facts, one, None])
        else:
            found[-1][2] = one
    return found


def earlier(event, point):
    """Did this notice arrive before that mark? By the two counts, or by the two clocks where a mark has a time alone (the record
    that the published server saved). None: nothing tells it."""
    if point is None:
        return True
    if type(event.get("place")) is int and "place" in point:
        return event["place"] < point["place"]
    return event["arrivedAt"] < point["at"] if type(event.get("arrivedAt")) is float else None


def taken_away():
    """The marks at which the server that ran gave way to one with earlier data: a return, a restore. What was inspected on the
    data before such a mark is in no record after it."""
    updated, marks = False, []
    for facts, start, _ in acts("serving"):
        if facts["release"] == RELEASED:
            updated = True
        elif updated:
            marks.append(start)
    return marks


def data_of(event):
    """On which data the server ran when this notice arrived, as the number of times that they were taken away before."""
    return sum(earlier(event, mark) is False for mark in taken_away())


def stands(start, data):
    """Is an act of the journey in these data (``data_of``; -1: those of the published server)? What was done before the update is
    in all of them, and what was done since in the ones that it was done on alone."""
    first = next((one["at"] for facts, one, _ in acts("serving") if facts["release"] == RELEASED), math.inf)
    return start["at"] < first or data == sum(mark["at"] <= start["at"] for mark in taken_away())


def lists():
    """[(the data, everything that the server on them listed after its inspection)], as ``reconcile`` kept it."""
    return [(int(file.name.partition("-")[2] or 0), json.loads(file.read_text(encoding="utf-8"))) for file in sorted(root.glob("inspected*"))]


def serving(release, phase):
    """Called around everything that starts or stops a server (customer_life.sh). ``opened``: when this release opened the ledger."""
    queue = notices_in(os.environ["MV_DATA"]) if release == RELEASED and phase == "end" else None
    mark("serving", phase, release=release, opened=(queue or {}).get("opened"))


def sender(event, now=None):
    """Rule 2: which release sent it. Between two marks of ``serving`` it is the server that ran. While one takes the place of
    the other it is this release from the moment at which it opened the ledger, and the published one before that, or one whose
    ledger has the attempt. None: nothing proves it, and then nothing is excused by it."""
    opened, runs = [(now or {}).get("opened")], acts("serving")
    if not runs:
        if released_on_both_sides():
            return RELEASED
        if opened[0] and type(event.get("arrivedAt")) is float:
            return RELEASED if event["arrivedAt"] > datetime.fromisoformat(opened[0]).timestamp() else PUBLISHED
        return None
    current = NOBODY
    for facts, start, end in runs:
        if earlier(event, start) is not False:
            break
        if end is not None and earlier(event, end) is False:
            current = facts["release"]
            continue
        if facts["release"] == current or current == NOBODY:
            return facts["release"]
        if facts["release"] == RELEASED:   # the update: its ledger says when it began
            for one in (*opened, (end or {}).get("opened")):
                at = one and datetime.fromisoformat(one).timestamp()
                if at and start["at"] <= at and (end is None or at <= end["at"]) and type(event.get("arrivedAt")) is float:
                    return RELEASED if event["arrivedAt"] > at else PUBLISHED
        elif facts["release"] == PUBLISHED and any(   # the return: the ledger at hand is that of the server that came back
                str(row[0]) == str(event.get("delivery")) and row[3] and 200 <= row[3] < 300
                and start["at"] <= datetime.fromisoformat(row[1]).timestamp() for row in (now or {}).get("attempts", ())):
            return PUBLISHED
        elif facts["release"] == NOBODY:
            return current   # the server that knew the receiver is being stopped
        return None
    return None if current == NOBODY else current


def hook(base):
    path = base + "/decision-webhook"

    def revisions():
        headers = api.http.get(api.origin + "/api/v2" + path, timeout=10).headers
        return {k: headers[k] for k in ("X-Modu-Webhook-Revision", "X-Modu-Queue-Revision")}

    start = len(notices())
    with acting("serving", release=RELEASED if step.startswith("restore") else PUBLISHED):
        api.v2("PUT", path, headers=revisions(), json=dict(url=(root / "url").read_text(encoding="utf-8")))
    api.v2("POST", path + "/test", headers=revisions())
    for _ in range(30):
        if any(event.get("type") == "test" for event in notices()[start:]):
            events = notices()[start:]
            result(f"HTTPS receipts after registration={len(events)} "
                   f"types={dict(Counter(e.get('type', 'decision') for e in events))}")
            if step.startswith("restore") and any(e.get("decisionId") for e in events):
                fail("old decision delivered after registering restored address")
            return
        time.sleep(1)
    tried = Counter(f"{item['type']} {item['status'] or item['error']}" for item in get(path)["attempts"])
    fail(f"no test delivery, the last attempts {dict(tried)}")


def sheet(base):
    preview = get(base + "/evaluation-sheet-preview")
    saved = api.v2("POST", base + "/evaluation-sheets", json=dict(expected=preview["inputs"]))
    assert get(base + "/evaluation-sheets/" + saved["id"])
    (root / "sheet").write_text(saved["number"] + " · " + saved["createdAt"], encoding="utf-8")
    result("evaluation sheet saved and read back")


def train_and_inspect(base, folder="검사"):
    job = api.v2("POST", base + "/training", json=dict(speed="fast"))
    done = api.wait(base + "/jobs/" + job["id"], ("done",), seconds=2400)
    model = base + "/models/" + (done.get("modelId") or done.get("bestModelId") or done["id"])
    assert get(model + "/results")
    api.v2("PUT", model + "/active", json=dict(reason="설치 확인을 위해 합성 사진으로 학습한 모델입니다."))
    result("trained, evaluated and designated")
    run = base + "/inspections/" + api.v2("POST", model + "/inspections/folder", json=dict(folder=folder))["id"]
    state = api.wait(run, ("completed", "needs_review"), seconds=600)
    rows = get(run + "/photos")["items"]
    return model, run, state, rows


def report(base, target, kind):
    job = api.v2("POST", target + "/reports")
    path = base + "/report-jobs/" + job["id"]
    done = api.wait(path, ("completed",), seconds=600)
    assert b"<html" in get(path + "/html")[:2000].lower()
    assert get(path + "/xlsx").startswith(b"PK")
    links = done["downloadUrls"]
    if links.get("csv"):
        assert get(path + "/csv")
    # Each under its own name: a report made after the update leaves the published one asked for, here and before the removal.
    (root / f"report-{kind}-{job['id']}").write_text(json.dumps(["/api/v2" + path, *filter(None, links.values())]), encoding="utf-8")
    result(f"{kind} report opened {','.join(sorted(links))}")


def sorting():
    base = "/projects/" + api.project("kinds")
    api.prepare("kinds", base)
    model, run, state, rows = train_and_inspect(base, "종류")
    assert state["mode"] == "sorting" and len(rows) == 6
    assert all(row.get("prediction") and not row.get("processingError") for row in rows)
    api.v2("POST", run + "/copy", json=dict(folder="종류"))
    files = [p for p in (root / "line/sorted").rglob("*") if p.is_file()]
    assert len(files) == 6 and not any(p.parent.name == "합격" for p in files)
    result("sorting 36 training photos, 6 inspected and copied")
    report(base, model, "sorting")


def decide(run, row, verdict, state):
    with acting("decide", decision=f"{run.rpartition('/')[2]}-{row['id']}", verdict=verdict):
        changed = api.v2("POST", run + f"/photos/{row['id']}/decision", json=dict(
            policyRevision=state["policyRevision"], revision=row["decisionRevision"], decision=verdict, override=True))
    assert changed["decision"] == verdict
    return changed


def work(again=False):
    if again:
        base = (root / "base").read_text(encoding="utf-8")
        set_aside_unlisted_pass(base)
    else:
        project = api.project("goodbad")
        base = "/projects/" + project
        (root / "base").write_text(base, encoding="utf-8")
        api.prepare("goodbad", base)
        attempt("inspector", lambda: api.call("POST", "/api/session/users", json=dict(
            username="checker", password=secrets.token_hex(24), projectRoles={project: "inspector"})))
        attempt("key", lambda: api.v2("POST", base + "/inference-keys", json=dict(name="검사 라인"))["key"])
        if (any(user["role"] == "inspector" for user in get(base + "/access")["users"])
                and len(get(base + "/inference-keys")["items"]) == 1):
            result("inspector role and line key verified")
        else:
            fail("inspector role or line key missing")
        if (root / "url").exists():
            attempt("listener", lambda: hook(base))
        for task in ("detection", "segmentation", "anomaly"):
            attempt(task, lambda: seed(task))
        attempt("numbers", numbered)
        line = root / "line"
        for i in range(6):
            (line / "in" / f"part-{i}.png").write_bytes(photo(400 + i, "defect" if i % 2 else "good")[0])
        api.v2("POST", "/server/inspection-folders", json=dict(name="검사", input=str(line / "in"), output=str(line / "out")))
    model, run, state, rows = train_and_inspect(base)
    assert len(rows) == 6 and all(r["verdict"] in ("REVIEW", "OK", "NG") and not r.get("processingError") for r in rows)
    for i, verdict in enumerate(["NG"] if again else ["OK", "NG", "NG"]):
        row = rows[i]
        url = run + f"/photos/{row['id']}/decision"
        guard = dict(policyRevision=state["policyRevision"], revision=row["decisionRevision"])
        identifier = f"{run.rpartition('/')[2]}-{row['id']}"
        if again:   # the same picture as the first photo of the first inspection, which a person had passed. Noted before it is done
            (root / "rejected").write_text(json.dumps([run, row["id"], row["name"]]), encoding="utf-8")
        changed = decide(run, row, verdict, state)
        if i == 2:
            guard["revision"] = changed["decisionRevision"]
            with acting("decide", decision=identifier, verdict=None):
                assert not api.v2("DELETE", url, params=guard)["decision"]
    result(f"inspected={len(rows)} decisions={'reject' if again else 'pass reject undo'}")
    if not again:
        copied = api.v2("POST", run + "/copy", json=dict(folder="검사"))
        (root / "copy").write_text(json.dumps([run, copied["snapshot"]]), encoding="utf-8")
        result("published version has no evaluation sheets route, exercising after upgrade")
    else:
        attempt("sheet", lambda: sheet(base))
        attempt("existing pass copies", verify_passes)
        attempt("the pass taken back", lambda: taken_back_told(base))
    attempt("inspection report", lambda: report(base, run, "inspection"))
    if again:   # the end of the stage: nothing is asked of the server after this sample
        attempt("everything inspected since the update", lambda: reconcile(base))
        attempt("the verdict of every photo", lambda: every_photo("copy", "rejected"))
    if not again and os.environ["PART"] == "A":
        attempt("evaluation report", lambda: report(base, model, "evaluation"))
        second = root / "line/sorting"
        second.mkdir()
        (root / "line/sorted").mkdir()
        for i in range(6):
            (second / f"kind-{i}.png").write_bytes(photo(700 + i, ("dent", "scratch", "stain")[i % 3])[0])
        api.v2("POST", "/server/inspection-folders", json=dict(
            name="종류", input=str(second), output=str(root / "line/sorted")))
        attempt("sorting", sorting)


def taken_back_told(base):
    """Rule 4. The receiver had been told of the first photo: to be reviewed, then passed. The reject of the same picture took the
    pass back, and that is told after it, as a decision, with the withdrawal in its history and both reasons (``corrects``).

    All three are asked for. The published server puts each state of a record into the queue as a notice of its own and replaces
    none, so the first review is told although a person decided soon after. Only under this release can two be enough: a notice
    that says something else by the time it leaves goes out as the later one, and its attempt says ``superseded``. What counts in
    the end is what the model of the receiver follows (``receiver``)."""
    if not (root / "url").exists():
        return
    identifier = json.loads((root / "copy").read_text(encoding="utf-8"))[0].rpartition("/")[2] + "-1"
    for _ in range(30):
        told = [event for event in notices() if event.get("decisionId") == identifier and event.get("type", "decision") == "decision"]
        last = receiver(told)[0].get(identifier)
        if last and last["verdict"] not in PASSES:
            break
        time.sleep(1)
    result("photo 1 was told as " + " then ".join(f"{one['verdict']} (notice revision {one.get('noticeRevision')})" for one in told))
    passed_ = [n for n, one in enumerate(told) if one["verdict"] in PASSES]
    if not passed_:
        return fail("photo 1: the receiver was never told of the pass")
    if not any(one["verdict"] not in PASSES and not one.get("overrideHistory") for one in told[:passed_[0]]):
        fail("photo 1: the receiver was not told of the review before the pass")
    if not corrects(last) or earlier(last, withdrawal()) is not False:
        fail("photo 1: the receiver was not told that the pass was taken back")


def withdrawal():
    """The mark at which the journey began to reject the picture that it had passed. Without the acts it is the note of it, which
    is written before the reject is sent."""
    run, photo, _ = json.loads((root / "rejected").read_text(encoding="utf-8"))
    identifier = f"{run.rpartition('/')[2]}-{photo}"
    return next((start for facts, start, _ in acts("decide") if facts["decision"] == identifier), dict(at=(root / "rejected").stat().st_mtime))


def corrects(event):
    """Is this the notice that takes a pass back because the same picture was rejected elsewhere? A decision, which nobody made in
    the place of the pass, with the withdrawal as the last entry of its history and both reasons (decision_records, verdicts)."""
    told = event.get("overrideHistory") or [{}]
    last, named_ = told[-1], any("previous" in one for one in told)   # what it took back is said where the history says such a thing
    return (event.get("type", "decision") == "decision" and event.get("verdict") == "재검" and event.get("humanVerdict") is None
            and last.get("event") == "undo" and last.get("decision", ABSENT) is None and (last.get("previous") == "OK" or not named_)
            and event.get("reasons") == ["changed_evidence", product("verdicts").CONFLICT])


def settled():
    """(the queue of the server, the receipts of the listener): one sample of both, once nothing waits. The queue is read before
    the receipts and again after them. Where the two readings differ something was on its way, and both are read again."""
    for _ in range(30):
        queue, received = notices_in(os.environ["MV_DATA"]), notices()
        again = notices_in(os.environ["MV_DATA"])
        if queue and not queue["waiting"] and again and all(same(queue[key], again[key]) for key in ("waiting", "failed", "last", "attempts")):
            return queue, received
        time.sleep(1)
    fail("notices: the queue does not empty after the inspection")
    return queue, received


SHORT = {"합격": "OK", "불합격": "NG", "재검": "REVIEW"}   # the word of the ledger and of a notice, as the pages of an inspection spell it


def verdicts_agree(run, view, photos, listed, whole=False):
    """Two sources for a verdict. Of every photo of an inspection its own page and the list of the decisions say the same, and what
    the receiver follows is held against that list by ``last_word``. The inspection counts these photos and no other: a count
    that no photo owns is an objection. ``whole``: each of these words has to be there."""
    wrong, name = set(), run.rpartition("/")[2]
    ledger = {row["decisionId"]: row for row in listed if row["decisionId"].rpartition("-")[0] == name}
    page = {f"{name}-{row['id']}": row for row in photos}
    if page.keys() - ledger.keys():
        wrong.add("a photo of the new inspection is in no list of decisions")
    if ledger.keys() - page.keys():
        wrong.add("a decision is listed on a photo that the inspection does not have")
    shown = {one: "REVIEW" if row.get("needsReview") else row.get("decision") or row.get("verdict") for one, row in page.items()}
    for one, verdict in shown.items():
        if verdict is not None and one in ledger and verdict != (said := SHORT.get(ledger[one].get("verdict"))):
            wrong.add(f"photo {page[one]['id']} is {verdict} on the page of its inspection and {said} in the list of decisions")
    if None in shown.values():
        return wrong | ({"a photo of the inspection has no verdict on its page"} if whole else set())
    owned = Counter(shown.values())
    due = dict(counts={**owned}, total=len(page), processed=len(page), reviewCount=owned["REVIEW"])
    for key, value in due.items():
        if key not in view and not whole:
            continue
        told = {one: n for one, n in (view.get(key) or {}).items() if n} if key == "counts" else view.get(key)
        if not same(told, value):
            wrong.add(f"the {key} of the inspection are not those of its photos; {told} -> {value}")
    return wrong


# ---------- The last sample of a stage, and what a verdict in it rests on (docs/rebuild/customer-life-2026-12-30.md, section 18).

def read_whole(base, runs):
    """One complete read of what a verdict is told by: the list of the decisions, every inspection with its photos, the page of the
    operation. The queue and the receipts are read after it (``settled``) and belong to the same sample."""
    return dict(listed=get(base + "/decisions")["items"], runs={run: dict(view=get(run), page=get(run + "/photos")) for run in runs},
                status=get(base + "/operations-status"))


def number_of_data():
    data = len(taken_away())
    return f"-{data}" if data else ""


def told_at(stage, path):
    """An answer that the server gave at an earlier stage of this life, as ``snapshot`` saved it. None: there is none."""
    folder, manifest = root / dict(remove="retained").get(stage, stage), root / ("retained" if stage in ("remove", "reinstall") else "before") / "urls"
    if not (folder.exists() and manifest.exists()):
        return None
    urls = json.loads(manifest.read_text(encoding="utf-8"))
    file = folder / str(urls.index("/api/v2" + path)) if "/api/v2" + path in urls else None
    if file is None or not file.exists() or file.with_suffix(".status").read_text(encoding="utf-8") != "200":
        return None
    return json.loads(file.read_text(encoding="utf-8"))


STAGE_BEFORE = {"continue": "compare", "inspect-last": "reinstall"}   # what is asked in between is held against this sample
VERDICT = ("verdict", "modelVerdict", "initialVerdict", "humanVerdict")   # the words of a record that say one
RECORDED = {"OK": "합격", "NG": "불합격", None: "재검"}


def stood_before(base):
    """({decision: its record at the last sample of the stage before}, are these whole). The published record stands in for a stage
    that saved none, with a pass that no person gave as the re-check that this release makes of it."""
    stage = STAGE_BEFORE.get(step)
    if stage and (root / stage).exists():
        return {row["decisionId"]: row for row in (told_at(stage, base + "/decisions") or {}).get("items", ())}, True
    rows = (published(base + "/decisions") or {}).get("items", []) if (root / "before/urls").exists() else []
    return {row["decisionId"]: dict(row, verdict="재검") if row.get("verdict") in PASSES and not row.get("humanVerdict") else row for row in rows}, False


def by_the_model(row, listed):
    """What is wrong with the verdict of a photo that no person decided. This release passes nothing by itself. It rejects what the
    model rejects at the line of the record's own policy. What the model rejects and a person has to see says why: it was drawn for the
    sample, or a person decided on the same picture before."""
    policy, score, called = row.get("policy") or {}, row.get("defectScore"), row.get("modelVerdict")
    line, held = policy.get("defectThreshold"), policy.get("automaticRejectHeld") is not False
    over = score >= line if all(type(one) in (int, float) for one in (score, line)) else None
    sampled = product("decision_records").undecided_sample(row) or row.get("reasons") == ["reject_sample"] and isinstance(row.get("rejectSample"), dict)
    if row["verdict"] == "불합격":
        if called != "NG" or row.get("initialVerdict") != "불합격" or row.get("reasons") != ["NG"] or held or not over:
            return "is rejected, and neither a person nor the model at the line of its record did it"
    elif row["verdict"] != "재검":
        return "is passed, and no person passed it"
    elif not sampled:
        if row.get("initialVerdict") != "재검" or row.get("humanVerdict") is not None:
            return "waits, and its record has another word beside it"
        seen = any(one.get("photoHash") == row.get("photoHash") and one is not row and one.get("overrideHistory") for one in listed)
        if (called == "NG" or over) and not held and not ((row.get("reasons") or [None])[0] == "changed_evidence" and seen):
            return "waits although the model rejects it, and no reason that its record has explains it"
        if called == "OK" or called == "NG" and over is False:
            return "waits, and its record names a call that the model did not make"
    return None


def rests(base, listed):
    """A basis for every verdict of the last sample. Fresh answers that agree prove nothing when all of them changed together. So a
    photo that the stage before knew says what it said then, unless its history grew, and then the grown history says it: a
    decision of a person, or the withdrawal of one. A photo that is new says what a person or the model said (``by_the_model``)."""
    (known, whole), wrong = stood_before(base), set()
    if whole and not known:
        wrong.add("the stage before saved no list of decisions, and nothing tells which verdict changed")
    for row in listed:
        before, history, photo_ = known.get(row["decisionId"]), row.get("overrideHistory") or [], f"photo {row.get('rowId')}"
        old = (before or {}).get("overrideHistory") or []
        if before is not None and len(old) == len(history):
            other = {place.split(".")[1].partition("[")[0].rstrip("+-") for place in changes(before, row)} if whole else {
                key for key in VERDICT if key in before and not same(before[key], row.get(key))}
            if other:
                wrong.add(f"{photo_} has another {','.join(sorted(other))} than at the stage before and the same history; verdict {before.get('verdict')} -> {row.get('verdict')}")
            continue
        if before is not None and not same(old, history[:len(old)]):
            wrong.add(f"{photo_} has another history than at the stage before, not a longer one")
        if history:
            last = history[-1].get("decision")
            if row["verdict"] != RECORDED.get(last) or row.get("humanVerdict") != last:
                wrong.add(f"{photo_} is {row['verdict']} and the last entry of its history does not say so")
            if before is not None and (other := {key for key in ("modelVerdict", "initialVerdict", "defectScore", "policy") if not same(before.get(key), row.get(key))}):
                wrong.add(f"{photo_} was decided, and with it its {','.join(sorted(other))} changed")
        elif said := by_the_model(row, listed):
            wrong.add(f"{photo_} {said}")
    if gone := known.keys() - {row["decisionId"] for row in listed}:
        wrong.add(f"{len(gone)} decisions of the stage before are in the list no more")
    return wrong


FOLLOWS = {"counts", "decisionVersion", "needsReviewCount", "reviewCount", "state"}   # a decision on a photo moves these of its inspection
DECIDED = {"decision", "decisionRevision", "needsReview", "previousDecision", "reasonCode", "reasonMessage", "recordedVerdict", "rejectElsewhere", "returnedFor",
           "reviewedAt", "reviewer", "undoRecords"}   # and these of the photo
DESIGNATED = {"activeModelId", "passCriterion", "passCriterionRevision"}   # the model that this stage trained and designated is named on the page of the operation


def tops(before, now):
    """The fields of the first level that are other ones now."""
    return {key for key in before.keys() | now.keys() if not same(before.get(key, ABSENT), now.get(key, ABSENT))}


def held_before(base, sample):
    """What the pages of the sample say of an inspection, of its photos and of the operation, held against the stage before field by
    field. Only what follows from a longer history of a photo, or from the model of this stage, can be another value. An inspection
    that is new has every field of a known one, and what is counted nowhere in this journey stays at the number that it has there."""
    (known, whole), stage, wrong = stood_before(base), STAGE_BEFORE.get(step), set()
    if not whole:
        return wrong
    grown = {row["decisionId"] for row in sample["listed"] if (old := known.get(row["decisionId"])) and len(old.get("overrideHistory") or []) != len(row.get("overrideHistory") or [])}
    views = {run: view for run in sample["runs"] if (view := told_at(stage, run))}
    for run, one in sample["runs"].items():
        name, page = run.rpartition("/")[2], grouped("/api/v2" + run)
        if run in views:
            rows = {row["id"]: row for row in (told_at(stage, run + "/photos") or {}).get("items", ())}
            own = {number.rpartition("-")[2] for number in grown if number.rpartition("-")[0] == name}
            if other := {key for key in tops(views[run], one["view"]) if key in views[run] or one["view"][key] != 0} - (FOLLOWS if own else set()):
                wrong.add(f"{page} has another {','.join(sorted(other))} than at the stage before")
            for row in one["page"]["items"]:
                if other := tops(rows.get(row["id"]) or {}, row) - (DECIDED if str(row["id"]) in own else set()):
                    wrong.add(f"{page} photo {row['id']} has another {','.join(sorted(other))} than at the stage before")
        elif views:
            like, new = next(iter(views.values())), one["view"]
            if gone := like.keys() - new.keys():
                wrong.add(f"{page} is new and lacks {','.join(sorted(gone))}")
            if other := {key for key, value in like.items() if key not in {*FOLLOWS, "designationRevision", "processed", "total"} and type(value) in (int, bool, type(None))
                         and key in new and type(new[key]) in (int, bool) and not same(value, new[key])}:
                wrong.add(f"{page} is new and counts {','.join(sorted(other))}")
    if old := told_at(stage, base + "/operations-status"):
        trained = any(run not in views and one["view"].get("modelId") != next(iter(views.values()), {}).get("modelId") for run, one in sample["runs"].items())
        if other := tops(old, sample["status"]) - (DESIGNATED if trained else set()):
            wrong.add(f"{grouped('/api/v2' + base + '/operations-status')} has another {','.join(sorted(other))} than at the stage before")
        # The evaluation in the rule of the pass is that of the model. The rule itself is the one of before.
        if other := tops(old.get("passCriterion") or {}, sample["status"].get("passCriterion") or {}) - (
                {"approvalRevision", "certification", "facts"} & (sample["status"].get("passCriterion") or {}).keys()):
            wrong.add(f"the page of the operation has another {','.join(sorted(other))} in the rule of the pass than at the stage before")
    if listed := [*known.values()]:
        always = set.intersection(*(set(row) for row in listed))
        for row in sample["listed"]:
            # A photo that was drawn to be judged without the answer of the model does not tell it (decision_records.hide_pending_prediction).
            if (gone := always - row.keys()) and not product("decision_records").undecided_sample(row):
                wrong.add(f"the record of photo {row.get('rowId')} lacks {','.join(sorted(gone))}")
        shown = [set(row) for run in views for row in (told_at(stage, run + "/photos") or {}).get("items", ())]
        for run, one in sample["runs"].items():
            for row in one["page"]["items"] if shown else ():
                if gone := set.intersection(*shown) - row.keys() - {"reason"}:   # only a photo that the model does not reject has one
                    wrong.add(f"{grouped('/api/v2' + run)} photo {row['id']} lacks {','.join(sorted(gone))}")
    return wrong


def said_twice(sample):
    """What two answers of the sample say of one photo, one inspection or one evaluation, and what a record says twice of itself. The
    values come from one source and are compared with each other: none of them is taken because it has the right shape."""
    records, wrong = {row["decisionId"]: row for row in sample["listed"]}, set()

    def alike(what, *pairs):
        for name, left, right in pairs:
            if left is not ABSENT and right is not ABSENT and not same(left, right):
                wrong.add(f"{what} says two things of {name}")

    for row in sample["listed"]:
        history, what = row.get("overrideHistory") or [], f"the record of photo {row.get('rowId')}"
        first, last = row.get("firstAnswer", ABSENT), history[-1] if history else {}
        if first is not ABSENT:
            alike(what, ("its first answer", first and first.get("verdict"), row.get("initialVerdict") if history else None))
            taken = last.get("event") == "undo" and (last.get("act") or {}).get("kind") == "return"
            alike(what, ("the pass that was taken back", row.get("recordedVerdict"), RECORDED[last.get("previous")] if taken else None))
        for i, entry in enumerate(history):
            alike(what, ("an entry of its history", (entry.get("act") or {}).get("verdict", ABSENT), entry.get("decision")), ("the order of its history", entry.get("revision", ABSENT), i + 1),
                  ("what an entry replaced", entry.get("previous", ABSENT), history[i - 1].get("decision") if i else None))
    for run, one in sample["runs"].items():
        name, view, photos = run.rpartition("/")[2], one["view"], one["page"]["items"]
        what = grouped("/api/v2" + run)
        alike(what, ("the length of its list", one["page"].get("total", ABSENT), len(photos)), ("its number", view.get("id", ABSENT), name),
              ("the photos that a person has to see", view.get("needsReviewCount", ABSENT), sum(bool(row.get("needsReview")) for row in photos)),
              ("the decisions on its photos", view.get("decisionVersion", ABSENT), sum(row.get("decisionRevision") or 0 for row in photos)))
        for row in photos:
            record, what_ = records.get(f"{name}-{row['id']}"), f"photo {row['id']}"
            if record is None:
                continue   # ``verdicts_agree`` objects
            alike(what_, *((key, row[key], record[key]) for key in sorted(row.keys() & record.keys() - {"verdict", "recordedVerdict"})),
                  *((key, view[key], record[key]) for key in sorted(view.keys() & record.keys())),
                  ("the call of the model", row.get("sampleOf") or row.get("verdict") or ABSENT, record.get("modelVerdict", ABSENT)), ("its confidence", row.get("confidence", ABSENT), record.get("score", ABSENT)),
                  *((("the decision of a person", row.get("decision", ABSENT), record.get("humanVerdict", ABSENT)),
                     ("the number of its decisions", row.get("decisionRevision", ABSENT), len(record["overrideHistory"]) if "overrideHistory" in record else ABSENT)) if WHOLE else ()),
                  ("the pass that was taken back", RECORDED.get(row["recordedVerdict"], row["recordedVerdict"]) if "recordedVerdict" in row else ABSENT, record.get("recordedVerdict", ABSENT)),
                  ("a good that the model did not give", row.get("heldModelGood", ABSENT), record.get("modelWouldPass", ABSENT)),
                  ("a reject of a person", row.get("rejectedBefore", ABSENT), any(entry.get("decision") == "NG" for entry in record["overrideHistory"]) if "overrideHistory" in record else ABSENT),
                  ("the number of the photo", row["id"], record.get("rowId", ABSENT)), ("its inspection", name, record.get("runId", ABSENT)))
            if earlier_ := row.get("previousDecision"):   # what a person said of the same picture in another inspection
                source = records.get(f"{earlier_.get('sourceRun')}-{earlier_.get('sourcePhotoId')}") or {}
                if source.get("photoHash", ABSENT) != record.get("photoHash") or earlier_.get("decision") not in {entry.get("decision") for entry in source.get("overrideHistory") or []}:
                    wrong.add(f"{what_} names a decision that no person gave on its picture")
    status, newest_ = sample["status"], max((one["view"] for one in sample["runs"].values()), key=lambda view: view.get("createdAt") or "", default={})
    alike("the page of the operation", ("the designated model", status.get("activeModelId", ABSENT), newest_.get("modelId", ABSENT)))
    criterion, used = status.get("passCriterion") or {}, (newest_.get("policy") or {}).get("passCriterion") or {}
    facts, old = criterion.get("facts") or {}, used.get("facts") or {}
    alike("the page of the operation", *((f"the evaluation, {key}", facts.get(key, "nothing"), old[key]) for key in sorted(old) if "facts" in criterion),
          *((f"the rule of the pass, {key}", criterion[key], used[key]) for key in ("rule", "ruleRevision", "minimumDefects", "exceptionEnabled") if key in criterion and key in used),
          *((f"the proof of the rule, {key}", (criterion.get("certification") or {}).get(key, "nothing"), (used.get("certification") or {})[key])
            for key in ("met", "cohort", "reason") if key in (used.get("certification") or {}) and "certification" in criterion))
    return wrong


def every_photo(*names):
    """The end of a stage. Everything is read whole once more and held field by field against the sample that ``reconcile`` judged and
    saved: a verdict that only this read says has gone through no rule. ``verdicts_agree`` is asked for whole inspections, each kept
    under its name, and no word may be absent."""
    base = (root / "base").read_text(encoding="utf-8")
    runs = [json.loads((root / name).read_text(encoding="utf-8"))[0] for name in names]
    again, kept, photos = read_whole(base, runs), root / f"sample{number_of_data()}", 0
    for run in runs:
        rows = again["runs"][run]["page"]["items"]
        photos += len(rows)
        for one in sorted(verdicts_agree(run, again["runs"][run]["view"], rows, again["listed"], whole=True)):
            fail(f"verdicts: {one}")
    if (root / "url").exists():
        if not kept.exists():
            fail("the last sample of this stage was not saved")
        else:
            again["queue"], again["received"] = settled()
            sample, again = json.loads(kept.read_text(encoding="utf-8")), json.loads(json.dumps(again))
            again["runs"] = {**sample["runs"], **again["runs"]}   # one that is not asked for again stays as it was read
            for one in (sample, again):   # when a queue was read is no word of it
                for queue in (one["queue"], *(one["queue"].get("others") or {}).values()):
                    queue.pop("at", None)
            if moved := {place.rstrip("+-") for place in changes(sample, again)}:
                fail(f"the last read differs from the sample that was judged {','.join(sorted(re.sub('/inspections/[^.]+', '/inspections/*', place) for place in moved))}")
    else:
        for one in sorted(rests(base, again["listed"])):
            fail(f"verdicts: {one}")
    result(f"verdicts of {photos} photos in {len(names)} inspections were held against the list of decisions and the counts")


def queue_whole(old, new):
    """What a queue says of itself: its last number is the highest that it gave, and each notice that waits has one text."""
    if not WHOLE:   # a case that writes no texts and no last number of its own
        return
    numbers = [{row[0] for row in new.get(name, ())} for name in ("waiting", "bodies", "texts")]
    if numbers[0] != numbers[1] or new.get("texts") is not None and numbers[2] - numbers[1]:
        yield "the waiting notices and their texts are not the same ones"
    highest = max([old["last"], *(row[0] for name in ("waiting", "failed", "attempts") for row in new[name])])
    # A restored queue goes on with numbers of its own, that no server gave before: they begin at the moment of its first start.
    if new["last"] != highest and not ((step == "return" or step.startswith("restore-")) and new["last"] > highest and not {row[0] for row in new["waiting"]} - {row[0] for row in old["waiting"]}):
        yield "the last number of a queue is not the highest that it gave"


def before_the_removal(target, queue, received):
    """The queue and the receipts of the snapshot that the reinstalled server is held against. Since the second restore the receiver was
    registered again, which begins a new list of attempts (``registered``), and what waited went out."""
    kept = [root / "restore-2" / name for name in ("notices", "events")]
    if not all(one.exists() for one in kept):
        return
    then, before = (json.loads(one.read_text(encoding="utf-8")) for one in kept)
    if received[:len(before)] != before:
        yield "listener history changed"
    if not queue or not queue["address"]:
        yield "notices: the receiver that was registered again is unknown"
        return
    kept_list = then["attempts"] and queue["attempts"][-len(then["attempts"]):] == then["attempts"]
    yield from on_the_way(dict(then, address=True, attempts=then["attempts"] if kept_list else []), before, queue, received)
    urls = json.loads((target / "urls").read_text(encoding="utf-8"))
    for url, own in [(SERVER + "/admin-summary", queue), *((f"/api/v2/projects/{number}/{page}", now) for number, now, _ in each_queue(queue, queue) for page in ("decision-webhook", "operations-status"))]:
        if (answer := page_of(target, urls, url)) and (wrong := notices_told(grouped(url), answer, own, own)):
            yield f"{grouped(url)} does not say what the queue holds {','.join(sorted(wrong))}"
    for one in sorted(miscounted(page_of(target, urls, SERVER + "/admin-summary") or {})):
        yield f"{grouped(SERVER + '/admin-summary')} does not count what it lists {one}"


def on_the_way(then, before, now, received):
    """What is wrong with the queue and the receipts of a stage that goes on with the queue of the stage before (``then``, and the
    receipts ``before``), in the project of the journey and in every other one."""
    for project, old, new in each_queue(then, now):
        own, since = notices_of(project, received), len(notices_of(project, before))
        if old["address"] is not new["address"]:
            yield "notices: a receiver is registered or gone, and nobody did it"
        for one in sorted({*queue_whole(old, new)} | notices_follow(old, new, own[since:], arrived_after(old, own[since:], then)) | receipts_match(old, new, own, since)):
            yield f"notices{'' if project == journeyed() else ' of another project'}: {one}"


def reconcile(base, run=None):
    """Rule 3: what was inspected since the update is in no published answer, and a return takes it away. So the list of the server
    is kept here with the data that it ran on, and every receipt is held against it now and at every later stage.

    Everything that the server is asked for is read first, and the queue and the receipts last, as one sample. Every check comes
    after that and uses this sample, which is handed back for the checks of the caller."""
    if not (root / "url").exists():
        return None
    settled()
    runs = [run] if run else [json.loads((root / name).read_text(encoding="utf-8"))[0] for name in ("copy", "rejected")]
    first = json.loads((root / "copy").read_text(encoding="utf-8"))[0]
    sample = read_whole(base, [*dict.fromkeys((first, *runs))])
    listed, (view, photos), left = sample["listed"], (sample["runs"][runs[-1]]["view"], sample["runs"][runs[-1]]["page"]["items"]), [*no_warning_left(base, sample, runs)]
    (queue, events), data = settled(), len(taken_away())
    (root / f"inspected{number_of_data()}").write_text(json.dumps(listed), encoding="utf-8")
    (root / f"sample{number_of_data()}").write_text(json.dumps(dict(sample, queue=queue, received=events)), encoding="utf-8")
    names, received = {row["decisionId"] for row in listed}, notices_of(journeyed(), events)
    wrong = sorted(against_the_record(journeyed(), received, queue) | stream(received, queue) | last_word(received, queue) | verdicts_agree(runs[-1], view, photos, listed)
                   | {*every_state_told(queue, received, listed), *decisions_kept(data, listed)})
    left += [f"verdicts: {one}" for one in sorted(rests(base, listed) | held_before(base, sample) | said_twice(sample))]
    folder = root / str(STAGE_BEFORE.get(step))
    if (folder / "events").exists():
        before = json.loads((folder / "events").read_text(encoding="utf-8"))
        if not same(events[:len(before)], before):
            left.append("notices: what the receiver took before this stage reads in another way now")
        if run is None:   # ``inspect_last`` has read both itself when it began
            left += on_the_way(json.loads((folder / "notices").read_text(encoding="utf-8")), before, queue, events)
    for one in (*(f"notices: {one}" for one in wrong), *left):
        fail(one)
    result(f"notices since the update: {len(names)} decisions listed, {len({e.get('decisionId') for e in received} & names)} of them told, "
           + ("differences are listed" if wrong or left else "the last word of each is the one of the list, and no page warns of a correction or a copy any more"))
    return queue, events


def inspect_last():
    """After the return, both restores, the new registration, the removal and the reinstall: two new photos, one passed and one
    rejected by a person, under the same rules. The receiver gives no answer to the reject once, and it has to come again."""
    if not (root / "url").exists():
        return
    base = (root / "base").read_text(encoding="utf-8")
    then, before = settled()
    since = len(before)
    folder = root / "line/last"
    folder.mkdir()
    (root / "line/last-out").mkdir()
    for i, kind in enumerate(("good", "defect")):
        (folder / f"last-{i}.png").write_bytes(photo(900 + i, kind)[0])
    api.v2("POST", "/server/inspection-folders", json=dict(name="마지막", input=str(folder), output=str(root / "line/last-out")))
    model = base + "/models/" + get(base + "/models")["activeModelId"]
    run = base + "/inspections/" + api.v2("POST", model + "/inspections/folder", json=dict(folder="마지막"))["id"]
    (root / "last").write_text(json.dumps([run]), encoding="utf-8")
    state = api.wait(run, ("completed", "needs_review"), seconds=600)
    rows = get(run + "/photos")["items"]
    assert len(rows) == 2 and not any(row.get("processingError") for row in rows)
    for row, verdict in zip(rows, ("OK", "NG")):
        settled()
        if verdict == "NG":
            (root / "silent").touch()
        else:   # this release takes no pass on a photo that the person did not open (shown.require)
            get(run + f"/photos/{row['id']}/image")
            time.sleep(1)
        decide(run, row, verdict, state)
    now, received = reconcile(base, run)   # the one sample of the state checks, for the checks of the transport as well
    own = notices_of(journeyed(), received[since:])
    for one in on_the_way(then, before, now, received):
        fail(one)
    unheard = {event["delivery"]: [one for one in own if one["delivery"] == event["delivery"]] for event in own if event.get("answered") is False}
    for number, sent in unheard.items():
        result(f"the notice without an answer: delivery {number}, " + ", then ".join(
            f"verdict {one.get('verdict')} revision {one.get('noticeRevision')} body {digest(told_of(one))[:16]}" for one in sent))
    if len(unheard) != 1 or any(len(sent) != 2 or len({digest(told_of(one)) for one in sent}) != 1 for sent in unheard.values()):
        fail("notices: the one without an answer did not come again once under its number with the same body")
    if any((one.get("decisionId"), one.get("verdict")) != (f"{run.rpartition('/')[2]}-{rows[1]['id']}", "불합격") for sent in unheard.values() for one in sent):
        fail("notices: the one without an answer is not the reject of the last batch")
    result(f"inspected after the reinstall={len(rows)} receipts={len(own)} delivery numbers={len({one['delivery'] for one in own})} without an answer={len(unheard)}")


# ---------- One model of the receiver. The administrator's guide says what a receiver has to do (docs/manual/administrator.md,
# "수신 서버에서 확인하는 방법", 3): it drops a delivery that it took, by project and number, and of a decision it follows the notice
# with the largest revision. This is that receiver and nothing more. Every receipt goes through it in the order of arrival.
SECONDARY = ("modelDisplayName", "overrideHistory", "reasonDetails")   # what the guide lets differ when a waiting pass comes again


def told_of(event, *without):
    """What a notice says, with the fields that leave this release: the published one sent a record whole."""
    return {key: value for key, value in named_body(event).items() if key not in (*LISTENER, *without)}


def waited_in_backup():
    """{(project, delivery number): the pass that waited} in the backup that both restores bring back (customer_life.sh, ``restore``)."""
    file = root / "before.notices"
    held = file.exists() and json.loads(file.read_text(encoding="utf-8")) or {}
    found = {}
    for project, queue in ((journeyed(), held), *held.get("others", {}).items()):
        waiting = {row[0] for row in queue.get("waiting", ()) if row[1] == "decision"}
        found.update(((project, str(number)), text) for number, text in queue.get("texts", ()) if number in waiting)
    return found


def receiver(received, now=None):
    """({decision: the notice that it follows}, [(a receipt, what is wrong with the stream there)]). A pass may come again with other
    secondary fields after a restore, if the backup shows that it waited there and the product's own rule lets it go."""
    taken, follows, wrong = {}, {}, []
    restores = [start for facts, start, _ in acts("serving") if facts["release"] == NOBODY]
    for event in received:
        number, revision = (event.get("project", journeyed()), str(event.get("delivery"))), event.get("noticeRevision")
        if first := taken.get(number):   # dropped, whatever it says
            ledger, waited = product("decision_records"), waited_in_backup().get(number)
            restored = waited is not None and any(earlier(first, mark) and earlier(event, mark) is False for mark in restores) and (
                ledger._waited_pass(ledger.RESTORED, json.dumps(waited), told_of(event)))
            if not same(*(told_of(one, *SECONDARY) if restored else {key: one[key] for key in one if key not in LISTENER} for one in (first, event))):
                wrong.append((event, "a delivery number arrived again with another body"))
            elif not restored and first.get("answered", True):
                wrong.append((event, "the server sent again what the receiver had taken"))
            taken[number] = event
            continue
        taken[number] = event
        if event.get("type", "decision") != "decision" or event.get("decisionId") is None:
            continue
        held, by = follows.get(event["decisionId"]), sender(event, now)
        known, plain = (held or {}).get("noticeRevision"), by != RELEASED and revision is None   # the published server gives none
        known = known if type(known) is int else None
        if by == RELEASED and type(revision) is not int:
            wrong.append((event, "this release told a decision without a revision"))
            continue   # the receiver has nothing to order it by, and leaves it
        elif held and not (plain and known is None) and not (type(revision) is int and revision > (known or 0)) and not same(
                told_of(held, "noticeRevision"), told_of(event, "noticeRevision")):
            wrong.append((event, "a notice says something else than the one before it, and its revision did not rise"))
        if held is None or (known is None if plain else type(revision) is int and revision > (-1 if known is None else known)):
            follows[event["decisionId"]] = event
    return follows, wrong


def stream(received, now=None):
    """What is wrong with the stream of the receipts, each told at the stage at which it is seen first."""
    wrong = set()
    for event, said in receiver(received, now)[1]:
        told_once(wrong, event, f"{said}: first at {first_seen(event)}, photo {event.get('rowId')}, verdict {event.get('verdict')}, revision {event.get('noticeRevision')}")
    return wrong


def last_word(received, now=None):
    """The state rule: of every photo that the records call decided, the receiver ends with the last word of its record. The records
    are the published ones; of a photo that was inspected or decided since, the list of the server that did it. What a return or a
    restore took away stays told as it was: nothing that comes later may move the receiver from there without a record of its own.
    A notice that still waits excuses its own photo."""
    rows = (published(f"/projects/{journeyed()}/decisions") or {}).get("items", []) if acts("serving") and (root / "before/urls").exists() else []
    known, due = {row["decisionId"]: row for row in rows}, {row["decisionId"]: row for row in rows}
    for data, listed in lists():
        due.update((row["decisionId"], row) for row in listed if not data or moved_since(row, known))
    wrong, follows = set(), receiver(received, now)[0]
    late = {row[3] for row in now["waiting"] if row[1] == "decision"} if now and now["address"] else set()
    for identifier, record in due.items():
        event = follows.get(identifier)
        if identifier in late:
            continue
        if event is None:
            wrong.add(f"photo {record.get('rowId')} was inspected and the receiver was never told")
        elif event.get("verdict") != as_listed("verdict", record, {"verdict": None, **event}) or len(event.get("overrideHistory") or ()) != len(record.get("overrideHistory") or ()):
            wrong.add(f"the last word on photo {record.get('rowId')} is not what its record says; verdict {record.get('verdict')} -> {event.get('verdict')}, "
                      f"revision {len(record.get('overrideHistory') or ())} -> {len(event.get('overrideHistory') or ())}")
    return wrong


def moved_since(row, known):
    """Was this photo of a list inspected or decided on these data, and not already before the update?"""
    before = known.get(row["decisionId"])
    return before is None or len(before.get("overrideHistory") or ()) != len(row.get("overrideHistory") or ())


def routes():
    # Use the published web contract, including binary downloads. Only bind resources that exist.
    contract = (Path("web/src/api/generated.ts")).read_text(encoding="utf-8")
    templates = re.findall(r'"GET /api/v2([^"]*)"', contract)
    for url in ("/api/session/me", "/api/session/users", "/api/session/people"):
        yield url
    for path in templates:
        if "{" not in path:
            yield "/api/v2" + path
    for project in get("/projects")["items"]:
        base = "/projects/" + project["id"]
        for template in templates:
            if not template.startswith("/projects/{project_id}"):
                continue
            path = template.replace("/projects/{project_id}", base)
            if "{" not in path:
                if path.endswith("/decision-search"):
                    path += "?q=.png"
                    for fmt in ("csv", "jsonl"):
                        yield "/api/v2" + path + "&format=" + fmt
                if path.endswith("/decision-summary"):
                    day = datetime.now(timezone.utc).date()
                    path += f"?start={day}T00:00:00Z&end={day+timedelta(days=1)}T00:00:00Z"
                yield "/api/v2" + path
        photos = get(base + "/photos")["items"]
        if project["task"] in ("segmentation", "detection"):
            for extension in ("coco", "labelme", "yolo"):
                yield "/api/v2" + base + "/label-exports/" + extension
        for item in photos:
            for suffix in ("thumbnail", "original", "preview", "full.jpg", "label-drafts", "mask", "mask/labelme",
                           "pixels/0/0.png", "region-preview.jpg", "rotated-boxes", "ocr-proposals", "prelabel", "smart-proposal"):
                if suffix.startswith("mask") and project["task"] != "segmentation":
                    continue
                if suffix in ("label-drafts", "smart-proposal") and project["task"] not in ("detection", "segmentation"):
                    continue
                if suffix == "prelabel" and project["task"] != "detection":
                    continue
                if suffix in ("ocr-proposals", "rotated-boxes"):
                    continue  # No text-reading or oriented-box projects.
                yield f"/api/v2{base}/photos/{item['id']}/{suffix}"
        for item in get(base + "/snapshots")["items"]:
            yield f"/api/v2{base}/snapshots/{item['id']}"
            yield f"/api/v2{base}/snapshots/{item['id']}/export"
        for item in get(base + "/models")["items"]:
            mid = item["id"]
            for path in templates:
                if "/models/{model_id}/" in path and path.count("{") == 2:
                    yield "/api/v2" + path.format(project_id=project["id"], model_id=mid)
            for photo_item in photos:
                pid = photo_item["id"]
                for size in ("thumbnail", "preview", "original"):
                    yield f"/api/v2{base}/models/{mid}/evidence/photos/{pid}/{size}"
                yield f"/api/v2{base}/models/{mid}/explanations/photos/{pid}"
            for evaluation in get(base + "/models/" + mid + "/evaluations"):
                yield f"/api/v2{base}/models/{mid}/evaluations/{evaluation['id']}/missed"
            yield f"/api/v2{base}/jobs/{mid}"
            yield f"/api/v2{base}/trainings/{mid}/curves"
        for run in get(base + "/inspections")["items"]:
            path = base + "/inspections/" + run["id"]
            for suffix in ("", "/photos", "/results.csv", "/rows", "/archive"):
                yield "/api/v2" + path + suffix
            for row in get(path + "/photos")["items"]:
                for suffix in ("image", "pixels/0/0.png", "view", "view/base.jpg", "view/0/0/0.jpg"):
                    yield f"/api/v2{path}/photos/{row['id']}/{suffix}"
        for suffix in ("/decisions?format=csv", "/decisions?format=jsonl"):
            yield "/api/v2" + base + suffix
    for saved in root.glob("report-*"):
        yield from json.loads(saved.read_text(encoding="utf-8"))


def named(key):
    """A name of the data as a step of a place. The signs of a place itself (+ joined, - gone, a dot, a list) can stand in the
    name of a label or of a folder, so such a name is quoted: what is said of its value is never read as an addition."""
    return json.dumps(key, ensure_ascii=False) if re.search(r'[-+.\[\]",]|^(length|content|)$', key) else key


def changes(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in a.keys() | b.keys():
            if k not in a or k not in b:
                yield f"{path}.{named(k)}" + ("+" if k in b else "-")
            else:
                yield from changes(a[k], b[k], f"{path}.{named(k)}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield path + ".length"
        for left, right in zip(a, b):
            yield from changes(left, right, path + "[]")
    elif a != b or type(a) != type(b):
        yield path or "content"


def same(a, b):
    """Equal in every part and in the kind of each value: a truth value is no number, and 0 is not 0.0."""
    return next(changes(a, b), None) is None


def close(told, due):
    """A share that was calculated. Zero is told as zero, and nothing else is."""
    if not all(type(one) in (int, float) for one in (told, due)):
        return False
    return told == due if 0 in (told, due) else math.isclose(told, due, rel_tol=1e-9)


def joined(a, b, path="", around=()):
    """(place, value, the earlier answer there, the later one there and what it stands in) of everything that only the later
    answer has, as ``changes`` names it."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in b:
            if k not in a:
                yield f"{path}.{named(k)}+", b[k], a, (b, *around)
            else:
                yield from joined(a[k], b[k], f"{path}.{named(k)}", (b, *around))
    elif isinstance(a, list) and isinstance(b, list):
        for left, right in zip(a, b):
            yield from joined(left, right, path + "[]", around)


# A table of the page has a line for each name of the data. It stands in the order of the names as a browser gives them, and a
# list of the order beside it (``counts.labelOrder``) goes before (web/src/api/http/mapping.ts, datasetFromServer).
NAMES_OF_THE_DATA = ("labels", "perClass")


def reordered(a, b, path=""):
    """The places where the page shows the names that both answers have in another order."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in a.keys() & b.keys():
            left, right = a[key], b[key]
            if key in NAMES_OF_THE_DATA and isinstance(left, dict) and isinstance(right, dict):
                shown = [[name for name in (one.get("labelOrder") or board_order(names) if key == "labels" else board_order(names))
                          if name in left and name in right] for one, names in ((a, left), (b, right))]
                if shown[0] != shown[1]:
                    yield f"{path}.{key} in another order"
            yield from reordered(left, right, f"{path}.{named(key)}")
    elif isinstance(a, list) and isinstance(b, list):
        for left, right in zip(a, b):
            yield from reordered(left, right, path + "[]")


def shape(value):
    """What kind of value it is, without its content: the log of the hosted journey is public. A code is a name."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{key if re.fullmatch('[A-Za-z_]+', key) else '*'}:{shape(one)}" for key, one in sorted(value.items())) + "}"
    if isinstance(value, list):
        return "[" + "|".join(sorted({shape(one) for one in value})) + "]"
    if value is None or isinstance(value, bool) or value in (0, ""):
        return json.dumps(value)
    if isinstance(value, str):
        return value if re.fullmatch("[a-z_]{1,40}", value) else "text"
    return "number"


def csv_fields(before, after):
    def rows(blob):
        return list(csv.reader(io.StringIO(blob.decode("utf-8-sig"))))

    left, right = rows(before), rows(after)
    if not left or not right:
        return {"empty export"}
    old, new = left.pop(0), right.pop(0)
    # Never log a data cell. Compare the common columns even if their order changed.
    fields = {named(column) + "-" for column in set(old) - set(new)}
    fields.update(named(column) + "+" for column in set(new) - set(old))
    if new[:len(old)] != old:
        fields.add("published column order")
    if len(left) != len(right):
        fields.add("row count")
    for column in set(old) & set(new):
        a, b = old.index(column), new.index(column)
        if [r[a:a+1] for r in left] != [r[b:b+1] for r in right]:
            fields.add(named(column))
    return fields or {"CSV layout"}


# Differences measured on the published installation. A new field can be appended;
# a removed or changed field needs an exact route, a name and a reason below.
CLOSED = ("compare", "restore-1", "restore-2")   # the steps that read this release beside the published answers
PROJECT = "/api/v2/projects/*"
MODEL = PROJECT + "/models/*"
RUN = PROJECT + "/inspections/*"
SERVER = "/api/v2/server"
TO_DATE = {
    # Read at the instant of this request.
    "/api/session/me": ".session.absolute_expires_at .session.expires_at .session.now",
    SERVER + "/clock": ".now",
    PROJECT + "/operation-day": ".now",
    PROJECT + "/line-response": ".end .start .incomplete[].start",
    # The time and the number of the question itself, new for every one.
    PROJECT + "/evaluation-sheet-preview": ".selection.end .countedAt .inputs.previewId",
    PROJECT + "/drift": ".generatedAt",   # the "until" time of the page
    SERVER + "/copy-reports": ".items[].checkedAt .items[].unrecordedAt",
    SERVER + "/copy-retention": ".countedAt",
    SERVER + "/upgrade-readiness": ".freeBytes",
    # Backups taken in the rehearsal, their schedule, restore and storage use.
    SERVER + "/admin-summary": (".storage.freeBytes .backup.lastSuccessAt .backup.nextRunAt "
                                ".backup.lastRestore .backup.schedule"),
    SERVER + "/backups": ".lastSuccessAt .nextRunAt .lastRestore .schedule",
    SERVER + "/disk-usage": ".freeBytes .backup.finishedAt .backup.schedule .bytes.caches .bytes.models .bytes.runs",
    PROJECT + "/disk-usage": ".freeBytes .bytes.runs .bytes.models",
    # The runtime probe runs again at startup. Counts in the old process start over on return.
    MODEL + "/acceleration": ".inspection.checkedAt .usage.reference-",
}

# A note made at update cannot certify the files measured in an earlier evaluation.
# The stored misses must still agree on the other four surfaces. Only the release
# gate clears facts. It explains the hold and invalidates the old approval.
POLICY = (".validationPolicy.passCriterion.approvalRevision .validationPolicy.passCriterion.facts "
          ".validationPolicy.passCriterion.reason .validationPolicy.releaseRevision .validationPolicy.reason")
UPDATED = {
    "/api/v2/home": ".items[].passCriterion.facts",
    "/api/v2/projects": " ".join(".items[]" + field for field in POLICY.split()),
    PROJECT: POLICY,
    PROJECT + "/review/settings": POLICY,
    PROJECT + "/operations-status": (".passCriterion.approvalRevision .passCriterion.exceptionEnabled "
                                    ".passCriterion.facts .passCriterion.reason .passCriterionRevision"),
    # Region information belongs to the recorded input. Validation scores are now replayed separately.
    MODEL + "/designation-preview": (".passCriterion.approvalRevision "
                                    ".passCriterion.facts .passCriterion.reason .passCriterion.regionEvaluation- "
                                    ".passCriterion.regionHold- .passCriterion.regionRevision-"),
    MODEL + "/routing-forecast": ".holdReason",   # what the hold is called; the ways out of it: routing_forecast.told
    # Earlier acceleration approvals do not activate a runtime. The page reports session reuse instead.
    MODEL + "/acceleration": ".applied- .usage- .lastFallback-",
    SERVER + "/inspection-folders": ".orderRevision",  # now includes folder permissions
    PROJECT + "/training/catalogue": (".models[].defaults.epochs .models[].typicalUse "
                                      ".models[].defaults.patience .models[].ranges.patience[]"),  # catalogue_says
    PROJECT + "/training/estimate": ".basis .estimatedSeconds .trainingDevice",  # next training, new default recipe
    # An additional alert for a 30-day certificate or for a receiver excluded from the backup.
    SERVER + "/admin-summary": ".alerts.projectsWithIssues",
    # Old grids are opened on demand. Check the map itself below.
    RUN + "/photos": ".items[].heatmapLabel- .items[].heatmapUrl-",
    RUN + "/rows": ".items[].heatmapLabel- .items[].heatmapUrl-",
    MODEL + "/results": (".explanationPhotos[].heatmapUrl- .operatingEvidence.passCriterion.approvalRevision "
                         ".operatingEvidence.passCriterion.facts .operatingEvidence.passCriterion.reason "
                         ".operatingEvidence.reason .validationPolicy.reason"),
    # Only derived previews use full colour JPEG. The original and lossless tiles must still match.
    **{route: "bytes" for route in (
        PROJECT + "/photos/*/preview", PROJECT + "/photos/*/region-preview.jpg", MODEL + "/evidence/photos/*/preview",
        RUN + "/photos/*/image", RUN + "/photos/*/view/0/0/0.jpg", RUN + "/photos/*/view/base.jpg")},
}


def expected(group):
    allowed = set(TO_DATE.get(group, "").split())
    if step in CLOSED:
        allowed.update(UPDATED.get(group, "").split())
    if step.startswith("restore-"):
        if group == SERVER + "/pretrained":
            allowed.add(".installDir")
        if group == PROJECT + "/decision-webhook":
            # The address and its credentials are never in a backup.
            allowed.update(".configuredBy .enabled .url".split())
    return allowed


# What an exception above allows is ONE change: another value of the same kind. A fact does not go, unless it stands here with
# its reason, and a list only grows: each row of before is there, in its order, and is compared whole (``without_new_rows``).
EMPTIED = {
    # This release measures the time of a training by more names (model, photo sizes, labels, device; ``durations.basis``): a time
    # of the published version answers for none of them, and the estimate waits for the first training of this release.
    ".basis": CLOSED, ".estimatedSeconds": CLOSED,
    # A release gate sets the figures of an evaluation aside with a hold and a reason (``held_without_proof``).
    ".passCriterion.facts": CLOSED, ".validationPolicy.passCriterion.facts": CLOSED,
    ".operatingEvidence.passCriterion.facts": CLOSED, ".items[].passCriterion.facts": CLOSED,
    ".items[].validationPolicy.passCriterion.facts": CLOSED,
    # The data folder of a restore is new: it holds no backup yet, and nothing of the schedule of the server before it.
    **dict.fromkeys((outer + name for outer in (".backup", "") for name in (
        ".files", ".lastArchive", ".lastArchiveSha256", ".lastSuccessAt", ".nextRunAt", ".lastRestore", ".schedule")), CLOSED[1:]),
    ".backup.finishedAt": CLOSED[1:],
    # The address of the receiver is in no backup, and nobody configured the restored server yet.
    ".configuredBy": CLOSED[1:], ".url": CLOSED[1:],
}
# What the product gives together goes together (durations.estimate, server_setup, decision_records): one of them alone is no
# answer that the cause in ``EMPTIED`` explains.
TOGETHER = ((".basis", ".estimatedSeconds"), (".configuredBy", ".url"),
            *(tuple(outer + name for name in (".lastArchive", ".lastArchiveSha256", ".lastSuccessAt")) for outer in ("", ".backup")))
GROWING = {   # {group: {the list: (the names of a row, the steps at which one can join; None: all)}}
    SERVER + "/pretrained": {("items",): (("recipe", "model"), CLOSED)},   # pretrained_registry.registration_files: one row for each recipe
    SERVER + "/admin-summary": {("alerts", "affectedProjects"): (("id",), CLOSED), ("backup", "history"): (("finishedAt",), None)},
    SERVER + "/backups": {("history",): (("finishedAt",), None)},   # the rehearsal takes backups of its own
}


def without_new_rows(group, left, right):
    """(the later answer without the rows that joined a list of ``GROWING``, how many these are). Where a row of before is
    missing, or stands in another order, that list stays as it is, and its length is a difference."""
    joined_rows = 0
    for place, (names, steps) in GROWING.get(group, {}).items():
        old, new = (at(answer, place) for answer in (left, right))
        if steps and step not in steps or not (isinstance(old, list) and isinstance(new, list)):
            continue

        def name(row):
            return next((row[key] for key in names if row.get(key) is not None), None) if isinstance(row, dict) else None
        known, listed = [*map(name, old)], [*map(name, new)]
        if None in listed or len({*listed}) != len(listed) or [one for one in listed if one in known] != known:
            continue
        if not all(joins(group, place, row, right) for row, one in zip(new, listed) if one not in known):
            continue   # a row that nothing of this journey explains stays in the comparison
        if len(new) > len(old):
            joined_rows += len(new) - len(old)
            right = json.loads(json.dumps(right))
            at(right, place)[:] = [row for row in at(right, place) if name(row) in known]
    return right, joined_rows


LATER_BACKUP = {"archiveSha256", "skippedFiles", "warnings", "requestedBy"}   # what this release adds to a row; the published version names none of it


def joins(group, place, row, answer):
    """Is a new row what its cause makes it, field by field?"""
    setup = product("server_setup")
    if group == SERVER + "/pretrained":
        # The registration alone: nobody brought a file on this journey (pretrained_registry.status of a folder without files).
        with tempfile.TemporaryDirectory() as folder:
            due = {one["recipe"]: one for one in setup.registry.status(cache=Path(folder))["items"]}.get(row.get("recipe"))
        return due is not None and same({key: value for key, value in due.items() if key != "required"}, row)
    if place[-1] == "affectedProjects":
        if (saved := published("/projects")) is None:   # a journey always saves it; without it nothing but the two names can be asked for
            return row.keys() == {"id", "name"} and all(map(text, row.values()))
        known = {one["id"]: one["name"] for one in saved["items"]}
        return row.get("id") in known and same(row, dict(id=row["id"], name=known[row["id"]]))
    # A backup of this journey: whole, by the product's own form, done after it began and not later than now.
    try:
        setup.BackupRecord.model_validate(row)
    except ValueError:
        return False
    if row.keys() != setup.BackupRecord.model_fields.keys() - (LATER_BACKUP if step in OLD_SERVER else set()) or row["result"] != "succeeded" or not (moment(row["startedAt"]) and moment(row["finishedAt"])):
        return False
    start, end = (datetime.fromisoformat(row[key]) for key in ("startedAt", "finishedAt"))
    # What the program writes of one that succeeded (team_restore.backup). The published one told no digest and skipped nothing it
    # knew of; the journey has no button for a backup, puts no file of its own into the folder and loses no photo of the line.
    return (start <= end <= clock() and type(row["durationSeconds"]) is float and abs(row["durationSeconds"] - (end - start).total_seconds()) <= 1
            and re.fullmatch(r"[\w.-]+\.tar\.gz", str(row["archive"])) is not None and all(row[key] for key in ("sizeBytes", "projects", "photos", "models"))
            and row["decisions"] is not None and row["error"] is row["photoProjectId"] is row.get("requestedBy") is None and row.get("warnings", []) == [])


def beyond(group, left, right, allowed):
    """The places of the exceptions where more changed than an exception allows."""
    for places in TOGETHER:
        if allowed.isdisjoint(places):
            continue
        pairs = [(at(left, place.split(".")[1:]), at(right, place.split(".")[1:])) for place in places]
        pairs = [(old, new) for old, new in pairs if ABSENT not in (old, new)]
        if any(old is not None and new is None for old, new in pairs) and any(new is not None for _, new in pairs):
            yield "+".join(places) + " do not go together"
    for place, old, new in moved(left, right):
        if place not in allowed or place.endswith(".length"):
            continue
        if old is None:
            if place.endswith("At") and new is not None and not moment(new):
                yield place + " is no time"   # it told none, and what it tells now has to be one
            continue
        if new is None and step not in EMPTIED.get(place, ()):
            yield place + " is gone"
        elif new is not None and kind_of(old) != kind_of(new):
            yield place + " is of another kind"
        elif isinstance(old, str) and old.strip() and isinstance(new, str) and not new.strip():
            yield place + " is empty"


def kind_of(value):
    """What a value claims to be. A text that was a time, a day or a digest is still one."""
    if isinstance(value, str):
        return "a time" if moment(value) else "a day" if re.fullmatch(r"\d{4}-\d\d-\d\d", value) else "a digest" if digits(64)(value) else str
    return float if type(value) is int else type(value)


def moved(a, b, path=""):
    """(place, the value of before, the one of now) of everything that both answers have and that differs, as ``changes`` names it."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in a.keys() & b.keys():
            yield from moved(a[key], b[key], f"{path}.{named(key)}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield path + ".length", len(a), len(b)
        for left, right in zip(a, b):
            yield from moved(left, right, path + "[]")
    elif not same(a, b):
        yield path or "content", a, b


# ---------- The sentences of the product that this file quotes are those of the release as it ships: closed. The published version
# keeps its own, which stand in its saved answers. A test asks the product for each of them, closed and opened
# (backend/tests/test_life_sentences_2026_12_30.py; docs/rebuild/customer-life-2026-12-30.md, section 11).

# What only a release says that opens automatic pass (``release_answers.said``, ``pass_stops.shown``). No step of the journey reads
# such a server: ``/capabilities`` has to name both locks as closed. So each of these is a difference, wherever it stands.
OPENED = ("이전 평가에 쓴 모델 파일을 확인할 수 없습니다. 다시 학습하십시오.",
          "운영 모델의 파일이 이 사진을 판정한 파일과 같은지 확인되지 않아 사람이 판정을 확인합니다.",
          "자동 합격이 열리지 않", "자동 합격을 사용하려면", "자동 합격 조건을 확인하십시오.",
          # Of the reports, which the journey reads as pages, tables and workbooks.
          "재지정 뒤 새 부품의 양품과 불량을 확인하고, 불량을 놓치지 않으면서 놓침 상한을 목표 이내로 낮춰야 합니다.",
          "검사 당시의 자동 합격은 이 보고서에서 재검으로 표시하고, 당시 판정은 따로 적습니다.")


def said_when_opened(words):
    return {sentence for sentence in OPENED if sentence in words}


def spoken(content):
    """The text of an answer as a person reads it, whatever carries it: a refusal, an answer with escapes, a page, a file of
    lines or a workbook. A picture has none."""
    if content.startswith((b"\x89PNG", b"\xff\xd8\xff")):
        return ""
    if content.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as bundle:
                return "\n".join(spoken(bundle.read(one)) for one in bundle.infolist())
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError):
            pass   # it is no archive: what stands in it is read as it is
    words = content.decode("utf-8", "replace")
    for _ in range(3):   # an answer can carry a text that is written down as one itself
        plain = html.unescape(re.sub(r"\\+u([0-9a-fA-F]{4})", lambda code: chr(int(code[1], 16)), words))
        if plain == words:
            break
        words = plain
    words = re.sub(r"\\[nrt]", " ", words)
    return "\n".join(" ".join(one.split()) for one in (words, re.sub(r"<[^<>]*>", "", words), re.sub(r"<[^<>]*>", " ", words)))


# What the product says where no evaluation of an earlier version can open a pass (designation.model_criterion, certification).
UNPROVEN = ("이전 평가에 쓴 모델 파일을 확인할 수 없습니다.", "자동 합격 기준에 쓸 평가 기록이 없습니다.")


# ---------- What this release adds to an answer of the published version. Nothing else may join: a field, a bucket or a column
# that is not named here is a difference, and one that is named has to hold the value that follows from the data of this journey
# (docs/rebuild/customer-life-2026-12-30.md, section 8). After a return and after a new installation of the same release
# nothing may join at all. A rule: (value, the earlier answer around it, the later one with everything it stands in, address).

def quiet(value, *_):
    # Says nothing. A zero is no silence: it says that something was counted.
    return value is None or value is False or value in ("", [], {})


def exactly(*values):
    return lambda value, *_: any(same(value, one) for one in values)


def either(*rules):
    return lambda *seen: any(rule(*seen) for rule in rules)


WHOLE = False   # Do the answers come from a server? Then no field may be missing. A case of a test writes only the fields that it is about.


def holds(**rules):
    # These keys and no other one. A server writes each of them, also the empty ones; what a proof is about stands on one page only.
    return lambda value, was, now, url: isinstance(value, dict) and value.keys() <= rules.keys() and (not WHOLE or rules.keys() - {"basis"} <= value.keys()) and all(
        rule(value.get(key), {}, (value, *now), url) for key, rule in rules.items())


def each(rule):
    return lambda value, was, now, url: isinstance(value, list) and all(rule(one, {}, now, url) for one in value)


def like(key):
    # The same as another field that was there before.
    return lambda value, was, *_: key in was and same(value, was[key])


def text(value, *_):
    # A sentence that is not quoted here. That of an opened release is none.
    return isinstance(value, str) and bool(value.strip()) and not said_when_opened(value)


def number(value, *_):
    return type(value) in (int, float) and value >= 0


def count(value, *_):
    return type(value) is int and value >= 0


def flag(value, *_):
    return type(value) is bool


def moment(value, *_):
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except (TypeError, ValueError):
        return False


def digits(length):
    return lambda value, *_: isinstance(value, str) and re.fullmatch("[0-9a-f]{%d}" % length, value) is not None


none, zero = exactly(None), exactly(0)
LINE_CLOSED = "이번 버전은 라인 연동을 제공하지 않습니다."
PASS_CLOSED = "이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다."
# exception_policy: no manager exception for any task.
NO_EXCEPTION = ("자동 합격 예외는 어떤 유형에서도 허용하지 않습니다. 불량을 놓칠 위험이 목표 이내라고 확인되지 않은 "
                "합격 후보는 담당자가 예외로 합격시킬 수 없고, 모두 사람이 확인합니다.",
                "불량을 놓칠 위험이 목표 이내라고 확인되지 않은 합격 후보는 담당자 예외로 합격시킬 수 없습니다. "
                "합격 후보는 모두 사람이 확인합니다.")


def within(prefix, rules):
    return {prefix + place: rule for place, rule in rules.items()}


# designation.certification: no stored evaluation of the published version opens a pass.
CRITERION = {".certification": either(none, holds(met=exactly(False), cohort=none, reason=exactly("no_evaluation"),
                                                  notice=exactly(*UNPROVEN), basis=none)),
             ".exceptionAvailable": exactly(False), ".exceptionNotice": exactly(*NO_EXCEPTION)}


def exception_told(value, was, now, url):
    """Where a page names no exception at all, it says neither that there is one nor why there is none."""
    return value in NO_EXCEPTION if now[0].get("exceptionAvailable") is False else value is None


def held_without_proof(left, right):
    """Only a release gate can set its old figures aside, with a hold and a reason."""
    if isinstance(left, list) and isinstance(right, list):
        return all(held_without_proof(a, b) for a, b in zip(left, right))
    if not (isinstance(left, dict) and isinstance(right, dict)):
        return True
    old, new = left.get("passCriterion") or {}, right.get("passCriterion") or {}
    if old.get("facts") and new.get("facts") is None:
        certified = new.get("certification") or {}
        if new.get("rule") != "held" or certified.get("met") is not False or certified.get("notice") not in UNPROVEN:
            return False
    return all(held_without_proof(left[key], right[key]) for key in ("items", "validationPolicy", "operatingEvidence")
               if key in left and key in right)


def person_ends(review, drawn, rejected, total, percent, before=None):
    """Both ends of the share that a person gets, as review_counts.routed_counts gives them for ``drawn`` of the rejects.
    None: so many cannot have been drawn at this share. ``before``: the ends without any sample, where they were told."""
    if type(drawn) not in (int, float) or drawn != int(drawn) or not 0 <= drawn <= rejected:
        return None   # drawn photo by photo: a whole number of the rejects
    if type(percent) not in (int, float) or not total:
        return None
    if percent in (0, 100) and drawn != rejected * percent / 100:
        return None   # none at 0 %, every one at 100 %
    if rejected and percent < 100:
        return interval95(review + int(drawn), total)
    # None to draw from, or every one drawn: calibration.person_interval95, the range without a sample at the project's share.
    rate = percent / 100
    return tuple(rate + (1 - rate) * end for end in before or interval95(review, total))


def sampled_rejects(left, right):
    """The forecast without what the sample of the rejects moved. The published release sent no reject of a held model
    without a pass line to a person. Since 2026-12-29 a share of them goes (reject_samples), so the photos for a person and
    their range move, by that share alone. Any other difference stays in the answer."""
    a, b, x, y = (answer.get(key) or {} for key in ("evaluation", "daily") for answer in (left, right))
    counts = ("photos", "passed", "rejected", "review", "good", "goodRejected")
    moved = ("rejectSample", "toPerson", "personShare", "personShareLow", "personShareHigh")
    loads = ("toPerson", "toPersonLow", "toPersonHigh")
    if (not (a and b and x and y and left["held"] and right["held"]) or a["rejectSample"] or not a["photos"]
            or left["auditPercent"] != right["auditPercent"] or any(not same(a[key], b[key]) for key in counts)
            or any(not number(answer[key]) for answer, keys in ((b, ("rejectSample", "toPerson")), (y, loads)) for key in keys)
            or not same(x["photos"], y["photos"]) or None in (a["personShareLow"], b["personShareLow"])):
        return right
    total, drawn, low, high = a["photos"], b["rejectSample"], b["personShareLow"], b["personShareHigh"]
    ends = person_ends(a["review"], drawn, a["rejected"], total, right["auditPercent"], (a["personShareLow"], a["personShareHigh"]))
    if not (ends and all(map(close, (low, high), ends)) and close(b["personShare"], (a["review"] + drawn) / total)
            # The load of a day is rounded from the counts, never from the share that the answer names.
            and [b["toPerson"], *(y[key] for key in loads)] ==
            [a["review"] + drawn, *(round(y["photos"] * share) for share in ((a["review"] + drawn) / total, *ends))]):
        return right
    return dict(right, evaluation=dict(b, **{key: a[key] for key in moved}), daily=dict(y, **{key: x[key] for key in loads}))


# Where a restore may say something else than the update of the same backup said. Everything else has to be equal,
# also where it would agree with the published answer again (customer-life-2026-12-30.md).
AGAIN = {
    # The restored data folder is new: its backups, the folder permissions it was given and the first start of its own.
    # The write restriction is held against the service that runs (``restriction_told``).
    SERVER + "/admin-summary": ".backup.files .backup.files.damaged.length .backup.files.upgradesToRemove.length "
                               ".backup.files.withoutRecord.length .backup.lastArchive .backup.lastArchiveSha256 .writeRestriction",
    SERVER + "/backups": ".files .files.damaged.length .files.upgradesToRemove.length .files.withoutRecord.length .lastArchive .lastArchiveSha256",
    SERVER + "/pretrained": ".installDir",
    SERVER + "/inspection-folders": ".orderRevision",
    PROJECT + "/operations-status": ".legacyHistoryHeld.at .passCopyIssues.items[].at .passesChanged[].at",
    MODEL + "/results": ".evaluationFiles.notedAt",
    MODEL + "/designation-preview": ".candidateEvaluationFiles.notedAt",
    # Measured again after every start.
    MODEL + "/acceleration": ".sessionReuse .sessionReuse.refused.length",
}


# What a route gives. An answer is read strictly by this before it is compared, on either side: two readings of one body, or
# a body of another kind that both sides give, would agree with each other and say nothing.
PICTURE = re.compile(r"/photos/[^/]+/(thumbnail|original|preview|image|mask|full\.jpg|region-preview\.jpg|view/base\.jpg"
                     r"|view/\d+/\d+/\d+\.jpg|pixels/\d+/\d+\.png)$")


def due(url):
    path = url.partition("?")[0]
    if url.endswith("format=jsonl"):
        return "lines of JSON"
    if url.endswith("format=csv") or path.endswith((".csv", "/csv")) or re.search("/snapshots/[^/]+/export$", path):
        return "CSV"
    if path.endswith("/html"):
        return "HTML"
    if path.endswith(("/package", "/xlsx")) or "/label-exports/" in path:
        return "zip"
    if PICTURE.search(path):
        return "picture"
    return "explanation" if re.search("/explanations/photos/[^/]+$", path) else "JSON"


class Twice(ValueError):
    """One name stands twice in one place. Every reader takes one of the two, and which one depends on the program."""


def once(pairs):
    answer = dict(pairs)
    if len(answer) != len(pairs):
        raise Twice("names a key twice " + ",".join(sorted(key for key, n in Counter(key for key, _ in pairs).items() if n > 1)))
    return answer


def no_number(name):
    raise ValueError(name)


def parsed(text):
    return json.loads(text, object_pairs_hook=once, parse_constant=no_number)


def picture(blob):
    from PIL import Image   # the receiver runs with the machine's own python3, which has none
    with Image.open(io.BytesIO(blob)) as image:
        image.load()
        return image.convert("RGB")


def unread(url, blob):
    """Why the body of a successful answer is not what its route gives. None: it is."""
    kind = due(url)
    try:
        if kind == "explanation":   # a picture until this release, a description of one since
            kind = "JSON" if blob.lstrip()[:1] == b"{" else "picture"
        if kind == "JSON":
            answer = parsed(blob)
            if isinstance(answer, dict) and isinstance(answer.get("code"), str) and answer.keys() <= {"code", "message", "detail"}:
                return "tells an error with status 200"
        elif kind == "lines of JSON":
            if not all(isinstance(parsed(line), dict) for line in blob.decode("utf-8-sig").splitlines()):
                raise ValueError
        elif kind == "CSV":
            if blob.decode("utf-8-sig").lstrip()[:1] in ("<", "{"):
                raise ValueError
            if url.endswith((".csv", "format=csv")) and (names := twice(blob)):
                return "names a column twice " + ",".join(sorted(names))
        elif kind == "HTML":
            if b"<html" not in blob[:2000].lower():
                raise ValueError
        elif kind == "zip":
            with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                if archive.testzip() or len({*archive.namelist()}) != len(archive.namelist()):
                    raise ValueError
        else:
            picture(blob)
    except Twice as error:
        return str(error)
    except (ValueError, OSError, SyntaxError, csv.Error, zipfile.BadZipFile):
        return f"is no {kind}"
    return None


def same_picture(before, after):
    """Do two files show the same photo? They keep the colour in different ways, so there are two measures. Each colour of a
    block of 8 x 8 points may differ by CLOSE of 255. The brightness is kept in the same way on both sides, at every point and
    at the same quality, so no single point may differ by more than SPECK: a small dark or bright mark that is gone hardly moves
    its block. What this does not see, and what it costs: customer-life-2026-12-30.md, 9.3."""
    from PIL import Image, ImageChops
    a, b = picture(before), picture(after)
    if a.size != b.size:
        return False
    blocks = [max(1, side // 8) for side in a.size]
    off = ImageChops.difference(*(image.resize(blocks, Image.Resampling.BOX) for image in (a, b)))
    bright = ImageChops.difference(a.convert("L"), b.convert("L"))
    return max(high for _, high in off.getextrema()) <= CLOSE and bright.getextrema()[1] <= SPECK


CLOSE = 12
SPECK = 24   # the photos of this journey differ by at most 8 between the two ways, at each quality that the previews have


def listed(url, blob):
    """The lines of a file as an answer with items."""
    text = blob.decode("utf-8-sig")
    if url.endswith("jsonl"):
        return dict(items=[json.loads(line) for line in text.splitlines()])
    return dict(items=list(csv.DictReader(io.StringIO(text, newline=""))))


def twice(blob):
    """The columns that a CSV file names more than once. Whoever reads it by name gets one of the two, and which one depends
    on the program: a file with two verdicts for one photo says both."""
    header = next(csv.reader(io.StringIO(blob.decode("utf-8-sig"), newline="")), [])
    return {name for name, number in Counter(header).items() if number > 1}


def written(url, blob, answer):
    """These lines in the layout of the file ``blob``."""
    out = io.StringIO(newline="")
    if url.endswith("jsonl"):
        out.writelines(json.dumps(item) + "\n" for item in answer["items"])
    else:
        columns = next(csv.reader(io.StringIO(blob.decode("utf-8-sig"), newline="")))
        lines = csv.DictWriter(out, columns)
        lines.writeheader()
        lines.writerows(answer["items"])
    return out.getvalue().encode()


def differences(url, before, after):
    """The places where two answers of one route differ."""
    if before == after:
        return set()
    if before.startswith(b"PK") and after.startswith(b"PK"):
        return set() if entries(before) == entries(after) else {"contents"}
    if url.endswith((".csv", "format=csv")):
        return csv_fields(before, after)
    try:
        return set(changes(json.loads(before), json.loads(after)))
    except (ValueError, UnicodeError):
        return {"bytes"}


def entries(blob):
    """zip timestamps change on every download. Compare all member names and contents."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return sorted((f.filename, hashlib.sha256(z.read(f)).digest()) for f in z.infolist())


DAILY = (PROJECT + "/drift", PROJECT + "/operation-trends")


def clock():
    return datetime.now(timezone.utc)


def today():
    """The day of an answer that was just given, by the zone the service was registered with (customer_life.sh, ``register``)."""
    zone = ZoneInfo(os.environ.get("MV_TIMEZONE") or "UTC")
    return {(clock() - timedelta(minutes=ago)).astimezone(zone).date() for ago in (0, 10)}


def of_today(answer):
    """The day reports count in the zone of the service and end today, whether a day has passed since the last look or not."""
    return (answer.get("timeZone") in (None, os.environ.get("MV_TIMEZONE") or "UTC")
            and date.fromisoformat(answer["days"][-1]["day"]) in today())


def photos_of(day):
    """What the ledger holds of a day: any number that is not zero, of whichever model or of none (drift.DriftDay.unreadableRecords),
    and any verdict or alert. Such a day never becomes another one."""
    return any(value and not isinstance(value, (bool, str)) for key, value in day.items() if key not in ("inputs", "thresholds"))


def over_midnight(group, left, right):
    """The earlier answer, as it reads on a later day. The day reports show the last 7 and 30 days up to today, so after
    midnight their first days leave and new ones without a photo follow. That is all that a change of the day does: every
    photo stays under its day with its numbers. The later answer has to end today (``of_today``), and no photo may have been
    on a day that leaves. Otherwise the answer stays as it was, and differs."""
    if group not in DAILY or not (left.get("days") and right.get("days")):
        return left
    first, last = (date.fromisoformat(answer["days"][-1]["day"]) for answer in (left, right))
    moved = (last - first).days
    gone = left["days"][:moved]
    if not 0 < moved < len(left["days"]) or any(map(photos_of, gone)) or not of_today(right):
        return left
    out = dict(left, days=left["days"][moved:] + [dict(gone[0], day=str(first + timedelta(days=n + 1))) for n in range(moved)])
    return out | {key: str(date.fromisoformat(left[key]) + timedelta(days=moved)) for key in ("start", "end") if key in left}


def between(url, updated, restored):
    """The answer after the update, as it has to read once three things have happened that are in no backup:
    1. The operator took the one copy out of the pass folder that the update had reported (``set_aside_unlisted_pass``).
    2. The restored server has no address of the receiver any more. It keeps the notices and asks for the address.
    3. The data folder is new, and the list of the backups is that of the folder (team_restore.SKIP). The published answer had
       a list too, and each row of that is asked for (``GROWING``)."""
    answer, base = json.loads(updated), (root / "base").read_text(encoding="utf-8")
    project, new = base.rpartition("/")[2], json.loads(restored)
    moved, lost = (root / "operator-move").exists(), (published(base + "/decision-webhook") or {}).get("enabled")
    if url == f"/api/v2{base}/operations-status":
        issues = answer.get("passCopyIssues") or {}
        if moved and issues.get("unlisted") == len(issues["items"]) == 1:
            answer["passCopyIssues"] = None
        if lost and (new.get("receiverReentry") or {}).get("message"):
            answer["receiverReentry"] = new["receiverReentry"]
    elif url == SERVER + "/admin-summary":
        alerts, named = answer["alerts"], answer["alerts"]["projectIdsByAlert"]
        if moved and alerts["copyNotices"] == 1 and named.get("copyNotices") == [project]:
            alerts["copyNotices"] = 0
            del named["copyNotices"]
        concerned = {one["id"]: one for one in (*new["alerts"]["affectedProjects"], *alerts["affectedProjects"])}
        alerts["affectedProjects"] = [concerned[id] for id in sorted({id for ids in named.values() for id in ids}) if id in concerned]
        alerts["projectsWithIssues"] = len(alerts["affectedProjects"])
        new["alerts"]["affectedProjects"].sort(key=lambda one: one["id"])
    if url in (SERVER + "/admin-summary", SERVER + "/backups"):
        told, now = (one.get("backup") or {} if url != SERVER + "/backups" else one for one in (answer, new))
        if isinstance(told.get("history"), list) and isinstance(now.get("history"), list):
            told["history"] = now["history"]
    elif url == f"/api/v2{base}/decision-webhook":
        answer["reentryRequired"] = bool(lost)
    return json.dumps(answer).encode(), json.dumps(new).encode()


def excepted(place, allowed):
    """Another value where a value was, also inside a place that is measured again. A field that joins or goes, or a list of another
    length, is none: it stands in the table by its own name, or it is a difference."""
    return place in allowed or not place.endswith(("+", "-", ".length")) and any(place.startswith((one + ".", one + "[")) for one in allowed)


# When figures were read that are not of this moment (``shared_cards.Page.figures``). A project whose files are busy at the
# moment of a question has it, and at the next question it has none: whether it is there says nothing of the data. Its own
# rule in ``ADDED`` reads what it holds, in the answer after the update and in the one after a restore.
READ_AT = {"/api/v2/home": "items", "/api/v2/projects": "items", PROJECT + "/review": None}


def without_read_at(group, body):
    """The answer without these times, for the comparison of two answers of this release."""
    group = group.partition("?")[0]
    if group not in READ_AT:
        return body
    try:
        answer = json.loads(body)
        for row in answer.get(READ_AT[group], []) if READ_AT[group] else [answer]:
            row.pop("readAt", None)
    except (ValueError, UnicodeError, AttributeError, TypeError):   # no answer of this route: it is compared as it is
        return body
    return json.dumps(answer).encode()


def unlike_the_update(group, url, updated, restored):
    updated, restored = without_read_at(group, updated), without_read_at(group, restored)
    if group in (PROJECT + "/operations-status", PROJECT + "/decision-webhook", SERVER + "/admin-summary", SERVER + "/backups"):
        updated, restored = between(url, updated, restored)
    if group in DAILY:
        updated = json.dumps(over_midnight(group, json.loads(updated), json.loads(restored))).encode()
    allowed = {*TO_DATE.get(group, "").split(), *AGAIN.get(group, "").split()}
    if group == PROJECT + "/decision-webhook":
        allowed |= expected(group)   # its address is in no backup
    found = {place for place in differences(url, updated, restored) if not excepted(place, allowed)}
    try:
        return found | {*beyond(group, json.loads(updated), json.loads(restored), allowed)}
    except (ValueError, UnicodeError):   # no answer of fields
        return found


def as_restored(target, urls):
    """The answers before the removal are saved, and the ones after the reinstall are held against them, so they need a comparison of
    their own. Since the second restore the receiver was registered again (``registered``) and a backup was made. Nothing else happened,
    and every address that was asked for then has the same answer."""
    if not (root / "restore-2").exists():
        return
    for i, url in enumerate(json.loads((root / "before/urls").read_text(encoding="utf-8"))):
        group, file = grouped(url), root / "restore-2" / str(i)
        if not file.exists() or url not in urls:
            yield f"{group} is asked for no more before the removal"
            continue
        here = target / str(urls.index(url))
        old, new = (one.with_suffix(".status").read_text(encoding="utf-8") for one in (file, here))
        if old != new:
            yield f"{group} HTTP {new} is not the answer after the restore"
            continue
        old, new = file.read_bytes(), here.read_bytes()
        allowed = {*TO_DATE.get(group, "").split(), *AGAIN.get(group, "").split()}
        if group in (*NOTICES, *GROWING):
            old, new = registered(url, still(group, json.loads(old))), without_new_rows(group, json.loads(old), still(group, json.loads(new)))[0]
            old, new = json.dumps(old).encode(), json.dumps(new).encode()
        if group in DAILY:
            old = json.dumps(over_midnight(group, json.loads(old), json.loads(new))).encode()
        if other := {place for place in differences(url, old, new) if not excepted(place, allowed)}:
            yield f"{group} differs from the answer after the restore {','.join(sorted(other))}"


def registered(url, answer):
    """The answer of the restored server, as it has to read once the receiver is registered again: the address and who gave it as in the
    published answer, and nobody is asked for it any more."""
    if url == f"/api/v2/projects/{journeyed()}/decision-webhook":
        known = published(url.removeprefix("/api/v2")) or {}
        return answer | {key: known.get(key) for key in ("configuredBy", "enabled", "url")} | dict(reentryRequired=False)
    if url == f"/api/v2/projects/{journeyed()}/operations-status":
        return answer | dict(receiverReentry=None)
    return answer


# Notices and the write restriction. Both are no words of a release that could be compared with an earlier answer:
#
# A notice that the receiver did not take is tried again, so attempts, the queue and the alerts that are retried move with the
# clock, and what happened after a backup is in no restore of it. They are held against the queue in the backup, by the
# delivery numbers and their order (``notices_follow``), and the answers against the queue they were read from
# (``notices_told``). What both prove leaves the comparison with the earlier answers (``still``).
#   May differ: on a server that knows the address, attempts made after the backup, the queue they emptied and notices written
#   since. On a restored server, whose address is in no backup, only an alert written since: it cannot send anything.
#   Must not: an attempt of the backup is missing or stands elsewhere, a delivered number is tried again, a waiting notice is
#   neither waiting nor told, an attempt is skipped or counted twice.
#
# The write restriction is what ``deploy/install-service`` measured when it registered the service. An update keeps the
# registered service, and the published one holds no such line, so the updated server says that it does not know. After a
# restore the service is registered again and says what was measured. The answer has to be the line of the service that runs,
# and that the way the running service really sees the disk (``restriction_told``).
SHOWN = 20   # decision_records keeps and shows the last attempts only
SUPERSEDED = "superseded"   # a notice that says something else now goes out under a new number, with the attempts of the old one
PASSES_CHANGED = "passes_changed"   # one notice for all the passes that an update took back (notice_follow)


def queue_of(file):
    """The queue of one project, or None where nothing was ever queued. A backup holds the queue without the receiver: the
    published version leaves the whole row out, so a missing receiver says nothing."""
    with contextlib.closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)) as db:
        db.execute("begin")
        if not db.execute("select 1 from sqlite_master where name='hook'").fetchone():
            return None
        waiting, bodies, texts, summaries, covered = [], [], [], [], []
        if any(row[1] == "body" for row in db.execute("pragma table_info(failed_alerts)")):   # it can wait again under its number
            texts = [[number, json.loads(body)] for number, body in db.execute("select id,body from failed_alerts order by id")]
            bodies = [[number, digest(notice)] for number, notice in texts]
        for number, body, attempts in db.execute("select id,body,attempts from outbox order by id"):
            notice = json.loads(body)
            waiting.append([number, notice.get("type", "decision"), attempts, notice.get("decisionId")])
            bodies.append([number, digest(notice)])
            texts.append([number, notice])
            if notice.get("type") == PASSES_CHANGED:
                summaries.append(notice)
        if db.execute("select 1 from sqlite_master where name='notice_change_items'").fetchone():
            covered = [list(row) for row in db.execute("""select i.change,i.id,i.verdict from notice_change_items i join notice_told t using(id)
                                                          where t.counted=i.change and i.verdict is not null order by 1,2""")]
        opened = None
        if db.execute("select 1 from sqlite_master where name='notice_changes'").fetchone():
            opened, = db.execute("select min(at) from notice_changes where kind=?", (product("notice_follow").UPGRADE,)).fetchone()
        numbered = db.execute("select seq from sqlite_sequence where name='outbox'").fetchone()
        return numbered and dict(
            address=db.execute("select 1 from hook where url is not null").fetchone() is not None, waiting=waiting, last=numbered[0],
            bodies=bodies, texts=texts, summaries=[{key: notice.get(key) for key in ("change", "ended", "standing")} for notice in summaries],
            covered=covered,   # the decisions that such a notice counts, instead of a notice for each
            opened=opened,   # when this release opened the ledger first (notice_follow): what leaves after it was sent by it
            failed=[list(row) for row in db.execute("select id,type from failed_alerts order by id")],
            retried=[number for number, in db.execute("select id from alert_first_failure order by id")],
            attempts=[list(row) for row in db.execute(
                f"select outbox_id,at,attempt,http_status,error,kind from delivery_attempts order by id desc limit {SHOWN}")])


LEDGER = "line-decisions.sqlite"
# A project in which nothing was ever queued.
QUIET = dict(address=False, last=0, waiting=[], failed=[], retried=[], attempts=[], bodies=[], texts=[], covered=[], summaries=[])


def notices_in(source):
    """The queue of the project of the journey, in a data folder or in a backup, and under ``others`` that of every other
    project by its number, with which its folder ends (routes.create_project). ``at`` of each: what arrived later than this was
    sent after that queue was as it is here. A ledger of a running server is read at its own moment, and a receipt from before
    that moment says nothing of a notice that still waited in it. A backup of the journey is finished while the service is
    stopped (deploy/backup), so its time holds for every queue in it."""
    found = {}
    if Path(source).is_dir():
        for file in Path(source).glob(f"projects/*/v2/{LEDGER}"):
            queue = queue_of(file)
            found[file.parts[-3].rpartition("-")[2]] = queue and dict(queue, at=time.time())
    else:
        finished = Path(source).stat().st_mtime
        with tarfile.open(source) as archive, tempfile.TemporaryDirectory(dir=root) as folder:
            for item in archive:
                place = re.fullmatch(rf"(?:.*/)?projects/([^/]+)/v2/{re.escape(LEDGER)}", item.name)
                if item.isfile() and place:
                    file = Path(folder) / LEDGER
                    file.write_bytes(archive.extractfile(item).read())
                    queue = queue_of(file)
                    found[place[1].rpartition("-")[2]] = queue and dict(queue, at=finished)
    own = found.pop(journeyed(), None)
    return own and dict(own, others={number: queue for number, queue in sorted(found.items()) if queue})


def journeyed():
    """The number of the project of the journey."""
    return (root / "base").read_text(encoding="utf-8").rpartition("/")[2]


def each_queue(backup, now):
    """(project, its queue then, its queue now), matched by number: also of a project that has one on one side only."""
    yield journeyed(), backup, now
    then, since = backup.get("others", {}), now.get("others", {})
    for number in sorted({*then, *since}):
        yield number, then.get(number, QUIET), since.get(number, QUIET)


def arrived_after(queue, received, whole=None):
    """The receipts that can prove a delivery of what this queue held: they arrived after it was read. One whose time is not
    known proves nothing. ``whole``: the reading that a project without a queue of its own belongs to."""
    read = queue.get("at", (whole or {}).get("at", math.inf))
    return [event for event in received if type(event.get("arrivedAt")) is float and event["arrivedAt"] > read]


def notices_of(project, received):
    """A delivery number counts in its own project. An event without a project is one of the journey's."""
    return [event for event in received if event.get("project", journeyed()) == project]


def digest(notice):
    return hashlib.sha256(json.dumps(notice, sort_keys=True).encode()).hexdigest()


PASSES = ("합격", "OK")


# Rule 1 for a notice. The product names the fields that leave (``notice_body.decision`` and ``alert``, also below a field), and
# every one of them is compared. An exception names a field and the ONE change that is allowed on it; it stands in ``ON_THE_WAY``
# and nowhere else. A known fact never goes, and no field joins, also not inside another one (``named``).
def named_body(notice):
    """The notice with the fields that leave the server, as this release names them."""
    body = product("notice_body")
    return body.alert(notice) if notice.get("type") else body.decision(notice)


def as_it_leaves(notice):
    """An alert of the queue as this release sends it (decision_records._deliver_one, which writes these parts itself)."""
    records, kind = product("decision_records"), notice.get("type")
    notice = json.loads(json.dumps(notice))
    if kind == "frozen_camera":
        notice.update(message=records.FROZEN_CAMERA, inputType="watch", consecutive=3)
    elif kind in records.OPERATIONAL_ALERTS and kind != "input_stopped":
        notice["message"] = product("operations_status").STORAGE_MESSAGES[kind]
    elif kind in product("notice_body").FIELD_NOTICES:
        notice = product("field_evidence").notice_now(notice)
    return named_body(notice)


def revised(now, was, *_):
    return type(now) is int and now > (was if type(was) is int else 0)


def carries_the_mark(model):
    """Could the learning of this model not be checked (finished_model.require_learned)? Asked of the data folder itself, and not of
    an answer of the server. Only the photos of such a model may wait for ``pass_stops.LEARNING_UNCHECKED``."""
    mark = product("pass_stops").finished_model.CHECK_FAILED
    return bool(model) and any(Path(os.environ["MV_DATA"]).glob(f"projects/*/models/{model}/{mark}"))


def rightly_unchecked(code, model):
    """A reason is the one of an unchecked model only where the model is one. Every other reason has its own rule."""
    return code != product("pass_stops").LEARNING_UNCHECKED or carries_the_mark(model() if callable(model) else model)


def same_reasons(now, was, kept, sent):
    """The same reasons in the same order, each with the fields it had. Only the sentence can be another one."""
    before = [dict(code=code) for code in sent.get("reasons") or ()] if was is ABSENT else was
    return len(now) == len(before) and all(text(one.get("message")) and same(dict(old, message=one["message"]), one)
                                           for old, one in zip(before, now))


def held_reasons(now, was, kept, sent):
    """Why a pass is held, by codes that the product has a sentence for. None of them is why it had passed."""
    reasons = product("decision_reasons")
    return (isinstance(now, list) and bool(now) and all(map(text, now)) and "OK" not in now and not {*now} & {*(kept.get("reasons") or ())}
            and all(product("pass_stops").shown(one)["message"] != reasons.reason_message("") for one in now)
            and all(rightly_unchecked(one, kept.get("modelId")) for one in now))


def held_details(now, was, kept, sent):
    """The sentences of these reasons, as the product gives them for this photo."""
    stops, reasons, drawn = product("pass_stops"), product("decision_reasons"), sent.get("fieldAssignment")
    due = reasons.reason_details(sent.get("reasons"), drawn)
    return len(now) == len(due) and all(same(told, one) or same(told, stops.shown(one["code"], drawn)) for told, one in zip(now, due))


def joins_empty(now, was, *_):
    return was is ABSENT and now is None


def is_gone(now, *_):
    return now is ABSENT or now is None


def worded(now, *_):
    return text(now)


# {step: {field: (what it may be instead, why)}}. The rule: (the value that arrived, the one that waited, both notices).
ON_THE_WAY = {
    "a decision": {
        "noticeRevision": (revised, "the revision is given when the notice leaves (decision_records._claim)"),
        "reasonDetails": (same_reasons, "the sentences are those of the version that sends; the codes and their order stay"),
        "rejectSample": (joins_empty, "a field that this release adds to a record; it may join only without a value"),
        "sourceDecisionChanged": (joins_empty, "as rejectSample")},
    # Only a pass that leaves as a re-check, which is the rule of this release for one that nothing proves any more. The fields
    # of ``DUE`` are asked for also where nothing changed: what stood there was said of a pass.
    "a pass that is held": {
        "verdict": (lambda now, *_: now == "재검", "the pass is told as the re-check it is (decision_records._published)"),
        "reasons": (held_reasons, "why it is held, in place of why it had passed"),
        "reasonDetails": (held_details, "the sentences of these reasons"),
        **dict.fromkeys(("humanVerdict", "carriedDecision", "decisionSourceRun", "regionDecisions", "sourceDecisionChanged"), (
            is_gone, "no person's word stands behind it, so the earlier decision that it repeated goes with the pass"))},
    "an alert": {
        "message": (worded, "the sentence is written when the alert leaves, by the version that sends it (decision_records._deliver_one)")}}
DUE = ("reasons", "reasonDetails", "humanVerdict")


EITHER = "either"   # where only the content is asked for: ``receipts_match`` and ``against_the_record`` ask who sent it


def differing(kept, sent, *, arrived=True, by=EITHER):
    """The fields in which ``sent`` is another record than ``kept`` and that no entry of ``ON_THE_WAY`` allows.
    ``arrived``: a body of a queue also holds what never leaves the server; one that arrived may hold nothing of it.
    ``by``: the release that sent it (``sender``). Each has one form. Of an unknown one (None) nothing is excused by either."""
    sent = {key: value for key, value in sent.items() if key not in LISTENER}
    if not arrived:
        sent = named_body(sent)
    elif by in (EITHER, None) and released_on_both_sides():
        by = RELEASED
    # A field that does not leave this release. Inside another one it may stand as it waited: the published version sent the
    # body whole.
    named_ = named_body(sent)
    wrong = {key for key in sent if key not in named_ or not same(sent[key], named_[key]) and (
        by not in (EITHER, PUBLISHED) or not arrived or not same(sent[key], kept.get(key, ABSENT)))}
    sent = named_   # what is more than that is as it waited, or stands in ``wrong``
    before = named_body(kept)
    if kept.get("type"):
        # As it waited, with the sentence of the version that sends, or as this release sends it: whole in either case. What
        # waited while this release ran can only leave as this release sends it.
        now = differs(as_it_leaves(kept), sent, {} if kept["type"] != "input_stopped" else ON_THE_WAY["an alert"])
        then = differs(before, sent, ON_THE_WAY["an alert"] if "message" in before else {})
        return wrong | (now if by == RELEASED else then if by == PUBLISHED else now | then if by is None else min(now, then, key=len))
    held = before.get("verdict") in PASSES and sent.get("verdict") == "재검" and by != PUBLISHED
    table = ON_THE_WAY["a decision"] | (ON_THE_WAY["a pass that is held"] if held else {})
    if by == PUBLISHED:
        table = {key: rule for key, rule in table.items() if key != "noticeRevision"}   # it gives none
    return wrong | differs(before, sent, table, DUE if held else ())


def differs(kept, sent, table, due=()):
    return {key for key in kept.keys() | sent.keys() | {*due}
            if (key in due and key in kept or not same(kept.get(key, ABSENT), sent.get(key, ABSENT)))
            and not (key in table and holds_for(table[key][0], sent.get(key, ABSENT), kept.get(key, ABSENT), kept, sent))}


def released_on_both_sides():
    """Did this release run before the step as well as after it? Then no server of the published version sent anything between."""
    return globals().get("step") == "reinstall"


def holds_for(rule, *seen):
    try:
        return bool(rule(*seen))
    except (KeyError, TypeError, ValueError, AttributeError):   # it is not what the rule reads
        return False


def says_otherwise(queue, number, sent, *, arrived=True, by=EITHER):
    """Is ``sent`` another record than the notice ``number`` that waited in this queue (``differing``)? A number that the queue
    does not know says nothing. Where only its digest is known, nothing may differ."""
    kept = dict(queue.get("texts", ())).get(number)
    if kept is None:
        known = dict(queue.get("bodies", ())).get(number)
        return known is not None and known != digest({key: value for key, value in sent.items() if key not in LISTENER})
    return bool(differing(kept, sent, arrived=arrived, by=by))


def continued(old, new, waiting=None):
    """Is ``new`` the list of attempts ``old`` (both newest first, cut at SHOWN) with later attempts in front of it?
    ``waiting``: the queue at the time of ``old``, where it is known."""
    n = next((n for n in range(len(new) + 1) if new[n:] == old[:SHOWN - n]), None)
    if n is None:
        return False
    last = {}   # the last attempt of each number
    for number, at, attempt, status, *_ in reversed(old):
        last[number] = attempt, status
    # A number that nobody knew starts with its first attempt, or goes on for one that another text replaced (``_claim``).
    strict = n < SHOWN and (waiting is not None or len(old) < SHOWN)
    starts = {1} | {row[2] for row in old if row[4] == SUPERSEDED}
    known, moment = {number: attempts for number, _, attempts, _ in waiting or ()}, old and datetime.fromisoformat(old[0][1])
    listed = {*last} if n < SHOWN else set()   # else attempts between the two lists are cut off
    if n < SHOWN:
        listed |= known.keys()
    for number, at, attempt, status, error, *_ in reversed(new[:n]):
        time_of = datetime.fromisoformat(at)
        if moment and time_of < moment:
            return False
        before, delivered = last.get(number, (known.get(number), None))
        if delivered is not None and 200 <= delivered < 300:
            return False   # sent again although the receiver had taken it
        if before is not None and (attempt <= before or number in listed and attempt != before + 1):
            return False
        if strict and before is None and attempt not in starts:
            return False
        if error == SUPERSEDED:
            starts.add(attempt)
        last[number], moment = (attempt, status), time_of
        listed.add(number)   # from here on every attempt of the number is in the list
    return True


# Rule 2. A notice that was known before a boundary (a backup, the snapshot before a removal, a reinstall, a return) is one of
# these afterwards, in every project, or it is lost: it waits with the text it had; it arrived after the boundary under its
# number, as the kind and the record it is (``differing``); it failed for good, with its first failure on record; or a later
# notice says the same of the same decision, or counts it. What the rule does not ask for, and why:
BEYOND = {
    "return, restore-1, restore-2": "a notice that the updated server wrote is not in the earlier backup that these go back to; "
                                    "the operator accepts this loss by its list (deploy/upgrade --return --accept-loss)",
    "superseded": "a notice that says something else now, or that a later one of the same decision overtook, leaves the queue; the "
                  "attempt that says so is asked for, and the other number as well (decision_records._discard)"}


def failed_before(number, *queues):
    """Is a first failure of this notice on record: in the ledger of the first failures, or as an attempt that failed? The
    ledger forgets a notice once it was delivered, and then its failed attempt is what is left."""
    return any(number in queue["retried"] or any(row[0] == number and row[4] != SUPERSEDED and not (row[3] and 200 <= row[3] < 300)
                                                 for row in queue["attempts"]) for queue in queues)


def notices_follow(backup, now, received, proof=None):
    """What is wrong with the queue of a server that continues the one in the backup. ``received``: what arrived since;
    ``proof``: those of them that arrived after the boundary and so can show that a notice of the backup was delivered. No
    server gives a number of the backup to another notice, so its text is held against every one of them, whichever server
    sent it: also after a return, where the attempts of the update are unknown, and before a receiver is registered again."""
    wrong, waits, before = set(), {row[0]: row for row in now["waiting"]}, {row[0]: row for row in backup["waiting"]}
    proof = received if proof is None else proof
    failed = {number: kind for number, kind in now["failed"]}
    texts, kept = dict(now.get("bodies", ())), dict(backup.get("bodies", ()))
    then, bodies = before.keys() | {number for number, _ in backup["failed"]}, dict(now.get("texts", ()))
    if any(texts.get(number) != kept.get(number) for number in waits.keys() & then) or any(   # one that fails is kept as it was sent
            number in bodies and says_otherwise(backup, number, bodies[number], arrived=False) for number in failed.keys() & then):
        wrong.add("a waiting notice says something else")   # the queue never writes the text of a notice again
    if any(says_otherwise(backup, event_number(event), event, by=sender(event, now) if acts("serving") else EITHER) for event in received):
        wrong.add("a notice arrived that says something else than the one that waited")
    if not now["address"]:   # nothing can be sent: everything is as the backup held it, and an alert may join
        if now["attempts"] != backup["attempts"]:
            wrong.add("the attempts are not those of the backup")
        if any(waits.get(number) != row for number, row in before.items()) or any(row not in now["failed"] for row in backup["failed"]):
            wrong.add("a notice of the backup does not wait")
        if any(row[1] in ("decision", "test") or row[2] for number, row in waits.items() if number not in before):
            wrong.add("a notice joined that is no alert")
        return wrong
    if not continued(backup["attempts"], now["attempts"], backup["waiting"]):
        wrong.add("the attempts do not continue those of the backup")
    taken = {row[0] for row in backup["attempts"] if row[3] and 200 <= row[3] < 300}
    if taken & {*waits, *failed}:
        wrong.add("a delivered notice waits again")
    held = {row[0] for name in ("waiting", "failed", "attempts") for row in backup[name]}
    if any(number <= backup["last"] and number not in held for number in {*waits, *failed, *(row[0] for row in now["attempts"])}):
        wrong.add("a notice that had left the queue is there again")
    if uncounted(backup, now):
        wrong.add("a waiting notice counts an attempt that is not listed")
    if any(number not in now["retried"] for number in failed.keys() - {row[0] for row in backup["failed"]}):
        wrong.add("a notice failed without a first failure")
    told = {(event_number(event), event.get("type", "decision"), event.get("decisionId")) for event in proof
            if not says_otherwise(backup, event_number(event), event)}
    # A decision can go out under a later number, or be counted by the one notice of an update that says how many it covers.
    # The later one is a decision itself, of the same record, and says what the earlier one said (``says_otherwise``).
    # The number that it replaced has an attempt that says so (``_discard``): a later number alone replaces nothing.
    replaced = {row[0] for row in now["attempts"] if row[4] == SUPERSEDED and row not in backup["attempts"]}
    cut = len(now["attempts"]) >= SHOWN and not any(row in backup["attempts"] for row in now["attempts"])
    later = [(number, row[3], bodies.get(number), False) for number, row in waits.items() if row[1] == "decision"]
    later += [(event_number(event), event.get("decisionId"), event, True) for event in proof if event.get("type", "decision") == "decision"]
    known = dict(backup.get("texts", ()))
    # A notice of an update that counts records: its number, and the records. It speaks of what was queued before it alone.
    counts = [(number, notice) for number, notice in (*bodies.items(), *((event_number(event), event) for event in proof))
              if notice.get("type") == PASSES_CHANGED]
    summed = [(number, row[1]) for row in now.get("covered", ()) if (counted := counted_by(now["covered"], row[0]))
              for number, notice in counts if notice.get("change") == row[0] and [notice.get("ended"), notice.get("standing")] == counted]
    # Such a notice counts passes. It takes the place of no notice that said something else.
    other = {body.get("decisionId") for body in known.values() if not body.get("type") and body.get("verdict") not in PASSES}
    for number, kind, attempts, decision in backup["waiting"]:
        if number in waits:
            if waits[number][2] < attempts or (waits[number][1], waits[number][3]) != (kind, decision):
                wrong.add("a waiting notice changed")
        elif not (failed.get(number) == kind or (number, kind, decision) in told or kind == "decision" and (
                decision not in other and any(later_one > number and one == decision for later_one, one in summed) or (number in replaced or cut) and any(other == decision and new > number and not (
                    number in known and body is not None and says_otherwise(backup, number, body, arrived=came)) for new, other, body, came in later))):
            wrong.add("a waiting notice is lost")
    for number, kind in backup["failed"]:
        if failed.get(number) != kind and (number not in waits or waits[number][1] != kind) and not any(
                one == number and of == kind for one, of, _ in told):
            wrong.add("a failed notice is lost")
    return wrong


def counted_by(covered, change):
    """The records of a change that ended being a pass, and those that are one now (notice_follow._finish). Where the
    verdict is not named it is the one that this release gives. None: a record of it is in neither number, or in it twice."""
    rows = [row for row in covered if row[0] == change]
    told = Counter((row[2:] or ["재검"])[0] for row in rows)
    counts = [told["재검"], told["합격"]]
    return counts if sum(counts) == len(rows) == len({row[1] for row in rows}) else None


def event_number(event):
    return int(event["delivery"])


def uncounted(backup, now):
    """Does a waiting notice count another number of attempts than the list shows?"""
    tried, listed = now["attempts"], {}
    for number, _, attempt, _, error, _ in reversed(tried):
        if error != SUPERSEDED:
            listed[number] = attempt
    before = {row[0]: row[2] for row in backup["waiting"]}
    whole = len(tried) < SHOWN or any(row in backup["attempts"] for row in tried)   # every attempt since the backup is listed
    copied = {0} | {row[2] - 1 for row in (*tried, *backup["attempts"]) if row[4] == SUPERSEDED}
    return any(attempts != listed[number] if number in listed else whole and attempts not in (
        {before[number]} if number in before else copied) for number, _, attempts, _ in now["waiting"])


ANOTHER = "one arrived with another fact than the published record of the photo"
MOVING = ("verdict", "humanVerdict", "reasons", "reasonDetails", "overrideHistory")   # what a decision of a person changes in a record


def against_the_record(project, received, now=None):
    """What is wrong with the decisions that arrived, whatever their number is and whichever server sent them. Rule 1: each came
    while a decision stood that justifies it (``out_of_time``). Rule 3: beside the published list stands the one of everything
    inspected since (``reconcile``), and a notice that belongs to neither is refused. The record is the one that stood when the
    notice was written (``as_it_stood``), and each field that both name is the same, but for what a list shows in another way
    (``as_listed``). What is found is told once, at the stage at which it is seen first (``told_once``)."""
    if not (root / "before/urls").exists():
        return set()
    listed = (published(f"/projects/{project}/decisions") or {}).get("items", [])
    records, wrong = {row["decisionId"]: row for row in listed if row.get("decisionId")}, set()
    kept = {data: {row["decisionId"]: row for row in rows} for data, rows in lists()}
    for event in received:
        identifier = event.get("decisionId")
        if identifier is None or event.get("type", "decision") != "decision":
            continue
        record, by, passes = records.get(identifier), sender(event, now), event.get("verdict") in PASSES
        since = kept.get(data_of(event), {})   # a list belongs to the server that had the inspection
        line = decided(identifier, record or since.get(identifier))
        stood, fields = as_it_stood(record, event, since.get(identifier)), set()
        said = out_of_time(event, line, record, by)
        if said is None and record is None and identifier not in since:
            if not passes and not (kept and acts("serving")):
                continue   # before the list of the new inspection is there: ``reconcile`` asks again
            said = "one arrived for a photo that no list of the journey has"
        elif stood is None:   # a history that no record of it has
            fields, stood = {"overrideHistory"}, record or since.get(identifier)
        if said is None and passes and stood["verdict"] not in PASSES:
            said = "one arrived as a pass for a photo that the published record does not pass"
        if said is None:
            both = stood.keys() & event.keys()
            fields |= differing({key: as_listed(key, stood, event) for key in both}, {key: event[key] for key in both}, by=by)
            fields |= told_of(stood).keys() - event.keys()   # a body is whole
            said = ANOTHER if fields else None
        if said:
            whole = record or since.get(identifier) or {}
            before = stood or whole
            told_once(wrong, event, f"{said}: first at {first_seen(event)}, photo {before.get('rowId', event.get('rowId'))}, {','.join(sorted(fields) or ['verdict'])}; "
                                    f"verdict {before.get('verdict')} -> {event.get('verdict')}, revision {len(whole.get('overrideHistory') or ())} -> "
                                    f"{len(event.get('overrideHistory') or ())}")
    return wrong


def decided(identifier, record, data=None):
    """What persons decided of a photo, and when: [(the decision, the mark before it, the mark after it)]. The journey knows its own
    acts. Of what it did not mark the saved record says the time. The reject of the same picture ends the pass of the first one.
    ``data``: only the acts that these data have (``stands``), and nothing from the record."""
    made = [(facts, start, end) for facts, start, end in acts("decide") if data is None or stands(start, data)]
    own = [(facts["verdict"], start, end or start) for facts, start, end in made if facts["decision"] == identifier]
    line = own or [(one.get("decision"), at_, at_) for one in (record or {}).get("overrideHistory") or () if data is None
                   if (at_ := dict(at=datetime.fromisoformat(one["at"]).timestamp()) if one.get("at") else None)]
    if (root / "rejected").exists():
        run, photo, name = json.loads((root / "rejected").read_text(encoding="utf-8"))
        ends = [end or start for facts, start, end in made if facts["decision"] == f"{run.rpartition('/')[2]}-{photo}"]
        if data is not None and not ends:
            return line
        ends = ends or [withdrawal()]
        if not own and identifier == f"{run.rpartition('/')[2]}-{photo}":
            line = [("NG", withdrawal(), ends[0])]
        elif record and record.get("name") == name and line and line[-1][0] == "OK" and not identifier.startswith(run.rpartition("/")[2] + "-"):
            line = [*line, (None, withdrawal(), ends[0])]
    return line


def out_of_time(event, line, record, by):
    """Rule 1. A notice names no decision that was not made yet, or that nobody made. A pass came while the approval of a person
    stood: from the moment it was given until it was taken back, and after that only if it was given again. Without a person only
    the published server passed a photo, and only one that its record calls passed. None: it is in time."""
    told = event.get("overrideHistory")
    if told is not None:
        if [one.get("decision") for one in told] != [one[0] for one in line[:len(told)]]:
            return "one arrived with a decision that nobody made"
    named_ = [one.get("at") for one in told or ()] + [(event.get("carriedDecision") or {}).get("reviewedAt")]
    if any(at_ and not holds_for(lambda came, saved: came >= datetime.fromisoformat(saved).timestamp(), event.get("arrivedAt"), at_) for at_ in named_):
        return "one arrived before the decision that it names was saved"   # the listener and the server read one clock
    if event.get("verdict") not in PASSES:
        return None   # a review or a reject can be late; that it is the last word is asked for by ``last_word``
    began = sum(earlier(event, start) is False for _, start, _ in line)
    ended = sum(earlier(event, end) is False for _, _, end in line)
    states = {line[n - 1][0] if n else ABSENT for n in range(ended, began + 1)}
    if "OK" in states:
        return None
    if ABSENT in states and by == PUBLISHED and record and not record.get("overrideHistory") and record["verdict"] in PASSES:
        return None
    return "one arrived as a pass while no approval of a person stood"


def as_it_stood(record, event, since=None):
    """The record when this notice was written: the history of the notice is the beginning of the one of the published record, or of
    the one that the list of ``reconcile`` has, in every field that the record has, or in all those that leave this release. The
    verdict is that of its last decision, or the one before any person (operation_trends.initial_verdict). None: it is not."""
    if "overrideHistory" not in event:
        return record or since
    told = event["overrideHistory"] or []
    for one in (record, since):
        known = (one or {}).get("overrideHistory") or []
        if one is not None and len(told) <= len(known) and any(
                same(form[:len(told)], told) for form in (known, named_body(one).get("overrideHistory") or [])):
            break
    else:
        if record is None or since is not None or not withdrawn(record, event):
            return None
        return record | {key: event[key] for key in MOVING if key in event}
    if len(told) == len(known):
        return one
    last = told[-1]["decision"] if told else None
    if last is not None:
        verdict = {"OK": "합격", "NG": "불합격"}.get(last)
    else:   # an undo gives no pass back, so what the model alone had passed can stand as a re-check
        verdict = product("operation_trends").initial_verdict(json.loads(json.dumps(one)))
        if told and event.get("verdict") == "재검":
            verdict = "재검"
    why = event.get("reasons")
    if why is not None and (why[:1] != ["operator_decision"] if last is not None else not why or "operator_decision" in why or verdict == "재검" and "OK" in why):
        return None   # the reasons are those of a person's decision, or those that stood before one
    return one | {key: event[key] for key in MOVING if key in event} | dict(verdict=verdict, humanVerdict=last)


def withdrawn(record, event):
    """Is this the correction of the pass that the journey took back? Everything before the withdrawal is the published history."""
    if not (root / "rejected").exists() or not (root / "copy").exists():
        return False
    run = json.loads((root / "copy").read_text(encoding="utf-8"))[0].rpartition("/")[2]
    _, _, name = json.loads((root / "rejected").read_text(encoding="utf-8"))
    known, told = record.get("overrideHistory") or [], event["overrideHistory"]
    return (not data_of(event) and record.get("decisionId") == run + "-1" and record.get("name") == name and record["verdict"] in PASSES and corrects(event)
            and any(same(form, told[:-1]) for form in (known, named_body(record).get("overrideHistory") or [])))


def first_seen(event):
    """The stage at whose end this notice was there first."""
    ended = sorted(root.glob("*/events"), key=lambda file: file.stat().st_mtime)
    for file in ended:
        if any(one.get("delivery") == event.get("delivery") and one.get("project") == event.get("project") for one in json.loads(file.read_text(encoding="utf-8"))):
            return "the snapshot" if file.parent.name == "before" else file.parent.name
    return globals().get("step") or "this step"


def told_once(wrong, event, said):
    """One line for one cause: a notice that was reported at an earlier stage is not reported again at the next."""
    file, key = root / "reported", f"{event.get('project')} {event.get('delivery')} {digest(event)}"
    known = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    if known.setdefault(key, globals().get("step")) == globals().get("step"):
        wrong.add(said)
        file.write_text(json.dumps(known), encoding="utf-8")


def as_listed(key, record, event):
    """The field of the published record, or that of the notice where the list has to show it differently, by two functions of the
    product: a photo of the random sample that waits for a person shows nothing of what the model said
    (decision_records.hide_pending_prediction), and an automatic name tells its clock in the zone of the reader
    (display_names.saved_model_name). A name that a person gave has no clock."""
    records, told = product("decision_records"), named_body(record).get(key, ABSENT)
    if same(record.get(key, ABSENT), event[key]):   # whole, as the published version sent it (``by_this_release`` names no person)
        return event[key]
    if key == "modelDisplayName":
        name, once = product("display_names").saved_model_name, ("2000-01-01T00:00:00+00:00", "UTC")
        return event[key] if name(told, *once) == name(event[key], *once) and same_clock(told, event[key]) else told
    if records.undecided_sample(record):
        shown = dict(event, fieldAssignment=event.get("fieldAssignment") or {})
        records.hide_pending_prediction(shown)
        if same(told, shown.get(key, ABSENT)):
            return event[key]
    return told


def same_clock(name, other):
    """Can the clocks at the end of two automatic names tell one moment in two zones? Zones differ by quarters of an hour."""
    if name == other:
        return True
    apart = abs(datetime.fromisoformat(name[-16:]) - datetime.fromisoformat(other[-16:]))
    return apart <= timedelta(hours=26) and not apart % timedelta(minutes=15)


def receipts_match(backup, now, received, since, seen=None):
    """What is wrong with the notices that arrived (``received``, new from ``since`` on), by the attempts of the server that
    sent them: each new receipt has an attempt of its own, made since ``seen``, the attempts at the time of ``since`` (without
    it those of the backup). Only for a server that goes on with the data of the backup: one that came back to it does not
    know what was sent in between."""
    wrong, rows = set(), [*now["attempts"], *(row for row in backup["attempts"] if row not in now["attempts"])]
    seen = backup["attempts"] if seen is None else seen
    made = [row for row in rows if row not in seen]
    whole = len(now["attempts"]) < SHOWN or any(row in backup["attempts"] for row in now["attempts"])
    queued = {str(row[0]): row for queue in (backup, now) for row in queue["waiting"]}
    waiting, new = {str(row[0]) for row in now["waiting"]}, received[since:]
    for number, times in Counter(str(event["delivery"]) for event in new).items():
        # The answer to the last one can still be on its way when the queue is read.
        moving = number in waiting and str(new[-1]["delivery"]) == number
        if whole and times > sum(str(row[0]) == number and row[4] != SUPERSEDED for row in made) + moving:
            wrong.add("a notice arrived without an attempt of its own")
    for event in new:
        number, kind = str(event["delivery"]), event.get("type", "decision")
        if (any(str(row[0]) == number and row[5] not in (None, kind) for row in rows)
                or number in queued and [kind, event.get("decisionId")] != [queued[number][1], queued[number][3]]):
            wrong.add("a notice arrived with another content than its number")
        by = sender(event, now)
        if any(says_otherwise(queue, event_number(event), event, by=by) for queue in (backup, now)):
            wrong.add("a notice arrived that says something else than the one that waited")
        told = {key: value for key, value in event.items() if key not in LISTENER}
        if by == RELEASED and not same(told, named_body(told)):
            wrong.add("this release sent a field that does not leave the server")
        if kind == "decision" and event.get("verdict") in PASSES and event.get("humanVerdict") not in PASSES and (
                event_number(event) > backup["last"] or by != PUBLISHED):
            wrong.add("a pass went out that no person gave")   # only the published server gave one, and it has to be proven that it did
    arrived = {str(event["delivery"]) for event in received}
    for number, _, _, status, *_ in now["attempts"]:
        if status and 200 <= status < 300 and (str(number) in waiting or str(number) not in arrived):
            wrong.add("a recorded delivery did not arrive, or its notice still waits")
    return wrong


def by_this_release(event, now):
    """Is it proven that this release sent it? What is not proven is no answer to the opposite question either: see ``sender``."""
    return sender(event, now) == RELEASED


def told_of_alert(item, backup, now, received):
    """Is an alert that a page names as tried again one that the queues or the receipts know under this number, of this kind,
    and can it have been tried so often?"""
    number, kinds, most = item["deliveryId"], set(), 0
    limit = product("decision_records").ALERT_ATTEMPT_LIMIT   # then it counts as failed
    # A list that is cut off can have lost the failed attempt of a notice that was delivered in between.
    cut = len(now["attempts"]) >= SHOWN and not any(row in backup["attempts"] for row in now["attempts"])
    if not (failed_before(number, backup, now) or cut and any(event_number(event) == number for event in received)):
        return False   # nothing is tried again that did not fail once
    for queue in (backup, now):
        for one, kind, attempts, _ in queue["waiting"]:
            if one == number:
                kinds.add(kind)
                most = max(most, attempts)
        for one, _, attempt, status, _, kind in queue["attempts"]:
            if one == number:   # the attempt that delivered it took it from the page
                kinds.add(kind)
                most = max(most, attempt - bool(status and 200 <= status < 300))
        for one, kind in queue["failed"]:
            if one == number:
                kinds.add(kind)
                most = max(most, limit)
    if not kinds:   # its attempts are no longer listed. After a return the update can have used the number for another notice
        kinds, most = {event.get("type", "decision") for event in received if event_number(event) == number}, limit
    return (kinds - {None} == {item["type"]} and not kinds & {"decision", "test"}
            and type(item["attempts"]) is int and 0 <= item["attempts"] <= most)


def alerts_told(backup, now):
    """How many alerts a page may name as tried again (at least, at most), and how many it has to name as held."""
    early, late = ({row[0]: row for row in queue["waiting"]} for queue in (backup, now))
    alerts, sure = ({number for number, row in queue.items() if row[1] not in ("decision", "test")} for queue in (late, early))
    if not now["address"]:
        return set(), 0, len(alerts)
    must = sure & alerts & {*backup["retried"]} & {*now["retried"]}   # tried again before the answer and after it
    since = {row[0] for row in now["attempts"] if row[0] > backup["last"] and row[5] not in ("decision", "test")}
    return must, sum(failed_before(number, backup, now) for number in sure | alerts | since), 0


def notices_told(group, answer, backup, now, received=()):
    """What an answer says of the notices and the queue does not. Behind the answer the queue can have moved on: ``backup``
    was read before it, ``now`` after it, and ``received`` arrived in between. The page of the server is held against the
    queues of all projects."""
    wrong, (early, late) = set(), ({row[0]: row for row in queue["waiting"]} for queue in (backup, now))
    if group == PROJECT + "/decision-webhook":
        said = [[item[key] for key in ("deliveryId", "attemptedAt", "attempt", "status", "error")] for item in answer["attempts"]]
        if any(type(value) is bool for row in said for value in row):
            wrong.add(".attempts")
        first, last = ([row[:5] for row in queue["attempts"]] for queue in (backup, now))
        kinds = {tuple(row[:2]): row[5] for queue in (backup, now) for row in queue["attempts"]}
        if not (continued(first, said, backup["waiting"]) and continued(
                said, last, backup["waiting"] if len(said) < SHOWN else None)) or any(   # an unknown kind has no name
                item["type"] not in (None, kinds.get((item["deliveryId"], item["attemptedAt"]), item["type"])) for item in answer["attempts"]):
            wrong.add(".attempts")
        low = len(early.keys() & late.keys())
        if now["address"]:   # a notice can have come and gone between: what became of it stands behind the attempts told here
            left = {row[0] for row in said if row[3] and 200 <= row[3] < 300 or row[4] == SUPERSEDED}
            high = len({*early, *late, *(row[0] for row in last if row not in said)} - left)
        else:
            low = high = len(late)
        if not count(answer.get("pendingCount")) or not low <= answer["pendingCount"] <= high:
            wrong.add(".pendingCount")
        return wrong
    if group == PROJECT + "/operations-status":
        must, high, _ = alerts_told(backup, now)
        said = answer.get("retryingAlerts", [])
        if WHOLE and "retryingAlerts" not in answer:
            wrong.add(".retryingAlerts")
        numbers = [item["deliveryId"] for item in said]
        if must - {*numbers} or len(numbers) > high or len({*numbers}) != len(numbers):
            wrong.add(".retryingAlerts")
        for item in said:
            first, last = (queue.get(item["deliveryId"]) for queue in (early, late))
            if (not (first or last or item["deliveryId"] > backup["last"]) or not told_of_alert(item, backup, now, received) or any(row and row[1] != item["type"] for row in (first, last))
                    or first and item["attempts"] < first[2] or last and item["attempts"] > last[2]):
                wrong.add(".retryingAlerts")
        if not now["address"] and answer.get("receiverReentry") and not same(answer["receiverReentry"]["heldCount"], len(late)):
            wrong.add(".receiverReentry.heldCount")   # that it asks for the address where it has to: ``asks_for_receiver``
    else:
        said, named = answer["alerts"], answer["alerts"].get("projectIdsByAlert", {})
        told = {project: alerts_told(*queues) for project, *queues in each_queue(backup, now)}
        held = {project: count for project, (_, _, count) in told.items() if count}
        if WHOLE and not {"heldAlerts", "retryingAlerts"} <= said.keys():
            wrong.add(".alerts")
        if not count(said.get("retryingAlerts", 0)) or not (
                sum(len(must) for must, _, _ in told.values()) <= said.get("retryingAlerts", 0) <= sum(high for _, high, _ in told.values())):
            wrong.add(".alerts.retryingAlerts")
        if not same(said.get("heldAlerts", 0), sum(held.values())):
            wrong.add(".alerts.heldAlerts")
        if "projectIdsByAlert" in said or held:
            tried = named.get("retryingAlerts", [])
            if (len({*tried}) != len(tried) or bool(tried) != bool(said.get("retryingAlerts"))
                    or not {project for project, (must, _, _) in told.items() if must} <= {*tried}
                    <= {project for project, (_, high, _) in told.items() if high}):
                wrong.add(".alerts.projectIdsByAlert.retryingAlerts")
            if sorted(named.get("heldAlerts", [])) != sorted(held):
                wrong.add(".alerts.projectIdsByAlert.heldAlerts")
    return wrong


COUNTED = ("stoppedInputs", "stoppedProjects", "suspendedRejectProjects", "failedAlerts", "retryingAlerts", "heldAlerts", "heldNotices",
           "blockedMailProjects", "copyFolders", "copyNotices")   # server_setup.admin_summary, ``projectIdsByAlert``


def miscounted(answer, earlier=None):
    """What the page of the server says of its alerts and its own lists do not. ``earlier``: the published answer, which names
    the projects without saying for which alert."""
    said, wrong = answer.get("alerts") or {}, set()
    if "affectedProjects" not in said:
        return wrong
    listed = [one["id"] for one in said["affectedProjects"]]
    if not same(said.get("projectsWithIssues"), len(listed)) or len({*listed}) != len(listed):
        wrong.add(".alerts.projectsWithIssues")
    if "projectIdsByAlert" in said:
        named = said["projectIdsByAlert"]
        if any(len({*ids}) != len(ids) or name not in COUNTED or name in said and not said[name] for name, ids in named.items()) or any(
                said.get(name) and not named.get(name) for name in COUNTED):
            wrong.add(".alerts.projectIdsByAlert")
        by_name = {id for ids in named.values() for id in ids}
        before = {one["id"] for one in ((earlier or {}).get("alerts") or {}).get("affectedProjects", ())}
        if not by_name <= {*listed} or not {*listed} <= by_name | before:   # nobody is concerned by nothing
            wrong.add(".alerts.affectedProjects")
    return wrong


def still(group, answer):
    """The answer without what moves with the clock."""
    out = dict(answer)
    for name in dict(((PROJECT + "/decision-webhook", ("attempts", "pendingCount")),
                      (PROJECT + "/operations-status", ("retryingAlerts",)))).get(group, ()):
        out.pop(name, None)
    if group == SERVER + "/admin-summary":
        alerts = out["alerts"] = dict(out["alerts"])
        for name in ("retryingAlerts", "heldAlerts"):
            alerts.pop(name, None)
        if "projectIdsByAlert" in alerts:
            named = alerts["projectIdsByAlert"] = dict(alerts["projectIdsByAlert"])
            moved = {id for name in ("retryingAlerts", "heldAlerts") for id in named.pop(name, ())}
            only = moved - {id for ids in named.values() for id in ids}   # concerned by nothing else
            alerts["affectedProjects"] = [one for one in alerts["affectedProjects"] if one["id"] not in only]
            alerts["projectsWithIssues"] = len(alerts["affectedProjects"])
    return out


NOTICES = (PROJECT + "/decision-webhook", PROJECT + "/operations-status", SERVER + "/admin-summary")
MEASURED = ("applied", "unrestricted", "disabled")


def service():
    """What the unit of the running service holds as its write restriction, and what that service can write: the program's
    folder and its data folder, by the table of its mounts. None without such a service: a server that was started by hand.
    One that is there and cannot be read is no such server (``unread``)."""
    try:
        shown = subprocess.run(["systemctl", "--user", "show", "modu-team.service", "-p", "MainPID", "-p", "Environment"],
                               capture_output=True, encoding=locale.getpreferredencoding(False), errors="replace", timeout=20,
                               check=True).stdout
        # Whole assignments, as systemd quotes them: this name can stand in the value of another one. Two that differ are no answer.
        told = [one.partition("=") for line in shown.splitlines() if line.startswith("Environment=")
                for one in shlex.split(line.partition("=")[2])]
        held = {value for name, _, value in told if name == "MODU_SERVICE_WRITE_RESTRICTION"}
        mounts = (Path("/proc") / re.search(r"MainPID=([1-9]\d*)", shown)[1] / "mountinfo").read_text(encoding="utf-8")
    except (OSError, subprocess.SubprocessError, TypeError, ValueError) as error:
        # The journey registers the service (customer_life.sh exports its name), so there everything has to be readable.
        absent = isinstance(error, (FileNotFoundError, subprocess.CalledProcessError, TypeError)) and not os.environ.get("MV_TEAM_UNIT")
        return None if absent else dict(unread=type(error).__name__)
    program, data = Path.cwd(), Path(os.environ["MV_DATA"])
    inside = [place for place, open_ in mounted(mounts) if open_ and place != program and place.is_relative_to(program)
              and not place.is_relative_to(data)]
    return dict(held=" and ".join(sorted(held)) or None, program=writable(mounts, program) or bool(inside), data=writable(mounts, data))


def mounted(mounts):
    for line in mounts.splitlines():
        fields = line.split(" ")
        yield (Path(re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), fields[4])), "ro" not in fields[5].split(","))


def writable(mounts, path):
    """Is ``path`` on a mount that can be written? The deepest mount holds it, of two at one place the later one."""
    deepest = None
    for place, open_ in mounted(mounts):
        if path.is_relative_to(place) and (deepest is None or len(place.parts) >= len(deepest[0].parts)):
            deepest = place, open_
    return deepest[1]


def restriction_told(answer, running):
    """What is wrong with the write restriction in the answer, by the service that gives it."""
    wrong, said = set(), answer["writeRestriction"]
    if running is None:   # started by hand: nothing was measured
        return set() if said == "unknown" else {"no service says so"}
    if "unread" in running:
        return {f"the running service could not be read ({running['unread']})"}
    if said != (running["held"] if running["held"] in MEASURED else "unknown"):
        wrong.add("it is not what the service was registered with")
    if not running["data"]:
        wrong.add("the service cannot write its data folder")
    if said in MEASURED and (said == "applied") == running["program"]:
        wrong.add("the service sees the disk in another way")
    return wrong


NOT_SHOWN = "automatic_pass_not_offered"
# What the published version said of a model without a pass line: it has none, or the one it has is for another good class
# (classification_gate.policy: both put a 1 in its place). The product calls both ``noPassLine``.
LINE_MISSING = ("no_training_pass_cutoff", "normal_label_changed")
HOME = "/api/v2/home"
CAPABILITIES = "/api/v2/capabilities"
RULED = (CAPABILITIES, "/api/v2/projects", PROJECT, PROJECT + "/review/settings", MODEL + "/results", MODEL + "/routing-forecast",
         MODEL + "/evaluation-charts", PROJECT + "/operations-status", HOME, MODEL + "/designation-preview",
         MODEL + "/calibration", PROJECT + "/training/catalogue", PROJECT + "/inspections", RUN, RUN + "/photos", RUN + "/rows",
         RUN + "/results.csv", PROJECT + "/decisions", PROJECT + "/decision-search", PROJECT + "/decision-summary",
         PROJECT + "/drift", PROJECT + "/operation-trends", PROJECT + "/review")
# The pages that say what a project may do now. What was open when an old record was written stands in the record.
GATES = (CAPABILITIES, HOME, "/api/v2/projects", PROJECT, PROJECT + "/review/settings", PROJECT + "/operations-status",
         *(MODEL + name for name in ("/results", "/routing-forecast", "/evaluation-charts", "/designation-preview", "/calibration")))
# A pass that the published version gave without a person. It kept no digest of the model file with the photo, so this
# release cannot tell that the operating model judged it (pass_stops.CONDITIONS), and a person decides.
STOP = dict(code="model_files_unconfirmed",
            message=PASS_CLOSED + " 운영 모델의 파일이 이 사진을 판정한 파일과 같은지는 확인되지 않았습니다.")   # pass_stops.shown
# Such a pass that a person had rejected before and then took the reject back: the published history does not say which verdict
# was taken back, so the photo is decided again by a person (verdicts.LEGACY_HELD).
UNDONE = dict(code="legacy_history",
              message="이전 버전의 판정 기록으로는 되돌린 판정을 알 수 없어 합격으로 두지 않습니다. 사람이 다시 판정해야 합니다.")
# What the model said of a photo of the random sample is not told before a person decided it (inspection.hide_samples).
HIDDEN = [("confidence",), ("defectScore",), ("heldModelGood",), ("prediction",), ("sampleOf",),
          *(("fieldAssignment", key) for key in ("photoScore", "rejected", "wouldPass"))]
DIGEST = re.compile("[0-9a-f]{64}")


class Absent:
    """No value of an answer: it is equal to itself alone."""
    def __repr__(self):
        return "absent"


ABSENT = Absent()


def published(path):
    """An answer of the published version, as it was saved. None: there is none."""
    folder = root / "before"
    urls = json.loads((folder / "urls").read_text(encoding="utf-8"))
    if "/api/v2" + path not in urls:
        return None
    i = urls.index("/api/v2" + path)
    if (folder / f"{i}.status").read_text(encoding="utf-8") != "200":
        return None
    return json.loads((folder / str(i)).read_text(encoding="utf-8"))


class Evaluation:
    """What the published version knew of each validation photo of a model: whether it is a defect, what the model called it
    and how sure it was. The figures that this release gives are counted here again from these photos, not from each other."""

    def __init__(self, project, model):
        chart = (published(f"/projects/{project}/models/{model}/evaluation-charts") or {}).get("preview") or {}
        self.normal, self.photos = chart.get("normalLabels"), chart.get("photos")
        self.ordinary = .6   # the product's own ordinary decision: nobody sets another one on this journey
        self.reject = chart.get("currentDefectThreshold")
        self.points = [point["threshold"] for point in chart.get("sweep") or []]

    def __bool__(self):
        return bool(self.photos and self.normal and self.reject is not None)

    @property
    def rows(self):
        """(its name, what the model called it, how sure it was), as the product counts photos. The chart says only that it is a
        defect, not of which kind, and the counts ask for no more."""
        return [("\0a defect" if p["defective"] else p["predicted"] if p["predicted"] in self.normal else self.normal[0],
                 p["predicted"], p["score"]) for p in self.photos or ()] if self.normal else []

    def missed(self, threshold):
        """Defects that the model called good, at least so sure."""
        return self.counts(threshold)["missed"]

    def counts(self, threshold, *, held=False, called=False):
        """verdict.validation_counts. ``held``: no photo passes. ``called``: every defect that was called good is missed."""
        verdict = product("verdict")
        return (verdict.called_good_counts(self.rows, self.normal, threshold, self.reject) if called else
                verdict.validation_counts(self.rows, self.normal, threshold, self.reject, held))


class Records:
    """The photos that a project had inspected before the update, and which of them the published version passed without a
    person. Each of these is a re-check now, and every number of the project moves by exactly these photos."""

    def __init__(self, project):
        self.runs = (published(f"/projects/{project}/inspections") or {}).get("items", [])
        self.rows = {run["id"]: (published(f"/projects/{project}/inspections/{run['id']}/photos") or {}).get("items", [])
                     for run in self.runs}
        # A page shows 100 photos. Of an inspection with more nothing can be told, unless each of them is a reject.
        self.complete = all(len(self.rows[run["id"]]) == run["processed"] or run["counts"] == dict(NG=run["processed"])
                            for run in self.runs)
        trends = published(f"/projects/{project}/operation-trends") or {}
        self.zone = ZoneInfo(trends.get("timeZone") or "UTC")
        self.model = trends.get("activeModelId")

    def held(self, run=None, day=None):
        """The passes without a person: (inspection, photo)."""
        return [(one, row) for one, row in self.photos(run, day) if alone(row)]

    def undone(self, run=None):
        return [(one, row) for one, row in self.held(run) if taken_back(row)]

    def candidates(self, day=None):
        """Called good by the model and not decided: the passes above and what the published version held already. A photo
        with a history that cannot be read waits for another reason."""
        return [row for _, row in self.photos(None, day)
                if alone(row) and not taken_back(row) or row.get("heldModelGood") and not row["decision"]]

    def now(self, run):
        """What waits in an inspection since the update, and its state: ``needs_review`` while a history is to be decided."""
        held, undone = len(self.held(run["id"])), len(self.undone(run["id"]))
        return dict(reviewCount=run["reviewCount"] + held, needsReviewCount=run["needsReviewCount"] + undone,
                    state="needs_review" if undone and run["state"] == "completed" else run["state"])

    def photos(self, run=None, day=None):
        return [(one, row) for one in self.runs if run in (None, one["id"]) for row in self.rows[one["id"]]
                if day is None or str(self.time(one, row).astimezone(self.zone).date()) == day]

    @staticmethod
    def time(run, row):
        at = (row.get("fieldAssignment") or {}).get("assignedAt")
        return datetime.fromtimestamp(at, timezone.utc) if at is not None else datetime.fromisoformat(run["createdAt"])


def alone(row):
    return row["verdict"] == "OK" and not row["decision"]


def taken_back(row):
    return bool(row["decisionRevision"])


def counted(counts, held, place, says):
    """``counts`` of an inspection by verdict, all of them: a verdict without a photo is not listed, and none may join."""
    now = dict(counts)
    if held:
        now |= dict(OK=counts["OK"] - held, REVIEW=counts.get("REVIEW", 0) + held)
    says[place] = {verdict: number for verdict, number in now.items() if number or not held}


def interval95(k, n):
    return product("calibration").interval95(k, n)


def pass_rule_says(old, place=()):
    """The stored evaluation opens no pass in this release (designation: rule ``held``)."""
    criterion = (old.get("passCriterion") or {})
    return {(*place, "passCriterion", "rule"): "held"} if criterion.get("rule") == "stored_evaluation" else {}


def home_says(left):
    says = {}
    for i, item in enumerate(left["items"]):
        place = ("items", i)
        says |= pass_rule_says(item, place)
        if item.get("automaticPassHeld") is False:
            says |= {(*place, "automaticPassHeld"): True, (*place, "passAuthority"): None}
            if (item.get("latestFieldNotice") or {}).get("type") == "field_gate_opened":
                says[(*place, "latestFieldNotice")] = None   # an opening of the version before, beside the hold of this one
        records = Records(item["projectId"])
        if not records.complete:
            return None
        if not (held := len(records.held())):
            continue
        now, undone = {run["id"]: records.now(run) for run in records.runs}, len(records.undone())
        says |= {(*place, "awaitingReviewCount"): item["awaitingReviewCount"] + held,
                 (*place, "needsReviewCount"): item["needsReviewCount"] + undone,
                 (*place, "reviewCount"): item["reviewCount"] + held - undone,
                 **{(*place, "latestRun", key): now[item["latestRun"]["id"]][key] for key in ("reviewCount", "state")}}
        # home_summary.review_queue: the newest inspection with something to decide, a trial after the others.
        newest = sorted(records.runs, key=lambda run: (run["createdAt"], run["id"]), reverse=True)
        first = min((run for run in newest if now[run["id"]]["reviewCount"]), key=lambda run: bool(run.get("trial")))
        says |= {(*place, "stage"): "inspection", (*place, "nextAction"): "review_inspection", (*place, "reviewRunId"): first["id"],
                 (*place, "reviewRun"): {key: now[first["id"]][key] if key in ("reviewCount", "state")
                                         else bool(first.get(key)) if key == "trial" else first[key] for key in item["latestRun"]}}
    return says


def photo_says(row, place):
    if alone(row) and taken_back(row):
        return {(*place, "verdict"): "REVIEW", (*place, "reasonCode"): "changed_evidence", (*place, "reasonMessage"): UNDONE["message"],
                (*place, "returnedFor"): UNDONE["code"], (*place, "recordedVerdict"): "OK", (*place, "needsReview"): True}
    if alone(row):
        return {(*place, "verdict"): "REVIEW", (*place, "reasonCode"): STOP["code"], (*place, "reasonMessage"): STOP["message"],
                (*place, "recordedVerdict"): "OK", (*place, "handoutStop"): STOP}
    if row.get("reasonCode") == "audit_sample" and not row["decision"]:
        return {**{(*place, *key): ABSENT for key in HIDDEN if at(row, key) is not ABSENT},
                (*place, "overlayPreviewUrl"): row["previewUrl"]}
    return {}


def decision_says(row, place, undone=()):
    """A line of the decision ledger, as it is told in lists and in files. ``undone``: the photos of this inspection, by
    number, with a reject that was taken back. The published list of all decisions does not say so: there it is refused."""
    if "판정" in row:
        if (row["판정"], row["사유"]) != ("합격", "모델이 합격으로 판정했습니다."):
            return {}
        said = {"판정": "재검", "사유": STOP["message"], "사유 상세": STOP["message"], "당시 판정": "합격",
                "지금 합격으로 내보내지 않는 이유": STOP["message"]}
    elif "현재 판정" in row:
        if row["현재 판정"] != "합격" or row["수정 판정"]:
            return {}
        back = row["번호"] in undone
        said = {"자동 판정": "재검", "현재 판정": "재검", "재검토 사유": (UNDONE if back else STOP)["message"], "당시 판정": "합격",
                "지금 합격으로 내보내지 않는 이유": "" if back else STOP["message"]}
    elif row["verdict"] != "합격" or row["reasons"] != ["OK"]:
        return {}
    else:
        said = dict(verdict="재검", reasons=[STOP["code"]], reasonDetails=[STOP], recordedVerdict="합격", handoutStop=STOP)
    return {(*place, key): value for key, value in said.items()}


def yields(passed, failed, candidates):
    rates = product("review_counts").rates(passed + failed + candidates, passed, failed, candidates, 0, candidates)
    return dict(candidates=candidates, yieldRate=rates["yieldRate"], yieldHigh=rates["yieldHigh"])


def days_say(group, left, records):
    """The numbers of a day and of a period. What a photo was when it was inspected stays: reviewRate and routed."""
    says = {}
    if group == PROJECT + "/operation-trends":
        for place, row in [(("days", i), day) for i, day in enumerate(left["days"])] + [(("totals",), left["totals"])]:
            held, waiting = len(records.held(day=row.get("day"))), len(records.candidates(row.get("day")))
            says |= {(*place, "passed"): row["passed"] - held, (*place, "pending"): row["pending"] + held}
            says |= {(*place, key): value for key, value in yields(row["passed"] - held, row["failed"], waiting).items()}
        return says
    for i, day in enumerate(left["days"]):
        held, mix = len(records.held(day=day["day"])), dict(day["verdictMix"])
        if held:   # the whole mix is told, also on a day without such a photo: no verdict may join
            mix |= {"합격": mix["합격"] - held, "재검": mix.get("재검", 0) + held}
        says[("days", i, "verdictMix")] = {verdict: number for verdict, number in mix.items() if number or not held}
        # A share of re-checks that only the hold of the passes makes says nothing about the model (drift_days.summarize).
        judged = bool(held or not records.candidates(day["day"]))
        says["days", i, "reviewJudged"] = judged
        if not judged:
            alerts = [alert for alert in day["alerts"] if alert["metric"] != "reviewRate"]
            says |= {("days", i, "alerts"): alerts, ("days", i, "status"): "alert" if alerts else "unknown"}
    return says


# Why a photo that was passed without a person waits (pass_stops, verdicts.LEGACY_HELD), and the sentence of it.
WAITING = {"pass_basis_unknown": "판정할 때의 기준이 기록에 없어 합격으로 다시 내보낼 수 없습니다. 사진을 보고 직접 판정하거나 새로 검사하십시오."}
ENTRY = {"id", "kind", "photoId", "photoName", "run", "runDisplayName", "reason", "reasonText", "earlierPass"}


def waits_rightly(item):
    """An entry that this release adds to the work of a person (review_queue.row) says which photo waits and why, and nothing
    of a verdict: not decided, no word of a first person, no other list than the one it stands in."""
    why, blocked = item.get("reason"), item["kind"] == "blocked"
    known = {UNDONE["code"]: UNDONE["message"]} if blocked else {STOP["code"]: STOP["message"], **WAITING}
    return (not any(value for key, value in item.items() if key not in ENTRY)
            and why in (known if blocked else {None, *known}) and item.get("reasonText") in (None, known.get(why))
            and bool(item.get("earlierPass")) is not blocked)


def queue_says(left, right, records):
    """The work of a person: each held photo is one more entry, and nothing else is."""
    held = {f"{kind}/{run['id']}-{row['id']}": dict(kind=kind, photoId=str(row["id"]), photoName=row["name"], run=run["id"],
                                                    runDisplayName=run["displayName"], **why)
            for run, row in records.held()
            for kind, why in [("blocked", dict(reason=UNDONE["code"])) if taken_back(row) else (
                "inspection", dict(decision=None, earlierPass=True))]}
    if not held:
        return {}
    old = {item["id"] for item in left["items"]}
    new = {item["id"]: item for item in right["items"] if item["id"] not in old}
    kinds = Counter(item["kind"] for item in held.values())
    says = {("counts", kind): left["counts"].get(kind, 0) + number for kind, number in kinds.items()}
    if (new.keys() == held.keys() and same([item for item in right["items"] if item["id"] in old], left["items"])
            and len(right["items"]) == len(old) + len(held)
            and all(same(item.get(key), value) for id, item in new.items() for key, value in held[id].items())
            and all(waits_rightly(item) for item in new.values())):
        return says | {("items",): right["items"]}
    return says | {("items",): "the photos passed before the update"}


def workload_says(left, right, policy, calibration):
    """What the forecast counts when a model that passed photos without a person passes none any more."""
    says, photos = {("held",): True, ("field", "met"): False}, left.get("evaluation")
    if photos:
        passed, missed = photos["passed"], left["stored"]["missed"]
        review, drawn = photos["review"] + passed, at(right, ("evaluation", "rejectSample"))
        ends = person_ends(review, drawn, photos["rejected"], photos.get("photos"), left.get("auditPercent"))
        if ends is None:
            return None
        low, high = ends
        said = dict(passed=0, review=review, reviewGood=photos["reviewGood"] + passed - missed,
                    reviewDefects=photos["reviewDefects"] + missed, rejectSample=drawn, toPerson=review + drawn,
                    personShare=(review + drawn) / photos["photos"], personShareLow=low, personShareHigh=high)
        says |= {("evaluation", key): value for key, value in said.items()}
        if left.get("daily"):
            says |= {("daily", key): round(left["daily"]["photos"] * share)
                     for key, share in dict(toPerson=said["personShare"], toPersonLow=low, toPersonHigh=high).items()}
    if left.get("fieldBatch"):   # the published version told this figure as well, beside the opened one
        before = calibration["before"]["held"]
        says |= {("fieldBatch", key): before[key] for key in left["fieldBatch"]}
    return says


def detection_network(catalogue, model):
    return catalogue.get("task") == "detection" and model["model"] not in product("training_options").PATCH_MODELS


def patience_with_weights(value, was, now, url):
    """The published waiting time of a detector, also when this release offers a start from nothing first."""
    old = was["defaults"].get("patience")
    return same(value, old if detection_network(now[-1], was) and number(old) else None)


def catalogue_says(left, right):
    """A detector from nothing waits all its rounds. Where weights are installed the feature classifier is the default
    for any number of names, and a network that can start from an installed file is offered that way first."""
    # The share of a part without photos: 0 in the published program, 0.0 since splits.default_ratios. The same number.
    says = {("models", i, "defaults", "splitRatios", part): 0. for i, model in enumerate(left["models"])
            for part, share in enumerate(model["defaults"].get("splitRatios") or ()) if type(share) is int and share == 0}
    for i, model in enumerate(left["models"]):
        # training_options.bounds and training_catalogue. The rotated RF-DETR has no patience setting.
        detector = detection_network(left, model)
        if "patience" in model.get("ranges", {}):
            says["models", i, "ranges", "patience"] = (at(right, ("models", i, "ranges", "epochs"))
                                                       if detector else model["ranges"]["patience"])
        if "patience" in model["defaults"]:
            old = model["defaults"]["patience"]
            # ADDED reads a new field only when it is present.
            weighted = ("models", i, "patienceWithWeights")
            if detector and number(old) and at(right, weighted) is ABSENT:
                says[weighted] = old
            scratch = detector and at(right, ("models", i, "defaults", "pretrained")) is False
            says["models", i, "defaults", "patience"] = at(right, ("models", i, "defaults", "epochs")) if scratch else old
    if not any(model["model"] == "frozen_resnet18" and model["engineAvailable"] for model in left["models"]):
        return says
    says["default",] = "frozen_resnet18"
    for i, model in enumerate(left["models"]):
        if model["defaults"].get("inputSize") == 256:
            says["models", i, "defaults", "inputSize"] = 224
        there = model["engineAvailable"] and at(right, ("models", i, "pretrainedAvailable")) is True   # training_options.available
        if there and model["pretrainedChoices"] == [False] and at(right, ("models", i, "pretrainedChoices")) != [False]:
            says |= {("models", i, "pretrainedChoices"): [False, True], ("models", i, "defaults", "pretrained"): True}
    return says


def policy_says(old, evaluation):
    """{place: value} of a model's policy in this release, from the published policy and the validation photos."""
    a = old["counts"]
    # Counted with the hold of the validation photos themselves, also after people had proved the model in the field.
    held = bool((old.get("fieldConfig") or {}).get("baseReason") or old["reason"])
    if not evaluation or not same(evaluation.counts(old["effectiveThreshold"], held=held), a):
        return None   # nothing can be told from other photos than these
    says = {("additionalZeroMissDefectsNeeded",): None, ("notShown",): NOT_SHOWN, ("heldCounts",): a}
    if old["reason"] in LINE_MISSING:
        says |= {("noPassLine",): True, ("ordinaryThreshold",): evaluation.ordinary, ("independentMisses",): None,
                 ("missRateUpper95",): None, ("counts",): evaluation.counts(evaluation.ordinary, called=True)}
    else:   # what the model says of the photos before any of them is held
        says |= {("noPassLine",): ABSENT, ("counts",): evaluation.counts(old["effectiveThreshold"])}
    says |= pass_rule_says(old)
    if old.get("reviewAllNormal") is False:   # people had proved the model in the field: no proof opens a pass here
        says |= {("reviewAllNormal",): True, ("verified",): False}
        says |= {("fieldConfig", key): ABSENT for key in ("managerException", "override")
                 if (old.get("fieldConfig") or {}).get(key, 0) is None}
    return says


def held_out_says(right, results, evaluation, without):
    """The new figures of the test photos in the preview, counted again from the published results: the matrix has the defects,
    and each defect that was called good is one of the mistakes, with how sure the model was (evaluation_charts._point)."""
    def nothing(*place):
        return {place: ABSENT if at(right, place) is ABSENT else None}

    points = [("preview", "sweep", i) for i in range(len(evaluation.points))]
    says = {}
    for point in points:
        says |= nothing(*point, "test")   # what the photos would do with an open pass is not said
    if results.get("split") != "test":
        for point in points:
            says |= nothing(*point, "testDefects") | nothing(*point, "testPassCandidateDefects")
        return says | nothing("preview", "testUnavailable")
    matrix, normal = results.get("confusion") or {}, evaluation.normal
    called = [m["confidence"] for m in results.get("mistakes") or [] if m["truth"] not in normal and m["prediction"] in normal]
    rows = [(row, truth) for truth, row in zip(matrix.get("labels") or (), matrix.get("cells") or ()) if truth not in normal]
    if (not matrix or results.get("usedForSelection") or None in called
            or len(called) != sum(n for row, _ in rows for n, name in zip(row, matrix["labels"]) if name in normal)):
        for point in points:   # a test that cannot be counted again: why, and no figure (classification_assessment.replay)
            says |= nothing(*point, "testDefects") | nothing(*point, "testPassCandidateDefects")
        return says | {("preview", "testUnavailable", "reason"): re.compile("[a-z_]+")}
    for point, threshold in zip(points, evaluation.points):
        says |= {(*point, "testDefects"): sum(sum(row) for row, _ in rows),
                 (*point, "testPassCandidateDefects"): sum(without or sure >= threshold for sure in called)}
    return says | nothing("preview", "testUnavailable")


def release_says(group, url, left, right):
    """{place: value}: what this release has to say in the place of the published answer, whatever it does say. None: it
    cannot be told. Each rule with its reason in customer-life-2026-12-30.md.

    1. A model without a pass line: a defect that it called good is missed, however the photo was routed
       (verdict.called_good_counts), and no miss of independent defects was measured (classification_gate.policy).
    2. No automatic pass: what is still missing for one is not said (routing_forecast.told), nor what one would open
       (evaluation_charts.charts).
    3. No line of a plant: no key waits for a photo (operations_status.line_sources). The keys are compared at /inference-keys.
    4. A photo that the published version passed without a person is a re-check, told as such with its reason and with the
       verdict of its day beside it (held_now, design-release-locks 3.3). Every count moves by these photos and by no other.
    5. A person who had automatic pass sees that it is held, and the work that this makes (routing_forecast, home_summary).
    """
    if group == CAPABILITIES:
        return {(gate, "offered"): False for gate in ("automaticPass", "line")}
    if group == HOME:
        return home_says(left)
    if group == PROJECT + "/operations-status":
        return {("lineKeys",): [], **pass_rule_says(left)}
    if group == "/api/v2/projects":
        says = {}
        for i, item in enumerate(left["items"]):
            if item.get("validationPolicy"):
                own = policy_says(item["validationPolicy"], evaluated(item["id"]))
                if own is None:
                    return None
                says |= {("items", i, "validationPolicy", *place): value for place, value in own.items()}
        return says
    project, _, rest = url.removeprefix("/api/v2/projects/").partition("/")
    model = rest.split("/")[1] if rest.startswith("models/") else None
    if group in (RUN + "/photos", RUN + "/rows"):
        return {place: value for i, row in enumerate(left["items"]) for place, value in photo_says(row, ("items", i)).items()}
    if group in (PROJECT + "/decisions", PROJECT + "/decision-search", RUN + "/results.csv"):
        run = rest.split("/")[1] if group == RUN + "/results.csv" else None
        undone = {str(row["id"]) for _, row in Records(project).undone(run)} if run else ()
        return {place: value for i, row in enumerate(left["items"])
                for place, value in decision_says(row, ("items", i), undone).items()}
    if group == PROJECT + "/training/catalogue":
        return catalogue_says(left, right)
    if group == MODEL + "/designation-preview":
        says, policy = pass_rule_says(left), (published(f"/projects/{project}/models/{model}/results") or {}).get("validationPolicy")
        before = at(left, ("candidateTraining", "validationMissed"))
        own = policy and policy_says(policy, evaluated(project, model))
        if own and before is None:   # the published version did not count them here: the validation photos of the evaluation
            says["candidateTraining", "validationMissed"] = own["counts",]["missed"]
        elif before is None:   # without photos to count from, no count: a zero would say that nothing was missed
            says["candidateTraining", "validationMissed"] = None
        elif before not in (ABSENT, None):
            says["candidateTraining", "validationMissed"] = before
        return says
    if group == MODEL + "/calibration":
        says = {("after", "held", key): None for key in ("personShareLow", "personShareHigh") if left.get("after")}
        # A range for a rule that was fitted to these same photos would promise too much (calibration.py:788).
        if left.get("held") is not False:
            return says
        return says | {("held",): True, ("notShown",): NOT_SHOWN, ("previewRevision",): DIGEST,
                **{(when, "opened"): None for when in ("before", "after") if left.get(when)}}
    if group in (RUN, *(PROJECT + name for name in ("/inspections", "/review", "/decision-summary", "/drift", "/operation-trends"))):
        records = Records(project)
        if not records.complete:
            return None
        if group == RUN:
            says = {(key,): value for key, value in records.now(left).items()}
            counted(left["counts"], len(records.held(left["id"])), ("counts",), says)
            return says
        if group == PROJECT + "/inspections":
            says = {}
            for i, run in enumerate(left["items"]):
                counted(run["counts"], len(records.held(run["id"])), ("items", i, "counts"), says)
                says |= {("items", i, key): value for key, value in records.now(run).items()}
            return says
        if group == PROJECT + "/review":
            return queue_says(left, right, records)
        if group == PROJECT + "/decision-summary":
            held = held_between(url, records)
            return {("passed",): left["passed"] - held, ("waiting",): left["waiting"] + held}
        return days_say(group, left, records)
    evaluation = evaluated(project, model)
    policy = left.get("validationPolicy")
    if group == MODEL + "/routing-forecast":
        policy = (published(f"/projects/{project}/models/{model}/results") or {}).get("validationPolicy")
        told = product("routing_forecast").told(json.loads(json.dumps(left)))   # what is missing, and the ways to it, are not said
        says = {(key,): told[key] for key in told if key not in ("stored", "field") and not same(left.get(key, ABSENT), told[key])
                and (key in left or key == "notShown")}
        says |= {(name, key): told[name][key] for name in ("stored", "field") for key in told.get(name) or ()
                 if not same(left[name].get(key, ABSENT), told[name][key])}
        if left.get("field") and (policy or {}).get("reason") in LINE_MISSING:
            says = {place: value for place, value in says.items() if place[0] != "field"} | {("field",): None}
        if left["held"] is False:
            load = workload_says(left, right, policy, published(f"/projects/{project}/models/{model}/calibration"))
            return load and says | load
        return says
    if group == MODEL + "/evaluation-charts":
        if not left.get("preview"):
            return {}
        if not evaluation:
            return None
        results = published(f"/projects/{project}/models/{model}/results") or {}
        reason = (results.get("validationPolicy") or {}).get("reason")
        without = reason in LINE_MISSING
        says = {("preview", "notShown"): NOT_SHOWN, ("preview", "noPassLine"): without,
                **({("preview", "fixedReason"): reason} if reason == "normal_label_changed" else {}),
                **({("preview", "automaticPassHeld"): True} if left["preview"].get("automaticPassHeld") is False else {}),
                ("preview", "currentThreshold"): evaluation.ordinary if without else left["preview"]["currentThreshold"]}
        if says["preview", "currentThreshold"] not in evaluation.points:
            says["preview", "sweep"] = "a point at the threshold in use"   # evaluation_charts always counts there
            return says
        for i, threshold in enumerate(evaluation.points):
            point = ("preview", "sweep", i)
            says[(*point, "opened")] = None
            says[(*point, "passCandidateDefects")] = evaluation.missed(0 if without else threshold)
        if without and evaluation.missed(0):
            says["preview", "zeroMissThreshold"] = None   # no threshold finds a defect that the model called good
        return says | held_out_says(right, results, evaluation, without)
    if not policy:
        return {}
    own = policy_says(policy, evaluation)
    if own is None:
        return None
    says = {("validationPolicy", *place): value for place, value in own.items()}
    if group == MODEL + "/results" and ("ordinaryThreshold",) in own:
        # What follows the threshold in force stands apart from what was measured. It is .6 on this journey: the same counts.
        # A card under a control for the threshold needs the present one at one place at least, so it is asked for here, also where
        # the whole part is missing. What stands beside it: ``at_present``.
        says["validationPolicy", "ordinaryThreshold"], says["settingsForecast", "ordinaryThreshold"] = ABSENT, own["ordinaryThreshold",]
    if left.get("operatingEvidence"):
        says |= pass_rule_says(left["operatingEvidence"], ("operatingEvidence",))
        if left["operatingEvidence"]["status"] == "open":
            says |= {("operatingEvidence", "status"): "held", ("operatingEvidence", "verified"): False,
                     ("operatingEvidence", "reason"): re.compile("[a-z_]+")}
        says |= {("operatingEvidence", "additionalZeroMissDefectsNeeded"): None, ("operatingEvidence", "notShown"): NOT_SHOWN}
        if policy["reason"] in LINE_MISSING:
            says |= {("operatingEvidence", key): None for key in ("independentMisses", "validationMisses", "caught")}
    return says


def evaluated(project, model=None):
    return Evaluation(project, model or (published(f"/projects/{project}") or {}).get("activeModelId"))


# ---------- the figures among the additions, counted from the published photos

def model_of(now, url):
    """(project, model) that a figure is about: of the address, or of the line of the list that it stands in."""
    project, _, rest = url.removeprefix("/api/v2/projects/").partition("/")
    return project, rest.split("/")[1] if rest.startswith("models/") else next((one["id"] for one in now if "metrics" in one), None)


def own_policy(project, model):
    """What this release says of the policy of a model (``policy_says``). Empty: it cannot be told here."""
    policy = (published(f"/projects/{project}/models/{model}/results") or {}).get("validationPolicy")
    return (policy and policy_says(policy, evaluated(project, model))) or {}


def own_counts(project, model):
    """What this release counts on the validation photos of a model. None: it cannot be counted here."""
    return own_policy(project, model).get(("counts",))


def called_good(split=None):
    """How many defects the model called good, however the photo was routed (``misclassifiedDefects``). On the validation photos
    it is counted again; of test photos the published version kept no list, so there it is at least what was missed."""
    def rule(value, was, now, url):
        facts, evaluation = now[0], evaluated(*model_of(now, url))
        if (split or facts.get("split")) == "val" and evaluation:
            return type(value) is int and value == evaluation.missed(0)
        if facts.get("missed") is None:
            return value is None
        most = next((facts[key] for key in ("defects", "total") if type(facts.get(key)) is int), None)
        # Where nobody says how many were compared, no miss among them is told.
        return count(value) and facts["missed"] <= value and (value <= most if most is not None else value > 0)
    return rule


def counted_again(key):
    """A count of the validation photos (Evaluation.counts), None where the photos are not known."""
    def rule(value, was, now, url):
        counts = own_counts(*model_of(now, url))
        return type(value) is int and value == counts[key] if counts else value is None
    return rule


def missed_when_chosen(value, was, now, url):
    """``selectionMissed``: beside figures of test photos, the misses among the validation photos. None: there are none."""
    counts = own_counts(*model_of(now, url)) if now[0].get("split") == "test" else None
    return value == (counts["missed"] or None if counts else None) and type(value) is not bool


def known_misses(value, was, now, url):
    """designation.known_misses: the highest count that any record of the model gives. Every one of them stands in the same answer."""
    named = dict(missed="missed", heldMissed="missed", validationMissed="missed", misclassifiedDefects="misclassifiedDefects",
                 validationMisclassifiedDefects="misclassifiedDefects", missedLocations="missedLocations", selectionMissed="selectionMissed")
    found = dict(missed=0, misclassifiedDefects=0, missedLocations=0)

    def read(one):
        for key, inner in one.items() if isinstance(one, dict) else ():
            if key in named and type(inner) is int:
                found[named[key]] = max(found.get(named[key], 0), inner)
            read(inner)
        for inner in one if isinstance(one, list) else ():
            read(inner)

    read({key: one for key, one in now[-1].items() if not key.startswith("current") and key != "candidateMisses"})
    found["missed"] = max(found["missed"], found.get("selectionMissed", 0))   # the misses among the photos that the model was chosen by
    return isinstance(value, dict) and same(value, found)


def results_of(now, url):
    """The published evaluation of the model that a place speaks of."""
    project, model = model_of(now, url)
    return (published(f"/projects/{project}/models/{model}/results") if model else None) or {}


def usable(value, was, now, url):
    """What the evaluation says of the model: the answer that the product gives (model_use.from_evaluation) to the published
    evaluation of this model, read with the policy of this release. No cell of the card is its own witness. On the validation
    photos every one is counted again. Of a test the published version kept the calls and not how sure each of them was, so there
    each cell has to lie inside what the calls leave open (``spread``), and ``cards_agree`` holds it against the page of the results."""
    if value is None:
        return True
    if not isinstance(value, dict):
        return False
    project, _ = place = model_of(now, url)
    result, told = json.loads(json.dumps(results_of(now, url))), dict(value, **{key: value.get(key) for key in FIGURES})
    policy = result.get("validationPolicy") or {}
    says = (policy and policy_says(policy, evaluated(*place))) or {}
    for (*outer, key), one in says.items():
        inner = at(policy, outer)
        if isinstance(inner, dict):
            inner.pop(key, None) if one is ABSENT else inner.update({key: one})
    split = result.get("split")
    if not split:   # the evaluation is known from the list of the models alone
        split = next((side for side in ("test", "val") if (was.get("metrics") or {}).get(side)), None)
        result["split"] = split
    facts = dict(result.get("evaluationFacts") or {})
    if facts.get("split", split) != split:
        return False
    listed = (was.get("metrics") or {}).get(split) or {}
    known = [one["missed"] for one in (facts, listed) if type(one.get("missed")) is int]
    if known:   # two records of the same photos: the one that knows of more misses holds
        facts["missed"] = max(known)
    # Rule 5: how many good photos and defects there were is counted from the published table of the calls, from the journey's own
    # photos and, on the validation photos, by the policy. No summary takes the place of what was counted: neither that of the
    # evaluation nor that of the list of the models. Where two of them differ nothing is said by any.
    without = policy["noPassLine"] = without_a_line(was, now, url)
    evaluation, recount = evaluated(*place), says.get(("counts",)) if split == "val" else None
    counted_ = tested(result, evaluation, without), cohort(project, split, evaluation.normal)
    sums = *counted_, facts, listed, recount or {}
    if any(len({one[key] for one in sums if type(one.get(key)) is int}) > 1 for key in ("good", "defects", "total")):
        return False
    result.update(evaluationFacts=facts, validationPolicy=policy)
    if recount:   # the same evaluation has a table of its calls: the photos counted again have to lie inside what it leaves open
        open_, due = spread(result, evaluation, policy, without), cells_of(recount)
        if any(not least <= due[key] <= most for key, (least, most) in open_.items()):
            return False
    else:
        # Without the calls, or without the misses that the published evaluation had, no number of the card is taken. Where a card
        # has fewer misses or photos than that evaluation, the product itself gives no figures (model_use.from_evaluation).
        cells, open_ = told.get("cells"), spread(result, evaluation, policy, without)
        misses = counted_[0].get("missed", facts.get("missed"))
        if open_ and misses is not None and isinstance(cells, dict) and all(
                type(cells.get(key)) is int and least <= cells[key] <= most for key, (least, most) in open_.items()):
            policy[{"test": "testCounts", "val": "counts"}.get(split, "")] = dict(
                {key: counted_[0][key] for key in ("good", "defects", "total")}, missed=cells["defectPassed"], rejected=cells["goodRejected"],
                reviewGood=cells["goodReview"], review=cells["goodReview"] + cells["defectReview"])
    task = (published(f"/projects/{project}") or {}).get("task") or "classification"
    said = [product("model_use").from_evaluation(dict(task=task), one, {}, [], False) for one in (result, without_figures(result))]
    return any(one is not None and same({**value, **{key: one.get(key) for key in ADVICE if key in value and text_of_advice(value)}}, one) for one in said)


FIGURES = ("good", "defects", "missed", "review", "total")
ADVICE = ("action", "step", "shortLabel")


def text_of_advice(value):
    """What a person can do next depends on the photos that the project has today and on the files that lie on the server
    (pass_line.helps). No function gives it to a caller outside of the server, so of it only the form is asked."""
    return text(value.get("action")) and (value.get("shortLabel") is None or text(value["shortLabel"])) and (
        value.get("step") in (None, *STEPS))


STEPS = ("photos", "settings", "advanced", "install", "misses", "inspect", "records", "evaluate")   # model_use.ModelUse.step


def without_figures(result):
    """The evaluation as a release reads it that did not count these photos again."""
    policy = {key: value for key, value in result["validationPolicy"].items() if key not in ("testCounts", "counts")}
    return dict(result, validationPolicy=policy)


def tested(result, evaluation, without):
    """What the published table of the calls proves of an evaluation: its good photos and its defects, and of a model without a
    pass line the defects that it called good (verdict.called_good_counts)."""
    matrix, normal = result.get("confusion") or {}, evaluation.normal
    labels = matrix.get("labels") or []
    if not (labels and normal and matrix.get("cells")):
        return {}
    rows = [(truth, name, 1.) for truth, row in zip(labels, matrix["cells"]) for n, name in zip(row, labels) for _ in range(n)]
    counts = product("verdict").called_good_counts(rows, normal, evaluation.ordinary)
    return {**counts} if without else {key: counts[key] for key in ("good", "defects", "total")}


def spread(result, evaluation, policy, without):
    """{cell of the card: (the least, the most)} that the published calls of an evaluation leave open. A photo that was called the
    other way is one of the mistakes, with how sure the model was, so what became of it is known where the line is
    (verdict.verdict). Of a right call nothing says how sure it was: that photo was taken as it was called, or waits for a person.
    Without a pass line every defect that was called good is missed (verdict.called_good_counts)."""
    if not tested(result, evaluation, without):
        return {}
    matrix, normal, called = result["confusion"], evaluation.normal, Counter()
    for truth, row in zip(matrix["labels"], matrix["cells"]):
        for name, n in zip(matrix["labels"], row):
            called[truth in normal, name in normal] += n

    def past(good, line):
        """How many of the photos that were called the other way reached the line: (at least, at most)."""
        sure = [one.get("confidence") for one in result.get("mistakes") or () if (one["truth"] in normal) is good and (one["prediction"] in normal) is not good]
        if len(sure) != called[good, not good] or not all(type(one) in (int, float) for one in sure):
            return 0, called[good, not good]
        return sum(one >= (1 if line is None else line) for one in sure), sum(line is None or one >= line for one in sure)

    rejected = past(True, policy.get("effectiveDefectThreshold", evaluation.reject))
    missed = (called[False, True],) * 2 if without else past(False, policy.get("effectiveThreshold"))
    return dict(goodPassed=(0, called[True, True]), goodRejected=rejected, defectPassed=missed, defectRejected=(0, called[False, False]),
                goodReview=(called[True, False] - rejected[1], called[True, True] + called[True, False] - rejected[0]),
                defectReview=(called[False, True] - missed[1], called[False, False] + called[False, True] - missed[0]))


def cells_of(one):
    """The six cells of a card, from the counts of an evaluation (verdict.validation_counts)."""
    return dict(defectPassed=one["missed"], defectReview=one["reviewDefect"], defectRejected=one["defects"] - one["missed"] - one["reviewDefect"],
                goodPassed=one["good"] - one["rejected"] - one["reviewGood"], goodReview=one["reviewGood"], goodRejected=one["rejected"])


def called_wrong(split):
    """``wrong`` in the list of the models: the photos of that split which were called by another name than their own. It is a figure of
    the same evaluation as the cells, so it is counted again from every record of the calls that the published version kept: the table
    of the results, the photos of the chart, and what the list itself counted as right. All of them have to give the one number."""
    def rule(value, was, now, url):
        project, model = model_of(now, url)
        result, figures, evaluation, due = results_of(now, url), now[0], evaluated(project, model), set()
        matrix = result.get("confusion") or {}
        if result.get("split") == split and matrix.get("cells"):
            due.add(sum(n for i, row in enumerate(matrix["cells"]) for k, n in enumerate(row) if i != k))
        if split == "val" and evaluation:
            # A chart without the own name of a photo says only that it is a defect: then the name tells no more than its side.
            due.add(sum(p["truth"] != p["predicted"] if "truth" in p else p["defective"] is (p["predicted"] in evaluation.normal) for p in evaluation.photos))
        if all(type(figures.get(key)) is int for key in ("correct", "total")) and not figures.get("failed"):
            due.add(figures["total"] - figures["correct"])
        if due:
            return type(value) is int and due == {value}
        return value is None or among("total")(value, was, now, url) and value >= (figures.get("misclassifiedDefects") or 0)
    return rule


def page_of(target, urls, url, form=json.loads):
    """An answer of this very stage."""
    i = urls.index(url) if url in urls else None
    return form((target / str(i)).read_bytes()) if i is not None and (target / f"{i}.status").exists() and (target / f"{i}.status").read_text(encoding="utf-8") == "200" else None


def one_moment(target, urls):
    """What several answers of one stage name together they name alike. The settings that a forecast was made for are the ones that the
    project answers with (its ETag), on the page of the results and on the forecast, and the forecast used the newest evaluation of the
    history. A value of the right shape is no agreement."""
    for url in urls:
        if not re.fullmatch(r"/api/v2/projects/[^/]+/models", url) or not (models := page_of(target, urls, url)):
            continue
        project = url.removesuffix("/models")
        file = target / f"{urls.index(project)}.settings" if project in urls else None
        now = file.read_text(encoding="utf-8") if file and file.exists() else None
        for item in models["items"]:
            own = f"{url}/{item['id']}"
            results, forecast = (page_of(target, urls, own + end) or {} for end in ("/results", "/routing-forecast"))
            named_ = [one for one in ((results.get("settingsForecast") or {}).get("settingsRevision"), forecast.get("settingsRevision")) if one is not None]
            if len({*named_, *([now] if named_ and now is not None else [])}) > 1:
                yield f"{grouped(project)} the forecasts of a model and the project do not name the same settings"
            history = page_of(target, urls, own + "/evaluations")
            if history is not None and "evaluationId" in forecast and forecast["evaluationId"] != newest(history):
                yield f"{grouped(own + '/routing-forecast')} does not name the newest evaluation of the history"


def items_by(one, key="id"):
    return {row.get(key): row for row in one.get("items") or ()} if isinstance(one, dict) else {}


def told_twice(page, url):
    """(what it is, one telling, the other) of everything that two pages of one stage say of a project: the card in the list and the
    project itself, the rule of the pass on every page that has it, an inspection in the list and by itself, a photo on both of its lists."""
    project, status = page(url) or {}, page(url + "/operations-status") or {}
    policy = project.get("validationPolicy") or {}
    yield "the project", items_by(page("/api/v2/projects")).get(url.rpartition("/")[2]), project
    yield "the settings", project, page(url + "/review/settings")
    yield "the policy", policy, (page(url + "/review/settings") or {}).get("validationPolicy")
    yield "the rule of the pass", policy.get("passCriterion"), status.get("passCriterion")
    for number, model in items_by(page(url + "/models")).items():
        own = f"{url}/models/{number}"
        result, preview = page(own + "/results") or {}, page(own + "/designation-preview") or {}
        if number == project.get("activeModelId"):
            yield "the policy", policy, result.get("validationPolicy")
            yield "the policy", policy, result.get("operatingEvidence")
            yield "the rule of the pass", status.get("passCriterion"), (result.get("operatingEvidence") or {}).get("passCriterion")
        yield "the rule of the pass", status.get("passCriterion"), preview.get("passCriterion")
        yield "the evaluation of a model", result.get("evaluationFacts"), preview.get("candidate")
        yield "the evaluation of a model", result.get("evaluationFacts"), (model.get("metrics") or {}).get(result.get("split"))
        if "passThreshold" in (preview.get("candidateTraining") or {}) and result:
            yield "the pass line of a model", *(dict(line=one) for one in (preview["candidateTraining"]["passThreshold"], (result.get("validationPolicy") or {}).get("selectedThreshold")))
        yield "the files of an evaluation", result.get("evaluationFiles"), preview.get("candidateEvaluationFiles")
    for number, listed_ in items_by(page(url + "/inspections")).items():
        run = f"{url}/inspections/{number}"
        yield "an inspection", listed_, page(run)
        rows = items_by(page(run + "/rows"))
        for photo_, row in items_by(page(run + "/photos")).items():
            yield "a photo of an inspection", row, rows.get(photo_)
    records = items_by(page(url + "/decisions"), "decisionId")
    for number, row in items_by(page(f"{url}/decision-search?q=.png"), "decisionId").items():
        yield "a decision", records.get(number), row


def said_alike(target, urls):
    """Two pages of one stage that say the same thing say it alike, field by field where both have the field. One of them alone cannot be
    wrong then, and what is measured at every request (``TO_DATE``) is on one page only."""
    kept = {}

    def page(url):
        if url not in kept:
            kept[url] = page_of(target, urls, url)
        return kept[url]

    ready = page(SERVER + "/upgrade-readiness") or {}
    pairs = [("the backups", (page(SERVER + "/admin-summary") or {}).get("backup"), page(SERVER + "/backups")),
             ("the release", *(dict(revision=ready[name]) if name in ready else None for name in ("installedRevision", "runningRevision")))]
    projects = [url for url in urls if re.fullmatch("/api/v2/projects/[^/?]+", url)]
    for url in projects:
        pairs += told_twice(page, url)
    found = {}
    for what, one, other in pairs:
        if isinstance(one, dict) and isinstance(other, dict):
            both = one.keys() & other.keys()
            found.setdefault(what, set()).update(place.rstrip("+-") for place in changes({key: one[key] for key in both}, {key: other[key] for key in both})
                                                 if not place.startswith(".certification.basis"))   # only one page says what the proof is about
    for what, places in found.items():
        if places:
            yield f"two pages say two things of {what} {','.join(sorted(places))}"
    said = (page(SERVER + "/admin-summary") or {}).get("alerts") or {}
    if "copyNotices" in said and not same(said["copyNotices"], sum(len(((page(url + "/operations-status") or {}).get("passCopyIssues") or {}).get("items") or ()) for url in projects)):
        yield f"{SERVER}/admin-summary does not count the copies that the pages of the projects name"
    held = [(page(url + "/disk-usage") or {}).get("bytes") or {} for url in projects]
    used = (page(SERVER + "/disk-usage") or {}).get("bytes") or {}
    if held and all(held) and (other := {key for key in ("photos", "models", "runs", "linePhotos") if key in used and all(key in one for one in held)
                                         and not same(used[key], sum(one[key] for one in held))}):
        yield f"{SERVER}/disk-usage does not have the sum of its projects {','.join(sorted(other))}"


def newest(history):
    return max(history, key=lambda one: one.get("evaluatedAt") or "", default={}).get("id")


def cards_agree(target, urls):
    """The card of a model, on each page that has one, against the counts on the page of its results. These are another answer of the
    same server, with every photo, so they settle what the published calls leave open (``spread``)."""
    def page(url):
        return page_of(target, urls, url)

    for url in urls:
        if not re.fullmatch(r"/api/v2/projects/[^/]+/models", url) or not (models := page(url)):
            continue
        for item in models["items"]:
            own = f"{url}/{item['id']}"
            if own + "/results" not in urls:
                continue
            policy = (page(own + "/results") or {}).get("validationPolicy") or {}
            for place, card in ((url, item.get("modelUse")), (own + "/routing-forecast", (page(own + "/routing-forecast") or {}).get("modelUse"))):
                if not card or card.get("cells") is None:
                    continue
                one = policy.get({"test": "testCounts", "val": "counts"}.get(card.get("split"))) or {}
                if not same(card["cells"], one and cells_of(one)):
                    yield f"{grouped(place)} the card of a model does not have the counts of its results"


def cohort(project, split, normal):
    """The good photos and the defects of a split, counted from the photos that the journey brought and labelled."""
    rows = [row for row in (published(f"/projects/{project}/photos") or {}).get("items", []) if row.get("split") == split and row.get("label")]
    good = sum(row["label"] in normal for row in rows) if normal else 0
    return dict(good=good, defects=len(rows) - good, total=len(rows)) if rows and normal else {}


UNKNOWN_COUNT = either(none, count)


def without_a_line(was, now, url, reasons=LINE_MISSING):
    """Has the model that a place speaks of no pass line? The published version said so in the policy of its results."""
    project, model = model_of(now, url)
    policy = was if "reason" in was and "counts" in was else (
        published(f"/projects/{project}/models/{model}/results") or {}).get("validationPolicy") if model else None
    return (policy or {}).get("reason") in reasons


def only_without_a_line(rule):
    """A field that only a model has whose kind or whose photos gave no pass line. One that is for another good class has none
    of it (classification_gate.policy)."""
    return lambda value, was, now, url: rule(value, was, now, url) if without_a_line(was, now, url, LINE_MISSING[:1]) else quiet(value)


def adds_up(value, was, now, url):
    """verdict.validation_counts of the test photos: every photo once, and the defects are those of the same evaluation."""
    if value is None:
        return True
    facts = now[-1].get("evaluationFacts") or {}
    return (COUNTS(value, was, now, url) and value["good"] + value["defects"] == value["total"]
            and value["review"] == value["reviewGood"] + value["reviewDefect"] and value["rejected"] + value["reviewGood"] <= value["good"]
            and value["missed"] + value["reviewDefect"] <= value["defects"]
            and (facts.get("split") != "test" or value["defects"] == facts["defects"]))


def stored_miscalls(value, was, now, url):
    """``called_good`` of the evaluation that the forecast shows. Where this release says that no misses were measured, there is
    nothing to count either (``no_evaluation``)."""
    stored = now[0]
    if not stored.get("split"):
        return value is None and (stored.get("certification") or {}).get("reason") == "no_evaluation"
    return called_good()(value, was, now, url)


def miscalled_in_validation(value, was, now, url):
    """``called_good`` beside the validation figures of a training. Where its photos cannot be counted here a miss may be told,
    and that there is none may not."""
    return (called_good("val") if evaluated(*model_of(now, url)) else either(none, lambda told, *_: count(told) and told > 0))(value, was, now, url)


def stored_certificate(value, was, now, url):
    """designation.certification: a stored evaluation proves nothing, or its test photos show a defect that was missed."""
    if CRITERION[".certification"](value, was, now, url):
        return True
    stored = now[0]
    return stored.get("split") == "test" and bool(stored.get("missed") or stored.get("misclassifiedDefects") or stored.get("selectionMissed")) and (
        holds(met=exactly(False), cohort=exactly("test"), reason=exactly("missed"), notice=text, basis=either(none, text))(value, was, now, url))


def first_answer(value, was, now, url):
    """What the product said before the first person (operation_trends.initial_verdict): told of a record with a history, and
    only there. A photo of the random sample that waits says nothing (decision_records.undecided_sample)."""
    if not was.get("overrideHistory") or was.get("sorting") or product("decision_records").undecided_sample(was):
        return value is None
    first = product("operation_trends").initial_verdict(json.loads(json.dumps(was)))
    return holds(verdict=exactly(first), reasonDetails=lambda told, *_: isinstance(told, list))(value, was, now, url)


def asks_for_receiver(value, was, now, url):
    """As ``lacks_receiver``, on the page of the operation. The number is held against the queue (``notices_told``)."""
    had = (published(url.removeprefix("/api/v2").replace("/operations-status", "/decision-webhook")) or {}).get("enabled")
    if not (step.startswith("restore-") and had):
        return value is None
    return holds(heldCount=count, message=exactly(RECEIVER_REENTRY))(value, was, now, url)


def copies_told(value, was, now, url):
    """The one copy in a pass folder that no record names: the published version made it, and the operator takes it away after
    the comparison (``set_aside_unlisted_pass``). A restored server has no such folder open yet, and no other project has one."""
    if step != "compare" or model_of(now, url)[0] != journeyed():
        return value is None
    return holds(**dict.fromkeys(("missing", "waiting", "released", "unconfirmed", "unclear", "found", "elsewhere", "foreign", "replaced",
                                  "noted", "folderChanged", "inPassFolder", "warnsPhoto", "passFolderMissing", "moved", "acknowledged"), zero),
                 unlisted=exactly(1), settingsUnreadSince=none, notCompared=none, next=none, items=each(UNLISTED))(
        value, was, now, url) and [one["file"] for one in value["items"]] == [
        json.loads((root / "copy").read_text(encoding="utf-8"))[1] + "/합격"]


# The two warnings about a pass that was taken back, on the operation page and on the photo. Each stands exactly as long as its
# cause does, and the cause is read from the journey's own evidence: the listener, and the files in the folder.
WARNINGS = {"correctionWarning": ("decision_records", "CORRECTION_WARNING"), "passCopyWarning": ("live_copies", "WITHDRAW_WARNING")}


def warning(key):
    module, name = WARNINGS[key]
    return getattr(product(module), name)


def correction_warned(value, was, now, url):
    """decision_records.correction_due: the receiver was told of a pass last, and the record has none any more. A restored server
    knows what the published one told (its ledger is in the backup), and nothing that was told or taken back since."""
    project = model_of(now, url)[0]
    if not (root / "base").exists() or project != journeyed():
        return value is None
    told = {event["decisionId"]: event["verdict"] for event in notices_of(project, notices()) if event.get("decisionId")
            and event.get("type", "decision") == "decision" and (step == "compare" or sender(event) == PUBLISHED)}
    records = (published(f"/projects/{project}/decisions") or {}).get("items", [])
    due = any(told.get(row.get("decisionId")) in PASSES and row["verdict"] not in PASSES for row in records)
    return same(value, warning("correctionWarning") if due else None)


def copy_warned(value, was, now, url):
    """live_copies.WITHDRAW_WARNING: a file of a pass that was taken back lies in the pass folder. The files are counted here."""
    if not (root / "copy").exists() or model_of(now, url)[0] != journeyed():
        return value is None
    run, _ = json.loads((root / "copy").read_text(encoding="utf-8"))
    ended = {f"{row['id']}-{row['name']}" for row in (published(run + "/photos") or {}).get("items", []) if not passed(row)}
    return same(value, warning("passCopyWarning") if any(file.name in ended for file in (root / "line/out").glob("*/합격/*")) else None)


def corrected(identifier):
    """Has the receiver been told that this photo is no pass any more? The last thing that it was told of it says so."""
    told = [event["verdict"] for event in notices() if event.get("decisionId") == identifier and event.get("type", "decision") == "decision"]
    return bool(told) and told[-1] not in PASSES


def warned_until_told(row, settled, arrived):
    """What a photo whose pass was taken back says of its correction: the warning until the receiver has it, and nothing at the
    first reading after that. ``settled``: before the reading the receiver had it and the queue was empty. ``arrived``: after it.
    Between the two the answer can be either. The file of the copy was put aside before, so no warning speaks of one."""
    sentence = warning("correctionWarning")
    if not arrived or not settled and same(row.get("correctionWarning", ABSENT), sentence):
        return dict(correctionWarning=sentence)
    return {}


def no_warning_left(base, sample, runs):
    """The receiver has every correction (the queue is empty): neither warning stands on any page of the sample that can show one."""
    for path, answers in ((base + "/operations-status", [sample["status"]]), *((run, [sample["runs"][run]["view"]]) for run in runs),
                          *((run + "/photos", sample["runs"][run]["page"]["items"]) for run in runs)):
        for key in WARNINGS:
            for _ in range(sum(one.get(key) is not None for one in answers)):
                yield f"{key} still stands on {grouped('/api/v2' + path)} although the receiver has every correction"


def split_shares(value, *_):
    """training_options.validate: the shares of training, validation and test. The first two have photos, and they make one."""
    return (isinstance(value, list) and len(value) == 3 and all(number(one) and one <= 1 for one in value)
            and min(value[:2]) > 0 and math.isclose(sum(value), 1))


def outlook_told(value, was, now, url):
    """splits.held_out_outlook: how the photos of a coming training are shared. The defects are all of them."""
    whole = holds(ratios=split_shares,
                  **dict.fromkeys(("trainPhotos", "trainDefects", "validationDefects", "testDefects"), count))
    return value is None or holds(changeable=flag, defects=count, enough=none, minimum=none, need=none, notice=none,
                                  notShown=exactly(NOT_SHOWN), now=whole)(value, was, now, url) and (
        value["defects"] == sum(value["now"][key] for key in ("trainDefects", "validationDefects", "testDefects")))


def sample_told(value, was, now, url):
    """evaluation_sample: the photos that the coming evaluation is made on. Its defects are those of the same part in the outlook."""
    outlook = ((now[0].get("heldOutOutlook") or {}).get("now") or {}) if value else {}
    return value is None or holds(split=exactly("val", "test"), good=count, defects=count, minimum=exactly(5), passMinimum=none)(value, was, now, url) and (
        value["defects"] == outlook.get({"val": "validationDefects", "test": "testDefects"}[value["split"]], value["defects"]))


def reuse_told(value, was, now, url):
    """acceleration.SessionReuse: nothing is counted before the check of the first start, and no answer may differ."""
    return holds(state=exactly("reused", "insufficient", "unchecked", "checking", "always_fresh", "not_shown"), refused=each(text),
                 photos=count, defects=count, goods=count, differing=zero, checkedAt=either(none, moment))(value, was, now, url) and (
        value["defects"] + value["goods"] <= value["photos"] and (value["state"] != "reused" or 0 not in (value["defects"], value["goods"]))
        and (value["state"] != "unchecked" or value["photos"] == 0 and value["checkedAt"] is None))


def photo_address(value, was, now, url):
    """explanations: the map of this photo is told on demand, at its own address."""
    return value in (None, f"{url.rpartition('/')[0]}/photos/{was['id']}/explanation")


def explained_at(value, was, now, url):
    """explanations.result_photos: the address of the map of this photo and this model."""
    return value == f"{url.rpartition('/')[0]}/explanations/photos/{was['photoId']}"


def original_of(value, was, now, url):
    """photo_tiles: the digest of the photo as it lies in the input folder."""
    project, run, photo = re.fullmatch("/api/v2/projects/([^/]+)/inspections/([^/]+)/photos/([^/]+)/view", url).groups()
    rows = (published(f"/projects/{project}/inspections/{run}/photos") or {}).get("items", [])
    name = next((row["name"] for row in rows if str(row["id"]) == photo), None)
    return name is not None and value in {hashlib.sha256(file.read_bytes()).hexdigest() for file in (root / "line").rglob(name)}


def files_of(key, rule):
    """One entry for each folder of the list ``key`` of the same answer, under its name."""
    return lambda value, was, now, url: isinstance(value, dict) and sorted(value) == sorted(was[key]) and all(map(rule, value.values()))


def lacks_receiver(value, was, now, url):
    """A backup holds no address: a restored project whose receiver was registered asks for it again, and no other one does."""
    return type(value) is bool and value is (step.startswith("restore-") and bool(was.get("enabled")))


RECEIVER_REENTRY = "판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오."   # operations_status
UNCONFIRMED = ("이전 버전에서 등록한 판정별 복사 폴더입니다. 공유 폴더가 연결되어 있는지 확인한 뒤 '복사 폴더 확인'을 누르십시오. "
               "확인하기 전에는 이 폴더에 사본을 새로 넣지 않습니다.")   # inspection_folders.MARK_ISSUES
UNLISTED = holds(state=exactly("unlisted"), inPassFolder=exactly(False), warnsPhoto=exactly(False), run=exactly(""), publication=exactly(""), photoId=zero, folderChanged=exactly(False),
                 finding=count, place=exactly("합격"), **dict.fromkeys(("at", "file", "folder"), text),
                 **dict.fromkeys(("cause", "name", "other", "path", "reason", "target"), none))
COUNTS = holds(**dict.fromkeys(("total", "good", "defects", "missed", "rejected", "review", "reviewGood", "reviewDefect"), count))


def human_passes(value, was, now, url):
    """seen_values.PassViews: this journey decides without a screen, so nobody knows how large a passed photo was shown. Each
    pass of a person is one of these: the published passes without those that nobody had given."""
    records = Records(model_of(now, url)[0])
    held = held_between(url, records) if records.complete and "start=" in url else None
    return holds(withoutEnlargement=zero, unknownScale=count)(value, was, now, url) and (
        value["unknownScale"] <= was["passed"] if held is None else value["unknownScale"] == was["passed"] - held)


def held_between(url, records):
    """The photos passed without a person in the period that a summary was asked for."""
    start, end = (datetime.fromisoformat(time) for time in re.findall(r"(?:start|end)=([^&]+)", url))
    return sum(start <= records.time(*photo) < end for photo in records.held())


def mistake_kind(value, was, now, url):
    """missed_evidence: which of the two mistakes it is follows from the names of the mistake and the good ones."""
    normal = evaluated(*model_of(now, url)).normal
    if not normal:
        return value in ("missed", "falseAlarm")
    good = was["truth"] in normal, was["prediction"] in normal
    return value == {(False, True): "missed", (True, False): "falseAlarm"}.get(good, "other")


def without_pass_line(value, was, now, url):
    """decision_reasons.never_opens: only of a photo that a model without a pass line judged."""
    project, run = re.match("/api/v2/projects/([^/]+)/inspections/([^/]+)/", url).groups()
    model = (published(f"/projects/{project}/inspections/{run}") or {}).get("modelId")
    policy = (published(f"/projects/{project}/models/{model}/results") or {}).get("validationPolicy") or {}
    return value is None or value == LINE_MISSING[0] == policy.get("reason", LINE_MISSING[0])


def rejected_before(value, was, now, url):
    """inspection.attach_earlier: somebody rejected the photo once, also if that was taken back. The published history says so."""
    project, run = re.match("/api/v2/projects/([^/]+)/inspections/([^/]+)/", url).groups()
    record = next((row for row in (published(f"/projects/{project}/decisions") or {}).get("items", [])
                   if row.get("decisionId") == f"{run}-{was['id']}"), {})
    if was["decision"] == "NG" or any(NG in (one.get("decision"), one.get("previous")) for one in record.get("overrideHistory") or [] for NG in ("NG", "불합격")):
        return value is True
    return type(value) is bool and (not value or (was["decisionRevision"] or 0) > 0)


def content_of(value, was, now, url):
    """The digest of a photo in an export is the one that the published list of the photos gave, where it gave one."""
    project = re.match("/api/v2/projects/([^/]+)/", url)
    rows = (published(f"/projects/{project[1]}/photos") or {}).get("items", []) if project else []
    known = next((row.get("photoVersion") for row in rows if row["id"] == was.get("photoId")), None)
    return digits(64)(value) and known in (None, value)


def among(key):
    """A count of some of the photos that ``key`` of the same figures counts."""
    return lambda value, was, now, url: value is None or count(value) and type(now[0].get(key)) is int and value <= now[0][key]


def of_other_models(value, was, now, url):
    """drift: the photos of the day in inspections of another model than the one in use. An installation whose inspections the
    published version did not list can only be asked for a count."""
    project = model_of(now, url)[0]
    records = Records(project)
    if published(f"/projects/{project}/inspections") is None:
        return count(value)
    return count(value) and value == sum(run["modelId"] != records.model for run, _ in records.photos(day=was["day"]))


def settings_named(value, *_):
    return isinstance(value, str) and re.fullmatch('"[0-9a-f]{64}"', value) is not None


def an_evaluation(value, was, now, url):
    """routing-forecast: the newest evaluation of the history is the one that the published version listed last."""
    listed = published("/projects/{}/models/{}/evaluations".format(*model_of(now, url)))
    if listed is None:
        return value is None or digits(32)(value)
    return value == newest(listed)


def work_parts(url, now):
    """(re-checks, held passes) of the evaluation photos that a forecast counts, None where nothing here tells them.

    The published version told the two apart only while it passed photos: ``passed`` are the passes that wait now, and its
    ``review`` were the re-checks. Of a model that it held it gave one sum. The validation photos of its own chart are then
    counted again without the hold. Of a test it did not keep how sure the model was of a right call, so there the parts are
    those of the card in the same answer (``usable`` holds it to the published calls, ``cards_agree`` to the results)."""
    project, model = model_of(now, url)
    before = published(f"/projects/{project}/models/{model}/routing-forecast") or {}
    was, evaluation, card = before.get("evaluation") or {}, now[0], now[-1].get("modelUse") or {}
    if before.get("held") is False:
        return was["review"], was["passed"]
    counts, cells = own_counts(project, model), card.get("cells")
    if evaluation.get("split") == "val" and counts and counts["total"] == evaluation["photos"]:
        return counts["review"], was["review"] + was["passed"] - counts["review"]
    if cells and card.get("split") == evaluation.get("split") and sum(cells.values()) == evaluation["photos"]:
        return cells["goodReview"] + cells["defectReview"], cells["goodPassed"] + cells["defectPassed"]
    return None


def work_part(key):
    """``modelReview`` or ``heldPasses`` of the forecast: together they are every photo that the published version passed or
    sent to a person, and each is the part that ``work_parts`` finds. Both or neither, and neither only where nothing tells them."""
    names = "modelReview", "heldPasses"

    def rule(value, was, now, url):
        told, parts = [now[0].get(name) for name in names], work_parts(url, now)
        if told == [None, None]:
            return parts is None
        return (all(count(one) for one in told) and same(value, now[0][key]) and sum(told) == was["review"] + was["passed"]
                and parts in (None, tuple(told)))
    return rule


def at_present(value, was, now, url):
    """results: what the threshold in force gives. Nobody sets one on this journey, so these are the measured counts."""
    # ``now`` has the published words again where ``release_says`` asked for its own: whether a line is missing is told by that.
    policy, says = now[0]["validationPolicy"], own_policy(*model_of(now, url))
    counts = says.get(("counts",))
    return (says.get(("noPassLine",)) is True and counts is not None and value.keys() == {"settingsRevision", "ordinaryThreshold", "counts", "testCounts"}
            and settings_named(value["settingsRevision"]) and same(value["ordinaryThreshold"], .6)
            and same(value["counts"], counts) and same(value["testCounts"], policy.get("testCounts")))


def board_order(labels):
    """The kinds as the published board showed them, a number key for each place (label_order.shown_before)."""
    return product("label_order").shown_before(labels)


def listed_once(key):
    """As many as the list ``key`` of the earlier answer has."""
    return lambda value, was, *_: type(value) is int and value == len(was[key])


ANOMALY_MISSING = ("양품 사진으로 이상 영역 찾기는 이 서버에 학습 환경이나 사전 학습 파일이 없어 사용할 수 없습니다. "
                   "관리자가 GPU(CUDA) 서버에 이상 영역 학습 환경과 사전 학습 파일을 설치해야 합니다.")
VALIDATION = {".normalLabelChanged": lambda value, was, *_: value is (was["reason"] == LINE_MISSING[1]), ".remedy": only_without_a_line(exactly("fast_classifier")),
              ".passLine": only_without_a_line(holds(cause=exactly("training_photos", "model_kind"), retrain=flag, advice=text)),
              ".testCounts": adds_up, **within(".passCriterion", CRITERION)}
PROJECT_VIEW = {".lastTraining.speed": exactly("fast", None), ".modelFilesChangedAt": none, **within(".validationPolicy", VALIDATION)}
DECISION = {".firstAnswer": first_answer, **dict.fromkeys((".handled", ".handoutStop", ".inspectionDeleted", ".partCheck", ".rebuiltAt",
                             ".recordedVerdict", ".rejectSample", ".secondOpinionBasis", ".sourceDecisionChanged", ".verdictTimeUnknown"), quiet)}
DECISION_FILE = {".당시 판정": quiet, ".지금 합격으로 내보내지 않는 이유": quiet, ".첫 확인자의 이름과 의견 표시 여부": quiet,
                 ".부품 직접 확인": quiet, ".삭제한 검사": quiet, ".시각(UTC)": like("시각"), ".모델 생성 시각(UTC)": like("모델 생성 시각")}
PHOTO_ROW = {**dict.fromkeys((".disputedDecision", ".disputedOpinion", ".ownEarlierVerdict", ".settlement", ".returnedFor", ".recordedVerdict",
                              ".handoutStop"), none),
             ".passHoldReason": without_pass_line, ".rejectedBefore": rejected_before,
             ".undoneToRecheck": lambda value, was, *_: value is None or value is True and was["decision"] is None and (was["decisionRevision"] or 0) >= 2,
             ".undoRecords": lambda value, was, *_: value == ("undo" if was["decision"] else None), ".explanationUrl": photo_address}
FACTS = {".misclassifiedDefects": called_good(), ".selectionMissed": missed_when_chosen}
BACKUP = {".alertAfterSeconds": UNKNOWN_COUNT, ".intervalSeconds": UNKNOWN_COUNT, ".lastArchive": either(none, text),
          ".lastArchiveSha256": either(none, digits(64)), ".lastSuccessAhead": exactly(False), ".lastTriggerAt": either(none, moment),
          ".lastWarnings": quiet, ".running": exactly(False), ".sameFileSystem": either(none, flag), ".scheduledCutAt": none,
          ".scheduledFailureReason": none, ".upgradeKeep": exactly(3),
          ".files": holds(count=count, bytes=count, keptCount=count, keptBytes=count, nextFits=either(none, flag),
                          upgradesToRemove=quiet, withoutRecord=quiet, damaged=quiet)}
NOTED = either(none, holds(status=exactly("noted"), canReevaluate=flag, evaluatedAt=either(none, moment), notedAt=moment, reevaluatedAt=none))
CATALOGUE = {".models[].fromNothing": none, ".models[].passLineNotice": none, ".models[].patienceWithWeights": none,
             ".searchRefusal": none}
ADDED = {
    CAPABILITIES: {".automaticPass": holds(offered=exactly(False), message=exactly(PASS_CLOSED)),
                   ".line": holds(offered=exactly(False), message=exactly(LINE_CLOSED)),
                   ".unavailableTasks.anomaly": exactly(ANOMALY_MISSING)},
    HOME: {".places": listed_once("items"), ".stoppedProjects": quiet, ".uncounted": quiet,
           **dict.fromkeys((".items[]" + name for name in (".automaticPassUnknown", ".copyFolderHold", ".currentEvaluation", ".ledgerLoss",
                                                           ".trainingHold", ".waitsToStore", ".watchBehind")), quiet),
           ".items[].readAt": either(none, moment),   # figures of a moment ago, while the files of the project are busy
           **within(".items[].passCriterion", {**CRITERION, ".exceptionAvailable": none, ".exceptionNotice": none})},
    "/api/v2/projects": {".stoppedProjects": quiet, ".items[].readAt": moment, **within(".items[]", PROJECT_VIEW)},
    PROJECT: {".defaultReviewThreshold": like("reviewThreshold"), **PROJECT_VIEW},
    PROJECT + "/review/settings": {".partCheckAllowed": exactly(True), ".secondCheckBlind": exactly(True), **within(".validationPolicy", VALIDATION)},
    # On Today, by project: only there, and only while a project is busy.
    PROJECT + "/review": {".readAt": lambda value, *_: isinstance(value, dict) and bool(value) and all(map(moment, value.values()))},
    PROJECT + "/decisions": {**within(".items[]", DECISION), **within(".items[]", DECISION_FILE)},
    PROJECT + "/decision-search": {**within(".items[]", DECISION), **within(".items[]", DECISION_FILE)},
    PROJECT + "/decision-summary": {".humanPasses": human_passes, ".quick": zero, ".uncounted": zero, ".uncountedRecords": quiet,
                                    ".unreadable": quiet, ".unreadableFailed": quiet, ".unreadableLines": quiet},
    PROJECT + "/decision-webhook": {".reentryRequired": lacks_receiver},
    PROJECT + "/disk-usage": {".bytes.linePhotos": zero, ".unavailableProjects": zero},
    PROJECT + "/drift": {".generatedAt": moment, ".since": either(none, lambda value, was, *_: value <= str(max(today()))),
                         ".timeZone": lambda value, *_: value == (os.environ.get("MV_TIMEZONE") or "UTC"),
                         ".days[].otherModels": either(none, of_other_models), ".days[].unreadableRecords": zero, ".days[].reviewJudged": flag},
    PROJECT + "/enhancement/catalogue": CATALOGUE,
    PROJECT + "/inspection-folders": {
        ".inputMarks": files_of("input", digits(64)), ".outputMarks": files_of("output", digits(64)), ".outputHolds": files_of("output", exactly("unconfirmed")),
        ".inputs": lambda value, was, now, url: each(holds(name=exactly(*was["input"]), path=either(none, text), unreadable=exactly(False),
                                                           training=either(none, flag), output=flag))(value, was, now, url)
                   and [one["name"] for one in value] == was["input"]},
    PROJECT + "/inspections": {".items[].handledCount": zero},
    RUN: {".handledCount": zero, ".ownOutput": either(none, text), ".ownOutputMark": either(none, digits(64)), ".quickDecisionCount": zero},
    RUN + "/photos": within(".items[]", PHOTO_ROW),
    RUN + "/rows": within(".items[]", PHOTO_ROW),
    RUN + "/results.csv": within(".items[]", {".당시 판정": quiet, ".지금 합격으로 내보내지 않는 이유": quiet, ".검토 시각(UTC)": like("검토 시각")}),
    RUN + "/photos/*/view": {".photoContent": original_of, ".region": none},
    PROJECT + "/models": within(".items[]", {
        ".inspectionRefusal": none, ".learningCheckFailed": lambda value, was, *_: value is carries_the_mark(was["id"]), ".recordedMissesLeftOut": either(none, zero), ".modelUse": usable,
        ".metrics.val.misclassifiedDefects": called_good("val"), ".metrics.val.missed": counted_again("missed"), ".metrics.val.wrong": called_wrong("val"),
        ".metrics.test.misclassifiedDefects": called_good("test"), ".metrics.test.wrong": called_wrong("test"),
        ".metrics.test.earlierMissed": like("missed")}),
    MODEL + "/acceleration": {".earlierApproval": quiet, ".inspection.since": either(none, moment),
                              ".sessionReuse": reuse_told},
    MODEL + "/calibration": {".notShown": exactly(NOT_SHOWN)},
    MODEL + "/designation-preview": {
        **within(".candidate", FACTS), **within(".candidateTest", FACTS), **within(".candidateTraining.evaluation", FACTS),
        **dict.fromkeys((".candidateTraining.evaluation" + name for name in (".criterion", ".heldOutDefects", ".leftOut", ".leftOutNames", ".units")), none),
        ".candidateTraining.passThreshold": either(none, number), ".candidateTraining.validationMisclassifiedDefects": miscalled_in_validation,
        ".candidateEvaluationFiles": NOTED, ".candidateHeldOut": quiet, ".candidateMisses": known_misses, ".candidateUnread": exactly(False),
        ".currentUnread": exactly(False), ".inspectionRefusal": none, **within(".passCriterion", CRITERION)},
    # The pass line, the figures of the test photos and why there are none: ``release_says``. The rest of that reason:
    MODEL + "/evaluation-charts": {".preview.testUnavailable": holds(reason=text, rows=count, unmatched=count)},
    MODEL + "/results": {
        **within(".evaluationFacts", FACTS), ".explanationPhotos[].explanationUrl": explained_at, ".mistakes[].kind": mistake_kind, ".evaluationFiles": NOTED,
        **dict.fromkeys((".operatingEvidence" + name for name in (".caughtParts", ".missUnknownRecords", ".missedRecords",
                                                                  ".missedRecordsOfOtherRules")), none),
        ".operatingEvidence.notShown": exactly(NOT_SHOWN), ".operatingEvidence.remedy": VALIDATION[".remedy"], ".operatingEvidence.passLine": VALIDATION[".passLine"],
        **within(".operatingEvidence.passCriterion", CRITERION), **within(".validationPolicy", VALIDATION),
        ".settingsForecast": at_present},
    MODEL + "/routing-forecast": {
        ".settingsRevision": settings_named, ".evaluationId": an_evaluation,
        ".evaluation.modelReview": work_part("modelReview"), ".evaluation.heldPasses": work_part("heldPasses"),
        ".evaluation.reviewUnknown": zero, ".evaluationOrientation": none, ".trainingOrientation": none, ".modelUse": usable, ".remedy": none,
        ".notShown": exactly(NOT_SHOWN), ".stored.certification": stored_certificate, ".stored.leftOut": none, ".stored.units": none,
        ".stored.misclassifiedDefects": stored_miscalls,
        ".progress": either(none, holds(conditions=quiet, target=number, fieldBase=none, fieldMissed=zero, pace=none, opened=none,
                                        openedUnavailable=none, notShown=exactly(NOT_SHOWN)))},
    MODEL + "/timing": {".recentInspections": each(holds(photos=count, seconds=number, secondsPerPhoto=number, trial=flag))},
    PROJECT + "/operation-trends": {".deletedPhotos": zero, ".hold.earlier": quiet, ".days[].yieldHigh": either(none, number),
                                    ".days[].candidates": count, ".totals.candidates": count, ".totals.yieldHigh": either(none, number)},
    PROJECT + "/operations-status": {
        **dict.fromkeys((".afterUpgrade", ".backgroundFailures", ".backupScheduleOff", ".copyQuestions", ".dailyRejections", ".displacedRejects",
                         ".exceptionWithdrawal", ".fieldEvidenceRecount", ".heldNotices", ".inspectionFallback", ".ledgerLoss", ".lineCommissioning",
                         ".minimumReset", ".missTargetReset", ".modelFilesChangedAt", ".passesChanged", ".restoredPasses", ".returnedInheritedDecisions",
                         ".secondCheckWithoutAccounts", ".singlePersonLinePasses", ".stopped", ".trainingHold", ".unlinkedRejects", ".unmatchedPasses",
                         ".unreadNotices", ".upgradedLinePasses", ".waitingInspections", ".withdrawnLinePasses",
                         ".legacyHistoryHeld", ".upgradedPassCopies"), quiet),
        ".receiverReentry": asks_for_receiver, ".passCopyIssues": copies_told,
        ".correctionWarning": correction_warned, ".passCopyWarning": copy_warned,
        ".disputedMissCount": either(none, zero), ".omittedInspectionCount": zero, ".pendingInheritedReturns": either(none, zero),
        ".watchBehindLimitSeconds": lambda value, *_: same(value, product("watch_progress").DEFAULT_LIMIT),
        **within(".passCriterion", {**CRITERION, ".exceptionAvailable": exactly(False, None), ".exceptionNotice": exception_told})},
    PROJECT + "/photos/*": {   # /photos/counts
        ".counts.importedLabels": quiet,
        ".counts.labelOrder": lambda value, was, *_: value == board_order(was["labels"])},
    PROJECT + "/report-jobs/*": {".issuedAt": either(none, moment)},
    PROJECT + "/training/catalogue": {
        ".searchRefusal": none, ".models[].passLineNotice": either(none, text),
        ".models[].patienceWithWeights": patience_with_weights,
        ".models[].fromNothing": either(none, holds(**dict.fromkeys(("batchSize", "labels", "minimumSteps", "photos", "rounds"), count))),
        ".models[].defaults.splitRatios": split_shares, ".models[].ranges.splitRatios": exactly([0, 1])},
    PROJECT + "/training/estimate": {
        ".conflictingDuplicates": none, ".passLineNotice": either(none, text), ".heldOutOutlook": outlook_told,
        ".designationBlocker": either(none, holds(code=exactly("pretrained_required"), message=text, howToRegister=text)),
        ".evaluationSample": sample_told,
        ".fromNothing": either(none, holds(reason=exactly("file_missing"), model=text,
                                           **dict.fromkeys(("photos", "batchSize", "rounds", "steps", "minimumSteps"), count))),
        ".largePhotos": either(none, holds(**dict.fromkeys(("photos", "medianWidth", "medianHeight", "tilesPerPhoto"), count), warning=none,
                                           **dict.fromkeys(("trainingSecondsLow", "trainingSecondsHigh", "inspectionSecondsPerPhotoLow",
                                                            "inspectionSecondsPerPhotoHigh"), number))),
        ".singleReason": lambda value, was, now, *_: value == ("from_nothing" if now[0].get("fromNothing") else None)},
    PROJECT + "/trainings": {".items[].speed": exactly("fast", None)},
    PROJECT + "/label-drafts/engines": {".outline.device": either(none, text), ".similar.device": either(none, text)},
    SERVER + "/admin-summary": {
        ".alerts.copiesWaiting": quiet, ".alerts.copyFolders": quiet, ".alerts.copyNotices": count, ".alerts.heldNotices": zero,
        ".alerts.projectIdsByAlert": lambda value, *_: isinstance(value, dict),   # counted against its own lists (``miscounted``)
        ".alerts.stoppedProjects": zero, ".storage.copyQuestions": quiet, ".users.proxyClientAddressMissing": exactly(False),
        ".writeRestriction": exactly(*MEASURED, "unknown"),   # held against the service (``restriction_told``)
        **within(".backup", BACKUP)},
    SERVER + "/backups": BACKUP,
    SERVER + "/disk-usage": {".afterUpgrade": either(none, text), ".bytes.linePhotos": zero},
    SERVER + "/inspection-folders": {
        ".allowedFolders": each(holds(id=either(none, text), path=text, fixed=flag, pending=exactly(False), addedBy=either(none, text),
                                      addedAt=either(none, moment), writable=flag, issue=none)),
        ".changeable": exactly(True), ".grantsReview": quiet, ".items[].issues.output": exactly(UNCONFIRMED),
        ".items[].outputDirectory": either(none, digits(24)), ".items[].outputMark": exactly("unconfirmed")},
}


# An addition that this release says only where there is something to say. Every other one is in every answer of this release.
SOMETIMES = {".firstAnswer", ".handoutStop", ".kind", ".readAt", ".recordedVerdict", ".rejectSample", ".testCounts", ".undoneToRecheck", ".passLineNotice",
             ".fromNothing"}
# The same of one page only: a detector that waits has it (``catalogue_says`` asks for it there), and no other model.
SOMETIMES_ON = {PROJECT + "/training/catalogue": {".models[].patienceWithWeights"}}


def lacking(group, left, right):
    """The additions (``ADDED``) that this release did not make. A page that does not say what it always says hides it from every rule
    above, which read what is there. Those that belong to a model with an evaluation, or to a record that is told whole, come together:
    one of them brings the others."""
    if step not in CLOSED or not WHOLE:
        return set()
    tree, found = {}, set()
    for place in ADDED.get(re.sub("/report-jobs/[^/]+$", "/report-jobs/*", group.partition("?")[0]), {}):
        if place.isascii():   # a column of a file has the name that a person reads (``new_columns``)
            above, _, name = place.rpartition(".")
            tree.setdefault(above, set()).add("." + name)

    def at_place(one, other, way, names, path):
        if isinstance(one, list) and isinstance(other, list):
            for a, b in zip(one, other):
                at_place(a, b, way, names, path)
        elif isinstance(one, dict) and isinstance(other, dict):
            if way:
                if way[0] in one and way[0] in other:
                    at_place(one[way[0]], other[way[0]], way[1:], names, path)
                return
            new = {name for name in names if name[1:] not in one}
            here = {name for name in new if name[1:] in other}
            due = {name for name in new - SOMETIMES if path + name not in SOMETIMES_ON.get(group.partition("?")[0], ())}
            if here & due or not due & TOGETHER_WITH.get((group.partition("?")[0], path), set()):
                found.update(f"{path}{name}" for name in due - here)
    for above, names in tree.items():
        at_place(left, right, [part for part in above.replace("[]", "").split(".") if part], names, above)
    return found


# {(a page, a place on it): the additions there that come together or not at all}: a model without an evaluation has none of them.
TOGETHER_WITH = {
    (PROJECT + "/models", ".items[].metrics.val"): {".misclassifiedDefects", ".missed", ".wrong"},
    (PROJECT + "/models", ".items[].metrics.test"): {".misclassifiedDefects", ".wrong", ".earlierMissed"},
    (MODEL + "/results", ""): {".evaluationFiles", ".settingsForecast"},
    (MODEL + "/results", ".operatingEvidence"): {".missedRecords", ".passLine", ".notShown", ".remedy"},
    (PROJECT + "/photos/*", ".counts"): {".importedLabels", ".labelOrder"},
    (PROJECT + "/decisions", ".items[]"): {".handled", ".partCheck"},
    (PROJECT + "/decision-search", ".items[]"): {".handled", ".partCheck"},
}


def new_columns(group, before, after):
    """The columns of a CSV file that no rule names."""
    old, new = ({*next(csv.reader(io.StringIO(blob.decode("utf-8-sig"), newline="")), [])} for blob in (before, after))
    return {f"{named(name)}+" for name in new - old if step not in CLOSED or f".items[].{named(name)}" not in ADDED.get(group, {})}


def unnamed(group, url, left, right):
    """{place: what it holds} of the additions that no rule names, or that do not hold what the rule asks for. Only an update
    and a restore after it may add anything."""
    rules = ADDED.get(re.sub("/report-jobs/[^/]+$", "/report-jobs/*", group.partition("?")[0]), {}) if step in CLOSED else {}
    found = {}
    for place, value, was, now in joined(left, right):
        rule = rules.get(place[:-1])
        try:
            allowed = rule is not None and rule(value, was, now, url)
        except (KeyError, TypeError, ValueError, AttributeError):   # it is not what the rule reads
            allowed = False
        if not allowed:
            found[place] = shape(value) if rule else "no rule names it: " + shape(value)
    for key in WARNINGS:   # asked for also where the answer does not have the key
        if rule := isinstance(right, dict) and key not in right and rules.get("." + key):
            if not rule(None, left, (right,), url):
                found[f".{key}"] = "missing although its cause stands"
    return found


def closed_release(group, url, left, right):
    """The answer without what this release says differently of the published data, and the places where it does not say it.

    What this release has to say is asked of every answer, also of one that agrees with the published version. Only an answer
    that says all of it is let through, and only in these places."""
    says = release_says(group, url, left, right)
    if says is None:
        return right, {".the photos behind it unknown"}
    wrong = {spelt(place) + rest for place, value in says.items() for rest in unequal(value, at(right, place))}
    if wrong:
        return right, wrong
    if group == PROJECT + "/operations-status" and left["lineKeys"] and at(get("/capabilities"), ("line", "offered")) is not False:
        return right, set()   # the keys are missed where the line is offered
    right = json.loads(json.dumps(right))
    for place in says:
        if (old := at(left, place)) is not ABSENT:
            at(right, place[:-1])[place[-1]] = old
        elif isinstance(at(left, place[:-1]), dict) and isinstance(inner := at(right, place[:-1]), dict):
            inner.pop(place[-1], None)   # it has its value: what stays is what no rule names
    return right, set()


def unequal(value, found):
    if isinstance(value, re.Pattern):
        return () if isinstance(found, str) and value.fullmatch(found) else ("",)
    if isinstance(value, float) and type(found) in (int, float):
        return () if close(found, value) else ("",)
    return ("" if rest == "content" else rest for rest in changes(value, found))


def at(answer, place):
    for key in place:
        try:
            answer = answer[key]
        except (KeyError, IndexError, TypeError):
            return ABSENT
    return answer


def spelt(place):
    return "".join("[]" if isinstance(key, int) else "." + named(key) for key in place)


def opens(answer, path=""):
    """The places where an answer shows automatic pass or the line as open, also in a field that the published version did
    not have. These are the words of the product for an open lock (release_gate, designation, home_summary, calibration)."""
    if isinstance(answer, list):
        for item in answer:
            yield from opens(item, path + "[]")
    if not isinstance(answer, dict):
        return
    for key, value in answer.items():
        place = f"{path}.{named(key)}"
        if (key in ("automaticPassHeld", "held", "reviewAllNormal") and value is False
                or key in ("offered", "exceptionEnabled", "verified") and value not in (False, None)
                or key in ("passAuthority", "opened") and value is not None
                or key == "passCriterion" and value and value.get("rule", "held") != "held"
                or key == "operatingEvidence" and value and value.get("status") == "open"):
            yield place
        yield from opens(value, place)


def explained(group, before, after, url=None):
    """The published version drew the place of a decision itself or refused it for this kind of model. Now it is told where the
    map of this photo is, or why there is none. ``url``: the route that was asked."""
    if group != MODEL + "/explanations/photos/*" or step not in CLOSED:
        return False
    new = json.loads(after)
    if before.lstrip()[:1] == b"{" and not isinstance(json.loads(before).get("code"), str) or not isinstance(new.get("available"), bool):
        return False
    if new["available"]:   # explanations.result_heatmap
        return new.get("reasonCode") is None and new.get("mapUrl") == f"{url}/map.png"
    reasons = {*NO_MAP, *NOT_EVALUATED} if before.lstrip()[:1] == b"{" else NOT_EVALUATED if outside_evaluation(url) else NO_MAP[:1]
    return new.get("mapUrl") is None and new.get("reasonCode") in reasons and text(new.get("reason"))


# Why this release shows no map for a photo of an evaluation of the published version, in the order in which it asks
# (explanations._result_source). That version kept no digest of the files it evaluated. Where it drew the map itself, the kind
# of the model is there, and so is the call for each photo of the evaluation: only the missing digest is left. It also drew the
# photos of the other part, validation or test, for which the evaluation holds no call. Every other reason of the product is
# a loss here: files, photos or answers that changed, or a map that was not ready in time.
NO_MAP = ("unrecorded", "unsupported_model", "no_prediction")
NOT_EVALUATED = ("not_evaluated",)   # the photo is not in the part, validation or test, that was evaluated


def outside_evaluation(url):
    """Did the published results list this photo with a map, but in another part than the one that was evaluated?"""
    model, _, photo = url.removeprefix("/api/v2").partition("/explanations/photos/")
    results = published(model + "/results") or {}
    part = next((row.get("split") for row in results.get("explanationPhotos") or [] if row["photoId"] == photo), None)
    return {part, results.get("split")} == {"val", "test"}


def drawn(url, told):
    """Is the map that an answer names there, and a picture?"""
    if not json.loads(told)["available"]:
        return True
    answer = api.http.get(api.origin + url + "/map.png", timeout=90)
    return answer.status_code == 200 and answer.content.startswith(b"\x89PNG") and unread(url + "/original", answer.content) is None


# label_pairing.exported: which file it is, who confirmed it and when, that a photo has no mark, and who drew each box.
PROVENANCE = {".sha256": content_of, ".confirmedEmpty": lambda value, was, *_: value is True and was.get("reviewed") is True,
              ".reviewedBy": lambda value, was, now, _: text(value) and moment(now[0].get("reviewedAt")),
              ".reviewedAt": lambda value, was, now, _: moment(value) and text(now[0].get("reviewedBy")),
              ".boxAuthors": each(holds(cls=text, **dict.fromkeys("xywh", number), createdBy=text, createdAt=either(none, moment)))}


def marks_in(archive, record):
    """The marks of one photo in every form that this export has them: [(kind, x, y, w, h)], only (kind,) for a mark of another
    shape. None: no file of the export says anything of the photo."""
    names, found, told = archive.namelist(), [], False
    kinds = archive.read("classes.txt").decode("utf-8").splitlines() if "classes.txt" in names else []
    for name in names:
        if name == "annotations.json":
            told, whole = True, parsed(archive.read(name))
            called = {one["id"]: one["name"] for one in whole.get("categories") or []}
            found += [(called.get(one.get("category_id")), *(one.get("bbox") or ())) for one in whole["annotations"]
                      if one.get("image_id") == record["id"]]
        elif name != "photos.json" and Path(name).stem == Path(record["file_name"]).stem:
            told, body = True, archive.read(name)
            if name.endswith(".json"):
                for one in parsed(body)["shapes"]:
                    (left, right), (top, low) = ((min(side), max(side)) for side in zip(*one["points"]))
                    found.append((one["label"], left, top, right - left, low - top))
            elif name.endswith(".txt"):
                for kind, *numbers in map(str.split, filter(str.strip, body.decode("utf-8").splitlines())):
                    kind = kinds[int(kind)] if kind.isdecimal() and int(kind) < len(kinds) else None
                    if len(numbers) == 4:
                        x, y, w, h = (float(n) * record[side] for n, side in zip(numbers, ("width", "height") * 2))
                        numbers = x - w / 2, y - h / 2, w, h
                    found.append((kind, *numbers) if len(numbers) == 4 else (kind,))
            else:
                found.append((None,))   # a picture of the marks
    return found if told else None


def drawn_by(authors, marks):
    """Is each box with an author one of the marks, and each mark that of one author at most?"""
    left = list(marks or ())
    for one in authors:
        place = [one[key] for key in "xywh"]
        same = next((mark for mark in left if mark[0] == one["cls"] and len(mark) == 5
                     and all(math.isclose(a, b, abs_tol=.01) for a, b in zip(mark[1:], place))), None)   # label_pairing.TOLERANCE
        if same is None:
            return False
        left.remove(same)
    return True


def same_labels(before, after, url=""):
    """Only where a photo and its labels come from may join the two manifests (label_pairing.exported). Never ignore an
    annotation, a removed photo or a field without a name here."""
    if step not in CLOSED:
        return False
    with zipfile.ZipFile(io.BytesIO(before)) as a, zipfile.ZipFile(io.BytesIO(after)) as b:
        if sorted(a.namelist()) != sorted(b.namelist()):
            return False
        for name in a.namelist():
            if a.read(name) == b.read(name):
                continue
            if name not in ("photos.json", "annotations.json"):
                return False
            old, new = parsed(a.read(name)), parsed(b.read(name))
            if any(not key.endswith("+") for key in changes(old, new)):
                return False
            for place, value, was, now, *_ in joined(old, new):
                rule = PROVENANCE.get(re.sub(r"^(\.images)?\[\]", "", place)[:-1])
                if not (rule and rule(value, was, now, url)):
                    return False
                if place.endswith(".confirmedEmpty+") and ("classId" in was or marks_in(b, was) != []):
                    return False   # label_pairing.has_marks: a photo with a mark is not empty, in whatever file it stands
                if place.endswith(".boxAuthors+") and not drawn_by(value, marks_in(b, was)):
                    return False
    return True


# What the administrator is refused in this journey, each with its status, its code and the only project it may happen to. Every
# other refusal is a failure, also when both sides give it: it would hide everything that is asked of the answer.
def of_tasks(*tasks):
    return lambda task, url: task in tasks


def anywhere(task, url):
    return True


def unlinked(task, url):
    """A report that no list of the published data names: it was made after the backup that this server was restored from."""
    return url.rpartition("/report-jobs/")[2].partition("/")[0] not in (root / "before/urls").read_text(encoding="utf-8")


def not_journeyed(task, url):
    return model_of((), url)[0] != journeyed()


NO_QUERY = (422, "invalid_request", anywhere)   # the list of the addresses has no query for it (``routes``)
NO_LINE_HERE = (403, "line_not_offered", anywhere)
REFUSED = {
    PROJECT + "/label-drafts": (422, "invalid_task", of_tasks("classification", "anomaly")),
    PROJECT + "/label-drafts/engines": (422, "invalid_task", of_tasks("classification", "anomaly")),
    PROJECT + "/label-drafts/examples": (422, "invalid_task", of_tasks("classification", "anomaly")),
    MODEL + "/prelabel-calibration": (422, "detection_required", of_tasks("classification", "anomaly", "segmentation")),
    PROJECT + "/ocr/region-draft": (404, "not_found", anywhere),   # nobody asked for a draft
    PROJECT + "/review/label-check": NO_QUERY}
REFUSED_BEFORE = {MODEL + "/explanations/photos/*": (404, "not_found", anywhere)}   # the published version draws only maps it has
REFUSED_SINCE = {   # routes that only the web contract of this release lists
    PROJECT + "/evaluation-sheet-preview": (409, "evaluation_sheet_unavailable", not_journeyed),
    PROJECT + "/label-imports/folders": (422, "unsupported_task", of_tasks("anomaly")),
    **dict.fromkeys((PROJECT + "/field/line-photos", PROJECT + "/line-originals", PROJECT + "/line-response"), NO_LINE_HERE),
    **dict.fromkeys((PROJECT + "/inspection-folders/photos", PROJECT + "/models/unseen", PROJECT + "/review-pace",
                     PROJECT + "/review/settings/raise", SERVER + "/held-work"), NO_QUERY),
    **dict.fromkeys((PROJECT + "/report-jobs/*" + form for form in ("", "/html", "/xlsx")), (404, "not_found", unlinked))}


def may_refuse(url, status, code, tasks):
    """May this address be refused in this step, in this way and in this project?"""
    group = re.sub("/report-jobs/[^/]+", "/report-jobs/*", grouped(url))
    rules = REFUSED | (REFUSED_BEFORE if step in ("snapshot", "return") else REFUSED_SINCE if step in ("remove", "reinstall") else {})
    rule = rules.get(group)
    return rule is not None and rule[:2] == (status, code) and rule[2](tasks.get(model_of((), url)[0]), url)


def refusal(content):
    """The code of a refusal, read as strictly as an answer: one that names two codes says neither."""
    try:
        code = parsed(content).get("code")
    except Twice:
        return "with a key twice"
    except (ValueError, AttributeError):
        code = None
    return code if isinstance(code, str) and re.fullmatch("[a-z_]+", code) else "without a code"


def grouped(url):
    group = re.sub(r"/projects/[^/]+", "/projects/*", url)
    group = re.sub(r"/photos/[^/?]+", "/photos/*", group)
    group = re.sub(r"/(inspections|models)/[^/?]+/", r"/\1/*/", group)
    return re.sub(r"/inspections/[^/?]+$", "/inspections/*", group)


def snapshot(name, save):
    folder = root / name
    target = folder if save else root / step
    target.mkdir(exist_ok=True)
    manifest = folder / "urls"
    if save:
        manifest.write_text(json.dumps(sorted(set(routes()))), encoding="utf-8")
    urls = json.loads(manifest.read_text(encoding="utf-8"))
    listing = get("/projects")["items"]
    projects = {"/api/v2/projects/" + p["id"]: p["name"].split()[-2] for p in listing}
    tasks = {p["id"]: p.get("task") for p in listing}
    stats, diffs, closed = Counter(), {}, {}
    differing, changed_status = 0, 0
    kept, running = root / f"{name}.notices", service()
    backup = json.loads(kept.read_text(encoding="utf-8")) if not save and kept.exists() else None
    unreadable, refused, additions, absent = {}, Counter(), {}, {}
    moving, places = {}, {}   # the pages that tell of notices, by the project whose queue they tell of
    if backup:
        places = {group.replace(PROJECT, "/api/v2/projects/" + number): number
                  for group in NOTICES for number in (journeyed(), *backup.get("others", {}))}
    for i, url in enumerate(urls):
        method = projects.get(url.rsplit("/", 1)[0], "")
        response = attempt(url, lambda: api.http.get(api.origin + url, timeout=90))
        if response is None:
            continue
        status = response.status_code
        stats[status] += 1
        if status >= 500:
            fail(f"{url} HTTP {status}")
        content = response.content
        if step not in (*OLD_SERVER, *BEFORE_THE_UPDATE) and (opened := said_when_opened(spoken(content))):
            fail(f"{grouped(url)} speaks as a release that opens automatic pass, sentence {','.join(str(OPENED.index(one)) for one in sorted(opened, key=OPENED.index))}")
        dest = target / str(i)
        dest.write_bytes(content)
        (target / f"{i}.status").write_text(str(status), encoding="utf-8")
        if status == 200 and grouped(url) == PROJECT and (headers := getattr(response, "headers", None)) is not None and step not in (*OLD_SERVER, *BEFORE_THE_UPDATE):
            (target / f"{i}.settings").write_text(headers.get("etag") or "", encoding="utf-8")   # the number of the settings in force (``one_moment``)
        broken = status == 200 and unread(url, content)
        if broken:
            unreadable.setdefault(f"{url if save else grouped(url)} {broken}", True)
        if status != 200:
            refused[grouped(url), status, refusal(content)] += 1
            if not may_refuse(url, status, refusal(content), tasks):
                unreadable.setdefault(f"{grouped(url)} HTTP {status} {refusal(content)} is refused to the administrator", True)
        if status == 200 and not broken and re.sub(r"/projects/[^/]+", "/projects/*", url) in DAILY and (
                (report := json.loads(content)).get("days") and not of_today(report)):
            fail(f"{url} does not end today")
        if save:
            continue
        if not (folder / str(i)).exists():
            fail(f"{url} missing baseline")
            continue
        before = (folder / str(i)).read_bytes()
        old = int((folder / f"{i}.status").read_text(encoding="utf-8"))
        group = grouped(url)
        if old != 200 and refusal(before) == "with a key twice":
            unreadable.setdefault(f"{group} the earlier refusal names a key twice", True)
        if old == 200 and (wrong := unread(url, before)):
            broken = unreadable.setdefault(f"{group} the earlier answer {wrong}", True)
        if broken:   # nothing that is read from it can be told
            if old != status:
                diffs.setdefault(group, set()).add(f"HTTP_{old}->{status}")
            continue
        rule = group.partition("?")[0]
        if status == 200 and group == SERVER + "/admin-summary" and (
                wrong := miscounted(json.loads(content), json.loads(before) if old == 200 else None)):
            fail(f"{group} does not count what it lists {','.join(sorted(wrong))}")   # before anything is taken out of it
        if moves := status == old == 200 and backup is not None and url in places:
            moving[url] = group, json.loads(content)   # held against the queue below, once it was read again
            before, content = (json.dumps(still(group, json.loads(body))).encode() for body in (before, content))
        if step in ("restore-1", "restore-2"):
            # The same data and the same version: a restore says what the update said.
            updated = root / "compare" / str(i)
            if not updated.exists() or updated.with_suffix(".status").read_text(encoding="utf-8") != str(status):
                fail(f"{group} HTTP {status} is not the answer after the update")
            elif other := unlike_the_update(group, url, json.dumps(still(group, json.loads(updated.read_bytes()))).encode()
                                            if moves else updated.read_bytes(), content):
                fail(f"{group} differs from the answer after the update {','.join(sorted(other))}")
        if status == 200 and step.startswith("restore-") and group == PROJECT + "/decision-webhook":
            # No backup holds the address, so nothing is sent before a person registers it again.
            receiver = json.loads(content)
            if receiver["enabled"] is not False or receiver["url"] is not None or receiver["configuredBy"] is not None:
                fail(f"{group} still names a receiver")
        if (status == 200 and group == SERVER + "/admin-summary" and "writeRestriction" not in json.loads(content)
                and running and step in (*CLOSED, "reinstall")):
            fail(f"{group} says nothing of the write restriction")
        if status == 200 and group == SERVER + "/admin-summary" and "writeRestriction" in (answer := json.loads(content)):
            result(f"write restriction {answer['writeRestriction']}, the service {running}")
            if running and step in ("restore-1", "restore-2", "reinstall") and answer["writeRestriction"] not in MEASURED:
                # Only a unit that the published version registered may not know. This one was registered by this release.
                fail(f"{group} .writeRestriction the registration of this release measured nothing")
            if wrong := restriction_told(answer, running):
                fail(f"{group} .writeRestriction {', '.join(sorted(wrong))}")
        if status == 200 and step in CLOSED and rule in GATES and (opened := set(opens(json.loads(content)))):
            fail(f"{group} opens what this release keeps shut {','.join(sorted(opened))}")
        ruled = status == old == 200 and step in CLOSED and rule in RULED
        if status == 200 and before != content and explained(group, before, content, url):
            changed_status += old != status
            differing += old == status
            diffs.setdefault(group, set()).add("place of the decision told+" if drawn(url, content) else "map of the decision")
        elif old != status:
            if status == 200 and rule == MODEL + "/explanations/photos/*":
                result(f"{group} no map, or for a reason that does not apply: {shape(json.loads(content))}")
            changed_status += 1
            diffs.setdefault(group, set()).add(f"HTTP_{old}->{status}")
        elif before != content or ruled:
            if before.startswith(b"PK") and content.startswith(b"PK"):
                if url.endswith("/package"):
                    old_files, new_files = dict(entries(before)), dict(entries(content))
                    other = {k for k in {*old_files, *new_files} if old_files.get(k) != new_files.get(k)}
                    if old_files.keys() != new_files.keys() or other - ({"README.txt", "predict.py"} if step in CLOSED else set()):
                        fail("model package data changed")
                    else:
                        result(f"model package contents match{' except instructions and reference program' if other else ''}")
                    continue
                if "/label-exports/" in url and same_labels(before, content, url):
                    result(f"{group} same labels with export provenance")
                    continue
                if entries(before) == entries(content):
                    continue
            differing += before != content
            fields = diffs.setdefault(group, set())
            if status == 200 and rule == MODEL + "/explanations/photos/*" and before.lstrip()[:1] != b"{" and step in CLOSED:
                fields.add(f"a map is gone for a reason that does not apply: {json.loads(content).get('reasonCode')}")
                continue
            if status == 200 and due(url) == "picture":
                fields.add("bytes" if same_picture(before, content) else "another picture")
                continue
            if status == 200 and url.endswith((".csv", "format=csv", "format=jsonl")):
                if ruled:
                    told = listed(url, content)
                    right, wrong = closed_release(rule, url, listed(url, before), told)
                    if wrong:
                        fail(f"{group} does not say what this release has to say {','.join(sorted(wrong))}")
                    if released := set(changes(right, told)):
                        closed.setdefault(group, set()).update(released)
                    content = written(url, content, right)
                if content != before:
                    fields.update(csv_fields(before, content) if "csv" in url[-4:] else
                                  changes(listed(url, before), listed(url, content)))
                    additions.setdefault(group, {}).update(unnamed(rule, url, listed(url, before), listed(url, content)))
                    if "csv" in url[-4:]:   # also of a file without a line
                        additions[group].update({one: "no rule names the column" for one in new_columns(rule, before, content)})
                continue
            try:
                left, right = json.loads(before), json.loads(content)
                if status == 200 and (later := over_midnight(group, left, right)) != left:
                    result(f"{group} the day changed since the published answer")
                    left = later
                if status == old == 200:
                    right, joined_rows = without_new_rows(group, left, right)
                    if joined_rows:
                        result(f"{group} rows that joined: {joined_rows}")
                if status == 200 and not held_without_proof(left, right):
                    fail(f"{group} earlier facts removed without an explained hold")
                if status == 200 and step == "compare" and group == MODEL + "/results":
                    result(f"evaluation files {(right.get('evaluationFiles') or {}).get('status')}, "
                           f"misses {(left.get('evaluationFacts') or {}).get('missed')} -> "
                           f"{(right.get('evaluationFacts') or {}).get('missed')}")
                if group == MODEL + "/routing-forecast" and status == 200 and step in CLOSED:   # what the update changes, once
                    a, b = left.get("stored") or {}, right.get("stored") or {}
                    if (b.get("certification") or {}).get("reason") == "no_evaluation" and b.get("missed", ABSENT) is not None:
                        fail(f"{group} counts misses where nothing was evaluated")
                    if a.get("missed") == 0 and b.get("missed") is None and not a.get("split") and not b.get("split") and (
                            b.get("certification") or {}).get("reason") == "no_evaluation":
                        result("no good class or defect cohort: forecast leaves an unmeasured count unknown")
                        right = dict(right, stored=dict(b, missed=0))
                    kept = sampled_rejects(left, right)
                    if kept != right:
                        result("held model without a pass line: a share of its rejects goes to a person since the update")
                        right = kept
                if ruled:
                    told, (right, wrong) = right, closed_release(rule, url, left, right)
                    if wrong:
                        fail(f"{group} does not say what this release has to say {','.join(sorted(wrong))}")
                    if released := set(changes(left, told)) - set(changes(left, right)):
                        closed.setdefault(group, set()).update(released)
                fields.update(changes(left, right))
                fields.update(reordered(left, right))
                fields.update(beyond(group, left, right, expected(group)))
                additions.setdefault(group, {}).update(unnamed(rule, url, left, right))
                if status == old == 200:
                    absent.setdefault(group, set()).update(lacking(group, json.loads((folder / str(i)).read_bytes()), json.loads(response.content)))
                if url.endswith("/photos") and "/inspections/" in url and status == 200 and step == "compare":
                    maps = 0
                    for a, b in zip(left["items"], right["items"]):
                        if a.get("heatmapUrl"):
                            check = api.http.get(api.origin + b["explanationUrl"], timeout=20).json()
                            if not check["available"]:
                                fail(f"stored inspection map: {check['reasonCode']}")
                            else:
                                png = api.http.get(api.origin + check["mapUrl"], timeout=20)
                                assert png.status_code == 200 and png.content.startswith(b"\x89PNG")
                                maps += 1
                    result(f"inspection maps checked={maps}")
                if url.endswith("/photos") and "/inspections/" not in url and status == 200:
                    old_splits = {x["id"]: x.get("split") for x in left["items"]}
                    moved = Counter((old_splits[x["id"]], x.get("split")) for x in right["items"]
                                    if x["id"] in old_splits and old_splits[x["id"]] != x.get("split"))
                    # The published version drew this proposal by the numbers of the photos, which are random. This release draws by seed and
                    # digest, and does it once more when the first start after the update has filled the digests of the pixels
                    # (duplicate_labels.fill_pixel_hashes, photo_pages._finish_anomaly). A division that a training used stays.
                    if moved and step in CLOSED and method == "anomaly" and len(old_splits) == 4 and not get(
                            url.removeprefix("/api/v2").removesuffix("/photos") + "/models")["items"]:
                        result(f"untrained anomaly proposal {dict(moved)}")
                        fields.discard(".items[].split")
                    elif moved:
                        fail(f"{url} {method} split changes {dict(moved)}")
                if url.endswith("/models") and status == 200:
                    for before_model, after_model in zip(left["items"], right["items"]):
                        for side in ("val", "test"):
                            def missed(item):
                                return ((item.get("metrics") or {}).get(side) or {}).get("missed", "absent")
                            if after_model.get("unreadResults") and not before_model.get("unreadResults"):
                                fail(f"{method} unread training results")
                            if missed(before_model) != "absent" and missed(before_model) != missed(after_model):
                                fail(f"{url} {method} {side} missed {missed(before_model)} -> {missed(after_model)}")
            except (ValueError, UnicodeError):
                fields.add("bytes")
    for one in () if step in BEFORE_THE_UPDATE else (*cards_agree(target, urls), *one_moment(target, urls), *said_alike(target, urls)):
        fail(one)
    if step == "remove":
        for one in as_restored(target, urls):
            fail(one)
    result(f"GET {len(urls)} {dict(stats)} differing bodies={differing} status changes={changed_status}")
    for (group, code, word), number in sorted(refused.items()):   # ``name`` is the snapshot: ``since_the_queue`` asks for it below
        result(f"{group} refused HTTP {code} {word} x{number}")
    for group, fields in closed.items():
        result(f"{group} as this release says it {','.join(sorted(fields))}")
    for group, fields in diffs.items():
        # Additive schema changes have no old value. Keep these distinct from changed or missing records.
        added = sorted(f for f in fields if f.endswith("+"))
        if added:
            result(f"{group} added {','.join(added)}")
        changed = fields.difference(added)
        if known := changed & expected(group):
            result(f"{group} expected {','.join(sorted(known))}")
        if unexpected := changed - expected(group):
            fail(f"{group} {','.join(sorted(unexpected))}")
    for group, joining in additions.items():
        for place, held in sorted(joining.items()):
            fail(f"{group} adds {place} {held}")
    for group, gone in absent.items():
        if gone:
            fail(f"{group} lacks what this release adds {','.join(sorted(gone))}")
    for one in unreadable:
        fail(one)
    sorted_root = root / "line/sorted"
    sorted_files = {str(f.relative_to(sorted_root)): hashlib.sha256(f.read_bytes()).hexdigest()
                    for f in sorted_root.rglob("*") if f.is_file()}
    (target / "sorted").write_text(json.dumps(sorted_files), encoding="utf-8")
    if not save and sorted_files != json.loads((folder / "sorted").read_text(encoding="utf-8")):
        fail("sorting copy paths or digests changed")
    if any("합격" in Path(name).parts for name in sorted_files):
        fail("category-only copy in pass")
    output = root / "line/out"
    copies = {str(f.relative_to(output)): hashlib.sha256(f.read_bytes()).hexdigest()
              for f in output.rglob("*") if f.is_file()}
    (target / "copies").write_text(json.dumps(copies), encoding="utf-8")
    if not save and copies != expected_copies():
        fail("copy paths or digests changed")
    if save and (root / "base").exists():   # before the receipts are counted: what is sent in between has a new attempt
        (target / "arrived").write_text(str(len(notices())), encoding="utf-8")   # and what arrived before did not wait any more
        queue = notices_in(os.environ["MV_DATA"])
        if (root / "url").exists() and not queue:
            fail("the server holds no queue of notices")
        elif queue and kept.exists() and (taken := json.loads(kept.read_text(encoding="utf-8"))):
            kept_until_the_snapshot(taken, queue)
        (target / "notices").write_text(json.dumps(queue or {}), encoding="utf-8")
    received = notices()
    for one in the_order_holds(received, save):
        fail(f"notices: {one}")
    if step == "remove" and save and (root / "url").exists():
        for one in before_the_removal(target, json.loads((target / "notices").read_text(encoding="utf-8")), received):
            fail(one)
    if not (save or backup) and (root / "url").exists():
        fail("notices: no queue of the backup to hold them against")
    if backup:
        now = notices_in(os.environ["MV_DATA"])
        (target / "notices").write_text(json.dumps(now), encoding="utf-8")
        if not now:
            fail("the queue of the notices is gone")
        else:
            result(f"notices waiting {len(backup['waiting'])} -> {len(now['waiting'])}, failed {len(backup['failed'])} -> "
                   f"{len(now['failed'])}, address {now['address']}")
            since = len(json.loads((folder / "events").read_text(encoding="utf-8")))
            queues = {number: pair for number, *pair in each_queue(backup, now)}
            if any(event.get("project", journeyed()) not in queues for event in received):
                fail("notices: one arrived for a project that has no queue")
            # The queue at the time of ``events``. Without it an attempt of the backup can belong to a new receipt.
            saved = json.loads((folder / "notices").read_text(encoding="utf-8")) if (folder / "notices").exists() else {}
            fresh = since_the_queue(name, received)
            for number, (then, waits) in queues.items():
                own = "" if number == journeyed() else f" of project {list(queues).index(number)}"
                arrived, new = notices_of(number, received), notices_of(number, fresh)
                wrong = {*queue_whole(then, waits)} | notices_follow(then, waits, new, arrived_after(then, new, backup)) | against_the_record(number, arrived, waits) | stream(arrived, waits)
                if acts("serving") and any(sender(event, waits) is None for event in new):
                    wrong.add("one arrived and nothing proves which server sent it")
                if not own:
                    wrong |= last_word(arrived, waits) | ({*every_state_told(then, arrived)} if step == "compare" else set())
                if new and not waits["address"] and (own or not step.startswith("restore-")):   # the journey's own one: below
                    wrong.add("one arrived for a project that has no receiver")
                if step in ("compare", "reinstall"):
                    seen = (saved if number == journeyed() else saved.get("others", {}).get(number, {})).get("attempts", [])
                    wrong |= receipts_match(then, waits, arrived, len(notices_of(number, received[:since])), seen)
                if step.startswith("restore-") and waits["address"]:   # it is in no backup
                    wrong.add("a restored server knows a receiver before it is registered again")
                if waits is QUIET and then is not QUIET:
                    wrong.add("the queue is gone")
                if own and waits["address"] and not then["address"]:
                    wrong.add("a project sends to a receiver that nobody registered")
                for one in sorted(wrong):
                    fail(f"notices{own}: {one}")
            if step == "reinstall" and saved:   # the removal reads its snapshot after its backup: what joined in between is known too
                for number, then, waits in each_queue(saved, now):
                    new = notices_of(number, fresh)
                    for one in sorted(notices_follow(then, waits, new, arrived_after(then, new, saved)) | (
                            {"the queue is gone"} if waits is QUIET and then is not QUIET else set()) | (
                            {"a receiver is registered or gone, and nobody did it"} if then["address"] is not waits["address"] else set())):
                        fail(f"notices of the snapshot{'' if number == journeyed() else ' of another project'}: {one}")
            for url, (group, answer) in moving.items():
                if wrong := notices_told(group, answer, *queues.get(places[url], (backup, now))
                                         if group != SERVER + "/admin-summary" else (backup, now), notices_of(places[url], fresh)):
                    fail(f"{group} does not say what the queue holds {','.join(sorted(wrong))}")
    (target / "events").write_text(json.dumps(received), encoding="utf-8")
    result(f"listener={len(received)} types={dict(Counter(e.get('type', 'decision') for e in received))}")
    if (root / "url").exists():
        by = Counter(sender(event, backup and now) or "unproven" for event in received)
        result(f"marks: {len(acts('serving'))} runs of a server, {len(acts('decide'))} decisions; receipts by the release that sent them: {dict(sorted(by.items()))}")
    if step.startswith("restore-"):
        # From the moment the updated server was stopped (customer_life.sh, ``restore``) no server knows the address.
        for file in (root / f"{step}.received", root / "restore-1/events"):
            if file.exists() and file.parent != target and received != (
                    json.loads(text) if (text := file.read_text(encoding="utf-8")).startswith("[") else [*map(json.loads, text.splitlines())]):
                fail("notices: one arrived while no server knew the address")
                break
    # What an earlier stage saved of the listener stands as it was: the snapshots and the last samples of the stages without one.
    earlier = [json.loads(file.read_text(encoding="utf-8")).get("received") or [] for file in root.glob("sample*")]
    if any(received[:len(one)] != one for one in ([] if save else [json.loads((folder / "events").read_text(encoding="utf-8"))]) + earlier):
        fail("listener history changed")
    verify_passes(copies)


def the_order_holds(received, save):
    """The evidence itself: the listener counted without a gap, and the published record has the journey's decisions."""
    if not acts("serving"):
        return
    if any(type(event.get("place")) is not int or event["place"] != n for n, event in enumerate(received)):
        yield "the listener lost the order of arrival"
    if not save:
        yield from decisions_kept(-1, (published(f"/projects/{journeyed()}/decisions") or {}).get("items", []))


def decisions_kept(data, rows):
    """Every decision that the journey made on these data is in the list of the server, in order and inside its marks on the same
    clock, and no other one is."""
    if not acts("serving"):
        return
    for row in rows:
        known, own = row.get("overrideHistory") or [], decided(row.get("decisionId"), row, data)
        if [one["decision"] for one in known] != [one[0] for one in own] or not all(
                start["at"] - 1 <= datetime.fromisoformat(one["at"]).timestamp() <= end["at"] + 1 for one, (_, start, end) in zip(known, own)):
            yield f"the record of photo {row.get('rowId')} does not have the decisions of the journey"
    if {facts["decision"] for facts, start, _ in acts("decide") if stands(start, data)} - {row.get("decisionId") for row in rows}:
        yield "a decision of the journey is in no list"


def every_state_told(queue, received, listed=None):
    """The published server tells each state of a record with a notice of its own, in order, and replaces none: the review, and each
    decision after it. This release (``listed``: its list) may replace a notice that had not left. Then an attempt says
    ``superseded``, under a number between the two states that were told, and it stands for one state alone. A decision that still
    waits excuses its own photo and nothing else."""
    if not acts("serving"):
        return
    late = {row[3] for row in queue["waiting"] if row[1] == "decision"}
    rows = (published(f"/projects/{journeyed()}/decisions") or {}).get("items", []) if listed is None else listed
    told, gaps = {}, []
    for event in received:
        if event.get("type", "decision") == "decision" and (listed is not None or sender(event) == PUBLISHED):
            told.setdefault(event.get("decisionId"), []).append((len(event.get("overrideHistory") or ()), event_number(event)))
    for row in rows:
        states, photo_ = told.get(row["decisionId"], []), row.get("rowId")
        due = [*range(len(row.get("overrideHistory") or ()) + 1)]
        if row["decisionId"] in late:
            continue
        if listed is None:
            if [state for state, _ in states] != due:
                yield f"the published server did not tell each state of photo {photo_} once and in order: revisions {[state for state, _ in states]}"
            continue
        for state in {*due} - {one for one, _ in states}:
            gaps.append((min((number for one, number in states if one > state), default=0), max((number for one, number in states if one < state), default=0), photo_, state))
    replaced = sorted({row[0] for row in queue["attempts"] if row[4] == SUPERSEDED})
    if listed is not None:   # an attempt names no decision, so every number that this server used is accounted for as well
        came = {event_number(event) for event in received if data_of(event) == len(taken_away())}
        if lost := {*range(min(came, default=0), queue["last"] + 1)} - {*came, *replaced, *(row[0] for name in ("waiting", "failed") for row in queue[name])}:
            yield f"{len(lost)} delivery numbers were used, and neither a receipt nor an attempt says what became of them"
    for until, after, photo_, state in sorted(gaps, key=lambda gap: gap[:2]):
        found = next((number for number in replaced if after < number < until), None)
        if found is None:
            yield f"revision {state} of photo {photo_} was never told, and no attempt says that a later one took its place"
        else:
            replaced.remove(found)


def since_the_queue(name, received):
    """What arrived since the queue of the snapshot was read. A notice that waited in it can only be among these."""
    counted = root / name / "arrived"
    return received[int(counted.read_text(encoding="utf-8")) if counted.exists() else 0:]


def kept_whole(earlier, later, arrived):
    """The queue of the server and the one in its backup, whichever was read first: nothing that waited may be missing.
    ``arrived``: since the first of them was read."""
    for number, then, now in each_queue(earlier, later):
        # The backup leaves out the address alone, so both are read as the queue of the server that made it.
        known = then["address"] or now["address"]
        new = notices_of(number, arrived)
        wrong = notices_follow(dict(then, address=known), dict(now, address=known), new, arrived_after(then, new, earlier))
        if now is QUIET and then is not QUIET:
            wrong.add("the queue is gone")
        for one in sorted(wrong):
            fail(f"notices in the backup{'' if number == journeyed() else ' of another project'}: {one}")


def kept_until_the_snapshot(backup, live):
    """The journey takes the backup before the installation is removed first and the snapshot after it. Only what arrived after
    the backup says something of the time between: an earlier server can have used a number for something else."""
    kept_whole(backup, live, arrived_after(backup, notices()))


def keep_notices(name, archive):
    """The queue in the backup that the later answers are held against. It is held against the one of the server at the
    snapshot first: a notice that waited then waits in the backup, or arrived in between. Nothing later could show its loss."""
    held, live = notices_in(archive), root / name / "notices"
    (root / f"{name}.notices").write_text(json.dumps(held), encoding="utf-8")
    if not held:
        return fail("the backup holds no queue of notices")
    result(f"notices in the backup: waiting={len(held['waiting'])} failed={len(held['failed'])} attempts={len(held['attempts'])}")
    if live.exists() and (earlier := json.loads(live.read_text(encoding="utf-8"))):   # else the snapshot follows (``snapshot``)
        kept_whole(earlier, held, since_the_queue(name, notices()))


def expected_copies():
    # Restoration and return must never put the file the operator took out back in pass.
    original = json.loads((root / "before/copies").read_text(encoding="utf-8"))
    move = root / "operator-move"
    if move.exists():
        old, new = json.loads(move.read_text(encoding="utf-8"))
        original[new] = original.pop(old)
    return original


def set_aside_unlisted_pass(base):
    # Published exports have no receipt linking the file to a decision. The
    # server reports the directory, but only the site can identify the part.
    # Rehearse the operator step BEFORE new work on the same parts.
    _, snapshot_name = json.loads((root / "copy").read_text(encoding="utf-8"))
    issues = get(base + "/operations-status")["passCopyIssues"]
    assert any(item["state"] == "unlisted" and item["folder"] == "검사"
               and item["file"] == f"{snapshot_name}/합격" for item in issues["items"])
    copies = expected_copies()
    old, = [name for name in copies if Path(name).parent == Path(snapshot_name) / "합격"]
    new = str(Path(snapshot_name) / "재검" / Path(old).name)
    output = root / "line/out"
    assert not (output / new).exists() and hashlib.sha256((output / old).read_bytes()).hexdigest() == copies[old]
    (output / old).rename(output / new)
    (root / "operator-move").write_text(json.dumps([old, new]), encoding="utf-8")
    result("unlisted pass folder reported; operator set the published pass aside for review")
    verify_passes()


# Rule 1 for a photo of a published inspection that is read again. Every field is compared. What may differ, by the step:
#   return, offline-return, records: nothing.
#   Every other step, where this release answers:
#     - what ``photo_says`` names: a pass that no person gave waits now, with its reason; the answer of the model is hidden while
#       a photo of the random sample waits. All of it together, each with the value that it has to have: none stays as it was.
#     - ``PHOTO_ROW``: the fields that this release adds, each with its rule.
#     - ``GONE``: the old map is opened on demand, at the address in ``explanationUrl``.
#     - ``WHY_NOW``: after another model was put into use the hold can name another reason, the same in all three places. The
#       reason of before keeps its sentence.
GONE = ("heatmapLabel", "heatmapUrl")
WHY_NOW = ("handoutStop", "reasonCode", "reasonMessage")
OLD_SERVER = ("return", "offline-return", "dirty", "low-space", "fill", "kill-backup", "kill-install", "kill-migrated", "port")
BEFORE_THE_UPDATE = ("prepare", "work", "snapshot", "backup")   # the published version answers here too, and is saved


def rejected_since(earlier, run, photo, name):
    """The photo that a person had passed, once a person rejected the same picture (the same file) in a later inspection: the
    product takes the pass back (verdicts.CONFLICT) and says where the reject is. Each field has this one value."""
    code = product("verdicts").CONFLICT
    return earlier | dict(
        decision=None, verdict="REVIEW", recordedVerdict="OK", needsReview=True, decisionRevision=earlier["decisionRevision"] + 1,
        reviewer=None, reviewedAt=None, undoRecords=None, returnedFor=code, reasonCode="changed_evidence",
        reasonMessage=product("decision_reasons").reason_message(code),
        previousDecision=dict(sourceRun=run.rpartition("/")[2], sourcePhotoId=photo, sourceSorting=False, decision="NG"),
        rejectElsewhere=dict(run=run.rpartition("/")[2], runDisplayName=get(run)["displayName"], photoId=photo, lineDecisionId=None,
                             photoName=name, disputed=False))


def another_photo(earlier, row, url, rules=None):
    """The fields in which a photo is told otherwise than before, without a reason in the tables above."""
    if step in OLD_SERVER:
        return {key for key in earlier.keys() | row.keys() if not same(earlier.get(key, ABSENT), row.get(key, ABSENT))}
    due, wrong = json.loads(json.dumps(earlier)), set()
    for place, value in photo_says(earlier, ()).items():
        inner = at(due, place[:-1])
        if value is ABSENT:
            inner.pop(place[-1], None)
        else:
            inner[place[-1]] = value
    stop = row.get("handoutStop")
    named_again = step == "continue" and alone(earlier) and isinstance(stop, dict) and stop.keys() == {"code", "message"} and all(
        map(text, stop.values())) and (stop["code"] != STOP["code"] or same(stop, STOP)) and [row.get("reasonCode"), row.get("reasonMessage")] == [stop["code"], stop["message"]] and rightly_unchecked(
        stop["code"], lambda: get(url.removeprefix("/api/v2").removesuffix("/photos"))["modelId"])
    rules = PHOTO_ROW if rules is None else rules
    whole = "reasonCode" in earlier   # an answer that gives reasons says all of ``due``
    for key in earlier.keys() | row.keys() | (due.keys() if whole else set()):
        value = row.get(key, ABSENT)
        if named_again and key in WHY_NOW or same(value, due.get(key, ABSENT)) or not whole and value is ABSENT is earlier.get(key, ABSENT):
            continue
        if key not in earlier and key not in due and "." + key in rules and holds_for(rules["." + key], value, earlier, (row,), url):
            continue
        if not (value is ABSENT and key in GONE):
            wrong.add(key)
    return wrong


def told_as(row, key):
    value = row.get(key, ABSENT)
    return "absent" if value is ABSENT or value is None else "the sentence of the product" if same(value, warning(key)) else "another text"


def verify_passes(copies=None):
    if copies is None:
        output = root / "line/out"
        copies = {str(f.relative_to(output)): hashlib.sha256(f.read_bytes()).hexdigest()
                  for f in output.rglob("*") if f.is_file()}
    run, snapshot_name = json.loads((root / "copy").read_text(encoding="utf-8"))
    since = json.loads((root / "rejected").read_text(encoding="utf-8")) if step == "continue" and (root / "rejected").exists() else None
    first, receiver = run.rpartition("/")[2] + "-1", since and (root / "url").exists()   # the photo whose pass that reject took back
    settled = receiver and corrected(first) and not notices_in(os.environ["MV_DATA"])["waiting"]
    rows = get(run + "/photos")["items"]
    arrived = receiver and corrected(first)
    result(f"decision revisions={[r['decisionRevision'] for r in rows]} "
           f"effective={dict(Counter(r['decision'] or r['verdict'] for r in rows))}")
    assert len(copies) == len(rows) == 6
    # A pass that the published version gave without a person left a copy that no record names. This release holds the
    # pass; it cannot take the file, and says so of the whole folder (docs/deploy.md, the update).
    before = {row["id"]: row for row in (published(run + "/photos") if (root / "before/urls").exists() else {}).get("items", rows)}
    told = [item for item in (get(run.rpartition("/inspections/")[0] + "/operations-status").get("passCopyIssues") or {}).get("items", [])
            if item["state"] == "unlisted" and item["file"] == f"{snapshot_name}/합격"]
    passes = held = 0
    for path, digest in copies.items():
        file = Path(path)
        row, = [r for r in rows if file.name == f"{r['id']}-{r['name']}"]
        assert file.parts[0] == snapshot_name
        assert hashlib.sha256((root / "line/in" / row["name"]).read_bytes()).hexdigest() == digest
        if file.parent.name == "합격":
            passes += 1
            if not passed(row):
                held += 1
                if row["decision"] or row["verdict"] != "REVIEW" or not passed(before[row["id"]]) or not told:
                    fail(f"copy {row['id']} in pass without a page pass")
    if step not in ("work", "snapshot"):
        if [row["id"] for row in rows] != [*before]:
            fail("the photos of the inspection are others or stand in another order")
        for row in rows:
            earlier, url = before.get(row["id"], {}), f"/api/v2{run}/photos"
            due = rejected_since(earlier, *since) if since and since[2] == row["name"] and earlier.get("decision") == "OK" else earlier
            if receiver and due is not earlier:
                due |= warned_until_told(row, settled, arrived)
                result(f"photo {row['id']}: its correction {'had' if arrived else 'had not'} arrived when it was read, correctionWarning is {told_as(row, 'correctionWarning')}")
            if other := another_photo(due, row, url):
                shown = lambda one: f"{one.get('decision') or one.get('verdict')} at revision {one.get('decisionRevision')}" + "".join(
                    f", {key} {told_as(one, key)}" for key in WARNINGS if key in other)
                fail(f"photo {row['id']} came back with another {','.join(sorted(other))}: {shown(due)} -> {shown(row)}")
    if step not in ("work", "snapshot", *OLD_SERVER):   # the new release answers: a pass without a person waits for one
        for row in rows:
            earlier = before[row["id"]]
            open_ = alone(earlier) and row["decision"] != "NG" and (row["decision"] or row["verdict"] != "REVIEW")
            # Wherever its copy lies: a pass is one that a person had given before, nobody passes a photo of this inspection since.
            if open_ or row["verdict"] == "OK" != earlier["verdict"] or (row["decision"] or row["verdict"]) == "OK" and not row["decision"] == earlier["decision"] == "OK":
                fail(f"photo {row['id']} is a pass that no person gave")
    result(f"copies={len(rows)} passes={passes}" + (f" held since the update={held}, folder reported" if held else ""))
    if (root / "operator-move").exists():
        assert not passes and copies == expected_copies()
    else:
        assert passes == sum(map(passed, before.values())) > 0


def passed(row):
    return not row["needsReview"] and (row["decision"] or row["verdict"]) == "OK"


def records(save):
    base = (root / "base").read_text(encoding="utf-8")
    run, _ = json.loads((root / "copy").read_text(encoding="utf-8"))
    rows = get(run + "/photos")["items"]
    evidence = dict(projects=sorted((p["name"], p["id"]) for p in get("/projects")["items"]),
                    model=get(base + "/models")["activeModelId"], verdicts=rows,   # each photo whole
                    reports=hashlib.sha256(get(run + "/results.csv")).hexdigest())
    path = root / "records"
    if save:
        path.write_text(json.dumps(evidence), encoding="utf-8")
    assert same(json.loads(path.read_text(encoding="utf-8")), json.loads(json.dumps(evidence)))
    result(f"projects={len(evidence['projects'])} rows={len(rows)} model, decisions and CSV match")


def decide_meanwhile():
    """A person rejects a photo that waits for a person, while an upgrade that was cut short is on record (R808). From here on
    ``records`` holds the installation against the state with this verdict; everything else has to be as it was frozen."""
    records(False)
    run, _ = json.loads((root / "copy").read_text(encoding="utf-8"))
    row = [row for row in get(run + "/photos")["items"] if not row["decision"]][-1]
    decide(run, row, "NG", get(run))
    # The return has something to lose only when the two places that people read say it (K118).
    page = next((one["decision"] for one in get(run + "/photos")["items"] if one["id"] == row["id"]), None)
    sheet = next((line.get("현재 판정") for line in listed("results.csv", get(run + "/results.csv"))["items"] if line.get("번호") == str(row["id"])), None)
    if (page, sheet) != ("NG", "불합격"):
        fail(f"the reject of photo {row['id']} is not what is read before the return: page {page}, CSV {sheet}")
    records(True)
    result("a verdict recorded between the cut upgrade and its return")


def last():
    inspect_last()
    attempt("the first inspection at the end", verify_passes)
    attempt("the verdict of every photo", lambda: every_photo("copy", "last"))


def small():
    with contextlib.redirect_stdout(io.StringIO()):
        base, model = api.run("goodbad")
    path = base + "/inspections/" + get(base + "/inspections")["items"][0]["id"]
    (root / (step + "-small")).write_text(json.dumps([base, model, path, get(path + "/photos")["items"]]), encoding="utf-8")
    result("training, designation, 8 inspected photos, HTML report")


# No answers of the published version were saved on this path, so these two are held against the photo alone: nobody decided.
UNRECORDED = {**PHOTO_ROW, ".passHoldReason": exactly(None, LINE_MISSING[0]), ".rejectedBefore": exactly(False)}


def check_small():
    base, model, path, rows = json.loads((root / "first-day-small").read_text(encoding="utf-8"))
    assert model == get(base + "/models")["activeModelId"]
    after = get(path + "/photos")["items"]
    assert len(rows) == len(after) == 8
    for old, now in zip(rows, after):
        for key in ("id", "name", "verdict", "decision", "decisionRevision", "reviewedAt"):
            assert same(old[key], now[key])
        if other := another_photo(old, now, f"/api/v2{path}/photos", UNRECORDED):
            fail(f"photo {old['id']} is told with another {','.join(sorted(other))}")
    result("old model and 8 verdicts retained")


def admin():
    result(f"admin version={api.call('GET', '/health')['revision']}")
    for path in ("/server/gpus", "/server/upgrade-readiness", "/server/admin-summary"):
        answer = api.http.get(api.origin + "/api/v2" + path, timeout=20)
        values = {k: v for k, v in answer.json().items() if k in
                  ("revision", "runningRevision", "ready", "state", "canReturn", "version", "localChanges", "rollbackPrevious", "installedRevision", "freeBytes", "minimumFreeBytes") and not isinstance(v, dict)}
        if path == "/server/admin-summary":
            summary = answer.json()
            values["projectsWithIssues"] = summary.get("alerts", {}).get("projectsWithIssues")
            values["lastSuccessAt"] = summary.get("backup", {}).get("lastSuccessAt")
        result(f"{path} HTTP {answer.status_code} {values}")


if __name__ == "__main__":
    if sys.argv[1] == "listen":
        listen(Path(sys.argv[2]), sys.argv[3])
    from scripts.rebuild.installed_smoke import Smoke, photo
    WHOLE = True
    step, action, *args = sys.argv[1:]
    root = Path(os.environ["LIFE"])
    if action == "serving":   # also where no server answers
        attempt(action, lambda: serving({"published": PUBLISHED, "released": RELEASED, "nobody": NOBODY}[args[0]], args[1]))
        sys.exit()
    api = attempt("login", lambda: Smoke("https://localhost:8443", root))
    if api:
        attempt(action, lambda: {
            "small": small, "check-small": check_small, "work": work, "again": lambda: work(True), "admin": admin, "login": lambda: result("administrator signed in"),
            "save": lambda: snapshot(args[0], True), "compare": lambda: snapshot(args[0], False),
            "notices": lambda: keep_notices(*args), "freeze": lambda: records(True), "records": lambda: records(False), "meanwhile": decide_meanwhile,
            "last": last, "hook": lambda: hook((root / "base").read_text(encoding="utf-8")),
        }[action]())

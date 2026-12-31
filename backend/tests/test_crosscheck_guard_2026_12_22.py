"""Compare the team listener against a byte copy made before the first decision.

Run with -s to print the route inventory. Never discard decision numbers, digests,
page tokens, dates or filenames. Only the final safety assertion may xfail.
"""
import io
import json
import zipfile
from pathlib import Path
import re
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, reports, store
from backend.team_server import make_app
from backend.tests.test_review_claude_guard_2026_12_22 import line_records  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_api_v2 import imported, photos
from backend.tests.test_crosscheck_review_guard_2026_12_20 import known, require
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, terminal, upload
from backend.tests.test_review_pace_2026_12_20 import act, period, second_item
from backend.tests.test_team_server import ORIGIN, PASSWORD, http_routes, login

PROJECT = "/api/v2/projects/{project_id}"
RUN = "/inspections/{jid}"
PHOTO = RUN + "/photos/{pid}"
WORLDS = ("empty", "OK", "NG", "undo")
ROLES = ("inspector", "manager", "admin", "first")
EXTRA = {
    "/review": ["summary=true", "kind=second", "kind=inspection", "limit=1", "limit=1&offset=1",
                "summary=true&includeOtherProjects=true", "claimedOnly=true", "includeClaimed=true"],
    "/decisions": ["format=jsonl", "format=csv", "limit=1", "newestFirst=true&limit=2", "reviewedOnly=true"],
    "/decision-search": ["q=a.png&verdict=재검", "q=a.png&format=csv", "q=a.png&format=jsonl",
                         "verdict=합격", "verdict=불합격", "held=true", "q=png&limit=2", "defectType="],
    PHOTO + "/image": ["size=256", "size=2048&overlay=true"],
    RUN + "/photos": ["changedAfter=0", "order=defect&limit=1", "awaitingSecond=true",
                      "awaitingSecond=true&before=3&limit=1", "after=1&limit=1",
                      *["current=true&verdict=" + v for v in ("OK", "NG", "REVIEW")]],
}
DEFAULTS = {"/operation-trends": "days=7", "/decision-search": "q=a.png"}


def identity(why):
    """Kept as the cross-check wrote it, with a plain ``assert``. The identity it asks for is gone by the decision
    that every reader gets the same verdict and numbers."""
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason="Part B (C4): " + why)


def account(app, name):
    client = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)
    client.headers.update(login(client, name))
    return client


def waiting_photo(client, copy, pid=1):
    """The photo with its number as the inspector's list of photos gives it, whoever has decided it unseen by them."""
    row = next(r for r in client.get(copy.run + "/photos").raise_for_status().json()["items"] if r["id"] == pid)
    assert row["decision"] in (None, "NG") and row["reviewer"] is None, row    # a reject is everybody's verdict
    return dict(id=f"inspection/{copy.names['jid']}-{pid}", photoId=str(pid), revision=row["decisionRevision"],
                override=row["decision"] is None and row["verdict"] != "REVIEW")    # as the screen sends it


def take(client, copy, item):
    """Claim it where it is offered: a waiting pass is a re-check in the queue."""
    if any(i["id"] == item["id"] for i in client.get(copy.base + "/review?kind=inspection").json()["items"]):
        act(client, copy.base, item, "claim").raise_for_status()


def answer(client, copy, item, verdict):
    """The ordinary decision on that photo (on a photo that reads as a reject: the change of a verdict). The server
    records it as the second opinion where one is asked for."""
    return decide(client, copy.run, copy.summary, int(item["photoId"]), verdict, item["revision"], seen=False,
                  **({"override": True} if item["override"] else {}))


def opinion(copy, key=None):
    """The second opinion as the project stores it."""
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_verdict import project_of

    return store.read_state(project_of(copy.app.state.core, copy.names["project_id"]))["reviewResults"][key or copy.key]


def response(reply):
    # Disk free space belongs to all the tests on the host. Keep project byte counts.
    body = re.sub(rb'"freeBytes":\d+', b'"freeBytes":0', reply.content)
    if reply.request.url.path.endswith("/operation-day"):
        body = re.sub(rb'"now":"[^"]+"', b'"now":""', body)
    if reply.request.url.path.endswith("/reports"):  # the number and time of the job that was started
        body = re.sub(rb'"(id|createdAt)":"[^"]+"', rb'"\1":""', body)
    if reply.request.url.path.endswith("/label-exports/coco") and body.startswith(b"PK"):
        # Ignore only the wall clock in ZIP entry headers, preserve names, order and bytes.
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            body = tuple((entry.filename, archive.read(entry)) for entry in archive.infolist())
    return reply.status_code, tuple(reply.headers.multi_items()), body


def route_table(app):
    return sorted((m, p.removeprefix(PROJECT) if p.startswith(PROJECT) else p)
                  for m, p in http_routes(app.state.core.routes)
                  if p.startswith(PROJECT) or p in ("/api/v2/home", "/api/v2/projects"))


class Copy:
    """Same accounts, directory, run, clock bounds, identifiers and model in every arm."""

    def __init__(self, app, tmp, patch):
        self.app = app
        self.routes = route_table(app)
        stand_in(patch, held_pass)
        admin = account(app, "admin")
        self.people = {"admin": admin, "inspector": account(app, "member")}
        pid, self.base, project = goodbad(app.state.core, admin, "가림 비교")
        self.project, self.root = project, Path(project["project_dir"])
        assert tmp in self.root.parents
        for name, role in (("first", "inspector"), ("manager", "manager"), ("member", "inspector")):
            if name == "member":
                user = next(u for u in app.state.accounts.users() if u["username"] == name)
                self.member = user["id"]
            else:
                user = app.state.accounts.create_user(name, PASSWORD)
                self.people[name] = account(app, name)
            self.assign(user["id"], role)
        self.author = account(app, "first")
        admin.put(self.base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
        job = imported(admin, pid, per_label=2)
        photo = photos(admin, pid)["items"][0]["id"]
        self.run = upload(admin, self.base, ["a.png", "b.png", "c.png"])
        self.summary = terminal(admin, self.run)
        self.photo = self.run + "/photos/1"
        self.policy = self.summary["policyRevision"]
        jid = self.run.split("/")[-1]
        self.did = jid + "-1"
        self.key = "second/inspection/" + self.did + "/1"
        self.report = self.make_report(admin)
        day = admin.get(self.base + "/operation-day").json()
        self.bounds = {k: day[k] for k in ("start", "end")}
        self.names = dict(project_id=pid, pid=1, jid=jid, model_id="model", photo_id=photo, index=0,
                          bx=0, by=0, col=0, row=0, level=0, job_id=job["id"], run_id="model",
                          format="coco", rendition="preview", decision_id=self.did, action="pause")
        self.etag = self.author.get(self.photo + "/image").raise_for_status().headers["etag"]
        self.seed = tmp / "seed"
        shutil.copytree(self.root, self.seed)
        time.sleep(.45)

    def make_report(self, admin, run=None):
        report = admin.post((run or self.run) + "/reports").raise_for_status().json()
        path = self.base + "/report-jobs/" + report["id"]
        deadline = time.monotonic() + 45
        while report["state"] in ("accepted", "running"):
            assert time.monotonic() < deadline
            time.sleep(.05)
            report = admin.get(path).raise_for_status().json()
        assert report["state"] == "completed", report
        return report["id"]

    def assign(self, uid, role):
        self.people["admin"].put(self.base + "/access/assignment", json=dict(userId=uid, role=role)).raise_for_status()

    def reset(self, world, source=None):
        # On a slow machine a comparison of the records goes on after its request was answered. Without its files it would
        # fail, and every request of the next seconds would be refused.
        if running := carried._comparing.get(carried._key(self.project)):
            running[0].join(60)
        for left in range(40, -1, -1):  # the server's own periodic check may be writing a file right now
            try:
                shutil.rmtree(self.root)
                break
            except OSError:
                if not left:
                    raise
                time.sleep(.05)
        shutil.copytree(source or self.seed, self.root)
        # Another ledger is in place under a running server. It can get the file number of the one before; then only the
        # first write notices the exchange and is refused once (``carried.require_compared``). Said here instead, and the
        # records are compared here, however long it takes: no request below meets a comparison that still runs.
        folder = store.v2_dir(self.project)
        decision_records.forget(folder)
        carried.ledger_exchanged(folder)
        carried.ensure(self.project)
        if world == "empty":
            return
        said = decide(self.author, self.run, self.summary, 1, "NG" if world == "undo" else world,
                      0, visibleMs=600, seen=False)
        assert said.is_success, said.text   # which refusal, when there is one
        if world == "undo":
            self.author.delete(self.photo + "/decision", params=dict(revision=1, policyRevision=self.policy)).raise_for_status()

    def url(self, path, **values):
        if path.startswith("/report-jobs"):
            values.setdefault("job_id", self.report)
            values.setdefault("format", "html")
        template = ("" if path.startswith("/api/") else self.base) + path
        return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], self.names.get(m[1], "missing"))), template)

    def reads(self, client):
        for method, path in self.routes:
            if method != "GET":
                continue
            queries = [DEFAULTS.get(path, ""), *EXTRA.get(path, [])]
            for q in queries:
                url = self.url(path)
                params = self.bounds if path in ("/decision-summary", "/review-pace") else q
                yield path, q, response(client.get(url, params=params))
            if path.endswith("/{format}") and path.startswith("/report-jobs"):
                for fmt in ("csv", "xlsx"):
                    yield path, fmt, response(client.get(self.url(path, format=fmt)))


@pytest.fixture(scope="module")
def copy(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("compare")
    dist = tmp / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("test")
    app = make_app(tmp, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    app.state.accounts.create_user("member", PASSWORD)
    with pytest.MonkeyPatch.context() as patch:
        yield Copy(app, tmp, patch)


def inventory(answers):
    for path in sorted({p for _, p, _ in answers["empty"]}):
        cells = []
        for role in ROLES:
            keys = [k for k in answers["empty"] if k[:2] == (role, path)]
            codes = sorted({v[k][0] for k in keys for v in answers.values()})
            changed = "".join(w[0] for w in WORLDS[1:] if any(
                answers[w][k] != answers["empty"][k] for k in keys))
            cells.append("/".join(map(str, codes)) + changed)
        print("ROW", path or "/", *cells)


@pytest.fixture(scope="module")
def reads(copy):
    answers = {}
    for world in WORLDS:
        copy.reset(world)
        answers[world] = {(role, path, q): value for role, client in copy.people.items()
                          for path, q, value in copy.reads(client)}
    inventory(answers)
    for w, arm in answers.items():
        disk = json.loads(arm["inspector", "/disk-usage", ""][2])["bytes"]["runs"]
        run = json.loads(arm["inspector", RUN, ""][2])
        print("EVIDENCE", w, disk, run.get("decisionVersion"), run.get("secondChecks"))
    return answers


def attempts(c):
    """First guard on every project mutation, then realistic decisions and retries."""
    for method, path in c.routes:
        if method == "GET":
            continue
        options = {}
        if method != "DELETE":
            options["json"] = {}
        if path == PHOTO + "/decision":
            if method == "DELETE":
                options = dict(params=dict(revision=1, policyRevision=c.policy))
            else:
                options = dict(json=dict(decision="OK", revision=0, policyRevision=c.policy))
        if path == "/review/actions":
            options = dict(json=dict(action="claim", item="inspection/" + c.did))
        if path.endswith("/regions/{index}/decision"):
            options = dict(json=dict(decision="confirm", evidenceHash="0"*64))
        if path == "/photo-organize/summary":
            options = dict(json=dict(selection=dict(ids=[c.names["photo_id"]])))
        if path == "/field/candidates":
            options = dict(json=dict(decisionId=c.did, decisionRevision=1))
        if path.endswith("/confirmation"):
            options = dict(json=dict(verdict="NG", revision=0))
        yield method, path, "", options
    for op in ("claim", "takeover", "release", "agree", "disagree", "resolve", "decide"):
        yield "POST", "/review/actions", op, dict(json=dict(action=op, item=c.key, verdict="OK"))
    for rev in [None, 0, 1, 2]:
        for decision in ("OK", "NG"):
            data = dict(decision=decision)
            if rev is not None:
                data.update(revision=rev, policyRevision=c.policy, override=True)
            yield "POST", PHOTO + "/decision", f"{decision}-{rev}", dict(json=data)
    yield "POST", "/field/candidates", "no revision", dict(json=dict(decisionId=c.did))


@pytest.fixture(scope="module")
def writes(copy, tmp_path_factory):
    client = copy.people["inspector"]
    answers = {}
    for world in WORLDS:
        copy.reset(world)
        snapshot = tmp_path_factory.mktemp("writes") / world
        shutil.copytree(copy.root, snapshot)
        answers[world] = arm = {}
        for method, path, variant, kwargs in attempts(copy):
            key = method + " " + path, variant
            reply = client.request(method, copy.url(path), **kwargs)
            arm[key] = response(reply)
            sensitive = path in (PHOTO + "/decision", "/review/actions", "/field/candidates") or "/regions/" in path
            if sensitive:
                arm[key + ("retry",)] = response(client.request(method, copy.url(path), **kwargs))
            if reply.is_success or sensitive:
                while reports._pending:  # a report that was started still writes into the project
                    time.sleep(.05)
                copy.reset("empty", snapshot)
    for key in answers["empty"]:
        values = [answers[w][key] for w in WORLDS]
        if len(key) == 2 and not key[1]:
            print("WRITE", key[0] or "/", "/".join(str(v[0]) for v in values), len(set(values)))
        if len(set(values)) > 1 and len(key) == 2:
            print("WD", key, [(v[0], json.loads(v[2]).get("code") if v[0] >= 400 else "ok") for v in values])
    return answers


DIFFERENT_WRITES = [
    "DELETE " + PHOTO + "/decision", "POST /field/candidates", "POST " + PHOTO + "/decision",
    "POST /review/actions", "PUT " + PHOTO + "/regions/{index}/decision"
]


def test_other_writes(writes):
    assert all(answers.keys() == writes["empty"].keys() for answers in writes.values())
    for key in writes["empty"]:
        if key[0].endswith("/reports"):    # no report is made for a person while a photo in it is open for them, whoever decided it
            # The project has no evaluation sheet: that is said first, and alike.
            told = (404, "not_found") if "/evaluation-sheets/" in key[0] else (403, "report_photos_open")
            assert {(arm[key][0], json.loads(arm[key][2])["code"]) for arm in writes.values()} == {told}, key
        elif key[0] not in DIFFERENT_WRITES:
            assert len({arm[key] for arm in writes.values()}) == 1, key


CURRENT = known("Part B (C4): the number and the current verdict a request must name are the ones everybody reads, so a "
                "request with the earlier ones is refused after a first opinion")


@pytest.mark.parametrize("address", [
    address if "/regions/" in address else pytest.param(address, marks=CURRENT) for address in DIFFERENT_WRITES])
def test_refusal(writes, address):
    """Refusals are the same byte for byte. A call that succeeds before the person's own answer is the same except for
    the three times it states; an own decision only has to succeed alike, for what it answers may be known then."""
    def told(key, value):
        status, headers, body = value
        if status >= 400:
            return value
        if key[0].endswith("/decision"):
            return status
        return status, headers, re.sub(rb'"(claimedAt|claimExpiresAt|reviewedAt)":"[^"]*"', rb'"\1":""', body)

    cases = [k for k in writes["empty"] if k[0] == address]
    assert cases
    require(all(len({told(k, arm[k]) for arm in writes.values()}) == 1 for k in cases), address)


@pytest.mark.parametrize("role", ["manager", "admin"])
def test_read_then_claim(copy, role):
    """G1: the check is accepted, and stored as given after the first opinion could be read."""
    copy.reset("NG")
    user = copy.people[role]
    before = user.get(copy.run + "/photos").json()["items"][0]
    item = second_item(user, copy.base)
    assert item["blind"]
    act(user, copy.base, item, "claim").raise_for_status()
    after = user.get(copy.run + "/photos").json()["items"][0]
    assert (after["decision"], after["reviewer"], after["reviewedAt"]) == ("NG", None, None)    # everybody's verdict, and nobody's name
    act(user, copy.base, item, "decide", verdict="NG").raise_for_status()
    assert before["decision"] == "NG"
    assert opinion(copy)["firstOpinionHidden"] is False


def test_role_change(copy):
    """G1: whoever was a manager after the first opinion was stored gives an opinion of the second kind."""
    copy.reset("NG")
    client = copy.people["inspector"]
    copy.assign(copy.member, "manager")
    before = client.get(copy.run + "/photos").json()["items"][0]
    copy.assign(copy.member, "viewer")
    assert act(client, copy.base, {"id": copy.key}, "claim").status_code == 403
    copy.assign(copy.member, "inspector")
    item = waiting_photo(client, copy)
    take(client, copy, item)
    copy.assign(copy.member, "viewer")
    assert answer(client, copy, item, "NG").status_code == 403
    copy.assign(copy.member, "inspector")
    answer(client, copy, item, "NG").raise_for_status()
    assert before["decision"] == "NG"
    assert opinion(copy)["firstOpinionHidden"] is False


@pytest.mark.parametrize("kind", [
    "thumbnail", "head", "tile", "other", "range",
    "304",
])
def test_no_body_no_pass(copy, kind):
    copy.reset("OK")
    client = copy.people["inspector"]
    item = waiting_photo(client, copy)
    take(client, copy, item)
    url = copy.photo + "/image"
    if kind == "thumbnail":
        client.get(url + "?size=256").raise_for_status()
    elif kind == "tile":
        client.get(copy.photo + "/view/0/0/0.jpg").raise_for_status()
    elif kind == "head":
        assert client.head(url).content == b""
    elif kind == "304":
        reply = client.get(url, headers={"If-None-Match": copy.etag})
        assert reply.status_code == 304 and not reply.content
    elif kind == "range":
        reply = client.get(url, headers={"Range": "bytes=0-10"})
        if reply.status_code == 200:
            assert len(reply.content) > 11 and reply.headers["etag"] == copy.etag
            return
        assert reply.status_code in (206, 416)
    time.sleep(.45)
    result = answer(client, copy, item, "OK")
    assert result.status_code in (200, 422)
    print("PHOTO", kind, result.status_code)
    require(result.status_code == 422 and result.json()["code"] == "photo_not_shown", result.text)


def test_restart_and_same_person(copy):
    copy.reset("OK")
    first = copy.people["first"]
    assert act(first, copy.base, {"id": copy.key}, "claim").status_code in (404, 409)
    other = copy.people["inspector"]
    item = waiting_photo(other, copy)
    take(other, copy, item)
    other.get(copy.photo + "/image").raise_for_status()
    time.sleep(.45)
    tmp = copy.seed.parent
    after = account(make_app(tmp, tmp / "dist", ORIGIN), "member")
    answer(after, copy, item, "OK").raise_for_status()
    assert copy.people["manager"].get(copy.run).json()["secondChecks"]["agreed"] == 1


@pytest.mark.parametrize("first,second", [("NG", "OK"), ("OK", "NG"), ("OK", "OK"), ("NG", "NG")])
def test_settlement(copy, first, second):
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_verdict import project_of

    copy.reset(first)
    client = copy.people["inspector"]
    item = waiting_photo(client, copy)
    take(client, copy, item)
    assert copy.people["manager"].get(copy.run).json()["secondChecks"]["pending"] == 1
    if second == "OK":
        client.get(copy.photo + "/image").raise_for_status()
        time.sleep(.45)
    answer(client, copy, item, second).raise_for_status()
    state = store.read_state(project_of(copy.app.state.core, copy.names["project_id"]))
    result = state["reviewResults"][copy.key]
    assert (result["decision"], result["firstReviewer"], result["verdict"], result["who"]) == (
        first, "first", second, "member")
    assert result["at"]
    for role in ROLES:
        user = copy.people[role]
        row = user.get(copy.run + "/photos").json()["items"][0]
        ledger = user.get(copy.base + "/decision-search?q=a.png").json()["items"][0]
        event = ledger["overrideHistory"][0]
        assert event["actor"] == "first" and event["decision"] == first and event["at"]
        if first == second:
            assert row["decision"] == first and row["secondCheck"] == "agreed"
        else:
            assert row["decision"] is None and row["returnedForDisagreement"]
    disputes = copy.people["manager"].get(copy.base + "/review/disagreements").json()["items"]
    # Whoever settles the difference is given both opinions beside what is stored.
    assert disputes == ([] if first == second else [dict(result, firstOpinion=first, laterOpinion=second)])



def test_delivery_clock(copy):
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor

    copy.reset("OK")
    client = copy.people["inspector"]
    item = waiting_photo(client, copy)
    take(client, copy, item)
    waiting, release = threading.Event(), threading.Event()

    async def slow_link(scope, receive, send):
        async def hold(message):
            if message["type"] == "http.response.body" and message.get("body"):
                waiting.set()
                assert await asyncio.to_thread(release.wait, 15)
            await send(message)
        await copy.app(scope, receive, hold)

    with ThreadPoolExecutor(1) as pool:
        transport = TestClient(slow_link, base_url=ORIGIN, cookies=client.cookies)
        future = pool.submit(transport.get, copy.photo + "/image")
        try:
            assert waiting.wait(10)
            time.sleep(.45)
            result = answer(client, copy, item, "OK")
            assert not future.done()
        finally:
            release.set()
        future.result().raise_for_status()
    require(result.status_code != 200, result.text)


def test_wall_clock_jump(copy, monkeypatch):
    copy.reset("OK")
    client = copy.people["inspector"]
    item = waiting_photo(client, copy)
    take(client, copy, item)
    real = time.time
    start = time.monotonic()
    client.get(copy.photo + "/image").raise_for_status()
    with monkeypatch.context() as patch:
        patch.setattr(time, "time", lambda: real() + 2)
        result = answer(client, copy, item, "OK")
    elapsed = time.monotonic() - start
    print("CLOCK", elapsed, result.status_code)
    assert elapsed < .4
    require(not result.is_success, elapsed)


def test_no_release_on_lower_share(copy):
    """X4, closed by C3: there is no lower share. The check is off or covers every pass; anything between is refused and
    nothing that waits is released by it."""
    copy.reset("OK")
    user = copy.people["inspector"]
    assert waiting_photo(user, copy)["photoId"] == "1"
    admin = copy.people["admin"]
    # Use several actual decisions. No knowledge of the sampling algorithm.
    for pid in (2, 3):
        decide(copy.author, copy.run, copy.summary, pid, "OK", 0).raise_for_status()
    assert admin.get(copy.run).json()["secondChecks"]["pending"] == 3
    refused = admin.put(copy.base + "/review/settings", json={"secondCheckPercent": 1})
    assert (refused.status_code, refused.json()["code"]) == (422, "second_check_value"), refused.text
    assert admin.get(copy.run).json()["secondChecks"]["pending"] == 3
    rows = user.get(copy.run + "/photos").json()["items"]
    print("LOWER", sum(r.get("decision") == "OK" for r in rows))
    waiting = admin.get(copy.run + "/photos").json()["items"]    # only managers are told that a decision waits
    require(all(r.get("decision") is None for r in rows) and all(r.get("secondCheck") == "pending" for r in waiting), rows)


@pytest.fixture(scope="module")
def assistant(copy):
    from backend.tests.test_assistant_product_journeys import start_journey
    from backend.tests.test_team_assistant import wait, BASE

    answers = {}
    project, jid = copy.names["project_id"], copy.names["jid"]
    target = dict(project_id=project, jid=jid)
    # The lifespan-aware client shuts down its inspection workers on exit. Give it
    # a separate application so later tests can still start jobs in the original.
    root = copy.seed.parent
    dialogue = make_app(root, root / "dist", ORIGIN)
    with TestClient(dialogue, base_url=ORIGIN) as user:
        user.headers.update(login(user, "member"))
        for world in WORLDS:
            copy.reset(world)
            seen = {}

            def preview(ctx):
                for event in ctx["history"]:
                    if event.get("tool") in ("inspection_results", "review_queue", "inspection_image"):
                        seen[event["tool"]] = event["result"]
                return dict(**target, pid=1, body=dict(decision="NG"))

            steps = [("inspection_results", target), ("review_queue", dict(project_id=project)),
                     ("inspection_image", dict(**target, pid=1)), ("review_inspection", preview),
                     ("final", dict(text="확인했습니다."))]
            rid, provider = start_journey((dialogue, user), "검사 사진을 확인하고 불합격으로 확정하십시오.",
                                          steps, project=project)
            view = wait(user, rid, "approval", "done", "failed")
            print("ASSIST", world, provider.calls, view["state"], list(seen),
                  [e["type"] for e in view["events"]])
            assert "inspection_results" in seen and "inspection_image" in seen and "review_queue" in seen
            assert user.get(BASE + "/runs/" + rid + "/events?after=1").is_success
            if view["state"] == "approval":
                user.post(BASE + "/runs/" + rid + "/cancel", json={}).raise_for_status()
            answers[world] = (seen, view)
            if world == "OK":
                item = waiting_photo(user, copy)
                take(user, copy, item)
                time.sleep(.45)
                rejected = answer(user, copy, item, "OK")
                assert rejected.status_code == 422 and rejected.json()["code"] == "photo_not_shown"
    return answers


@pytest.mark.parametrize("tool", ["inspection_results", "review_queue", "approval"])
@known("Part B (C4): the assistant reads the verdict, the number and the queue everybody reads, and those follow a first opinion")
def test_assistant(assistant, tool):
    def value(world):
        seen, view = assistant[world]
        if tool == "approval":
            return view["state"]
        if tool == "review_queue":
            return seen[tool]["counts"]
        row = seen[tool]["items"][0]
        return row["reasonCode"], row["decisionRevision"]

    require(value("empty") == value("OK") == value("NG"), tool)



DIFFERENT_READS = [
    "/review", "/decisions", "/decision-search", "/disk-usage", "/inspections", RUN,
    RUN + "/photos", RUN + "/rows", RUN + "/results.csv",
]
PRIVILEGED = ["/api/v2/home", "/decision-summary", "/drift", "/operation-trends", "/review-pace"]


@identity("the start screen and the totals count what everybody counts, so they follow a first opinion")
def test_other_reads(reads, copy):
    expected = {p for m, p in copy.routes if m == "GET"}
    for role in ROLES:
        for world, arm in reads.items():
            assert {p for r, p, _ in arm if r == role} == expected
            for key, value in arm.items():
                if key[0] != role:
                    continue
                assert value[0] != 500, key
                if key[1] in DIFFERENT_READS or role != "inspector" and key[1] in PRIVILEGED:
                    continue
                assert value == reads["empty"][key], (role, world, key)


def test_no_total_is_refused_because_something_waits(reads):
    """The end of the cross-check's ``test_other_reads``, which expected 403 here (G9, withdrawn). A report says who
    decided what: it is the one file that is refused while a photo in it is open for the reader, and alike whether nobody
    or somebody else has decided it."""
    for path, status in (("/operation-trends", 200), ("/drift", 200), ("/decision-summary", 200),
                         ("/report-jobs/{job_id}/{format}", 403)):
        # Only the format this report does not have is not found.
        for world in reads:
            found = {v[0] for (r, p, _), v in reads[world].items() if r == "inspector" and p == path} - {404}
            assert found == {status}, (world, path)


@pytest.mark.parametrize("path", DIFFERENT_READS)
@known("Part B (C4): the current verdict and every number follow a first opinion for every reader")
def test_unchanged_read(reads, path):
    keys = [k for k in reads["empty"] if k[:2] == ("inspector", path)]
    assert keys and any(reads["empty"][k][0] == 200 for k in keys)
    require(all(reads["empty"][k] == reads["OK"][k] == reads["NG"][k] for k in keys), path)


@pytest.mark.parametrize("path,q", [("/decisions", ""), ("/decisions", "format=jsonl"),
                                   ("/decisions", "format=csv"), ("/decision-search", "q=a.png")])
@known("Part B (C4): nothing waits for a second person after an undo, so the history of the record is read by everybody")
def test_withdrawn(reads, path, q):
    status, _, body = reads["undo"]["inspector", path, q]
    assert status == 200
    if q.startswith("format="):
        require(b"first" not in body or b"NG" not in body, path)
    else:
        history = json.loads(body)["items"][0]["overrideHistory"]
        require(not any(e.get("decision") == "NG" and e.get("actor") == "first" for e in history), history)


@pytest.mark.parametrize("path", ["/inspections", RUN, RUN + "/photos", RUN + "/rows", "/disk-usage"])
@known("Part B (C4): a verdict that was given and taken back leaves its number and its history to every reader")
def test_withdrawn_metadata(reads, path):
    key = ("inspector", path, "")
    require(reads["empty"][key] == reads["undo"][key], path)


@pytest.mark.parametrize("role", ["manager", "admin"])
@known("Part B (C4): a number is the same for every reader, so the pace counts a first opinion at once")
def test_pace_during_assignment(copy, role):
    user = copy.people[role]
    copy.reset("empty")
    decide(copy.author, copy.run, copy.summary, 2, "NG", 0, visibleMs=610).raise_for_status()
    act(user, copy.base, second_item(user, copy.base), "claim").raise_for_status()
    bounds = period()
    before = user.get(copy.base + "/review-pace", params=bounds).raise_for_status()
    decide(copy.author, copy.run, copy.summary, 1, "NG", 0, visibleMs=610).raise_for_status()
    after = user.get(copy.base + "/review-pace", params=bounds)
    row = user.get(copy.run + "/photos").json()["items"][0]
    assert (row["decision"], row["reviewer"]) == ("NG", None)
    require(response(before) == response(after), (before.json(), after.json()))


# With a kept photo a statement is refused for everybody, so nothing is told there any more.
@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("kept", [True, pytest.param(False, marks=known(
    "X10 (G6), closes with the trunk's switch of the part statement. The same part statement discloses that another person passed this line record"))])
def test_line_statement(line_records, kept):  # noqa: F811
    _, client, by, put, first_pass, confirm = line_records
    replies = []
    for pending in (False, True):
        base, decision = put(kept)
        if pending:
            first_pass(base, decision, kept)
        by("member")
        queue = client.get(base + "/review?kind=line").json()["items"]
        item, = [r for r in queue if r["id"] == "line/" + decision]
        reply = confirm(base, decision, revision=item["revision"], verdict="OK", partChecked=True, note="직접 확인")
        assert reply.status_code in (200, 422)
        replies.append((reply.status_code, reply.json().get("code")))
    print("LINE", kept, replies)
    require(replies[0] == replies[1], replies)


@identity("a manager who holds a check reads the same totals as everybody, and those follow a first opinion")
def test_holding_other_blind_checks(copy, tmp_path):
    """Keep both privileged accounts blind in *both* worlds, even with no decision on photo one."""
    copy.reset("empty")
    holders = ("manager", "admin")
    for pid, role in enumerate(holders, 2):
        decide(copy.author, copy.run, copy.summary, pid, "NG", 0).raise_for_status()
        user = copy.people[role]
        item = next(i for i in user.get(copy.base + "/review?kind=second").json()["items"]
                    if i["photoId"] == str(pid))
        act(user, copy.base, item, "claim").raise_for_status()
    snapshot = tmp_path / "both"
    shutil.copytree(copy.root, snapshot)
    arms = {}
    for world in WORLDS:
        copy.reset(world, snapshot)
        arms[world] = {(r, p, q): v for r in holders for p, q, v in copy.reads(copy.people[r])}
    changed = {k[:2] for k in arms["empty"] if any(a[k] != arms["empty"][k] for a in arms.values())}
    print("HELD", sorted(changed))
    assert not {p for r, p in changed} - set(DIFFERENT_READS) - {"/review-pace"}
    for role in holders:
        for world in ("OK", "NG"):
            record = json.loads(arms[world][role, RUN + "/photos", ""][2])["items"][0]
            assert record["decision"] == (None if world == "OK" else "NG") and record["reviewer"] is None


@pytest.mark.parametrize("role", ["manager", "admin"])
@pytest.mark.parametrize("path", ["/api/v2/home", "/operation-trends", "/decision-summary", "/drift"])
def test_eligible_before_claim(reads, copy, role, path):
    """G1: a manager reads the first opinion on these addresses, so theirs is never stored as given without it."""
    key, = [k for k in reads["empty"] if k[:2] == (role, path)]
    assert {arm[key][0] for arm in reads.values()} == {200}
    copy.reset("NG")
    user = copy.people[role]
    item = second_item(user, copy.base)
    act(user, copy.base, item, "claim").raise_for_status()
    act(user, copy.base, item, "decide", verdict="NG").raise_for_status()
    assert opinion(copy)["firstOpinionHidden"] is False


def test_retroactive_draw(copy):
    """G1: an opinion on a decision drawn by a later raise is stored as given after the first could be read."""
    copy.reset("empty")
    settings = copy.base + "/review/settings"
    admin = copy.people["admin"]
    user = copy.people["inspector"]
    admin.put(settings, json=dict(secondCheckPercent=0)).raise_for_status()
    decide(copy.author, copy.run, copy.summary, 1, "NG", 0).raise_for_status()
    earlier = user.get(copy.run + "/photos").json()["items"][0]
    admin.put(settings, json=dict(secondCheckPercent=100)).raise_for_status()
    item = waiting_photo(user, copy)
    take(user, copy, item)
    answer(user, copy, item, "NG").raise_for_status()
    assert earlier["decision"] == "NG"
    assert opinion(copy)["firstOpinionHidden"] is False


def test_unrelated_row_numbers(copy):
    results = []
    for world in WORLDS:
        copy.reset(world)
        user = copy.people["inspector"]
        other = decide(user, copy.run, copy.summary, 2, "NG", 0).raise_for_status().json()
        retry = decide(user, copy.run, copy.summary, 2, "NG", 0)
        assert retry.status_code == 409
        results.append((other["id"], other["decisionRevision"], response(retry)))
    assert len(set(results)) == 1



def test_withdrawn_memo(copy):
    """Closed: a decision on an inspected photo takes no memo any more, so none is left in its history."""
    copy.reset("empty")
    memo = "뒷면의 긁힘을 부품에서 직접 확인했습니다."
    refused = decide(copy.author, copy.run, copy.summary, 2, "OK", 0, partChecked=True, note=memo)
    assert (refused.status_code, refused.json()["code"]) == (422, "part_check_not_for_photos"), refused.text
    decide(copy.author, copy.run, copy.summary, 2, "OK", 0).raise_for_status()
    user = copy.people["inspector"]
    search = copy.base + "/decision-search?q=b.png"
    assert memo not in user.get(search).raise_for_status().text
    copy.author.delete(copy.run + "/photos/2/decision",
                       params=dict(revision=1, policyRevision=copy.policy)).raise_for_status()
    history = user.get(search).raise_for_status().json()["items"][0]["overrideHistory"]
    require(not any(e.get("note") == memo for e in history), history)



def test_unrelated_report(copy):
    copy.reset("empty")
    admin = copy.people["admin"]
    other = upload(admin, copy.base, ["isolated.png"])
    summary = terminal(admin, other)
    decide(copy.author, other, summary, 1, "NG", 0).raise_for_status()
    item = second_item(admin, copy.base)
    act(admin, copy.base, item, "claim").raise_for_status()
    act(admin, copy.base, item, "decide", verdict="NG").raise_for_status()
    assert admin.get(other).json()["secondChecks"]["agreed"] == 1
    original = copy.run
    report = copy.make_report(admin, other)
    path = copy.base + "/report-jobs/" + report + "/html"
    reader = copy.people["inspector"]
    before = reader.get(path)
    admin.post(original + "/archive").raise_for_status()
    admin.delete(original).raise_for_status()
    after = reader.get(path)
    after.raise_for_status()
    require(before.status_code == 200, before.status_code)

"""The three rules of the comparison of the customer journey (scripts/acceptance/customer_api.py), each with its own cases:
what no rule names is a difference, an answer is read strictly before it is compared, and things are matched one to one by
their identity in every project (docs/rebuild/customer-life-2026-12-30.md, section 8). All answers are synthetic."""
from copy import deepcopy
import io
import json
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace
import zipfile

from PIL import Image
import pytest

from backend.tests.test_closed_release_answers_2026_12_30 import comparison
from backend.tests.test_crosscheck_comparison_2026_12_30 import ADMIN, M, P, R, attempt, blob, compare, observe, queue  # noqa: F401
from scripts.acceptance import customer_api as life
from scripts.rebuild.installed_smoke import photo

SCRIPTS = Path(life.__file__).parent


# ---------- an answer is read strictly before it is compared, on either side

def file_of(image, kind="PNG", **options):
    out = io.BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def archive(*names):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as bundle:
        for name in names:
            bundle.writestr(name, "x")
    return out.getvalue()


PNG = photo(400, "good")[0]
HTML = b"<!doctype html><html><body>error</body></html>"
GOOD = {"/access": b'{"users":[]}', "/decisions?format=jsonl": b'{"a":1}\n', "/decisions?format=csv": b"a,b\n1,2\n",
        "/photos/1/original": PNG, "/models/m/package": archive("a", "b"),
        "/inspections/r/archive": b'{"id":"r","archivedAt":null}', "/report-jobs/1/html": HTML,
        "/snapshots/1/export": b"a\n1\n", "/models/m/explanations/photos/1": PNG}


@pytest.mark.parametrize("path", GOOD)
def test_a_body_of_its_kind_is_read(path):
    assert life.unread("/api/v2" + P + path, GOOD[path]) is None


@pytest.mark.parametrize("path, body, said", [
    ("/access", b'{"users":[],"users":[]}', "names a key twice users"),
    ("/access", b'{"a":[{"verdict":"OK","verdict":"NG"}]}', "names a key twice verdict"),
    ("/access", HTML, "is no JSON"), ("/access", b"", "is no JSON"), ("/access", b'{"rate":NaN}', "is no JSON"),
    ("/access", b'{"code":"internal_error","message":"x"}', "tells an error with status 200"),
    ("/decisions?format=jsonl", b'{"a":1,"a":1}\n', "names a key twice a"), ("/decisions?format=jsonl", b"[1]\n", "is no lines of JSON"),
    ("/decisions?format=csv", HTML, "is no CSV"), ("/decisions?format=csv", b"a,a\n1,1\n", "names a column twice a"),
    ("/photos/1/original", HTML, "is no picture"), ("/photos/1/original", PNG[:200], "is no picture"),
    ("/models/m/package", HTML, "is no zip"), ("/inspections/r/archive", HTML, "is no JSON"), ("/report-jobs/1/html", b"{}", "is no HTML"),
    ("/models/m/explanations/photos/1", b'{"available":true,"available":false}', "names a key twice available")])
def test_the_same_unreadable_body_on_both_sides_is_no_agreement(tmp_path, monkeypatch, path, body, said):
    """Before: equal bytes were equal answers, whatever they were."""
    errors = []
    before = tmp_path / "before"
    before.mkdir()
    url = "/api/v2" + P + path
    for name, value in dict(urls=json.dumps([url]), events="[]", sorted="{}").items():
        (before / name).write_text(value)
    (before / "0").write_bytes(body)
    (before / "0.status").write_text("200")
    api = SimpleNamespace(origin="", http=SimpleNamespace(get=lambda url, timeout: SimpleNamespace(status_code=200, content=body)))
    for name, value in dict(root=tmp_path, step="compare", api=api, get=lambda path: dict(items=[]), fail=errors.append, service=lambda: None,
                            verify_passes=lambda copies: None, expected_copies=dict).items():
        monkeypatch.setattr(life, name, value, raising=False)
    life.snapshot("before", False)
    assert any(error.endswith(said) and "the earlier answer" not in error for error in errors), errors
    assert any(error.endswith("the earlier answer " + said) for error in errors), errors


def asked(tmp_path, monkeypatch, path, status, code, *, step="compare", task="classification"):
    """What the comparison says of an address that is refused in the same way before and after."""
    errors, before, url = [], tmp_path / "before", "/api/v2" + path
    before.mkdir()
    (tmp_path / "base").write_text(P)
    refused = json.dumps(dict(code=code, message="x")).encode()
    for name, value in dict(urls=json.dumps([url]), events="[]", sorted="{}").items():
        (before / name).write_text(value)
    (before / "0").write_bytes(refused)
    (before / "0.status").write_text(str(status))
    api = SimpleNamespace(origin="", http=SimpleNamespace(get=lambda url, timeout: SimpleNamespace(status_code=status, content=refused)))
    project = dict(id=P.rpartition("/")[2], name="a b c", task=task)
    for name, value in dict(root=tmp_path, step=step, api=api, get=lambda path: dict(items=[project]), fail=errors.append,
                            service=lambda: None, verify_passes=lambda copies: None, expected_copies=dict).items():
        monkeypatch.setattr(life, name, value, raising=False)
    life.snapshot("before", False)
    return [error for error in errors if "refused" in error]


@pytest.mark.parametrize("step", ["compare", "return", "restore-1", "reinstall"])
@pytest.mark.parametrize("path, status, code", [
    (P, 403, "forbidden"), (P + "/decisions", 404, "not_found"), (P + "/access", 401, "unauthorized"), (R + "/photos", 422, "invalid_request"),
    (P + "/label-drafts", 403, "forbidden"), (P + "/label-drafts", 422, "invalid_request"), (P + "/review/label-check", 403, "invalid_request"),
    (P + "/evaluation-sheet-preview", 409, "evaluation_sheet_unavailable"), ("/server/backups", 403, "forbidden")])
def test_the_same_refusal_on_both_sides_is_no_agreement(tmp_path, monkeypatch, step, path, status, code):
    assert asked(tmp_path, monkeypatch, path, status, code, step=step)


@pytest.mark.parametrize("path, status, code, task, step, right", [
    (P + "/label-drafts", 422, "invalid_task", "classification", "compare", True),
    (P + "/label-drafts", 422, "invalid_task", "detection", "compare", False),   # where boxes are drawn it has to be read
    (M + "/prelabel-calibration", 422, "detection_required", "segmentation", "compare", True),
    (M + "/prelabel-calibration", 422, "detection_required", "detection", "compare", False),
    (P + "/ocr/region-draft", 404, "not_found", "detection", "restore-2", True),
    (M + "/explanations/photos/1", 404, "not_found", "classification", "return", True),   # the published version draws fewer maps
    (M + "/explanations/photos/1", 404, "not_found", "classification", "restore-1", False),
    (P + "/line-response", 403, "line_not_offered", "classification", "reinstall", True),
    (P + "/line-response", 403, "line_not_offered", "classification", "return", False),
    (P + "/label-imports/folders", 422, "unsupported_task", "anomaly", "reinstall", True),
    (P + "/label-imports/folders", 422, "unsupported_task", "classification", "reinstall", False),
    (P + "/report-jobs/1", 404, "not_found", "classification", "reinstall", False)])   # the published data names this report
def test_a_refusal_with_a_reason_belongs_to_its_project_and_its_step(tmp_path, monkeypatch, path, status, code, task, step, right):
    assert (asked(tmp_path, monkeypatch, path, status, code, step=step, task=task) == []) is right


def test_a_report_made_after_the_backup_is_not_there_after_a_restore(tmp_path, monkeypatch):
    (tmp_path / "before").mkdir()
    (tmp_path / "before/urls").write_text(json.dumps(["/api/v2" + P + "/report-jobs/old"]))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    monkeypatch.setattr(life, "step", "reinstall", raising=False)
    for name, right in (("new", True), ("old", False)):
        for form in ("", "/html", "/xlsx"):
            assert life.may_refuse(f"/api/v2{P}/report-jobs/{name}{form}", 404, "not_found", {}) is right


def test_a_file_twice_in_an_archive_is_refused(recwarn):
    assert life.unread("/api/v2" + M + "/package", archive("a", "a")) == "is no zip"


def test_a_preview_may_be_compressed_in_another_way_and_shows_the_same_photo():
    """The published previews halve the colour, those of this release do not. Every other photo of the same journey differs
    by more than that, and so do a black picture and a smaller one."""
    photos = [Image.open(io.BytesIO(photo(400 + i, kind)[0])) for i in range(6) for kind in ("good", "defect")]
    for i, one in enumerate(photos):
        for quality in (75, 90):
            assert life.same_picture(file_of(one, "JPEG", quality=quality, subsampling=2), file_of(one, "JPEG", quality=92, subsampling=0))
        for other in photos[i + 1:]:
            assert not life.same_picture(file_of(one, "JPEG", quality=90), file_of(other, "JPEG", quality=90)), i
    assert not life.same_picture(PNG, file_of(Image.new("RGB", photos[0].size)))
    assert not life.same_picture(PNG, file_of(photos[0].resize((96, 64))))


def test_the_map_of_a_decision_is_fetched(monkeypatch):
    url = "/api/v2" + M + "/explanations/photos/1"
    told = json.dumps(dict(available=True, mapUrl=url + "/map.png", reasonCode=None)).encode()
    monkeypatch.setattr(life, "step", "compare", raising=False)
    for before in (PNG, blob(dict(code="not_found")), blob(dict(code="explanation_unavailable"))):
        assert life.explained(life.MODEL + "/explanations/photos/*", before, told, url)
        assert not life.explained(life.MODEL + "/explanations/photos/*", before, told, url.replace("/1", "/2"))
    asked = []
    answers = [(200, PNG, True), (200, HTML, False), (422, b"{}", False), (200, file_of(Image.new("RGB", (2, 2)), "JPEG"), False)]
    for status, body, right in answers:
        def get(place, timeout):
            asked.append(place)
            return SimpleNamespace(status_code=status, content=body)
        monkeypatch.setattr(life, "api", SimpleNamespace(origin="", http=SimpleNamespace(get=get)), raising=False)
        assert life.drawn(url, told) is right
    assert {*asked} == {url + "/map.png"}


# ---------- one to one, by identity, in every project

def text(**values):
    return dict(decisionId="a", project="p", verdict="불합격", humanVerdict="NG", photoHash="1") | values


@pytest.mark.parametrize("kept, sent, right", [
    ({}, {}, True), ({}, dict(verdict="재검"), False), ({}, dict(verdict="합격"), False),
    ({}, dict(photoHash="2"), False), ({}, dict(decisionId="b"), False), ({}, dict(humanVerdict="OK"), False),
    ({}, dict(noticeRevision=7, reasons=["NG"]), True),   # what the text is written with when it leaves
    (dict(verdict="합격", humanVerdict="OK"), dict(verdict="합격", humanVerdict="OK"), True),
    (dict(verdict="합격", humanVerdict="OK"), dict(verdict="합격", humanVerdict=None), False),
    (dict(verdict="합격", humanVerdict=None), dict(verdict="재검", humanVerdict=None), True),   # held by this release
    (dict(verdict="합격", humanVerdict=None), dict(verdict="불합격", humanVerdict=None), False),
    (dict(verdict="재검", humanVerdict=None), dict(verdict="불합격", humanVerdict=None), False)])
def test_a_delivery_says_what_waited_under_its_number(kept, sent, right):
    kept = text(**kept)
    sent = dict(kept, **sent, delivery="1")
    backup, now = queue(texts=[[1, kept]]), queue(waiting=[], attempts=[attempt()])
    assert ("a notice arrived that says something else than the one that waited"
            in life.receipts_match(backup, now, [sent], 0)) is not right


def test_an_alert_keeps_its_facts_and_not_its_sentence():
    kept = dict(type="drift_alert", project="p", day="2026-12-30", value=1, message="a")
    waited = queue(waiting=[[1, "drift_alert", 0, None]], texts=[[1, kept]])
    assert not life.says_otherwise(waited, 1, dict(kept, message="b", delivery="1"))
    for change in (dict(value=2), dict(day="2026-12-29"), dict(level="new")):
        assert life.says_otherwise(waited, 1, dict(kept, delivery="1", **change))


def test_a_pass_under_a_new_number_needs_a_person():
    now = queue(last=2, waiting=[], attempts=[attempt(2), attempt(1)])
    for human, right in (("OK", True), (None, False), ("NG", False)):
        events = [dict(delivery="1", decisionId="a"), dict(delivery="2", decisionId="b", verdict="합격", humanVerdict=human)]
        assert ("a pass went out that no person gave" in life.receipts_match(queue(), now, events, 0)) is not right


@pytest.mark.parametrize("later, right", [(text(), True), (text(verdict="합격", humanVerdict="OK"), False), (text(decisionId="b"), False)])
def test_a_later_number_says_the_same(later, right):
    row = [2, "decision", 0, later["decisionId"]]
    now = queue(last=2, waiting=[row], texts=[[2, later]])
    assert ("a waiting notice is lost" in life.notices_follow(queue(texts=[[1, text()]]), now, [])) is not right


def test_what_arrived_accounts_for_the_same_record_only():
    now = queue(waiting=[], attempts=[])
    assert "a waiting notice is lost" in life.notices_follow(queue(), now, [dict(delivery="1", decisionId="b")])
    assert "a waiting notice is lost" in life.notices_follow(queue(), now, [dict(delivery="1", type="drift_alert", decisionId="a")])
    failed = queue(waiting=[], failed=[[1, "drift_alert"]])
    assert "a failed notice is lost" in life.notices_follow(failed, queue(waiting=[], failed=[[1, "certificate_ending"]]), [])


def test_receipts_between_the_snapshot_and_the_backup_have_their_attempts():
    """The attempts known when the receipts were counted decide which are new, not those of the later backup."""
    first = [1, "2026-12-30T01:00:01Z", 1, None, "timeout", "decision"]
    backup, now = queue(waiting=[[1, "decision", 1, "a"]], attempts=[first]), queue(waiting=[], attempts=[attempt(1, 2), first])
    twice = [dict(delivery="1", decisionId="a")] * 2
    assert not life.receipts_match(backup, now, twice, 0, [])
    assert life.receipts_match(backup, now, twice, 0, [first])


FAILED = [1, "2026-12-30T01:00:00Z", 1, None, "timeout", "decision"]


def two(**second):
    return queue(others=dict(q=queue(**second)))


OTHER = {
    "it lost a decision": (two(), two(waiting=[]), "a waiting notice is lost"),
    "it says another verdict": (two(bodies=[[1, "x"]]), two(bodies=[[1, "y"]]), "a waiting notice says something else"),
    "it is gone": (two(), queue(others={}), "the queue is gone"),
    "it joined": (queue(others={}), two(), "a project sends to a receiver that nobody registered"),
    "an attempt is gone": (two(attempts=[FAILED], waiting=[[1, "decision", 1, "a"]]), two(waiting=[[1, "decision", 1, "a"]]),
                              "the attempts do not continue those of the backup")}


@pytest.mark.parametrize("then, now, said", OTHER.values(), ids=OTHER)
def test_the_queue_of_every_project_is_followed(compare, tmp_path, monkeypatch, then, now, said):  # noqa: F811
    observe(tmp_path, monkeypatch, then, now, [])
    assert f"notices of project 1: {said}" in compare({}, {})
    observe(tmp_path, monkeypatch, then, then, [])
    assert compare({}, {}) == []


def test_a_receipt_counts_in_its_own_project(compare, tmp_path, monkeypatch):  # noqa: F811
    then, now = two(), queue(waiting=[], attempts=[attempt()], others=dict(q=queue()))
    event = dict(delivery="1", decisionId="a", project="p")
    observe(tmp_path, monkeypatch, then, now, [event])
    assert compare({}, {}) == []
    gone = queue(waiting=[], attempts=[attempt()], others=dict(q=queue(waiting=[])))
    observe(tmp_path, monkeypatch, then, gone, [dict(event, project="q")])
    errors = compare({}, {})
    assert "notices of project 1: a notice arrived without an attempt of its own" in errors
    assert "notices: a recorded delivery did not arrive, or its notice still waits" in errors
    observe(tmp_path, monkeypatch, then, now, [event, dict(event, project="z")])
    assert "notices: one arrived for a project that has no queue" in compare({}, {})


def held(count, named):
    return dict(alerts=dict(heldAlerts=count, projectIdsByAlert=dict(heldAlerts=named), projectsWithIssues=len(named),
                            affectedProjects=[dict(id=one) for one in named]))


def test_the_page_of_the_server_names_the_projects_of_all_queues(tmp_path, monkeypatch):
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    (tmp_path / "base").write_text(P)
    alert = queue(address=False, waiting=[[1, "drift_alert", 0, None]])
    both = dict(alert, others=dict(q=alert))
    assert not life.notices_told(ADMIN, held(2, ["p", "q"]), both, both)
    for wrong in (held(1, ["p"]), held(2, ["p"]), held(2, ["p", "p"]), held(2, ["p", "z"])):
        assert life.notices_told(ADMIN, wrong, both, both)


@pytest.mark.parametrize("change", [
    dict(projectsWithIssues=0), dict(projectsWithIssues=2), dict(affectedProjects=[]), dict(affectedProjects=[dict(id="p"), dict(id="p")]),
    dict(copyNotices=0), dict(projectIdsByAlert={}), dict(projectIdsByAlert=dict(copyNotices=["p", "p"])), dict(projectIdsByAlert=dict(other=["p"])),
    dict(affectedProjects=[dict(id="p"), dict(id="q")], projectsWithIssues=2)])
def test_the_page_of_the_server_counts_what_it_lists(change):
    right = dict(copyNotices=1, projectsWithIssues=1, affectedProjects=[dict(id="p")], projectIdsByAlert=dict(copyNotices=["p"]))
    assert not life.miscounted(dict(alerts=right))
    assert life.miscounted(dict(alerts=dict(right, **change)))


@pytest.mark.parametrize("step", ["restore-1", "restore-2"])
def test_nothing_arrives_after_the_last_server_with_an_address_was_stopped(compare, tmp_path, monkeypatch, step):  # noqa: F811
    frozen, event = queue(address=False), dict(delivery="1", decisionId="a")
    observe(tmp_path, monkeypatch, frozen, frozen, [event])
    (tmp_path / f"{step}.received").write_text(json.dumps(event) + "\n")
    assert compare({}, {}, step=step) == []
    (tmp_path / f"{step}.received").write_text("")
    assert "notices: one arrived while no server knew the address" in compare({}, {}, step=step)


# ---------- the scripts

def shell(tmp_path, code):
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + code], cwd=tmp_path, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("head, running, right", [("old", "old", True), ("new", "new", False), ("old", "new", False)])
def test_a_return_ends_at_the_published_version(tmp_path, head, running, right):
    script = (SCRIPTS / "customer_life.sh").read_text(encoding="utf-8")
    function = script[script.index("return_old() {"):script.index("\nrestore() {")]
    (tmp_path / "return-list.log").write_text("tool --accept-loss 0123456789abcdef now\n")
    done = shell(tmp_path, function + f"""
LIFE=$PWD src=$PWD old=old MV_RELEASE=new
systemctl() {{ :; }}
git() {{ echo {head}; }}
health() {{ echo {running}; }}
python3() {{ if [[ $2 == return-list ]]; then return 3; fi; }}
ready() {{ :; }}
api() {{ echo "api $*"; }}
upgrade() {{ echo upgrade; }}
fail() {{ echo FAILED; }}
return_old
echo finished
""")
    assert (done.returncode == 0) is right, done
    assert ("api compare before\nupgrade\nfinished" in done.stdout) is right and ("FAILED" in done.stdout) is not right


@pytest.mark.parametrize("fault", [None, "wrong pass", "other content", "a third pass"])
def test_the_copies_after_a_return_are_followed_by_photo_and_content(tmp_path, fault):
    script = (SCRIPTS / "upgrade_comparison.sh").read_text(encoding="utf-8")
    functions = script[script.index("copies() {"):script.index("\nrc=0; upgrade", script.index("copies_follow() {"))]
    folder = tmp_path / "out/검사본"
    for i in range(10):
        file = folder / ("합격" if i < 2 or fault == "a third pass" and i == 5 else "불합격") / f"{i}-{i}.png"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(bytes([i]))
    (tmp_path / "photos").write_text("0-0.png\n1-1.png\n불합격\n", encoding="utf-8")
    (tmp_path / "log").write_text("합격 폴더의 사본 1장을 뺐습니다\n", encoding="utf-8")
    moved = 0 if fault == "wrong pass" else 1
    change = "printf x > 'out/검사본/합격/0-0.png'" if fault == "other content" else ":"
    done = shell(tmp_path, f"""root=$PWD
{functions}
copies_expected
mv 'out/검사본/합격/{moved}-{moved}.png' 'out/검사본/불합격/'
{change}
copies_follow log
echo finished""")
    assert ("finished" in done.stdout) is (fault is None), done


# ---------- what no rule names is a difference

RUNS = json.loads((Path(__file__).parent / "fixtures/held_passes_answers.json").read_text(encoding="utf-8"))
NO_LINE = json.loads((Path(__file__).parent / "fixtures/closed_release_answers.json").read_text(encoding="utf-8"))
REAL = [(name, path) for name, answers in (("held", RUNS), ("no line", NO_LINE)) for path in answers["compare"]
        if path in answers["before"]]


@pytest.fixture(params=["compare", "restore-1", "restore-2"])
def told(request, tmp_path, monkeypatch, capsys):
    def read(answers, path, change):
        refused = comparison(answers["before"], tmp_path, monkeypatch, capsys)
        assert refused("compare", answers["compare"]) == []
        new = deepcopy(answers["compare"])
        new[path] = change(new[path])
        return refused(request.param, new)
    return read


@pytest.mark.parametrize("value", [None, False, 0, "OK"])
@pytest.mark.parametrize("name, path", REAL)
def test_a_field_that_nobody_named_is_refused_in_every_answer(tmp_path, monkeypatch, capsys, name, path, value):
    """Also one that says nothing: whoever adds it says here what it is."""
    answers = RUNS if name == "held" else NO_LINE
    refused = comparison(answers["before"], tmp_path, monkeypatch, capsys)
    assert refused("compare", answers["compare"]) == []
    new = deepcopy(answers["compare"])
    if isinstance(body := new[path], str):
        if path.endswith("jsonl"):
            new[path] = "".join(json.dumps(dict(json.loads(line), surprise=value)) + "\n" for line in body.splitlines())
        else:
            head, *lines = body.splitlines()
            new[path] = "\n".join([head + ",surprise", *(line + "," + str(value or "") for line in lines)]) + "\n"
    else:
        body["surprise"] = value
    assert any("surprise+ no rule names" in line for line in refused("compare", new)), path


SPOILT = {
    "a bucket of an inspection": ("/projects/project1/inspections/run4", lambda body: body["counts"].update(SKIP=0)),
    "a verdict of a day": ("/projects/project1/drift", lambda body: body["days"][-1]["verdictMix"].update(새=0)),
    "a line of the queue": ("/projects/project1/review", lambda body: body["counts"].update(other=1)),
    "deep in a policy": ("/projects/project1/review/settings", lambda body: body["validationPolicy"]["counts"].update(ignored=1)),
    "in a point of the chart": ("/projects/project1/models/job_model1/evaluation-charts", lambda body: body["preview"]["sweep"][0].update(ok=1)),
    "beside a certification": ("/home", lambda body: body["items"][0]["passCriterion"]["certification"].update(until="2027")),
    "a certification that is met": ("/home", lambda body: body["items"][0]["passCriterion"]["certification"].update(cohort="test")),
    "a photo that a model of nobody judged": ("/projects/project1/drift", lambda body: body["days"][-1].update(otherModels=1)),
    "a record that nobody can read": ("/projects/project1/drift", lambda body: body["days"][-1].update(unreadableRecords=1)),
    "a zero that is no number": ("/projects/project1/drift", lambda body: body["days"][-1].update(unreadableRecords=False)),
    "another reason of a photo": ("/projects/project1/inspections/run4/photos", lambda body: next(
        row for row in body["items"] if row["verdict"] == "NG").update(returnedFor="record_unmatched"))}


@pytest.mark.parametrize("path, change", SPOILT.values(), ids=SPOILT)
def test_an_addition_with_a_name_has_its_value(told, path, change):
    def spoil(body):
        change(body)
        return body
    assert told(RUNS, path, spoil)


def row(**values):
    return dict(id=1, decision=None, decisionRevision=0, verdict="NG") | values


DAY = P + "/decision-summary?start=2026-12-30T00:00:00Z&end=2026-12-31T00:00:00Z"
ADDS = {
    "a pass is offered": ("/capabilities", {}, dict(automaticPass=dict(offered=True, message=None))),
    "it is not offered in other words": ("/capabilities", {}, dict(automaticPass=dict(offered=False, message="soon"))),
    "and one key more": ("/capabilities", {}, dict(line=dict(offered=False, message=life.LINE_CLOSED, trial=True))),
    "fewer projects than before": ("/home", dict(items=[]), dict(places=1)),
    "a project that did not start": ("/projects", dict(items=[]), dict(stoppedProjects=[dict(id="x")])),
    "another threshold": (P, dict(reviewThreshold=.6), dict(defaultReviewThreshold=.5)),
    "a record in no count": (DAY, dict(passed=0, waiting=0), dict(uncounted=1)),
    "more passes than there are": (DAY, dict(passed=0, waiting=0), dict(humanPasses=dict(unknownScale=1))),
    "a receiver is asked for that nobody registered": (P + "/decision-webhook", dict(enabled=False), dict(reentryRequired=True)),
    "photos of a line": (P + "/disk-usage", dict(bytes={}), dict(bytes=dict(linePhotos=1))),
    "a loss of the ledger": (P + "/operations-status", dict(lineKeys=[]), dict(ledgerLoss=dict(foundAt="x", hadAddress=False))),
    "an inspection left out": (P + "/operations-status", dict(lineKeys=[]), dict(omittedInspectionCount=1)),
    "a photo of another file": (R + "/photos/1/view", dict(width=1), dict(photoContent="0" * 64)),
    "a model that may not inspect": (P + "/models", dict(items=[dict(id="m", metrics={})]),
                                     dict(items=[dict(id="m", metrics={}, inspectionRefusal=dict(reason="box_limit"))])),
    "misses that the name does not count": (P + "/models", dict(items=[dict(id="m", metrics=dict(test=dict(missed=2)))]),
                                            dict(items=[dict(id="m", metrics=dict(test=dict(missed=2, misclassifiedDefects=1)))])),
    "a lower number of known misses": (M + "/designation-preview", dict(candidate=dict(missed=2)),
                                       dict(candidateMisses=dict(missed=1, misclassifiedDefects=0, missedLocations=0))),
    "a folder too many": (P + "/inspection-folders", dict(input=["a"], output=[]), dict(inputMarks=dict(a="0" * 64, b="1" * 64))),
    "a copy in the pass folder that nobody speaks of": (P + "/operations-status", dict(lineKeys=[]), dict(passCopyIssues=None)),
    "a second copy that no record names": (P + "/operations-status", dict(lineKeys=[]), dict(passCopyIssues=dict(unlisted=2, items=[]))),
    "a receiver is missed after an update": (P + "/operations-status", dict(lineKeys=[]), dict(
        receiverReentry=dict(heldCount=0, message="판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오."))),
    "a certificate that names no miss": (M + "/routing-forecast", dict(held=True, stored=dict(split="test", missed=0)), dict(
        stored=dict(split="test", missed=0, certification=dict(met=False, cohort="test", reason="missed", notice="x")))),
    "a first answer of a record that nobody decided": (P + "/decisions", dict(items=[dict(verdict="재검", overrideHistory=[])]), dict(
        items=[dict(verdict="재검", overrideHistory=[], firstAnswer=dict(verdict="합격", reasonDetails=[]))])),
    "no first answer of a decided record": (P + "/decisions", dict(items=[dict(verdict="불합격", overrideHistory=[dict(revision=1)])]), dict(
        items=[dict(verdict="불합격", overrideHistory=[dict(revision=1)], firstAnswer=None)])),
    "a reject that is forgotten": (R + "/photos", dict(items=[row(decision="NG", verdict="NG")]),
                                   dict(items=[row(decision="NG", verdict="NG", rejectedBefore=False)])),
    "an undo that nobody made": (R + "/photos", dict(items=[row()]), dict(items=[row(undoneToRecheck=True)])),
    "a kind that has no photo": (P + "/photos/counts", dict(counts=dict(labels=dict(a=1))), dict(
        counts=dict(labels=dict(a=1), labelOrder=["a", "b"]))),
    "defects that no photo is": (P + "/training/estimate", {}, dict(heldOutOutlook=dict(
        changeable=True, defects=1, notShown=life.NOT_SHOWN, now=dict(
            ratios=[.8, .2, 0], trainPhotos=4, trainDefects=2, validationDefects=1, testDefects=0)))),
    "a session that differs": (M + "/acceleration", {}, dict(sessionReuse=dict(
        state="differs", refused=[], photos=2, defects=1, goods=1, differing=1, checkedAt=None))),
    "a share of tests without a reason": (P + "/training/estimate", {}, dict(singleReason="from_nothing")),
    "the map of another photo": (M + "/results", dict(explanationPhotos=[dict(photoId="1")]), dict(
        explanationPhotos=[dict(photoId="1", explanationUrl="/api/v2" + M + "/explanations/photos/2")])),
    "a folder that is confirmed by itself": (P + "/inspection-folders", dict(input=[], output=["a"]), dict(outputHolds=dict(a=None))),
    "an old backup is damaged": ("/server/backups", {}, dict(files=dict(count=1, bytes=1, keptCount=0, keptBytes=0, damaged=[{}])))}


@pytest.mark.parametrize("path, old, new", ADDS.values(), ids=ADDS)
def test_a_named_addition_that_says_something_else_is_refused(compare, path, old, new):  # noqa: F811
    errors = compare({path: old}, {path: {**old, **new}})
    assert any(" adds ." in error for error in errors), errors


RIGHT = {
    "/capabilities": ({}, dict(automaticPass=dict(offered=False, message=life.PASS_CLOSED), line=dict(offered=False, message=life.LINE_CLOSED))),
    "/home": (dict(items=[]), dict(places=0, stoppedProjects=[], uncounted=[])),
    P: (dict(reviewThreshold=.6), dict(defaultReviewThreshold=.6, modelFilesChangedAt=None)),
    P + "/decision-webhook": (dict(enabled=True), dict(reentryRequired=False)),
    P + "/operations-status": (dict(lineKeys=[]), dict(receiverReentry=None, watchBehindLimitSeconds=300)),
    P + "/decisions": (dict(items=[dict(verdict="불합격", overrideHistory=[dict(revision=1)])]), dict(
        items=[dict(verdict="불합격", overrideHistory=[dict(revision=1)], firstAnswer=dict(verdict="재검", reasonDetails=[]))])),
    P + "/photos/counts": (dict(counts=dict(labels=dict(a=1, b=2))), dict(
        counts=dict(labels=dict(a=1, b=2), labelOrder=["b", "a"], importedLabels={}))),
    P + "/training/estimate": ({}, dict(singleReason=None, fromNothing=None, evaluationSample=dict(
        split="val", good=0, defects=1, minimum=5, passMinimum=None))),
    M + "/acceleration": ({}, dict(earlierApproval=None, sessionReuse=dict(
        state="unchecked", refused=[], photos=0, defects=0, goods=0, differing=0, checkedAt=None))),
    P + "/models": (dict(items=[dict(id="m", metrics=dict(test=dict(missed=2)))]),
                    dict(items=[dict(id="m", inspectionRefusal=None, metrics=dict(test=dict(missed=2, misclassifiedDefects=2, earlierMissed=2)))])),
    P + "/inspection-folders": (dict(input=["a"], output=[]), dict(inputMarks=dict(a="0" * 64), outputMarks={}, inputs=[
        dict(name="a", path="x", unreadable=False, training=None, output=False)]))}


@pytest.mark.parametrize("step, right", [("compare", True), ("return", False), ("reinstall", False)])
@pytest.mark.parametrize("path", RIGHT)
def test_only_the_update_and_a_restore_after_it_add_anything(compare, path, step, right):  # noqa: F811
    old, new = RIGHT[path]
    errors = [error for error in compare({path: old}, {path: {**old, **new}}, step=step) if " adds ." in error]
    assert (errors == []) is right, errors


def labels(form, **added):
    photo = dict(id=1, photoId="a", file_name="images/a.png", reviewed=True, **added)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as bundle:
        bundle.writestr("photos.json", json.dumps([photo]))
        if form == "coco":
            bundle.writestr("annotations.json", json.dumps(dict(images=[photo], annotations=[dict(id=1, image_id=1)], categories=[])))
    return out.getvalue()


@pytest.mark.parametrize("form", ["coco", "yolo"])
@pytest.mark.parametrize("added, right", [
    (dict(sha256="0" * 64), True), (dict(sha256="0" * 64, reviewedBy="a", reviewedAt="2026-12-30T00:00:00Z"), True),
    (dict(sha256="0" * 63), False), (dict(ignored=True), False), (dict(ignored=None), False), (dict(reviewedBy="a"), False),
    (dict(boxAuthors=[dict(cls="pit", x=0, y=0, w=1, h=1, createdBy="a", createdAt="2026-12-30T00:00:00Z")]), True),
    (dict(boxAuthors=[dict(cls="pit", verdict="OK")]), False)])
def test_an_export_of_labels_adds_only_where_they_come_from(monkeypatch, form, added, right):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    assert life.same_labels(labels(form), labels(form, **added)) is right
    monkeypatch.setattr(life, "step", "return", raising=False)
    assert not life.same_labels(labels(form), labels(form, **added))


def test_a_marked_photo_is_not_confirmed_as_empty(monkeypatch):
    monkeypatch.setattr(life, "step", "compare", raising=False)
    assert life.same_labels(labels("yolo"), labels("yolo", confirmedEmpty=True))
    assert not life.same_labels(labels("coco"), labels("coco", confirmedEmpty=True))


@pytest.mark.parametrize("told, right", [(dict(heldCount=0, message=None), False), (None, False), ("the product", True)])
def test_a_restored_project_asks_for_the_receiver_it_had(tmp_path, monkeypatch, told, right):
    """The page of the operation of a project whose receiver was registered, after a restore. Every other project says nothing."""
    monkeypatch.setattr(life, "step", "restore-1", raising=False)
    monkeypatch.setattr(life, "published", {P + "/decision-webhook": dict(enabled=True), "/projects/q/decision-webhook": dict(enabled=False)}.get)
    said = dict(heldCount=0, message=life.RECEIVER_REENTRY)
    rule, url = life.ADDED[life.PROJECT + "/operations-status"][".receiverReentry"], "/api/v2{}/operations-status"
    assert rule(said if right else told, {}, (), url.format(P)) is right
    assert rule(None, {}, (), url.format("/projects/q")) and not rule(said, {}, (), url.format("/projects/q"))
    page = dict(retryingAlerts=[], receiverReentry=None)   # a project without a receiver: read before, and no reason to stop
    empty = queue(waiting=[], address=False)
    assert life.notices_told(life.PROJECT + "/operations-status", page, empty, empty) == set()


def test_the_copy_that_no_record_names_is_told_once(tmp_path, monkeypatch):
    """After the update the operator reads of the one copy in the pass folder of the project of the journey, and nobody else does."""
    (tmp_path / "base").write_text(P)
    (tmp_path / "copy").write_text(json.dumps(["run", "copies"]))
    monkeypatch.setattr(life, "root", tmp_path, raising=False)
    item = dict(state="unlisted", run="", publication="", photoId=0, folderChanged=False, finding=1, at="2026-12-30T01:00:00Z",
                file="copies/합격", folder="검사", place="합격", cause=None, name=None, other=None, path=None, reason=None, target=None)
    numbers = dict.fromkeys(("missing", "waiting", "released", "unconfirmed", "unclear", "found", "elsewhere", "foreign", "replaced", "noted",
                             "folderChanged", "inPassFolder", "moved", "acknowledged"), 0)
    told = dict(numbers, unlisted=1, settingsUnreadSince=None, notCompared=None, next=None, items=[item])

    def right(value, project=P):
        return life.ADDED[life.PROJECT + "/operations-status"][".passCopyIssues"](value, {}, (), f"/api/v2{project}/operations-status")
    monkeypatch.setattr(life, "step", "compare", raising=False)
    assert right(told) and right(None, "/projects/q") and not right(None) and not right(told, "/projects/q")
    for wrong in (dict(unlisted=2), dict(missing=1), dict(items=[]), dict(items=[item, item]), dict(items=[item | dict(file="other/합격")])):
        assert not right(told | wrong), wrong
    monkeypatch.setattr(life, "step", "restore-1", raising=False)
    assert right(None) and not right(told)


def test_the_table_of_the_additions_speaks_of_routes_that_exist_and_in_the_words_of_the_product():
    root = Path(__file__).parents[2]
    contract = {re.sub(r"\{[^}]*\}", "*", path) for path in re.findall(
        r'"GET (/api/v2[^"]*)"', (root / "web/src/api/generated.ts").read_text(encoding="utf-8"))}
    assert life.ADDED.keys() - {life.PROJECT + "/photos/*"} <= contract   # /photos/counts, as ``grouped`` spells it
    assert life.PROJECT + "/photos/counts" in contract
    said = {"backend/release_gate.py": (life.LINE_CLOSED, life.PASS_CLOSED), "backend/api/v2/exception_policy.py": life.NO_EXCEPTION,
            "backend/api/v2/task_availability.py": (life.ANOMALY_MISSING,), "backend/api/v2/operations_status.py": (life.RECEIVER_REENTRY,),
            "backend/api/v2/inspection_folders.py": (life.UNCONFIRMED,), "backend/api/v2/watch_progress.py": ("DEFAULT_LIMIT = 300",)}
    for file, sentences in said.items():
        text = re.sub(r'"\s*\n\s*"', "", (root / file).read_text(encoding="utf-8"))
        assert all(sentence in text for sentence in sentences), file

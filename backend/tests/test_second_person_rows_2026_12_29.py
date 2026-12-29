"""What a photo that waits for its second person, and a later inspection of the same photo, tell whoever may be that
person: nothing that a photo nobody decided does not tell as well (R195, R308).

Two projects are made alike, except that in one of them somebody passed the first photo. Every door is read in both by the
person who decides photos there, and both answers are compared as text once the identifiers and times are taken out."""
import re
from urllib.parse import quote

import pytest

from backend.tests.first_said import read_all
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_api_v2_reports import files
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, terminal, upload
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_first_opinion_unseen_2026_12_22 import QUERIES
from backend.tests.test_review_claude_guard_2026_12_22 import RUN_QUERIES
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# Identifiers, digests and times are of the one project or the other. A number of ten digits is a time, or a cursor of one.
OWN = re.compile(r"[0-9a-f]{8}-[0-9a-f-]{27}|(?<![0-9a-zA-Z])1[789]\d{8,}(?:\.\d+)?(?![0-9a-zA-Z])|(?<![0-9a-zA-Z])(?=[0-9a-f]*\d)[0-9a-f]{8,}(?![0-9a-zA-Z])"
                 r"|\d{4}-\d\d-\d\d_\d{4}|\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::[\d.]+)?(?:Z|[+-]\d\d:\d\d)?")
# What counts the changes of a whole inspection, project or ledger, whoever made them and whatever they were: a new photo or a
# new setting moves it too. How long something took, and the free space of the disk.
MOVES = re.compile(r"\.(decisionVersion|secondCheckVersion|stateRevision|processingMs|meanMs|medianMs|p95Ms|freeBytes|usedBytes|bytes"
                   r"|pace|ledgerVersion|seconds|secondsPerPhoto)(\b|\.)")
# Neither project has a door of its own here: they name both.
SHARED = ("/api/v2/home", "/api/v2/projects")
# Names of the two projects that stand in no sentence of the product, of one length.
NAMES = "큐브갑", "큐브을"
# The one exception: who may be the second person gets no map of where the model looked while a pass waits. That is an older
# decision and stands in the manual with its limit (``docs/manual/where-the-model-looked.md``, 두 사람 확인 중의 지도).
# (The number of the keys of a row says the same once more.)
MAP = re.compile(r"/(photos|rows)(\?.*)? \S*(explanationUrl|items\[\d+\]\{\})$|/photos/1/explanation(\.png)?(\?\S*)? ")
FILES = (("get", "/inspections/{jid}/results.csv"), ("post", "/inspections/{jid}/reports"), ("post", "/models/model/reports"))


def project(app, api, monkeypatch, name, photo="a.png", model=held_pass):
    api.headers.update(login(api, "admin"))
    stand_in(monkeypatch, model)
    _, base, _ = goodbad(app.state.core, api, name)
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    run = upload(api, base, [photo])
    return base, run, terminal(api, run)


def act(api, run, summary, steps):
    """``steps`` of the first person on photo 1: a verdict, or None for taking the last one back."""
    for number, step in enumerate(steps):
        if step is None:
            api.delete(run + "/photos/1/decision", params=dict(
                revision=number, policyRevision=summary["policyRevision"])).raise_for_status()
        else:
            decide(api, run, summary, 1, step, number, override=number > 0, visibleMs=900).raise_for_status()


def told(app, api, base, name, runs):
    """``{door: {place: value}}`` of all that the person signed in is told about the project, without what is its own."""
    found = {}
    for run in runs:
        for url, answer in read_all(app, api, base, (*QUERIES, *RUN_QUERIES), jid=run.rsplit("/", 1)[1]).items():
            found[f"{runs.index(run)} {url}"] = answer
        for method, path in FILES:
            answer = getattr(api, method)(base + path.replace("{jid}", run.rsplit("/", 1)[1]))
            found[f"{runs.index(run)} {method} {path}"] = dict(enumerate(answer.text.splitlines()), status=answer.status_code)
    clean = lambda value: OWN.sub("#", str(value).replace(name, "NAME").replace(quote(name), "NAME"))  # noqa: E731
    doors = {}
    for url, answer in found.items():
        if not url.endswith(SHARED):
            doors.setdefault(clean(url), {}).update(
                {clean(key): clean(value) for key, value in answer.items() if not MOVES.search(f".{key}")})
    return doors


def apart(one, other):
    return [(door, place, one.get(door, {}).get(place), other.get(door, {}).get(place)) for door in sorted({*one, *other})
            for place in sorted({*one.get(door, {}), *other.get(door, {})})
            if one.get(door, {}).get(place) != other.get(door, {}).get(place) and not MAP.search(f"{door} {place}")]


STEPS = {"passed": ([], ["OK"]), "passed again": (["OK", None], ["OK", None, "OK"]),
         "passed twice": ([], ["OK", "OK"])}


@pytest.mark.parametrize("case", STEPS)
def test_a_pass_that_waits_reads_as_a_photo_nobody_decided_through_every_door(team, monkeypatch, case):
    app, api = team
    seen = []
    for name, steps in zip(NAMES, STEPS[case]):
        base, run, summary = project(app, api, monkeypatch, name)
        act(api, run, summary, steps)
        api.headers.update(login(api, "member"))
        look(api, run, 1)
        row, = api.get(run + "/photos").json()["items"]
        assert (row["verdict"], row["decision"]) == ("REVIEW", None), row
        seen.append(told(app, api, base, name, [run]))
    assert len(seen[0]) > 60 and sum(answer.get("status") == "200" for answer in seen[0].values()) >= 40
    assert not (left := apart(*seen)), "\n".join(map(str, left[:40]))


@pytest.mark.parametrize("case", STEPS)
def test_the_second_person_sends_back_what_they_were_shown(team, monkeypatch, case):
    """Their number is compared with the one they were shown: the photo's own is refused, as it is on an undecided photo."""
    app, api = team
    answers = []
    for name, steps in zip(NAMES, STEPS[case]):
        base, run, summary = project(app, api, monkeypatch, name)
        act(api, run, summary, steps)
        api.headers.update(login(api, "member"))
        look(api, run, 1)
        shown = api.get(run + "/photos").json()["items"][0]["decisionRevision"]
        given = []
        for number in (shown + 1, shown + 2):
            for verdict in ("OK", "NG"):
                refused = decide(api, run, summary, 1, verdict, number, visibleMs=900)
                given.append((refused.status_code, refused.json()["code"]))
            refused = api.delete(run + "/photos/1/decision", params=dict(revision=number, policyRevision=summary["policyRevision"]))
            given.append((refused.status_code, refused.json()["code"]))
        refused = api.delete(run + "/photos/1/decision", params=dict(revision=shown, policyRevision=summary["policyRevision"]))
        given.append(refused.status_code)
        for number, flagged in ((shown + 1, True), (shown, False), (shown, True)):   # sent to the labels, by the same number
            sent = api.post(base + "/field/candidates", json=dict(
                decisionId=f"{run.rsplit('/', 1)[1]}-1", decisionRevision=number, flagged=flagged))
            given.append((sent.status_code, OWN.sub("#", re.sub(r"photo_\w+", "#", sent.text))))
        answers.append((shown, given))
        assert api.get(run + "/photos").json()["items"][0]["decisionRevision"] == shown   # nothing was stored
        decide(api, run, summary, 1, "OK", shown, visibleMs=900).raise_for_status()
        api.headers.update(login(api, "admin"))
        assert api.get(run).json()["counts"] == ({"REVIEW": 1} if len(steps) in (0, 2) and steps[-1:] != ["OK"] else {"OK": 1})
    assert answers[0] == answers[1], "\n".join(f"{one}\n{other}\n" for one, other in zip(*(a[1] for a in answers)) if one != other)
    assert answers[0][0] == (2 if case == "passed again" else 0)


def test_the_second_person_disagrees_with_the_number_they_were_shown(team, monkeypatch):
    app, api = team
    base, run, summary = project(app, api, monkeypatch, "다름")
    act(api, run, summary, ["OK"])
    api.headers.update(login(api, "member"))
    decide(api, run, summary, 1, "NG", 0, visibleMs=900).raise_for_status()
    row, = api.get(run + "/photos").json()["items"]
    assert row["decision"] is None and row["returnedForDisagreement"] and row["decisionRevision"] == 2, row
    # The first person passes it once more: the photo still reads as the one that came back with two opinions.
    api.headers.update(login(api, "admin"))
    decide(api, run, summary, 1, "OK", 2, visibleMs=900).raise_for_status()
    api.headers.update(login(api, "member"))
    again, = api.get(run + "/photos").json()["items"]
    assert again["returnedForDisagreement"] and again["decisionRevision"] == 2, again


def test_a_pass_given_while_the_second_person_looks_is_answered_by_their_decision(team, monkeypatch):
    """Nobody had decided the photo when they opened it, and somebody passes it between the two questions of the server."""
    from backend.api.v2 import review_queue

    app, api = team
    base, run, summary = project(app, api, monkeypatch, "동시")
    ask, first = review_queue.second_in_review, []

    def meanwhile(*args):
        found = ask(*args)
        if not first:
            first.append(found)
            keep = dict(api.headers)
            api.headers.update(login(api, "admin"))
            act(api, run, summary, ["OK"])
            login(api, "member")
            api.headers.clear()
            api.headers.update(keep)
        return found

    api.headers.update(login(api, "member"))
    look(api, run, 1)
    monkeypatch.setattr(review_queue, "second_in_review", meanwhile)
    decide(api, run, summary, 1, "OK", 0, seen=False, visibleMs=900)
    monkeypatch.undo()
    api.headers.update(login(api, "admin"))
    row, = api.get(run + "/photos").json()["items"]
    assert first == [False] and row["decision"] == "OK" and row["secondCheck"] == "agreed", row


def test_whoever_took_their_agreement_back_keeps_the_number_they_know(team, monkeypatch):
    app, api = team
    base, run, summary = project(app, api, monkeypatch, "동의 취소")
    act(api, run, summary, ["OK"])
    api.headers.update(login(api, "member"))
    agreed = decide(api, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status().json()
    assert (agreed["decision"], agreed["decisionRevision"]) == ("OK", 1), agreed
    back = api.delete(run + "/photos/1/decision", params=dict(revision=1, policyRevision=summary["policyRevision"]))
    assert back.raise_for_status().json()["decisionRevision"] == 1
    decide(api, run, summary, 1, "OK", 1, visibleMs=900).raise_for_status()
    api.headers.update(login(api, "admin"))
    assert api.get(run).json()["counts"] == {"OK": 1}


# ------------------------------------------------------------------ R308: a later inspection of the same photo

SENTENCE = "앞선 검사에서 같은 사진에 내린 판정이 아직 두 사람 확인을 기다리고 있어"
WAITS = "source_decision_waiting"


def later(api, base, monkeypatch, model=held_pass):
    stand_in(monkeypatch, model)
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    return run


def reason_model(name):
    return dict(prediction="OK", confidence=.6, verdict="REVIEW", reason="low_confidence", heldModelGood=True)


@pytest.mark.parametrize("model", [held_pass, reason_model])
def test_a_later_inspection_reads_as_if_nobody_had_decided_the_earlier_one(team, monkeypatch, model):
    app, api = team
    seen = []
    for name, steps in zip(NAMES, ([], ["OK"])):
        base, run, summary = project(app, api, monkeypatch, name, model=model)
        act(api, run, summary, steps)
        again = later(api, base, monkeypatch, model)
        row, = api.get(again + "/photos").json()["items"]   # an administrator reads why, as before
        assert (row["returnedFor"], row["needsReview"]) == ((WAITS, True) if steps else (None, False)), row
        api.headers.update(login(api, "member"))
        for one in (run, again):
            look(api, one, 1)
        row, = api.get(again + "/photos").json()["items"]
        assert (row["verdict"], row["decision"], row["needsReview"], row["returnedFor"]) == ("REVIEW", None, False, None), row
        seen.append(told(app, api, base, name, [again, run]))
    assert not (left := apart(*seen)), "\n".join(map(str, left[:40]))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("first", ["OK", "NG"])
@pytest.mark.parametrize("photo", ["pass", "reject"])
def test_no_door_says_that_an_earlier_decision_waits(team, monkeypatch, first, photo):
    """The model would pass or reject the photo by itself: it is held all the same, for everybody, and the possible second
    person reads that it was a re-check before. Whoever may know reads why; a report and the list of the copies, which
    everybody reads, say what the second person reads."""
    model = lambda name: dict(prediction="OK" if photo == "pass" else "NG", confidence=.99,  # noqa: E731
                              verdict="OK" if photo == "pass" else "NG")
    app, api = team
    # What the photo says where nobody decided the earlier one. Both have to be equal, whatever the word is.
    base, _, _ = project(app, api, monkeypatch, "미판정")
    alike = later(api, base, monkeypatch, model)
    api.headers.update(login(api, "member"))
    plain, = api.get(alike + "/photos").json()["items"]
    recorded, = [r for r in api.get(base + "/decisions").json()["items"] if r["decisionId"] == f"{alike.rsplit('/', 1)[1]}-1"]
    assert plain["verdict"] == "REVIEW" and not plain["needsReview"], plain
    base, run, summary = project(app, api, monkeypatch, "앞선 판정")
    act(api, run, summary, [first])
    again = later(api, base, monkeypatch, model)
    jid = again.rsplit("/", 1)[1]
    row, = api.get(again + "/photos").json()["items"]
    assert (row["returnedFor"], row["decision"], row["needsReview"]) == (WAITS, None, True), row
    assert SENTENCE in api.get(again + "/results.csv").text
    counts = [{key: value for key, value in api.get(again).json().items() if key in COUNTS}]
    html, _, sheets = files(api, api.post(base + f"/inspections/{jid}/reports"))
    assert SENTENCE not in html + str(sheets) and WAITS not in html + str(sheets)
    api.headers.update(login(api, "member"))
    counts.append({key: value for key, value in api.get(again).json().items() if key in COUNTS})
    assert counts[0] == counts[1] and counts[0]["counts"] == {"REVIEW": 1} and counts[0]["needsReviewCount"] == 0, counts
    row, = api.get(again + "/photos").json()["items"]
    facts = "verdict", "needsReview", "reasonCode", "reasonMessage", "recordedVerdict"
    assert [row.get(key) for key in facts] == [plain.get(key) for key in facts], (row, plain)
    record, = [r for r in api.get(base + "/decisions").json()["items"] if r["decisionId"] == f"{jid}-1"]
    facts = "verdict", "reasons", "recordedVerdict"
    assert [record.get(key) for key in facts] == [recorded.get(key) for key in facts], (record, recorded)
    item, = [i for i in api.get(base + "/review").json()["items"] if i.get("run") == jid]
    assert (item["kind"], item.get("reason"), item.get("reasonText")) == ("inspection", None, None), item
    api.post(base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
    api.post(base + "/review/actions", json=dict(item=item["id"], action="release")).raise_for_status()
    for door, answer in told(app, api, base, "앞선 판정", [again, run]).items():
        text = str(answer)
        assert SENTENCE not in text and WAITS not in text, (door, text[:2000])
    look(api, again, 1)
    decide(api, again, api.get(again).json(), 1, "OK", 0, visibleMs=900).raise_for_status()


COUNTS = ("counts", "reviewCount", "needsReviewCount", "state")


def test_a_record_of_an_earlier_version_says_a_general_reason():
    """It kept no reason of the model beside the wait."""
    from backend.api.v2 import decision_reasons

    for verdict, kept, told_now in (("REVIEW", None, "REVIEW"), ("OK", None, "inherited_review"), ("NG", None, "inherited_review"),
                                    ("REVIEW", "low_confidence", "low_confidence")):
        row = dict(modelVerdict=verdict, reasons=["changed_evidence", WAITS], saidPass=True, **({"reasonBefore": kept} if kept else {}))
        decision_reasons.neutral_record(row)
        assert row["reasons"] == [told_now] and "saidPass" not in row

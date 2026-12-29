"""One photo whose stored evidence cannot be interpreted holds its own name and picture, and stops nothing else (R7-1).

The evidence (``evidence.details`` of an inspection) is read by every later inspection of the project, by every line answer
and by the pages. Each case damages one row of a finished inspection; everything after it is sent as the screen sends it."""
import csv
import io
import json

import pytest

from backend.api.v2 import carried, inspection, inspection_evidence
from backend.tests.test_carried_decisions import ledger, photo, run_id, trends
from backend.tests.test_crosscheck_paths import shade
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    allow_exception, decide, held_pass, model_pass, stand_in, stored_evaluation_pass, terminal,
)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, infer
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

# What is stored -> the query that makes it. Only the first is no fault of its own: the picture is not known.
ODD = {
    "no identity of the picture": "json_remove(details,'$.pixels')",
    "a list": "'[]'",
    "a word": "'\"damaged\"'",
    "null": "'null'",
    "no regions": "json_remove(details,'$.regions')",
    "regions that are a number": "json_set(details,'$.regions',5)",
    "a region without its answer": "json_set(details,'$.regions',json('[{\"evidenceHash\":\"a\"}]'))",
    "no fingerprint": "json_remove(details,'$.fingerprint')",
    "no word on the hold": "json_remove(details,'$.needsReview')",
    "text no strict reader takes": "substr(details,1,length(details)-1)||',}'",
}
PART, SAME_NAME, OTHER = ("part.png", 0), ("part.png", 120), ("other.png", 200)


def inspect(api, base, *photos):
    sent = api.post(base + "/models/model/inspections/upload",
                    files=[("files", (name, shade(value), "image/png")) for name, value in photos])
    assert sent.status_code == 202, sent.text
    run = base + "/inspections/" + sent.json()["id"]
    return run, terminal(api, run)


def spoil(project, run, how, pid=1):
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        assert db.execute(f"update evidence set details={ODD[how]} where pid=?", (pid,)).rowcount == 1
        db.commit()


def words(api, base, run):
    """The word of each photo, the same in the list of the inspection, in its CSV and in the list of decisions."""
    listed = api.get(run + "/photos").raise_for_status().json()["items"]
    text = api.get(run + "/results.csv").raise_for_status().content.decode("utf-8-sig")
    said = [inspection.LABEL[row["decision"] or row["verdict"]] for row in listed]
    book = ledger(api, base)
    assert [book[f"{run_id(run)}-{row['id']}"]["verdict"] for row in listed] == said
    assert len(list(csv.DictReader(io.StringIO(text)))) == len(said)
    return said


def pages(api, base, run):
    assert api.get("/api/v2/home").status_code == 200
    for path in ("", "/inspections", "/review", "/review?summary=true", "/decisions?limit=100",
                 "/decision-search?q=part", "/operations-status"):
        answer = api.get(base + path)
        assert answer.status_code == 200, (path, answer.text)
    trends(api, base)
    for path in ("", "/photos", "/rows", "/results.csv"):
        answer = api.get(run + path)
        assert answer.status_code == 200, (path, answer.text)


@pytest.fixture
def named(caplog):
    """How often the log names the photo."""
    inspection_evidence._named.clear()
    return lambda run: sum("evidence of photo 1 of inspection " + run_id(run) in record.getMessage() for record in caplog.records)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("undone", [False, True], ids=["rejected", "the reject is taken back"])
@pytest.mark.parametrize("how", ODD)
def test_a_new_inspection_runs_to_its_end_and_the_reject_still_holds(reviewers, monkeypatch, named, how, undone):
    api, other, base, project = reviewers
    run, summary = inspect(api, base, PART)
    decide(other, run, summary, 1, "NG", 0, visibleMs=700).raise_for_status()
    spoil(project, run, how)
    if undone:
        revision = photo(other, run)["decisionRevision"]
        other.delete(run + "/photos/1/decision",
                     params=dict(revision=revision, policyRevision=summary["policyRevision"])).raise_for_status()
        spoil(project, run, how)
    allow_exception(api, base)
    stand_in(monkeypatch, model_pass)
    for _ in range(2):
        new, summary = inspect(api, base, PART, SAME_NAME, OTHER)
        # A reject that was taken back holds nothing. What cannot be read could have held anything.
        held = not undone or how != "no identity of the picture"
        assert (summary["state"], summary["processed"]) == ("needs_review" if held else "completed", 3), summary
        said = words(api, base, new)
        assert said[2] == "합격" and [word == "합격" for word in said[:2]] == [not held] * 2, said
        pages(api, base, run)
        pages(api, base, new)
        assert words(api, base, run) == (["재검"] if undone else ["불합격"])
        _restart(project)
        spoil(project, run, how)
    assert named(run) == (0 if how == "no identity of the picture" else 1)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("how", ODD)
def test_the_line_goes_on_and_gives_no_pass_for_the_rejected_picture(reviewers, monkeypatch, how):
    from backend.tests.test_api_v2 import png

    api, other, base, project = reviewers
    sent = api.post(base + "/models/model/inspections/upload", files=[("files", ("part.png", png(dot=0), "image/png"))])
    run = base + "/inspections/" + sent.json()["id"]
    decide(other, run, terminal(api, run), 1, "NG", 0, visibleMs=700).raise_for_status()
    spoil(project, run, how)
    allow_exception(api, base)
    stand_in(monkeypatch, model_pass)
    send = infer(api, base)
    for request in ("one", "two"):
        answer = send(request, name="line.png")
        assert answer["verdict"] != "합격", answer
        _restart(project)
        spoil(project, run, how)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("how", [how for how in ODD if how != "no identity of the picture"])
def test_a_photo_nobody_judged_is_no_pass_by_evidence_that_cannot_be_read(reviewers, monkeypatch, how):
    """The model passed it. What the evidence may have held against it is not known any more, for it and for its name."""
    api, other, base, project = reviewers
    allow_exception(api, base)
    stand_in(monkeypatch, model_pass)
    run, _ = inspect(api, base, PART)
    assert words(api, base, run) == ["합격"]
    spoil(project, run, how)
    new, summary = inspect(api, base, PART, SAME_NAME, OTHER)
    assert (summary["state"], words(api, base, new)) == ("needs_review", ["재검", "재검", "합격"]), summary
    assert carried.idle(30)
    pages(api, base, run)
    assert words(api, base, run) == ["재검"]
    _restart(project)
    assert words(api, base, run) == ["재검"]
    summary = api.get(run).json()   # a person answers it like any other
    decide(other, run, summary, 1, "OK", photo(other, run)["decisionRevision"], visibleMs=700).raise_for_status()
    assert words(api, base, run) == ["합격"]
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        facts = json.loads(db.execute("select details from evidence").fetchone()[0])
        assert inspection_evidence.interpreted(json.dumps(facts))[1] and not facts["needsReview"]


@pytest.mark.parametrize("how", ["a list", "no identity of the picture", "no fingerprint"])
def test_the_first_read_of_a_reject_after_evidence_damage(reviewers, how):
    api, other, base, project = reviewers
    run, summary = inspect(api, base, PART)
    decide(other, run, summary, 1, "NG", 0, visibleMs=700).raise_for_status()
    assert carried.idle(30)
    spoil(project, run, how)
    first = api.get(run + "/photos").raise_for_status().json()["items"][0]
    # rowVerdict shows a re-check before any decision when needsReview is set.
    assert first["decision"] == "NG" and not first["needsReview"]
    assert ledger(api, base)[f"{run_id(run)}-1"]["verdict"] == "불합격"
    assert words(api, base, run) == ["불합격"]

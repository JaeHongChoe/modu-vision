"""C3. A line record of a picture that a person had passed: a defect opinion there that came after the pass sends the photo
back in the record itself, whether the line record says ``reject`` or ``disputed`` (``carried.line_word``). What was known
when the pass was given sends nothing back, and neither does a line record that only waits (``review``)."""
import pytest

from backend.api.v2 import carried, inspection, line_inference
from backend.tests.photo_shown import settled_line
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import ledger, photo, trends
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_history_entries_line_2026_12_24 import act_on
from backend.tests.test_record_recovery_2026_12_23 import book, key, stored
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant, says  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


class Line:
    """One line record of the picture that the inspected photo shows, and what people say on it."""

    def __init__(self, plant):
        self.plant = plant
        spec = inspection.freeze_policy(plant.project, "model")
        spec["policy"]["modelCreatedAt"] = "2026-12-01T00:00:00+00:00"
        plant.monkeypatch.setattr(line_inference, "prepare_line_model", lambda *args: (spec, None, "runtime"))
        token = plant.manager.post(plant.base + "/inference-keys", json={"name": "검사 라인"}).raise_for_status().json()["key"]
        given = plant.manager.post(plant.base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                                   headers={"Authorization": "Bearer " + token, "Idempotency-Key": "part-1"}).raise_for_status().json()
        self.id, self.said = given["decisionId"], 0
        self.url = plant.base + "/line-decisions/" + self.id

    def tell(self, *story):
        for who, word in story:
            if word == "settle":
                settled_line(self.plant.manager, self.url, self.said).raise_for_status()
            else:
                act_on(getattr(self.plant, who), self.url + "/confirmation", self.said, word)
            self.said += 1
        assert carried.idle(30)

    @property
    def word(self):
        with book(self.plant.project) as db:
            return db.execute("select word,seq from mes.line_words where id=?", (self.id,)).fetchone()


@pytest.fixture
def both(plant):  # noqa: F811
    """An inspected photo and a line record of the same picture; nobody has said anything."""
    from itertools import count

    percent(plant.manager, plant.base, 0)
    plant.dots = count(0)
    run = inspected(plant)
    return plant, run, Line(plant)


def passes(plant, run):
    """What counts the photo as a pass: its inspection, the tab, the search, the trends; is it in the list of what to confirm;
    and was it sent back in the record itself? Every sum says what the page of the photo says."""
    api, base = plant.manager, plant.base
    counted = (api.get(run).raise_for_status().json()["counts"].get("OK", 0),
               len(api.get(run + "/photos", params=dict(verdict="OK", current=True)).raise_for_status().json()["items"]),
               sum(row["decisionId"] == key(run) for row in api.get(
                   base + "/decision-search", params=dict(verdict="합격")).raise_for_status().json()["items"]),
               trends(api, base)["passed"])
    waits = any(str(item["id"]).endswith(key(run)) for item in api.get(base + "/review").raise_for_status().json()["items"])
    back = stored(plant.project, key(run))["verdict"] == "재검"
    held = photo(api, run).get("handoutStop")
    assert (counted[0] == 0) == bool(back or held), (counted, back, held)
    return counted, waits, back


# ``HELD``: the pass stays what that person said, and is none while the word stands on the line.
SENT_BACK, STAYS, HELD = ((0, 0, 0, 0), True, True), ((1, 1, 1, 1), False, False), ((0, 0, 0, 0), True, False)
WITHDRAWN = ("first", "OK"), ("second", None)   # the second person takes back what the first one passed: a dispute


def now(plant, run, starts=True):
    assert carried.idle(30)
    found = passes(plant, run)
    for _ in range(2 if starts else 0):
        _restart(plant.project, upgrade=True, service=True)
        assert passes(plant, run) == found
    return found


def test_a_dispute_on_the_line_sends_the_pass_back(both):
    plant, run, line = both
    says(plant.first, run, "OK").raise_for_status()
    assert passes(plant, run) == STAYS
    line.tell(*WITHDRAWN)
    assert line.word[0] == "disputed"
    assert now(plant, run) == SENT_BACK
    row = photo(plant.manager, run)
    assert (row["decision"], row["verdict"], row["returnedFor"]) == (None, "REVIEW", carried.CONFLICT)


@pytest.mark.parametrize("ending", [(("second", None),), (("first", "OK"), ("manager", "settle"))],
                         ids=["taken back", "settled as good"])
def test_the_photo_stays_with_a_person_when_the_dispute_ends(both, ending):
    plant, run, line = both
    says(plant.first, run, "OK").raise_for_status()
    line.tell(*WITHDRAWN, *ending)
    assert line.word[0] != "disputed"
    (summary, tab, search, day), waits, _ = now(plant, run)
    line_passes = int(ledger(plant.manager, plant.base)[line.id]["verdict"] == "합격")   # the settled record is one itself
    assert (summary, tab, search, day - line_passes, waits) == (0, 0, 0, 0, True)
    says(plant.first, run, "OK").raise_for_status()   # one more look at the photo
    assert now(plant, run)[0][:3] == ((0, 0, 0) if line.word[0] == "review" else (1, 1, 1))   # the line record still waits


@pytest.mark.parametrize("stopped", [False, True], ids=["the server goes on", "the server was stopped"])
@pytest.mark.parametrize("where", ["on the line", "in another inspection"])
def test_a_photo_that_was_sent_back_goes_back_also_when_the_word_has_ended_first(both, where, stopped):
    """The return is written into the file of the inspection after the act, and can be late."""
    plant, run, line = both
    says(plant.first, run, "OK").raise_for_status()
    plant.dots = iter([0])
    again = inspected(plant) if where == "in another inspection" else None
    with plant.monkeypatch.context() as late:
        late.setattr(carried, "_flush", lambda *args, **more: (0, 1))
        if again:
            says(plant.second, again, "NG", override=True).raise_for_status()
            says(plant.second, again, "OK", override=True).raise_for_status()   # its author changes it
        else:
            line.tell(*WITHDRAWN, ("first", "OK"), ("manager", "settle"))
        with book(plant.project) as db:
            assert [tuple(row) for row in db.execute("select run||'-'||pid,reason from mes.carry_pending")] == [(key(run), carried.CONFLICT)]
    if stopped:
        _restart(plant.project, upgrade=True, service=True)
    else:
        carried.flush(plant.project, force=True, timeout=None)
    row = photo(plant.manager, run)
    assert (row["decision"], row["verdict"], row["returnedFor"]) == (None, "REVIEW", carried.CONFLICT)
    assert stored(plant.project, key(run))["verdict"] == "재검"
    says(plant.first, run, "OK").raise_for_status()
    assert stored(plant.project, key(run))["verdict"] == "합격"


def test_a_pass_given_after_the_dispute_stays_what_that_person_said(both):
    """It is held at every exit and in every count."""
    plant, run, line = both
    line.tell(*WITHDRAWN)
    says(plant.first, run, "OK").raise_for_status()
    assert now(plant, run) == HELD
    assert ledger(plant.manager, plant.base)[key(run)]["verdict"] == "재검"


def test_calling_a_known_reject_good_is_no_new_word_against_the_pass(both):
    plant, run, line = both
    line.tell(("second", "NG"))
    word, number = line.word
    says(plant.first, run, "OK").raise_for_status()   # knowing of the reject
    line.tell(("manager", "OK"))
    assert (word, line.word) == ("reject", ("disputed", number))
    assert now(plant, run) == HELD
    line.tell(("second", "NG"))   # its author says it again
    assert line.word[0] == "reject" and line.word[1] > number
    assert now(plant, run) == SENT_BACK


def test_a_record_that_only_waits_sends_nothing_back_until_somebody_objects(both):
    """The word turns from ``review`` into ``disputed``: with a number of its own, and the pass between the two goes back."""
    plant, run, line = both
    percent(plant.manager, plant.base, 100)
    line.tell(("first", "OK"))
    word, number = line.word
    percent(plant.manager, plant.base, 0)
    says(plant.first, run, "OK").raise_for_status()
    assert word == "review" and now(plant, run) == HELD
    line.tell(("manager", None))   # who is told of the waiting pass; for the second person nothing is there to take back
    assert line.word[0] == "disputed" and line.word[1] > number
    assert now(plant, run) == SENT_BACK


def test_an_own_undo_on_the_line_sends_nothing_back(both):
    plant, run, line = both
    says(plant.first, run, "OK").raise_for_status()
    line.tell(("second", "OK"), ("second", None))
    assert line.word[0] == "review" and now(plant, run) == HELD


def test_a_start_finds_what_the_act_itself_did_not_send_back(both):
    """As a version stored it that compared the photo with ``reject`` alone."""
    plant, run, line = both
    says(plant.first, run, "OK").raise_for_status()
    with plant.monkeypatch.context() as before:
        before.setattr(carried, "_queue_passes", lambda *args: False)
        line.tell(*WITHDRAWN)
        assert passes(plant, run) == HELD
    _restart(plant.project, upgrade=True, service=True)
    assert passes(plant, run) == SENT_BACK


@pytest.mark.parametrize("story, waited, expected", [
    ("the pass first", False, SENT_BACK), ("the dispute first", False, HELD), ("the pass first", True, SENT_BACK),
    ("the dispute first", True, SENT_BACK)],
    ids=["the pass came first", "the dispute came first", "it waited for a second person, and the pass came first",
         "it waited for a second person, and nobody knows which came first"])
def test_the_first_start_reads_the_order_of_a_version_that_called_every_wait_a_review(both, story, waited, expected):
    plant, run, line = both

    def disputed():
        percent(plant.manager, plant.base, 100 if waited else 0)
        line.tell(("first", "OK"))
        waiting = line.word
        percent(plant.manager, plant.base, 0)
        line.tell(("manager" if waited else "second", None))   # a second person is not told of a pass that waits
        with book(plant.project) as db:   # the wait had one number, from where it began
            db.execute("update mes.line_words set word='review',seq=? where id=?", (waiting[1] if waited else line.word[1], line.id))

    with plant.monkeypatch.context() as before:
        before.setattr(carried, "_queue_passes", lambda *args: False)
        if story == "the dispute first":
            disputed()
        says(plant.first, run, "OK").raise_for_status()
        if story == "the pass first":
            disputed()
        assert passes(plant, run) == HELD
    _restart(plant.project, upgrade=True, service=True)
    assert line.word[0] == "disputed" and now(plant, run) == expected

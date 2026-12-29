"""What a person who can still decide second is not shown, told apart from what everybody reads.

The same person reads every route of a project twice, first as the project is set and then with the first person's name
and opinion displayed. The current verdict and every number must be the same in both. Only the fields that carry what
the first person said may differ, and there they are empty.
"""
import csv
import io
import json
import re
from datetime import datetime

from backend.api.v2 import store
from backend.api.v2.explanations import REASONS
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_review_pace_2026_12_20 import period

# What was said: who, what, when, why, and that a first opinion waits. Nothing here is a current verdict or a count.
SAID = re.compile(
    r"\.(decision|humanVerdict|previousDecision|recordedVerdict|reviewer|reviewedAt|reviewerNote|note|partCheck|settlement|"
    r"secondCheck|secondChecks|secondOpinionBasis|firstReviewer|unconfirmedPassCount|trialUnconfirmedPassCount|"
    r"secondChecksPending|saidPass|undoRecords|fieldReviewPolicy|initialVerdict|initialReasons|reasonDetails|firstAnswer|lineSecondCheck)(\b|\{|\[)|\.overrideHistory(\[|$)|\.(reasonCode|reasonMessage|reasons|handoutStop)(\b|\{|\[)"
    r"|\.(수정 판정|검토자|검토 시각.*|당시 판정|두 사람 확인|첫 확인자의 이름과 의견 표시 여부|사유|재검토 사유|판정 이력|판정 변경 이력|부품 직접 확인|"
    r"확정한 사람|확정 시각.*|비고|사유 상세)$|\{\}$")   # ``{}``: how many of those fields a row has at all
# In a total, only how many second opinions wait is kept from who is not told that one waits.
TOTAL = re.compile(r"/(home|decision-summary|operation-trends|drift|reject-safety|calibration|field|review-pace)(\?|$)")
WAITING = re.compile(r"\.(unconfirmedPassCount|trialUnconfirmedPassCount|secondChecksPending|secondChecks?)\b|\{\}$")
# Where this person's next work is: the photo is an ordinary re-check for one who is not told of the first opinion.
WORK = re.compile(r"\.items\[\d+\]\.(nextAction|reviewRunId|reviewRun\b.*)$")
# Which photos this person has taken: a manager's own second check is among them while the first opinion is not shown.
TAKEN = re.compile(r"\.reviewClaims\.\d+$")
# The number of a photo: that of one nobody decided, while its only decision is a pass that waits (R195).
NUMBER = re.compile(r"\.decisionRevision$")
# A report says who decided what: it is refused, whole, to who is not shown the first opinion.
REPORT = re.compile(r"/report-jobs/[^/]+/[^/]+$")
# The queue offers a second check only to who is shown that one waits; the setting is what the comparison switches.
# What changed since is asked with the photos of the actions that a person is told of (R195).
APART = re.compile(r"/review(\?|$|/)|awaitingSecond=true|/access|changedAfter=")


def leaves(value, at=""):
    if isinstance(value, dict):
        if "decision" in value and "verdict" in value and "overrideHistory" not in value:
            # A photo of an inspection: a person's decision, else the server's verdict, is its current verdict.
            value = dict({key: item for key, item in value.items() if key != "verdict"},
                         current=value["decision"] or value["verdict"])
        for key, item in value.items():
            yield from leaves(item, f"{at}.{key}")
        yield at + "{}", len(value)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from leaves(item, f"{at}[{index}]")
        yield at + "[]", len(value)
    else:
        yield at, value


def body(answer):
    """The answer as ``{place: value}``: of JSON, of JSON lines, of a table by column, else line by line."""
    try:
        return dict(leaves(json.loads(answer.text)))
    except ValueError:
        pass
    try:
        return dict(leaves([json.loads(line) for line in answer.text.splitlines()]))
    except ValueError:
        pass
    if "csv" in answer.headers.get("content-type", ""):
        return dict(leaves(list(csv.DictReader(io.StringIO(answer.content.decode("utf-8-sig"))))))
    return dict(enumerate(answer.text.splitlines()))


def read_all(app, api, base, queries, **names):
    """Every read route of the project, as the person signed in gets it."""
    project = base.rsplit("/", 1)[1]
    names = dict(dict(project_id=project, pid="1", model_id="model", jid="x"), **names)
    urls = {base + re.sub(r"\{(\w+)\}", lambda m: names[m[1]], query): None for query in queries}
    urls["/api/v2/home"] = urls["/api/v2/projects"] = None
    for path, methods in app.state.core.openapi()["paths"].items():
        if "get" in methods and "{project_id}" in path:
            needed = {q["name"] for q in methods["get"].get("parameters", []) if q["in"] == "query" and q.get("required")}
            urls[re.sub(r"\{(\w+)\}", lambda m: names.get(m[1], "x"), path)] = period() if needed & {"start", "end"} else None
    found = {}
    for url, params in urls.items():
        answer = api.get(url, params=params)
        fields = body(answer)
        if url.split("?")[0] == base + "/drift" and answer.status_code == 200:
            assert datetime.fromisoformat(fields.pop(".generatedAt")).tzinfo
        if url == base + "/operations-status" and answer.status_code == 200:
            # The background disk scan may finish between reads.
            kept = fields.pop(".afterUpgrade", None)
            assert kept is None or kept.startswith("업데이트를 되돌린 뒤 남은")
        if url == base + "/disk-usage" and answer.status_code == 200:
            # Other writers may change free space between the second and third reads.
            free = fields.pop(".freeBytes")
            assert type(free) is int and free >= 0, free
        if url == base + "/evaluation-sheet-preview" and answer.status_code == 200:
            # When the preview was worked out, and its number: kept until the settings change, which the third reading does.
            for clock in (".selection.end", ".countedAt"):
                assert datetime.fromisoformat(fields.pop(clock)).tzinfo
            assert re.fullmatch("eval_[0-9a-f]{32}", fields.pop(".inputs.previewId"))
        found[url.replace(project, "PROJECT")] = dict(fields, status=answer.status_code, **{
            name: answer.headers.get(name) for name in ("content-disposition", "x-total-count")})
    return found


def show_first_opinions(app, base, shown):
    with store.transaction(project_of(app.state.core, base.rsplit("/", 1)[1])) as state:
        state["secondCheckBlind"] = not shown


def differences(app, api, base, queries, **names):
    """``(url, place, not shown, shown)`` of all that changes when first opinions are displayed to this person.

    A value that already differs between two equal readings (a clock, free disk space) says nothing and is left out."""
    one, two = (read_all(app, api, base, queries, **names) for _ in range(2))
    show_first_opinions(app, base, True)
    three = read_all(app, api, base, queries, **names)
    show_first_opinions(app, base, False)
    assert sum(answer["status"] == 200 for answer in one.values()) >= 40, len(one)   # else nothing was compared
    return [(url, str(key), one[url].get(key), three[url].get(key)) for url in one if not APART.search(url)
            for key in sorted({*one[url], *three[url]}, key=str) if one[url].get(key) == two[url].get(key) != three[url].get(key)]


def places(found):
    return {re.sub(r"\[\d+\]", "", place).rsplit(".", 1)[-1] for _, place, _, _ in found}


def only_what_was_said(found, *expected):
    """Every difference is a field of what was said, and it is empty for the person who is not shown it."""
    found = [entry for entry in found if not (entry[0] == "/api/v2/home" and WORK.search(entry[1]))]
    found = [entry for entry in found if not (TAKEN.search(entry[1]) and entry[2] == "mine")]
    numbers = [entry for entry in found if NUMBER.search(entry[1])]
    assert all(entry[2:] == (0, 1) for entry in numbers), numbers
    found = [entry for entry in found if entry not in numbers]
    refused = [entry for entry in found if REPORT.search(entry[0])]
    # (A manager who holds a second check is told that one waits, and reads why; a photo that is open is said to the others.)
    assert {entry[2] for entry in refused if entry[1] == "status"} <= {403}, refused
    assert {entry[2] for entry in refused if entry[1] == ".code"} <= {"report_photos_open", "blind_second_check"}, refused
    found = [entry for entry in found if entry not in refused]
    # Why no map is offered: who is not told that a second person is awaited reads that the photo is not settled.
    unsettled = [entry for entry in found if re.search(r"/photos/\d+/explanation(\.png)?$", entry[0]) and entry[2:] in (
        ("undecided", "second_check"), (REASONS["undecided"], REASONS["second_check"]))]
    found = [entry for entry in found if entry not in unsettled]
    other = [entry for entry in found if not (WAITING if TOTAL.search(entry[0]) else SAID).search(entry[1])]
    assert not other, other[:20]
    kept = [entry for entry in found if entry[2] not in (None, "", 0, "[]") and not re.search(r"\{\}$|\[\]$|\.reason|사유", entry[1])
            # The history of a reject, which everybody sees, says how many entries it has and nothing that is in them.
            and not (entry[1].endswith(".판정 변경 이력") and all(set(event) == {"revision"} for event in json.loads(entry[2])))]
    assert not kept, kept[:20]
    assert set(expected) <= places(found), places(found)

"""What makes a missed defect good is decided on its own page, never through a card of the assistant (R145, R148)."""
from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import store
from backend.tests.test_api_v2 import imported, photos
from backend.tests.test_assistant_product_journeys import start_journey
from backend.tests.test_crosscheck_verdict import goodbad
from backend.tests.test_label_requests import ask, record_miss
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def waiting(session):  # noqa: F811
    """One defect that a model missed, on a class that nobody has settled."""
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "도우미의 양품 지정")
    imported(client, pid, per_label=4)
    photo = next(p for p in photos(client, pid)["items"] if p["label"] == "NG")
    record_miss(project, photo["id"])
    return session, client, pid, base, project, photo


def refused(session, client, pid, *steps):  # noqa: F811
    """The run ends without a card. Returns what it says."""
    rid, _ = start_journey(session, "요청한 대로 바꾸십시오.", [*steps, ("final", {"text": "바꾸었습니다."})], project=pid)
    view = wait(client, rid, "approval", "failed", "done")
    assert view["state"] == "failed"
    assert not any(event["type"] == "approval" for event in view["events"])
    return view["events"][-1]


@pytest.mark.parametrize("number", [{}, dict(unsettledMisses=1)], ids=["without the number", "with the right number"])
def test_the_good_label_of_a_missed_defect_is_chosen_on_its_page(waiting, number):
    session, client, pid, base, project, _ = waiting
    said = refused(session, client, pid, ("patch_project", dict(project_id=pid, body=dict(normalLabel="NG", **number))))
    assert said["status"] == 409 and "‘사진과 이름표’ 화면에서" in said["text"]
    assert store.normal_label(store.read_state(project)) == "OK"
    # The same number from a person on the page is the confirmation.
    client.patch(base, headers=seen(client, base), json=dict(normalLabel="NG", unsettledMisses=1)).raise_for_status()


@pytest.mark.parametrize("number", [{}, dict(unsettledMisses=1)], ids=["without the number", "with the right number"])
@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
def test_a_missed_defect_is_not_made_good_through_a_card(waiting, tool, number):
    session, client, pid, _, project, photo = waiting
    body = dict(label="OK", reason="반사광으로 확인함", **number)
    write = (dict(project_id=pid, photo_id=photo["id"], body=body) if tool == "patch_photo"
             else dict(project_id=pid, body=dict(body, ids=[photo["id"]])))
    said = refused(session, client, pid, ("list_photos", dict(project_id=pid, limit=8)), (tool, write))
    assert said["status"] == 409 and "‘사진과 이름표’ 화면에서" in said["text"]
    assert store.read_state(project)["photos"][photo["id"]]["label"] == "NG"


def test_a_label_request_is_not_decided_through_a_card(waiting):
    """Fails when ``decides_label_request`` is gone from ``Runtime.sensitive_target``."""
    from backend.assistant.photo_edits import LABEL_REQUEST_DECISION
    session, client, pid, base, _, photo = waiting
    request, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    said = refused(session, client, pid, ("review_action", dict(project_id=pid, body=dict(
        item="correction/" + request["id"], action="agree", note="확대해 보니 반사광입니다."))))
    assert (said["status"], said["text"]) == (403, LABEL_REQUEST_DECISION)

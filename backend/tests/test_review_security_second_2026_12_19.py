"""Second independent review of the security fixes (docs/rebuild/review-security-second-2026-12-19.md).

The two findings are now guarded as ordinary tests. The assertions are the ones the review named.
"""
import time

from backend.engine.oriented_geometry import RotatedBox
from backend.tests.test_api_v2 import png
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_crosscheck_security_2026_12_17 import attempt, from_address
from backend.tests.test_team_assistant import wait  # noqa: F401  (fixture)
from backend.tests.test_team_server import ORIGIN, PASSWORD

pytest_plugins = ["backend.tests.test_team_server", "backend.tests.test_team_assistant"]


def _median(samples):
    ordered = sorted(samples)
    return ordered[len(ordered) // 2]


def test_a_login_answer_does_not_reveal_whether_the_account_exists(team):
    """A wrong password for a real account waits on the account row; a missing account does not."""
    app, _ = team
    client = from_address(app, "198.51.100.8")
    password = "wrong-password-0000"

    def elapsed(username):
        samples = []
        for _ in range(11):
            started = time.perf_counter()
            response = attempt(client, username, password)
            samples.append(time.perf_counter() - started)
            assert response.status_code == 401, response.text
        return _median(samples)

    missing, present = elapsed("nobody-zzzz"), elapsed("member")
    # Both answers are 401. A loaded machine moves both; one must not stay twice the other.
    assert min(missing, present) * 2 > max(missing, present), f"missing {missing:.3f}s, present {present:.3f}s"


def test_a_rotated_box_whose_envelope_is_unchanged_is_listed_on_the_card(session):  # noqa: F811
    """Flipping a box's head keeps the same place and size. The card must still say the box moved."""
    _, client = session
    project = client.post(API, json={"name": "박스 방향", "task": "detection"}).json()["id"]
    client.post(f"{API}/{project}/labels", json={"name": "긁힘"}).raise_for_status()
    client.patch(f"{API}/{project}", json={"directionEnabled": True}).raise_for_status()
    client.post(f"{API}/{project}/imports", files=[("files", ("part.png", png()))]).raise_for_status()

    def photo():
        return client.get(f"{API}/{project}/photos").json()["items"][0]

    pid = photo()["id"]
    rotated = dict(cx=10, cy=8, width=8, height=2, angle=0, direction=True)
    envelope = [float(value) for value in RotatedBox(**rotated).envelope()]
    box = dict(id="b1", cls="긁힘", x=envelope[0], y=envelope[1], w=envelope[2], h=envelope[3], rotated=rotated)
    client.put(f"{API}/{project}/photos/{pid}/annotation",
               json=dict(revision=0, reviewed=False, boxes=[box])).raise_for_status()
    flipped = dict(rotated, direction=False)
    rid, _ = start_journey(session, "박스를 저장하십시오.", [
        ("put_annotation", dict(project_id=project, photo_id=pid, body=dict(
            revision=photo()["revision"], reviewed=False,
            boxes=[dict(box, rotated=flipped)]))),
        ("final", {"text": "박스를 저장했습니다."}),
    ], project=project)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["type"] == "approval", card
    change = card["target"]["classChange"]
    # The head of the defect box is reversed. That is not an unchanged box.
    assert change["moved"], change
    assert change["unchanged"] == 0, change
    respond(client, rid, "approval", card, approve=True)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert photo()["boxes"][0]["rotated"]["direction"] is False


def test_a_new_stored_box_attribute_is_part_of_the_card_comparison():
    """A stored field the card comparison drops would let a save hide a change (S2-2)."""
    import inspect

    from backend.api.v2.detection import Box
    from backend.assistant import photo_edits
    from backend.engine.oriented_geometry import RotatedBox

    source = inspect.getsource(photo_edits.class_change_preview)
    assert "_box_record" in source and "changes[(old, new)]" in source and "_geometry" not in source
    stored = {"id": "b1", "cls": "긁힘", "x": 1.0, "y": 2.0, "w": 3.0, "h": 4.0,
              "rotated": {"cx": 2.0, "cy": 3.0, "width": 4.0, "height": 1.0, "angle": 0.0, "direction": True}}
    # Class changes have their own line. Every other stored field is in the before → after record.
    assert set(photo_edits._box_record(stored)) == set(Box.model_fields) - {"id", "cls"}
    assert set(photo_edits._box_record(stored)["rotated"]) == set(RotatedBox.model_fields)
    for field in set(Box.model_fields) - {"id", "cls"}:
        changed = {**stored, field: "other"}
        assert photo_edits._box_record(stored) != photo_edits._box_record(changed), field



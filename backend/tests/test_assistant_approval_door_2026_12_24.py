"""The assistant's approval card as a second door: is an act approved on a card as safe as the same act on its page?

Every row here is a gap of docs/rebuild/assistant-approval-door-2026-12-24.md. Only the final comparison may xfail
(``Gap``): an error while a case is prepared is a failure. Whoever repairs a row takes its mark away.
"""
import pytest

from backend.api.v2 import store
from backend.assistant import designation_preview
from backend.tests.photo_shown import look
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401
from backend.tests.test_assistant_photo_edits import current, two_photos  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import detector
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_review_claude_astra_fix_2026_12_22 import designation_facts
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]

# What the provider writes by itself. Nobody typed it, in the request or in an answer.
INVENTED = "현장에서 여러 번 확인했으므로 문제가 없습니다."


class Gap(AssertionError):
    """The card asks for less, or says less, than the page does for the same act."""


def gap(row, reason):
    return pytest.mark.xfail(strict=True, raises=Gap, reason=f"{row}: {reason}")


def propose(session, project, prompt, *steps):  # noqa: F811
    """The last event that the person sees: a card, or the refusal that came instead of it."""
    rid, _ = start_journey(session, prompt, [*steps, ("final", {"text": "결과를 확인하십시오."})], project=project)
    return rid, wait(session[1], rid, "approval", "failed", "done")["events"][-1]


def approve(session, rid, card):  # noqa: F811
    respond(session[1], rid, "approval", card, approve=True)
    end = wait(session[1], rid, "done", "failed")
    assert end["state"] == "done", end["events"][-1]


def missed(session, project, ids):  # noqa: F811
    """The first photo is good, the second a defect that a finished model called good."""
    app, client = session
    base = f"{API}/{project}"
    for pid, label in zip(ids, ["OK", "NG"]):
        client.patch(f"{base}/photos/{pid}", json=dict(label=label, revision=0)).raise_for_status()
    client.patch(base, json=dict(normalLabel="OK")).raise_for_status()
    directory = project_of(app.state.core, project)
    with store.transaction(directory) as state:
        store.add_job(state, "model", "training", last_state="done", validationOnly=True)
        state["jobs"]["model"]["frozenResults"] = dict(
            mistakes=[dict(photo=dict(id=ids[-1]), prediction="OK", truth="NG")])
    return directory


# ---------------------------------------------------------------- what the card of a pass says

@gap("AD-1", "the card of a pass does not say that somebody rejected the photo before")
def test_the_card_of_a_pass_says_that_the_photo_was_rejected_before(session, inspection_project):  # noqa: F811
    _, client = session
    args, path, policy = inspection_project
    said = dict(revision=0, policyRevision=policy)
    client.post(path + "/photos/1/decision", json=dict(decision="NG", **said)).raise_for_status()
    client.delete(path + "/photos/1/decision", params=dict(said, revision=1)).raise_for_status()
    row, = client.get(path + "/photos").json()["items"]
    assert row["rejectedBefore"] is True and row["decision"] is None   # the page asks a second time and says why
    look(client, path, 1)
    _, card = propose(session, args["project_id"], "사진을 합격으로 판정하십시오.", (
        "review_inspection", dict(args, body=dict(decision="OK", override=True, revision=2, policyRevision=policy))))
    assert card["type"] == "approval", card
    if card["target"]["review"].get("rejectedBefore") is not True:
        raise Gap(sorted(card["target"]["review"]))


@gap("AD-2", "the card of a pass neither shows nor mentions the places that the model marked")
def test_the_card_of_a_pass_carries_the_places_the_model_marked(session, inspection_project):  # noqa: F811
    _, client = session
    args, path, _ = inspection_project
    row, = client.get(path + "/photos").json()["items"]
    assert len(row["regionDecisions"]) == 1    # the page draws it on the photo until somebody hides it
    look(client, path, 1)
    _, card = propose(session, args["project_id"], "사진을 합격으로 판정하십시오.", (
        "review_inspection", dict(args, body=dict(decision="OK"))))
    assert card["type"] == "approval", card
    if not card["target"]["review"].get("regions"):
        raise Gap(sorted(card["target"]["review"]))


# ---------------------------------------------------------------- whose words the record holds

@gap("AD-4", "the reason of a designation is the provider's sentence, stored as the person's")
def test_a_designation_is_not_justified_in_the_providers_words(session, monkeypatch):  # noqa: F811
    _, client = session
    pid, project = detector(session)
    mid = "job_abcd1234"
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done")
    designation_facts(monkeypatch, dict(split="val", total=20, defects=10, missed=3))
    rid, card = propose(session, pid, "새 모델을 운영 모델로 지정하십시오.", (
        "activate_model", dict(model_id=mid, project_id=pid, body=dict(reason=INVENTED))))
    if card["type"] != "approval":
        return
    approve(session, rid, card)
    entry = store.read_state(project)["designationHistory"][-1]
    assert entry["modelId"] == mid
    if entry["reason"] == INVENTED:
        raise Gap(entry["reason"])


@gap("AD-4", "the reason for turning a missed defect into a good photo is the provider's sentence")
@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
def test_a_missed_defect_does_not_become_good_in_the_providers_words(session, two_photos, tool):  # noqa: F811
    project, ids = two_photos
    directory = missed(session, project, ids)
    body = dict(label="OK", reason=INVENTED)
    target = (dict(project_id=project, body=dict(body, ids=ids)) if tool == "bulk_move"
              else dict(project_id=project, photo_id=ids[-1], body=body))
    rid, card = propose(session, project, "사진의 이름표를 OK로 변경하십시오.",
                        ("list_photos", dict(project_id=project, limit=2)), (tool, target))
    if card["type"] != "approval":
        return
    approve(session, rid, card)
    photo = store.read_state(directory)["photos"][ids[-1]]
    if photo["label"] == "OK" and photo["labelCorrections"][-1]["reason"] == INVENTED:
        raise Gap(photo["labelCorrections"][-1])


@gap("AD-4", "the question to an expert is the provider's sentence, stored as the person's")
def test_a_question_to_an_expert_is_not_asked_in_the_providers_words(session, two_photos):  # noqa: F811
    from backend.api.v2 import review_claims

    project, ids = two_photos
    rid, card = propose(session, project, "첫 번째 사진의 전문가 확인을 요청하십시오.", (
        "flag_expert", dict(project_id=project, body=dict(photoId=ids[0], reason=INVENTED))))
    if card["type"] != "approval":
        return
    approve(session, rid, card)
    state = store.read_state(project_of(session[0].state.core, project))
    asked, = review_claims.expert_requests(state, ids[0]).values()
    if asked["reason"] == INVENTED:
        raise Gap(asked)


# ---------------------------------------------------------------- which photos, and which rule

@gap("AD-5", "the card of a bulk change counts the photos and names none")
def test_the_card_of_a_bulk_change_names_its_photos(session, two_photos):  # noqa: F811
    project, ids = two_photos
    _, card = propose(session, project, "사진 두 장의 이름표를 재검토로 바꾸십시오.",
                      ("list_photos", dict(project_id=project, limit=2)),
                      ("bulk_move", dict(project_id=project, body=dict(ids=ids, label="재검토"))))
    assert card["type"] == "approval" and card["target"]["classChange"]["photoCount"] == 2, card
    if set(card["target"].get("photoNames") or ()) != set(ids):   # as the card of a deletion does
        raise Gap(sorted(card["target"]))


@gap("AD-6", "the card of a bulk change does not say how many missed defects become good")
def test_the_card_of_a_bulk_change_counts_the_missed_defects(session, two_photos):  # noqa: F811
    project, ids = two_photos
    missed(session, project, ids)
    reason = "원본에서 조명 반사를 확인했습니다."
    _, card = propose(session, project, "사진의 이름표를 OK로 변경하십시오. 사유는 다음과 같습니다. " + reason,
                      ("list_photos", dict(project_id=project, limit=2)),
                      ("bulk_move", dict(project_id=project, body=dict(ids=ids, label="OK", reason=reason))))
    if card["type"] != "approval":
        return    # refused before the card: nobody is asked to approve it
    change = card["target"]["classChange"]
    assert change["changes"] == [{"from": "NG", "to": "OK", "count": 1}]
    if change.get("missedDefects") != 1:
        raise Gap(change)


@gap("AD-7", "a card stores a pass rule that is easier than the stored one, which the page never does")
def test_a_card_does_not_loosen_the_pass_rule(session):  # noqa: F811
    _, client = session
    project = client.post(API, json=dict(name="판정 기준", reviewThreshold=.9)).json()["id"]
    rid, card = propose(session, project, "판정 기준을 0.6으로 바꾸십시오.", (
        "patch_project", dict(project_id=project, body=dict(reviewThreshold=.6))))
    if card["type"] == "approval":
        approve(session, rid, card)
    if client.get(f"{API}/{project}").json()["reviewThreshold"] != .9:
        raise Gap(card["target"])


@gap("AD-8", "the card of a designation is the same whether the present model misses nothing or nine defects")
def test_the_card_of_a_designation_compares_with_the_present_model():
    from backend.api.v2.designation import DesignationPreview

    def shown(present):
        return designation_preview.lines(DesignationPreview(
            modelId="job_abcd1234", modelDisplayName="새 모델", currentModelId="job_bcad1234",
            currentModelDisplayName="지금 모델", rollback=False, alreadyDesignated=False,
            candidate=dict(split="val", total=40, defects=20, missed=2),
            current=dict(split="val", total=40, defects=20, missed=present),
            warning="missed_defects", reasonRequired=True, fieldComparisonRequired=False))

    assert any("놓친 불량 2장" in line for line in shown(0))
    if shown(0) == shown(9):
        raise Gap(shown(0))

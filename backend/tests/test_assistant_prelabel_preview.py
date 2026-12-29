"""Prelabel review cards resolve the same photo, job and box as the editor."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import Response

from backend.assistant import approval_values, prelabel_preview


@pytest.fixture
def view():
    proposal = dict(cls="긁힘", x=7, y=8, w=10, h=2, score=.999999, status="pending")
    return dict(
        photo=dict(id="photo", photoVersion="a" * 64, revision=3, width=60, height=40, boxes=[]),
        batch=dict(
            photoId="photo", photoVersion="a" * 64, jobId="group",
            proposals=[dict(proposal, id="old", status="rejected"), dict(proposal, id="selected")],
        ),
    )


def preview(view, action="accept", *, approved=False, **extra):
    body = dict(operationId="review", action=action, photoVersion="a" * 64, revision=3, **extra)
    if action in ("accept", "edit_accept", "reject", "certainty"):
        body["proposalId"] = "selected"
    args = approval_values.canonical_body("review_prelabel", dict(body=body))
    target = dict(photo_id="photo", job_id="group")
    if approved:
        target["writeChange"] = {}
    client = AsyncMock()
    client.get.return_value = Response(200, json=view)
    result = asyncio.run(prelabel_preview.preview(dict(client=client), "/project", target, args))
    client.get.assert_awaited_once_with("/project/photos/photo/prelabel")
    return result["writeChange"]


def test_accept_marks_the_selected_proposal_in_original_order(view):
    card = preview(view)
    assert card["lines"][0] == "제안 2 · 긁힘 · 점수 99.99% 초과 · 채택"
    assert "사진은 확인 전" in card["lines"][-1]
    assert card["outline"] == dict(width=60, height=40, points=[[7, 8], [17, 8], [17, 10], [7, 10]])


def test_edit_shows_the_new_class_and_rotation_and_uses_the_saved_id(view):
    box = dict(id="temporary", cls="찍힘", x=18, y=6, w=4, h=8,
               rotated=dict(cx=20, cy=10, width=8, height=4, angle=-90))
    card = preview(view, "edit_accept", box=box)
    assert card["lines"][0].endswith("수정 후 채택")
    assert "찍힘" in card["lines"][1] and "회전" in card["lines"][1]
    assert card["outline"]["points"] == [[18, 6], [22, 6], [22, 14], [18, 14]]
    body = dict(operationId="edit", action="edit_accept", photoVersion="a" * 64,
                revision=3, proposalId="selected", box=box)
    saved = approval_values.canonical_body("review_prelabel", dict(body=body))["body"]
    assert saved["box"]["id"] == "selected" and box["id"] == "temporary"
    assert preview(view, "add", box=box)["lines"][0] == "박스 추가"


def test_review_effects_are_distinct_and_photo_confirmation_requires_decisions(view):
    assert "제외" in preview(view, "reject")["lines"][-1]
    assert "‘추가’" in preview(view, "certainty", certainty="ambiguous")["lines"][-1]
    assert "2개를 표시" in preview(view, "shown")["lines"][-1]
    with pytest.raises(HTTPException, match=prelabel_preview.UNAVAILABLE):
        preview(view, "confirm")
    view["batch"]["proposals"][1]["status"] = "rejected"
    assert "불량 없음" in preview(view, "confirm")["lines"][1]


@pytest.mark.parametrize("change", ["photo", "version", "revision", "job", "batch", "absent", "duplicate", "decided"])
def test_wrong_or_changed_proposal_never_gets_a_valid_card(view, change):
    photo, batch = view["photo"], view["batch"]
    if change == "photo":
        photo["id"] = "other"
    elif change == "version":
        photo["photoVersion"] = "b" * 64
    elif change == "revision":
        photo["revision"] += 1
    elif change == "job":
        batch["jobId"] = "new"
    elif change == "batch":
        batch["photoVersion"] = "b" * 64
    elif change == "absent":
        view["batch"] = None
    elif change == "duplicate":
        batch["proposals"].append(batch["proposals"][1])
    else:
        batch["proposals"][1]["status"] = "rejected"
    with pytest.raises(HTTPException, match=prelabel_preview.UNAVAILABLE):
        preview(view)
    with pytest.raises(HTTPException, match=prelabel_preview.CHANGED):
        preview(view, approved=True)


def test_confirm_marks_the_exact_rotated_boxes_and_refuses_partial_drawings(view):
    view["batch"]["proposals"][1]["status"] = "accepted"
    box = dict(id="selected", cls="찍힘", x=18, y=6, w=4, h=8,
               rotated=dict(cx=20, cy=10, width=8, height=4, angle=-90))
    view["photo"]["boxes"] = [box]
    body = prelabel_preview.PrelabelReview(action="confirm", operationId="op", revision=3, photoVersion="a"*64)
    card = prelabel_preview._summary(body, view["photo"], view["batch"])
    assert card["drawing"]["marks"] == [dict(cls="찍힘", points=[[18, 6], [22, 6], [22, 14], [18, 14]])]
    with pytest.raises(HTTPException, match="100개"):
        prelabel_preview.drawing(view["photo"], [box]*101)
    with pytest.raises(HTTPException, match="좌표"):
        prelabel_preview.drawing(view["photo"], [dict(box, x=61)])

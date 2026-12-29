"""Describe the exact proposal from the current photo, without trusting a provider's description."""

import re

from fastapi import HTTPException

from backend.api.v2 import detection
from backend.api.v2.prelabel import PrelabelReview
from backend.api.v2.report_sorting import photo_confidence
from .approval_labels import PRELABEL_ACTIONS, PRELABEL_ORDER

UNAVAILABLE = "현재 사진의 사전 박스를 확인할 수 없습니다. 사진과 이름표에서 제안과 저장된 박스를 확인하십시오."
CHANGED = "사진이나 사전 박스가 바뀌어 검수하지 않았습니다. 사진과 이름표에서 최신 제안을 확인하십시오."


TOO_MANY = "박스가 100개를 넘어 모두 표시할 수 없습니다. 사진과 이름표에서 확인하십시오."
UNFIT = "사진에 박스를 표시할 수 없습니다. 사진 원본과 크기, 박스 종류와 좌표를 확인하십시오."


def _mark(box, photo):
    """Use the same original-pixel corners as the editor, including the rotation."""
    x, y, w, h = box.x, box.y, box.w, box.h
    if x + w > photo["width"] or y + h > photo["height"]:
        raise ValueError
    if box.rotated:
        points = box.rotated.corners().tolist()
    else:
        points = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    return dict(width=photo["width"], height=photo["height"], points=points)


def drawing(photo, boxes, removed=0):
    """Photo caption, geometry and classes, never the authors or other private box metadata."""
    if len(boxes) > 100:
        raise HTTPException(422, TOO_MANY)
    marks = []
    try:
        for raw in boxes:
            box = detection.Box(**{key: raw[key] for key in detection.Box.model_fields if key in raw})
            mark = _mark(box, photo)
            if any(not (0 <= x <= photo["width"] and 0 <= y <= photo["height"]) for x, y in mark["points"]):
                raise ValueError
            marks.append(dict(cls=box.cls, points=mark["points"]))
        return dict(name=photo.get("file") or photo.get("name"), width=photo["width"], height=photo["height"],
                    count=len(boxes), removed=removed, marks=marks)
    except (KeyError, ValueError, TypeError):
        raise HTTPException(422, UNFIT) from None


def _summary(body, photo, batch):
    boxes, proposals = photo["boxes"], batch["proposals"]
    action = body.action
    change = {"lines": [PRELABEL_ACTIONS[action]]}
    lines = change["lines"]
    box = body.box
    if body.proposalId is not None:
        matches = [(i, p) for i, p in enumerate(proposals, 1) if p["id"] == body.proposalId]
        if len(matches) != 1 or matches[0][1]["status"] != "pending":
            raise ValueError
        number, proposal = matches[0]
        score = photo_confidence(proposal["score"])
        if score is None:
            raise ValueError
        original = detection.Box(**{key: proposal[key] for key in detection.Box.model_fields if key in proposal})
        lines[0] = f"제안 {number} · {original.cls} · 점수 {score} · {PRELABEL_ACTIONS[action]}"
        box = box or original
    if box is not None:
        change["outline"] = _mark(box, photo)
        kind = "회전 박스" if box.rotated else "박스"
        if action in {"add", "edit_accept"}:
            lines.append(f"표시한 {kind}를 ‘{box.cls}’ 이름표로 저장합니다.")
        if box.rotated:
            r = box.rotated
            lines.append(f"원본 기준(픽셀) · 중심 ({r.cx:.1f}, {r.cy:.1f}) · "
                         f"크기 {r.width:.1f} × {r.height:.1f} · 각도 {r.angle:.1f}°")
        else:
            lines.append(f"원본 기준(픽셀) · 왼쪽 {box.x:.1f} · 위 {box.y:.1f} · 크기 {box.w:.1f} × {box.h:.1f}")
    if action in {"add", "accept", "edit_accept"}:
        lines.append(f"저장한 박스 {len(boxes)}개 → {len(boxes) + 1}개 · 사진은 확인 전 상태로 저장합니다.")
    elif action == "confirm":
        if any(p["status"] == "pending" for p in proposals):
            raise ValueError
        lines.append(f"저장한 박스 {len(boxes)}개로 사진 확인을 완료합니다." if boxes
                     else "저장한 박스가 없어 불량 없음으로 사진 확인을 완료합니다.")
    elif action == "reject":
        lines.append("이 제안만 제외합니다. 저장한 박스는 바뀌지 않습니다.")
    elif action == "certainty":
        order = PRELABEL_ORDER[body.certainty]
        lines.append(f"검수 순서를 ‘{order}’로 바꿉니다. 제안은 채택하지 않습니다.")
    else:
        lines.append(f"제안 {len(proposals)}개를 표시한 것으로 기록합니다. 제안은 채택하지 않습니다.")
    result = {"writeChange": change}
    if action == "confirm":
        result["drawing"] = drawing(photo, boxes)
    return result


async def preview(run, base, target, args):
    """Read the latest batch both before approval and immediately before dispatch."""
    pid = target["photo_id"]
    failure = HTTPException(412, CHANGED) if "writeChange" in target else HTTPException(422, UNAVAILABLE)
    if not isinstance(pid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", pid):
        raise failure
    response = await run["client"].get(f"{base}/photos/{pid}/prelabel")
    if not response.is_success:
        if response.status_code in (404, 409, 422):
            raise failure
        raise HTTPException(response.status_code, UNAVAILABLE)
    try:
        view = response.json()
        photo, batch = view["photo"], view["batch"]
        body = PrelabelReview.model_validate(args["body"], strict=True)
        if (photo["id"] != pid or photo["revision"] != body.revision
                or photo["photoVersion"] != body.photoVersion or batch["photoId"] != pid
                or batch["jobId"] != target["job_id"] or batch["photoVersion"] != body.photoVersion):
            raise failure
        return dict(_summary(body, photo, batch), _sourceModel=batch.get("modelId"))
    except (KeyError, TypeError, ValueError):
        raise failure from None

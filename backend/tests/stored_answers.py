"""Stored classification results in the form that the product writes: the table and the rows tell the same."""


def wrong_rows(labels, cells):
    """The rows that the product stores beside such a table: one for each wrong answer, with its photo."""
    wrong = [(truth, prediction) for truth, row in zip(labels, cells) for prediction, n in zip(labels, row)
             if truth != prediction for _ in range(n)]
    return [dict(photoId=f"wrong-{i}", name=f"wrong-{i}.png", truth=truth, prediction=prediction, confidence=.99,
                 summary=f"정답 {truth}, 모델 판정 {prediction} (확신도 99%). 시험 사진입니다.")
            for i, (truth, prediction) in enumerate(wrong)]


def lost_box(photo):
    """The row of a photo whose only defect the detector did not find."""
    return dict(photoId=photo, name=f"{photo}.png", width=64, height=64, false=[],
                missed=[dict(id="1", cls="scratch", x=8, y=8, w=10, h=10)])


def found_or_lost(defective, lost):
    """The counts and regions of one photo of a segmentation result."""
    region = [dict(cls="scratch", x=8, y=8, w=10, h=10, area=100)]
    return dict(defective=defective, falseRegions=[], missedRegions=region if defective and lost else [],
                foundRegions=region if defective and not lost else [],
                perClass=dict(scratch=dict(found=int(defective and not lost), missed=int(defective and lost), false=0)))


def reevaluated(metrics, **fields):
    """A later evaluation as the server keeps it."""
    total = metrics.get("total") or 0
    return dict(dict(label="현재 이름표로 다시 평가", evaluatedAt=1., evaluatedBy="admin", originalTotal=total, evaluated=total, excluded=0,
                     exclusions={}, coverage=1., partial=False, rankingAllowed=True), **fields, metrics=metrics)


def classified(labels, cells, split="test"):
    """A stored classification result that tells the same in its table, its counts and its rows."""
    return dict(split=split, total=sum(map(sum, cells)), correct=sum(row[i] for i, row in enumerate(cells)),
                confusion=dict(labels=labels, cells=cells), mistakes=wrong_rows(labels, cells))

"""Prioritize photos for human labelling, using no ground truth from the pool."""

from dataclasses import dataclass

import numpy as np
from PIL import Image

from .getitune_portable import iou


@dataclass(frozen=True)
class Candidate:
    photo_id: str
    embedding: np.ndarray
    uncertainty: float
    disagreement: bool



def disagree(one, other):
    if one[0] != other[0]:
        return True
    left, right = one[1], other[1]
    if len(left) != len(right):
        return True
    for label in {box["cls"] for box in left}:
        def coordinates(rows):
            return np.array([[b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]]
                             for b in rows if b["cls"] == label])
        first, second = coordinates(left), coordinates(right)
        if first.shape != second.shape:
            return True
        available = np.ones(len(second), dtype=bool)
        for box in first:
            scores = np.where(available, iou(box, second), -1)
            best = scores.argmax()
            if scores[best] < .3:
                return True
            available[best] = False
    return False

def embedding(image):
    pixels = np.asarray(image.convert("RGB").resize((16, 16), Image.Resampling.BOX),
                        dtype=np.float32) / 255
    cells = pixels.reshape(4, 4, 4, 4, 3)
    color = cells.mean(axis=(1, 3)).ravel()
    gray = pixels.mean(axis=2)
    dx = np.abs(np.diff(gray, axis=1, append=gray[:, -1:]))
    dy = np.abs(np.diff(gray, axis=0, append=gray[-1:, :]))
    contrast = np.minimum(1, 4 * (dx + dy).reshape(4, 4, 4, 4).mean(axis=(1, 3))).ravel()
    # Euclidean distance between any two descriptors is bounded by one.
    return np.concatenate((color, contrast)) / np.sqrt(color.size + contrast.size)


def uncertainty(score, threshold):
    return max(0., 1. - abs(score - threshold) / .25)


def rank(candidates, training, limit):
    rows = sorted(candidates, key=lambda row: row.photo_id)
    if not rows:
        return []
    features = np.stack([row.embedding for row in rows])
    novel = np.zeros(len(rows))
    if len(training):
        references = np.stack(training)
        novel.fill(1)
        for reference in references:
            novel = np.minimum(novel, np.linalg.norm(features - reference, axis=1))
    diversity = np.ones(len(rows))
    base = np.array([.5 * row.uncertainty + .25 * row.disagreement for row in rows])
    order = []
    for _ in range(min(limit, len(rows))):
        combined = base + .2 * novel + .35 * diversity - (diversity < .02)
        i = int(combined.argmax())
        row = rows[i]
        reasons = []
        if row.disagreement:
            reasons.append("두 모델의 결과가 서로 다릅니다.")
        if row.uncertainty >= .6:
            reasons.append("모델 점수가 판정 기준에 가깝습니다.")
        if novel[i] >= .08:
            reasons.append("가장 비슷한 학습 사진과도 색과 무늬가 차이 납니다.")
        if order and diversity[i] >= .08:
            reasons.append("앞서 고른 사진들과 색과 무늬가 다릅니다.")
        if not reasons:
            reasons.append("등록된 사진에 확인할 이름표가 남아 있습니다.")
        order.append(dict(photoId=row.photo_id, reasons=reasons, uncertainty=round(row.uncertainty, 4),
                          disagreement=row.disagreement, novelty=round(float(novel[i]), 4) if len(training) else None,
                          diversity=round(float(diversity[i]), 4) if len(order) else None))
        base[i] = -np.inf
        diversity = np.minimum(diversity, np.linalg.norm(features - features[i], axis=1))
        # Visually near-identical photos move behind distinct photos regardless of score.
    return order

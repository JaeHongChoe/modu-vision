"""Streaming pixel AUROC bounds at native resolution and exact image ranking metrics."""

import numpy as np
from sklearn.metrics import precision_recall_curve, roc_auc_score


class PixelAUC:
    def __init__(self):
        self.hist = np.zeros((2, 65536), dtype=np.int64)

    def update(self, truth, score):
        if truth.shape != score.shape or not np.isfinite(score).all():
            raise ValueError("Missing or non-finite native-resolution map")
        if np.min(score) < 0 or np.max(score) > 1:
            raise ValueError("Expected normalized scores")
        bins = (score * 65535).astype(np.int32)
        for i in (0, 1):
            self.hist[i] += np.bincount(bins[truth == i], minlength=65536)

    def result(self):
        neg, pos = self.hist.astype(float)
        pairs = neg.sum() * pos.sum()
        if not pairs:
            raise ValueError("Both pixel classes are required")
        lo = np.dot(pos, neg.cumsum() - neg) / pairs
        ties = np.dot(pos, neg) / pairs
        return dict(pixelAUROC=float(lo + ties / 2), pixelAUROCErrorBound=float(ties / 2))


def metrics(labels, scores):
    prec, rec, _ = precision_recall_curve(labels, scores)
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-15)
    return dict(imageAUROC=float(roc_auc_score(labels, scores)), imageF1Max=float(max(f1)))


def counts(rows):
    return dict(
        good=sum(not defect for defect, _ in rows),
        defects=sum(defect for defect, _ in rows),
        missed=sum(defect and decision == "OK" for defect, decision in rows),
        rejected=sum(not defect and decision == "NG" for defect, decision in rows),
        review=sum(decision == "REVIEW" for _, decision in rows),
    )

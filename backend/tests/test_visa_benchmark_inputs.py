
import pytest

from scripts.rebuild.audit_visa import audit
from scripts.rebuild.visa_classification import split_rows


def manifest(root, body):
    path = root / "split_csv/2cls_highshot.csv"
    path.parent.mkdir()
    path.write_text("object,split,label,image,mask\n" + body, encoding="utf-8")
    return path


def test_unknown_classification_category_refused(tmp_path):
    manifest(tmp_path, "candle,train,normal,candle.jpg,\n")
    with pytest.raises(ValueError, match="Missing"):
        split_rows(tmp_path, "pcb1")


@pytest.mark.parametrize("body", [
    "candle,train,anomaly,image.jpg,missing.png\n",
    "candle,test,normal,../external.jpg,\n",
    "candle,val,normal,image.jpg,\n",
    "candle,train,normal,image.jpg,\ncandle,test,normal,image.jpg,\n",
])
def test_invalid_manifest_refused(tmp_path, body):
    (tmp_path / "image.jpg").write_bytes(b"image")
    with pytest.raises(ValueError):
        audit(tmp_path, manifest(tmp_path, body))


def test_duplicate_content_across_splits_reported(tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).write_bytes(b"duplicate")
    rows = manifest(tmp_path, "candle,train,normal,a,\ncandle,test,normal,b,\n")
    assert audit(tmp_path, rows)["crossSplitDuplicates"] == 1


def test_human_workload_selection_uses_only_validation():
    from scripts.rebuild.visa_selection import winners

    def result(name, reviewed, rejected, test_missed):
        return dict(preset=name, missed=test_missed, policy=dict(counts=dict(
            missed=0, review=reviewed, rejected=rejected)))
    assert winners([result("a", 1, 9, 0), result("b", 2, 1, 5)]) == dict(
        interventions=["b"], existing=["a"])


def test_pixel_ranking_bounds_cover_exact_auc():
    import numpy as np
    from sklearn.metrics import roc_auc_score
    from scripts.rebuild.visa_metrics import PixelAUC

    truth = np.array([[False, True], [True, False]])
    scores = np.array([[.1, .100001], [.3, .4]])
    hist = PixelAUC()
    hist.update(truth, scores)
    row = hist.result()
    exact = roc_auc_score(truth.ravel(), scores.ravel())
    assert abs(row["pixelAUROC"] - exact) <= row["pixelAUROCErrorBound"]
    with pytest.raises(ValueError):
        hist.update(truth, np.full(truth.shape, np.nan))

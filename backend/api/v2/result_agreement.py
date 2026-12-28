"""Whether the parts of one stored result tell the same.

A result holds some of its facts twice: the wrong answers in a table and as rows with their photos, a count beside the rows
it was counted from, a verdict beside its score. Where the two differ, one of them was damaged and nobody can say which, so
no number of this result can be given (``stored_results``). Compared is only what every version of the product
wrote from the same answers; the numbers of a result that it wrote itself always agree.
"""
from collections import Counter


def _must(agree, what):
    if not agree:
        raise ValueError(f"the parts of the result differ: {what}")


def photo_of(row):
    return row.get("photoId") or (row.get("photo") or {}).get("id")


def answered(row):
    """What the photo showed and what the model said. Without both nobody can tell whether the model missed it."""
    truth, prediction = row.get("truth"), row.get("prediction")
    _must(truth and prediction, "a photo without an answer")
    return truth, prediction


def unanswered(result, row):
    """A photo that the patch engine could not process. It is a re-check there as in an inspection: no wrong answer and no
    miss. Its result stores it among the mistakes, and counts it in the total and not in the table."""
    return (result.get("family") == "patch" and row.get("prediction") is None and row.get("score") is None
            and row.get("verdict") == "REVIEW" and row.get("reason") in (None, "processing_failed"))


def _named(rows):
    _must(all(isinstance(photo_of(row), str) for row in rows), "a wrong row names no photo")


def _told(whole, part, *keys):
    """Every count that ``whole`` stores under one of the keys is the one of ``part``."""
    for key in keys:
        _must(type((whole or {}).get(key)) is not int or whole[key] == part[key], key)


def table(result):
    """The table of a classification result as ``{(truth, prediction): photos}``, or None if the result has none."""
    stored = result.get("confusion")
    if not stored or stored.get("cells") is None:
        return None
    names, cells = stored["labels"], stored["cells"]
    _must(len({*names}) == len(names) == len(cells) and all(len(row) == len(names) for row in cells), "table")
    return {(truth, prediction): n for truth, row in zip(names, cells) for prediction, n in zip(names, row)}


def _classification(result):
    rows, cells = result.get("mistakes") or [], table(result)
    wrong = [row for row in rows if not unanswered(result, row)] if result.get("family") == "patch" else rows
    pairs = Counter(map(answered, wrong))
    _named(wrong)
    if cells is not None:  # A pair with a class that the table does not have is not in the table either.
        _must(pairs == {pair: n for pair, n in cells.items() if n and pair[0] != pair[1]}, "table and wrong answers")
        _told(result, dict(total=sum(cells.values()) + len(rows) - len(wrong)), "total")
    if type(result.get("correct")) is int:
        _told(result, dict(total=result["correct"] + len(rows)), "total")


def _patch(task, result):
    rows = result.get("photos") or []
    if task == "classification" and (cells := table(result)) is not None:
        said = [row for row in rows if not unanswered(result, row)]
        _must(Counter(map(answered, said)) == {pair: n for pair, n in cells.items() if n}, "table and photos")
    _named([row for row in rows if row["defective"]])
    _told(result, dict(total=len(rows), missed=sum(row["defective"] and row["verdict"] == "OK" for row in rows),
                       falseRejects=sum(not row["defective"] and row["verdict"] == "NG" for row in rows)),
          "total", "missed", "falseRejects")


def _detection(result):
    rows, classes = result.get("mistakes") or [], result.get("perClass")
    # The engine writes these together. An earlier version wrote none of the first two, and the file is made again.
    _must(("inclusiveCutoff" in result) == ("defaultThreshold" in result) and not (
        "inclusiveCutoff" in result and any(result.get(key) is None for key in (
            "confidenceThreshold", "defaultThreshold", "validationScores", "perClass", "mistakes", "totalPhotos", "defectivePhotos",
            "photosWithMatchedDefect", "truncatedPhotos", "countsComplete"))), "a part is gone")
    if classes is not None:
        for key in ("missed", "false"):
            _must({name: c[key] for name, c in classes.items() if c.get(key)}
                  == Counter(box["cls"] for row in rows for box in row.get(key) or ()), f"{key} boxes")
    lost = [row for row in rows if row.get("missed")]
    _named(lost)
    defects, hit = result.get("defectivePhotos"), result.get("photosWithMatchedDefect")
    if type(defects) is type(hit) is int:  # No box of these photos was found, so each of them has a row.
        _must(0 <= defects - hit <= len(lost), "photos without a found defect")
    if "validationScores" in result or "testScores" in result or "validation" in result:
        from .localization_gate import shown_scores, validation_part
        test = result.get("split") == "test"
        _must("validationScores" in result and test == ("testScores" in result) == ("validation" in result), "cohorts")
        if test:
            _must(result["validation"].get("split") == "val", "selection split")
        for part in ([result, validation_part(result)] if test else [result]):
            scores = shown_scores(part)
            _told(part, dict(totalPhotos=len(scores), defectivePhotos=sum(bool(row[0]) for row in scores)),
                  "totalPhotos", "defectivePhotos")


def segmented(row):
    """One photo of a segmentation result: its counts by class are those of its regions."""
    classes = row.get("perClass")
    if classes is not None:
        for key, regions in (("missed", row.get("missedRegions")), ("false", row.get("falseRegions"))):
            if regions is not None:
                _must({name: c[key] for name, c in classes.items() if c.get(key)} == Counter(r["cls"] for r in regions), f"{key} regions")
        _must(row["defective"] == any(c["found"] or c["missed"] for c in classes.values()), "defective")
    if row["defective"]:
        _named([row])


def _segmentation(result):
    from .verdict import detection_verdict
    rows = result.get("photos") or []
    for row in rows:
        segmented(row)
        if result.get("threshold") is not None and "verdictAtThreshold" in row:
            boxes = [dict(confidence=row["score"])] if row.get("score") else []
            _must(row["verdictAtThreshold"] == detection_verdict(boxes, result["threshold"]), "verdict and score")
    if result.get("perClass") is not None:
        _must(all(row.get("split") and "perClass" in row for row in rows), "a photo without its counts")
        sums = {}
        for row in rows:
            if row["split"] == result.get("split"):
                for name, c in (row.get("perClass") or {}).items():
                    sums.setdefault(name, Counter()).update({key: c[key] for key in ("found", "missed", "false") if key in c})
        _must(result["perClass"].keys() == sums.keys(), "classes")
        for name, c in result["perClass"].items():
            _told(c, sums[name], "found", "missed", "false")
    defects = [row for row in rows if row["defective"] and row.get("split") == "val"]
    if evidence := result.get("passEvidence"):
        _told(evidence, dict(defectiveValidationPhotos=len(defects),
                             falsePasses=sum(row.get("verdictAtThreshold") == "OK" for row in defects)),
              "defectiveValidationPhotos", "falsePasses")
    if recall := (result.get("validationRecall") or {}).get("photo"):
        # Pass evidence always describes validation. Recall describes the displayed cohort.
        if result.get("split") == "test":
            defects = [row for row in rows if row["defective"] and row.get("split") == "test"]
        _told(recall, dict(total=len(defects), hit=sum(any(c["found"] for c in (row.get("perClass") or {}).values()) for row in defects)),
              "total", "hit")


def _anomaly(result):
    from .anomaly import counts, verdict
    rows, threshold = result.get("photos") or [], result.get("threshold")
    _named([row for row in rows if row["label"] == "defect"])
    if threshold is None:
        return  # The rows alone: an older model without a recorded cut-off.
    for row in rows:
        _must(row.get("verdictAtThreshold") in (None, verdict(row.get("score"), threshold)), "verdict and score")
    for key, split in (("calibrationAtThreshold", "val"), ("independent", "test")):
        if result.get(key):
            _told(result[key], counts([dict(row, score=row.get("score")) for row in rows if row.get("split") == split], threshold),
                  "good", "defects", "flaggedGood", "missedDefects")


def check(task, result):
    """Raise ValueError if two parts of the result contradict each other. Each of its fields has its form already."""
    if task == "classification":
        _classification(result)
    if result.get("family") == "patch":
        _patch(task, result)
    elif task != "classification":
        dict(detection=_detection, segmentation=_segmentation, anomaly=_anomaly)[task](result)

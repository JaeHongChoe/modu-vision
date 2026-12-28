"""What the results that were stored after a training know about missed defects (R223).

The evaluation of the training is one of the results that are stored for a model. A person can evaluate the model again
under today's labels, and a comparison of models keeps what each model said about every photo. When a model is chosen for
operation, a miss in any of them is known, whatever the newest one says (``designation.known_misses``).

Each result is read under today's labels and region. A photo that a person has corrected to good since then is no miss,
and one that was corrected to a defect is one if the model called it good. A result of another inspection region says
nothing about the present one. Where a photo, or the record of its answer, is gone, the miss stands as it was recorded.
"""
import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from . import evaluation_orientation, inspection_region, missed_evidence, model_manifests, stored_results
from .errors import ApiV2Error


class LaterResult(BaseModel):
    split: Literal["val", "test"] | None = None
    evaluatedAt: str | None = None
    missed: int
    misclassifiedDefects: int = 0
    """Comparisons keep a defect that was classified as good but not passed apart from a miss."""


class LaterResults(BaseModel):
    """Of each kind the result with the most misses. A kind without a known miss is left out."""
    evaluation: LaterResult | None = None
    comparison: LaterResult | None = None


def misses(project, state, model_id):
    """``LaterResults`` as a dict, or None where no later result of the model holds a miss."""
    entry = stored_results.row(project, model_id, state["jobs"].get(model_id) or {})
    today = _Today(project, missed_evidence.overlay(project, state))
    found = {}
    for kind, results in (("evaluation", _evaluations(project, entry, today)),
                          ("comparison", _comparisons(project, model_id, entry, today))):
        worst = max(results, key=lambda item: (item["missed"], item["misclassifiedDefects"]), default=None)
        if worst and (worst["missed"] or worst["misclassifiedDefects"]):
            found[kind] = worst
    return found or None


class _Today:
    """The answers of the project now, read once when the first result asks for them."""

    def __init__(self, project, state):
        self.task, self.photos, self._state, self._answers = project["task"], state["photos"], state, None
        self.region = _region(state.get(inspection_region.KEY))

    def elsewhere(self, region):
        """Whether a result was made for another region. One that cannot be read is no reason to leave a miss out."""
        return None not in (region, self.region) and region != self.region

    @property
    def answers(self):
        if self._answers is None:
            self._answers = inspection_region.evaluation_answers(self.task, self._state)
        return self._answers

    def count(self, scores, answered, *, comparison=False):
        """(missed, defects classified as good) of one result. ``answered``: its photos with the answers it was
        measured by."""
        rows = scores.get("photos")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            total = scores.get("missed")  # an earlier version kept the totals only
            return (total if type(total) is int and total > 0 else 0), 0
        missed = wrong = 0
        for row in rows:
            recorded = row.get("missed") is True
            called_good = (self.task == "classification" and isinstance(row.get("prediction"), str)
                           and row["prediction"].casefold() in self.answers.good)
            passed = "OK" in (row.get("modelVerdict"), row.get("verdict")) or called_good and not comparison
            before, now = answered.get(row.get("photoId")), self.photos.get(row.get("photoId"))
            known = bool(before and now and before.get("sha256") == now.get("sha256")
                         and (now.get("reviewed") or now.get("label")))
            if known and row["photoId"] in self.answers.defective:
                recorded, called_good = recorded or passed, recorded or passed or called_good
            elif known and model_manifests.truth(before) != model_manifests.truth(now):
                recorded = called_good = False  # corrected to good
            else:
                # The same answer, or none to ask: another normal class does not take a recorded miss away.
                called_good = recorded
            missed += recorded
            wrong += called_good
        return missed, wrong if comparison else 0


def _region(region):
    try:
        return inspection_region.digest_of(region)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _frozen(project, digest):
    """The input record behind a result, or an empty one where it cannot be read."""
    try:
        state = model_manifests.read(project, digest)["state"]
        return state if isinstance(state.get("photos"), dict) else {}
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _evaluations(project, entry, today):
    items = entry.get("evaluations")
    for item in items if isinstance(items, list) else []:
        scores = item.get("metrics") if isinstance(item, dict) else None
        if not isinstance(scores, dict):
            continue
        frozen = _frozen(project, item.get("manifestDigest"))
        if frozen and today.elsewhere(_region(frozen.get(inspection_region.APPLIED))):
            continue
        at = item.get("evaluatedAt")
        yield dict(split="test", missed=today.count(scores, frozen.get("photos", {}))[0], misclassifiedDefects=0,
                   evaluatedAt=datetime.fromtimestamp(at, timezone.utc).isoformat()
                   if type(at) in (int, float) else None)


def _comparisons(project, model_id, entry, today):
    kept = entry.get("comparisonScores")
    if not isinstance(kept, dict) or not kept:
        return
    upright = evaluation_orientation.stands(project, model_id, entry)
    answered = _frozen(project, entry.get("manifestDigest")).get("photos", {})
    for key, result in kept.items():
        # ``training_options.compare`` names the region, and the reading of turned photos, in the key.
        region = re.search(r"-region-([0-9a-f]+)", key)
        if today.elsewhere(region[1] if region else _region(None)):
            continue
        if not upright and not key.endswith("-upright"):
            continue
        models = result.get("models") if isinstance(result, dict) else None
        for scores in models if isinstance(models, list) else []:
            if isinstance(scores, dict) and scores.get("modelId", model_id) == model_id:
                missed, wrong = today.count(scores, answered, comparison=True)
                split = result.get("split")
                yield dict(split=split if split in ("val", "test") else None, evaluatedAt=None,
                           missed=missed, misclassifiedDefects=wrong)

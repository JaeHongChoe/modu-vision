"""What the results that were stored after a training know about missed defects (R223).

The evaluation of the training is one of the results that are stored for a model. A person can evaluate the model again
under today's labels, and a comparison of models keeps what each model said about every photo. When a model is chosen for
operation, a miss in any of them is known, whatever the newest one says (``designation.known_misses``).

Each result is read under today's labels and region. A photo that a person has corrected to good since then is no miss,
and one that was corrected to a defect is one if the model called it good. A result of another inspection region says
nothing about the present one. Where a photo, or the record of its answer, is gone, the miss stands as it was recorded.

Each answer is judged under one role: the good label may be another one than when the model answered. A good photo that the
model called good by the name of its own label is no miss, although that label is a defect class today.

A miss that only today's labels show is in no record of its own. ``found_misses`` names it for one photo, so that one person
alone does not take it back (``label_requests``).
"""
import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from . import evaluation_orientation, inspection_region, missed_evidence, model_manifests, store, stored_results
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
    for kind, stored in (("evaluation", _evaluations(project, entry, today)),
                         ("comparison", _comparisons(project, model_id, entry, today))):
        results = []
        for facts, scores, answered, good in stored:
            missed, wrong = today.count(scores, answered, good=good, comparison=kind == "comparison")
            results.append(dict(facts, missed=missed, misclassifiedDefects=wrong))
        worst = max(results, key=lambda item: (item["missed"], item["misclassifiedDefects"]), default=None)
        if worst and (worst["missed"] or worst["misclassifiedDefects"]):
            found[kind] = worst
    return found or None


def found_misses(project, state, photos):
    """``{photo id: model id}``: the defects among ``photos`` (records as they are before a save) that a stored evaluation or
    comparison of a model called good, by the same reading as ``misses``. Asked only when a defect is about to lose its
    label, so it reads the results of every model; the input record of a result, which holds every photo of the project, only
    where the model may have called one of these photos good, and only once."""
    names = {*store.all_labels(state), *(photo["label"] for photo in photos.values() if photo.get("label"))}
    slim = dict(state, labels=sorted(names, key=str.casefold), photos=photos)
    today, found = _Today(project, slim, only=set(photos)), {}
    if not today.answers.defective:
        return found
    for model_id, job in state["jobs"].items():
        if not (job.get("evaluations") or job.get("comparisonScores")):
            continue
        entry = stored_results.row(project, model_id, job)
        for stored, comparison in ((_evaluations(project, entry, today), False),
                                   (_comparisons(project, model_id, entry, today), True)):
            for _, scores, answered, good in stored:
                for pid, missed, wrong in today.judged(scores, answered, good=good, comparison=comparison):
                    if missed or comparison and wrong:
                        found.setdefault(pid, model_id)
                today.only.difference_update(found)   # one model is enough
    return found


class _Today:
    """The answers of the project now, read once when the first result asks for them."""

    def __init__(self, project, state, only=None):
        self.only = only   # The photos asked about; None: all of them.
        self._asked, self._records, self._now = frozenset(only or ()), {}, {}
        self.task, self.photos, self._state, self._answers = project["task"], state["photos"], state, None
        self.region = _region(state.get(inspection_region.KEY))

    def record(self, project, digest):
        """``_frozen``. Where some photos only are asked about, what is needed of it is kept for the next result."""
        if self.only is None:
            state = _frozen(project, digest)
            return state and dict(state, goodNames=_good_names(state))
        if digest not in self._records:
            state = _frozen(project, digest)
            self._records[digest] = state and {
                inspection_region.APPLIED: state.get(inspection_region.APPLIED), "goodNames": _good_names(state),
                "photos": {pid: state["photos"][pid] for pid in self._asked if pid in state["photos"]}}
        return self._records[digest]

    def elsewhere(self, region):
        """Whether a result was made for another region. One that cannot be read is no reason to leave a miss out."""
        return None not in (region, self.region) and region != self.region

    @property
    def answers(self):
        if self._answers is None:
            self._answers = inspection_region.evaluation_answers(self.task, self._state)
        return self._answers

    def rows(self, scores):
        """The answers of one result, or None where it kept the totals only. Where some photos only are asked about: those of
        their answers that ``judged`` can count, whatever the input record says."""
        rows = scores.get("photos")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            return None
        return rows if self.only is None else [
            row for row in rows if row.get("photoId") in self.only
            and (row.get("missed") is True or "OK" in (row.get("modelVerdict"), row.get("verdict")) or self._called_good(row))]

    def _called_good(self, row):
        return (self.task == "classification" and isinstance(row.get("prediction"), str)
                and self.answers.called_good(row["prediction"]))

    def concerns(self, scores):
        return self.only is None or bool(self.rows(scores))

    def _right_then(self, row, photo, good):
        """The model called this photo good by the name of its own label, which was a good name then (``good``) and is a
        defect class today. A name that can mean another label by now is no such answer."""
        name, label = row.get("prediction"), photo.get("label")
        if (self.task != "classification" or not isinstance(name, str) or not label or photo.get(missed_evidence.FLAG)
                or store.role_key(name) not in good):
            return False
        if name not in self._now:   # asked once for each class, not for each photo
            names, log = store.all_labels(self._state), self._state.get("labelRenames") or ()
            now = missed_evidence.present_name(self._state, name, names)
            self._now[name] = now if (now == name or name not in names) and [name, None] not in map(list, log) else None
        return self._now[name] == label

    def count(self, scores, answered, *, good=frozenset(), comparison=False):
        """(missed, defects classified as good) of one result. ``answered``: its photos with the answers it was
        measured by; ``good``: the good names of that time."""
        if self.rows(scores) is None:
            total = scores.get("missed")  # an earlier version kept the totals only
            return (total if type(total) is int and total > 0 else 0), 0
        judged = list(self.judged(scores, answered, good=good, comparison=comparison))
        return sum(missed for _, missed, _ in judged), sum(wrong for *_, wrong in judged) if comparison else 0

    def judged(self, scores, answered, *, good=frozenset(), comparison=False):
        """(photo, missed, classified as good) for every answer of one result, under today's labels."""
        for row in self.rows(scores) or ():
            recorded = row.get("missed") is True
            called_good = self._called_good(row)
            passed = "OK" in (row.get("modelVerdict"), row.get("verdict")) or called_good and not comparison
            before, now = answered.get(row.get("photoId")), self.photos.get(row.get("photoId"))
            known = bool(before and now and before.get("sha256") == now.get("sha256")
                         and (now.get("reviewed") or now.get("label")))
            if known and row["photoId"] in self.answers.defective and self._right_then(row, now, good):
                recorded = called_good = False
            elif known and row["photoId"] in self.answers.defective:
                recorded, called_good = recorded or passed, recorded or passed or called_good
            elif known and (
                    model_manifests.truth(before, others=self.answers.others) != model_manifests.truth(now, others=self.answers.others)):
                recorded = called_good = False  # corrected to good
            else:
                # The same answer, or none to ask: another normal class does not take a recorded miss away.
                called_good = recorded
            yield row.get("photoId"), recorded, called_good


def _region(region):
    try:
        return inspection_region.digest_of(region)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _good_names(state):
    try:
        return frozenset(store.role_key(name) for name in store.normal_names(state) or ())
    except missed_evidence.ODD:
        return frozenset()


def _frozen(project, digest):
    """The input record behind a result, or an empty one where it cannot be read."""
    try:
        state = model_manifests.read(project, digest)["state"]
        return state if isinstance(state.get("photos"), dict) else {}
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _evaluations(project, entry, today):
    """(what the result says of itself, its scores, the photos with the answers it was measured by, the good names of that
    time) of each evaluation."""
    items = entry.get("evaluations")
    for item in items if isinstance(items, list) else []:
        scores = item.get("metrics") if isinstance(item, dict) else None
        if not isinstance(scores, dict) or not today.concerns(scores):
            continue
        frozen = today.record(project, item.get("manifestDigest"))
        if frozen and today.elsewhere(_region(frozen.get(inspection_region.APPLIED))):
            continue
        at = item.get("evaluatedAt")
        yield (dict(split="test", evaluatedAt=datetime.fromtimestamp(at, timezone.utc).isoformat()
                    if type(at) in (int, float) else None), scores, frozen.get("photos", {}), frozen.get("goodNames", frozenset()))


def _comparisons(project, model_id, entry, today):
    kept = entry.get("comparisonScores")
    if not isinstance(kept, dict) or not kept:
        return
    upright, answered = evaluation_orientation.stands(project, model_id, entry), None
    for key, result in kept.items():
        # ``training_options.compare`` names the region, and the reading of turned photos, in the key.
        region = re.search(r"-region-([0-9a-f]+)", key)
        if today.elsewhere(region[1] if region else _region(None)):
            continue
        if not upright and not key.endswith("-upright"):
            continue
        models = result.get("models") if isinstance(result, dict) else None
        for scores in models if isinstance(models, list) else []:
            if isinstance(scores, dict) and scores.get("modelId", model_id) == model_id and today.concerns(scores):
                if answered is None:
                    answered = today.record(project, entry.get("manifestDigest"))
                split = result.get("split")
                yield (dict(split=split if split in ("val", "test") else None, evaluatedAt=None), scores,
                       answered.get("photos", {}), answered.get("goodNames", frozenset()))

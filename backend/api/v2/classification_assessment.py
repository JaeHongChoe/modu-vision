"""Replay immutable classification scores at the effective pass criterion.

The confusion matrix measures class errors. A defect with a good top class is a
miss only if the criterion also lets it pass, before any operational hold. Keep
the original class errors alongside this figure for the stricter approval rule.
This module reads scores only. It never evaluates or selects a candidate.
"""
from dataclasses import dataclass
from pathlib import Path

from . import verdict


def other_photos(project, entry, seen):
    """How many of the tested photos ``seen`` are not those set apart at the training of this model. None: they are the same,
    or the model has no record of its training."""
    from . import model_manifests
    from .errors import ApiV2Error

    if not (digest := entry.get("manifestDigest")):
        return None
    try:
        expected = model_manifests.test_photo_ids(project, digest)
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError):
        return len(seen)
    return None if seen == expected else len(seen - expected) or len(seen)


def replay(entry, classes, *, project=None):
    """``(scores, problem)`` for the recorded held-out evaluation.

    ``problem`` is None when there is nothing to replay (no held-out record) or the replay
    succeeded. Otherwise the held-out record exists but cannot be recomputed row by row, and
    ``problem`` names why and how many of its rows could not be matched. Such a record is never
    read as fewer misses than the stored evaluation: callers fall back to the stored figures.
    """
    evaluation = entry.get("evaluation") or {}
    if evaluation.get("split") != "test":
        return None, None
    rows = evaluation.get("predictionRows")
    matrix = evaluation.get("confusion") or {}
    labels = matrix.get("labels")
    listed = rows if isinstance(rows, list) else []
    recorded = evaluation.get("total", len(listed))
    count = max(recorded, len(listed)) if type(recorded) is int else len(listed)

    def unusable(reason, unmatched=None):
        return None, dict(reason=reason, rows=count, unmatched=count if unmatched is None else unmatched)

    if not listed or not isinstance(labels, list) or not all(isinstance(name, str) for name in labels) \
            or len(set(labels)) != len(labels) or set(labels) != set(classes):
        return unusable("incomplete_record")
    index = {name: i for i, name in enumerate(labels)}
    cells = [[0 for _ in labels] for _ in labels]
    seen = set()
    scores = []
    failures = dict(photo=0, confidence=0, duplicate=0, label=0)
    for row in listed:
        if not isinstance(row, dict):
            failures["label"] += 1
            continue
        truth, pred, score = row.get("truth"), row.get("prediction"), row.get("confidence")
        pid = row.get("photoId")
        if not isinstance(truth, str) or not isinstance(pred, str) or truth not in index or pred not in index:
            failures["label"] += 1
        elif type(score) not in (int, float) or not 0 <= score <= 1:
            failures["confidence"] += 1
        elif not isinstance(pid, str) or not pid:
            failures["photo"] += 1
        elif pid in seen:
            failures["duplicate"] += 1
        else:
            seen.add(pid)
            cells[index[truth]][index[pred]] += 1
            scores.append((truth, pred, score))
    unmatched = sum(failures.values())
    if unmatched:
        reason = {"photo": "missing_photo", "confidence": "missing_confidence",
                  "duplicate": "duplicate_photo", "label": "incomplete_record"}[max(failures, key=failures.get)]
        return unusable(reason, unmatched)
    if evaluation.get("usedForSelection"):
        return unusable("used_for_selection")
    if recorded != len(listed) or (entry.get("splitCounts") or {}).get("test", len(listed)) != len(listed):
        return unusable("incomplete_record")
    if cells != matrix.get("cells"):
        return unusable("confusion_mismatch")
    frozen = entry.get("frozenResults") or {}
    if frozen and (frozen.get("split") != "test" or frozen.get("confusion") != matrix
                   or frozen.get("total", len(listed)) != len(listed) or frozen.get("usedForSelection")):
        return unusable("fixed_results_mismatch")
    if project and (others := other_photos(project, entry, seen)) is not None:
        return unusable("manifest_mismatch", others)
    return scores, None


@dataclass
class Assessment:
    policy: dict
    normal: set
    validation: list
    test: list | None
    held_out_problem: dict | None = None
    classes: list | None = None
    published_split: str | None = None
    forecast: dict | None = None
    """A model without a pass line at the ordinary threshold in force now, apart from ``policy``: it follows a control that a
    person may change after the training."""

    def unavailable(self, entry):
        """Why this model's recorded held-out result could not be replayed, or None.

        None also when there is no held-out record. Callers then keep the stored figures."""
        if self.test is not None:
            return None
        if self.held_out_problem:
            return self.held_out_problem
        labels = self.classes or ((entry.get("evaluation") or {}).get("confusion") or {}).get("labels") or []
        return replay(entry, labels)[1]

    def scores(self, split):
        return self.validation if split == "val" else self.test if split == "test" else None

    def facts(self, split):
        rows = self.scores(split)
        if not rows:
            return None
        counts = self.policy["counts" if split == "val" else "testCounts"]
        if not counts["defects"]:
            return None
        errors = sum(t not in self.normal and p in self.normal for t, p, _ in rows)
        # The published summary counted a good top class on a defect, even when a
        # later cutoff would send it to review. A replay is not a new measurement.
        missed = max(errors, counts["missed"]) if self.published_split == split else counts["missed"]
        # The validation misses at the criterion in use also close the pass.
        chosen = self.policy["counts"]["missed"] if split == "test" else 0
        return dict(split=split, **(dict(selectionMissed=chosen) if chosen else {}),
                    total=counts["total"], defects=counts["defects"], missed=missed,
                    overcalls=counts["rejected"] if counts["good"] else None, missedLocations=None,
                    misclassifiedDefects=errors)


def read(project, state, model_id, entry, *, recorded_roles=None):
    """A shared read model for results, the model list, designation and reports."""
    from backend.engine.getitune_runtime import classifier
    from . import routes, stored_results

    if project["task"] != "classification" or entry.get("inputFormatBlocked") or entry.get("deletedAt"):
        return None
    model = classifier(model_id, Path(project["models_dir"]))
    if model is None:
        return None
    if recorded_roles is not None:
        from . import store
        # The recorded role belongs to the labels and history from the same snapshot.
        state = store.copied(state, normal_label=recorded_roles.get("normal_label"),
                             explicit_roles=store.explicit_roles(recorded_roles),
                             normalLabelRequired=bool(recorded_roles.get("normalLabelRequired")),
                             normal_aliases=recorded_roles.get("normal_aliases", []),
                             labelRenames=recorded_roles.get("labelRenames", []),
                             namesOfOthers=recorded_roles.get("namesOfOthers", []),
                             labels=store.all_labels(recorded_roles), photos={})
    normal = verdict.project_normal_classes(model.metadata["classes"], state)
    if not normal:
        return None
    stored_results.require(project, model_id, "validation_scores.json")
    entry = stored_results.row(project, model_id, entry)
    rows = model.validation_scores()
    if rows is None:
        return None
    policy = routes._validation_policy(model, state, scores=rows)
    if not policy:
        return None
    cutoff, reject = policy["effectiveThreshold"], policy["effectiveDefectThreshold"]
    held_out, problem = replay(entry, model.metadata["classes"], project=project)
    policy["testCounts"] = (None if not held_out else
                            verdict.called_good_counts(held_out, normal, policy["ordinaryThreshold"], reject)
                            if policy.get("noPassLine") else verdict.validation_counts(held_out, normal, cutoff, reject))
    forecast = None
    if policy.get("noPassLine"):
        # What was measured is counted at the program's own ordinary threshold and never moves. The counts at the
        # project's threshold tell what would happen now.
        forecast = {"ordinaryThreshold": policy["ordinaryThreshold"], **{key: policy[key] for key in ("counts", "testCounts")}}
        policy = {key: value for key, value in policy.items() if key != "ordinaryThreshold"}
        for key, scores in (("counts", rows), ("testCounts", held_out)):
            if policy[key] is not None:
                policy[key] = verdict.called_good_counts(scores, normal, verdict.DEFAULT_REVIEW_THRESHOLD, reject)
    from . import evaluation_orientation, model_binding
    if model_binding.other_files(project, model_id, entry) or (
            policy.get("reason") not in verdict.NO_VALID_CUTOFF and not evaluation_orientation.stands(project, model_id, entry)):
        # The recorded figures stay visible. They may not support an automatic pass.
        policy = dict(policy, **routes.MISSING_EVALUATION)
    evaluation = entry.get("evaluation") or {}
    prior = (entry.get(model_binding.NOTED) or {}).get("origin") == "upgrade" and model_binding.EVALUATED not in evaluation
    return Assessment(policy, normal, rows, held_out, problem, list(model.metadata["classes"]),
                      evaluation.get("split") if prior else None, forecast)

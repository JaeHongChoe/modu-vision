"""Evaluate cached frozen features without exporting identifiers or predictions."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import warnings

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from threadpoolctl import threadpool_limits
import torch


def read_tsv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def folds(y, groups, seed):
    classes = np.arange(y.max() + 1)
    # Stratification is approximate under the group constraint. Require every fold
    # to cover every class; use the first valid split among fixed candidate seeds.
    for offset in range(100):
        splits = list(StratifiedGroupKFold(5, shuffle=True, random_state=seed + offset)
                      .split(y, y, groups))
        if all(np.array_equal(np.unique(y[test]), classes) for _, test in splits):
            for train, test in splits:
                if set(groups[train]) & set(groups[test]):
                    raise RuntimeError("Group leakage")
            return splits, seed + offset
    raise ValueError("Could not construct five group-disjoint folds covering every class")


def predictions_linear(x, train, test, labels):
    classifier = LogisticRegression(C=1.0, class_weight="balanced", max_iter=750, tol=1e-4)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        classifier.fit(x[train], labels)
    return classifier.predict(x[test]), any(w.category is ConvergenceWarning for w in caught)


def predictions_knn(x, train, test, labels, classes, k):
    reference = x[train].T.contiguous()
    class_tensor = torch.as_tensor(labels, device=x.device)
    predictions = []
    for block in np.array_split(test, max(1, (len(test) + 511) // 512)):
        top = (x[block] @ reference).topk(min(k, len(train)), dim=1).indices
        neighbors = class_tensor[top]
        votes = torch.zeros((len(block), classes), device=x.device, dtype=torch.int32)
        votes.scatter_add_(1, neighbors, torch.ones_like(neighbors, dtype=torch.int32))
        predictions.append(votes.argmax(dim=1).cpu().numpy())
    return np.concatenate(predictions)


def recall(y, prediction, classes):
    support = np.bincount(y, minlength=classes)
    correct = np.bincount(y[prediction == y], minlength=classes)
    return correct / support


def summary(results):
    array = np.asarray(results)
    macro = array.mean(axis=1)
    return {"macro_recall": float(macro.mean()), "balanced_accuracy": float(macro.mean()),
            "fold_sd": float(macro.std(ddof=1)), "fold_min": float(macro.min()),
            "fold_max": float(macro.max()), "fold_macro_recall": macro.tolist(),
            "per_class_recall": array.mean(axis=0).tolist(),
            "per_class_fold_sd": array.std(axis=0, ddof=1).tolist()}


def part_control(y, parts, splits, classes):
    results, coverage = [], []
    for train, test in splits:
        count = np.zeros((int(parts.max() + 1), classes), dtype=int)
        np.add.at(count, (parts[train], y[train]), 1)
        known = count[parts[test]].any(axis=1)
        predicted = count[parts[test]].argmax(axis=1)
        predicted[~known] = np.bincount(y[train]).argmax()
        results.append(recall(y[test], predicted, classes))
        coverage.append(float(known.mean()))
    return {**summary(results), "seen_part_fraction": float(np.mean(coverage))}


def evaluate(x, y, partitions, args, common):
    classes = y.max() + 1
    # Both probes use identical per-photo L2 normalization. No normalization
    # parameters are estimated from withheld labels or images.
    x = np.ascontiguousarray(x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12))
    tensor = torch.from_numpy(x).to(args.knn_device)
    result = {}
    for protocol, splits in partitions.items():
        full = {"linear": [], "knn": [], "shuffled_linear": []}
        minimum_training_support = min(
            np.bincount(y[train], minlength=classes).min() for train, _ in splits)
        curves = {budget: {"linear": [], "knn": []} for budget in args.budgets
                  if budget <= minimum_training_support}
        common_curves = {budget: {"linear": [], "knn": []} for budget in args.budgets}
        nonconverged = 0
        for fold, (train, test) in enumerate(splits):
            labels = y[train]
            expected = y[test]
            prediction, warning = predictions_linear(x, train, test, labels)
            nonconverged += warning
            full["linear"].append(recall(expected, prediction, classes))
            prediction = predictions_knn(tensor, train, test, labels, classes, args.k)
            full["knn"].append(recall(expected, prediction, classes))
            if protocol != "part":
                continue
            rng = np.random.default_rng([args.seed, fold, 1])
            prediction, warning = predictions_linear(x, train, test, rng.permutation(labels))
            nonconverged += warning
            full["shuffled_linear"].append(recall(expected, prediction, classes))
            pools = [train[labels == label] for label in range(classes)]
            for resample in range(args.resamples):
                rng = np.random.default_rng([args.seed, fold, resample, 2])
                orders = [rng.permutation(pool) for pool in pools]
                for budget, measures in curves.items():
                    selected = np.concatenate([pool[:budget] for pool in orders])
                    if len(measures["linear"]) <= fold:
                        measures["linear"].append([])
                        measures["knn"].append([])
                    prediction, warning = predictions_linear(x, selected, test, y[selected])
                    nonconverged += warning
                    measures["linear"][fold].append(recall(expected, prediction, classes))
                    prediction = predictions_knn(tensor, selected, test, y[selected], classes, args.k)
                    measures["knn"][fold].append(recall(expected, prediction, classes))
                if len(common) < 2 or len(common) == classes:
                    continue
                common_test = test[np.isin(expected, common)]
                common_expected = np.searchsorted(common, y[common_test])
                for budget, measures in common_curves.items():
                    selected = np.concatenate([orders[label][:budget] for label in common])
                    relabeled = np.searchsorted(common, y[selected])
                    if len(measures["linear"]) <= fold:
                        measures["linear"].append([])
                        measures["knn"].append([])
                    prediction, warning = predictions_linear(x, selected, common_test, relabeled)
                    nonconverged += warning
                    measures["linear"][fold].append(recall(common_expected, prediction, len(common)))
                    prediction = predictions_knn(tensor, selected, common_test, relabeled,
                                                 len(common), args.k)
                    measures["knn"][fold].append(recall(common_expected, prediction, len(common)))
        result[protocol] = {name: summary(values) for name, values in full.items() if values}
        if protocol == "part":
            result[protocol]["curves"] = summarize_curves(curves, args.budgets)
            if 2 <= len(common) < classes:
                result[protocol]["common_class_curves"] = summarize_curves(common_curves, args.budgets)
        result[protocol]["linear_nonconvergence"] = nonconverged
    return result


def summarize_curves(curves, budgets):
    result = {budget: None for budget in budgets}
    for budget, methods in curves.items():
        result[budget] = {}
        for method, values in methods.items():
            samples = np.asarray(values)
            result[budget][method] = {
                **summary(samples.mean(axis=1)),
                "resample_macro_sd": float(samples.mean(axis=2).std(axis=1, ddof=1).mean()),
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "groups", "cache", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--label-column", default="phenomenon")
    parser.add_argument("--path-column", default="path")
    parser.add_argument("--part-column", default="part_group")
    parser.add_argument("--serial-column", default="serial_group")
    parser.add_argument("--unknown", nargs="+", default=["", "unknown"])
    parser.add_argument("--select", nargs="+", help="Cache model-mode names to evaluate")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--knn-device", default="cpu")
    parser.add_argument("--budgets", type=int, nargs="+", default=[10, 30, 100, 300, 1000])
    parser.add_argument("--resamples", type=int, default=5)
    parser.add_argument("--k", type=int, default=15)
    parser.add_argument("--public-labels", type=Path,
                        help="JSON mapping from manifest labels to approved public display labels")
    args = parser.parse_args()
    if args.resamples < 2 or args.k < 1 or min(args.budgets) < 1:
        parser.error("Use at least two resamples and positive neighbor count and budgets")
    if torch.device(args.knn_device).type == "cuda" and torch.cuda.device_count() != 1:
        parser.error("Expose exactly one GPU with CUDA_VISIBLE_DEVICES")
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    manifest, keys = read_tsv(args.manifest), read_tsv(args.groups)
    path, part, serial, label = args.path_column, args.part_column, args.serial_column, args.label_column
    groups = {row[path]: row for row in keys}
    photo_paths = {row[path] for row in manifest}
    if len(photo_paths) != len(manifest) or len(groups) != len(keys) or groups.keys() != photo_paths:
        raise ValueError("Group join requires exactly one group row per manifest photo")
    if any(not row[part].strip() or not row[serial].strip() for row in keys):
        raise ValueError("All photos require verified part and serial group keys")
    keep = np.array([row[label] not in args.unknown for row in manifest])
    seen_labeled = int(keep.sum())
    digest = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    bases = sorted(args.cache.glob("*.npz"))
    if args.select:
        if set(args.select) - {base.stem for base in bases}:
            raise ValueError("Missing selected feature cache")
        bases = [base for base in bases if base.stem in args.select]
    if not bases:
        raise ValueError("No feature caches")
    metadata = {}
    for base in bases:
        meta = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
        if meta["settings"]["manifest_sha256"] != digest:
            raise ValueError("Cache and manifest row identities differ")
        metadata[base.stem] = meta
        with np.load(base) as archive:
            for feature in archive.files:
                keep &= np.isfinite(archive[feature]).all(axis=1)
    rows = [row for row, use in zip(manifest, keep) if use]
    labels, y = np.unique([row[label] for row in rows], return_inverse=True)
    if len(labels) < 2:
        raise ValueError("At least two known labels must survive validation")
    display = json.loads(args.public_labels.read_text(encoding="utf-8")) if args.public_labels else {}
    if args.public_labels and (any(label not in display for label in labels)
                              or len({display[label] for label in labels}) != len(labels)):
        raise ValueError("Every known label must have a distinct approved display label")
    _, parts = np.unique([groups[row[path]][part] for row in rows], return_inverse=True)
    _, serials = np.unique([groups[row[path]][serial] for row in rows], return_inverse=True)
    classes = len(labels)
    partitions, split_info, controls = {}, {}, {}
    for protocol, keys in (("part", parts), ("serial", serials)):
        partitions[protocol], seed = folds(y, keys, args.seed)
        split_info[protocol] = {"seed": seed, "groups": int(len(np.unique(keys))),
                                "train_support": [np.bincount(y[tr], minlength=classes).tolist()
                                                  for tr, _ in partitions[protocol]],
                                "test_support": [np.bincount(y[te], minlength=classes).tolist()
                                                 for _, te in partitions[protocol]]}
        controls[protocol] = part_control(y, parts, partitions[protocol], classes)
    common = np.flatnonzero(np.min(split_info["part"]["train_support"], axis=0) >= max(args.budgets))
    results = {
        "settings": {"budgets": args.budgets, "resamples": args.resamples, "knn_k": args.k,
                     "threads": args.threads, "seed": args.seed, "knn_device": args.knn_device},
        "labels": [display.get(name, f"C{i + 1}") for i, name in enumerate(labels)],
        "manifest_rows": len(manifest), "unknown_rows": len(manifest) - seen_labeled,
        "decode_excluded": seen_labeled - len(rows), "analyzed_rows": len(rows),
        "cohort_sha256": hashlib.sha256(np.packbits(keep).tobytes()).hexdigest(),
        "groups_sha256": hashlib.sha256(args.groups.read_bytes()).hexdigest(),
        "partitions": split_info, "part_only": controls, "features": {}, "extraction": metadata,
        "common_curve_labels": common.tolist(),
    }
    with threadpool_limits(limits=args.threads):
        for base in bases:
            with np.load(base) as archive:
                for name in sorted(archive.files):
                    print(f"{base.stem}/{name}", flush=True)
                    results["features"][f"{base.stem}/{name}"] = evaluate(
                        archive[name][keep], y, partitions, args, common)
        temporary = args.output.with_suffix(".partial")
        temporary.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(args.output)


if __name__ == "__main__":
    main()

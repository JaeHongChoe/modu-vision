"""Merge verified index snapshots and compare exact image hashes across batches."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
from pathlib import Path

from collect import write_json
from index_corpus import FIELDS

TIERS = ("inspection", "adjacent", "synthetic")


def read_indexes(root, inputs):
    covered = set()
    for prefix, index in inputs:
        with (root / index).open(newline="", encoding="utf-8") as stream:
            datasets = set()
            for row in csv.DictReader(stream):
                dataset = row["dataset_id"]
                if dataset in covered:
                    continue
                datasets.add(dataset)
                for field in ("relative_path", "canonical_path", "duplicate_match_path"):
                    if row[field] and prefix:
                        row[field] = (Path(prefix) / row[field]).as_posix()
                row["tier"] = row.get("tier") or (
                    "synthetic" if row["domain"].startswith("synthetic") else "inspection"
                )
                row["sampling_cap_required"] = int(dataset == "caxton-3d-print")
                yield row
            covered.update(datasets)


def merge(root, output, inputs):
    fields = ("licence_class", "domain", "tier", "label_type", "dataset_id")
    groups = {field: defaultdict(Counter) for field in fields}
    for tier in TIERS:
        groups["tier"][tier]["images"] = 0
    domains_by_tier = {tier: defaultdict(Counter) for tier in TIERS}
    totals = Counter()
    digest_paths = {}
    rows = sorted(read_indexes(root, inputs), key=lambda row: (
        row["licence_class"], row["duplicate_kind"] == "exact", row["relative_path"],
    ))
    output.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        paths = {tier: output / tier / "corpus.csv" for tier in TIERS}
        paths["all"] = output / "corpus.csv"
        writers = {}
        for key, path in paths.items():
            path.parent.mkdir(exist_ok=True)
            handle = stack.enter_context(path.with_suffix(".tmp").open("w", newline="", encoding="utf-8"))
            writers[key] = csv.DictWriter(handle, FIELDS)
            writers[key].writeheader()
        for row in rows:
            path = row["relative_path"]
            first = digest_paths.setdefault(row["sha256"], path)
            if first != path:
                row.update(canonical_path=first, duplicate_kind="exact",
                           duplicate_match_path=first, hamming_distance=0)
            elif row["duplicate_kind"] == "exact":
                row.update(canonical_path=path, duplicate_kind="",
                           duplicate_match_path="", hamming_distance="")
            boxes = row["has_box"] == "1"
            masks = row["has_mask"] == "1"
            counts = dict(images=1, unique_images=int(first == path), exact_duplicates=int(first != path),
                          images_with_boxes=int(boxes), images_with_masks=int(masks),
                          images_with_boxes_or_masks=int(boxes or masks))
            totals.update(counts)
            for field, target in groups.items():
                target[row[field] or "unlabelled"].update(counts)
            domains_by_tier[row["tier"]][row["domain"] or "unlabelled"].update(counts)
            writers["all"].writerow(row)
            writers[row["tier"]].writerow(row)
    for path in paths.values():
        path.with_suffix(".tmp").replace(path)
    largest_domains = sorted(groups["domain"].items(), key=lambda pair: -pair[1]["images"])[:3]
    largest_datasets = sorted(groups["dataset_id"].items(), key=lambda pair: -pair[1]["images"])[:10]
    write_json(output / "summary.json", {
        "total": dict(totals),
        **{f"by_{field}": dict(counts) for field, counts in groups.items()},
        "domains_by_tier": domains_by_tier,
        "largest_datasets": dict(largest_datasets),
        "largest_three_domains": dict(largest_domains),
        "largest_three_domain_share": (
            sum(counts["images"] for _, counts in largest_domains) / max(1, totals["images"])
        ),
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--input", required=True, action="append", nargs=2,
                        metavar=("IMAGE_PATH_PREFIX", "INDEX_RELATIVE_PATH"))
    options = parser.parse_args()
    merge(options.root, options.output, options.input)


if __name__ == "__main__":
    main()

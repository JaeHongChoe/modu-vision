"""Profile manifest bags without emitting identifiers, paths or raw labels."""

import argparse
from collections import Counter
import json
from pathlib import Path

from manifest import bags

FIELDS = ("part", "serial", "phenomenon", "type", "material", "area", "action", "match_quality")


def value(row, field):
    result = row.get(field)
    if result is None or result == "":
        return None
    if not isinstance(result, (str, int)):
        raise ValueError("Expected a scalar configured field")
    return str(result).strip() or None


def profile(path, schema):
    counts = Counter()
    sizes = Counter()
    years = Counter()
    splits = Counter()
    coverage = Counter()
    frequencies = {field: Counter() for field in FIELDS}
    group_pairs = set()
    for split, row in bags(path, schema["splits"]):
        photo_count = len(row[schema["images"]])
        counts["bags"] += 1
        counts["photos"] += photo_count
        counts["matched"] += bool(row.get(schema["matched"]))
        sizes[photo_count] += 1
        splits[split] += 1
        date = value(row, schema["date"]) or ""
        years[date[:4] if date[:4].isascii() and date[:4].isdigit() else "unknown"] += 1
        coverage.update(key for key, item in row.items() if item is not None)
        for field, frequency in frequencies.items():
            label = value(row, schema.get(field))
            if label is not None:
                frequency[label] += 1
        part = value(row, schema.get("part"))
        serial = value(row, schema.get("serial"))
        if part and serial:
            counts["group_key_available"] += 1
            group_pairs.add((part, serial))
    counts["distinct_groups"] = len(group_pairs)
    return {
        "counts": dict(counts),
        "splits": dict(splits),
        "photos_per_bag": dict(sorted(sizes.items())),
        "years": dict(sorted(years.items())),
        "configured_field_present": {
            field: coverage[schema[field]] for field in (*FIELDS, "photo_bytes", "record_date")
            if field in schema
        },
        "distribution": {
            field: {
                "labeled_bags": sum(frequency.values()),
                "distinct": len(frequency),
                "top_bag_counts": [count for _, count in frequency.most_common(20)],
                "concentration": {
                    limit: sum(count for _, count in frequency.most_common(limit))
                    for limit in (1, 10, 100, 1000)
                },
                "rank_groups": dict(Counter(frequency.values())),
            }
            for field, frequency in frequencies.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--schema", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = profile(args.manifest, json.loads(args.schema.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

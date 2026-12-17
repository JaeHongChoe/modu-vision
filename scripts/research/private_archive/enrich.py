"""Join an inspection manifest to private-d records and aggregate linkage quality."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
import json
import os
from pathlib import Path
import re

from manifest import bags
from profile_manifest import value

FIELDS = ("part", "serial", "phenomenon", "type", "material", "area", "action")
PATH_DATE = re.compile(r"[0-9]{8}")


def parse_day(raw):
    try:
        return date.fromisoformat(raw[:10]) if raw else None
    except ValueError:
        return None


def capture_day(images, fallback):
    days = set()
    for path in images:
        for component in path.split("/")[:-1]:
            if PATH_DATE.fullmatch(component):
                try:
                    parsed = date(int(component[:4]), int(component[4:6]), int(component[6:]))
                except ValueError:
                    continue
                if 1990 <= parsed.year <= 2100:
                    days.add(parsed)
    if len(days) == 1:
        return days.pop(), "path"
    if len(days) > 1:
        return None, "ambiguous_path"
    day = parse_day(fallback)
    return day, "manifest" if day else "missing"


def normalized(raw):
    return (raw or "").strip() or None


def load_records(path, schema):
    records = defaultdict(list)
    distribution = {key: Counter() for key in FIELDS}
    years = {key: Counter() for key in ("occurrence", "registration")}
    counts = Counter()
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        required = {"barcode", "part", "serial", "occurrence", "registration"}
        if not required <= schema.keys() or not set(schema.values()) <= set(reader.fieldnames or []):
            raise ValueError("The configured record fields must exist in the CSV header")
        for row in reader:
            fields = {key: normalized(row.get(column)) for key, column in schema.items()}
            dates = tuple(parse_day(fields[key]) for key in years)
            counts["records"] += 1
            counts["missing_part"] += fields["part"] is None
            counts["missing_serial"] += fields["serial"] is None
            counts["missing_barcode"] += fields["barcode"] is None
            for key in FIELDS:
                distribution[key][fields.get(key)] += 1
            for key, day in zip(years, dates, strict=True):
                years[key][str(day.year) if day else "unknown"] += 1
            if fields["barcode"] is not None:
                records[fields["barcode"]].append((dates, tuple(fields.get(key) for key in FIELDS)))
    return records, counts, distribution, years


def select_record(captured, records):
    if not records:
        return "no_barcode_match", None, None
    if captured is None:
        return "no_capture_date", None, None
    dated = [(min(abs((day - captured).days) for day in dates if day), fields, dates)
             for dates, fields in records if any(dates)]
    if not dated:
        return "no_record_date", None, None
    delta = min(row[0] for row in dated)
    closest = [row for row in dated if row[0] == delta]
    if delta == 0:
        # Multiple records can differ in action/status while agreeing on photo supervision.
        signatures = {(fields[0], fields[1], fields[2], fields[4]) for _, fields, _ in closest}
        if len(signatures) != 1:
            return "ambiguous_exact", None, None
        match = ("both" if any(dates == (captured, captured) for _, _, dates in closest)
                 else "occurrence" if any(dates[0] == captured for _, _, dates in closest)
                 else "registration")
        return "exact", closest[0][1], match
    return ("within_3_days" if delta <= 3 else "over_3_days"), None, None


def run(args, schema):
    records, record_counts, distributions, years = load_records(args.records, schema["records"])
    source = schema["manifest"]
    counts = Counter()
    year_quality = defaultdict(Counter)
    exact_frequencies = {key: Counter() for key in FIELDS}
    os.umask(0o077)
    with args.output.open("x", encoding="utf-8") as output:
        output.write('{"bags":[\n')
        for index, (_, row) in enumerate(bags(args.manifest, source["splits"])):
            barcode = value(row, source["barcode"])
            images = row[source["images"]]
            captured, origin = capture_day(images, value(row, source["date"]))
            entries = records.get(barcode, [])
            quality, fields, match_source = select_record(captured, entries)
            known = dict(zip(FIELDS, fields, strict=True)) if fields else {}
            pairs = {(f[0], f[1]) for _, f in entries}
            parts = {part for part, _ in pairs if part}
            observed_part = value(row, source.get("part"))
            if observed_part:
                parts.add(observed_part)
            serials = {"serial:" + serial for _, serial in pairs if serial}
            if barcode and (not pairs or any(not serial for _, serial in pairs)):
                serials.add("barcode:" + barcode)
            part = known.get("part") or (next(iter(parts)) if len(parts) == 1 else None)
            serial = known.get("serial")
            identity = ("serial:" + serial if serial else "barcode:" + barcode if barcode else None)
            if quality != "exact":
                identity = next(iter(serials)) if len(serials) == 1 else None
            counts["bags"] += 1
            counts["barcode_joined"] += bool(entries)
            counts["reused_barcode_candidates"] += len(entries) > 1
            counts["group_key_available"] += bool(part and identity)
            counts["group_barcode_fallback"] += bool(part and identity and identity.startswith("barcode:"))
            counts["exact_group_key_available"] += quality == "exact" and bool(part and identity)
            counts["exact_barcode_fallback"] += quality == "exact" and bool(part and identity) and not serial
            counts["capture_" + origin] += 1
            counts[quality] += 1
            year_quality[str(captured.year) if captured else "unknown"][quality] += 1
            if match_source:
                counts["exact_" + match_source] += 1
                for key in FIELDS:
                    exact_frequencies[key][known[key]] += 1
            enriched = known | {
                "images": images,
                "captured": captured.isoformat() if captured else None,
                "recorded": captured.isoformat() if quality == "exact" else None,
                "matched": quality == "exact",
                "match_quality": quality,
                "part": part,
                "serial": identity,
                "part_aliases": sorted(parts),
                "serial_aliases": sorted(serials),
                "phenomenon": (known.get("phenomenon") if quality == "exact"
                               else value(row, source.get("phenomenon"))),
            }
            if index:
                output.write(",\n")
            output.write(json.dumps(enriched, ensure_ascii=False, separators=(",", ":")))
        output.write("\n]}\n")
    report = {
        "record_counts": dict(record_counts) | {
            "distinct_barcodes": len(records),
            "reused_barcodes": sum(len(entries) > 1 for entries in records.values()),
        },
        "record_years": years,
        "bag_counts": dict(counts),
        "quality_by_year": year_quality,
        "distributions": {
            name: {key: {
                "distinct": len(counter) - (None in counter),
                "missing": counter[None],
                "rank_counts": [count for label, count in counter.most_common() if label is not None]
                if key not in ("part", "serial") else [count for label, count in counter.most_common(20)
                                                       if label is not None],
            } for key, counter in fields.items()}
            for name, fields in (("records", distributions), ("exact_bags", exact_frequencies))
        },
    }
    with args.report.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("manifest", "records", "schema", "output", "report"):
        parser.add_argument(f"--{flag}", type=Path, required=True)
    args = parser.parse_args()
    run(args, json.loads(args.schema.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()

"""Build private-d photo lists without opening any image files."""

import argparse
from collections import Counter
from datetime import date
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
from tempfile import TemporaryDirectory

from manifest import bags
from profile_manifest import value


LABEL = re.compile(r"[a-z][a-z0-9_]*")
OUTPUT_FIELDS = ("path", "year", "phenomenon", "material")


def iso_date(raw):
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


def archive_path(raw):
    if not isinstance(raw, str) or not raw or "\\" in raw:
        raise ValueError("Invalid archive-relative path")
    path = PurePosixPath(raw)
    if (path.is_absolute() or path.as_posix() != raw or path == PurePosixPath(".")
            or ".." in path.parts or any(ord(char) < 32 for char in raw)):
        raise ValueError("Invalid archive-relative path")
    return raw


def target(row, schema, mappings, field):
    raw = value(row, schema.get(field))
    return mappings.get(field, {}).get(raw, "")


def stage(db, args, schema, mappings):
    db.execute("""CREATE TABLE candidates (
        path TEXT NOT NULL, bag INTEGER NOT NULL, part TEXT, serial TEXT,
        year INTEGER NOT NULL, date TEXT, exact INTEGER NOT NULL,
        phenomenon TEXT NOT NULL, material TEXT NOT NULL,
        stratum_phenomenon TEXT NOT NULL, stratum_material TEXT NOT NULL,
        bytes INTEGER, priority BLOB NOT NULL
    )""")
    seed = str(args.seed).encode() + b"\0"
    aliases = {}

    def rows():
        for bag, (_, row) in enumerate(bags(args.manifest, schema["splits"])):
            captured = iso_date(value(row, schema["date"]))
            recorded = iso_date(value(row, schema.get("record_date")))
            matched = row.get(schema["matched"]) is True
            exact = bool(matched and captured and captured == recorded)
            part = value(row, schema.get("part"))
            serial = value(row, schema.get("serial"))
            phenomenon = target(row, schema, mappings, "phenomenon")
            material = target(row, schema, mappings, "material")
            if args.cutoff and (not captured or (
                not args.allow_unidentified_ssl and (not part or not serial)
            )):
                continue
            extra_parts = set(row.get(schema.get("part_aliases"), [])) - {part}
            extra_serials = set(row.get(schema.get("serial_aliases"), [])) - {serial}
            if extra_parts or extra_serials:
                aliases[bag] = extra_parts, extra_serials
            images = row[schema["images"]]
            sizes = row.get(schema.get("photo_bytes"))
            if sizes is None:
                sizes = [None] * len(images)
            if not isinstance(sizes, list) or len(sizes) != len(images):
                raise ValueError("Size array must align with image paths")
            captured_text = captured.isoformat() if captured else None
            for raw, size in zip(images, sizes, strict=True):
                path = archive_path(raw)
                if size is not None and (type(size) is not int or size < 0):
                    raise ValueError("Invalid photo size")
                priority = hashlib.blake2b(seed + path.encode(), digest_size=12).digest()
                yield (path, bag, part, serial, captured.year if captured else 0,
                       captured_text, exact, phenomenon if exact else "",
                       material if exact else "", phenomenon, material, size, priority)

    with db:
        db.executemany("INSERT INTO candidates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows())
    return aliases


def choose(db, name, goal, args, used_paths, reserved_parts, reserved_serials, aliases):
    stratum = "year, stratum_phenomenon, stratum_material"
    condition = "1"
    params = ()
    if args.cutoff:
        params = (args.cutoff.isoformat(),)
        condition = "date < ?"
    if name == "benchmark":
        condition = "date >= ? AND exact AND (phenomenon <> '' OR material <> '')"
        stratum = "phenomenon, material"
    if name == "weak":
        condition += " AND exact AND (phenomenon <> '' OR material <> '')"
        stratum = "year, phenomenon, material"
    if name in ("benchmark", "weak"):
        condition += " AND part IS NOT NULL AND serial IS NOT NULL"

    query = f"""SELECT path, bag, part, serial, year, phenomenon, material, bytes,
                        stratum_phenomenon, stratum_material
                 FROM candidates WHERE {condition}
                 ORDER BY ROW_NUMBER() OVER (
                     PARTITION BY {stratum}
                     ORDER BY priority, path, bag
                 ), priority, path, bag"""
    part_counts = Counter()
    bag_counts = Counter()
    selected = []
    bag_cap = args.benchmark_bag_cap if name == "benchmark" else args.bag_cap
    for path, bag, part, serial, year, phenomenon, material, size, stratum_p, stratum_m in db.execute(query, params):
        if part in reserved_parts or serial in reserved_serials or path in used_paths:
            continue
        if bag in aliases:
            extra_parts, extra_serials = aliases[bag]
            if extra_parts & reserved_parts or extra_serials & reserved_serials:
                continue
        if part_counts[part] >= args.part_cap or bag_counts[bag] >= bag_cap:
            continue
        if name == "benchmark" and part not in part_counts and len(part_counts) >= args.benchmark_part_limit:
            continue
        if name != "ssl":
            stratum_p, stratum_m = phenomenon, material
        selected.append((path, year, stratum_p, stratum_m, size, bag, part, serial))
        part_counts[part] += 1
        bag_counts[bag] += 1
        used_paths.add(path)
        if len(selected) == goal:
            break
    return sorted(selected, key=lambda row: (PurePosixPath(row[0]).parent.as_posix(), row[0]))


def summarize(rows, goal):
    return {
        "goal": goal,
        "photos": len(rows),
        "bags": len({row[5] for row in rows}),
        "distinct_parts": len({row[6] for row in rows if row[6] is not None}),
        "photos_without_part": sum(row[6] is None for row in rows),
        "photos_without_group": sum(row[6] is None or row[7] is None for row in rows),
        "photos_using_barcode": sum(bool(row[7] and row[7].startswith("barcode:")) for row in rows),
        "bytes": sum(row[4] for row in rows) if all(row[4] is not None for row in rows) else None,
        "photos_with_known_size": sum(row[4] is not None for row in rows),
        "photos_by_year": dict(sorted(Counter(row[1] for row in rows).items())),
        "photos_by_phenomenon": dict(Counter(row[2] or "unknown" for row in rows)),
        "photos_by_material": dict(Counter(row[3] or "unknown" for row in rows)),
        "bags_by_phenomenon": dict(Counter(label or "unknown" for _, label in
                                        {(row[5], row[2]) for row in rows})),
        "bags_by_material": dict(Counter(label or "unknown" for _, label in
                                      {(row[5], row[3]) for row in rows})),
        "groups_by_phenomenon": dict(Counter(label for label, _, _ in
                                            {(row[2], row[6], row[7]) for row in rows
                                             if row[2] and row[6] and row[7]})),
        "groups_by_material": dict(Counter(label for label, _, _ in
                                          {(row[3], row[6], row[7]) for row in rows
                                           if row[3] and row[6] and row[7]})),
    }


def export(folder, name, rows, args, goal):
    with (folder / f"{name}.tsv").open("w", encoding="utf-8") as metadata, \
            (folder / f"{name}.files").open("w", encoding="utf-8") as files, \
            (folder / f"{name}.files0").open("wb") as null_files:
        metadata.write("\t".join(OUTPUT_FIELDS) + "\n")
        for path, year, phenomenon, material, *_ in rows:
            metadata.write(f"{path}\t{year or ''}\t{phenomenon}\t{material}\n")
            files.write(path + "\n")
            null_files.write(path.encode() + b"\0")
    chunks = folder / f"{name}-chunks"
    chunks.mkdir()
    chunk_number = 0
    current_bytes = 0
    estimated_total = 0
    chunk = None
    try:
        for path, _, _, _, size, *_ in rows:
            budget = size if size is not None else args.estimated_photo_bytes
            estimated_total += budget
            if chunk is None or current_bytes + budget > args.chunk_bytes:
                if chunk is not None:
                    chunk.close()
                chunk_number += 1
                chunk = (chunks / f"{chunk_number:04d}.files0").open("wb")
                current_bytes = 0
            chunk.write(path.encode() + b"\0")
            current_bytes += budget
    finally:
        if chunk is not None:
            chunk.close()
    return summarize(rows, goal) | {"chunks": chunk_number, "planning_bytes": estimated_total}


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("manifest", "schema", "output"):
        parser.add_argument(f"--{flag}", type=Path, required=True)
    parser.add_argument("--label-map", type=Path)
    parser.add_argument("--cutoff", type=date.fromisoformat)
    parser.add_argument("--estimated-photo-bytes", type=int, required=True)
    parser.add_argument("--chunk-bytes", type=int, default=10_000_000_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--part-cap", type=int, default=1500)
    parser.add_argument("--bag-cap", type=int, default=6)
    parser.add_argument("--benchmark-bag-cap", type=int, default=1)
    parser.add_argument("--benchmark-part-limit", type=int, default=1500)
    parser.add_argument("--allow-unidentified-ssl", action="store_true",
                        help="Keep dated SSL rows with incomplete identities and report their count")
    for flag, default in (("ssl", 250_000), ("weak", 150_000), ("benchmark", 30_000)):
        parser.add_argument(f"--{flag}-count", type=int, default=default)
    args = parser.parse_args()
    if min(args.estimated_photo_bytes, args.chunk_bytes, args.part_cap, args.bag_cap,
           args.benchmark_bag_cap, args.benchmark_part_limit,
           args.ssl_count, args.weak_count, args.benchmark_count) < 1:
        parser.error("Counts, caps and byte budgets must be positive")
    return args


def main():
    args = arguments()
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    mappings = json.loads(args.label_map.read_text(encoding="utf-8")) if args.label_map else {}
    for field, mapping in mappings.items():
        if field not in ("phenomenon", "material") or any(
            not LABEL.fullmatch(label) for label in mapping.values()
        ):
            raise ValueError("Label map requires neutral target names")
    if args.cutoff and (
        not {"part", "serial", "record_date", "phenomenon", "material"} <= schema.keys()
        or schema["date"] == schema["record_date"]
        or schema["part"] == schema["serial"]
        or not all(mappings.get(field) for field in ("phenomenon", "material"))
    ):
        raise ValueError("Joint sampling requires verified part, serial and independent record date fields and both label maps")
    os.umask(0o077)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists():
        raise FileExistsError("Output must be a new directory")
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        staging = Path(tmp, "results")
        staging.mkdir()
        db = sqlite3.connect(Path(tmp, "candidates.db"))
        db.execute("PRAGMA temp_store=FILE")
        db.execute("PRAGMA threads=1")
        try:
            aliases = stage(db, args, schema, mappings)
            used_paths = set()
            parts, serials = set(), set()
            report = {"estimated_photo_bytes": args.estimated_photo_bytes, "samples": {}}
            plans = [("ssl", args.ssl_count)]
            if args.cutoff:
                plans = [("benchmark", args.benchmark_count), ("weak", args.weak_count), *plans]
            for name, goal in plans:
                rows = choose(db, name, goal, args, used_paths, parts, serials, aliases)
                if name == "benchmark":
                    if not rows:
                        raise ValueError("No eligible benchmark photos with verified matching fields")
                    parts = {row[6] for row in rows}
                    serials = {row[7] for row in rows}
                    for row in rows:
                        if row[5] in aliases:
                            extra_parts, extra_serials = aliases[row[5]]
                            parts.update(extra_parts)
                            serials.update(extra_serials)
                report["samples"][name] = export(staging, name, rows, args, goal)
            (staging / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            staging.rename(args.output)
        finally:
            db.close()


if __name__ == "__main__":
    main()

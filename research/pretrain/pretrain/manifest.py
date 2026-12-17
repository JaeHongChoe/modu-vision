"""Image manifest: one tab-separated row per image.

Required columns
    id        unique row identifier (stable across rebuilds; used as the shard member key)
    source    dataset id, e.g. ``private-d`` or an open-corpus id from the catalogue
    path      path relative to the source root given at run time (never absolute)
    licence   licence class: A, B, C, D as in docs/research/open-industrial-datasets.md, P for
              private archives (internal use only)
    group     group key that must not be split across folds (part, serial, bag, ...); empty = row id
    split     train | dev | benchmark | probe | excluded
Optional columns
    phenomenon, material   weak labels from inspection records (empty = unknown)
    width, height          original pixel size (filled by the sharding tool when empty)
    boxes                  JSON list of [x0, y0, x1, y1] in original pixels; ``[]`` = annotated and
                           without defects; empty = not annotated

The loader keeps rows column-wise (numpy arrays of codes) so that ten million rows fit in memory.
"""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

REQUIRED = ("id", "source", "path", "licence", "group", "split")
OPTIONAL = ("phenomenon", "material", "width", "height", "boxes")
COLUMNS = REQUIRED + OPTIONAL
LICENCE_CLASSES = ("A", "B", "C", "D", "P")
SPLITS = ("train", "dev", "benchmark", "probe", "excluded")


def sha256_file(path: str | Path, chunk: int = 1 << 22) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while block := stream.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def write(path: str | Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, COLUMNS, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") if row.get(key) is not None else "" for key in COLUMNS})


def read_rows(path: str | Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        missing = set(REQUIRED) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        return [validate(row, index) for index, row in enumerate(reader)]


def validate(row: dict, index: int) -> dict:
    if not row["id"] or not row["source"] or not row["path"]:
        raise ValueError(f"row {index}: id, source and path are required")
    if row["licence"] not in LICENCE_CLASSES:
        raise ValueError(f"row {index}: licence class {row['licence']!r} not in {LICENCE_CLASSES}")
    if row["split"] not in SPLITS:
        raise ValueError(f"row {index}: split {row['split']!r} not in {SPLITS}")
    if Path(row["path"]).is_absolute() or ".." in Path(row["path"]).parts:
        raise ValueError(f"row {index}: path must be relative and stay inside the source root")
    return row


class Vocabulary:
    """Sorted string <-> code mapping; code -1 means missing."""

    def __init__(self, values):
        self.names = sorted({v for v in values if v})
        self.code = {name: i for i, name in enumerate(self.names)}

    def encode(self, values) -> np.ndarray:
        return np.array([self.code.get(v, -1) if v else -1 for v in values], dtype=np.int32)


@dataclass
class Manifest:
    """Column-wise manifest restricted to selected rows."""
    ids: list[str]
    paths: list[str]
    source_names: list[str]
    source: np.ndarray           # int32 code into source_names
    licence: np.ndarray          # array of single-character strings
    group: np.ndarray            # int64 code
    split: np.ndarray
    labels: dict[str, np.ndarray] = field(default_factory=dict)
    vocabularies: dict[str, list[str]] = field(default_factory=dict)
    boxes: list = field(default_factory=list)          # None (not annotated) or list of boxes
    size: np.ndarray | None = None                       # (N, 2) original width, height; 0 = unknown
    sha256: str = ""

    def __len__(self) -> int:
        return len(self.ids)

    def counts(self) -> dict:
        """Rows per licence class and per source, for the run registry and the model card."""
        out = {"rows": len(self), "by_licence": {}, "by_source": {}}
        for licence in sorted(set(self.licence.tolist())):
            out["by_licence"][licence] = int((self.licence == licence).sum())
        for code, name in enumerate(self.source_names):
            mask = self.source == code
            if mask.any():
                out["by_source"][name] = {"rows": int(mask.sum()),
                                          "licence": sorted(set(self.licence[mask].tolist())),
                                          "groups": int(len(np.unique(self.group[mask])))}
        return out


def load(path: str | Path, splits=("train",), licence_classes=LICENCE_CLASSES,
         forbidden_sources=(), label_tasks=("phenomenon", "material"),
         vocabularies: dict[str, list[str]] | None = None) -> Manifest:
    """Load and filter a manifest. ``vocabularies`` pins label codes (e.g. from a checkpoint)."""
    rows = read_rows(path)
    forbidden = {s.lower() for s in forbidden_sources}
    seen = set()
    selected = []
    for row in rows:
        if row["id"] in seen:
            raise ValueError(f"duplicate row id {row['id']!r}")
        seen.add(row["id"])
        if row["split"] in splits and row["licence"] in licence_classes:
            name = row["source"].lower()
            if name in forbidden or any(name.startswith(f + "-") for f in forbidden):
                raise ValueError(f"source {row['source']!r} is an evaluation benchmark and may not be used "
                                 "for training; mark its rows split=excluded or remove them")
            selected.append(row)
    source_names = sorted({r["source"] for r in selected})
    source_code = {name: i for i, name in enumerate(source_names)}
    group_keys = {}
    groups = np.array([group_keys.setdefault(r["source"] + "\x00" + (r["group"] or "\x01" + r["id"]),
                                             len(group_keys)) for r in selected], dtype=np.int64)
    labels, vocabs = {}, {}
    for task in label_tasks:
        values = [r.get(task, "") or "" for r in selected]
        vocab = Vocabulary(values)
        if vocabularies and task in vocabularies:
            vocab.names = list(vocabularies[task])
            vocab.code = {name: i for i, name in enumerate(vocab.names)}
        labels[task] = vocab.encode(values)
        vocabs[task] = vocab.names

    def number(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    return Manifest(
        ids=[r["id"] for r in selected],
        paths=[r["path"] for r in selected],
        source_names=source_names,
        source=np.array([source_code[r["source"]] for r in selected], dtype=np.int32),
        licence=np.array([r["licence"] for r in selected]),
        group=groups,
        split=np.array([r["split"] for r in selected]),
        labels=labels,
        vocabularies=vocabs,
        boxes=[json.loads(r["boxes"]) if r.get("boxes") else None for r in selected],
        size=np.array([[number(r.get("width")), number(r.get("height"))] for r in selected],
                      dtype=np.int64).reshape(-1, 2),
        sha256=sha256_file(path),
    )


def from_tables(table: str, source: str, licence: str, split: str, join: str | None = None, key: str = "path",
                group_column: str = "group", id_prefix: str | None = None, splits_column: str | None = None) -> list[dict]:
    """Rows from an existing tab-separated listing, optionally joined with a second one on ``key``."""
    with open(table, newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    extra = {}
    if join:
        with open(join, newline="", encoding="utf-8") as stream:
            extra = {r[key]: r for r in csv.DictReader(stream, delimiter="\t")}
    out = []
    for row in rows:
        merged = {**row, **extra.get(row[key], {})}
        out.append({"id": f"{id_prefix or source}-{hashlib.sha256(row[key].encode()).hexdigest()[:16]}",
                    "source": source, "path": row[key], "licence": licence,
                    "group": merged.get(group_column, ""), "split": merged.get(splits_column, split) if splits_column else split,
                    "phenomenon": merged.get("phenomenon", ""), "material": merged.get("material", ""),
                    "width": merged.get("width", ""), "height": merged.get("height", ""), "boxes": merged.get("boxes", "")})
    return out


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Build a manifest from an existing tab-separated listing")
    parser.add_argument("--table", required=True)
    parser.add_argument("--join", default=None, help="second listing joined on --key (e.g. group keys)")
    parser.add_argument("--key", default="path")
    parser.add_argument("--source", required=True)
    parser.add_argument("--licence", required=True, choices=LICENCE_CLASSES)
    parser.add_argument("--split", required=True, choices=SPLITS)
    parser.add_argument("--group-column", default="group")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    rows = from_tables(args.table, args.source, args.licence, args.split, args.join, args.key, args.group_column)
    for index, row in enumerate(rows):
        validate(row, index)
    write(args.out, rows)
    print(json.dumps({"rows": len(rows), "with_group": sum(bool(r["group"]) for r in rows)}))


if __name__ == "__main__":
    main()

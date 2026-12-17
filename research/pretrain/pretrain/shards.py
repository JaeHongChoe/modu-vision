"""Pack manifest images into uncompressed tar shards and read them back by offset.

Training then opens a few large files and reads them mostly forward instead of opening
millions of small files on network storage.

Layout of an output directory::

    shard-000000.tar     uncompressed tar, members named <position>.<ext>
    shard-000000.tsv     one row per manifest row of this shard: id, member, offset, size,
                         sha256 (stored bytes), source_sha256, width, height (after EXIF
                         orientation, before downscaling), stored_width, stored_height, resized,
                         status (ok | missing | error), error
    shard-000000.done    JSON written last: shard sha256, bytes, counts, settings digest
    index.json           settings, manifest sha256, every shard's checksum and counts

Packing is resumable (a shard whose ``.done`` matches the settings is skipped), parallel with a
bounded number of worker processes, and polite: workers lower their CPU and I/O priority and can
share a read-bandwidth budget.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from . import manifest as manifest_io

FORMAT = 1
SIDE_COLUMNS = ("id", "member", "offset", "size", "sha256", "source_sha256", "width", "height",
                "stored_width", "stored_height", "resized", "status", "error")
Image.MAX_IMAGE_PIXELS = 400_000_000


def settings_digest(settings: dict) -> str:
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:16]


def shard_name(index: int) -> str:
    return f"shard-{index:06d}"


def plan(rows: list[dict], shard_size: int, seed: int) -> list[list[dict]]:
    """Deterministic shuffle so that every shard mixes sources and groups, then fixed-size chunks."""
    order = np.random.default_rng([seed, 1]).permutation(len(rows))
    shuffled = [rows[i] for i in order]
    return [shuffled[i:i + shard_size] for i in range(0, len(shuffled), shard_size)]


def resolve(roots: dict[str, Path], row: dict) -> Path:
    root = roots.get(row["source"], roots.get("*"))
    if root is None:
        raise KeyError(f"no root given for source {row['source']!r}")
    return root / row["path"]


class Throttle:
    """Per-process read budget in bytes per second (0 = unlimited)."""

    def __init__(self, rate: float):
        self.rate = rate
        self.start = time.monotonic()
        self.bytes = 0

    def take(self, count: int) -> None:
        if self.rate <= 0:
            return
        self.bytes += count
        ahead = self.bytes / self.rate - (time.monotonic() - self.start)
        if ahead > 0:
            time.sleep(ahead)


def be_polite() -> None:
    """Lower CPU priority and, on Linux with util-linux, I/O priority of this process."""
    try:
        os.nice(10)
    except OSError:
        pass
    if sys.platform.startswith("linux") and shutil.which("ionice"):
        subprocess.run(["ionice", "-c", "2", "-n", "7", "-p", str(os.getpid())],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def encode(data: bytes, short_side: int, quality: int) -> tuple[bytes, str, tuple, tuple, bool]:
    """Return stored bytes, extension, original (w, h) after orientation, stored (w, h), resized."""
    with Image.open(io.BytesIO(data)) as probe:
        fmt = (probe.format or "").upper()
        width, height = probe.size
        orientation = probe.getexif().get(0x0112, 1) if hasattr(probe, "getexif") else 1
    if orientation in (5, 6, 7, 8):
        width, height = height, width
    if short_side and min(width, height) > short_side:
        scale = short_side / min(width, height)
        target = (max(1, round(width * scale)), max(1, round(height * scale)))
        with Image.open(io.BytesIO(data)) as image:
            if fmt == "JPEG":
                image.draft("RGB", (target[0], target[1]) if orientation not in (5, 6, 7, 8)
                            else (target[1], target[0]))
            image = ImageOps.exif_transpose(image)
            image = image.convert("L" if image.mode in ("L", "I;16", "I") else "RGB")
            image = image.resize(target, Image.Resampling.BICUBIC, reducing_gap=3.0)
            out = io.BytesIO()
            image.save(out, "JPEG", quality=quality, optimize=False)
        return out.getvalue(), "jpg", (width, height), target, True
    # No resize: keep the original bytes, so JPEG quality is untouched.
    with Image.open(io.BytesIO(data)) as image:
        image.load()  # full decode once so that broken files are found at packing time
    extension = {"JPEG": "jpg", "PNG": "png", "BMP": "bmp", "TIFF": "tif", "WEBP": "webp"}.get(fmt, "bin")
    return data, extension, (width, height), (width, height), False


def pack_shard(job: dict) -> dict:
    out_dir = Path(job["out"])
    name = shard_name(job["index"])
    done_path = out_dir / f"{name}.done"
    if done_path.exists():
        done = json.loads(done_path.read_text(encoding="utf-8"))
        if done.get("settings") == job["digest"] and (out_dir / f"{name}.tar").stat().st_size == done["bytes"]:
            return done
    throttle = Throttle(job["read_bytes_per_second"])
    roots = {key: Path(value) for key, value in job["roots"].items()}
    part = out_dir / f"{name}.tar.part"
    side_rows = []
    with open(part, "wb") as raw, tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for position, row in enumerate(job["rows"]):
            record = {"id": row["id"], "member": "", "offset": 0, "size": 0, "sha256": "", "source_sha256": "",
                      "width": 0, "height": 0, "stored_width": 0, "stored_height": 0, "resized": 0,
                      "status": "ok", "error": ""}
            try:
                data = resolve(roots, row).read_bytes()
            except FileNotFoundError:
                record.update(status="missing")
                side_rows.append(record)
                continue
            throttle.take(len(data))
            try:
                stored, extension, size, stored_size, resized = encode(data, job["short_side"], job["quality"])
            except Exception as exc:  # noqa: BLE001 - every decoding failure is recorded, not fatal
                record.update(status="error", error=type(exc).__name__)
                side_rows.append(record)
                continue
            info = tarfile.TarInfo(f"{position:06d}.{extension}")
            info.size = len(stored)
            info.mtime = 0
            header = info.tobuf(tar.format, tar.encoding, tar.errors)
            offset = tar.offset + len(header)
            tar.addfile(info, io.BytesIO(stored))
            record.update(member=info.name, offset=offset, size=len(stored),
                          sha256=hashlib.sha256(stored).hexdigest(),
                          source_sha256=hashlib.sha256(data).hexdigest(),
                          width=size[0], height=size[1], stored_width=stored_size[0],
                          stored_height=stored_size[1], resized=int(resized))
            side_rows.append(record)
        raw.flush()
    with open(part, "rb+") as stream:
        os.fsync(stream.fileno())
    with open(out_dir / f"{name}.tsv.part", "w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, SIDE_COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(side_rows)
    os.replace(out_dir / f"{name}.tsv.part", out_dir / f"{name}.tsv")
    os.replace(part, out_dir / f"{name}.tar")
    statuses = [r["status"] for r in side_rows]
    done = {"name": name, "settings": job["digest"], "sha256": manifest_io.sha256_file(out_dir / f"{name}.tar"),
            "bytes": (out_dir / f"{name}.tar").stat().st_size, "rows": len(side_rows),
            "ok": statuses.count("ok"), "missing": statuses.count("missing"), "error": statuses.count("error"),
            "stored_bytes": int(sum(r["size"] for r in side_rows)),
            "resized": int(sum(r["resized"] for r in side_rows))}
    tmp = out_dir / f"{name}.done.part"
    tmp.write_text(json.dumps(done), encoding="utf-8")
    os.replace(tmp, done_path)
    return done


def _worker_init():
    be_polite()


def pack(manifest_path: str, roots: dict[str, str], out: str, shard_size: int = 1000, short_side: int = 0,
         quality: int = 90, workers: int = 4, seed: int = 0, splits=None, read_mbps: float = 0.0,
         polite: bool = True, limit_shards: int | None = None, log=print) -> dict:
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = manifest_io.read_rows(manifest_path)
    if splits:
        rows = [r for r in rows if r["split"] in splits]
    settings = {"format": FORMAT, "shard_size": shard_size, "short_side": short_side, "quality": quality,
                "seed": seed, "splits": sorted(splits) if splits else None,
                "manifest_sha256": manifest_io.sha256_file(manifest_path)}
    digest = settings_digest(settings)
    previous = out_dir / "settings.json"
    if previous.exists() and json.loads(previous.read_text(encoding="utf-8")).get("digest") != digest:
        raise SystemExit(f"{out_dir} holds shards made with other settings; use a new directory")
    previous.write_text(json.dumps({"settings": settings, "digest": digest}, indent=1), encoding="utf-8")
    chunks = plan(rows, shard_size, seed)
    workers = max(1, int(workers))
    jobs = [{"index": i, "rows": [{k: r[k] for k in ("id", "source", "path")} for r in chunk],
             "out": str(out_dir), "roots": {k: str(v) for k, v in roots.items()}, "short_side": short_side,
             "quality": quality, "digest": digest, "read_bytes_per_second": read_mbps * 1e6 / workers}
            for i, chunk in enumerate(chunks)]
    if limit_shards is not None:
        jobs = jobs[:limit_shards]
    results = []
    started = time.monotonic()
    if workers == 1:
        if polite:
            be_polite()
        iterator = map(pack_shard, jobs)
    else:
        executor = ProcessPoolExecutor(max_workers=workers, initializer=_worker_init if polite else None)
        iterator = executor.map(pack_shard, jobs, chunksize=1)
    for done in iterator:
        results.append(done)
        if len(results) % 10 == 0 or len(results) == len(jobs):
            log(json.dumps({"shards_done": len(results), "of": len(jobs),
                            "elapsed_s": round(time.monotonic() - started, 1)}))
    if workers > 1:
        executor.shutdown()
    complete = len(jobs) == len(chunks)
    index = {"format": FORMAT, "settings": settings, "digest": digest, "complete": complete,
             "shards": sorted(results, key=lambda d: d["name"]),
             "totals": {key: int(sum(d[key] for d in results))
                        for key in ("rows", "ok", "missing", "error", "bytes", "stored_bytes", "resized")}}
    tmp = out_dir / "index.json.part"
    tmp.write_text(json.dumps(index, indent=1), encoding="utf-8")
    os.replace(tmp, out_dir / "index.json")
    return index


def verify(index_path: str, log=print) -> dict:
    index_path = Path(index_path)
    index = json.loads(index_path.read_text(encoding="utf-8"))
    bad = []
    for shard in index["shards"]:
        path = index_path.parent / f"{shard['name']}.tar"
        if not path.exists() or path.stat().st_size != shard["bytes"] or manifest_io.sha256_file(path) != shard["sha256"]:
            bad.append(shard["name"])
    result = {"shards": len(index["shards"]), "bad": bad}
    log(json.dumps(result))
    return result


class ShardStore:
    """Random access to packed images by manifest row id, without per-image file opens."""

    def __init__(self, index_path: str | Path, max_open: int = 64):
        self.index_path = Path(index_path)
        self.directory = self.index_path.parent
        self.index = json.loads(self.index_path.read_text(encoding="utf-8"))
        self.names = [s["name"] for s in self.index["shards"]]
        self.max_open = max_open
        self._handles: dict[int, object] = {}

    def locate(self, ids: list[str]) -> dict[str, np.ndarray]:
        """Arrays aligned with ``ids``: shard number, offset, size, original and stored size (shard -1 = absent)."""
        position = {row_id: i for i, row_id in enumerate(ids)}
        out = {"shard": np.full(len(ids), -1, np.int32), "offset": np.zeros(len(ids), np.int64),
               "size": np.zeros(len(ids), np.int64), "width": np.zeros(len(ids), np.int64),
               "height": np.zeros(len(ids), np.int64), "stored_width": np.zeros(len(ids), np.int64),
               "stored_height": np.zeros(len(ids), np.int64)}
        for number, name in enumerate(self.names):
            with open(self.directory / f"{name}.tsv", newline="", encoding="utf-8") as stream:
                for row in csv.DictReader(stream, delimiter="\t"):
                    i = position.get(row["id"])
                    if i is None or row["status"] != "ok":
                        continue
                    out["shard"][i] = number
                    for key in ("offset", "size", "width", "height", "stored_width", "stored_height"):
                        out[key][i] = int(row[key])
        return out

    def read(self, shard: int, offset: int, size: int) -> bytes:
        handle = self._handles.get(shard)
        if handle is None:
            if len(self._handles) >= self.max_open:
                oldest = next(iter(self._handles))
                self._handles.pop(oldest).close()
            handle = open(self.directory / f"{self.names[shard]}.tar", "rb", buffering=0)
            self._handles[shard] = handle
        handle.seek(offset)
        return handle.read(size)

    def __getstate__(self):
        state = dict(self.__dict__)
        state["_handles"] = {}
        return state


def parse_roots(values: list[str]) -> dict[str, str]:
    roots = {}
    for value in values:
        key, sep, path = value.partition("=")
        if sep:
            roots[key] = path
        else:
            roots["*"] = value
    return roots


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pack", help="pack manifest rows into tar shards (resumable)")
    p.add_argument("--manifest", required=True)
    p.add_argument("--root", action="append", default=[], help="DIR for every source, or SOURCE=DIR")
    p.add_argument("--out", required=True)
    p.add_argument("--shard-size", type=int, default=1000)
    p.add_argument("--short-side", type=int, default=0, help="cap on the shorter side in pixels (0 = keep)")
    p.add_argument("--quality", type=int, default=90, help="JPEG quality of resized images only")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--splits", default=None, help="comma-separated splits to pack (default all)")
    p.add_argument("--read-mbps", type=float, default=0.0, help="total read budget in MB/s (0 = unlimited)")
    p.add_argument("--not-polite", action="store_true", help="keep normal CPU and I/O priority")
    p.add_argument("--limit-shards", type=int, default=None)
    v = sub.add_parser("verify", help="recompute shard checksums")
    v.add_argument("index")
    args = parser.parse_args(argv)
    if args.command == "pack":
        index = pack(args.manifest, parse_roots(args.root), args.out, args.shard_size, args.short_side, args.quality,
                     args.workers, args.seed, args.splits.split(",") if args.splits else None, args.read_mbps,
                     not args.not_polite, args.limit_shards)
        print(json.dumps(index["totals"]))
    else:
        result = verify(args.index)
        sys.exit(1 if result["bad"] else 0)


if __name__ == "__main__":
    main()

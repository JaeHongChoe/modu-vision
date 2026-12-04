"""Integrity inventory for an extracted Modu Vision bundle."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat

MANIFEST = "manifest.json"


def snapshot(root):
    entries = {}
    for directory, dirs, files in os.walk(root):
        for name in sorted(dirs + files):
            path = Path(directory) / name
            key = path.relative_to(root).as_posix()
            if key == MANIFEST:
                continue
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                target = os.readlink(path)
                if PurePosixPath(target).is_absolute() or not path.resolve().is_relative_to(root):
                    raise ValueError(f"Link escapes bundle: {key}")
                digest = hashlib.sha256(os.fsencode(target)).hexdigest()
                entries[key] = {"link": target, "sha256": digest}
            elif stat.S_ISREG(mode):
                with path.open("rb") as stream:
                    hasher = hashlib.sha256()
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        hasher.update(block)
                    digest = hasher.hexdigest()
                entries[key] = {"mode": mode & 0o7777, "sha256": digest}
            elif not stat.S_ISDIR(mode):
                raise ValueError(f"Unsupported file: {key}")
    return entries


def verify(root):
    path = root / MANIFEST
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or invalid manifest")
    document = json.loads(path.read_text(encoding="utf-8"))
    actual = snapshot(root)
    expected = document["files"]
    differences = sorted(key for key in actual.keys() | expected.keys()
                         if actual.get(key) != expected.get(key))
    if differences:
        raise ValueError("Bundle integrity check failed: " + ", ".join(differences[:20]))
    return document


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", metavar="COMMIT")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if args.write:
            document = {"commit": args.write, "target": "linux-x86_64",
                        "files": snapshot(root)}
            (root / MANIFEST).write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                                         encoding="utf-8")
        else:
            print("Verified commit", verify(root)["commit"])
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"{exc}\n")

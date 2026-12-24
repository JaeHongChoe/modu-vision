"""Convert downloaded packages to per-environment, hash-locked offline inputs."""
import argparse
from email.parser import BytesParser
import hashlib
import json
from pathlib import Path
import re
import shutil
import zipfile


def record(bundle, profile, staging, torch_index):
    packages = {}
    sources_file = bundle / "wheelhouse" / "sources.json"
    sources = json.loads(sources_file.read_text(encoding="utf-8")) if sources_file.exists() else {}
    for wheel in sorted(staging.glob("*.whl")):
        with zipfile.ZipFile(wheel) as archive:
            metadata, = [name for name in archive.namelist() if name.count("/") == 1 and name.endswith(".dist-info/METADATA")]
            details = BytesParser().parsebytes(archive.read(metadata))
        name = re.sub(r"[-_.]+", "-", details["Name"]).lower()
        version = details["Version"]
        if name.startswith("ultralytics") or name == "dinov3":
            raise ValueError(f"Excluded distribution in {profile}: {name}")
        if name in packages:
            raise ValueError(f"Duplicate {name} for {profile}")
        with wheel.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        target = bundle / "wheelhouse" / wheel.name
        if target.exists():
            with target.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"Conflicting wheel {wheel.name}")
        else:
            shutil.move(wheel, target)
        packages[name] = f"{name}=={version} --hash=sha256:{digest}"
        source = f"https://pypi.org/project/{name}/{version}/"
        if name == "kornia" and profile == "enhancement-overlay":
            source = "https://github.com/kornia/kornia/tree/7da3e218a97ac74c43b7ac42aef1b0a6f15f63a7"
        if name in {"torch", "torchvision"}:
            index = torch_index or ("cpu" if "+cpu" in version else "cu130")
            source = f"https://download.pytorch.org/whl/{index}/{name}/"
        sources[digest] = {"source": source, "wheel": wheel.name}
    if not packages:
        raise ValueError(f"Empty wheelhouse for {profile}")
    sources_file.write_text(json.dumps(sources, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (bundle / "profiles" / f"{profile}.txt").write_text(
        "\n".join(packages.values()) + "\n", encoding="utf-8"
    )


def overlay(bundle, profile):
    profiles = bundle / "profiles"
    overrides = profiles / f"{profile}-overlay.txt"
    requirements = {}
    for source in (profiles / "backend-cpu.txt", overrides):
        for line in source.read_text(encoding="utf-8").splitlines():
            requirements[line.split("==", 1)[0]] = line
    (profiles / f"{profile}.txt").write_text("\n".join(requirements.values()) + "\n", encoding="utf-8")
    overrides.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("profile", nargs="?")
    parser.add_argument("staging", nargs="?", type=Path)
    parser.add_argument("torch_index", nargs="?", default="")
    parser.add_argument("--overlay", action="store_true")
    args = parser.parse_args()
    if args.overlay:
        overlay(args.bundle, args.profile)
    else:
        record(args.bundle, args.profile, args.staging, args.torch_index)

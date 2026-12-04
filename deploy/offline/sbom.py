"""Inventory the installed distributions and enforce delivery licensing policy."""
import argparse
import hashlib
from importlib.metadata import distributions
import json
from pathlib import Path
import re
import shutil
import sys


def python_packages():
    packages = []
    for dist in distributions():
        meta = dist.metadata
        name = re.sub(r"[-_.]+", "-", meta["Name"]).lower()
        classifier = [item.rsplit(" :: ", 1)[-1] for item in meta.get_all("Classifier", [])
                      if item.startswith("License :: OSI Approved :: ")]
        declared = (meta.get("License-Expression") or
                    meta.get("License") or " OR ".join(classifier) or "UNKNOWN")
        if "\n" in declared and classifier:
            declared = " OR ".join(classifier)
        text_files = []
        components = []
        for relative in dist.files or []:
            path = Path(relative)
            if re.match(r"^(licen[cs]e|copying|notice|copyright|authors)", path.name, re.I):
                resolved = Path(dist.locate_file(relative))
                if resolved.is_file():
                    text_files.append(str(resolved))
            if ".libs/" in str(relative) and re.match(
                    r"lib(avcodec|avformat|avutil|swscale|swresample|avfilter|avdevice|Qt[56])", path.name):
                components.append(path.name)
        packages.append({"name": name, "version": dist.version, "license": declared.strip(),
                         "source_urls": meta.get_all("Project-URL", []),
                         "files": text_files, "bundled_components": sorted(components)})
    return sorted(packages, key=lambda item: item["name"])


ALIASES = {
    "Apache License 2.0": "Apache-2.0",
    "Apache Software License": "Apache-2.0",
    "Apache 2.0": "Apache-2.0",
    "BSD 2-Clause License": "BSD-2-Clause",
    "BSD 3-Clause License": "BSD-3-Clause",
    "BSD-3": "BSD-3-Clause",
    "MIT License": "MIT",
    "Python Software Foundation License": "PSF-2.0",
    "The Unlicense": "Unlicense",
}


def allowed(expression, allowlist):
    # Require every declared term to be allowlisted. Unknown, custom and
    # exception expressions require review before any delivery is emitted.
    if expression in ALIASES:
        expression = ALIASES[expression]
    terms = [ALIASES.get(part.strip(" ()"), part.strip(" ()"))
             for part in re.split(r"\s+(?:OR|AND)\s+", expression)]
    return bool(terms) and all(term in allowlist for term in terms)


def reviewed_notice(item, reviews, notices):
    key = (item["name"], item["version"], item["license"], item["source"])
    review = reviews.get(key)
    if not review or review["artifact"] != (item.get("sha256") or item.get("integrity")):
        return None
    if review["artifact"] is None and item["scope"] != "node-runtime":
        return None
    for name in item["notices"]:
        path = notices / name
        if path.name == Path(review["path"]).name:
            if hashlib.sha256(path.read_bytes()).hexdigest() == review["notice_sha256"]:
                return review
    return None


def attach_notices(directory, item):
    package = directory / item["name"] / item["version"]
    names = []
    for source in item.pop("files", []):
        path = Path(source)
        dest = package / path.name
        package.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.read_bytes() != path.read_bytes():
            index = 1
            while (package / f"{index}-{path.name}").exists():
                index += 1
            dest = package / f"{index}-{path.name}"
        shutil.copyfile(path, dest)
        names.append(str(dest.relative_to(directory.parent)))
    item["notices"] = sorted(set(names))


def node_packages(root):
    lock = json.loads((root / "checkout/web/package-lock.json").read_text(encoding="utf-8"))
    modules = root / "node/web"
    for location, entry in lock["packages"].items():
        if not location.startswith("node_modules/"):
            continue
        installed = modules / location.removeprefix("node_modules/")
        descriptor = installed / "package.json"
        if not descriptor.is_file():
            if not entry.get("optional"):
                raise ValueError(f"Missing installed Node package: {location}")
            continue
        meta = json.loads(descriptor.read_text(encoding="utf-8"))
        if meta["version"] != entry["version"]:
            raise ValueError(f"Wrong installed Node version: {location}")
        license_name = meta.get("license")
        yield {"name": meta["name"], "version": meta["version"],
               "license": license_name if isinstance(license_name, str) else "UNKNOWN",
               "source": entry["resolved"], "integrity": entry.get("integrity"),
               "path": location, "files": [str(path) for path in sorted(installed.iterdir())
                                          if path.is_file() and
                                          re.match(r"^(licen[cs]e|copying|notice|copyright|authors)", path.name, re.I)]}



def npm_runtime_packages(root):
    modules = root / "runtime/node/lib/node_modules"
    for descriptor in sorted(modules.rglob("package.json")):
        meta = json.loads(descriptor.read_text(encoding="utf-8"))
        name = meta.get("name")
        if not name or not meta.get("version"):
            continue
        location = descriptor.parent
        npm_parent = location.parent.parent if name.startswith("@") else location.parent
        if npm_parent.name != "node_modules" or location.name != name.rsplit("/", 1)[-1]:
            continue
        license_name = meta.get("license")
        yield {"name": name, "version": meta["version"], "scope": "node-runtime",
               "ecosystem": "Node", "path": str(location.relative_to(modules)),
               "license": license_name if isinstance(license_name, str) else "UNKNOWN",
               "source": f"https://www.npmjs.com/package/{name}/v/{meta['version']}",
               "files": [str(path) for path in sorted(location.iterdir()) if path.is_file() and
                         re.match(r"^(licen[cs]e|copying|notice|copyright|authors)", path.name, re.I)]}


def audit(root, snapshots, report):
    notices = root / "notices"
    checkout = root / "checkout"
    allowlist = set((checkout / "deploy/offline/allow-licenses.txt").read_text(encoding="utf-8").splitlines())
    sources = json.loads((root / "wheelhouse/sources.json").read_text(encoding="utf-8"))
    flags = []
    records = []
    for snapshot in sorted(snapshots.glob("*.json")):
        profile = snapshot.stem
        locked = dict(line.split(" --hash=sha256:") for line in
                      (root / "profiles" / f"{profile}.txt").read_text(encoding="utf-8").splitlines())
        installed = json.loads(snapshot.read_text(encoding="utf-8"))
        if {f'{item["name"]}=={item["version"]}' for item in installed} != set(locked):
            raise ValueError(f"Installed environment differs from inventory: {profile}")
        for item in installed:
            name = item["name"]
            digest = locked[f'{name}=={item["version"]}']
            item.update(sources[digest], sha256=digest, scope=profile, ecosystem="Python")
            attach_notices(notices / f"python-{profile}", item)
            if name == "torch":
                flags.append([profile, name, item["version"], "PyTorch native runtime: verify embedded Intel MKL redistribution terms and notices"])
            if name == "av":
                flags.append([profile, name, item["version"], "FFmpeg in PyAV wheel: build-specific LGPL/GPL and corresponding source review"])
            if name == "opencv-python":
                flags.append([profile, name, item["version"], "OpenCV wheel: bundled FFmpeg and GUI/Qt terms require build review"])
            elif name.startswith("opencv-python"):
                flags.append([profile, name, item["version"], "OpenCV headless wheel: bundled FFmpeg terms require build review"])
            if name.startswith("nvidia-") or name in {"cuda-bindings", "cuda-pathfinder", "cuda-toolkit"}:
                flags.append([profile, name, item["version"], "CUDA component: check NVIDIA EULA redistributable list and mandatory notices"])
            records.append(item)
    for item in node_packages(root):
        item.update(scope="web", ecosystem="Node")
        attach_notices(notices / "node", item)
        records.append(item)
    for item in npm_runtime_packages(root):
        attach_notices(notices / "node-runtime", item)
        records.append(item)
    for line in (root / "runtime/sources.tsv").read_text(encoding="utf-8").splitlines():
        name, version, license_name, source = line.split("\t")
        directory = root / "runtime" / {"cpython": "python"}.get(name, name)
        files = [str(path) for path in directory.rglob("*") if path.is_file() and
                 re.match(r"^(licen[cs]e|copying|notice|copyright)", path.name, re.I)]
        item = dict(name=name, version=version, license=license_name, source=source,
                    scope="runtime", ecosystem="Runtime", files=files)
        attach_notices(notices / "runtime", item)
        records.append(item)
    reviews = {(row["name"], row["version"], row["declared"], row["source"]): row for row in
               json.loads((checkout / "deploy/offline/reviewed-notices.json").read_text(encoding="utf-8"))}
    for item in records:
        if not allowed(item["license"], allowlist):
            review = reviewed_notice(item, reviews, notices)
            if review:
                item["reviewed_notice"] = review
            else:
                flags.append([item["scope"], item["name"], item["version"], item["license"]])
        if item["name"].startswith("ultralytics") or item["name"] == "dinov3":
            flags.append([item["scope"], item["name"], item["version"], "Excluded from Modu Vision"])
    status = (checkout / "docs/STATUS.md").read_text(encoding="utf-8")
    weights_table = status.split("## 가중치 이용 조건", 1)[1].split("\n## ", 1)[0]
    (notices / "WEIGHTS.md").write_text("# 가중치 이용 조건" + weights_table, encoding="utf-8")
    weights = []
    for line in (checkout / "deploy/optional-weights.tsv").read_text(encoding="utf-8").splitlines():
        group, target, digest, url = line.split("\t")
        if not (root / "weights" / target).is_file():
            continue
        license_name = {"MV_ENABLE_RFDETR_OBB": "CC-BY-4.0",
                        "MV_ENABLE_ENHANCEMENT": "BSD-3-Clause"}.get(group, "Apache-2.0")
        license_source = url.replace("/resolve/", "/blob/").rsplit("/", 1)[0]
        license_source += "/LICENSE" if license_name != "Apache-2.0" else "/README.md"
        weights.append(dict(path=target, license=license_name, source=url,
                            license_source=license_source, sha256=digest))
        if not allowed(license_name, allowlist):
            flags.append([group, target, digest, license_name])
    document = {
        "format": "modu-vision-sbom-1", "commit": (root / "COMMIT").read_text(encoding="utf-8").strip(),
        "components": records, "weights": weights, "policy_flags": sorted(flags),
    }
    for path in (root / "SBOM.json", report):
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    shutil.copyfile(checkout / "deploy/offline/NOTICE", notices / "NOTICE")
    shutil.copyfile(checkout / "LICENSE", notices / "LICENSE-Modu-Vision")
    print(f"SBOM: {len(records)} installed components, {len(weights)} weight assets, {len(flags)} policy flags")
    print(f"SBOM report: {report}")
    for scope, name, version, reason in sorted(flags):
        print(f"BLOCK: {scope}\t{name}\t{version}\t{reason[:220]}", file=sys.stderr)
    return bool(flags)


if __name__ == "__main__":
    if sys.argv[1:] == ["--installed"]:
        print(json.dumps(python_packages()))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("root", type=Path)
        parser.add_argument("snapshots", type=Path)
        parser.add_argument("report", type=Path)
        args = parser.parse_args()
        sys.exit(audit(args.root, args.snapshots, args.report))

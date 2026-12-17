"""Download reviewed public sources into an explicitly supplied corpus directory."""

import argparse
import concurrent.futures
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
from urllib.parse import urlsplit
import zipfile

MIN_FREE = 25 * 1000**4
BROWSER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
EXCLUDED = {
    "hss-iad", "crackseg9k", "mpdd", "colektorsdd", "colektorsdd2", "pillqc",
}
ALLOWED_CLASSES = {"A", "B", "D"}


def datasets(catalogue):
    with catalogue.open(newline="", encoding="utf-8") as stream:
        return {
            row["id"]: row for row in csv.DictReader(stream)
            if row["class"] in ALLOWED_CLASSES
            and row.get("holdout") != "yes"
            and row["id"] not in EXCLUDED
            and not row["id"].startswith(("mvtec", "realiad"))
        }


def write_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def check_space(root):
    if shutil.disk_usage(root).free < MIN_FREE:
        raise RuntimeError("Available space dropped below 25 TB")
    if shutil.os.statvfs(root).f_favail < 100_000:
        raise RuntimeError("Fewer than 100,000 available inodes")


def digest(path, algorithm="sha256"):
    checksum = hashlib.new(algorithm)
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


@contextmanager
def download_slot(root):
    slots = root / ".download-slots"
    slots.mkdir(exist_ok=True)
    while True:
        for number in range(4):
            with (slots / str(number)).open("a", encoding="utf-8") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield
                return
        time.sleep(2)


@contextmanager
def host_slot(root, url):
    host = urlsplit(url).hostname
    with (root / f".download-{host}.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def fetch(directory, spec, previous):
    name = spec["name"]
    url = spec["url"]
    parsed = urlsplit(url)
    if Path(name).name != name or name.endswith(".part") or name in {"", ".", "..", "SOURCE.json", "LICENCE.txt"}:
        raise ValueError(f"Invalid archive name: {name}")
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        raise ValueError(f"Invalid public URL: {name}")
    destination = directory / name
    partial = destination.with_name(name + ".part")
    receipt = destination.with_name("." + name + ".receipt.json")
    check_space(directory)
    if receipt.exists():
        previous = json.loads(receipt.read_text(encoding="utf-8"))
        if not destination.exists() and partial.exists() and digest(partial) == previous["sha256"]:
            partial.replace(destination)
    if destination.exists():
        if previous is None or digest(destination) != previous["sha256"]:
            raise ValueError(f"Archive exists without matching provenance: {name}")
        verify_download(destination, spec)
        return previous
    expected_size = spec.get("size")
    if expected_size is not None and partial.exists() and partial.stat().st_size > expected_size:
        partial.rename(directory / f".{name}.rejected-{time.time_ns()}")
    if expected_size != (partial.stat().st_size if partial.exists() else 0):
        cmd = [
            "nice", "-n", "19", "ionice", "-c3", "curl", "-q", "--fail",
            "--silent", "--show-error", "--location", "--proto-redir", "=http,https",
            "--connect-timeout", "20", "--speed-limit", "1024", "--speed-time", "90",
            "--user-agent", BROWSER_AGENT,
            "--retry", "5", "--retry-max-time", "900",
            "--write-out", "%{http_code} %{content_type}\\n",
            "--continue-at", "-", "--output", str(partial), url,
        ]
        if spec.get("no_redirect"):
            cmd.remove("--location")
        with subprocess.Popen(cmd) as process:
            print(f"DOWNLOAD pid={process.pid} {directory.name}/{name}", flush=True)
            try:
                while process.poll() is None:
                    check_space(directory)
                    if expected_size is not None and partial.exists() and partial.stat().st_size > expected_size:
                        raise ValueError(f"Response exceeds publisher size: {name}")
                    time.sleep(3)
            finally:
                if process.poll() is None:
                    process.terminate()
            if process.wait():
                raise RuntimeError(f"curl exit {process.returncode}: {name}")
    try:
        verify_download(partial, spec)
    except ValueError:
        timestamp = time.time_ns()
        partial.rename(directory / f".{name}.rejected-{timestamp}")
        raise
    sha256 = digest(partial)
    info = {
        "name": name, "url": url, "bytes": partial.stat().st_size,
        "sha256": sha256, "download_date": datetime.now(timezone.utc).isoformat(),
        "publisher_checksums": {key: spec[key] for key in ("md5", "sha256") if key in spec},
    }
    write_json(receipt, info)
    partial.replace(destination)
    return info


def verify_download(path, spec):
    name = spec["name"]
    if spec.get("size") is not None and path.stat().st_size != spec["size"]:
        raise ValueError(f"Size mismatch: {name}")
    for algorithm in ("md5", "sha256"):
        if spec.get(algorithm) and digest(path, algorithm) != spec[algorithm]:
            raise ValueError(f"Publisher {algorithm.upper()} mismatch: {name}")
    if name.endswith(".zip") and not zipfile.is_zipfile(path):
        raise ValueError(f"Response is not a ZIP archive: {name}")
    if name.endswith((".tar", ".tar.gz")) and not tarfile.is_tarfile(path):
        raise ValueError(f"Response is not a tar archive: {name}")


def output_path(root, member):
    relative = PurePosixPath(member)
    if relative.is_absolute() or ".." in relative.parts or "\\" in member:
        raise ValueError(f"Unsafe archive path: {member}")
    return root.joinpath(*relative.parts)


def unpack(path, directory):
    last_check = 0

    def check_extraction_space():
        nonlocal last_check
        now = time.monotonic()
        if now - last_check >= 1:
            check_space(directory)
            last_check = now

    def excluded(target):
        return (
            target.suffix.lower() in {".ckpt", ".h5", ".onnx", ".pt", ".pth", ".safetensors"}
            or any(part.lower() in {"saved_model", ".git"}
                   for part in target.relative_to(directory).parts)
        )

    def copy(member, stream):
        target = output_path(directory, member)
        if excluded(target):
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as output:
            while chunk := stream.read(8 * 1024 * 1024):
                check_extraction_space()
                output.write(chunk)

    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                if stat.S_ISLNK(member.external_attr >> 16):
                    raise ValueError(f"Archive contains a symbolic link: {member.filename}")
                if not member.is_dir():
                    with archive.open(member) as stream:
                        copy(member.filename, stream)
    elif tarfile.is_tarfile(path):
        with tarfile.open(path) as archive:
            for member in archive:
                if member.isfile():
                    with archive.extractfile(member) as stream:
                        copy(member.name, stream)
                elif not member.isdir():
                    raise ValueError(f"Unsupported tar member: {member.name}")
    else:
        import libarchive

        with libarchive.file_reader(str(path)) as archive:
            for member in archive:
                if member.isreg and not member.linkpath:
                    target = output_path(directory, member.pathname)
                    if excluded(target):
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as output:
                        for block in member.get_blocks():
                            check_extraction_space()
                            output.write(block)
                elif not member.isdir:
                    raise ValueError(f"Unsupported archive member: {member.pathname}")


def collect(root, spec, catalog, lock_root=None):
    dataset_id = spec["id"]
    row = catalog[dataset_id]
    directory = root / "raw" / dataset_id
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".collect.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        collect_locked(root, directory, spec, row, lock_root or root)


def extract_once(archive, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return
    with tempfile.TemporaryDirectory(prefix=".extract-", dir=destination.parent) as stage:
        payload = Path(stage) / "payload"
        payload.mkdir()
        unpack(archive, payload)
        payload.rename(destination)


def extract_rar_volumes(first, destination):
    if destination.is_dir():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".extract-", dir=destination.parent) as stage:
        payload = Path(stage) / "payload"
        payload.mkdir()
        listing = subprocess.check_output(
            ["unrar", "lt", "-v", "-p-", str(first)], encoding="locale",
        )
        names = re.findall(r"^ +Name: (.+)$", listing, re.MULTILINE)
        kinds = re.findall(r"^ +Type: (.+)$", listing, re.MULTILINE)
        if not names or len(names) != len(kinds) or set(kinds) - {"File", "Directory"}:
            raise ValueError("Unsupported entry in multipart RAR")
        for name in names:
            output_path(payload, name.replace(chr(92), "/"))
        with subprocess.Popen(
            ["unrar", "x", "-o-", "-idq", "-p-", str(first), str(payload) + "/"],
        ) as process:
            while process.poll() is None:
                try:
                    check_space(payload)
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    continue
                except BaseException:
                    process.terminate()
                    raise
            if process.returncode:
                raise RuntimeError(f"unrar exit {process.returncode}: {first.name}")
        payload.rename(destination)


def collect_locked(root, directory, spec, row, lock_root):
    dataset_id = spec["id"]
    licence = spec.get("licence_statement", row["licence_as_stated"])
    licence_url = spec.get("licence_url", row["licence_text_url"])
    (directory / "LICENCE.txt").write_text(f"{licence}\n{licence_url}\n", encoding="utf-8")
    source_path = directory / "SOURCE.json"
    archives = json.loads(source_path.read_text(encoding="utf-8"))["archives"] if source_path.exists() else {}
    source = {
        "dataset_id": dataset_id, "official_url": row["official_url"],
        "licence_class": row["class"], "licence_statement": licence,
        "licence_evidence_url": licence_url, "licence_file": "LICENCE.txt",
        "catalogue_count": row["n_images"], "catalogue_labels": row.get("labels", row.get("label_types", "")),
        "archives": archives, "complete": False,
        "domain": row.get("domain", ""), "tier": row.get("category", ""),
    }
    write_json(source_path, source)
    failed = []
    for file in spec["files"]:
        name = file["name"]
        with host_slot(lock_root, file["url"]), download_slot(lock_root):
            try:
                if urlsplit(file["url"]).hostname == "zenodo.org":
                    time.sleep(10)
                archives[name] = fetch(directory, file, archives.get(name))
            except (ValueError, OSError, RuntimeError) as error:
                check_space(root)
                print(f"FAILED {dataset_id}/{name}: {error}", flush=True)
                failed.append(name)
                continue
        write_json(source_path, source)
        (directory / ("." + name + ".receipt.json")).unlink(missing_ok=True)
        if file.get("extract", True):
            extracted = root / "images" / dataset_id / name
            extract_once(directory / name, extracted)
            for nested_name in file.get("nested_archives", []):
                candidates = list(extracted.rglob(nested_name))
                if len(candidates) != 1:
                    raise ValueError(f"Expected a single nested archive: {nested_name}")
                nested = candidates[0]
                extract_once(nested, nested.with_name(nested.name + "-extracted"))
        print(f"READY {dataset_id}/{name} {archives[name]['bytes']}", flush=True)
    if failed:
        raise RuntimeError(f"{len(failed)}/{len(spec['files'])} downloads failed")
    if multipart := spec.get("multipart_rar"):
        if multipart not in archives:
            raise ValueError("Multipart RAR must name its first downloaded volume")
        extract_rar_volumes(directory / multipart, root / "images" / dataset_id / multipart)
    source["complete"] = True
    write_json(source_path, source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--catalogue", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--only", nargs="+", metavar="DATASET")
    parser.add_argument("--lock-root", type=Path, help="Share transfer locks with another corpus batch")
    parser.add_argument("--max-bytes", type=int, help="Require known file sizes and cap total archive bytes")
    options = parser.parse_args()
    catalogue = datasets(options.catalogue)
    plan = json.loads(options.manifest.read_text(encoding="utf-8"))
    ids = [record["id"] for record in plan]
    if len(ids) != len(set(ids)) or any(
        key not in catalogue or not re.fullmatch("[a-z0-9-]+", key) for key in ids
    ):
        parser.error("Manifest contains an excluded, unknown or repeated dataset")
    if options.only:
        if set(options.only) - set(ids):
            parser.error("--only contains an ID missing from the manifest")
        plan = [item for item in plan if item["id"] in options.only]
    if options.max_bytes is not None:
        sizes = [item.get("size") for record in plan for item in record["files"]]
        if any(type(size) is not int or size <= 0 for size in sizes) or sum(sizes) > options.max_bytes:
            parser.error("Manifest sizes are missing or exceed the archive byte budget")
    options.root.mkdir(parents=True, exist_ok=True)
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
        futures = {
            pool.submit(collect, options.root, spec, catalogue, options.lock_root): spec["id"]
            for spec in plan
        }
        for future in concurrent.futures.as_completed(futures):
            try:
                future.result()
            except Exception as error:
                print(f"FAILED {futures[future]}: {error}", flush=True)
                failed += 1
    print(f"Finished {len(plan) - failed}/{len(plan)} datasets", flush=True)
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())

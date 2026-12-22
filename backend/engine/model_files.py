"""The model files a session may load: read once, hashed, and loaded from those same bytes.

A session never opens a model file by its path here. It gets the bytes that were hashed, and an external tensor only
from the files listed below. So a file that is swapped, or swapped and put back, between the check and the load is
not used, and a file nobody hashed cannot be loaded at all: ONNX Runtime refuses a graph whose tensor is missing.

``fingerprint`` gives the same identity without loading anything, for a caller that notes a model now and asks later
whether it is still the same. Nothing outside the standard library is imported here at the top: the upgrade
comparison loads this file by itself, beside the code of an older release.
"""
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

# Pictures the engines draw into the model folder, one per inspected photo, and the compiled engines of an accelerated
# runtime. Never a model file.
OUTPUT_FOLDERS = ("patch-heatmaps", "heatmaps", ".acceleration-cache")
# A text reader without fitted weights is this file alone: where to read, the rules and the cutoffs.
READER = "recipe.json"
# Settings and stored scores that change what the model answers or where its verdict falls.
SETTINGS = (READER, "model_meta.json", "patchcore-input.json", "anomaly-results.json", "segmentation-results.json",
            "validation_scores.json", "validation-groups.json")
WEIGHTS = {".onnx", ".bin", ".xml", ".pt", ".pth", ".ckpt"}
# An external tensor names its file in the graph: StringStringEntryProto(key="location", value=<path>).
_LOCATION = re.compile(rb"\x0a\x08location\x12")
_names = {}
_digests = {}
_guard = threading.Lock()
# A file changed within this time is read again: its next change could carry the same change time.
SETTLED_NS = 5 * 10 ** 9


def external_names(graph):
    """The files an ONNX graph takes tensors from, as the graph writes them."""
    found = set()
    for match in _LOCATION.finditer(graph):
        at, size, shift = match.end(), 0, 0
        while at < len(graph) and shift < 35:
            byte = graph[at]
            at += 1
            size |= (byte & 127) << shift
            if byte < 128:
                break
            shift += 7
        try:
            name = graph[at:at + size].decode("utf-8")
        except UnicodeDecodeError:
            continue
        if name and len(name) < 1024:
            found.add(name)
    return found


def _external(path, data=None, digest=None):
    """``external_names`` of a file, scanned again after any write (a write always moves the change time)."""
    if digest is None:
        stat = path.stat()
        key = str(path), stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
    else:
        key = digest
    with _guard:
        if key in _names:
            return _names[key]
    names = external_names(path.read_bytes() if data is None else data)
    with _guard:
        if len(_names) > 512:
            _names.clear()
        _names[key] = names
    return names


def _inside(root, name):
    """The path of an external tensor file inside the model folder, or None."""
    if os.path.isabs(name):
        return None
    relative = os.path.normpath(name)
    return None if relative.startswith("..") else Path(root) / relative


def paths(root):
    """Every file under the model folder that a session or its verdict can read, whatever its name."""
    root = Path(root)
    found = set()
    for folder, folders, files in os.walk(root):
        for name in folders + files:
            path = Path(folder) / name
            if path.suffix in WEIGHTS or (path.parent == root and name in SETTINGS):
                found.add(path)
        if Path(folder) == root:
            folders[:] = [name for name in folders if name not in OUTPUT_FOLDERS]
    for graph in [path for path in found if path.suffix == ".onnx" and path.is_file() and not path.is_symlink()]:
        for name in _external(graph):
            path = _inside(root, name)
            if path is not None and os.path.lexists(path):
                found.add(path)
    return sorted(found)


class Held(type(Path())):
    """The path of a model file together with the bytes that were read and hashed. ``data`` is what a session loads."""
    data = None
    digests = None
    external = ()
    options = None  # the session options that carry the external tensors, shared by every runtime of one session


class failed:
    """A session that could not be opened. Every use repeats the reason: nothing is loaded later instead."""

    def __init__(self, error):
        self.__dict__["error"] = error

    def __getattr__(self, name):
        raise self.error


class ModelFiles:
    """The contents of one model folder at one moment. ``data`` holds what a session or a verdict reads."""

    def __init__(self, root, digests, data):
        self.root = Path(root)
        self.digests = digests
        self._data = data

    @property
    def digest(self):
        """The identity of the model: its files and their contents. None when the folder holds no model file."""
        return digest_of(self.digests)

    def __contains__(self, name):
        return name in self._data

    def json(self, name):
        return json.loads(self._data[name].decode("utf-8"))

    def held(self, name):
        if name not in self._data:
            raise ValueError("모델 파일을 찾을 수 없습니다.")
        path = Held(self.root / name)
        path.data = self._data[name]
        external = []
        for written in sorted(_external(path, path.data, self.digests[name])):
            inside = _inside(self.root, written)
            stored = None if inside is None else inside.relative_to(self.root).as_posix()
            if stored in self._data:
                external.append((written, self._data[stored]))
        path.external = external
        path.digests = self.digests
        return path

    def session(self, name, options=None):
        """Open now. A failure is kept and raised by the photo that uses the session, as a photo that failed."""
        from .inspection_session import session
        try:
            return session(self.held(name), options)
        except Exception as exc:  # ONNX Runtime raises several unrelated types
            return failed(exc)


def digest_of(digests):
    if not any(Path(name).suffix in WEIGHTS or name == READER for name in digests):
        return None
    return hashlib.sha256(json.dumps(digests, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _stamp(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def file_digest(path):
    """The SHA-256 of a file, read again only when the file may have changed.

    A write cannot leave the change time as it was, even when size and modification time are put back. Windows keeps
    no change time, so a file is always read there."""
    before = _stamp(path)
    settled = os.name != "nt" and 0 < before[4] < time.time_ns() - SETTLED_NS
    if settled:
        with _guard:
            kept = _digests.get(str(path))
        if kept and kept[0] == before:
            return kept[1]
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if settled and _stamp(path) == before:
        with _guard:
            if len(_digests) > 512:
                _digests.clear()
            _digests[str(path)] = before, digest
    return digest


def _files(root):
    """``paths`` without the folders among them. Raises ValueError for a symbolic link."""
    listed = paths(root)
    if any(path.is_symlink() for path in listed):
        raise ValueError("모델 폴더에 바로 가기 파일이 있습니다.")
    return [path for path in listed if not path.is_dir()]


def fingerprint(root):
    """The identity of the model in ``root`` as its files are now: equal to ``read(root).digest`` for the same files.

    None when it cannot be said: no model file, a symbolic link, an unreadable file, or files that are being replaced
    while they are read. None is never equal to anything, itself included, so compare with ``same``.

    The first call reads every file. Until a file changes, a later call asks only for the attributes of each. For
    judging use ``read``, which also gives the bytes that were hashed."""
    root = Path(root)
    try:
        listed = [(path, _stamp(path)) for path in _files(root)]
        digests = {path.relative_to(root).as_posix(): file_digest(path) for path, _ in listed}
        if [(path, _stamp(path)) for path in _files(root)] != listed:
            return None
    except (OSError, ValueError):
        return None
    return digest_of(digests)


def same(noted, current):
    """Whether two fingerprints name the same model. An unknown one is never the same."""
    return bool(noted) and noted == current


def read(root):
    """Read and hash. A symbolic link is never followed: it could lead to bytes outside the model folder."""
    root = Path(root)
    digests, data = {}, {}
    listed = _files(root)
    external = {path for graph in listed if graph.suffix == ".onnx" and graph.is_file() and not graph.is_symlink()
                for path in (_inside(root, name) for name in _external(graph)) if path is not None}
    for path in listed:
        name = path.relative_to(root).as_posix()
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            if path.suffix in (".onnx", ".json") or path in external:
                data[name] = stream.read()
                digests[name] = hashlib.sha256(data[name]).hexdigest()
            else:
                digests[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return ModelFiles(root, digests, data)


def bind(runtime, files):
    """Open every session of ``runtime`` from ``files`` now, in place of anything it read by itself."""
    load = getattr(runtime, "load_files", None)
    if load is not None:
        load(files)
    return runtime


def require_open(runtime):
    """Raise the reason when a session of a bound runtime could not be opened."""
    for value in vars(runtime).values() if runtime is not None and hasattr(runtime, "__dict__") else ():
        if isinstance(value, failed):
            raise value.error

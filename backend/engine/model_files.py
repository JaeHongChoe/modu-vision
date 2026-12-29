"""The model files a session may load: read once, hashed, and loaded from those same bytes.

A session never opens a model file by its path here. It gets the bytes that were hashed, and an external tensor only
from the files listed below. So a file that is swapped, or swapped and put back, between the check and the load is
not used, and a file nobody hashed cannot be loaded at all: ONNX Runtime refuses a graph whose tensor is missing.

``fingerprint`` gives the same identity without loading anything, for a caller that notes a model now and asks later
whether it is still the same. Nothing outside the standard library is imported here at the top: the upgrade
comparison loads this file by itself, beside the code of an older release.

An answer rests on one read. ``using(files)`` puts it in force for a photo or a request: whatever then asks for a
settings file or a stored score of this model (``stored``) gets the bytes that were hashed, never the folder.
"""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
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
            "validation_scores.json", "validation-groups.json", "detection_evaluation.json")
# The model file of the earlier classification format. It is judged from its bytes as well, so they are kept.
CHECKPOINT = "best_model.pt"
WEIGHTS = {".onnx", ".bin", ".xml", ".pt", ".pth", ".ckpt"}
# An external tensor names its file in the graph: StringStringEntryProto(key="location", value=<path>).
_LOCATION = re.compile(rb"\x0a\x08location\x12")
_names = {}
_digests = OrderedDict()
DIGEST_LIMIT = 1024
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
        _names[key] = names
        if len(_names) > DIGEST_LIMIT:
            del _names[next(iter(_names))]
    return names


def is_setting(parts):
    """Whether ``projects/<project>/<parts>`` is a settings file of a model's identity. A move of the data folder leaves
    it byte for byte as it is, with the paths it holds: they say where the model was trained, and no engine follows
    them."""
    return len(parts) == 3 and parts[0] == "models" and parts[2] in SETTINGS


def _inside(root, name):
    """The path of an external tensor file inside the model folder, or None."""
    if os.path.isabs(name):
        return None
    relative = os.path.normpath(name)
    return None if relative.startswith("..") else Path(root) / relative


def paths(root, *, unscanned=None):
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
        if unscanned is None:
            names = _external(graph)
        else:
            # A list must never open a graph, even just for the names of its external tensors.
            key = (str(graph), *_stamp(graph))
            with _guard:
                names = _names.get(key)
            if names is None:
                unscanned.add(graph)
                continue
        for name in names:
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

    def graphs(self):
        """The bytes of every ONNX graph of the folder."""
        return [data for name, data in self._data.items() if name.endswith(".onnx")]

    def json(self, name):
        return json.loads(self._data[name].decode("utf-8"))

    def held(self, name):
        if name not in self._data:
            raise ValueError("모델 파일을 찾을 수 없습니다.")
        path = Held(self.root / name)
        path.data = self._data[name]
        path.digests = self.digests
        if path.suffix != ".onnx":
            return path
        external = []
        for written in sorted(_external(path, path.data, self.digests[name])):
            inside = _inside(self.root, written)
            stored = None if inside is None else inside.relative_to(self.root).as_posix()
            if stored in self._data:
                external.append((written, self._data[stored]))
        path.external = external
        return path

    def session(self, name, options=None):
        """Open now. A failure is kept and raised by the photo that uses the session, as a photo that failed."""
        from .inspection_session import session
        try:
            return session(self.held(name), options)
        except Exception as exc:  # ONNX Runtime raises several unrelated types
            return failed(exc)


_in_force = ContextVar("model_files_in_force", default=None)


@contextmanager
def using(files):
    """Judge from ``files`` inside this block. None changes nothing: what is in force stays in force."""
    if files is None:
        yield
        return
    token = _in_force.set(files)
    try:
        yield
    finally:
        _in_force.reset(token)


def bundle(root):
    """The files in force, when they are those of the model in ``root``. None: nothing was read for this answer."""
    files = _in_force.get()
    if files is None or not (files.root == Path(root) or os.path.realpath(files.root) == os.path.realpath(root)):
        return None
    return files


def stored(path):
    """The text of a settings file or stored scores: from the files in force, otherwise from the folder.
    None when there is no such file. A symbolic link is not followed."""
    path = Path(path)
    files = bundle(path.parent)
    if files is not None:
        return files._data[path.name].decode("utf-8") if path.name in files else None
    if path.is_symlink() or not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def settings(path):
    """The contents of a settings file (``stored``). Raises FileNotFoundError when there is none."""
    text = stored(path)
    if text is None:
        raise FileNotFoundError(str(path))
    return json.loads(text)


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
    if found := kept_digest(path):
        return found
    before = _stamp(path)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    _keep(path, before, digest)
    return digest


def _settled(stamp):
    return os.name != "nt" and 0 < stamp[4] < time.time_ns() - SETTLED_NS


def _keep(path, before, digest):
    if _settled(before) and _stamp(path) == before:
        with _guard:
            _digests[str(path)] = before, digest
            _digests.move_to_end(str(path))
            while len(_digests) > DIGEST_LIMIT:
                _digests.popitem(last=False)


def kept_digest(path):
    """The digest ``file_digest`` would give without reading the file, or None when it has to be read."""
    stamp = _stamp(path)
    with _guard:
        found = _digests.get(str(path))
    return found[1] if found and found[0] == stamp and _settled(stamp) else None


def contents(path):
    """(bytes, SHA-256) of a file from one read. ``file_digest`` of the same file then needs no second one."""
    before = _stamp(path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    _keep(path, before, digest)
    return data, digest


def linked(root, path):
    """Whether ``path`` or a folder between it and ``root`` is a symbolic link. The model folder itself may be one."""
    root, path = Path(root), Path(path)
    return any((root / part).is_symlink() for part in (path.relative_to(root), *path.relative_to(root).parents[:-1]))


class Linked(ValueError):
    """A symbolic link among the files of a model. What it says is a sentence for people."""


def _files(root):
    """``paths`` without the folders among them. Raises ``Linked`` for a symbolic link, also one on the way to a file:
    a graph may name a tensor in a folder that leads out of the model folder."""
    listed = paths(root)
    if any(linked(root, path) for path in listed):
        raise Linked("모델 폴더에 바로 가기 파일이 있습니다.")
    return [path for path in listed if not path.is_dir()]


def fingerprint(root):
    """The identity of the model in ``root`` as its files are now: equal to ``read(root).digest`` for the same files.

    None when it cannot be said: no model file, a symbolic link, an unreadable file, or files that are being replaced
    while they are read. None is never equal to anything, itself included, so compare with ``same``.

    The first call reads every file. Until a file changes, a later call asks only for the attributes of each. For
    judging use ``read``, which also gives the bytes that were hashed."""
    found = digests(root)
    return None if found is None else digest_of(found)


def digests(root):
    """The digest of each file that ``fingerprint`` is made of, or None when it cannot be said."""
    root = Path(root)
    try:
        listed = [(path, _stamp(path)) for path in _files(root)]
        found = {path.relative_to(root).as_posix(): file_digest(path) for path, _ in listed}
        if [(path, _stamp(path)) for path in _files(root)] != listed:
            return None
    except (OSError, ValueError):
        return None
    return found


# Beside an evaluation that is kept in the model folder: the digest of every file of the model that it measured.
MEASURED = "evaluation-files.json"


def changed_during_evaluation():
    from backend.api.v2.errors import ApiV2Error
    return ApiV2Error(409, "evaluation_files_changed",
                      "평가 중 모델 파일이 바뀌어 결과를 저장하지 않았습니다. 파일을 확인한 뒤 다시 평가하십시오.")


@contextmanager
def measuring(root, evidence, *, adds=False):
    """Around an evaluation that writes ``evidence`` into the model folder: write beside it which files it measured.

    They are read before and after. An evaluation during which a file changed is refused, or names no file: ``agree`` is
    then never true for it. ``adds``: it adds its answers to ``evidence`` as it is, and the same holds if those answers were
    made with other files. One that writes ``evidence`` anew says nothing about the answers it replaces, so whatever files
    those were made with, also if nobody knows, it is compared with itself alone and has its own record. Where another
    stored evaluation stays beside it, the one record is about both, and it counts as one that adds. The block calls what it is given once its evaluation
    is written. One that was stopped or is not kept does not, and leaves the record as it was."""
    root = Path(root)

    def model():
        found = digests(root)
        return None if found is None else {name: digest for name, digest in found.items() if name != evidence}

    adds = adds or any(name != evidence and (root / name).exists() for name in (*EVIDENCE.values(), PATCH_EVIDENCE))
    before, earlier, written = model(), measured(root) if adds else None, []
    def publish(write=None):
        # Check before replacing even a partial validation record. Older callers that
        # already wrote their result still get an untrusted receipt on a mismatch.
        if write is not None:
            if not before or model() != before or (earlier is not None and not agree(
                    {name: digest for name, digest in earlier.items() if name != evidence}, before)):
                raise changed_during_evaluation()
            write()
        written.append(True)

    yield publish
    if not written:
        return
    final = digests(root)
    steady = before is not None and final and {k: v for k, v in final.items() if k != evidence} == before
    if steady and earlier is not None:
        steady = agree({name: digest for name, digest in earlier.items() if name != evidence}, before)
    (root / MEASURED).write_text(json.dumps(dict(files=final if steady else {})), encoding="utf-8")


def measured(root):
    """What ``measuring`` wrote, or None where it wrote nothing. What cannot be read names no file."""
    path = Path(root) / MEASURED
    if path.is_symlink():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))["files"]
        return found if isinstance(found, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        return {}


# The stored evaluation that decides where a verdict falls, one file for each kind of model. Older models get it on
# first use, so it may be added to a model whose files were noted before.
EVIDENCE = {"anomaly": "anomaly-results.json", "segmentation": "segmentation-results.json",
            "detection": "detection_evaluation.json"}
PATCH_EVIDENCE = "patch-results.json"


def agree(noted, present):
    """Whether the files that were noted are the files that are there now. Only an evaluation may have been added."""
    return bool(noted and present and all(present.get(name) == digest for name, digest in noted.items())
                and set(present) - set(noted) <= set(EVIDENCE.values()))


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
    names = {path.relative_to(root).as_posix() for path in listed}
    earlier = CHECKPOINT if not names & {"classifier.onnx", "patch.onnx"} else None
    for path in listed:
        name = path.relative_to(root).as_posix()
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            if path.suffix in (".onnx", ".json") or path in external or name == earlier:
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
        runtime.files = files
    return runtime


def require_open(runtime):
    """Raise the reason when a session of a bound runtime could not be opened."""
    for value in vars(runtime).values() if runtime is not None and hasattr(runtime, "__dict__") else ():
        if isinstance(value, failed):
            raise value.error

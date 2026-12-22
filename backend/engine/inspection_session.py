"""Portable inference on CPU, the administrator's training-excluded inspection GPU, or an accelerated runtime.

The reference runtime is what the product always used: ONNX Runtime on the CPU, or the CUDA execution provider of
the inspection GPU named by MODU_PATCH_ORT_DEVICE. An accelerated runtime (TensorRT or OpenVINO) is used for a model
only while an applied record (``acceleration.json`` next to the graph) still matches the graph files, the runtime
versions, the device and the verdict criterion that the equivalence check compared. Any mismatch, an initialisation
failure or an error during a run sends the photo through the reference runtime instead. The record is written by
``backend/api/v2/acceleration.py`` only after the model's own evaluation photos showed that no verdict became more
lenient on the accelerated runtime.
"""
from collections import Counter, defaultdict
import contextlib
import contextvars
import functools
import hashlib
import json
import locale
import logging
import os
from pathlib import Path, PurePosixPath
import platform
import threading
import time
import weakref

RECORD = "acceleration.json"
CACHE = ".acceleration-cache"
RUNTIMES = {"tensorrt": "TensorrtExecutionProvider", "openvino": "OpenVINOExecutionProvider"}
# Distributions whose versions bind an applied record; any change sends photos back to the reference runtime.
DISTRIBUTIONS = ("onnxruntime", "onnxruntime-gpu", "onnxruntime-openvino", "openvino", "tensorrt", "tensorrt-cu12",
                 "tensorrt-cu13", "tensorrt-cu12-libs", "tensorrt-cu13-libs")
_forced = contextvars.ContextVar("modu_forced_runtime", default=None)
_ledger = contextvars.ContextVar("modu_runtime_ledger", default=None)
# Callables (root, record) -> reason or None, registered by the API layer (verdict criterion).
validators = []
_live = weakref.WeakSet()
_usage = defaultdict(Counter)
_fallbacks = {}
_hashes = {}
_guard = threading.Lock()
log = logging.getLogger(__name__)


class Unavailable(Exception):
    """The requested accelerated runtime cannot run this graph here; ``code`` is shown to the operator."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def session(path, options=None):
    """``path`` may be a ``model_files.Held``: its bytes are loaded then, and the file is not opened again."""
    return Session(path if isinstance(path, Path) else Path(path), options)


def _source(path, options):
    """What ONNX Runtime loads: the bytes that were hashed where the caller holds them, else the file."""
    data = getattr(path, "data", None)
    if data is None:
        return str(path), options
    if path.external:
        if path.options is None:
            import onnxruntime as ort
            path.options = options or ort.SessionOptions()
            names, tensors = zip(*path.external)
            path.options.add_external_initializers_from_files_in_memory(
                list(names), list(tensors), [len(raw) for raw in tensors])
        options = path.options
    return data, options


def _reference(path, options):
    import onnxruntime as ort
    device = os.getenv("MODU_PATCH_ORT_DEVICE", "cpu")
    source, options = _source(path, options)
    if device == "cpu":
        return ort.InferenceSession(source, options, providers=["CPUExecutionProvider"])
    kind, _, index = device.partition(":")
    if kind != "cuda" or not index.isdecimal() or "CUDAExecutionProvider" not in ort.get_available_providers():
        raise ValueError("설정한 검사 전용 GPU를 사용할 수 없습니다.")
    _preload_cuda()
    engine = ort.InferenceSession(source, options, providers=[
        ("CUDAExecutionProvider", {"device_id":int(index), "gpu_mem_limit":2 * 1024**3}),
        "CPUExecutionProvider"])
    if "CUDAExecutionProvider" not in engine.get_providers():
        raise RuntimeError("검사 GPU 초기화에 실패했습니다.")
    return engine


@functools.cache
def _preload_cuda():
    """onnxruntime-gpu loads the CUDA 12 / cuDNN 9 libraries of its pip packages only after preload_dlls();
    without it the session silently runs on the CPU and the check below refuses it."""
    from backend.inspection_device import preload
    preload()


def reference_name():
    """The reference runtime of this server: ``cpu`` or ``cuda:N``."""
    return os.getenv("MODU_PATCH_ORT_DEVICE", "cpu")


def gpu_index():
    kind, _, index = reference_name().partition(":")
    return int(index) if kind == "cuda" and index.isdecimal() else None


def ort_version() -> str:
    """CPU and GPU installations provide the same module under different distribution names."""
    import onnxruntime as ort
    return ort.__version__


def versions():
    from importlib.metadata import PackageNotFoundError, version
    found = {"onnxruntime-module": ort_version()}
    for name in DISTRIBUTIONS:
        try:
            found[name] = version(name)
        except PackageNotFoundError:
            pass
    return found


@functools.cache
def _cpu_name():
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def _physical(index):
    """nvidia-smi ignores CUDA_VISIBLE_DEVICES; map the logical CUDA index to the physical index or UUID."""
    visible = [v.strip() for v in os.getenv("CUDA_VISIBLE_DEVICES", "").split(",") if v.strip()]
    return visible[index] if index < len(visible) else str(index)


@functools.cache
def _gpu_name(index):
    import subprocess
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,uuid", "--format=csv,noheader", "-i", _physical(index)],
                             capture_output=True, encoding=locale.getpreferredencoding(False), errors="replace",
                             timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    name, _, uuid = out.partition(",")
    return {"name": name.strip(), "uuid": uuid.strip()} if name else None


def device(runtime):
    """What an applied record is bound to: the processor that runs the accelerated graph."""
    if runtime == "tensorrt":
        index = gpu_index()
        gpu = _gpu_name(index) if index is not None else None
        return {"kind": "gpu", "index": index, "name": gpu and gpu["name"], "uuid": gpu and gpu["uuid"]}
    return {"kind": "cpu", "name": _cpu_name(), "cores": os.cpu_count()}


def reference_device():
    index = gpu_index()
    if index is None:
        return {"kind": "cpu", "name": _cpu_name(), "cores": os.cpu_count()}
    gpu = _gpu_name(index)
    return {"kind": "gpu", "index": index, "name": gpu and gpu["name"], "uuid": gpu and gpu["uuid"]}


@functools.cache
def _tensorrt_libraries():
    """TensorRT itself: the tensorrt-cu12-libs wheel (deploy/install-runtime tensorrt) or a system library."""
    import ctypes
    import importlib.util
    if importlib.util.find_spec("tensorrt_libs") is not None:
        return True
    try:
        ctypes.CDLL("libnvinfer.so.10")
    except OSError:
        return False
    return True


def availability(runtime):
    """None when this server can try the runtime, otherwise a reason code (not installed, no inspection GPU)."""
    import onnxruntime as ort
    if runtime not in RUNTIMES:
        return "unknown_runtime"
    if RUNTIMES[runtime] not in ort.get_available_providers():
        return "not_installed"
    if runtime == "tensorrt" and not _tensorrt_libraries():
        return "not_installed"  # the GPU build always lists the provider; the libraries come separately
    if runtime == "tensorrt" and gpu_index() is None:
        return "no_inspection_gpu"
    return None


def _providers(runtime, root):
    if runtime == "openvino":
        # FP32 keeps the numerics of the reference graph; no compiled-model cache inside the model folder.
        return [("OpenVINOExecutionProvider", {"device_type": "CPU", "precision": "FP32"}), "CPUExecutionProvider"]
    index = gpu_index()
    cache = root / CACHE / "tensorrt"
    cache.mkdir(parents=True, exist_ok=True)
    return [("TensorrtExecutionProvider", {"device_id": index, "trt_fp16_enable": False, "trt_int8_enable": False,
                                           "trt_engine_cache_enable": True, "trt_engine_cache_path": str(cache)}),
            ("CUDAExecutionProvider", {"device_id": index, "gpu_mem_limit": 2 * 1024**3}), "CPUExecutionProvider"]


def open_accelerated(path, options, runtime):
    import onnxruntime as ort
    reason = availability(runtime)
    if reason:
        raise Unavailable(reason)
    if runtime == "tensorrt":
        _preload_cuda()
    try:
        source, options = _source(path, options)
        engine = ort.InferenceSession(source, options, providers=_providers(runtime, Path(path).parent))
    except Exception as exc:  # ONNX Runtime raises several unrelated types for provider failures.
        raise Unavailable("initialisation_failed", str(exc)[:300]) from exc
    if engine.get_providers()[0] != RUNTIMES[runtime]:
        # ONNX Runtime silently falls back to the CPU when the provider library cannot be loaded.
        raise Unavailable("initialisation_failed", "provider fell back to " + ",".join(engine.get_providers()))
    engine.disable_fallback()
    return engine


def sha256(path):
    path = Path(path)
    stat = path.stat()
    # The change time moves on every write and cannot be set back, unlike the modification time.
    key = (str(path), stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
    with _guard:
        if key in _hashes:
            return _hashes[key]
    with path.open("rb") as stream:
        value = hashlib.file_digest(stream, "sha256").hexdigest()
    with _guard:
        _hashes[key] = value
    return value


def read_record(root):
    path = Path(root) / RECORD
    if path.is_symlink() or not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"invalid": True}
    return record if isinstance(record, dict) else {"invalid": True}


def _member(root, name):
    """A file of the model folder named by a record; never a link and never outside the folder."""
    parts = PurePosixPath(name).parts
    if not parts or PurePosixPath(name).is_absolute() or ".." in parts:
        return None
    path = Path(root)
    for part in parts:
        path = path / part
        if path.is_symlink():
            return None
    return path


# The recipe of the training run: an approval names it, but no session and no verdict reads it.
RECIPE = "getitune-input.json"


def loaded_names(root):
    from .model_files import paths
    return [path.relative_to(root).as_posix() for path in paths(root)
            if path.is_symlink() or path.is_file()]


def record_problem(root, record, graph=None):
    """Why an applied record does not hold now (a reason code), or None when photos may use it."""
    if not record or record.get("invalid"):
        return "record_unreadable"
    runtime = record.get("runtime")
    if runtime not in RUNTIMES:
        return "record_unreadable"
    files = record.get("files") or {}
    if graph is not None and graph.name not in files:
        return "graph_not_checked"
    # An approval names every file the graph and the verdict read. One recorded without the complete list (an earlier
    # version) is not valid: it has to be given again.
    named = set(files) - {RECIPE}
    held = getattr(graph, "digests", None)
    if held is not None:
        # The session runs these bytes. What the folder holds by now does not matter to the route.
        if named != set(held) or any(held[name] != files[name] for name in named):
            return "model_files_changed"
    else:
        for name, digest in files.items():
            path = _member(root, name)
            if path is None or not path.is_file() or sha256(path) != digest:
                return "model_files_changed"
        if named != set(loaded_names(root)):
            return "model_files_changed"
    if record.get("versions") != versions():
        return "runtime_version_changed"
    if record.get("device") != device(runtime):
        return "device_changed"
    reason = availability(runtime)
    if reason:
        return reason
    return _criterion_problem(root, record)


def _criterion_problem(root, record):
    for check in validators:
        reason = check(Path(root), record)
        if reason:
            return reason
    return None


@contextlib.contextmanager
def forced(runtime):
    """Run every session in this context on ``runtime`` (``reference`` or a key of RUNTIMES) and count the runs.

    The equivalence check uses it; a session that cannot open the runtime raises Unavailable instead of falling
    back, and the returned Counter lets the caller prove every run of the pass used the forced runtime."""
    ledger = Counter()
    token, mark = _forced.set(runtime), _ledger.set(ledger)
    try:
        yield ledger
    finally:
        _forced.reset(token)
        _ledger.reset(mark)


def usage(root):
    """Runs per runtime and the last fallback of one model folder since this process started."""
    root = str(Path(root).resolve())
    with _guard:
        return dict(_usage.get(root, {})), _fallbacks.get(root)


def release(root=None, keep=None):
    """Close accelerated sessions the check opened, keeping ``keep`` (the applied runtime) for ``root``."""
    for live in list(_live):
        if root is None or live.root == Path(root).resolve():
            live.close(keep)


class Session:
    """An ONNX Runtime session that chooses its runtime at every run (see the module docstring)."""

    def __init__(self, path, options):
        self.path = path
        self.root = path.parent.resolve()
        self.options = options
        self._sessions = {"reference": _reference(path, options)}
        self._lock = threading.Lock()
        self._checked = None
        _live.add(self)

    def __getattr__(self, name):
        # get_inputs, get_outputs and other metadata are identical on every runtime.
        return getattr(self._sessions["reference"], name)

    def _applied(self):
        record = read_record(self.root)
        if record is None:
            return None, None
        # The record itself is the key, never the times of its file. The versions, the device and the files are
        # compared again every second, the criterion and the later checks for every photo.
        key = json.dumps(record, sort_keys=True), int(time.monotonic())
        if self._checked and self._checked[0] == key:
            # An operator can change a cutoff between two photos within the graph cache interval.
            selected, problem = self._checked[1]
            if selected:
                problem = _criterion_problem(self.root, record)
            return (None, problem) if problem else (selected, None)
        problem = record_problem(self.root, record, self.path)
        result = (None, problem) if problem else (record["runtime"], None)
        self._checked = (key, result)
        return result

    def _open(self, runtime):
        with self._lock:
            if runtime not in self._sessions:
                self._sessions[runtime] = open_accelerated(self.path, self.options, runtime)
            return self._sessions[runtime]

    def _fallback(self, reason):
        with _guard:
            _fallbacks[str(self.root)] = {"reason": reason, "at": time.time()}

    def run(self, *args, **kwargs):
        forced_runtime = _forced.get()
        if forced_runtime:
            ledger = _ledger.get()
            try:
                engine = self._sessions["reference"] if forced_runtime == "reference" else self._open(forced_runtime)
            except Unavailable as exc:
                if ledger is not None:
                    ledger[("unavailable", exc.code)] += 1
                raise
            started = time.perf_counter()
            output = engine.run(*args, **kwargs)
            if ledger is not None:
                ledger[("run", self.path.name, forced_runtime)] += 1
                ledger[("ms", forced_runtime)] += (time.perf_counter() - started) * 1000
            return output
        runtime, problem = self._applied()
        if problem:
            self._fallback(problem)
        if runtime:
            try:
                output = self._open(runtime).run(*args, **kwargs)
            except Unavailable as exc:
                log.warning("Accelerated runtime %s unavailable for %s: %s", runtime, self.path, exc)
                self._fallback(exc.code)
            except Exception:
                log.exception("Accelerated runtime %s failed for %s; using the reference runtime", runtime, self.path)
                self._fallback("run_failed")
            else:
                with _guard:
                    _usage[str(self.root)][runtime] += 1
                return output
        output = self._sessions["reference"].run(*args, **kwargs)
        with _guard:
            _usage[str(self.root)]["reference"] += 1
        return output

    def close(self, keep=None):
        with self._lock:
            for name in [n for n in self._sessions if n not in ("reference", keep)]:
                del self._sessions[name]

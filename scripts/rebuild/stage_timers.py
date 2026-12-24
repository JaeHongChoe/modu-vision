"""Per-stage wall time inside one server process, for scripts/rebuild/measure_inspection_throughput.py.

Wraps named functions of the inspection paths in place (nothing in the product imports this module). Each call
records its inclusive and exclusive time (exclusive = minus the wrapped calls it made on the same thread), so the
exclusive times of one request add up to its handler time. Lock waits and SQLite commits are recorded as their own
stages. Measurement only: the wrappers change no argument or result.
"""
from __future__ import annotations

import contextlib
import functools
import importlib
import sqlite3
import threading
import time

_local = threading.local()
_guard = threading.Lock()
_published_results = {}
records: list[tuple[str, float, float, float]] = []  # stage, exclusive s, inclusive s, end (perf_counter)

# (module, attribute or Class.method, stage). Stages group into the breakdown the report shows.
TARGETS = [
    # receiving and intake
    ("backend.api.v2.watch", "scan", "watch_scan"),
    ("backend.api.v2.watch", "snapshot", "intake_read_verify"),
    ("backend.api.v2.inspection", "stage_run", "upload_staging"),
    ("backend.api.v2.inspection", "_receive_folder", "folder_receive"),
    ("backend.api.v2.line_keys", "authorize", "line_key_check"),
    ("backend.api.v2.line_keys", "record_photo", "line_key_activity"),
    ("backend.api.v2.line_inference", "infer", "line_handler"),
    ("backend.api.v2.line_inference", "evaluate", "line_evaluate"),
    ("backend.api.v2.line_inference", "record_line", "line_record"),
    # model load or cache
    ("backend.api.v2.inspection", "load_watch_model", "model_load"),
    ("backend.api.v2.line_inference", "prepare_line_model", "model_cache_lookup"),
    ("backend.api.v2.inspection", "freeze_policy", "policy_freeze"),
    ("backend.engine.patch_runtime", "load", "model_load"),
    ("backend.engine.getitune_runtime", "classifier", "model_load"),
    ("backend.engine.getitune_detection", "Detector.__init__", "model_load"),
    ("backend.engine.segmentation_runtime", "Segmenter.__init__", "model_load"),
    ("backend.engine.patchcore_runtime", "session", "model_load"),
    ("backend.engine.inspection_session", "_reference", "onnx_session_create"),
    # decode and preprocessing
    ("backend.api.v2.routes", "require_original_bytes", "decode_original_check"),
    ("backend.api.v2.inspection_region", "prepare", "region_prepare"),
    ("backend.api.v2.routes", "_predict", "predict_wrapper"),
    ("backend.api.v2.routes", "_predict_model", "predict_decode_and_rules"),
    ("backend.engine.getitune_portable", "classify", "preprocess_postprocess"),
    ("backend.engine.getitune_detection", "Detector.predict", "preprocess_postprocess"),
    ("backend.api.v2.segmentation", "predict", "preprocess_postprocess"),
    ("backend.engine.patch_runtime", "Runtime.predict", "preprocess_postprocess"),
    ("backend.api.v2.routes", "_anomaly_predict", "preprocess_postprocess"),
    ("backend.engine.patchcore_runtime", "evaluate", "preprocess_postprocess"),
    # inference
    ("backend.engine.inspection_session", "Session.run", "inference"),
    # post-processing
    ("backend.api.v2.inspection_region", "finish", "region_finish"),
    ("backend.engine.patch_runtime", "save_overlay", "overlay_write"),
    ("backend.engine.patchcore_runtime", "save_overlay", "overlay_write"),
    ("backend.api.v2.image_cache", "write", "overlay_write"),
    ("backend.api.v2.image_cache", "save_mask", "overlay_write"),
    ("backend.api.v2.image_cache", "save_encoded_mask", "overlay_write"),
    ("backend.api.v2.explanations", "inspection_grid", "classification_cam"),
    ("backend.api.v2.inspection_evidence", "pixel_identity", "evidence_decode_hash"),
    ("backend.api.v2.inspection_evidence", "evidence", "evidence_fields"),
    ("backend.api.v2.inspection_evidence", "history", "history_read"),
    ("backend.api.v2.drift", "measurement", "input_stats_decode"),
    # decision derivation and recording (read only here; another change owns these)
    ("backend.api.v2.carried", "standing", "decision_lookup"),
    ("backend.api.v2.designation", "stored_pass_facts", "pass_criterion"),
    ("backend.api.v2.designation", "pass_criterion", "pass_criterion"),
    ("backend.api.v2.decision_records", "run_record", "decision_record"),
    ("backend.api.v2.decision_records", "begin_run_write", "decision_record"),
    ("backend.api.v2.store", "metadata", "project_state_read"),
    ("backend.api.v2.store", "read_state", "project_state_read"),
    # file copies
    ("backend.api.v2.inspection", "copy_watch_results", "copy_out"),
    ("backend.api.v2.inspection", "sorted_copy", "copy_out"),
    # finer detail inside the stages above
    ("backend.api.v2.routes", "_model", "model_check"),
    ("backend.api.v2.routes", "require_model_kind", "model_check"),
    ("backend.api.v2.routes", "_field_policy", "field_policy"),
    ("backend.api.v2.routes", "_anomaly_data", "model_facts"),
    ("backend.api.v2.segmentation", "results", "model_facts"),
    ("backend.engine.getitune_detection", "Detector.saved_evaluation", "model_facts"),
    ("backend.api.v2.localization_gate", "policy", "model_facts"),
    ("backend.api.v2.anomaly", "capture_fault", "capture_fault_check"),
    ("PIL.ImageFile", "ImageFile.load", "image_decode"),
    ("PIL.ImageFile", "ImageFile.verify", "image_verify"),
    ("PIL.JpegImagePlugin", "JpegImageFile.load_read", "image_decode"),
    ("backend.api.v2.inspection", "_stage_photos", "upload_staging"),
    ("backend.api.v2.inspection", "run_policy", "policy_freeze"),
    ("backend.api.v2.inspection_counts", "ensure", "run_bookkeeping"),
    ("backend.api.v2.carried", "ensure", "run_bookkeeping"),
    ("backend.api.v2.decision_records", "attach", "decision_record"),
    ("backend.api.v2.calibration", "hold_reject", "decision_rules"),
    ("backend.api.v2.inspection_region", "run_held", "decision_rules"),
    ("backend.api.v2.designation", "reentry_at", "decision_rules"),
    ("backend.api.v2.field_evidence", "excluded_inputs", "decision_rules"),
    ("backend.api.v2.line_keys", "set_error", "line_key_activity"),
    # the worker itself (exclusive = loop, SQLite statements, JSON)
    ("backend.api.v2.inspection", "work", "worker_other"),
]


def record(stage, exclusive, inclusive, end):
    with _guard:
        records.append((stage, exclusive, inclusive, end))


def _stack():
    stack = getattr(_local, "stack", None)
    if stack is None:
        stack = _local.stack = []
        _local.names = []
    return stack


def _caller():
    _stack()
    return _local.names[-1] if _local.names else "outside"


def _charge_parent(seconds):
    stack = _stack()
    if stack:
        stack[-1] += seconds


def wrap(fn, stage):
    if getattr(fn, "__stage__", None):
        return fn

    @functools.wraps(fn)
    def inner(*args, **kwargs):
        stack = _stack()
        stack.append(0.0)
        _local.names.append(stage)
        start = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - start
            _local.names.pop()
            children = stack.pop()
            if stack:
                stack[-1] += elapsed
            record(stage, elapsed - children, elapsed, start + elapsed)

    inner.__stage__ = stage
    return inner


class TimedLock:
    """A project lock whose acquisition wait is its own stage."""

    def __init__(self, lock):
        self._lock = lock

    def __enter__(self):
        start = time.perf_counter()
        self._lock.acquire()
        waited = time.perf_counter() - start
        _charge_parent(waited)
        record("lock_wait@" + _caller(), waited, waited, start + waited)
        return self

    def __exit__(self, *exc):
        self._lock.release()
        return False

    def __getattr__(self, name):
        return getattr(self._lock, name)


class TimedConnection(sqlite3.Connection):
    pending_result = None

    def rollback(self):
        self.pending_result = None
        return super().rollback()

    def commit(self):
        if not self.in_transaction:
            return super().commit()
        with self._commit_timer():
            return super().commit()

    def __exit__(self, kind, value, traceback):
        if kind is not None or not self.in_transaction:
            self.pending_result = None
            return super().__exit__(kind, value, traceback)
        with self._commit_timer():
            return super().__exit__(kind, value, traceback)

    @contextlib.contextmanager
    def _commit_timer(self):
        # Only completed transactions. This is not a count of physical disk syncs.
        start = time.perf_counter()
        pending, self.pending_result = self.pending_result, None
        yield
        elapsed = time.perf_counter() - start
        if pending is not None:
            with _guard:
                _published_results.setdefault(pending, start + elapsed)
        _charge_parent(elapsed)
        record("commit@" + _caller(), elapsed, elapsed, start + elapsed)


class _Sqlite:
    """The sqlite3 module as one product module sees it, with timed commits."""

    def __getattr__(self, name):
        return getattr(sqlite3, name)

    @staticmethod
    def connect(*args, **kwargs):
        kwargs.setdefault("factory", TimedConnection)
        return sqlite3.connect(*args, **kwargs)


def watch_commits():
    with _guard:
        return _published_results.copy()


def _track_watch_result(fn):
    @functools.wraps(fn)
    def track(db, root, project_id, spec, pid, *args, **kwargs):
        result = fn(db, root, project_id, spec, pid, *args, **kwargs)
        if spec.get("watch") and isinstance(db, TimedConnection):
            name, = db.execute("select name from photos where id=?", (pid,)).fetchone()
            db.pending_result = (root.name, name)
        return result

    return track


def install():
    missing = []
    for module_name, attribute, stage in TARGETS:
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            missing.append(f"{module_name}.{attribute}")
            continue
        owner, _, name = attribute.rpartition(".")
        target = getattr(module, owner) if owner else module
        if not hasattr(target, name):
            missing.append(f"{module_name}.{attribute}")
            continue
        setattr(target, name, wrap(getattr(target, name), stage))
    decisions = importlib.import_module("backend.api.v2.decision_records")
    decisions.run_record = _track_watch_result(decisions.run_record)
    store = importlib.import_module("backend.api.v2.store")
    original_lock = store.project_lock
    if not getattr(original_lock, "__stage__", None):
        def project_lock(project):
            return TimedLock(original_lock(project))
        project_lock.__stage__ = "project_lock_wait"
        store.project_lock = project_lock
    for module_name in ("backend.api.v2.inspection", "backend.api.v2.decision_records", "backend.api.v2.line_keys",
                        "backend.api.v2.photo_pages", "backend.api.v2.inspection_folders"):
        importlib.import_module(module_name).sqlite3 = _Sqlite()
    return missing


def window(start, end):
    """Records that ended within [start, end] (perf_counter seconds)."""
    with _guard:
        return [r for r in records if start <= r[3] <= end]


def summarize(rows):
    totals = {}
    for stage, exclusive, _, _ in rows:
        total = totals.setdefault(stage, [0, 0.0])
        total[0] += 1
        total[1] += exclusive
    return {stage: {"calls": n, "seconds": round(s, 6)} for stage, (n, s) in sorted(totals.items())}


@contextlib.contextmanager
def timed(stage):
    stack = _stack()
    stack.append(0.0)
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - start
        children = stack.pop()
        if stack:
            stack[-1] += elapsed
        record(stage, elapsed - children, elapsed, start + elapsed)

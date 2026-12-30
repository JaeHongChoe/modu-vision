"""Native pools for backend tests. Also loaded by Python children via the test session's PYTHONPATH.

Set MODU_TEST_THREADS before starting pytest on a named case that needs a larger pool.
Torch inter-op workers can only be configured once, so this must precede collection.
"""
from importlib.machinery import PathFinder
import os
from pathlib import Path
import sys

LIMIT = int(os.environ.get("MODU_TEST_THREADS", "2"))
HERE = Path(__file__).resolve()


def _onnx(ort):
    # Even sessions created without options have their own spinning pool per physical core.
    original = ort.InferenceSession.__init__

    def init(self, path_or_bytes, sess_options=None, *args, **kwargs):
        options = ort.SessionOptions() if sess_options is None else sess_options
        for name in ("intra_op_num_threads", "inter_op_num_threads"):
            if getattr(options, name) == 0 or getattr(options, name) > LIMIT:
                setattr(options, name, LIMIT)
        return original(self, path_or_bytes, options, *args, **kwargs)

    ort.InferenceSession.__init__ = init


def _torch(torch):
    original = torch.set_num_threads
    if torch.get_num_threads() > LIMIT:
        original(LIMIT)
    if torch.get_num_interop_threads() > LIMIT:
        torch.set_num_interop_threads(LIMIT)
    # Several training scripts unconditionally request three or four.
    def set_num_threads(count):
        return original(min(count, LIMIT))

    torch.set_num_threads = set_num_threads


class _NativePools:
    """Configure on first import. Cold commands and the other engine environments need no extra imports."""

    configure = {"onnxruntime": _onnx, "torch": _torch}

    @classmethod
    def find_spec(cls, fullname, path, target=None):
        if fullname not in cls.configure:
            return None
        spec = PathFinder.find_spec(fullname, path)
        if spec is None or spec.loader is None:
            return None
        load = spec.loader.exec_module

        def exec_module(module):
            load(module)
            cls.configure[fullname](module)

        spec.loader.exec_module = exec_module
        return spec


def _isolated_training():
    # -I ignores PYTHONPATH. Keep isolation and the interpreter flags, and run the same
    # engine file as __main__ after installing these limits. Leave all other commands alone.
    import subprocess

    engine = HERE.parents[2] / "engine"
    original = subprocess.Popen.__init__

    def init(self, args, *positional, **kwargs):
        if isinstance(args, (list, tuple)) and len(args) >= 3 and args[1] == "-I":
            index = 3 if args[2] == "-u" else 2
            if len(args) > index and str(args[index]).endswith("_fit.py") and Path(args[index]).parent == engine:
                args = [*args[:index], str(HERE), *args[index:]]
        original(self, args, *positional, **kwargs)

    subprocess.Popen.__init__ = init


def install():
    if LIMIT < 1:
        raise ValueError("MODU_TEST_THREADS must be positive")
    if getattr(sys, "_backend_test_pools", False):
        return
    sys._backend_test_pools = True
    for name in ("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                 "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS", "OPENCV_FOR_THREADS_NUM"):
        value = os.environ.get(name, "")
        if not value.isdecimal() or not 0 < int(value) <= LIMIT:
            os.environ[name] = str(LIMIT)

    # Keep the OS budget for subprocesses that construct a clean environment. Spread test
    # processes across the CPUs their launcher allowed, without widening its affinity.
    if hasattr(os, "sched_getaffinity"):
        allowed = sorted(os.sched_getaffinity(0))
        if len(allowed) > LIMIT:
            start = os.getpid() % len(allowed)
            os.sched_setaffinity(0, (allowed + allowed)[start:start + LIMIT])

    if "numpy" in sys.modules:
        from threadpoolctl import ThreadpoolController
        for pool in ThreadpoolController().select(user_api="blas").lib_controllers:
            if pool.num_threads > LIMIT:
                pool.set_num_threads(LIMIT)
    if "cv2" in sys.modules:
        import cv2
        cv2.setNumThreads(min(LIMIT, cv2.getNumThreads()))
    for name, configure in _NativePools.configure.items():
        if name in sys.modules:
            configure(sys.modules[name])
    sys.meta_path.insert(0, _NativePools)
    _isolated_training()


if os.environ.get("MODU_TEST_DATA_DIR"):
    install()

if __name__ == "__main__":
    import runpy
    sys.argv.pop(0)
    runpy.run_path(sys.argv[0], run_name="__main__")

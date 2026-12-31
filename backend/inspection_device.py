"""Choose the inspection device of an installed server with a real probe: the GPU when it works, else the CPU.

The installer (``deploy/install``) and every service start (``deploy/run``) run ``probe``. It opens a small
convolution graph on the CUDA execution provider of ONNX Runtime, runs it, and compares the output with the CPU
provider. Only when the GPU session really ran on CUDA and matched does the server judge photos on the GPU
(``MODU_PATCH_ORT_DEVICE=cuda:N``). Anything else keeps the CPU and states the reason on screen and in the
service log. The result is kept in ``<data>/state/inspection-device.json`` so the administrator screens can show
which device judges photos and why.

The GPU is shared with training (``MODU_PATCH_ORT_SHARED=1``): inspection sessions are capped at 2 GiB each and
the training scheduler still admits jobs on that GPU by its free memory. With several GPUs the probe prefers the
last visible one, because the training scheduler fills GPUs from the first.
"""

import argparse
import ctypes
from importlib import metadata
import json
import locale
import os
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import threading

import tempfile

STATE = "inspection-device.json"
TOLERANCE = 1e-4
PROBE_TIMEOUT = 120
_PROBE_COMMAND = [sys.executable, "-B", "-c",
                  "import json; from backend.inspection_device import probe; print(json.dumps(probe()))"]

MESSAGES = {
    "gpu": "검사 판정은 GPU {index}({name})에서 실행합니다. 서버 프로세스의 CUDA 번호는 {logical}입니다.",
    "disabled": "설치 설정(MV_INSPECTION_DEVICE=cpu)에 따라 검사 판정은 CPU에서 실행합니다.",
    "configured": "서비스 설정(MODU_PATCH_ORT_DEVICE={device})에 따라 실행합니다.",
    "no_gpu": "이 서버에서 사용할 수 있는 NVIDIA GPU를 찾지 못해 검사 판정은 CPU에서 실행합니다.",
    "unknown_gpu": "서비스 설정의 CUDA_VISIBLE_DEVICES 값 ‘{detail}’에 해당하는 GPU가 이 서버에 없어 검사 판정은 CPU에서 실행합니다.",
    "hidden": "서비스 설정의 CUDA_VISIBLE_DEVICES가 비어 있어 GPU가 보이지 않으므로 검사 판정은 CPU에서 실행합니다.",
    "runtime_missing": "GPU용 ONNX Runtime이 설치되지 않아 검사 판정은 CPU에서 실행합니다. "
                       "GPU 서버에서 deploy/install-runtime gpu로 설치합니다.",
    "provider_failed": "GPU용 ONNX Runtime이 CUDA를 열지 못해 검사 판정은 CPU에서 실행합니다. 까닭: {detail}",
    "mismatch": "GPU 계산 결과가 CPU와 달라 검사 판정은 CPU에서 실행합니다.",
}
FIX = {
    "no_gpu": "GPU를 쓰려면 nvidia-smi가 서비스 계정에서 오류 없이 실행되는지 확인하십시오.",
    "unknown_gpu": "nvidia-smi -L로 GPU 번호와 UUID를 확인한 뒤 CUDA_VISIBLE_DEVICES를 고치고 서비스를 다시 시작하십시오.",
    "hidden": "서비스 환경 파일의 CUDA_VISIBLE_DEVICES에 허용한 GPU의 UUID를 적고 서비스를 다시 시작하십시오.",
    "runtime_missing": "설치 폴더에서 deploy/install-runtime gpu를 실행한 뒤 deploy/teamctl restart로 서비스를 다시 시작하십시오.",
    "provider_failed": "NVIDIA 드라이버가 CUDA 12를 지원하는지 nvidia-smi로 확인한 뒤 설치 폴더에서 deploy/install-runtime gpu를 다시 실행하십시오.",
    "mismatch": "드라이버를 갱신한 뒤 서비스를 다시 시작하십시오. 같은 문제가 남으면 공급사에 문의하십시오.",
}


def _visible_gpus():
    """Return (inventory index, name) pairs in the same logical order as the process GPU list."""
    visible = os.environ.get("CUDA_VISIBLE_DEVICES")
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=index,uuid,name", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=15, check=True,
                             encoding=locale.getpreferredencoding(False), errors="replace").stdout
    except (OSError, subprocess.SubprocessError):
        return None
    rows = [[part.strip() for part in line.split(",", 2)] for line in out.splitlines() if line.strip()]
    if visible is None:
        return [(index, name) for index, _, name in rows]
    devices = []
    for selector in (s.strip() for s in visible.split(",") if s.strip()):
        match = next(((index, name) for index, uuid, name in rows if selector in (index, uuid)), None)
        if match:
            devices.append(match)
    return devices


def _graph():
    import numpy as np
    from onnx import TensorProto, helper

    rng = np.random.default_rng(7)
    weight = helper.make_tensor("w", TensorProto.FLOAT, [8, 16, 3, 3], rng.random(8 * 16 * 9, dtype=np.float32).tolist())
    graph = helper.make_graph(
        [helper.make_node("Conv", ["x", "w"], ["c"], pads=[1, 1, 1, 1]), helper.make_node("Relu", ["c"], ["r"]),
         helper.make_node("ReduceMean", ["r"], ["y"], axes=[2, 3], keepdims=0)],
        "inspection-device-probe",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 16, 64, 64])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 8])], [weight])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    return model.SerializeToString(), rng.random((1, 16, 64, 64), dtype=np.float32)


def preload():
    """Load the CUDA 12 / cuDNN 9 libraries installed with onnxruntime-gpu; without this ONNX Runtime quietly
    falls back to the CPU."""
    import onnxruntime as ort

    if "CUDAExecutionProvider" in ort.get_available_providers() and hasattr(ort, "preload_dlls"):
        # ORT preloads CUDA 12, but the cuDNN shared with CUDA 13 torch opens its own
        # cuBLAS by soname when it first runs a convolution. The wheel isn't on ld.so's path.
        try:
            metadata.distribution("nvidia-cudnn-cu13")
            wheel = metadata.distribution("nvidia-cublas")
            directory = Path(wheel.locate_file("nvidia/cu13/lib")).resolve()
            for library in ("libcublasLt.so.13", "libcublas.so.13"):
                ctypes.CDLL(str(directory / library))
        except (metadata.PackageNotFoundError, OSError):
            pass
        try:
            ort.preload_dlls(cuda=True, cudnn=True, msvc=False)
        except Exception:  # Missing libraries surface again, with their name, when the session opens.
            pass


def check_cudnn(pin):
    """Check the library selected by the same loader as inspection, including system overrides."""
    from importlib.metadata import version

    owner, expected = pin.split("==")
    major, minor, patch = map(int, expected.split(".")[:3])
    preload()
    try:
        get_version = ctypes.CDLL("libcudnn.so.9").cudnnGetVersion
        get_version.restype = ctypes.c_size_t
        loaded = get_version()
    except (OSError, AttributeError) as exc:
        raise SystemExit(f"검사용 cuDNN을 불러오지 못했습니다. {exc}") from exc
    if version(owner) != expected or loaded != major * 10000 + minor * 100 + patch:
        raise SystemExit(f"검사용 cuDNN 버전이 다릅니다. 설치 기준 {pin}, 불러온 버전 번호 {loaded}. "
                         "라이브러리 검색 경로를 확인한 뒤 다시 설치하십시오.")
    print(f"검사용 cuDNN 확인 완료 ({owner} {expected}, 버전 번호 {loaded})")


def probe(environ=None):
    """Return the inspection device decision: dict(device, reason, message, fix, gpuName, onnxruntime)."""
    environ = os.environ if environ is None else environ
    result = dict(device="cpu", reason=None, gpuIndex=None, gpuName=None, detail=None)
    try:
        import onnxruntime as ort
        result["onnxruntime"] = ort.__version__
    except ImportError as exc:
        return _finish(result, "provider_failed", str(exc))
    configured = environ.get("MODU_PATCH_ORT_DEVICE")
    if environ.get("MV_INSPECTION_DEVICE") == "cpu" or configured == "cpu":
        return _finish(result, "disabled")
    gpus = _visible_gpus()
    if gpus is None:
        return _finish(result, "no_gpu")
    if not gpus:
        visible = environ.get("CUDA_VISIBLE_DEVICES")
        if visible and visible.strip():
            return _finish(result, "unknown_gpu", visible)
        return _finish(result, "hidden" if visible is not None else "no_gpu")
    if "CUDAExecutionProvider" not in ort.get_available_providers():
        return _finish(result, "runtime_missing")
    index = len(gpus) - 1
    if configured:
        kind, _, number = configured.partition(":")
        if kind != "cuda" or not number.isdecimal() or int(number) >= len(gpus):
            return _finish(result, "provider_failed", f"MODU_PATCH_ORT_DEVICE={configured}")
        index = int(number)
    preload()
    graph, sample = _graph()
    try:
        session = ort.InferenceSession(graph, providers=[
            ("CUDAExecutionProvider", {"device_id": index, "use_tf32": 0, "gpu_mem_limit": 512 * 1024**2}), "CPUExecutionProvider"])
        if session.get_providers()[0] != "CUDAExecutionProvider":
            return _finish(result, "provider_failed", "CUDA 실행 제공자를 열지 못했습니다(라이브러리 또는 드라이버).")
        gpu_out = session.run(None, {"x": sample})[0]
        if session.get_providers()[0] != "CUDAExecutionProvider":
            return _finish(result, "provider_failed", "검사 도중 CPU로 전환되었습니다.")
        cpu_out = ort.InferenceSession(graph, providers=["CPUExecutionProvider"]).run(None, {"x": sample})[0]
    except Exception as exc:  # ONNX Runtime raises several unrelated types for provider failures.
        return _finish(result, "provider_failed", str(exc).splitlines()[0][:200])
    if not float(abs(gpu_out - cpu_out).max()) <= TOLERANCE:
        return _finish(result, "mismatch")
    physical, name = gpus[index]
    # Keep the runtime binding and stored gpuIndex logical. The administrator uses the inventory number.
    result.update(device=f"cuda:{index}", gpuIndex=index, gpuName=name)
    return _finish(result, "configured" if configured else "gpu", physical=physical)


def _finish(result, reason, detail=None, *, physical=None):
    result.update(reason=reason, detail=detail, checkedAt=datetime.now(timezone.utc).isoformat())
    template = MESSAGES[reason]
    if reason == "configured":
        template += " " + MESSAGES["gpu"]
    result["message"] = template.format(device=result["device"], index=physical, logical=result["gpuIndex"],
                                        name=result["gpuName"], detail=detail or "")
    result["fix"] = FIX.get(reason)
    return result


def state_path(data):
    return Path(data) / "state" / STATE


def read(data=None):
    data = data or os.environ.get("MV_DATA")
    if not data:
        return None
    try:
        value = json.loads(state_path(data).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and value.get("device") else None


_lock = threading.Lock()
_cpu_graphs = {}


def judged(graph, providers):
    """ORT can switch providers during run(). A different model cannot clear that fallback."""
    with _lock:
        if "CUDAExecutionProvider" in providers:
            _cpu_graphs.pop(graph, None)
        elif graph not in _cpu_graphs:
            _cpu_graphs[graph] = datetime.now(timezone.utc).isoformat()


def fallback():
    if os.getenv("MV_INSPECTION_DEVICE") == "cpu":
        return None
    record = read() or {}
    since = record.get("cpuSince")
    reason = record.get("reason")
    if os.getenv("MODU_PATCH_ORT_DEVICE", "cpu").startswith("cuda:"):
        with _lock:
            since = min(_cpu_graphs.values(), default=None)
        reason = "provider_failed"
    if not since or reason not in FIX:
        return None
    return dict(since=since, message="GPU 대신 CPU에서 판정하여 검사가 느려질 수 있습니다. " + FIX[reason])


def write(data, result):
    from deploy.prepared import require_prepared
    require_prepared(data)
    previous = read(data) or {}
    expected = (str(previous.get("device")).startswith("cuda:") or previous.get("cpuSince")
                or os.getenv("MODU_PATCH_ORT_DEVICE", "").startswith("cuda:")
                or os.getenv("MV_INSPECTION_DEVICE") in ("gpu", "cuda"))
    reason = result.get("reason")
    if (expected or reason == "provider_failed") and result["device"] == "cpu" and reason in FIX:
        result = dict(result, cpuSince=previous.get("cpuSince") or result["checkedAt"])

    path = state_path(data)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # A new file under a random name (mode 600): a link left at a fixed name would be written through.
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as scratch:
        scratch.write(json.dumps(result, ensure_ascii=False, indent=1))
    os.replace(scratch.name, path)


def checked_probe():
    """Isolate native driver failures. Only the parent writes the service's device record."""
    def failed(reason, stderr):
        lines = (stderr or b"").decode("utf-8", errors="replace").strip().splitlines()
        detail = reason + (" " + lines[-1][:240] if lines else "")
        return _finish(dict(device="cpu", gpuIndex=None, gpuName=None), "provider_failed", detail)

    try:
        child = subprocess.run(_PROBE_COMMAND, capture_output=True, timeout=PROBE_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        # run() kills and reaps the timed-out child before raising.
        return failed("검사 장치 확인이 시간 안에 끝나지 않았습니다.", exc.stderr)
    except OSError as exc:
        return failed("검사 장치 확인을 시작하지 못했습니다.", str(exc).encode())

    if child.returncode < 0:
        return failed(f"검사 장치 확인이 신호 {-child.returncode}로 중단되었습니다.", child.stderr)
    if child.returncode:
        return failed(f"검사 장치 확인이 종료 코드 {child.returncode}로 끝났습니다.", child.stderr)
    try:
        # Native libraries may print diagnostics before the final line.
        answer = json.loads(child.stdout.strip().splitlines()[-1])
        reason = answer["reason"]
        index = answer["gpuIndex"]
        gpu = reason in ("gpu", "configured")
        if (reason in MESSAGES and answer.get("message") and answer.get("checkedAt")
                and "fix" in answer and (not gpu or type(index) is int and index >= 0)
                and answer["device"] == (f"cuda:{index}" if gpu else "cpu")):
            return answer
    except (IndexError, ValueError, KeyError, TypeError):
        pass
    return failed("검사 장치 확인 결과를 읽을 수 없습니다.", child.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["probe", "probe-read-only", "show"])
    parser.add_argument("--data", help="the team data folder (MV_DATA)")
    parser.add_argument("--print-device", action="store_true",
                        help="print only the chosen device (cpu or cuda:N) on standard output, the message on stderr")
    args = parser.parse_args(argv)
    if args.command != "probe-read-only" and not args.data:
        parser.error("--data로 데이터 폴더를 지정하십시오.")
    if args.command == "probe-read-only":
        if args.data is not None:
            parser.error("기록을 남기지 않는 검사 장치 확인에는 --data를 지정할 수 없습니다.")
        result = checked_probe()
    elif args.command == "probe":
        from deploy.prepared import DataFolderError, require_prepared

        try:
            require_prepared(args.data)
            result = checked_probe()
            write(args.data, result)
        except DataFolderError as exc:
            parser.exit(78, f"{exc}\n")
        except ValueError as exc:
            parser.exit(1, f"{exc}\n")
    else:
        result = read(args.data)
    if result is None:
        print("검사 장치 기록이 없습니다. 서비스를 시작하면 기록됩니다.", file=sys.stderr)
        return 1
    lines = [result["message"]] + ([result["fix"]] if result.get("fix") else [])
    if args.print_device:
        print("\n".join(lines), file=sys.stderr)
        print(result["device"])
    else:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

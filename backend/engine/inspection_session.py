"""Portable inference on CPU or the administrator's training-excluded inspection GPU."""
import os


def session(path, options=None):
    import onnxruntime as ort
    device = os.getenv("MODU_PATCH_ORT_DEVICE", "cpu")
    if device == "cpu":
        return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
    kind, _, index = device.partition(":")
    if kind != "cuda" or not index.isdecimal() or "CUDAExecutionProvider" not in ort.get_available_providers():
        raise ValueError("설정한 검사 전용 GPU를 사용할 수 없습니다.")
    engine = ort.InferenceSession(str(path), options, providers=[
        ("CUDAExecutionProvider", {"device_id":int(index), "gpu_mem_limit":2 * 1024**3}),
        "CPUExecutionProvider"])
    if "CUDAExecutionProvider" not in engine.get_providers():
        raise RuntimeError("검사 GPU 초기화에 실패했습니다.")
    return engine

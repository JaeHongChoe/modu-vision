"""Sources of the specific initialization weights used by the product recipes."""

from functools import lru_cache
import hashlib
from pathlib import Path


SOURCES = {
    "rfdetr_nano_obb": "https://huggingface.co/LibreYOLO/LibreRFDETRn-obb/resolve/98f79153b6fe4b17d997af88729c6f4113d0afd7/LibreRFDETRn-obb.pt",
    "efficientnet_b0": "https://github.com/osmr/imgclsmob/releases/download/v0.0.364/efficientnet_b0-0752-0e386130.pth.zip",
    "efficientnet_b3": "https://download.pytorch.org/models/efficientnet_b3_rwightman-b3899882.pth",
    "yolox_tiny": "https://storage.openvinotoolkit.org/repositories/openvino_training_extensions/models/object_detection/v2/yolox_tiny_8x8.pth",
    "yolox_s": "https://download.openmmlab.com/mmdetection/v2.0/yolox/yolox_s_8x8_300e_coco/yolox_s_8x8_300e_coco_20211121_095711-4592a793.pth",
    "segnext_t": "https://download.openmmlab.com/mmsegmentation/v0.5/pretrain/segnext/mscan_t_20230227-119e8c9f.pth",
    "segnext_s": "https://github.com/Visual-Attention-Network/SegNeXt",
    "wide_resnet50_2.racm_in1k": "https://huggingface.co/timm/wide_resnet50_2.racm_in1k",
    "resnet18.a1_in1k": "https://huggingface.co/timm/resnet18.a1_in1k",
    "resnet34.a1_in1k": "https://huggingface.co/timm/resnet34.a1_in1k",
}

YOLOX_TINY_SHA256 = "4ff3b67e005a6356a5794f5fbc42b133e077aa30ddcb0449b2153cfd953a0030"


DENSE_WEIGHTS = {
    "yolox_tiny": ("yolox_tiny_8x8.pth", YOLOX_TINY_SHA256),
    "segnext_t": ("mscan_t_20230227-119e8c9f.pth", "119e8c9f4479cb5ed7906c26adc3c9fe722d5c5fff63651549669bff941d11c4"),
}


PINNED_WEIGHTS = {
    **DENSE_WEIGHTS,
    "yolox_s": ("yolox_s_8x8_300e_coco_20211121_095711-4592a793.pth", "4592a793b95f18f62fd73fbb6cfe61dd445f71a8e072366e114e7134d4492760"),
}

# The rotated detector starts from this file only. It stays where MODU_RFDETR_OBB_WEIGHTS points, not in the cache;
# its approval is recorded in the cache like the others.
RFDETR_OBB_WEIGHTS = ("LibreRFDETRn-obb.pt", "3d259462916d07ec32c0c777eae8f48986497df625e8830070e80ab4fb1bccf2")


def registration_files():
    """The rotated engine reads a configured file outside the upload cache."""
    return {**PINNED_WEIGHTS, "rfdetr_nano_obb": RFDETR_OBB_WEIGHTS}


def dense_cache():
    import os
    data = Path(os.environ.get("VISION_AI_STUDIO_USER_DATA_DIR") or Path.home() / ".modu_vision")
    return Path(os.environ.get("PRETRAINED_WEIGHTS_CACHE_DIR") or data / "getitune-weights")


def _file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@lru_cache(maxsize=16)
def _status_hash(path, identity):
    # Polling the administration page can reuse a hash until the file changes.
    return _file_hash(path)


def _approval_check():
    try:
        from backend.team_upgrade_precheck import weight_approved
    except ModuleNotFoundError:
        # The training process runs isolated with only this folder on its path,
        # so the same check is loaded from its file instead of the package.
        from importlib.util import module_from_spec, spec_from_file_location
        spec = spec_from_file_location(
            "team_upgrade_precheck", Path(__file__).resolve().parents[1] / "team_upgrade_precheck.py")
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        weight_approved = module.weight_approved
    return weight_approved


def weight_state(model, cache=None, *, refresh=False, require_approval=None):
    import os
    filename, expected = PINNED_WEIGHTS[model]
    cache = cache or dense_cache()
    if require_approval is None:
        require_approval = model in DENSE_WEIGHTS or os.environ.get("MODU_REQUIRE_DENSE_REGISTRATION") == "1"
    return _file_state(cache / filename, expected, cache if require_approval else None, refresh)


def rotated_weight_state(*, refresh=False, require_approval=True):
    """The same answer for the rotated detector's file, which stays where the server settings point."""
    import os
    path = Path(os.environ.get("MODU_RFDETR_OBB_WEIGHTS", "")).resolve()   # the worker follows a link as well
    return _file_state(path, RFDETR_OBB_WEIGHTS[1], dense_cache() if require_approval else None, refresh)


def _file_state(path, expected, approvals, refresh):
    try:
        if not path.is_file() or path.is_symlink():
            return "missing"
        stat = path.stat()
        identity = stat.st_dev, stat.st_ino, stat.st_size, stat.st_ctime_ns, stat.st_mtime_ns
        digest = _file_hash(path) if refresh else _status_hash(path, identity)
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "invalid"
    if digest != expected:
        return "invalid"
    if approvals is not None and not _approval_check()(approvals, expected):
        return "missing"
    return "verified"


def verified_dense_weights(model, cache):
    if weight_state(model, Path(cache), refresh=True) != "verified":
        raise ValueError("사전학습 가중치 파일과 SHA-256을 확인하십시오.")
    return Path(cache) / PINNED_WEIGHTS[model][0]


def dense_pretrained_status(task):
    import os

    if os.environ.get("MODU_GETITUNE_PRETRAINED") == "0":
        # The server setting, not the user's training option ("disabled"), switched pretraining off.
        return dict(used=False, reason="server_disabled")
    model = {"detection": "yolox_tiny", "segmentation": "segnext_t"}[task]
    status = weight_state(model)
    return dict(used=status == "verified", reason={"missing": "file_missing", "invalid": "hash_mismatch",
                                                  "verified": None}[status])


def recorded_pretrained_status(meta):
    if "pretrainedWeights" in meta:
        return meta["pretrainedWeights"]
    # Older records can establish use but did not record why weights were skipped.
    used = meta.get("pretrained", (meta.get("trainingOptions") or {}).get("pretrained"))
    return dict(used=used, reason=None) if isinstance(used, bool) else None


def initialization(task, options=None):
    import os
    model = {"detection": "yolox_tiny", "segmentation": "segnext_t"}.get(task)
    options = options or {}
    if not model or options.get("model", model) != model or options.get("warmStart"):
        return {}
    filename, digest = DENSE_WEIGHTS[model]
    status = weight_state(model)
    server_off = "pretrained" not in options and os.environ.get("MODU_GETITUNE_PRETRAINED") == "0"
    enabled = options.get("pretrained", not server_off)
    if enabled and status == "verified":
        return dict(initialization="pretrained", weightFile=filename, weightsSha256=digest)
    # The same order as dense_pretrained_status: a server that switched pretraining off says so first,
    # so the training screen and the trained model's result give the same reason.
    if server_off:
        status = "server_off"
    elif not enabled:
        status = "verified"
    reason = {"missing": "이 서버에 승인된 사전학습 파일이 없습니다.",
              "invalid": "서버 가중치 파일의 해시가 승인된 파일과 다릅니다.",
              "server_off": "서버 설정에서 사전학습을 꺼 두었습니다.",
              "verified": "학습 설정에서 사전학습을 껐습니다."}[status]
    code = {"missing": "file_missing", "invalid": "hash_mismatch", "server_off": "server_disabled",
            "verified": "disabled"}[status]
    return dict(initialization="scratch", weightFile=filename, initializationReason=code, initializationWarning=(
        reason + " 적은 사진으로 처음부터 학습하면 성능이 크게 낮아질 수 있습니다. "
        "서버 관리자는 관리 → 사전 학습 파일 화면에서 승인한 파일을 등록하십시오."))

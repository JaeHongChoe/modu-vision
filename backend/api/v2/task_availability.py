"""Installation checks shared by project creation, the capabilities endpoint and the start of a training."""
from functools import lru_cache
import hashlib
import os
from pathlib import Path

from backend.engine.dense_backbones import BACKBONES

WEIGHTS_SHA256 = BACKBONES["patch_resnet18"][2]
ANOMALY_MISSING = ("이 서버에 이상 영역 학습 환경이나 사전 학습 파일이 없거나 파일이 손상되어 "
                   "양품 사진으로 이상 영역 찾기를 학습할 수 없습니다.")
ANOMALY_ACTION = "관리자는 서버에 이상 영역 학습 환경과 사전 학습 파일을 설치한 뒤 다시 확인하십시오."


@lru_cache(maxsize=4)
def _digest(path, identity):
    """The digest of one version of a file: its identity changes with every replacement or edit."""
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def anomaly_installed() -> bool:
    """The interpreter and the backbone file that basic training starts from. The training compares the same digest
    (engine/patchcore_fit.py), so an empty or damaged file is not an installed engine."""
    python, weights = os.environ.get("MODU_ANOMALY_PYTHON", ""), os.environ.get("MODU_ANOMALY_WEIGHTS", "")
    if not (Path(python).is_absolute() and Path(python).is_file() and os.access(python, os.X_OK)
            and Path(weights).is_file()):
        return False
    try:
        found = os.stat(weights)
        identity = found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns
        return _digest(weights, identity) == WEIGHTS_SHA256
    except OSError:
        return False


def require_engine(project) -> None:
    """Refuse a training that is certain to fail, before it is accepted as a job."""
    if project["task"] == "anomaly" and not anomaly_installed():
        from .errors import ApiV2Error

        raise ApiV2Error(503, "anomaly_engine_unavailable", f"{ANOMALY_MISSING} {ANOMALY_ACTION}")


def engine_problem(project, request) -> dict | None:
    """The same fact for the training screen, in the shape of an unusable training device."""
    if project["task"] != "anomaly" or anomaly_installed():
        return None
    from .training_device import TrainingDevice, preference

    return TrainingDevice(state="engine_missing", preference=preference(request),
                          message=ANOMALY_MISSING, action=ANOMALY_ACTION).model_dump()


def unavailable_reason(task: str) -> str | None:
    if task == "image_enhancement":
        from .enhancement import engine

        if not engine():
            return "사진 복원 학습 환경이 설치되지 않았습니다. 관리자에게 사진 복원 학습 환경 설치를 요청하십시오."
    if task == "text_reading":
        from .ocr_family import catalogue

        if not any(model["engineAvailable"] for model in catalogue()["models"]):
            return "문자 읽기 모델이 설치되지 않았습니다. 관리자에게 문자 읽기 모델 설치를 요청하십시오."
    if task == "anomaly" and not anomaly_installed():
        return ("양품 사진으로 이상 영역 찾기는 이 서버에 학습 환경이나 사전 학습 파일이 없어 사용할 수 없습니다. "
                "관리자가 GPU(CUDA) 서버에 이상 영역 학습 환경과 사전 학습 파일을 설치해야 합니다.")
    return None

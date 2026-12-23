"""Installation checks shared by project creation and the capabilities endpoint."""
import os
from pathlib import Path


def anomaly_installed() -> bool:
    """The interpreter and the backbone file that basic training starts from (engine/patchcore_fit.py)."""
    python = os.environ.get("MODU_ANOMALY_PYTHON", "")
    return (Path(python).is_absolute() and Path(python).is_file() and os.access(python, os.X_OK)
            and Path(os.environ.get("MODU_ANOMALY_WEIGHTS", "")).is_file())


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

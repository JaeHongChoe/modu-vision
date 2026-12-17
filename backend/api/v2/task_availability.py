"""Installation checks shared by project creation and the capabilities endpoint."""


def unavailable_reason(task: str) -> str | None:
    if task == "image_enhancement":
        from .enhancement import engine

        if not engine():
            return "사진 복원 학습 환경이 설치되지 않았습니다. 관리자에게 사진 복원 학습 환경 설치를 요청하십시오."
    if task == "text_reading":
        from .ocr_family import catalogue

        if not any(model["engineAvailable"] for model in catalogue()["models"]):
            return "문자 읽기 모델이 설치되지 않았습니다. 관리자에게 문자 읽기 모델 설치를 요청하십시오."
    return None

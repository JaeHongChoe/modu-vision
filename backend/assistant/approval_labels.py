"""Terms for the human-only detail of an assistant write. A new option needs a readable name."""

from decimal import Decimal
import json

from .project_creation import ROLES, TASKS, VARIANTS
from .write_preview import KINDS, METHODS


FIELDS = {
    "expectedReviewCount": "확인한 남은 재검 수",
    "expected_display_name": "확인한 표시 이름",
    "expectedRunId": "확인한 기준 검사 번호",
    "expectedDaysSource": "확인한 보관 설정 출처",
    "expectedDays": "확인한 보관 일수",
    "expectedCountSource": "확인한 보관 설정 출처",
    "expectedCount": "확인한 보관 개수",
    "expectedError": "확인한 오류 번호",
    "expectedStop": "확인한 중지 번호",
    "expectedDecision": "확인한 영역의 기존 답",
    "folderMark": "확인한 등록 폴더", "copyToMark": "확인한 복사 폴더 등록 정보",
    "expectedDirectory": "확인한 복사 폴더",
    "expectedExcluded": "확인한 제외 사진 수",
    "expectedPhotos": "확인한 사진 수",
    "expectedModels": "확인한 학습 모델 수",
    "expectedHolds": "확인한 합격 보류 건수",
    "expectedVersion": "확인한 정의서 판",
    "expectedRuntime": "기존 가속 실행 방식",
    "expectedCheckId": "기존 동등성 확인 번호",
    "expectedInfo": "기존 촬영 정보",
    "expectedOverwritten": "다른 값이 있는 사진 수",
    "expectedAssigned": "이미 맡은 사람이 있는 사진 수",
    "runId": "작업 번호",
    "expectedName": "기존 이름",
    "expectedNote": "기존 메모",
    "expectedPixels": "기존 최소 불량 크기",
    "expectedRecipe": "기존 전처리",
    "expectedDirectionEnabled": "기존 방향 설정",
    "expectedVariant": "기존 검사 유형",
    "expectedAgreementThreshold": "기존 라벨 일치 기준",
    "expectedNormal": "대상 이름표의 기존 양품 지정",
    "expectedNormalLabel": "기존 양품 이름표",
    "revisions": "선택한 사진별 수정 번호",
    "project_id": "프로젝트", "photo_id": "사진", "photoId": "사진", "model_id": "모델",
    "modelId": "모델", "job_id": "작업", "jobId": "작업", "snapshot_id": "저장한 시점",
    "decision_id": "결정 기록", "decisionId": "결정 기록", "decisionIds": "결정 기록", "kid": "라인 키",
    "jid": "검사", "pid": "사진 순번", "index": "영역 순번", "id": "번호", "name": "이름",
    "photos": "사진", "revision": "사진 수정 번호", "proposal": "제안", "kind": "제안 종류", "note": "메모", "partChecked": "부품 직접 확인", "action": "처리 방법", "reason": "사유", "reasons": "사유", "item": "대상 항목",
    "task": "작업 종류", "variant": "검사 구분", "directionEnabled": "방향 표시", "normalLabel": "양품 이름표",
    "missRateTarget": "놓친 불량 비율 목표", "targetReviewShare": "확인으로 보낼 양품 비율", "reviewThreshold": "재검 기준값",
    "defaultRole": "팀 전체 기본 역할", "teamDefaultRole": "팀 전체 기본 역할", "role": "역할",
    "userId": "사용자", "losingAccess": "접근 권한을 잃는 사람", "mode": "방식", "url": "받는 주소",
    "allowedGpuIndices": "허용할 GPU 번호", "maxConcurrentJobs": "동시 작업 수", "keepRecentModels": "최근 모델 보관 수",
    "fieldSettings": "현장 설정", "fieldAuditPercent": "표본 확인 비율", "fieldPendingHours": "표본 확인 기한",
    "goodOnlyStartingMode": "불량 검증 전 처리", "secondCheckPercent": "두 사람 확인",
    "secondCheckBlind": "첫 확인자의 이름과 의견 표시 안 함", "partCheckAllowed": "부품 직접 확인 합격", "visibleMs": "사진 표시 시간",
    "reviewRate": "재검률", "passToFailRate": "합격에서 불합격으로 바뀐 비율",
    "inputRelativeChange": "입력 변화율", "publication": "사진 도착 확인 방법", "quietSeconds": "쓰기 완료 대기 시간",
    "temporaryPattern": "임시 파일 규칙", "expectedIntervalSeconds": "예상 도착 간격", "maxAttempts": "최대 시도 횟수",
    "folder": "등록한 폴더", "copyTo": "복사할 폴더", "bundleId": "묶음 번호", "cleanupOf": "정리 대상",
    "verdict": "판정", "decision": "판정", "closureReason": "종료 사유", "writtenReason": "입력한 사유",
    "threshold": "기준값", "enabled": "사용 여부", "override": "기존 판정 변경", "flagged": "표시",
    "label": "이름표", "ids": "사진", "photoIds": "사진", "groupKey": "부품 키",
    "existingLabelOnly": "기존 이름표만 사용", "resolveDuplicate": "중복 정리", "reviewed": "확인 상태",
    "reviewEmpty": "표시가 없는 사진도 확인 완료", "firstCornerAtHead": "첫 꼭짓점을 머리 쪽으로 사용",
    "format": "형식", "mapping": "이름표 연결", "duplicatePolicy": "중복 처리", "paths": "상대 경로",
    "replaceExisting": "이미 있는 이름표 바꾸기", "replaceConfirmed": "확인된 이름표도 바꾸기",
    "leaveOutFaulty": "읽을 수 없는 이름표 파일 빼기",
    "selection": "선택 범위", "filter": "검색 조건", "selectionRevision": "선택 번호", "prepareUndo": "되돌리기 준비",
    "undoRevision": "되돌릴 묶음 번호", "q": "검색어", "batch": "가져온 묶음", "labelState": "이름표 상태",
    "reviewer": "검토자", "checker": "확인자", "leftOut": "독립 시험 불량으로 세지 않은 사진의 모델", "assignee": "담당자", "person": "담당자", "unassigned": "담당자 없음",
    "snapshot": "저장한 시점", "snapshotScope": "저장한 시점 비교 범위", "missing": "없는 정보", "untagged": "태그 없음",
    "tags": "태그", "addTags": "더할 태그", "removeTags": "지울 태그", "lot": "LOT", "camera": "카메라",
    "taken": "촬영 시각", "takenFrom": "촬영 시작", "takenTo": "촬영 종료", "addedFrom": "등록 시작", "addedTo": "등록 종료",
    "value": "값", "advanced": "세부 설정", "restoration": "사진 쌍 복원", "speed": "학습 방식",
    "candidateBudget": "학습 후보 수", "candidates": "후보", "maxRuns": "최대 실행 횟수", "models": "비교할 모델",
    "model": "모델", "epochs": "학습 횟수", "batchSize": "한 번에 학습할 사진 수", "learningRate": "학습률",
    "patience": "개선 대기 횟수", "inputMode": "입력 방식", "inputSize": "입력 크기", "pretrained": "사전 학습 사용",
    "patchSize": "조각 크기", "stride": "이동 간격", "featureBudget": "특징 수 한도", "classWeights": "종류별 가중치",
    "warmStart": "이전 학습 이어 쓰기", "unfreezeBlocks": "다시 학습할 블록 수", "splitRatios": "자료 나눔 비율",
    "augmentation": "자료 늘리기", "orientation": "방향", "tileSize": "타일 크기", "tileOverlap": "타일 겹침",
    "budget": "제안 수 한도", "activeMs": "작업 시간", "certainty": "검수 순서", "proposalId": "제안 번호",
    "operationId": "처리 번호", "photoVersion": "사진 버전", "referencePhotoId": "참조 사진",
    "detector": "글자 줄 검출", "recognizer": "글자 인식", "enhanced": "영상 보정", "automatic": "매 사진에서 영역 자동 검출",
    "answerRegionIds": "정답별 영역 번호", "checkAnswers": "이전 정답 확인 필요",
    "transcriptModelId": "확정 전사를 가져올 리더", "calibration": "정답 사진", "regions": "영역", "draft": "초안",
    "rule": "판독 규칙", "pattern": "형식", "expected": "기대값", "checksum": "숫자 검증값",
    "allowed": "허용 문자", "texts": "문자", "length": "글자 수", "boxes": "박스", "box": "박스",
    "rotated": "회전 박스", "cls": "불량 종류", "x": "가로 위치", "y": "세로 위치", "cx": "중심 가로 위치",
    "cy": "중심 세로 위치", "width": "너비", "height": "높이", "w": "너비", "h": "높이", "angle": "각도",
    "direction": "방향", "pairs": "사진 쌍", "highPhotoId": "기준 사진", "lowPhotoId": "복원할 사진",
    "degradation": "합성 열화", "downscale": "축소 배율", "noiseSigma": "잡음 세기", "blurSigma": "흐림 폭",
    "recipe": "전처리 설정", "method": "처리 방법", "scale": "배율", "strength": "강도", "sigma": "흐림 폭",
    "regularization": "정규화", "clipLimit": "대비 한도", "gamma": "감마", "referenceGrid": "기준 격자",
    "positive": "포함할 점", "negative": "제외할 점", "refine": "다듬기", "refineClass": "다듬을 종류",
    "waitingChecks": "두 사람 확인을 기다리는 판정",
    "tile": "타일 사용", "seeds": "기준 표시", "target": "적용 대상", "falsePerPhoto": "사진당 잘못된 제안 수",
    "options": "설정", "synthesis": "불량 합성", "seed": "무작위 시작값", "confirmations": "확인한 제한", "roi": "관심 영역", "donorId": "참조 사진",
    "donorClass": "참조 불량 종류", "targetClass": "적용할 불량 종류", "realFraction": "실제 사진 비율",
    "syntheticPerGood": "양품당 합성 수", "pasteFraction": "붙여넣기 비율", "roiFraction": "관심 영역 비율",
    "kinds": "종류", "scene": "장면 이름", "size": "크기", "blur": "흐림", "contrast": "대비", "light": "밝기",
}
PRELABEL_ACTIONS = {
    "accept": "채택", "edit_accept": "수정 후 채택", "reject": "제외", "add": "박스 추가",
    "certainty": "검수 순서 변경", "shown": "제안 표시 기록", "confirm": "사진 확인 완료",
}
PRELABEL_ORDER = {"certain": "우선", "ambiguous": "추가"}
CHOICES = {
    **KINDS, **METHODS,
    **{key: label for key, (label, _) in {**TASKS, **VARIANTS, **ROLES}.items()},
    "manager": "담당자", "assigned": "지정한 사람만", "keep": "유지", "set": "지정", "clear": "지우기",
    "OK": "합격", "NG": "불합격", "confirm": "확정", "dismiss": "해제", "agree": "동의", "disagree": "의견 다름",
    "decide": "두 번째 판정 기록",
    "claim": "맡기", "release": "맡기 해제", "takeover": "넘겨받기", "resolve": "확인 완료", "add": "추가",
    "accept": "수락", "edit_accept": "수정 후 수락", "reject": "거절", "certainty": "확신도",
    "shown": "표시", "pause": "일시 정지", "resume": "다시 시작", "settled": "파일 크기 확인", "marker": "완료 표시",
    "rename": "이름 변경", "fast": "빠르게", "precise": "정밀하게", "standard": "기본", "strong": "강하게",
    "auto": "자동", "whole": "사진 전체", "tile": "타일", "none": "없음", "mixed": "혼합",
    "mobile": "모바일(한국어)", "server": "서버", "empty": "비어 있음", "attach": "연결", "skip": "건너뛰기",
    "added": "추가됨", "changed": "변경됨", "infoChanged": "정보 변경", "in": "저장한 시점에 포함",
    "labeled": "이름표 있음", "unlabeled": "이름표 없음", "unreviewed": "확인 전", "reviewed": "확인 완료",
    "certain": "확실함", "ambiguous": "모호함", "syntheticOnly": "합성 사진만", "folders": "폴더",
    "hold_until_verified": "불량 검증 전까지 보류", "pass_while_unverified": "불량 검증 전 합격 허용",
    "marked": "확인함 · 표시 있음", "combined": "사진 전체와 타일", "lot": "LOT", "camera": "카메라", "taken": "촬영 시각",
    "no_defect": "불량 없음", "revise": "표시 고치기",
    "missed_defect": "불량 누락", "extra_label": "불량이 아닌 곳 표시", "wrong_class": "불량 종류 다름",
    "inaccurate_region": "위치·크기 부정확", "definition_mismatch": "정의서 기준과 다름",
    "unclear_photo": "사진으로 판단 불가", "other": "기타",
    "miss_bound_exceeded": "놓친 불량 비율 목표 충족 여부 미확인", "independent_defect_missed": "시험에서 놓친 불량 있음",
    "no_independent_defect_check": "따로 둔 불량 사진으로 시험하지 않음",
    "calibration_defect_missed": "기준을 맞출 때 놓친 불량 있음", "scratch_initialization": "사전 학습 파일 없이 학습",
    "pretrained_required": "사전 학습 파일 없이 학습해 운영 모델로 지정할 수 없음",
    "coco": "COCO", "yolo": "YOLO", "voc": "Pascal VOC", "labelme": "LabelMe", "yolo_obb": "YOLO 회전 박스",
    "dota": "DOTA (회전 박스)", "label": "이름표 바꾸기",
}


def display(field, value, schema):
    if value is None:
        return "없음"
    if type(value) is bool:
        if field == "reviewed":
            return "확인 완료" if value else "확인 전"
        if field == "partChecked":
            return "확인함" if value else "확인하지 않음"
        return "사용" if value else "사용 안 함"
    if isinstance(value, str):
        if field in {"texts", "allowed", "expected", "pattern"} and (not value or value != value.strip()):
            return json.dumps(value, ensure_ascii=False)
        if field == "mode" and value == "team":
            return "팀 전체"
        if field == "action" and "edit_accept" in schema.get("enum", ()):
            return PRELABEL_ACTIONS.get(value, value)
        if field == "verdict" and value in ("OK", "NG"):
            return CHOICES[value]   # a verdict of a part; a sorting class called "NG" is a decision, not a verdict
        if field == "certainty":
            return PRELABEL_ORDER.get(value, value)
        if field == "variant" or schema.get("enum"):
            return CHOICES.get(value, value)
        return value if value.strip() else "빈 값"
    if field in {"missRateTarget", "targetReviewShare", "reviewRate", "passToFailRate", "inputRelativeChange",
                 "roiFraction", "pasteFraction", "realFraction"}:
        return format((Decimal(str(value)) * 100).normalize(), "f") + "%"
    if field == "secondCheckPercent":
        return "켜짐" if value else "꺼짐"   # a switch: the number is how it is stored
    unit = {"fieldAuditPercent": "%", "fieldPendingHours": "시간",
            "expectedIntervalSeconds": "초", "quietSeconds": "초", "activeMs": "ms", "visibleMs": "ms"}.get(field, "")
    number = str(int(value)) if type(value) is float and value.is_integer() else str(value)
    return number + unit

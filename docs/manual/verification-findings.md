# 매뉴얼·코드 대조 결과 및 화면 계약 불일치 목록

2026년 12월 4일(기준 커밋 `2c349846`)에 화면과 서버의 약속이 어긋난 항목을 적은 내부 기록입니다. 2026년 12월 22일에 `b7b1ccc3`의 코드로 다시 대조했습니다. **당시의 불일치 10건은 모두 고쳐졌고, 코드 주석 한 줄만 남았습니다.** 제품 도움말에는 넣지 않습니다. 이후의 대조 결과는 [관리자 설명서 대조](../rebuild/manual-audit-admin-2026-12-22.md)에 있습니다.

## 1. 문서와 코드가 어긋났던 항목

| 항목 | 현재 코드 |
| --- | --- |
| 검출·분할의 현장 근거 기록과 자동 합격 | 검출·분할도 현장 근거로 판단합니다(`backend/api/v2/localization_gate.py`의 `policy`, `dense=True`). 검증에서 찾은 불량 위치가 10%를 넘고 승인된 사전 학습 파일로 시작한 모델이어야 하며, 목표 5%에서 놓친 불량이 없을 때 현장 불량 부품 97개가 필요합니다(`backend/api/v2/sequential_gate.py`). 저장 평가 등 다른 조건도 충족해야 합니다. |
| 담당자의 조기 허용(`먼저 허용`) | 어떤 검사 유형에도 없습니다. 서버가 요청을 거절하고 이전 버전이 남긴 허용을 해제합니다(`backend/api/v2/exception_policy.py`). 12월 4일 기록은 검출·분할에만 없다고 적었으나 지금은 사실이 아닙니다. |
| 용어집의 `따로 확인한 불량` | 합격선을 고정한 뒤 현장에서 확인한 불량만 셉니다(`web/src/api/passEvidence.ts`의 `PassEvidence` 설명, `backend/api/v2/field_evidence.py`). |

## 2. 화면·메시지·어댑터와 백엔드 계약

| 번호 | 12월 4일의 불일치 | 상태 | 현재 근거 |
| --- | --- | --- | --- |
| 1 | 모델 패키지 화면이 내려받는 순간의 자동 합격 상태를 약속함 | 해결됨 | `web/src/messages.ts`의 `idleBody`가 합격 후보를 항상 재검으로 보낸다고 안내합니다. 서버도 `suspendOK=True`로 고정합니다(`backend/api/v2/packages.py`). |
| 2 | 근거 부족 보류에서 불량 사진 추가와 재학습을 권함 | 해결됨 | `web/src/domain/nextStep.ts`의 `holdAction`이 현장 근거 사유를 `검사 결과 확인`으로 보냅니다. `web/src/messages.review.ts`의 `heldLead`에서 재학습 권유를 뺐습니다. |
| 3 | `근거 보기`에 `overdue_audit`, `unverifiable_inputs` 사유가 없음 | 해결됨 | `web/src/messages.evidence.ts`의 `reason` |
| 4 | 재검 이유 목록에 새 보류 사유 네 개가 없음 | 해결됨 | `web/src/messages.ts`의 검사 사유 목록 |
| 5 | 프로젝트 설정에 표본 확인 기한 입력이 없음 | 해결됨 | `web/src/screens/access/ProjectSettings.tsx`의 `표본 확인 기한 (시간)`. 서버의 범위는 1~168시간입니다(`backend/api/v2/field_settings.py`). |
| 6 | 목표를 강화하기 전에 합격한 판정 번호를 표시하지 않음 | 해결됨 | `web/src/screens/access/ProjectSettings.tsx`의 `passesBeforeTightening` |
| 7 | 검사 기준 설명이 목표 변경의 적용 시점을 잘못 설명함 | 해결됨 | `web/src/messages.ts`의 `policyFrozen`이 판정 시점의 설정에 따른다고 안내합니다. |
| 8 | 등록한 모델·합격선 수와 현장 검증으로 열린 수를 표시하지 않음 | 해결됨 | `web/src/screens/result/PassEvidence.tsx`의 `이 프로젝트의 모델·합격선` |
| 9 | 가짜 어댑터가 예전 59개 식과 60개 예시를 씀 | 해결됨 | `web/src/api/fake/evidence.ts`가 `domain/sequentialGate.ts`를 쓰고 예시는 97개입니다. |
| 10 | 표본 기한 초과 알림이 다른 알림에 가려짐 | 해결됨 | `web/src/screens/StartScreen.tsx`가 `overdueAudit`를 가장 먼저 정렬합니다. |

부수 항목도 정리되었습니다. 현장 근거의 단위는 `불량 부품 N개`로 통일했고, 저장 안내는 저장한 항목의 이름을 표시하며, `web/src/api/passEvidence.ts`의 설명은 현장에서 확인한 불량만 센다고 적습니다. `web/src/domain/fieldNotice.ts`의 `basis` 주석도 같은 뜻으로 고쳤습니다.

당시의 상세 문구와 줄 번호는 저장소 이력의 이 파일에서 볼 수 있습니다.

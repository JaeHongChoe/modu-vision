# 매뉴얼·코드 대조 결과 및 화면 계약 불일치 목록

기준 커밋: `2c349846` (`rebuild/web-simple`, 2026년 12월 4일). 제품 코드는 수정하지 않고, 백엔드 계약([API 계약](../rebuild/api-v2.md), `web/src/api/generated.ts`, `backend/api/v2/`)과 프런트엔드 화면·메시지 파일을 대조한 결과입니다.

## 1. 문서와 코드가 어긋난 항목 (코드 기준으로 매뉴얼 반영)

1. **검출·분할의 현장 근거 기록과 자동 합격 개방 여부**
   - 이전 검토 문서([독립 검토](../research/review-pass-gate.md) 발견 1)에는 검출·분할이 사진별 점수와 합격 후보 여부를 기록할 때까지 계속 보류된다고 적혀 있습니다.
   - 실제 코드(`backend/api/v2/localization_gate.py:24-27`, `backend/api/v2/field_evidence.py:41-52, 130-156`, `backend/tests/test_field_evidence.py:226-263`)는 이미 검출·분할에 `dense=True`를 설정해 사진별 최대 확신도(`photoScore`, 없으면 0)와 합격 후보 여부(`wouldPass`)를 기록합니다. 위치 검증(10% 초과)과 승인된 사전 학습 파일 요건을 충족한 뒤 현장 불량 97묶음(목표 5%·무미검 기준)이 모이면 자동 합격이 열립니다. 다만 검출·분할은 담당자 조기 허용(`autoOkOverride`)을 허용하지 않습니다(`field_evidence.py:52`).
   - [자동 합격이 열리기까지](auto-pass.md), [품질 담당자 안내](quality.md), [관리자 안내](administrator.md)는 실제 코드 기준으로 작성했습니다.
2. **검출·분할의 프로젝트 설정 화면 표시 범위**
   - 기존 [자동 합격이 열리기까지](auto-pass.md)와 [관리자 안내](administrator.md)는 검출·분할의 프로젝트 설정 화면에 `먼저 허용` 구역만 표시된다고 적었습니다.
   - 실제 코드(`web/src/screens/access/ProjectSettings.tsx:96-99`, `web/src/screens/result/PassEvidence.tsx:555-558`)는 분류·이상 영역·검출·분할 네 작업 모두에 `목표 미검률 (%)`과 `표본 확인 비율 (%)`을 표시하며, 검출·분할에서는 `먼저 허용`을 막습니다. 두 매뉴얼을 코드 기준으로 고쳤습니다.
3. **용어집의 `따로 확인한 불량` 정의**
   - 기존 [용어집](glossary.md)은 학습 때 검증한 불량과 현장에서 확인한 불량이 함께 쌓인다고 적었습니다.
   - 실제 코드(`backend/api/v2/field_evidence.py:75`, `docs/rebuild/api-v2.md:960`)는 합격선 고정 뒤 현장에서 확인한 독립 불량(`caught + missed`)만 분모로 셉니다. 용어집을 코드 기준으로 고쳤습니다.

## 2. 화면·메시지·어댑터 대 백엔드 계약 불일치 목록

아래 10건은 현재 화면이나 어댑터가 백엔드 계약(`backend/api/v2/`, `docs/rebuild/api-v2.md`, `web/src/api/generated.ts`)과 어긋나거나 새 계약 필드를 반영하지 못한 항목입니다.

### 1) 모델 패키지 화면이 "내려받는 순간의 자동 합격 보류 상태"를 약속함

- **위치**: `web/src/messages.ts:2015` (`modelPackage.idleBody`)
- **현재 문구**: `서버가 모델을 패키지로 묶는 동안 기다려야 합니다. 판정 기준과 자동 합격 보류 상태는 내려받는 순간의 값이 담깁니다. 이후 기준을 바꾸면 패키지를 다시 만들어야 합니다.`
- **백엔드 계약**: `backend/api/v2/packages.py:39`는 독립 실행용 패키지가 서버 원장의 무작위 표본과 현재 허용 상태를 조회할 수 없으므로 항상 `suspendOK=True, passHoldReason="live_field_gate_required"`로 고정합니다.
- **수정 문구**: `서버가 모델을 패키지로 묶는 동안 기다려야 합니다. 판정 기준은 내려받는 순간의 값이 담기며, 독립 실행용 패키지는 서버 표본 확인을 조회할 수 없어 합격 후보를 항상 재검으로 보냅니다. 이후 기준을 바꾸면 패키지를 다시 만들어야 합니다.`

### 2) 보류 중 주 행동 단추와 안내 문구가 "불량 사진 추가 후 재학습"을 권함

- **위치**:
  - `web/src/screens/result/PassEvidence.tsx:88-92, 123-131`
  - `web/src/messages.evidence.ts:64-65` (`addDefects`, `addDefectsAfter`)
  - `web/src/messages.review.ts:36-37` (`applyBar.heldLead`)
- **현재 동작·문구**: `reason === 'miss_bound_exceeded'`일 때 검출·분할만 `검사 결과 확인`으로 보내고, 분류·이상 영역은 `불량 사진 추가`(`추가한 뒤 다시 학습하면 자동 합격 여부를 새로 판단합니다.`)를 주 단추로 띄웁니다. `applyBar.heldLead`도 `자동 합격 보류 중이므로 폴더 검사의 합격 후보도 사람이 확인합니다. 먼저 위에서 불량 사진을 추가해 다시 학습하기를 권합니다.`라고 안내합니다.
- **백엔드 계약**: `backend/api/v2/field_evidence.py:75`와 `docs/rebuild/api-v2.md:960`에 따라 자동 합격은 학습·검증 사진이 아니라 합격선을 고정한 뒤 **현장에서 확인한 독립 불량**으로만 열립니다. 불량 사진을 추가해 다시 학습하면 새 모델이 되어 현장 근거가 0묶음부터 다시 시작합니다.
- **수정 방향 및 문구**:
  - `PassEvidence.tsx:88-90`에서 `miss_bound_exceeded` 보류 시 분류·이상 영역도 `검사 결과 확인`(`checkInspections`)으로 안내합니다(`no_training_pass_cutoff`·`insufficient_localization`만 `불량 사진 추가`).
  - `web/src/messages.review.ts:37` (`applyBar.heldLead`): `자동 합격 보류 중이므로 폴더 검사의 합격 후보도 사람이 확인합니다. 현장에서 확인한 불량 근거가 목표를 충족하면 자동 합격이 열립니다.`

### 3) `근거 보기` 상세 사유에 `overdue_audit`와 `unverifiable_inputs`가 빠짐

- **위치**: `web/src/messages.evidence.ts:75-87` (`evidence.reason`), `web/src/screens/result/PassEvidence.tsx:178`
- **현재 동작**: `overdue_audit` 또는 `unverifiable_inputs`로 보류된 상태에서 `근거 보기`를 펼치면 `M.reason[e.reason]`이 없어 `M.reason.other`(`근거가 부족합니다.`)가 표시됩니다.
- **백엔드 계약**: `backend/api/v2/field_evidence.py:86-89`, `docs/rebuild/api-v2.md:960`은 `overdue_audit`와 `unverifiable_inputs`를 독립된 보류 사유로 반환합니다.
- **추가 문구** (`web/src/messages.evidence.ts`의 `evidence.reason`):
  - `overdue_audit`: `확인 기한을 넘긴 무작위 표본이 남아 있습니다. 대기 중인 표본을 확인하면 보류 조건을 다시 평가합니다.`
  - `unverifiable_inputs`: `학습과 기준 설정에 사용한 사진의 해시를 확인할 수 없어 자동 합격을 열 수 없습니다.`

### 4) 검사 사진의 재검 이유 목록에 새 보류 사유 코드가 빠짐

- **위치**: `web/src/messages.ts:1846-1863` (`inspection.reasons`)
- **현재 동작**: `overdue_audit`, `unverifiable_inputs`, `scratch_initialization`, `insufficient_localization` 코드가 없어, 해당 사유로 재검된 사진에 일반 문구(`reasonUnknown`: `확인이 필요한 사진이어서 재검으로 보냈습니다.`)가 표시됩니다.
- **백엔드 계약**: `backend/api/v2/field_evidence.py:86-89`, `backend/api/v2/localization_gate.py:12-21`이 이 네 코드를 반환합니다.
- **추가 문구** (`web/src/messages.ts`의 `inspection.reasons`):
  - `overdue_audit`: `확인 기한을 넘긴 무작위 표본이 있어 자동 합격을 보류했습니다.`
  - `unverifiable_inputs`: `학습과 기준 설정에 사용한 사진을 확인할 수 없어 자동 합격을 보류했습니다.`
  - `scratch_initialization`: `사전 학습 파일 없이 만든 모델이라 자동 합격을 보류했습니다.`
  - `insufficient_localization`: `검증에서 불량 위치를 충분히 찾지 못해 자동 합격을 보류했습니다.`

### 5) 프로젝트 설정 화면에 표본 확인 기한(`fieldPendingHours`) 입력이 없음

- **위치**: `web/src/screens/access/ProjectSettings.tsx:282-407` (`FieldEvidenceSettings`), `web/src/messages.evidence.ts:277-299`
- **현재 동작**: `fieldAuditPercent`와 `goodOnlyStartingMode`만 읽고 저장하며, `fieldPendingHours`를 표시하거나 수정하는 입력 칸이 없습니다.
- **백엔드 계약**: `backend/api/v2/review_queue.py:228-244`, `web/src/api/generated.ts:583-587`에서 `fieldPendingHours`(기본 24시간, 1~168시간 정수)를 읽고 `PUT /review/field-settings`로 저장할 수 있습니다.
- **추가 문구 예시** (`web/src/messages.evidence.ts`의 `evidence.settings`):
  - `pendingHoursLabel`: `표본 확인 기한 (시간)`
  - `pendingHoursHint`: `무작위로 뽑힌 표본을 이 시간 안에 확인하지 않으면 자동 합격을 보류합니다. 1~168 사이로, 기본은 24시간입니다. 이미 뽑힌 표본의 기한은 늘어나지 않습니다.`
  - `pendingHoursRange`: `1~168 사이의 정수로 입력하십시오.`

### 6) 목표 미검률 강화 후 이미 자동 합격한 결정 번호(`passesBeforeTightening`)를 표시하지 않음

- **위치**: `web/src/screens/access/ProjectSettings.tsx:164-167`, `web/src/api/http/index.ts:836-840`
- **현재 동작**: `목표 미검률 (%)`을 낮춰 저장해도 `저장했습니다. 결과 화면의 자동 합격 판단에 반영됩니다.` 한 줄만 보여 주고, 서버가 반환하는 `passesBeforeTightening`을 읽거나 표시하지 않습니다.
- **백엔드 계약**: `backend/api/v2/routes.py:186-189, 415-417`, `web/src/api/generated.ts:1536`, `docs/rebuild/api-v2.md:960`은 목표 강화 후 담당자용 프로젝트 응답에 `passesBeforeTightening` 결정 번호 목록을 반환합니다.
- **추가 문구 예시** (`web/src/messages.evidence.ts`의 `evidence.settings`):
  - `passesBeforeTightening`: `(n: number) => \`목표를 강화하기 전에 자동 합격으로 기록된 판정이 ${ko(n)}건 있습니다. 이미 내린 판정은 유지됩니다.\``

### 7) 검사 기준 접힘의 `policyFrozen`이 목표 변경의 즉시 적용을 부정확하게 설명함

- **위치**: `web/src/messages.ts:1815-1816` (`inspection.policyFrozen`)
- **현재 문구**: `접수한 시점에 고정된 기준입니다. 이후 결과 화면에서 기준을 바꿔도 이 검사에는 적용되지 않습니다.`
- **백엔드 계약**: 모델과 합격선 문턱은 검사 접수 시점에 고정되지만, `backend/api/v2/inspection.py:342`는 현장 근거를 기록할 때마다 최신 프로젝트 설정(`missRateTarget`, `fieldAuditPercent`, `fieldPendingHours`, `autoOkOverride`)을 읽어 진행 중인 검사의 남은 사진에 즉시 적용합니다(`docs/rebuild/field-evidence.md:42`).
- **수정 문구**: `모델과 판정 기준은 접수 시점에 고정됩니다. 다만 프로젝트 설정의 목표 미검률과 표본 설정을 바꾸면 진행 중인 검사의 남은 사진부터 바로 적용됩니다.`

### 8) `근거 보기`에 프로젝트 등록 단위 수·검증 개방 단위 수(`registeredUnits`, `verifiedOpenedUnits`)가 표시되지 않음

- **위치**: `web/src/api/passEvidence.ts:144-155, 215-227`, `web/src/screens/result/PassEvidence.tsx:180-250`
- **현재 동작**: 서버가 보내는 `registeredUnits`와 `verifiedOpenedUnits`를 어댑터가 읽지 않아 화면에 표시되지 않습니다.
- **백엔드 계약**: `backend/api/v2/field_evidence.py:406`, `web/src/api/generated.ts:1177-1178`, `docs/rebuild/api-v2.md:960`은 여러 모델·합격선 시도에 따른 오개방 위험을 투명하게 보여 주기 위해 두 숫자를 함께 제공합니다.
- **추가 문구 예시** (`web/src/messages.evidence.ts`의 `evidence.field`):
  - `units`: `(registered: number, opened: number) => \`이 프로젝트에서 등록한 모델·합격선 ${ko(registered)}개 중 현장 검증으로 열린 단위 ${ko(opened)}개\``

### 9) 가짜 어댑터(`fake/evidence.ts`)가 개편 전 단일 시점 59묶음 식과 60묶음 개방 예시를 그대로 사용함

- **위치**: `web/src/api/fake/evidence.ts:21-41, 84-94`
- **현재 동작**: `upper95`와 `neededMore`가 개편 전 단일 시점 Clopper-Pearson 식(`Math.ceil(Math.log(0.05) / Math.log1p(-target))`, 목표 5%에서 59묶음)을 계산하며, `OPEN_GATE`가 `defects: 60, misses: 0`을 자동 합격 허용 예시로 사용합니다.
- **백엔드 계약**: `backend/api/v2/sequential_gate.py:4-22`와 `web/src/domain/sequentialGate.ts:1-15`의 순차 규칙에서 목표 5%·무미검 개방은 **97묶음**이며 60묶음은 여전히 보류 상태입니다.
- **수정 방향**: `fake/evidence.ts`가 `domain/sequentialGate.ts`의 `fieldUpper95`·`fieldNeeded`를 사용하도록 맞추고, `OPEN_GATE`의 `defects`를 `97` 이상으로 올립니다.

### 10) `오늘` 알림 정렬에서 시각이 없는 `overdue_audit` 알림이 다른 프로젝트의 오래된 알림에 가려짐

- **위치**: `web/src/screens/StartScreen.tsx:126-129`
- **현재 동작**: `FieldNoticeLine`은 알림을 `(b.notice.time ?? '').localeCompare(a.notice.time ?? '')`로 정렬해 맨 앞 1건만 표시합니다. `backend/api/v2/home_summary.py:122-125`가 만드는 `overdue_audit`와 `good_only_default_held` 알림에는 `time`이 없으므로(`null`), 다른 프로젝트에 시각이 붙은 이전 알림(예: 오래전 `opened` 알림)이 있으면 기한 초과 보류 알림이 가려집니다.
- **수정 방향**: `overdueAudit` 알림은 시각 유무와 관계없이 최우선으로 정렬해 담당자에게 먼저 보이도록 합니다.

### 부수적 용어·단위 정리 (참고)

- `web/src/messages.evidence.ts:60, 62, 102, 208, 294`: 같은 카드와 설정에서 `묶음`(`progress`, `summary.open`)과 `개`(`progressCount`, `progressLabel`, `fact.neededValue`, `release.neededValue`, `settings.mode.hold_until_verified.cost`)가 섞여 있습니다. 모두 `묶음`으로 통일하는 편이 일관됩니다.
- `web/src/messages.evidence.ts:298` (`settings.fieldSaved`): 양품만 시작 방식만 바꿔 저장해도 `저장했습니다. 다음 검사부터 이 비율로 뽑습니다.`가 표시됩니다. `저장했습니다. 현장 표본과 시작 설정에 반영됩니다.`로 고치면 두 설정 모두에 맞습니다.
- `web/src/api/passEvidence.ts:54` 및 `web/src/domain/fieldNotice.ts:32` 주석: `defects·misses는 검증 + 현장 확인을 합친 값`이라고 적혀 있으나, 실제 백엔드는 현장 불량만 셉니다.

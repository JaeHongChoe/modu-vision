# 화면 문구 점검 · 2026-12-22

판정: 문구는 대체로 합니다체이고 상태·사유·다음 조치를 갖추고 있었으나, 같은 것을 두 이름으로 부르는 곳과 구어체, 근거보다 강하게 읽히는 문장이 남아 있어 네 묶음에서 218줄을 고쳤습니다.
안전과 관련해 가장 중요한 수정은 자동 합격과 평가 결과가 "불량을 놓치지 않는다"로 읽히지 않게 한 것이며, 판정·키·배치는 바꾸지 않았습니다.
어떤 유형에도 없는 담당자 예외를 설명하던 문구와 단추는 후속 작업에서 지웠습니다. 남긴 문구와 까닭은 4절, `확인 대기`로 통일한 문구는 6절, 시험 결과는 8절에 있습니다.

## 1. 바꾼 수

`web/src/messages*.ts`에서 새로 쓴 한글 문구 줄의 수입니다(커밋별 diff 기준, 시험 파일 제외). 한 줄에서 낱말 하나만 바꾼 경우도 1로 셉니다. 검사 영역의 한 줄은 두 묶음에서 고쳐 두 번 셌으므로 표의 합은 219이고, 시작 커밋과 비교한 실제 수는 218입니다.

| 묶음 | 커밋 | 화면 | 줄 |
| --- | --- | --- | --- |
| 1. 검사자의 일상 화면 | `75f9c951e` | 재검, 라인 재검, 두 사람 확인, 오늘, 운영 현황, 처리 시간 | 66 |
| 2. 품질 담당자 | `b00f9ead8` | 결과 확인, 기준 맞춤, 자동 합격 근거, 변화 감지, 평가 도표 | 68 |
| 3. 라벨링과 학습 | `2c6f157b0` | 사진과 이름표, 스냅샷, 검사 영역, 문자 읽기, 학습, 고급 학습, 화질 개선 | 62 |
| 4. 관리와 설치 | `700ead806`, `00d4e2222` | 관리 요약, 사용자, 서버 폴더, 사전 학습 파일, 실행 가속, 도움말, 도우미 | 23 |

## 2. 가장 중요한 수정 열 가지

위치는 첫 점검을 마친 `237a58394`의 줄 번호입니다. 3절도 같습니다.

| 순위 | 위치 | 이전 | 이후 | 까닭 |
| --- | --- | --- | --- | --- |
| 1 | `web/src/messages.evidence.ts:68` | 현장에서 확인한 불량 부품 N개로 놓친 불량이 목표 범위 안에 있음을 확인했습니다. | 현장에서 확인한 불량 부품 N개를 근거로 놓칠 수 있는 비율(95% 신뢰)이 목표 이내입니다. 불량을 놓치지 않는다는 뜻은 아닙니다. | 통계적 상한을 확인된 사실처럼 말했다 |
| 2 | `web/src/messages.review.ts:203` | 평가 사진의 불량은 모두 찾았습니다. 현장에 쓰기 전에 현장 사진으로 한 번 더 확인하십시오. | 평가 사진에서 놓친 불량이 없습니다. 현장에서도 놓치지 않는다는 뜻은 아니므로 사용하기 전에 현장 사진으로 확인하십시오. | 평가 결과가 현장 보증으로 읽혔다 |
| 3 | `web/src/messages.drift.ts:42` | 최근 사진 N장이 평가 사진과 같은 범위에 있습니다. | 최근 사진 N장에서 기준을 벗어난 변화가 감지되지 않았습니다. | 감지하지 못한 것과 변화가 없는 것은 다르다 |
| 4 | `web/src/messages.evidence.ts:77,79,245,247,337` | 자동 합격을 닫았습니다 / 엽니다 | 자동 합격을 보류했습니다 / 허용합니다 | 같은 상태를 허용·보류와 열림·닫힘 두 가지로 불렀다 |
| 5 | `web/src/messages.evidence.ts:56,132,144,179,182` | 놓침 상한 | 놓칠 수 있는 비율(95% 신뢰) | 용어집의 이름과 달랐다 |
| 6 | `web/src/messages.evidence.ts:164` | 지금 근거로는 X 이하라고만 말할 수 있습니다 (목표 Y 이하) | 현재 근거로 X 이하 (목표 Y 이하 · 미충족) | 목표를 충족했는지가 보이지 않았다 |
| 7 | `web/src/messages.field.ts:12,231` | 변화 감지 | 날짜별 판정 변화 | 자동 합격을 보류하는 변화 감지와 보기만 하는 날짜별 화면이 같은 이름이었다 |
| 8 | `web/src/messages.weak.ts:146`, `web/src/messages.field.ts:225` | 사진을 더 넣으면 위치가 나아집니다 / 현장 조건을 배운 모델을 만들 수 있습니다 | 추가해 다시 학습한 뒤 위치를 다시 확인하십시오 / 평가 결과를 현재 운영 모델과 비교하십시오 | 재학습의 효과를 약속했다 |
| 9 | `web/src/messages.line.ts:281,290`, `web/src/messages.review.ts:153` | 이전 판정 유지 · 기계 판정 | 이전 판정을 이어받음 · 모델 판정 | 같은 것을 두 이름으로 불렀다 |
| 10 | `web/src/messages.line.ts:334` 외, `web/src/messages.timing.ts` | 폴더를 지켜봅니다 · 멈추는 중 · 잰 값 · 쟀습니다 | 폴더를 감시합니다 · 중지하는 중 · 측정한 값 · 측정했습니다 | 구어체 |

## 3. 문구와 코드가 맞는 것

코드를 읽어 확인했습니다. 실행해 확인한 것은 아닙니다.

- 놓친 불량이 확인되어도 놓칠 수 있는 비율이 목표 이내이면 자동 합격이 유지된다는 안내(`web/src/messages.evidence.ts:342`)는 `backend/api/v2/field_evidence.py:239`의 `stop_reason`과 맞습니다.
- 변화 감지의 최근 200장, 최소 100장, 98% 범위는 `backend/api/v2/drift_watch.py`의 값과 같습니다.
- 모델이 본 곳은 표시만 하고 판정에 쓰지 않는다는 안내는 `backend/api/v2/explanations.py`와 맞습니다.
- 0.4초 안의 합격을 받지 않는다는 안내는 `backend/api/v2/inspection.py:2106-2113`과 맞습니다. 표시 시간을 보내지 않은 요청은 거절하지 않으며, 검토 속도 화면도 그렇게 적습니다.
- 맡은 지 30분 뒤 자동 해제(`backend/api/v2/review_claims.py:13`), 이름표 미리보기 30분과 256 MiB(`backend/api/v2/label_exchange.py:38-39`), 가속 실행의 허용 오차 0.001과 90%(`backend/api/v2/acceleration.py:43-44`), 라인 키의 1분 120회(`backend/api/v2/line_keys.py:248`)는 코드와 같습니다.

## 4. 코드가 뒷받침하지 않던 문구 (후속 작업에서 고침)

### 4.1 담당자가 먼저 허용하는 자동 합격 (`94f7918fb`)

서버는 모든 유형에서 예외를 거절하고(`backend/api/v2/exception_policy.py`), 이전 버전에 저장된 허용은 서버를 올리거나 프로젝트를 열거나 복원할 때 해제합니다. 따라서 지금 허용된 상태를 표시할 일은 없습니다. 다만 과거의 기록은 바꾸지 않으므로 그 기록을 읽는 화면에는 문구가 필요합니다.

**남긴 문구와 까닭**

| 문구 | 읽는 기록 |
| --- | --- |
| `messages.operation.ts`의 `overview.passCriterion.manager_exception`, `legacy_allowance`, `storedException`, `messages.ts`의 `inspection.policyOverride` | 검사를 접수할 때의 기준은 검사 기록에 고정되어 있어, 이전 버전에서 접수한 검사는 예외를 허용한 채로 남아 있습니다. |
| `messages.operation.ts`의 `history.allowed`, `storedOnly`, `withdrawn`, `approvedField` | 운영 모델 지정 이력의 예외 허용과 해제 기록 |
| `messages.operation.ts`의 `exceptionWithdrawn` | 서버를 올릴 때 해제한 설정의 수와 시각 |
| `messages.routing.ts`의 `automatic_pass_override_revoked` | 사진별로 저장된 재검 사유 |
| `messages.evidence.ts`의 `notice.unverifiedOpened`, `notice.goodOnlyFirstMiss` | 저장된 현장 알림 가운데 마지막 한 건. 앞의 문장은 현재형이어서 이전 버전의 기록이고 지금은 적용하지 않는다고 고쳤습니다. |
| `messages.evidence.ts`의 `settings.mode.pass_while_unverified` | 도우미의 지난 요청에 남은 이전 설정값. 설정 화면은 이 값을 제공하지 않습니다. |
| `messages.ts`의 `anomaly.enable`, `anomaly.disable`, `tool.anomaly_auto_ok` | 도우미의 지난 요청. 도우미의 도구 목록에 이 작업이 아직 있습니다(4.4절). |

**지운 것**

- 프로젝트 설정의 먼저 허용 구역과 확인 대화상자(`AutoPassRelease`), 이상 탐지 결과의 허용 사유 입력란, 단추, 확인 창(`AutoOkNotice`). 이상 탐지 결과에는 보류 안내만 남습니다.
- 허용 상태의 이름과 문장(`state.released`, `state.unverified`, `summary.released`, `summary.unverified`), 허용·해제 단추와 결과 문장, `release` 대화상자의 문구, `releaseRefused`, 오늘 화면의 `flag.manager_release`, `flag.unverified_pass`, 운영 모델 지정 창의 예외 해제 안내.
- 허용을 요청하던 웹 함수(`setAnomalyOverride`)와 가짜 서버의 대응 코드.

화면의 상태 계산도 단순해졌습니다. 보류 사유가 있으면 언제나 `보류`이고, 양품만으로 기준을 정해 검증되지 않은 모델은 사유가 없더라도 `불량 검증 없음`입니다. 서버가 현장 검증을 확인하지 못한 허용을 보내면 오늘 화면은 `자동 합격 허용 · 불량 검증 없음`으로 표시합니다. 현재 서버는 이런 응답을 보내지 않지만, 검증된 허용으로 읽히지 않게 했습니다.

### 4.2 예외가 없는 유형을 이상 탐지로 한정한 문구 (`94f7918fb`)

`settings.noException`으로 옮기고 "어떤 검사 유형에서도 자동 합격 예외를 허용하지 않습니다."로 시작하게 고쳤습니다. 자동 합격 근거가 있는 모든 유형의 프로젝트 설정에 같은 문장이 나옵니다. 목표 미검률을 바꾸면 "담당자의 조기 허용을 해제합니다"라고 하던 두 문장에서도 그 부분을 뺐습니다.

### 4.3 사내망 밖으로 나가지 않는다는 문구 (`2fab5f7d9`)

도우미 패널의 문장에 조건을 적었습니다. 허용 네트워크가 기본 설정이면 사내망 밖으로 나가지 않으며, 설치 관리자가 바꾸면 달라질 수 있다고 표시합니다. 같은 단정을 하던 공급자 선택 설명과 관리자 설명서도 맞췄습니다.

이 문장은 독립 검토에서 다시 고쳤습니다. 기본 범위에 공유 주소도 들어 있어 사내망 안에 머문다고 말할 수 없습니다. 지금 문장은 10.1의 4번을 보십시오.

### 4.4 고치지 않은 코드

- `backend/assistant/local_provider.py:29-37`(`DEFAULT_NETWORKS`), `:78-85`(`networks`), `:88-92`(`allowed`): `MODU_ASSISTANT_LOCAL_NETWORKS`에 공인 주소 범위를 넣어도 막거나 알리지 않습니다. 기본값에는 통신사와 가상 사설망이 쓰는 공유 주소 `100.64.0.0/10`도 들어 있어, 그런 망을 쓰는 곳에서는 기본 설정이라도 상대가 사내 서버인지 확인해야 합니다.
- 도우미의 `anomaly_auto_ok` 작업: `backend/assistant/route_policy.py:105,203`, `backend/assistant/runtime.py:134,350`, `backend/assistant/tool_help.py:114`. 허용 요청은 서버가 409로 거절하지만 도구 목록에는 남아 있어, 도우미가 거절될 승인을 제안할 수 있습니다.
- `backend/api/v2/home_summary.py:65,219-220`과 `backend/api/v2/response_models.py:561`의 응답 형식에는 `manager_release`와 `unverified_pass`가 남아 있습니다.

## 5. 문구 파일 밖의 옛말

**고친 것 (`076f7d2e5`, 문구만)**

- "놓침 상한" → "놓칠 수 있는 비율(95% 신뢰)": `backend/api/v2/decision_reasons.py`, `backend/api/v2/report_cover.py`
- "자동 합격이 열립니다" → "자동 합격을 허용합니다", "이미지 개선" → "사진 복원": `backend/api/v2/exception_policy.py`
- "잴 사진" → "측정할 사진": `backend/api/v2/model_timing.py`
- "나누어 쓰이면" → "다른 작업과 서버를 함께 사용하면": `backend/api/v2/training_cost.py`, `docs/manual/quality.md`
- "스냅샷 지우기" → "스냅샷 삭제", "자동 양품 통과 예외 변경" → "자동 합격 허용 변경": `backend/assistant/runtime.py`, `docs/manual/data-organize.md`

**쓰지 않는 문구:** `applyBar.missedLead`는 단위 시험만 읽고 있어 지웠습니다(`7578ffe14`). 처음 점검에서 함께 적은 `lineReview.waiting`은 잘못 본 것입니다. `web/src/screens/inspection/LineReview.tsx:418`이 `M.waiting`으로 읽으므로 남겼습니다.

**남긴 것**

- "모델이 참고한 영역 표시"(`web/src/messages.ts`의 `sortingOverlay`)와 "모델이 본 곳 표시"(`web/src/messages.explanation.ts:11`)는 서로 다른 단추인데 이름이 비슷합니다. 앞의 단추도 근거 지도 단추와 같은 재검 화면(`ReviewMode.tsx`)에 있고 그 화면을 다른 작업에서 고치는 중이라 이름을 바꾸지 않았습니다. 서버의 표시 이름은 "모델이 참고한 위치"(`backend/api/v2/explanations.py:41`)입니다.
- 설명서 제목 "자동 합격이 열리기까지"(`docs/manual/auto-pass.md`, `web/src/messages.help.ts`)는 쪽 이름이라 그대로 두었습니다.

## 6. `확인 대기`로 통일한 문구 (`e2e68a120`, `b24e037ca`)

`재검 대기`, `남은 재검`, `미확정 재검`은 모두 아직 사람이 확정하지 않은 사진의 수(`backend/api/v2/review_counts.py`의 `inspected()["waiting"]`과 같은 규칙)를 가리켰습니다. 화면, 도우미, 서버 보고서, 설명서와 README에서 `확인 대기`로 바꿨습니다. **세 낱말이 다른 수를 가리킨 곳은 없었습니다.** 다만 세는 범위는 자리마다 다릅니다.

| 자리 | 범위 |
| --- | --- |
| 검사 기록, 검사 화면, 한 장씩 확인, 도우미의 검사 진행 | 그 검사 하나. 다른 사람이 맡은 사진과 처리하지 못한 사진을 포함합니다. 한 장씩 확인의 수는 서버 응답을 기다리지 않고 줄어듭니다. |
| 운영 현황의 `삭제한 검사의 확인 대기` | 삭제한 운영 검사, 전체 기간 |
| 검사 목록의 `삭제 당시 확인 대기` | 삭제한 검사 하나. 더 확정할 수 없으므로 지금 할 일로 읽히지 않게 `삭제 당시`를 붙였습니다. |
| 날짜별 판정 변화 | 고른 모델과 기간 |
| 현장 검사 보고서, 종류 분류 보고서 | 보고서를 만든 때의 그 검사. 종류 분류에서 불합격으로 마감한 처리 실패 사진은 `불합격 마감`으로 따로 셉니다. |

장수가 아닌 자리는 용어집의 다른 이름을 썼습니다.

- 목록: `재검 대기 목록` → `재검 목록`, `라인 재검 대기 목록` → `라인 재검 목록`
- 할 일: `다음: 남은 재검 확인` → `다음: 재검 확인`
- 표본만 남았을 때: `검사 목록에 남은 재검은 없습니다.` → `검사 목록의 확인 대기는 0장입니다.` 바로 위의 `표본 확인 대기`와 엇갈려 읽히지 않게 장수로 적었습니다.

고치지 않은 한 곳은 `backend/api/v2/inspection.py:2264`의 "재검 대기 중인 사진만 확정할 수 있습니다."입니다. 판정을 확정하는 경로여서 손대지 않았습니다. 화면은 같은 오류(`already_decided`)에 자체 문구를 보이므로 이 문장은 API를 직접 부를 때만 나옵니다. 코드 주석의 옛 낱말도 그대로 두었습니다.

설명서의 그림 가운데 본문이 장수를 인용하는 재검토 화면(`review-needed.png`)과 현장 검사 보고서(`report-cover-inspection.png`)를 다시 찍었습니다.

## 7. 함께 고친 시험

- 단위 시험: 문구, 설명서, 도우미, 자동 합격 근거, 판정 이름을 확인하는 `web/src`의 시험
- 서버 시험: `test_crosscheck_fixes.py`, `test_operations_stage2.py`, `test_api_v2_report_cover.py`, `test_api_v2_reports.py`
- 가짜 서버 브라우저 시험(`web/e2e/`): adopt, apply, contracts, contracts-capture, design-capture, drift-watch, enhancement, evidence, field-evidence, field, help-report, label-drafts, manual-capture, operation, organize, project-access, result-decision, review-dwell, review-state, review-steady, routing, second-check, train, training-curves
- 실제 서버 브라우저 시험(`web/e2e-http/`): admin-recovery, apply, calibration, enhancement, evaluation-charts, explanation(주석만), field, lifecycle, line, operation, operation-review-order, operation-samples, photo-import-checks, review-state, setting-criteria, storage-refusal, today-single, training-curves, trends, watch-markers
- 팀 서버(`web/e2e-team/`): line-review, roles, second-check, team. 도우미(`web/e2e-assistant/`): journey. 설치 확인 스크립트: `scripts/acceptance/browser.mts`

## 8. 실행한 확인 (독립 검토 전)

모두 개발 서버에서 부하가 40 아래일 때 시작했습니다.

| 확인 | 커밋 | 통과 | 실패 | 건너뜀 |
| --- | --- | --- | --- | --- |
| 웹 단위 시험 전체 | `b24e037ca` | 2043 | 1 | 0 |
| 그 가운데 `src/manualPhrases.test.ts` | `b24e037ca` | 7 | 0 | 0 |
| 그 가운데 문구 시험 묶음(설명서 인용, 도움말, 도우미 포함 45개 파일) | `b24e037ca` | 741 | 0 | 0 |
| 형 검사, eslint(`src`와 브라우저 시험 네 폴더) | `b24e037ca` | 오류 없음 | | |
| 서버 시험 8개 파일(보고서, 집계, 운영 추이, 자동 합격 근거) | `e2e68a120` | 326 | 0 | 0 |
| 가짜 서버 브라우저 시험 전체 | `e2e68a120` | 494 | 0 | 53 |
| 가짜 서버: adopt, apply, operation 다시 실행 | `b24e037ca` | 34 | 0 | 0 |
| 실제 서버: 문구를 바꾼 시험 가운데 11개 파일 | `e2e68a120` | 35 | 2 | 0 |
| 실제 서버: 이번에 바꾼 13개 파일(앞선 실행) | `7578ffe14` | 96 | 3 | 0 |
| 팀 서버 전체 | `e2e68a120` | 77 | 0 | 2 |
| 도우미 전체 | `e2e68a120` | 43 | 0 | 0 |

가짜 서버의 건너뜀 53건은 `MV_SHOTS=1`일 때만 도는 캡처 등입니다.

**실패한 시험**

- `src/styles/hygiene.test.ts` › `전역 스타일 위생 > className 문자열이 정의되지 않은 클래스를 쓰지 않는다`: `web/src/screens/help/FirstGuide.tsx:104`의 `role === 'adminFirst'`를 클래스 이름으로 잘못 읽습니다. 합친 가지의 `b72d24c5b`에서 들어온 것이고 이 작업의 변경이 아니어서 이때는 고치지 않았습니다. 뒤에 원인을 고쳤습니다(10.3).
- `e2e-http/trends.spec.ts:110` `운영 추이: 화면의 숫자가 서버의 결정 기록 집계와 같고, 결정 기록을 사진 이름으로 찾는다`: 때때로 실패합니다. `b24e037ca`에서 3회 중 1회, 이 작업을 시작한 `b7b1ccc33`에서 3회 중 2회 같은 오류(`route.fulfill: Route is already handled!`, 575행)로 실패했습니다. 시험이 응답을 바꾸는 처리기와 화면 이동이 겹치는 문제이고 문구와는 관계가 없습니다.
- `e2e-http/lifecycle.spec.ts:28` `모델 삭제의 거절 이유, 검사 보관·삭제, 보고서와 저장 공간 설정을 서버 값과 맞춰 본다`: 삭제한 검사의 수가 지금 할 일로 읽히지 않아야 한다는 확인에 걸렸습니다. `삭제 당시 확인 대기`로 고친 뒤 `b24e037ca`에서 통과했습니다.
- `7578ffe14`에서 실패한 `e2e-http/operation.spec.ts:799`와 `e2e-http/review-state.spec.ts:143`은 `e2e68a120`에서 통과했습니다. 앞선 실패의 원인은 밝히지 못했습니다.
- `e2e/contracts-capture.spec.ts:290` `새 계약 화면 캡처`(캡처 전용, 기본 실행에서는 건너뜀): `f87b40c27`에서 `/operate/model`에 `고급 학습` 제목이 있다고 기대해 실패합니다. 이 작업은 그 기대를 바꾸지 않았고, 시작 커밋에서도 실패하는지는 확인하지 않았습니다.

## 9. 확인하지 않은 것

- `web/e2e-http`에서 문구를 바꾸지 않은 시험, 서버 시험 전체, 설치 확인 스크립트 `scripts/acceptance/browser.mts`는 실행하지 않았습니다.
- 긴 문구가 좁은 화면에서 줄바꿈되거나 잘리는지 따로 보지 않았습니다. 브라우저 시험이 재는 가로 넘침만 확인했습니다.
- 현장 검사 보고서의 새 표지 그림(`report-cover-inspection.png`)과 앞서 바꾼 그림 밖의 설명서 그림은 다시 찍지 않았으므로 이전 문구가 보일 수 있습니다.
- 문구가 말하는 수 가운데 로그인 차단 15분과 10회, 알림 수신자 20명, 폴더 검사 4 GiB, 다른 검사 상한은 코드와 대조하지 않았습니다.
- 취향의 차이로 본 표현("빠르게/보통/꼼꼼하게", "현장에서 배운 것", 도우미 요청 예시)은 그대로 두었습니다.

## 10. 독립 검토 뒤의 수정

검토 보고서는 `docs/rebuild/crosscheck-copy-2026-12-22.md`(`9c5bea2d4`)입니다. 중대 9묶음과 경미 9묶음을 모두 반영했습니다. 엄격한 예상 실패 표시는 웹 28개와 서버 4개를 모두 지웠고, 남은 표시는 없습니다.

### 10.1 중대

| 묶음 | 커밋 | 지운 표시 | 바꾼 내용 |
| --- | --- | --- | --- |
| 1. 과거 알림 | `a87c82ee6` | 웹 2 | 놓친 불량과 허용 알림은 당시의 일로 쓰고 현재 상태를 확인하게 합니다. `overdueAudit`과 `defaultHeld`는 서버가 지금 상태에서 만드는 알림이라 현재형으로 두었습니다. |
| 2. 예외 거절 | `d149951f7` | 서버 1 | `GENERAL`과 같은 잘못이 있던 `MISS_BOUND`에 저장 평가와 현장 확인이 모두 필요하고 다른 보류 사유가 남을 수 있음을 적습니다. |
| 3. 놓침 0건은 조건이 아님 | `18c6f2f8e` | 웹 2 | 조건은 95% 신뢰 상한입니다. 97개는 하나도 놓치지 않을 때의 수입니다. `messages.routing.ts`의 남은 수 문장도 같은 이유로 고쳤습니다. |
| 4. 도우미 요청의 범위 | `dba27197d` | 웹 2 | 보내는 곳과 기본 허용 범위(사설 주소, 공유 주소, 이 서버)를 적습니다. |
| 5. 불완전하거나 이전 형식인 응답 | `7b9058c97` | 웹 2 | 상태 `확인 불가`를 더했습니다. 보류 사유가 있으면 언제나 먼저 말합니다. 상한이 목표를 넘는 허용 응답도 목표 이내라고 쓰지 않습니다. |
| 6. 모르는 수 | `e14638729` | 웹 2 | 놓친 수는 미측정, 허용한 모델 수와 표본 수는 확인 불가입니다. 표본 수를 몰라도 아는 놓침은 그대로 보입니다. |
| 7. 점수의 방향 | `a71ad1dca` | 웹 1 | 두 중앙값을 알고 서로 다를 때만 방향을 말합니다. 알림 메일의 문장(`drift_watch._summary`)에도 같은 잘못이 있어 함께 고쳤습니다. |
| 8. 실시간 검사의 판정 시점 | `ef8be7057` | 웹 1 | 설정한 파일 저장 완료 조건을 충족한 사진부터 판정한다고 적습니다. |
| 9. 단위 시험의 제목 | `9aa81c28d` | 웹 1 | 제목을 실제 범위에 맞추고 기본 단위 `개`의 단언을 더했습니다. 검토 시험은 제목이 바뀌면 건너뛰는 조건이 있어, 해당 시험이 없으면 실패하도록 고쳤습니다. |

5번에서 화면 동작도 조금 바뀝니다. 허용인지 알 수 없는 프로젝트는 검사 시작, 운영 현황, 결과 확인과 검사 결과에서 합격 후보를 모두 확인하라고 안내합니다. 서버의 판정은 바꾸지 않습니다.

### 10.2 경미

| 묶음 | 커밋 | 지운 표시 | 바꾼 내용 |
| --- | --- | --- | --- |
| 1. 삭제한 검사 | `fc0a5a38e` | 웹 3 | `삭제 당시 확인 대기`로 적습니다. |
| 2, 3. 확인 대기 | `10958624c` | 웹 9 | 사람을 기다리는 장수는 `확인 대기`입니다. `재검`은 판정 이름으로만 씁니다. |
| 4. 보고서 표지 | `9b008bedb` | 서버 1 | `처음 재검 35장 / 판정한 사진 190장 · 확인 대기 4장`. 종류 분류 보고서도 같습니다. |
| 5. 설명서의 보고서 예 | `f42a229f7` | 웹 1 | 처음 재검 35장 중 31장을 확정하고 4장이 확인 대기입니다. |
| 6. 이미 확정한 사진 | `d0fdb5e59` | 서버 1 | `inspection.py`의 문장 하나만 바꿨습니다. 조건과 순서는 그대로입니다. |
| 7. 박스 | `d14dc54fa` | 서버 1 | 서버의 판정 사유도 `박스`입니다. |
| 8. 스냅샷 삭제 | `76db9e8cb` | 웹 1 | 프로젝트 담당자와 서버 관리자를 모두 적습니다. |
| 9. 캡처 절차 | `a938fb0d4` | 웹 1 | 오늘 화면의 현재 제목 `재검 확인`을 기다립니다. |

웹 화면이 받는 검사 요약에는 처음 재검의 수가 없습니다. 그래서 `처음 재검 5장 중 확인 대기 2장` 꼴은 그 수를 아는 보고서와 설명서에만 썼습니다.

### 10.3 `hygiene.test.ts`의 실패

원인은 `FirstGuide.tsx`가 `className` 식 안에서 역할 값 `adminFirst`를 비교한 것입니다. 비교를 식 밖의 변수로 옮겼습니다. 시험은 바꾸지 않았으므로 정의되지 않은 클래스는 전과 같이 찾습니다.

### 10.4 처리를 마친 기록(rc-perf-1)과 만나는 곳

사진 없이 처리 완료로 닫은 재검은 판정이 재검으로 남지만 확인 대기가 아닙니다. rc-perf-1은 합치지 않았고, 다음 문장은 합친 뒤에도 맞도록 썼습니다.

- `messages.ts`의 `runLead.done`과 `messages.assistantLocal.ts`의 `noneAtCheck`: `재검으로 남은 사진이 없습니다`를 `확인 대기인 사진이 없습니다`로 바꿨습니다.
- `messages.ts`의 `processingDone`: 검사 전체의 상태가 기록의 상태 `처리 완료`와 섞이지 않게 `자동 검사 완료 · 확인 대기`로 바꿨습니다.
- 검사 결과의 목록 단추는 `reviewCount`를 세므로 `확인 대기`로 부릅니다. 복사 안내, 용어집 주석과 설명서 용어집의 정의도 같습니다.

합칠 때 확인할 코드입니다. 이 작업에서는 바꾸지 않았습니다.

- `web/src/assistant/inspectionProgress.ts`의 `buckets`는 `counts.REVIEW`와 `reviewCount`가 다르면 기록이 맞지 않는다고 봅니다. 처리 완료 기록이 있으면 도우미가 수를 확인할 수 없다고 말하게 됩니다. 같은 파일에서 `REVIEW` 줄을 건너뛰는 조건도 두 수가 같을 때만 맞습니다.
- `backend/api/v2/review_counts.py`의 `inspected()["waiting"]`은 지금 판정이 재검인 기록을 모두 셉니다. 보고서 표지와 상세 표의 확인 대기가 여기서 나옵니다.
- `backend/api/v2/operation_trends.py`의 `pending`도 최종 판정이 재검이면 셉니다. 운영 추이, 라인의 확인 대기와 삭제한 검사의 수가 여기에 기댑니다.
- `backend/api/v2/report_sorting.py`는 확정하지 않은 재검을 모두 `확인 대기`로 적습니다.
- 판정별 복사 안내 `copyPendingWarn`은 `reviewCount`만 세므로, 처리 완료 기록도 재검 폴더로 복사한다면 그 수를 따로 적어야 합니다.

### 10.5 본줄기에서 연결할 문장

`messages.review.ts`의 `lineReview.captureUnproven`에 부품과의 연결이 확인되지 않은 라인 사진의 문장을 두었습니다. 아직 이 문장을 쓰는 화면은 없습니다.

`messages.calibration.ts`의 133~143행과 그 주변 항목은 건드리지 않았습니다.

### 10.6 바뀐 설명서 문장

| 쪽 | 바뀐 내용 |
| --- | --- |
| `auto-pass.md` 원칙 | `miss_bound_exceeded`인 결과가 열리는 조건: 저장 평가와 현장 확인이 모두 필요하고 다른 보류 사유가 없어야 합니다. |
| `auto-pass.md` 상태 낱말 | `확인 불가`를 더하고 그 뜻과 할 일을 적었습니다. |
| `auto-pass.md` `지금 할 일` | `재검` → `확인 대기`, `삭제한 검사의 확인 대기` → `삭제한 운영 검사`의 `삭제 당시 확인 대기` |
| `auto-pass.md` 설정 표, 양품만으로 학습한 모델의 시작 | 97개는 하나도 놓치지 않을 때의 수이며 다른 조건도 필요합니다. |
| `administrator.md` `지금 할 일`과 미처리 안내 | `재검` → `확인 대기`, `재검 장수` → `확인 대기 장수` |
| `administrator.md` 삭제한 검사 | `삭제 당시 확인 대기`와 `최소`의 뜻 |
| `administrator.md` 도우미 공급자 세 곳 | 기본 허용 범위에 공유 주소를 더하고, 사내망 안에 머문다는 약속을 지웠습니다. |
| `inspector.md` 시작 순서와 삭제한 검사 | `재검 수` → `확인 대기` 장수, `삭제 당시 확인 대기` |
| `glossary.md` 확인 대기 | 검사하지 못한 채 처리를 마친 기록은 포함하지 않습니다. |
| `reports.md` 현장 검사 보고서의 예 두 줄 | 처음 재검 35장 중 31장 확정, 확인 대기 4장 |

바뀐 그림은 `docs/manual/images/report-cover-inspection.png` 하나입니다(`reports.md`의 현장 검사 보고서).

**다시 찍을 그림**: 이 그림은 자동 합격이 허용되어 140장이 사람 확인 없이 합격한 예입니다. 첫 출시본은 자동 합격을 잠근 채 나갑니다. 가지를 합치고 출시 잠금을 만든 뒤에 출시 값으로 다시 찍고, 그림을 설명하는 `reports.md`의 문장도 함께 고쳐야 합니다. 이번에는 다시 찍지 않았습니다.

### 10.7 판정별 복사 폴더의 안내

상용 도구와 비교한 검토에서 나온 안내 한 줄(`판정별 복사 폴더를 배출기나 제어기에 연결하지 마십시오. 사진이 어느 부품의 것인지는 증명되지 않습니다.`)을 `messages.inspect.ts`의 `serverFolders.notSignal`에 두고 세 곳에 표시합니다.

- `관리` → `서버 폴더`의 폴더 등록란(`FoldersPanel.tsx`)
- 실시간 검사 시작의 `판정한 사진을 복사할 폴더`(`WatchStartView.tsx`). 종류 분류에도 표시합니다.
- 검사가 끝난 뒤 `판정별 폴더로 복사`에서 폴더를 고르는 곳(`RunView.tsx`)

한 줄보다 많은 변경이 필요해 남겨 둔 곳: 도우미의 승인 요약(`assistant/operationApproval.ts:27`)은 `판정별 복사 폴더 · 이름`을 값 한 줄로만 보여 주므로 설명을 넣을 자리가 없습니다. 설명서에는 아직 이 안내가 없습니다.

### 10.8 판정 정리 규칙 C1~C4가 닿는 곳

판정 정리 작업(`fx-verdict-6`)이 정한 네 규칙입니다. 이 작업은 이어받은 합격, 0과 100 사이의 비율, 추첨, 가림의 보장에 기대는 것을 새로 만들지 않았습니다. 아래 문장은 전부터 있던 동작을 설명하며, 규칙이 들어오면 함께 바꿔야 합니다. 이 작업에서는 규칙에 맞춰 미리 바꾸지 않았습니다. 지금 코드의 동작과 어긋나기 때문입니다.

**C1. 합격은 다른 기록으로 이어지지 않고 불합격만 이어집니다.**

| 파일 | 항목과 쓰는 곳 |
| --- | --- |
| `web/src/messages.line.ts` | `carry`의 `marker`, `markerTitle`, `carriedDecision`, `carriedBody`, `rowCarried`, `carriedLine`, `carriedCount` → `CarryPanel.tsx`, `RunView.tsx`, `DecisionsPanel.tsx` |
| `web/src/messages.ts` | `runLead`의 이어받은 판정 문장, `reviewListCarried`, 이어받은 판정이 바뀐 때의 거절 문장 |
| `web/src/messages.inspect.ts` | 이전 검사의 판정을 말하는 `rowRegion`과 `bodyDecision`, `secondCheck`의 `blind.note`와 `disagreeNote`(`그 판정을 이어받은 사진`) |
| `web/src/messages.operation.ts` | 이어받은 판정을 되돌린 알림(744~757행), 라인 합격의 근거가 바뀐 알림(782행), 집계 설명(956행) |
| `web/src/messages.assistantLocal.ts` | `inherited` → `assistant/decisionApproval.ts` |
| `web/src/domain/inspection.ts` | `carriedDecisionOf` |
| 서버 문장 | `decision_reasons.py`의 `source_decision_changed`와 `unverified_source`, `carried.py`의 `_line_message` |
| 설명서 | `auto-pass.md`, `administrator.md`, `drift-watch.md`, `README.md`의 이어받은 판정 |

**C2. 되돌리면 재검이 되고 합격은 되살아나지 않습니다.**

| 파일 | 항목과 쓰는 곳 |
| --- | --- |
| `web/src/messages.ts` | `undoHint` 바로 다음의 긴 되돌리기 안내(3000행, `앞서 사람이 확정한 판정이 다시 적용`)와 `undone` 다음의 결과 문장(3006행) → `ReviewMode.tsx`. `undoHint`와 `undone`은 규칙과 맞습니다. |
| `web/src/messages.assistantLocal.ts` | 되돌리기 승인과 결과 문장(311, 313, 325행). 313행의 `되돌리면 이 사진은 합격으로 돌아갑니다`는 규칙이 들어오면 틀린 문장이 됩니다. |
| `web/src/screens/inspection/useDecisions.ts` | 되돌린 뒤의 상태를 정하는 곳(236행의 주석 부근) |
| 설명서 | `inspector.md`의 확정 순서 5번, `line-connection.md`와 `administrator.md`의 되돌리기 |

**C3. 두 번째 확인은 끄거나 모든 합격에 적용합니다. 비율과 추첨이 없습니다.**

| 파일 | 항목과 쓰는 곳 |
| --- | --- |
| `web/src/messages.ts` | `runLead.secondCheck`(`정한 비율로 뽑습니다`), `runLead.attentionWithSecond`(`설정한 비율에 따라`) → `RunView.tsx` |
| `web/src/messages.access.ts` | `second`의 비율 입력, 변경, 적용 문장 → `ProjectSettings.tsx`의 두 사람 확인 영역 |
| `web/src/messages.evidence.ts` | `settings.auditSecond` → `ProjectSettings.tsx` |
| `web/src/messages.routing.ts`, `messages.result2.ts` | 표본 확인과 두 사람 확인 중 높은 비율을 쓴다는 문장(`samplingInherited`와 87~151행) → `RoutingForecast.tsx` |
| `web/src/messages.assistantLocal.ts` | `secondChange`와 두 비율 중 큰 값의 문장 → `assistant/settingsApproval.ts` |
| 서버 문장 | `decision_reasons.py`의 `second_check_pending`, `approval_revision.py`의 `secondCheckPercent` |
| 설명서 | `administrator.md`, `glossary.md`, `auto-pass.md`, `quality.md`, `reports.md`, `line-connection.md`의 두 사람 확인 비율 |

이름표의 두 번째 확인(`messages.labelQuality.ts`)은 검사 판정이 아니므로 이 규칙의 대상이 아닌 것으로 보았습니다.

**C4. 두 번째 사람이 앞선 판정을 모른다고 보장하지 않습니다.**

| 파일 | 항목과 쓰는 곳 |
| --- | --- |
| `web/src/messages.access.ts` | `second`의 `blind`, `blindHint`(`판정과 사유를 보지 않고`), `blindNow`, `blindSaved` → `ProjectSettings.tsx`, `assistant/settingsApproval.ts` |
| `web/src/messages.inspect.ts` | `secondCheck.blind` → `SecondInspectionCheck.tsx`, `ProjectRoute.tsx` |
| 서버 문장 | `approval_revision.py`의 `secondCheckBlind`(`첫 판정 가리기`), `decision_records.py`와 `field_learning.py`의 거절 `blind_second_check` |
| 설명서 | `inspector.md`의 라인 두 사람 확인(`앞선 판정이 표시되지 않으므로 사진만 보고 판정합니다`), `quality.md`의 단축키와 승인 카드 |

이 작업의 화면과 보고서는 두 번째 의견이 가려진 채 나왔다는 기록을 새로 남기거나 표시하지 않습니다.

### 10.9 독립 검토 뒤에 실행한 확인

`mvr`은 개발 서버, `mvl`은 작업용 컴퓨터, `mvg`는 GitHub Actions에서 돌린 것입니다. `62ff7757b` 뒤의 커밋은 이 보고서만 바꿉니다.

| 확인 | 커밋 | 실행한 곳 | 통과 | 실패 | 건너뜀 |
| --- | --- | --- | --- | --- | --- |
| 형 검사, eslint와 prettier, 빌드 | `62ff7757b` | `mvg` 51146114753 | 오류 없음 | | |
| 웹 단위 시험 전체(203개 파일) | `62ff7757b` | `mvg` 51146114753 | 2075 | 0 | 0 |
| 그 가운데 `crosscheckCopy20261222.test.ts` | `62ff7757b` | `mvg` 51146114753 | 29 | 0 | 0 |
| 그 가운데 `manualPhrases.test.ts` / `hygiene.test.ts` / `manual.test.ts` | `62ff7757b` | `mvg` 51146114753 | 7 / 3 / 117 | 0 | 0 |
| 웹 단위 시험 전체 | `70ad9440d` | `mvr` | 2075 | 0 | 0 |
| `test_crosscheck_copy_2026_12_22.py` | `f7a8aa0bb` | `mvl` | 6 | 0 | 0 |
| 서버 시험 9개 파일(위 파일 포함) | `dfffc8861` | `mvl` | 293 | 0 | 0 |
| 가짜 서버 브라우저 시험 전체 | `62ff7757b` | `mvg` 51150147583 | 493 | 1 | 53 |
| 팀 서버 전체 | `f7a8aa0bb` | `mvg` 51143466160 | 74 | 3 | 2 |
| 팀 서버: admin-setup 전체, `roles:557`, `photo-work:681` | `62ff7757b` | `mvr` | 16 | 0 | 0 |
| 실제 서버: line, line-review, line-confirm-click, operation 5개 파일 | `70ad9440d` | `mvr` | 12 | 2 | 0 |
| 실제 서버: setting-criteria, today 2개 파일, trends, `review-state:578` | `f7a8aa0bb` | `mvr` | 20 | 0 | 0 |
| 실제 서버: status-reads, watch-markers | `f7a8aa0bb` | `mvr` | 14 | 0 | 0 |
| 실제 서버: field, journey(`:1018` 제외) | `f7a8aa0bb` | `mvr` | 23 | 0 | 0 |
| 실제 서버: `report-cover:77`, `operation:921`, `apply:715` | `f7a8aa0bb` | `mvr` | 3 | 0 | 0 |
| 실제 서버: review-state, lifecycle, operation, journey, report-cover, field | `62ff7757b` | `mvg` 51155050563 | 35 | 0 | 1 |
| 실제 서버: apply | `62ff7757b` | `mvg` 51162067154 | 2 | 0 | 0 |
| 도우미 전체 | `f7a8aa0bb` | `mvr` | 43 | 0 | 0 |

서버 코드는 `dfffc8861` 뒤로 바뀌지 않았습니다. crosscheck-drift, organize, pass-progress는 아래에서 멈춘 `70ad9440d`의 실행에서 통과했습니다.

`mvg` 51155050563의 건너뜀 1건은 `journey:1380`(이상 영역 찾기, 그 기계에 이상 탐지 엔진이 없음)이며 개발 서버에서 통과했습니다.

**마지막 실행에 남은 실패**

- `e2e/training-state.spec.ts:106` `불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`: 병합 후보에서도 그 기계에서 실패하는 알려진 경우입니다. 개발 서버의 `70ad9440d` 실행에서는 실패하지 않았습니다.
- 팀 서버의 3건은 GitHub Actions 기계에 이상 탐지 엔진과 사전 학습 설정이 없어 실패했고, 개발 서버에서 모두 통과했습니다: `admin-setup.spec.ts` `관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다`, `photo-work.spec.ts:681` `보기 전용은 분할과 실험용 모델의 평가를 다시 읽고 원본 없이 위치 후보를 확인한다`, `roles.spec.ts:557` `표본 설정을 불러오지 못하면 목표를 보존하고 설정 카드에서 재시도한다`.

**앞선 실행의 실패(모두 뒤의 실행에서 통과)**

- 개발 서버의 부하가 70~100일 때 CPU 학습 하나가 제한 시간 안에 끝나지 않아, 같은 서버에서 뒤에 도는 시험이 학습 차례를 받지 못했습니다. `70ad9440d`의 실행 두 번을 이 때문에 중간에 멈췄습니다. 첫 실행은 통과 56, 실패 14, 중단 2, 미실행 59였고, 나눠 돌린 둘째 묶음은 통과 19, 실패 5, 중단 1, 미실행 33이었습니다.
- 첫 실행의 실패: `apply:103`, `apply:715`, `field:83`, `journey:111`, `journey:267`, `journey:423`, `journey:455`, `journey:1018`, `journey:1380`, `lifecycle:28`, `operation-reentry:8`, `line:42`, `operation-review-order:6`, `operation-samples:9`
- 둘째 실행의 실패: `operation:799`, `operation:921`, `lifecycle:28`, `report-cover:77`, `review-state:143`, `review-state:441`, `review-state:578`. `review-state:729`는 멈출 때 중단했습니다.
- 가짜 서버(`70ad9440d`, 통과 492, 실패 2, 건너뜀 53): `oriented.spec.ts:7`은 다시 3회 모두 통과했고, `review-state.spec.ts:86`은 3회 중 1회 실패했습니다. `62ff7757b`의 전체 실행에서는 둘 다 통과했습니다. `review-state.spec.ts:86`은 부하가 높으면 다시 실패할 수 있습니다.

**실행하지 않은 것**: 서버 시험 전체(수정 단계에서는 돌리지 않는 규칙), 이번에 문구를 바꾸지 않은 나머지 `e2e-http` 시험, `scripts/acceptance/browser.mts`.

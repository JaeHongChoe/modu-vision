# 공개판에서 업데이트하고 복원한 답의 차이 (2026년 12월 30일)

호스팅 실행 `52613434574`의 A 부분이 두 머신에서 같은 목록으로 실패한 까닭과 고친 것입니다. 첫 기록은 `customer-life-2026-12-29.md`입니다.

**제품의 결함은 없었습니다.** 복원한 서버의 수치는 업데이트한 서버의 수치와 같습니다. 거절된 키는 모두 이번 버전이 공개판과 일부러 다르게 답하는 값이거나 물을 때마다 새로운 시각이며, 대조 도구가 그 규칙을 몰랐습니다.

## 1. 키마다의 판정

분류: a 복원 뒤 다르게 답함(결함), b 아직 세는 중, c 이번 버전이 일부러 바꾼 것, d 물을 때마다 새로운 값.

| 경로와 키 | 분류 | 까닭 | 대조 도구가 이제 확인하는 것 |
|---|---|---|---|
| `/projects`, `/projects/*`, `/review/settings`, `/results`의 `.validationPolicy.counts.missed`, `.review`, `.reviewDefect`, `.reviewGood` | c | 합격선이 없는 모델입니다. 공개판은 없는 선 자리에 1을 넣어 놓침이 항상 0장이었습니다. 이제는 평소 판정으로 세고, 모델이 양품으로 본 불량은 모두 놓침입니다(`backend/api/v2/verdict.py:145`, `routes.py:3540`, 커밋 `e9829b284d`) | `noPassLine`이 참이고, 공개판의 수가 `heldCounts`에 그대로 있으며, 전체·양품·불량·과검출이 같고, 공개판이 재검으로 보낸 불량이 놓침과 재검으로 빠짐없이 나뉨 |
| 같은 경로의 `.validationPolicy.independentMisses` | c | 어떤 사진도 1에 닿지 않으므로 놓침을 잰 적이 없습니다. 0이 아니라 모름입니다(`classification_gate.py:172`, 커밋 `0683a35834`) | 0에서 모름으로만 바뀌고 상한도 모름임 |
| `/results`의 `.operatingEvidence.caught`, `.independentMisses`, `.validationMisses` | c | 위의 값을 그대로 옮깁니다(`routes.py:3765`, `routes.py:3771`) | 불량 수가 같고 셋이 함께 모름임 |
| `/routing-forecast`의 `.field` | c | 놓침을 재지 않은 모델은 현장 근거를 말하지 않습니다(`routing_forecast.py:347`, 커밋 `0683a35834`) | 확인한 불량 수가 `/results`의 `independentDefects`와 같음 |
| `/routing-forecast`의 `.stored.minimum`, `.stored.needed` | c | 자동 합격을 열지 않는 버전은 무엇이 얼마나 모자라는지 말하지 않습니다(`routing_forecast.py:385`, 커밋 `1faed8f1f3`) | `notShown`이 `automatic_pass_not_offered`이고 둘 다 비어 있음 |
| `/evaluation-charts`의 `.preview.sweep[].opened` | c | 자동 합격을 열었을 때의 수를 말하지 않습니다(`evaluation_charts.py:354`, 커밋 `1faed8f1f3`) | 모든 점에서 비어 있고, 합격 후보가 될 불량 수(`passCandidateDefects`)가 공개판의 놓침과 같음 |
| `/evaluation-charts`의 `.preview.currentThreshold` | c | 합격선이 없는 모델은 1이 아니라 평소 판정에서 엽니다(`evaluation_charts.py:197`, 커밋 `e9829b284d`) | 1에서 `/results`의 `ordinaryThreshold`로만 바뀌고 그 점의 놓침이 다른 화면과 같음 |
| `/operations-status`의 `.lineKeys.length` | c | 라인을 열지 않는 버전에서 이전 키는 사진을 기다리지 않습니다(`operations_status.py:641`, 커밋 `a7bbeefc68`) | 목록이 비고 `/capabilities`가 라인을 제공하지 않는다고 함. 키 자체는 `/inference-keys`에서 전처럼 대조함 |
| `/drift`의 `.generatedAt` | d | 답을 만든 시각입니다(`drift.py:274`). 답을 새로 받지 못한 화면이 “언제까지의 값”으로 적습니다 | R678처럼 시각만 뺌. 날짜별 수는 그대로 대조함 |

a와 b는 없습니다. 세는 중이라는 표시(`fieldEvidenceRecount`, `afterUpgrade`, `evidence_check_running`)는 대조할 때 어느 답에도 없었습니다. 기다리는 단계는 더하지 않았습니다.

## 2. 비교 단계와 복원 단계

비교 단계가 받아들이고 복원 단계가 거절한 키는 **없습니다**. 원본 로그에는 세 단계가 같은 일곱 경로의 같은 키로 실패했고, 두 머신의 `FAILED` 줄은 모두 같습니다. 작업 지시의 비교 단계 목록에는 `evaluation-charts` 하나만 옮겨져 있었습니다.

세 단계가 같은 까닭은 모두 공개판에서 받은 답(`before`)과 대조하기 때문입니다. 업데이트든 복원이든 새 버전이 공개판의 자료를 읽습니다. 그래서 이 실패만으로는 복원이 수를 바꾸었는지 알 수 없었습니다.

앞의 실행 `52548288656`에 이 키가 없던 것은 그 나무(`aa037d0d4`)에 위의 커밋이 없었기 때문입니다.

## 3. 바꾼 것

- `scripts/acceptance/customer_api.py`: 키 이름을 표에 더하지 않고 값으로 확인하는 규칙 셋(`closed_release`)을 두었습니다. 규칙과 조금이라도 다르면 전처럼 실패합니다. 업데이트와 복원의 비교에서만 쓰고, 되돌리기·제거·재설치에는 쓰지 않습니다. 표에 더한 것은 `/drift`의 시각 하나입니다.
- 복원 단계는 규칙이 받아들인 값을 업데이트 직후의 답과도 대조합니다. 다르면 `differs from the answer after the update`로 실패합니다. 이것이 분류 a를 잡습니다.
- 제품 코드와 `.github/workflows`는 바꾸지 않았습니다.

## 4. 실행한 것

개발 서버에서 systemd 없이 공개판을 설치하고, 합성 사진으로 학습·검사·판정·복사한 뒤 백업하고, `deploy/upgrade`로 업데이트하고, 공개판 백업을 새 폴더에 복원했습니다. 매번 GET 1,383건을 `customer_api.py`로 대조했습니다.

| 실행 | 결과 |
|---|---|
| 사전 학습 파일 없이(호스팅과 같은 조건) | 1절의 키가 `.generatedAt`을 빼고 모두 나왔고, 업데이트와 복원 1회의 값이 같았습니다. `currentThreshold` 하나를 도구가 1과 1.0의 형 차이로 거절해 고쳤고, 고친 규칙을 저장된 답에 다시 적용해 확인했습니다. 남은 거절은 `/acceleration`의 `.cores` 둘로, 개발 서버가 실행마다 쓸 수 있는 코어를 제한해서 생깁니다 |
| 사전 학습 파일이 있는 서버 설정 | 업데이트와 복원 2회의 값이 같았습니다. 서비스를 다시 시작한 뒤의 비교에서 `.generatedAt`이 나왔고 새 항목이 받아들였습니다. 합격선이 있는 모델이 만들어져 다른 차이가 나왔습니다(5절) |

두 실행 모두 업데이트 직후와 첫 복원 뒤의 답을 필드 단위로 직접 비교했습니다. 다른 것은 시각, 여유 공간과 모델 폴더 크기, 백업 이력, 설치 경로, 폴더 권한의 번호, 묶음 파일의 바이트, 다시 재는 가속 확인(`/acceleration`의 `.sessionReuse`)뿐입니다. 판정, 놓침, 재검, 근거의 수는 하나도 다르지 않았습니다.

이 과정에 라인 통보 수신기, 되돌리기와 재업데이트, 되돌리기 뒤의 복원, 제거와 재설치, Ubuntu 22.04와 24.04의 서비스 등록은 없습니다. 호스팅 실행만 보여 줍니다.

시험 `backend/tests/test_closed_release_answers_2026_12_30.py`는 위의 첫 실행에서 얻은 두 버전의 답(합성 사진)을 씁니다. 거절된 키가 답에 모두 있는지, 같은 답이면 통과하는지, 값 하나가 규칙과 다르면 거절하는지(11가지), 라인을 연 버전과 다른 단계에서는 거절하는지, 복원만 다르면 거절하는지를 봅니다.

- 호스팅 `mvg pytest 52630431724`: 새 시험 파일과 `test_acceptance_comparison_2026_12_30.py`에서 21건 통과, 실패와 건너뜀 0건.
- 개발 서버 `mvr`: 위의 두 파일과 `test_published_evaluations.py`에서 35건 통과, 실패와 건너뜀 0건. 마지막 파일은 공개판의 이력이 필요해 호스팅의 선택 시험에서는 건너뜁니다.
- 백엔드 전체 시험은 실행하지 않았습니다. 제품 코드를 바꾸지 않았습니다.

## 5. 남은 것

- 고친 머리로 `customer-life.yml`을 다시 실행해야 합니다. A 부분의 증명은 그 실행뿐입니다.
- 호스팅 실행은 합격선이 없는 모델만 만듭니다. 합격선이 있는 모델을 쓰던 설치에서는 다음도 다릅니다: `additionalZeroMissDefectsNeeded`, `.field.needed`, `counts.review`(보류 전의 수, 전의 수는 `heldCounts`), 검사 사유의 문장, `yieldRate`(모름), `/drift`의 상태와 알림, 첫날 기준의 `opened`. 앞의 넷과 `opened`는 값을 보았고 닫힌 자동 합격과 맞습니다. `/drift`의 상태와 알림, `yieldRate`의 까닭은 코드에서 확인하지 않았습니다. 호스팅에 나오지 않으므로 표에 넣지 않았습니다.

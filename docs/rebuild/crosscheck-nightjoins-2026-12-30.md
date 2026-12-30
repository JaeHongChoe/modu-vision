# 2026-12-30 야간 병합 교차 점검
**열 건을 그대로 유지하면 안 됩니다.** 기준 커밋 `828f83b61b`에서 보류해야 할 모델 합격이 집계에 남고, 모델 비교 결론과 모델 목록의 불량 분모도 틀립니다.
제품 파일은 변경하지 않았습니다. A~D를 커밋한 뒤 인수한 원장 검증과 갱신 비교(E)를 별도 절에 적었습니다. 추가 기준인 `37f923faeb`의 인수 비교도 잘못된 답을 통과시킵니다. N은 이번 검증의 번호이고 H는 인수한 보고서의 번호입니다.

| 번호 | 심각도 | 병합 | 위치 | 재현 조건 | 제품 표시 | 실제 | 확인 방법 |
|---|---|---|---|---|---|---|---|
| N1 | MAJOR | fbfeb14cae 인접 | `web/src/domain/comparisonOrder.ts:125,139`, `web/src/messages.ts:4129` | 양품 5장과 불량 5장을 세 모델로 비교합니다. 두 모델은 각각 1장씩 놓치고 6장씩 재검합니다. 셋째는 전부 불합격입니다. | 모든 모델이 같은 수를 놓치고 재검 수도 같다고 합니다. | 셋째는 놓침 0장, 재검 0장입니다. 추천에서 뺀 모델도 표에 있습니다. 결론을 계산할 때 뺀 범위를 밝히지 않았습니다. | 웹 N1, 3개 모델 비교는 `training_options.py:675`에서 허용 |
| N2 | MEDIUM | 3b1625b05c | `web/src/screens/inspection/useReception.ts:25`, `backend/api/v2/operations_status.py:539,590` | 검사 목록은 실행 중이고 새 운영 상태는 중지입니다. | 받는 중 | 멈췄습니다. 사진 간격 초과 표시는 실행 중에만 참입니다. 두 조회가 일치할 때까지 잘못 표시합니다. | 웹 N2, 서버 `test_counts_on_both_sides_of_the_limits` |
| N3 | MEDIUM | 3b1625b05c 인접 | `web/src/screens/field/DriftScreen.tsx:145,300` | 새 모델로 바꾼 뒤 최근 30일에 이전 모델 1,001장만 있습니다. | 현재 모델만 센다는 안내와 기록이 없다는 문장만 나오고 이전 모델 막대가 없습니다. | 현재 모델 0장입니다. `drift.py:270`이 보낸 이전 모델 1,001장을 볼 수 없어 운영 추이 합계와 대조할 수 없습니다. | 웹 N3 |
| N4 | MEDIUM | 3b1625b05c | `web/src/screens/field/DriftScreen.tsx:145,161,173` | 프로젝트와 감시는 새 모델을 읽었고 일별 집계만 지정 전 상태입니다. | 운영 모델이 아직 없습니다 | 지정됐습니다. 모델 불일치를 감지해도 집계의 모델이 없으면 다시 확인 중이라는 안내를 생략합니다. | 웹 N4 |
| N5 | MEDIUM | dfae22de22 인접 | `backend/api/v2/report_cover.py:730`, `report_tables.py:870` | 검사 영역 바깥을 가린 상태에서 검사 보고서를 만듭니다. | 가린 곳이 있어 자동 합격이 없습니다. | 가림을 없애도 자동 합격은 닫혀 있습니다. 웹의 같은 안내는 모델이 가린 곳을 볼 수 없다고만 설명합니다. | 서버 `test_masked_report_has_no_conditional_opening` |
| N6 | MEDIUM | lk-answers-1 인접, R673 | `backend/api/v2/report_cover.py:319,333` | 일반 검사 보고서의 서명란을 읽습니다. | 자동 합격 기준과 예외 허용 여부를 함께 확인하십시오. | 이 판에는 허용할 예외가 없습니다. 설명서 작업 보고서에서도 미해결로 남겼습니다. | 서버 `test_signature_does_not_offer_an_exception` |
| N7 | MEDIUM | 1d9c2c7b6a 인접 | `docs/manual/line-connection.md:26,412,461,904` | 첫 안내에서 실제 연결·시운전·오류 조치로 넘어갑니다. | 이 판이 불합격과 재검을 보내며, 서버가 키를 받아들이고 새 키를 넣으면 재개할 수 있다고 합니다. | 같은 문서 3행과 `line_keys.py:27–44`대로 새 키 발급과 추론은 거절됩니다. 과거 키 목록과 회수만 가능합니다. | 웹 N7, 서버 `test_line_steps_available_in_this_release` |
| N8 | MEDIUM | 1d9c2c7b6a | `docs/manual/inspector.md:54`, `inspector-details.md:58,67` | 기본 설정으로 다른 사람의 불합격을 확인합니다. | 재검으로 남은 사진 수만 보이며 두 사람 확인을 따로 알리지 않는다고 합니다. | `TodayQueue.tsx:434,459`에서 ‘불합격 두 번째 확인’을 따로 보입니다. 이름과 메모를 숨겨도 첫 불합격이라는 사실은 보입니다. | 웹 N8 및 역할 안내 대조 |
| N9 | MAJOR | fbfeb14cae 인접 | `web/src/domain/training.ts:684,707–720`, `backend/api/v2/model_use.py:249` | 이상 탐지 시험과 검증 모두 10장 중 불량 1장씩 놓칩니다. 시험은 불량 5장, 검증은 불량 2장입니다. 서버는 절반을 놓친 검증 결과를 사용 판단으로 택합니다. | 시험 10장의 놓침이 불량 2장 중 1장으로 보이고 검증의 과검출도 붙습니다. | 시험은 5장 중 1장입니다. 총수와 놓침만 같아도 같은 평가로 간주해 분모를 섞습니다. | 웹 N9, 서버 `test_equal_totals_can_still_describe_different_evaluations` |
| N10 | MAJOR | 37f923faeb | `scripts/acceptance/customer_api.py:483–507` | 프로젝트의 놓침을 3장에서 2장으로 줄이고 불량 재검을 1장 늘립니다. 결과와 그래프의 현재 점을 함께 고쳐도 됩니다. | 합계가 맞아 갱신을 승인합니다. | 같은 모델이 더 엄격한 0.75에서 이미 3장을 놓쳤습니다. 재검 −1장, 측정하지 않은 놓침 0장도 통과합니다. | 서버 N10 네 경우 |
| N11 | MAJOR | 37f923faeb | `scripts/acceptance/customer_api.py:524–539,642–644` | 결과와 그래프가 평소 판정선을 둘 다 빈 값 또는 표에 없는 0.615로 답합니다. | 두 답이 같으면 통과합니다. | 현재 판정선은 수이고 표에도 그 점이 있어야 합니다. 해당 점의 놓침 수 검사가 한 번도 실행되지 않습니다. | 서버 N11 두 경우 |
| N12 | MEDIUM | 37f923faeb | `scripts/acceptance/customer_api.py:510–539,594` | 공개판의 추가 필요량, 자동 합격 예상치 또는 현장 근거 하나만 그대로 남깁니다. | 이전 값과 같아 통과합니다. | 이번 판에선 추가 28장과 예상치를 숨기고, 놓침을 측정하지 못한 이 모델에서는 현장 근거를 비워야 합니다. | 서버 N12 세 경우 |
| N13 | MEDIUM | 37f923faeb | `scripts/acceptance/customer_api.py:477–480,594` | 운영 상태에 공개판의 수신 중인 라인 키를 남깁니다. | 기능 목록의 제공 여부가 참이든 거짓이든 이 답을 통과시킵니다. | 이 판에서 운영 상태의 라인 입력은 빈 목록이어야 합니다. 기존 키 보관 여부는 별개입니다. | 서버 N13 두 경우 |
| N14 | MAJOR | 37f923faeb | `scripts/acceptance/customer_api.py:594,645–652,690–699` | 정상 갱신 뒤 프로젝트 답 전체 또는 집계를 공개판 값으로 되돌리거나 새 판정선을 없앱니다. | 두 복원 단계 모두 통과합니다. | 갱신 직후와 다릅니다. 놓침 3장이 0장이 되거나 갱신 때 생긴 근거가 사라집니다. | 서버 N14 세 변경 × 두 단계 |

## A. 합격 보류와 두 사람 확인

정상 원장에서 이전 모델 단독 합격은 재검으로 바뀌었습니다. 기존 제안은 사진의 제안란, 제안 목록, 현장 학습 합계 모두에서 빠졌고 새 요청은 409였습니다. 같은 계정의 재확정, 취소 뒤 다른 사람의 응답, 동시 합격·불합격 요청, 거절 또는 합격의 옛 기록에서 합격으로 잘못 바뀐 건은 없었습니다. 서로 다른 두 사람이 동의한 경우에만 두 사람 확인을 통과했습니다. 색인과 원장이 불완전한 경우에는 아래 H1~H4가 남습니다.

- `2dad631188`은 시험과 측정 도구만 바꿨습니다. 측정 도구는 상태 코드만 검사합니다. 새 시험은 이전에 모델 단독으로 합격한 사진의 제안이 판이 닫힌 뒤에도 남는지, 검색과 검사 합계 및 추세가 일치하는지 묻습니다. `field_learning.py:181,482,517`은 후보 전송과 기존 후보 조회 양쪽에서 현재 판정을 읽습니다.
- `e290be8475`에서 첫 불합격은 불합격으로 남고 확인 대상이 됩니다. 첫 합격은 재검입니다. `review_claims.py:269,285,410`은 확인자와 판정 차수를 대조하고 `review_queue.py:1343`에서 잠금 안에서 대기 여부를 다시 읽습니다. `operation_trends.py:996,1083`의 검색 후보에는 사람의 합격, 재검, 색인 확인 대상과 보류된 모델 합격이 들어갑니다. 5,000건을 넘으면 전체 검색으로 돌아갑니다. 화면은 `SecondCheckNotice.tsx:48`에서 서버가 보낸 사진·검사의 상태를 사용합니다.
- `a1c881c1e3`에서 갱신하는 값은 마지막 확인 시각입니다. `drift_watch.py:941,1153`에서 모델이 바뀌면 다시 계산하며, 기준이 없으면 297행에서 입력을 닫습니다. 실패한 확인은 `drift_gate.py:144`의 갱신 대상에서 빠집니다. R678의 비교 예외는 기존 종료 시각에 집계 시각과 질문 번호만 추가했습니다. 모델 번호와 미측정에서 0으로 바뀐 수치는 예외가 아닙니다.

## 추가 검증. `held_now.py`와 수동 병합

`e32b51e026`의 시험을 같은 이름으로 가져왔습니다. `carried.py:146`의 9개 열을 명시하고 불합격 판정과 해당 사진을 한 번에 기록합니다. 준비 조건은 일반 단언으로 검사합니다. 예상 실패는 관찰값이 기대와 다를 때만 발생하는 `Finding`에 한정했습니다.

**A. 두 부모에서 남은 것**  `c8088a3a6e`에서 `a5e5fa79b4`로 옮길 때 사진별 보류, 삭제 검사 보정, 묶음 대표 우선순위와 색인 지정은 유지됐습니다. 첫 읽기는 `record_wait.first`를 쓰고 감시가 같은 원장을 받습니다. `read`가 직접 시작한 트랜잭션만 끝냅니다. 둘째 부모 `d37646443c`의 색인 유무 확인과 대체 조회는 빠졌습니다. 이후 `e290be8475`는 `Held.table`에서만 `whole=True`를 전달합니다. 조회 조건은 유지됐고 실행 계획은 달라집니다. **H4의 시간차는 첫 부모에도 있었습니다.** 첫 부모는 트랜잭션을 시작조차 하지 않았고 요약의 두 조회 순서도 그대로입니다. 이번 병합은 `Held`를 만드는 동안에만 같은 시점을 보장합니다.

**B. 13개 파일의 판정 경로**  `inspection_contract.py:126`, `review_claims.py:225,230` 두 곳은 주석과 설명입니다. 나머지 11곳을 코드로 대조했습니다. 한 번의 시험이 모든 호출을 실행한 것은 아닙니다.

- `operation_trends.py:933,1121`은 추이와 검색 각각에서 트랜잭션을 먼저 엽니다. 색인이 갖춰진 시험 B에서는 이번 판의 보류, 다른 검사의 불합격, 사진을 특정하지 못한 불합격과 그 예외, 변화 감지 보류가 두 경로에서 일치했습니다. 두 경로 모두 `Held.table`을 쓰므로 색인에 없는 보류가 문제가 됩니다. `decision_records.py:1096`의 요약은 다음 연결에서 행을 읽고 모델 합격에 `held.photo`를 적용합니다. `drift.py:263,331`과 `drift_days.py:285`도 개별 보류를 확인합니다. 이들 모두에 H1의 5장을 그대로 적용할 수 없습니다. 통보는 원장이 바뀌면 다시 계산할 날을 등록합니다(`drift.py:346`).
- `inspection.py:2729,2937,2948,3544`는 검사 합계와 결과에 `of`, 삭제 목록에 `deleted_run`을 씁니다. `home_summary.py:229`, `lifecycle.py:695`, `assistant/operation_preview.py:157`도 같은 검사 합계를 씁니다. `name_words`는 불합격 출처를 표시합니다. `review_queue.py:584,723`은 일반 대기와 모델 합격을 따로 읽습니다. 전체 목록과 묶음은 조회가 다릅니다.
- `report_access.py:87–111`은 색인 작성 중 행마다 `held.record`를 묻습니다. 작성 후에는 검사별 `of`와 모델별 `bases`를 씁니다. 보고서 발급 성공까지는 검증하지 않았습니다. `field_learning.py:434`의 일괄 확인은 사람의 합격에만 적용합니다. 모델의 제안은 A에서 실제 요청으로 따로 확인했습니다.

**C. 지정 색인**  `operation_trends.py:74–115`의 저장점 안에서 `waiting_records.py:171–179`가 표와 색인을 함께 만듭니다. 정상 생성 중 둘 중 하나만 커밋되는 경로는 찾지 못했습니다. 완료 표시를 남기고 색인만 직접 없애는 경우를 별도로 시험했습니다. 읽기 전용 `review_queue._ledger`에서 직접 읽으면 `OperationalError`가 납니다. 미리보기는 복사본만 고쳤습니다. 오늘의 HTTP 요청 후에는 디스크에도 색인이 다시 생겼고 보류된 사진이 목록에 나왔습니다. 오늘이 항상 `unavailable`이라는 기존 결론은 틀렸습니다. 쓰기 연결도 별도로 재생성했습니다. 이전에 배포된 모든 버전의 스키마를 확인한 것은 아닙니다.

**H1~H8 재판정**  `a5e5fa79b4`와 `e290be8475`를 거친 결과입니다. H1~H6은 각 시험에서 만든 합성 원장의 사례입니다. 실물 반출 여부나 현장의 발생 빈도를 뜻하지 않습니다. 별도로 표시한 경우만 시험 안에서 자동 합격을 열었습니다.

- **H1 MAJOR · 확인** `held_now.py:131,159`에서 다시 색인할 모델 합격 2,005장 중 2,000장만 개별 판정합니다. 나머지 5장은 운영 추이와 합격 검색 둘 다에서 합격입니다. `of`도 2,000장만 보류합니다. 원장에 직접 갱신을 가한 경우입니다.
- **H2 MAJOR · 범위 제한** `held_now.py:53,480`은 원장 자체나 사진 판정 표가 없으면 판의 보류 사유를 설정하기 전에 돌아갑니다. 과거 자동 합격을 만든 뒤 합성 원장을 없애자 `inspection.status`와 검사 상태 HTTP 200 응답 모두 합격 1장이었습니다. 표만 없는 경우는 코드 대조입니다.
- **H3 MAJOR · 확인** `held_now.py:117,172`에서 색인 작성 중에는 모델 합격의 사진별 대조와 일괄 보류가 모두 빠집니다. 닫힌 판에서 1장이 개별 판정은 재검, 추이와 합격 검색은 합격, 보류 집합과 재검 목록은 0장이었습니다. 채운 뒤에는 다시 일치합니다. 자동 합격을 연 시험에서는 다른 검사에서 불합격한 사진도 요약에서 합격으로 셉니다.
- **H4 MAJOR · 기존 문제** `decision_records.py:1096–1098`의 두 조회 사이에 같은 사진의 불합격을 커밋하면 닫힌 판의 사람 합격과 자동 합격을 연 시험의 모델 합격 모두에서 합격·불합격·대기가 (1,0,0) → (1,1,0) → (0,1,1)로 바뀝니다. 가운데 응답은 어느 시점과도 일치하지 않습니다. 첫 부모보다 나빠진 점은 찾지 못했습니다. 변화 감지에 같은 순서를 강제하지는 않았습니다.
- **H5 MEDIUM · 목록에서 확인** `review_queue.py:584,723`, `held_now.py:411–414`에서 다음 묶음의 사진이 확인 대기나 재검으로 바뀌면 자동 합격 허용 여부와 관계없이 대기 4장 중 2장이 빠집니다. 앞뒤에 계속 대기하던 사진만 비교했습니다. 마지막 행의 시각을 따로 읽기 전 그 행을 지우면 `TypeError`가 납니다. 새로 들어온 사진과 오늘의 묶음 수는 이 판정에 넣지 않았습니다.
- **H6 MEDIUM · 일부 확인** `held_now.py:405,414`에서 먼저 준 사진의 색인을 중간에 채우면 같은 사진을 한 번 더 줍니다. 개별 목록의 반복기를 확인했습니다. 판정 취소 경로는 재현하지 않았습니다.
- **H7 MINOR · 실행 계획** `held_now.py:158,411`, `report_access.py:109`에서 목록과 보고서의 조회 계획을 따로 봤습니다. 개발 서버의 두 계획 모두 `trend_waiting_kind`를 쓰며 목록에는 임시 정렬도 있습니다. `whole=True`만 붙여도 닫힌 판에는 `BASIS`를 쓰지 않습니다. 응답 시간이나 오판을 측정한 결과로 해석하지 않았습니다.
- **H8 MEDIUM · 두 경로 확인** `held_now.py:70`, `review_claims.py:407`에서 색인 미완성 시 감시가 호출자의 열린 트랜잭션 밖에서 원장을 읽고, 설정 변경 뒤에는 경로가 사라져 새로 읽으면 확인된 입력도 `drift_collecting`으로 바뀝니다. 5초는 연결 대기 한도입니다. 그만큼 실제로 기다리는지는 측정하지 않았습니다.

## B. 판단에 쓰는 숫자와 추천

- R653은 `ComparisonView.tsx:64`에서 프로젝트 용도를 구분하고 `comparisonOrder.ts:92,127`에서 놓친 불량이 미측정인 경우 최소 표시와 우열 판단을 막습니다. 오분류 0장과 비교했습니다. 전부 불합격인 모델을 섞는 경우는 N1입니다. R656은 `training.ts:687`에서 시험 1,001장 중 놓침 0장보다 검증 8장 중 놓침 1장이 크면 검증 분모까지 옮깁니다. 과검출 미측정은 비워 둡니다. 두 평가의 장수와 놓침이 같아도 평가 구분을 대조해야 하는 경우는 N9입니다. `training_options.py:1667,1869`의 시험 성적과 `listed_use.py:71`의 사용 판단을 각기 계산하는 함수를 확인했습니다. 합성 점수와 목록 행을 사용했고 실제 모델 학습부터 목록 조회까지 이어서 돌리지는 않았습니다. `ModelsPanel.tsx:610,664`는 시험 사진 사용 이력과 사용 판단 누락을 구분합니다.
- 평가표는 `evaluation_sheets.py:698`에서 자동 불합격을 따로 세며 `messages.evaluation.ts:271`와 `report_evaluation.py:79`는 88장 중 13장과 확인 대기 75건을 구분합니다. 예전 평가표에서 수가 없으면 표시하지 않습니다. 열 너비(R605)와 백업 시간대·로그인 표시 등(R687)의 배치는 별도 실측하지 않았습니다.
- R651은 `useReception.ts:20`에서 예상 간격 직전과 경과를 구분하지만 N2가 남습니다. R654·655는 `useSameModel.ts:10`과 `DriftScreen.tsx:148`에서 서로 다른 모델의 보류를 섞지 않고 검사량 0장에도 보류를 보여 줍니다. N3·N4가 남습니다. R658은 `OperationOverview.tsx:1206`에서 근거가 있으면 양품 지정 전이라도 숨기지 않습니다. R604는 `DriftScreen.tsx:413`에서 보류가 있었던 날에 합격에서 불합격으로 바뀐 수 0장 옆에 운영 추이를 안내합니다.
- `review_counts.py:38`, `trends.ts:41`, `assistant/trendSummary.ts:65`는 확정 19장과 대기 후보 1장이면 수율 95~100%, 18장과 1장이면 미표시입니다. `review_pace.py:93`은 1,000ms 미만만 세고 두 번째 확인도 읽습니다. `operations_status.py:1047`은 이견을 남긴 놓침만 따로 셉니다.
- R606은 `splits.py:491`, `model_use.py:385`에서 계산한 평가용 양품·불량과 최소 수를 `TrainScreen.tsx:602`, `messages.startChecks.ts:30`에서 사용합니다. 양품 0장·불량 1장은 모두 표시하고 최소 수와 같거나 넘으면 빼며 자동 합격 최소 수는 서버가 보내지 않습니다. R675는 `DataScreen.tsx:532,597`에서 전송 완료 후 안내를 목록 아래에 둡니다. 실제 스크롤은 측정하지 않았습니다.
- 대조한 기존 사례 중 `crosscheckPagejoin.models.test.tsx:99,146`은 미측정과 검증의 놓침을, `ModelsPanel.test.tsx:109,131`은 재평가 1회와 시험 사진 사용을 구분합니다. 서버의 `training_options.py:1625`는 시험 사진으로 비교한 기록과 개선에 사용한 기록을 별도로 보냅니다. `BackupCard.tsx:90`과 `TeamSession.tsx:588`은 백업 시간대와 로그인 식별자를 표시합니다.
- `crosscheckOperatePages.test.tsx:137,183,217,271,335`는 각각 수신, 모델 교체, 보류 중 뒤집은 수, 기록 없이 보류, 분류 안내를 확인합니다. `inspection.py:2764`에서 접수와 판정 대기를 세고 `WatchPanel.tsx:95,112,120`은 바뀐 사진 수를 빼며, 중단 또는 미확인을 0으로 적지 않습니다. `watch-markers.spec.ts:342`는 미접수 1개를 판정 대기와 분리합니다. `training-sample.spec.ts:10,83,115`는 사진 위치, 최소 5장, 양품 0장의 두 화면을 비교합니다. 이 문단과 앞 문단에서 인용한 기존 사례는 코드를 읽었습니다.

## C. 이번 판에서 제공하지 않는 기능 안내

- R677의 가림과 근거 문구는 `messages.region.ts:38`, `messages.evidence.ts:48,173`에서 현재 판으로 다시 읽습니다. `PassEvidence.tsx:261`은 진행 문장을 판이 열릴 때만 표시합니다. 평가표의 필요·추가 부품 수는 `evaluation_sheets.py:675`, `messages.evaluation.ts:283`, `report_evaluation.py:122`에서 근거의 충분성에만 씁니다. 일반 보고서는 N5·N6입니다.
- R578·579의 삭제 검사는 `inspection.py:2938`에서 보류 판정과 공개용 정책을 적용합니다. R581의 승인 카드는 `operation_preview.py:206`에서 검사 상태의 재검 수를 가져옵니다. R580은 보류한 두 사진 중 다른 검사에서 불합격인 사진과 그 충돌 사유를 묶음의 대표로 보였습니다. R582·583은 통보와 오늘이 `field_evidence.py:449`를 거쳐 과거 열림을 이력으로 바꾸고 `home_summary.py:304`가 그 이력을 제외합니다. R585는 `field_evidence.py:1775`에서 과거 자동 합격의 놓침을 별도로 알립니다. R602는 `decision_preview.py:590`에서 카드 생성 전에 거절합니다.
- R666은 `ReviewMode.tsx:1052`에서 되짚어 확정한 마지막 사진도 마침으로 처리합니다. R674는 학습 후 시험용 분류기와 평가를 기록합니다(`settled_model_fixture.py:34`). 학습한 모델 자체의 정확도를 검증하는 사례가 아닙니다. 화면 배치와 학습은 실행하지 않았습니다.

## D. 역할별 설명서

`manual-by-role-2026-12-30.md` 첫 표의 여섯 쪽을 대상으로 했습니다. 기존 `manualPhrases.test.ts:306`은 한글 인용을 문구·서버 출력과 대조하지만 부분 문자열과 치환 자리도 인정합니다. 새 시험은 처음 안내, 검사 작업자 두 쪽, 품질·관리자·라인 담당의 첫 이동 경로와 주요 단추를 직접 대조합니다. 표에 적힌 절차가 실제로 가능한지는 라인 요청, 재검 및 두 번째 확인을 중심으로 읽었습니다. 모든 동적 문구의 글자 단위 일치와 모든 단계의 실행, 그림은 확인하지 않았습니다.

## E. 갱신과 복원 때 허용하는 차이

추가 요청의 기준인 `37f923faeb`를 병합하고 그 버전의 `scripts/acceptance/customer_api.py`를 그대로 사용했습니다. **인수 비교만으로는 서명할 수 없습니다.** 기록된 합성 사진의 공개판·갱신 답 일부를 시험에 쓰고 한 조건씩 바꿔 실제 `snapshot`의 실패 출력을 확인했습니다. 비교가 잘못된 답을 받아들인다는 결과입니다. 실물 갱신이나 복원이 자료를 잃었다는 증거는 아닙니다.

1. 합격선이 없는 모델에서는 `no_line`이 두 기준값 1과 현재의 표시를 확인하고 `without_line`이 이전 집계 보존과 일부 합계를 검사합니다. 이 조건만으로는 같은 사진에서 나온 수인지 알 수 없습니다. `verdict.py:145–154`는 양품으로 부른 모든 불량을 놓침으로 셉니다. `classification_gate.py:163,172`와 `routes.py:3765,3771`은 재지 못한 수를 비웁니다. N10에서는 프로젝트만 틀려도, 결과와 차트가 함께 틀려도 통과했습니다.
2. `without_outlook`은 확인 불량 수를, `without_opened`는 현재 점과 놓침을 같은 서버의 `/results`에서 다시 읽습니다. `evaluation_charts.py:160,197,227,354`가 보장하는 현재 점 자체와 `routing_forecast.py:347,385`가 비워야 하는 값까지 검사하지 않습니다. N11·N12는 공개판과 같은 값도 검증해야 함을 보입니다. 평가서 자체의 근거 수와는 별개입니다.
3. 라인을 제공하는데 운영 상태에서 입력만 사라지면 기존 시험이 거절합니다. 제공하지 않는다고 답할 때에도 공개판 목록에 `/inference-keys`가 있으면 키 소실을 따로 잡았습니다. 다만 `/capabilities`는 같은 서버의 답이며, 공개판과 동일한 수신 중 입력이 남으면 이 확인에도 이르지 않습니다. `operations_status.py:641`과 달리 답하는 경우입니다. N13은 운영 상태를 검증하며 실제 라인 가동을 시험하지 않았습니다.

프로젝트를 더하거나 빼거나 순서를 바꾼 경우, 그래프를 줄이거나 뒤집은 경우는 `changes`(293–306행)가 길이, 식별자 또는 판정선 차이를 잡았습니다. 위치별로 짝을 지어도 이 차이는 남았습니다. `return`과 `reinstall`에는 이 세 규칙이 적용되지 않았습니다. 갱신과 다른 수를 복원에서도 같은 예외로 다시 지운 경우는 기존 시험이 잡습니다. 그러나 복원 때 **이번에 지운 차이**와 **갱신 직후와 달라진 곳**의 교집합만 검사합니다. 공개판과 같은 답이면 첫 비교를 건너뛰고, 새 항목은 공개판에 대조할 값이 없습니다. N14는 두 복원 단계에서 이 두 빈틈을 모두 확인했습니다.

## 개발 서버 검증 기록

A~D와 원장 검증의 최종 백엔드 시험(`mvr`)은 26건 통과, 15건 예상 실패, 건너뜀과 일반 실패 각 0건입니다. `backend/tests/test_crosscheck_nightjoins_2026_12_30.py`는 23건 통과, N5·N6 예상 실패입니다. `backend/tests/test_crosscheck_heldjoin_2026_12_30.py`는 3건 통과, H1~H8의 13건 예상 실패입니다. 진단 실행에서 관찰한 13건과 일치합니다. 시험 코드 기준 커밋은 `4811017785`입니다.

최종 웹 시험(`mvr`)은 23건 통과, 7건 예상 실패, 건너뜀과 일반 실패 각 0건입니다. `web/src/crosscheckNightjoins.test.tsx`는 15건 통과, N1~N4·N7~N9가 예상 실패입니다. `web/src/manualPhrases.test.ts`는 8건 통과입니다. 새 파일에만 Prettier와 ESLint를 적용했습니다.

검증은 모두 `mvr`로 실행했습니다. 초기 명령의 `python`은 경로에 없어 시험을 시작하지 못했고 프로젝트가 지정한 파이썬으로 다시 실행했습니다. 전체 백엔드와 웹 전체, 브라우저, 모델 학습, 외부 전송은 실행하지 않았습니다. 화면은 정적 렌더링으로만 확인했습니다.

- 첫 실행에서 `backend/tests/test_crosscheck_nightjoins_2026_12_30.py` 22건 통과, 2건 예상 실패입니다. 웹의 `src/crosscheckNightjoins.test.tsx`와 `src/manualPhrases.test.ts` 합계는 23건 통과, 6건 예상 실패입니다. 정적 렌더링에 대한 React 경고가 있었습니다.
- 인수 시험 수정 도중 `mvr` 3건 통과, 8건 예상 실패, 1건 실패였습니다. `backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h5_list_read_in_parts_skips_passes_added_confirmed_or_taken_back`의 대조군이 두 번째 확인으로 바뀐 사진을 옛 작업 번호로 찾았습니다. 같은 검사의 사진 번호로 바꾸고 새로 들어온 사진은 요구하지 않습니다.
- 확장한 원장 시험을 `-p no:mv_free_apps --runxfail`로 진단했습니다. `mvr` 3건 통과, 13건 실패, 건너뜀 0건입니다. 아래 전부가 해당 관찰까지 도달해 `Finding`으로 끝났습니다.

```text
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h1_dirty_rows_past_unindexed_cap_count_as_passed_under_shipped_release
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h2_project_without_ledger_file_counts_earlier_model_pass_as_ok
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h3_closed_release_while_lookup_is_filling
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h3_while_index_not_ready_rejected_picture_model_pass_counts_as_pass
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h4_hold_written_after_held_now_read_rollback_counts_as_pass_in_summary[model]
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h4_hold_written_after_held_now_read_rollback_counts_as_pass_in_summary[person]
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h5_deleted_tail_row_between_part_queries_raises_type_error
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h5_list_read_in_parts_skips_passes_confirmed_or_taken_back[False]
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h5_list_read_in_parts_skips_passes_confirmed_or_taken_back[True]
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h6_list_read_in_parts_returns_pass_twice_when_dirty_clears
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h7_model_without_whole_scans_every_pass_under_release_and_report_access
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h8_refresh_preserves_watch_confirmation
backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h8_watch_opens_second_connection_when_not_ready
```

E의 `backend/tests/test_closed_release_answers_2026_12_30.py` 전체를 `mvr`에서 `--runxfail`로 실행해 24건 통과, 17건 실패, 건너뜀 0건을 확인했습니다. 기존 18건과 새 대조군 6건은 통과했습니다. 같은 파일의 일반 실행(`mvr`, `xfail(strict=True)`)에서도 24건 통과, 같은 17건 예상 실패, 건너뜀과 일반 실패 각 0건입니다. 아래 17건은 전부 비교기가 오류를 한 줄도 내지 않아 `AcceptedFault`에서 실패했습니다. 준비 과정의 오류는 예상 실패로 처리하지 않습니다.

```text
backend/tests/test_closed_release_answers_2026_12_30.py::test_n10_a_balanced_policy_is_not_necessarily_true[negative]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n10_a_balanced_policy_is_not_necessarily_true[old_zero]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n10_a_balanced_policy_is_not_necessarily_true[project]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n10_a_balanced_policy_is_not_necessarily_true[results_with_chart]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n11_a_current_threshold_must_be_a_number_in_the_sweep[0.615]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n11_a_current_threshold_must_be_a_number_in_the_sweep[None]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n12_an_old_open_answer_must_not_survive_the_update[field]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n12_an_old_open_answer_must_not_survive_the_update[needed]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n12_an_old_open_answer_must_not_survive_the_update[opened]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n13_a_running_line_input_is_wrong_even_if_capabilities_agree[False]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n13_a_running_line_input_is_wrong_even_if_capabilities_agree[True]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n14_a_restore_must_preserve_the_update_even_when_a_value_reverts[counts-restore-1]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n14_a_restore_must_preserve_the_update_even_when_a_value_reverts[counts-restore-2]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n14_a_restore_must_preserve_the_update_even_when_a_value_reverts[new_field-restore-1]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n14_a_restore_must_preserve_the_update_even_when_a_value_reverts[new_field-restore-2]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n14_a_restore_must_preserve_the_update_even_when_a_value_reverts[whole_answer-restore-1]
backend/tests/test_closed_release_answers_2026_12_30.py::test_n14_a_restore_must_preserve_the_update_even_when_a_value_reverts[whole_answer-restore-2]
```

개발 서버에서 실행한 pytest, npm, Prettier, ESLint, Vitest와 하위 작업은 모두 종료됐습니다. E를 마친 뒤 다시 이 작업 폴더의 프로세스를 조회했을 때 조회용 셸 두 개만 남아 있었고 명령 종료와 함께 끝났습니다. 따로 띄운 서버는 없었으며 `mvr --drop`으로 작업 사본과 임시 폴더를 정리했습니다.

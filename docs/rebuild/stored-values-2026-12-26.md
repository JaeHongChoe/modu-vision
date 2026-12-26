# 저장한 판정에서 일부 항목을 읽지 못할 때

## 작성 경로와 변경 전 읽기 경로

|종류와 항목|쓰는 곳과 저장 형태|읽는 곳과 변경 전 영향|
|---|---|---|
|결정의 policy, passBasis, trial, sorting, modelId와 표시 정보|decision_records의 검사 기록과 line_inference의 장치 기록. 정책은 객체이며 미판정과 이전 버전에는 없거나 null. 근거는 나중에 추가한 객체|결정 목록·검색·CSV·JSONL·알림과 라인 재요청에서 정책이 빠지면 보류 판단도 빠지거나 응답 생성이 중단됨|
|결정의 verdict, humanVerdict, modelVerdict, initialVerdict, reasons, initialReasons|현재 판정은 한국어, 모델 판정은 OK·NG·REVIEW, 종류 분류에는 이름표도 있음. 최초 판정과 사유는 없는 버전도 있음. 사유는 문자열 목록이며 한 문자열로도 읽음|일별 요약, 운영 추이, 재검 목록, 실시간 파일 이동, 복구, 시운전, 재요청에서 사유를 글자로 나누거나 일부만 비교함. 시험 평가표와 진행 수는 판정 근거의 손상을 모름|
|검사 설정의 policyState, policy, mode, classes, watch, trial|inspection.freeze_policy와 실시간 검사 구간 변경. 현장 상태는 객체, 이름표는 문자열 목록. 정책 확정 전에는 null. 예전 검사에는 현장 상태가 없기도 함|홈과 검사 요약, 사진·행, CSV, 보고서, 실시간 검사에서 같은 검사를 열 수 있는지가 달랐음|
|정책의 automaticPassSuspended, automaticRejectHeld, verified, fieldReason, noCutoffReason, normalLabel, 기준값, autoOkOverride|검사와 라인의 공통 정책. 참·거짓과 선택적인 코드·수치. 예외는 사유와 승인자가 있는 객체 또는 null|보고서 표지와 표에서 문자로 쓴 거짓도 충족으로 읽거나 예외 사유에서 중단됨|
|사진의 verdict, verdictAtThreshold, reason, processingError, prediction, confidence, score, defectScore, heldModelGood, modelWouldPass, passCriterion|inspection의 사진 결과 객체. 종류 분류의 판정은 null일 수 있음. 사진 사유는 단일 코드. 미처리는 SQL NULL|검사 사진·행과 CSV, 예약 보고서와 수동 보고서의 공통 표, 재검 정렬에서 한 사진 때문에 중단되거나 합격이 남음|
|평가의 passCriterion.rule, reason, minimumDefects, facts|designation.pass_criterion과 _counts. held, stored_evaluation, 과거 manager_exception과 legacy_allowance. 평가가 없으면 null. 있으면 defects와 missed는 정수, total·overcalls·missedLocations·misclassifiedDefects는 선택|저장 평가 문장과 그래프가 빠진 놓침을 0으로 표시함. 정책과 사진 양쪽의 규칙을 다르게 읽음|

작성 이력은 git log -S로 policyState, passCriterion, autoOkOverride, initialReasons, reasons=, manager_exception, missed=를 추적했다. 최초 검사 81c440d88, 결정 dafc9a5cd, 평가 22fa2149d, 합격 기준 fdf3146c0, 최초 응답 5b70b5e1f·206c52282와 현재 작성 코드를 대조했다.

## 판정 원칙

1. 결정, 검사 설정, 사진 결과, 평가 수치는 각각 `stored_values.record`, `recipe`, `photo`, `evaluation`이 읽고 읽을 수 없는 항목 이름은 읽은 사본의 속성으로만 남긴다.
2. 비교 장수나 놓침 수가 없거나 숫자가 아니면 ‘기록 없음’으로 표시하고, 예와 아니요는 JSON의 참과 거짓만 인정한다.
3. 합격 근거에 읽을 수 없는 항목이 하나라도 있으면 합격을 재검으로 바꾸고 다시 검사하거나 백업 복원을 요청하도록 안내한다.
4. 사유 한 줄은 사유 하나이며 코드 전체가 일치해야 하고, 읽을 수 있는 불합격은 다른 항목에 문제가 있어도 유지한다.
5. 원문과 다른 행을 그대로 두며, 이전 버전에서 쓰지 않은 선택 항목에는 표시하지 않는다.

`record_unmatched`는 기록과 이력이 맞지 않을 때 쓰는 사유다. 저장한 값 자체를 해석할 수 없는 경우에는 `stored_unreadable`을 쓴다. 표시 문장은 “저장한 기록의 일부를 읽을 수 없습니다. 부품을 다시 검사하거나 서버 관리자에게 백업 복원을 요청하십시오.”이다.

### 같은 값을 묻는 다른 곳

|조회|값을 읽지 못할 때의 처리와 조회 범위|
|---|---|
|평가표의 evaluation_records와 evaluation_newness|모델 이름을 알 수 없는 행을 다른 모델의 연결 정보로 돌리지 않는다. 시각 열이 NULL인 행은 시간 색인에서 한 번 따로 읽고, 나머지는 같은 색인에서 시각과 결정 번호로 이어 읽는다. 두 경우 모두 이름이 있는 미해석 목록에 넣고 평가를 보류한다. 다른 모델의 정상 연결과 재사용 여부 계산은 그대로다.|
|calibration의 confirmed_rows|모델을 알 수 없거나 시각이 없거나 내용 일부를 읽지 못한 확인 기록을 보정 근거에 더하지 않는다. 보정에 앞서 확인할 충돌로 돌린다.|
|calibration의 _reject_counts와 field_reviews의 재계산|불합격 표본의 번복으로 자동 불합격을 중지할지 계산한다. 모델을 모르는 표본을 다른 모델의 번복으로 단정하지 않는다. 합격을 열 수 없는 조회여서 모델별 색인을 그대로 둔다.|
|drift의 일별 집계와 drift_watch의 최근 사진|날짜를 알 수 있는 행은 날짜 범위 안에서 모델 이름이 불명확하면 정상 범위라고 결론짓지 않는다. 날짜 자체가 없는 행은 특정 날짜에 넣지 않고 감시의 미측정 수에 넣는다. 최근 사진 중 모델 이름을 읽지 못한 행도 미측정으로 센다.|
|field_evidence의 field_no_rule과 _records|배정 규칙도 모델도 모르는 표본을 각 모델의 규칙에서 빠뜨리지 않는다. 기존 규칙·모델 색인을 유지하고 모호한 모델만 모은 부분 색인으로 한 번 더 찾는다. 배정은 기존 complete와 assigned가 읽는다. 읽지 못한 근거로 유리한 수를 늘리지 않는다.|
|field_evidence의 pending_archives, pending_run_review, _deleted_review|모델 이름이 목록이나 객체여도 폐기한 모델로 간주하지 않는다. 보관할 수 있는지 검사하는 조회는 검사 번호 범위만 읽는다. 이미 멈춘 이유를 설명하는 삭제 이력 조회는 모델별 미결 표본 색인을 그대로 쓴다.|
|notice_follow의 expected|설정 변경 전후의 알림 수 차이만 계산한다. 모델 이름을 알 수 없는 행은 설정 변경에 따른 특정 모델의 합격으로 더하지 않는다. 실제 발송은 현재 판정을 다시 읽는다.|
|decision_records의 일별 집계와 목록|일별 조회는 시각 색인 범위 안의 행을 읽는다. 모델 이름·시험 여부·판정을 읽을 수 없으면 그 번호를 남기며 유효한 불합격은 그대로 센다. 날짜나 결정 번호가 서로 모순돼 어느 날 누구의 기록인지 알 수 없는 경우의 집계 거절은 유지한다.|
|보고서, 진행 조건, 도우미와 실시간 복사|수동·예약 보고서는 같은 사진별 표와 표지를 쓴다. 수치가 잘못된 비교는 진행 조건 충족에 쓰지 않는다. review_counts는 그 전에 결정한 판정들을 더한다. 도우미 확인 카드와 실시간 복사에서도 저장한 판정을 읽는다.|

### 경계와 병합할 때 확인할 사항

- `unstarted._readable_rows`는 검사 설정 행이 없거나 객체가 아니거나 사진 결과·근거·집계가 JSON이 아니면 파일 단위로 처리한다. 해당 파일의 복귀 여부는 `unstarted`가 정한다. 객체인 검사 설정 안의 항목이나 JSON인 사진 결과의 모양만 잘못됐을 때는 해당 값에만 표시한다. SQL NULL인 미처리 사진은 평가 대상이 아니다.
- 판정 이력의 행동과 기록이 달라 생긴 별도 표시는 이 모듈에서 만들거나 없애지 않는다. 배정과 확인 이력을 복사할 때도 원문과 표시를 그대로 전달한다. 원문 비교나 기록 쓰기에는 화면용으로 읽은 사본을 사용하지 않는다.
- 사유 비교는 Python에서 `reason_codes`, SQL에서는 `reason_sql` 한 곳을 쓴다. 별도 등록 없이 열린 SQLite 연결에서도 동작하는 `json_each`로 스칼라 하나와 목록 원소를 순회한다. 객체의 값과 중첩된 목록은 코드가 아니다. 시운전의 예전 배열 첫 칸 색인은 그대로 두되 새로 만들지 않는다.
- 첫 검토 26, 39~42는 담당 브랜치에서 판단한다. 사유를 꺼낼 때 한 번 읽는 것으로 충분한 곳과, 원문 자체를 SQL 조건으로 걸러내는 곳을 구분해야 한다. 후자는 사후에 읽어도 이미 빠진 기록이 돌아오지 않으므로 조회 조건부터 바꿔야 한다. G8·G10은 변경하지 않았다.
- 검사 설정의 policy는 접수 직후 정해지기 전에 null일 수 있다. 예전 stored_evaluation에 facts가 null로 남은 사례도 있어 숫자 0으로 채우지 않는다. 모델 이름이 없는 과거 결정의 표시와, 그 결정을 특정 모델의 성과로 귀속하는 판단은 구별한다.

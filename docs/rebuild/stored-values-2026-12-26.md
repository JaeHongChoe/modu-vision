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

## 실제로 읽어 본 화면과 비용

개발 서버의 팀 모드에서 시험용 모델과 사진 3장으로 검사를 만들었다. 한 결정의 사유와 한 사진의 결과에 잘못된 값을 넣고 결정 목록, 검사 사진, 같은 검사의 HTML 보고서를 1366×768과 1920×1080에서 원래 크기로 확인했다. 결정 목록에서는 문장이 각각 네 줄과 세 줄, 검사 사진에서는 두 줄과 한 줄로 보였다. 보고서 사진별 표의 해당 행에도 문장이 온전히 보였다. 세 화면 모두 나머지 두 행이 보였고 검사와 보고서에는 재검 3장이 남았다. 보고서는 내려받은 HTML을 같은 브라우저에 표시했다. 캡처 6장은 저장소에 넣지 않았다. 빈 화면과 파일 전체 오류 화면은 이번에 따로 촬영하지 않았다.

개발 서버에서 검사 1건의 실제 저장 구조를 사용해 재검 결정 1,000건과 사진 50,000장을 만들었다. 기존 세 사진 외의 행은 같은 사진 결과를 복제했고 번호를 달리했다. 추론 시간은 포함하지 않았다. 목록은 HTTP 응답을 읽어 1,000건을 세기까지, CSV는 응답 전체 수신까지, 보고서는 생성 요청부터 완료 확인과 HTML 표 수신까지 걸린 시간이다. 한 번에 한 프로세스로 각각 다섯 번 측정했다. 각 칸은 최솟값이며 괄호 안은 측정 시점의 1분 부하다.

|항목|시작본 79310c2f8|최초 변경 후|사진 항목 순회 최적화 후|시작본 대비|
|---|---:|---:|---:|---:|
|결정 목록 1,000건|0.0853초 (5.64)|0.0995초 (8.26)|0.1056초 (10.15)|+23.8%|
|검사 CSV 50,000장|0.6047초 (5.67)|0.8743초 (7.76)|0.8242초 (10.05)|+36.3%|
|같은 검사의 보고서|5.2722초 (5.37)|5.6416초 (7.85)|5.9262초 (9.57)|+12.4%|

세 경로 모두 5%를 넘었다. 결정은 행마다 정책과 하위 근거를 확인하고 사진은 값의 종류와 적용 구간을 확인한 뒤 내보낸다. CSV는 행마다 약 4.4마이크로초가 더 걸렸다. 사진에 실제로 있는 항목만 순회해 첫 변경본보다 CSV 시간을 줄였다. 실행 시점의 부하 차이가 있어 코드만의 영향은 분리하지 못했다. 모두 재검인 표본이므로 합격 위주 검사에서 추가로 드는 원본 확인과 상태 집계 비용은 이 수치에 포함되지 않는다. 합격이 95%인 경우는 아래에서 따로 쟀다.

## 시험 내역

같은 시험을 여러 실행에 포함했다. 아래 수를 서로 더해 전체 시험 수로 보지 않는다. 개발 서버에서는 한 번에 한 실행만 시작했고 전체 백엔드 시험은 돌리지 않았다.

- 개발 서버에서 임시 비용 시험은 처음에 복제된 사진 이름을 확인하는 조건 때문에 1건 실패했다. 실제 행 수로 확인하도록 고친 뒤 시작본과 변경본 두 차례에 각 1건씩 통과했다. 개발 중 첫 병렬 실행은 지원하지 않는 인자로 수집 전에 중단됐다. 이후 단일 프로세스로 실행했다.
- 개발 서버에서 새 시험과 두 교차 검토 파일의 개발 중 첫 실행은 16 통과, 39 실패, 11 예상 실패, 16 오류였다. 시운전의 식 색인에 하위 질의를 넣을 수 없었다. 부분 재현 1은 7 통과, 1 실패, 1 오류, 부분 재현 2는 8 통과, 1 오류였다. 표본 관측만 있는 행과 과거 평가 형식을 구별한 뒤 교차 검토 1은 52 통과, 17 실패, 14 예상 실패였다. 이 중 담당 22건은 모두 통과했다.
- 개발 서버에서 다음 15개 파일은 1,047 통과, 15 실패, 30 예상 실패, 건너뜀과 오류 0이었다. 1분 부하 8.96에서 시작해 2,557.98초 걸렸다. 과정 중 결정 278,270회, 검사 설정 50,350회, 사진 34,185회, 평가 3,813회의 읽기를 셌다. 같은 값을 다른 곳에서 다시 읽은 횟수도 포함한다. 정상 보고서 시험의 과거 검사 모드 `verdict`를 잘못 표시한 9회가 있어 `inspection`과 같은 의미로 읽도록 고쳤다. 정상적으로 사람이 정정한 검사 사진에서 최초 모델 불합격과 되돌릴 수 없는 라인 불합격도 구분했다.
- 개발 서버에서 새 시험, 과거 기록, 보고서 표지, 일별 요약, 운영 추이의 다섯 파일을 메모리 정리 플러그인 없이 다시 실행했다. 1분 부하 12.56에서 59.82초에 247 통과, 실패·오류·건너뜀 0이었다. 결정 41,906회, 검사 설정 5,618회, 사진 21,464회, 평가 2,629회 중 의도적으로 손상시킨 경우 외의 표시가 0이었다. 이전 설치의 결정·검사 설정·사진 결과 18,975개도 표시 0이었다.
- 개발 서버에서 임시 복사본 네 개에 각각 합격 보류 제거, 빠진 수를 0으로 대체, 문자로 쓴 참·거짓 허용, 손상된 행 제외를 적용했다. 1분 부하 10.29에서 7.42초에 4건 모두 의도대로 단언에 실패했다.
- 개발 서버 팀 화면 시험은 내려받기 응답을 페이지로 직접 열어 1건 실패했다. 당시 임시 시험 제목은 ‘라인 재검은 오늘과 운영에서 원본을 열고, 기다림·맡기·판정 충돌과 되돌리기를 구분한다’였다. 응답 본문을 열도록 고친 뒤 ‘판정 기록과 검사 사진과 보고서의 저장 오류 안내’ 1건이 통과했다. 1분 부하 9.05에서 19.1초 걸렸다.
- mvg 51926707065는 새 시험, 도우미 판정 카드, 일별 요약, 변화 감시, 첫날 보정, 평가표 근거에서 262 통과, 5 실패였다. 보정에서 손상된 확인을 사진별 확인 시각과 공개 범위를 대조하기 전에 따로 빼던 오류를 고쳤다.
- mvg 51928047287은 웹 타입 검사·린트·단위 시험·빌드 작업 1건을 통과했다. 단위 시험 개수는 실행 도구에 나오지 않았다. mvg 51928550509는 도우미 브라우저 시험 46 통과, 실패·오류·건너뜀 0이었다.
- mvg 51929586653은 새 시험, 첫날 보정, 일별 요약, 운영 추이, 라인 응답에서 173 통과, 10 실패였다. 보정의 5건은 모두 통과했고 운영 추이에서 읽지 못한 값을 원래의 관측값으로 집계하는 문제를 고쳤다. 두 mvg 백엔드 실행 모두 예상 실패·오류·건너뜀은 0이었다. 교차 검토 두 파일은 개발 서버에서만 실행했다.

개발 서버 15개 파일의 이름은 다음과 같다.

```text
backend/tests/test_stored_values_2026_12_26.py
backend/tests/test_reason_of_the_photo.py
backend/tests/test_earlier_records_2026_12_24.py
backend/tests/test_unreadable_files_2026_12_24.py
backend/tests/test_unreadable_evidence_2026_12_23.py
backend/tests/test_one_verdict_at_every_exit.py
backend/tests/test_api_v2_report_cover.py
backend/tests/test_api_v2_reports.py
backend/tests/test_decision_summary.py
backend/tests/test_v2_operation_trends.py
backend/tests/test_line_answers_2026_12_22.py
backend/tests/test_watch_intake.py
backend/tests/test_line_timing.py
backend/tests/test_field_tally_2026_12_24.py
backend/tests/test_pass_progress.py
```

## 추가 확인과 남은 범위

- 준비된 895c4d3fb를 d2925d6a0에서 한 차례 병합했다. 판정 이력 대조 사유와 저장 항목을 해석하지 못한 사유를 따로 유지했다. 기존 사진 사유 시험은 일반 안내 대신 저장 오류 안내를 확인한다. 일별 요약 시험은 날짜와 결정 번호가 분명하면 일부 항목이 잘못돼도 나머지 수와 해당 번호를 받도록 변경했다.
- 합격을 내보내는 경로에서는 원본을 검사 번호와 사진 번호로 찾는다. 결정 목록 한 번에 같은 검사 파일은 한 번 열어 해당 사진과 당시 구간 설정을 읽고, 예전 기록에서 판정 근거를 복원할 때도 그 연결을 쓴다. 판정 시점이 다른 두 응답 사이에 연결을 보관하지 않는다.
- 물체 검출에서는 구버전이 사진별 미검 수를 쓰지 않았으면 위치를 놓친 사진 수를 대신 쓰던 규칙을 보존했다. 저장한 값 자체가 수가 아니면 대신 계산하지 않는다. 검증을 끝내지 못했을 때 작성하는 null도 합격 근거가 되지 않는다. 수치의 두 작성 경로는 5009d5853과 0aaccbbfb에서 확인했다.
- 잘못된 모양은 한 표에서 각 항목별로 시험했다. 선택 항목을 쓰지 않았거나 null이 허용된 이력, 실제로 허용되는 단일 문자열·빈 목록·정수·참은 제외했다. 목록, 표, 파일, 보고서에는 여러 행을 한꺼번에 넣었다. 각 화면·각 API에 모든 항목과 모든 모양의 조합을 하나씩 주입하지는 않았다. 실제 고객 기록, 장시간 감시 중 동시 손상, 색인의 대규모 부하, GPU 학습, 백엔드 전체와 병합 후 전체 브라우저 시험은 확인하지 않았다.
- 현재 기록은 원래 사유를 읽는 답과 현재 판정을 분리한다. 정상 검사에서 사람의 확인으로 바뀐 모델 불합격과 라인이 이미 내보낸 불합격을 구별한다. 제품이 저장한 것으로 확정할 수 없는 `verdict` 모드는 정상 보고서 시험의 이력에 맞춰 일반 검사로 읽었다. 임의의 긴 문자는 4,096자까지 받았다. 그보다 긴 과거 사용자 입력을 실제로 저장한 설치가 있는지는 확인하지 못했다.

### 병합 뒤 확인

개발 서버에서 d9a116c36으로 새 시험과 두 교차 검토, 사진 사유, 이전 설치 기록, 보고서 표지, 결정 집계, 운영 추이, 라인 응답, 라인 시간, 첫날 보정 중 앞서 실패가 있었던 두 함수의 경우를 실행했다. 1분 부하 12.17에서 674.91초에 427 통과, 18 실패, 14 예상 실패, 오류·건너뜀 0이었다. 결정 76,884회, 사진 22,051회, 검사 설정 10,598회, 평가 6,206회를 읽었다. 의도적으로 손상한 값 이외의 표시가 0이었다. 새 시험 한 건에서 라인이 합격을 내보낼 수 없는 상태의 자동 판정을 정상 합격 대조군으로 썼다. 사람의 확인 이력을 갖춘 대조군으로 바꾸었다.

- 담당한 첫 검토 01, 02, 05~15, 25, 32~37, 43과 두 번째 검토 G9까지 22건이 통과했다. 이들만 엄격한 예상 실패 표시를 뗐다. 추가 요청한 모델 미상과 시각 누락은 별도의 시험에서 정상 117행을 남기고 잘못된 7행을 이름으로 보류했다.
- 두 교차 검토에 남은 실패 17건 중 13건은 다른 담당 범위의 엄격한 예상 실패가 통과한 것이다. 여기에는 42의 첫 응답 경우도 포함한다. 나머지 4건은 첫 검토의 예상 시간 시험 대역이 받는 인자 수 차이, 두 번째 검토의 결과 2건에 대한 보고서 표 비교, 평가 근거 요청 1건의 409 응답이다. 해당 검토의 기대값을 고치지 않았다. 26, 39~42와 G8, G10의 종료 판단은 각 담당자에게 남겼다.

86eacf99c에 검색 대조군 수정까지 적용한 개발 서버 시험은 1분 부하 6.77에서 68.98초에 105 통과, 실패·오류·건너뜀·예상 실패 0이었다. 새 시험, 일별 요약, 운영 추이, 미검 수치 표시와 `test_every_shared_reason_ends_in_a_round_2026_12_25.py`의 사유 분류 두 항목을 메모리 정리 플러그인 없이 실행했다. 결정 31,695회, 사진 11,003회, 검사 설정 5,666회, 평가 2,578회 중 정상 자료의 표시가 0이었다. 당시에는 원본·설정·결정 중 하나만 손상돼도 집계할 때 나머지 원본까지 매번 다시 읽었다. 아래 추가 작업에서 집계 시점과 그에 따른 시험 조건을 변경했다. 새 사유는 개별 기록에 걸리는 보류로 분류했다. 두 API 생성기는 개발 서버에서 다시 실행했으며 생성 파일 변경은 없었다.

79516f52c의 새 시험 파일을 개발 서버에서 단독 실행했다. 1분 부하 7.78에서 26.09초에 14 통과, 실패·오류·건너뜀·예상 실패 0이었다. 별도 언급한 실행 이외에는 서버의 기본 메모리 정리 설정을 유지했다. 백엔드 반복 시험은 API 설명을 한 번 생성해 재사용하는 설정을 사용했다.

마지막 교차 검토는 같은 79516f52c에서 두 파일을 개발 서버로 보내 다시 실행했다. 1분 부하 8.10에서 228.16초에 44 통과, 17 실패, 14 예상 실패, 오류·건너뜀 0이었다. 위의 담당 22건은 모두 통과했고 나머지 17건의 실패 내역은 같았다. 개발 서버에서 이 작업 폴더를 사용하는 프로세스를 조회했을 때 조회용 셸만 남았다. 시험과 임시 서버, 브라우저는 모두 종료됐고 `mvr --drop`으로 작업 사본을 정리했다.

### 병합 전에 살필 점

- 사유 목록 전체를 비교하는 시험과 `pass_stops.REASONS`에 같은 사유가 남아야 한다. `pass_stops`에서는 개별 기록의 보류다. 이력과 근거를 대조할 수 없다는 기존 사유도 그대로 둔다.
- 검사·보고서의 사진별 구간을 읽는 부분, 결정 목록의 응답용 사본, 재검 목록의 SQL 열 순서가 다른 변경과 겹친다. 예전 구간과 최신 구간을 바꿔 읽거나 화면용 사본을 저장하지 않도록 유의한다. `record_recovery`의 SQL에 남은 사유 첫 칸 비교는 조회 전에 `reason_sql`을 써야 한다. `carried`에서 이미 꺼낸 사유를 비교할 때는 `reason_codes` 한 번으로 충분하지만 원문을 다시 저장하는 경우에는 읽은 사본을 저장하지 않는다.
- 4,096자를 넘는 정상 과거 입력이 있었는지 확인이 필요하다. 집계 시점에 관한 추가 변경은 아래에 기록했다.

## 합격이 많은 설치의 조회 비용과 집계 시점

합격을 내보내는 판단은 읽을 때마다 원문을 확인한다. 집계와 검색 조건은 저장할 때 또는 새 버전이 처음 읽을 때의 판단을 쓴다. 운영 추이는 8번째 규칙으로 기존 자료를 다시 채운다. 재검 목록은 이미 색인에 있는 후보만 추가로 확인하고 색인이 완성되기를 기다리지 않는다. 일별 요약은 해당 날짜의 결정 기록을 읽고 시험 평가표는 평가에 필요한 결정 기록을 읽는다. 같은 응답에서 정책 원문이 완전히 같을 때만 한 번 읽은 결과를 함께 쓴다.

이전 설치의 사진 결과는 검사별 최초 준비 단계에서 한 번 읽는다. 판독할 수 없는 사진은 원래 결과와 판정 이력은 그대로 두고 근거에 `storedResultIssue`를 남겨 기존 재검 집계와 필터에 반영한다. 이 확인의 완료 여부는 `unreadable_result_ids` 색인으로 안다. 검사 설정과 실시간 검사에서 이미 끝난 구간의 설정은 다시 읽는다. 설정을 읽지 못한 구간의 합격은 그 구간에 한해 보류한다.

**한계**  집계가 끝난 뒤 제품을 거치지 않고 저장 파일의 값만 바꾸면, 목록의 행이나 내보낼 답은 즉시 보류되더라도 검색 조건과 집계에는 예전 합격이 남을 수 있다. 다음에 제품이 관련 값을 다시 쓰거나 다음 버전이 집계를 다시 만들 때 반영된다. 예를 들어 합격 조건으로 검색해 찾은 한 행이 현재 판정으로는 재검일 수 있다. 집계 수로 개별 부품의 합격을 결정하지 않는다.

### 개발 서버의 측정 방법

기준은 3665d8be9의 백엔드 코드다. 두 버전 모두 개발 서버에서 같은 임시 시험을 한 프로세스씩 실행했다. 추론을 대신한 시험용 분류 검사의 실제 결정과 사진 결과를 바탕으로 자료를 만들었다. 최근 30일에 결정 100,000건을 배치했고 라인과 검사가 각각 절반이다. 합격 95,000건, 재검 1,000건, 불합격 4,000건이다. 가장 최근 하루는 검사 결정 50,000건으로 채웠다. 결정 집계와 색인 준비는 측정에서 제외하고, HTTP 요청부터 응답 본문 수신까지 다섯 번 중 최솟값을 썼다. 평가표는 매번 이전 계산 결과를 비우고 요청했다. 결정 목록과 평가표를 잰 뒤 같은 검사에 사진을 더해 100,000장으로 맞췄다. 사진 중 합격 95,000장, 불합격 5,000장이다. 검사 상태와 합격 사진 첫 페이지는 이 시점에 쟀다. 계속 사진이 들어오는 중의 동시 쓰기와 구버전 자료의 최초 준비 시간은 포함하지 않았다.

### 개발 서버 측정 결과

단위는 초이며 괄호 안은 해당 항목을 다섯 번 잰 직후의 1분 부하다. 한도는 기준의 1.3배와 기준에 0.2초를 더한 값 중 큰 쪽이다. 열 경로 모두 한도 안에 들었다. 부하가 서로 달랐으므로 시간이 줄어든 항목에서 차이 전체를 코드 변경의 효과로 해석할 수는 없다.

|조회|기준 3665d8be9|처음 변경|최종 경로|한도|
|---|---:|---:|---:|---:|
|30일 운영 추이|0.02866 (15.49)|0.02216 (11.25)|0.02133 (7.50)|0.22866|
|하루 결정 50,000건 요약|0.95934 (15.77)|1.51559 (10.75)|0.83840 (6.74)|1.24714|
|합격 검색 첫 50건|0.02788 (15.77)|0.01755 (10.75)|0.01671 (7.50)|0.22788|
|재검 검색 첫 50건|0.04504 (15.77)|0.02606 (10.75)|0.02592 (7.50)|0.24504|
|불합격 검색 첫 50건|0.01451 (15.77)|0.00944 (10.75)|0.00776 (7.50)|0.21451|
|재검 대기 1,000건 중 첫 100건|0.34560 (16.03)|0.39666 (10.45)|0.39381 (7.50)|0.54560|
|사진 100,000장 검사 상태|0.00878 (15.96)|0.00943 (10.21)|0.00893 (7.25)|0.20878|
|현재 합격 사진 첫 100장|0.07638 (15.96)|0.08005 (10.21)|0.08167 (7.25)|0.27638|
|검사 결정 1,000건 목록|0.15441 (16.03)|0.17876 (10.45)|0.17766 (7.50)|0.35441|
|시험 평가표 미리보기|9.35439 (15.96)|15.96098 (10.21)|11.45826 (7.25)|12.16071|

첫 변경에서 일별 요약과 평가표 미리보기가 한도를 넘었다. 평가표는 이미 읽은 결정의 사본에 표시를 유지하고 정책 원문이 같을 때 읽은 결과를 함께 써서 한도에 들었다. 같은 단계에서 일별 요약은 1.35293초(7.50)로 여전히 한도를 넘었다. 일별 요약은 날짜, 결정 번호, 확인 이력은 매번 대조하고 판정에 쓰는 항목을 묶은 JSON 값이 같은 경우에만 공통 판독 결과를 재사용하도록 바꿨다. 두 캐시는 조회 한 번이 끝나면 버린다. 마지막 변경은 일별 요약에만 적용해 그 항목만 같은 자료로 다시 재고 나머지 아홉 항목은 직전 측정값을 썼다. 측정용 사본에서는 3665d8be9와 다른 백엔드 제품 코드를 해당 버전으로 바꿔 기준을 쟀다. 브랜치를 병합하지 않았다.

### 이번 변경의 시험

제품 코드 b6fdc9946까지 개발 서버를 통해 한 번에 한 프로세스로 확인했다. 아래 실행에는 중복 항목이 있다. 이번 추가 작업에서는 전체 백엔드, 브라우저, 호스팅 시험을 실행하지 않았다.

- 개발 서버의 임시 측정 시험은 기준, 첫 변경, 반복 판독 축소 뒤 각 1건 통과했다. 시작 시 1분 부하는 각각 14.36, 13.99, 8.12였다. 실패·오류·건너뜀·예상 실패는 모두 0이었다.
- 개발 서버 9개 파일은 1분 부하 10.16에서 573.05초에 246 통과, 6 실패, 오류·건너뜀·예상 실패 0이었다. `test_stored_values_2026_12_26.py`, `test_decision_summary.py`, `test_v2_operation_trends.py`, `test_reason_of_the_photo.py`, `test_inspection_runs.py`, `test_camera_preview_upgrade.py`, `test_evaluation_sheets.py`, `test_inspection_waits_for_its_file_2026_12_25.py`와 `test_one_verdict_at_every_exit.py`의 `test_a_pass_stopped_while_the_copy_is_made_does_not_reach_the_pass_folder`를 실행했다. 실패한 카메라 이전 자료 6건은 메모리 정리 플러그인을 끄고 다시 실행해 1분 부하 9.58에서 7.17초에 같은 6건이 실패했다. 통과·오류·건너뜀·예상 실패 0이었다.
- 검사 결정 작성기는 dafc9a5cd부터 자동 판정 정책이 없으면 빈 객체와 그 요약값을 함께 저장했다. 이 형식으로 사람이 합격을 확인한 검사 결정에 표시가 잘못 붙었다. 검사·실시간 검사에서 사람이 확인했고 빈 객체의 실제 요약값도 맞을 때만 이 형식을 허용했다. 빈 객체가 원래 정책을 대신하거나 사람이 확인하지 않은 경우도 별도로 시험했다.
- 마지막 개발 서버 실행은 1분 부하 6.77에서 76.76초에 48 통과, 실패·오류·건너뜀·예상 실패 0이었다. 일별 요약 측정 1건과 새 시험 파일, 일별 요약, 카메라 이전 자료 세 파일이다. 처음에 실패한 6건도 통과했고 이전 설치 자료 18,975개에 붙은 표시가 0건이었다. 두 번째 실행에서 확인한 이전 자료 문제를 고친 뒤 나머지 여섯 파일 전체를 다시 실행하지는 않았다. 개발 서버의 작업 경로에 남은 프로세스는 확인용 셸뿐이었으며 `mvr --drop`으로 작업 사본을 정리했다.

이번 추가 작업에서 두 차례 실패한 뒤 마지막에 통과한 시험은 다음과 같다.

- `backend/tests/test_camera_preview_upgrade.py::test_existing_hold_restores_the_actual_human_result_and_never_replays_it[model]`
- `backend/tests/test_camera_preview_upgrade.py::test_existing_hold_restores_the_actual_human_result_and_never_replays_it[newer]`
- `backend/tests/test_camera_preview_upgrade.py::test_existing_hold_restores_the_actual_human_result_and_never_replays_it[still-blocked]`
- `backend/tests/test_camera_preview_upgrade.py::test_existing_hold_restores_the_actual_human_result_and_never_replays_it[changed]`
- `backend/tests/test_camera_preview_upgrade.py::test_existing_hold_restores_the_actual_human_result_and_never_replays_it[photo]`
- `backend/tests/test_camera_preview_upgrade.py::test_existing_hold_restores_the_actual_human_result_and_never_replays_it[both]`

### 첫 작업에서 실패·오류가 한 번이라도 있었던 시험

같은 항목은 실행을 묶었다. 엄격한 예상 실패가 통과해 실패로 집계된 항목도 포함한다.

- `backend/tests/test_api_v2_report_cover.py::test_inspection_report_first_page_counts_corrections` — 개발 서버 15개 파일
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_catalogue_labels` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_checkpoint_replay` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_deleted_role` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_evidence_before_and_after` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_folder_spelling` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[choose]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[clear]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[delete]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[folder]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[import]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[move]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[new]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[photo]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_frozen_policy[rename]` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_label_with_upload` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_live_rename` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_patch_forecast` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_picture_changes_between_questions` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_proposal` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_rename_stored` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_rename_unrelated` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_replay` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_shapes` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_single_changed` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_unrelated_changes` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_a_bad_photo_reason_keeps_the_page` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_a_bad_photo_rule_keeps_the_report` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_a_field_stop_survives_a_policy_of_the_wrong_type` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_a_replay_with_an_unreadable_policy_returns_review` — 개발 중 첫 실행 오류, 부분 재현 1 오류, 부분 재현 2 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_an_explicit_reject_in_broken_reasons_blocks_a_line_pass` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_changed_evidence_cannot_become_an_ordinary_review` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_damaged_exception_is_not_normal_permission` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_empty_light_checkpoint_is_not_an_installed_start` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_estimate_separates_the_two_default_models` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_explicit_missing_file_is_refused_before_acceptance[search]` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_explicit_missing_file_is_refused_before_acceptance[single]` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_field_verification_requires_boolean_true` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_invalid_field_reason_does_not_take_the_report` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_invalid_override_does_not_take_the_report` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_malformed_reasons_do_not_erase_a_recheck_explanation` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_model_not_ready_without_a_second_error_flag` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_non_object_evaluation_does_not_take_the_inspection_report` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_one_failure_reason_stops_a_replayed_pass` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_original_line_reason_is_one_code[answer]` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_queue_uses_the_first_text_reason` — 개발 중 첫 실행
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_queued_candidate_keeps_its_promised_start[2-automatic]` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_queued_candidate_keeps_its_promised_start[2-search]` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_queued_candidate_keeps_its_promised_start[4-automatic]` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_queued_candidate_keeps_its_promised_start[4-search]` — 개발 중 첫 실행, 교차 검토 1, 병합 뒤 확인, 마지막 교차 검토
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_repeat_review_reads_one_reason_as_one_code` — 개발 중 첫 실행 오류
- `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_unrecorded_misses_are_not_zero` — 개발 중 첫 실행 오류
- `backend/tests/test_day_one_calibration.py::test_a_reject_whose_region_cannot_be_read_stops_the_proposal_and_is_named[{'policy': 'damaged'}]` — 호스팅 51926707065
- `backend/tests/test_day_one_calibration.py::test_a_reject_whose_region_cannot_be_read_stops_the_proposal_and_is_named[{'policy': []}]` — 호스팅 51926707065
- `backend/tests/test_day_one_calibration.py::test_a_reject_whose_region_cannot_be_read_stops_the_proposal_and_is_named[{'policy': {'inspectionRegion': 'damaged'}}]` — 호스팅 51926707065
- `backend/tests/test_day_one_calibration.py::test_a_reject_whose_region_cannot_be_read_stops_the_proposal_and_is_named[{'policy': {'inspectionRegion': []}}]` — 호스팅 51926707065
- `backend/tests/test_day_one_calibration.py::test_an_unreadable_region_waiting_for_a_second_person_blocks_without_showing_the_first_verdict['$.policy','damaged']` — 호스팅 51926707065
- `backend/tests/test_decision_summary.py::test_damaged_daily_record_never_yields_a_partial_total[integer-trial]` — 개발 서버 15개 파일
- `backend/tests/test_decision_summary.py::test_damaged_daily_record_never_yields_a_partial_total[string-trial]` — 개발 서버 15개 파일
- `backend/tests/test_decision_summary.py::test_damaged_daily_record_never_yields_a_partial_total[verdict]` — 개발 서버 15개 파일
- `backend/tests/test_earlier_records_2026_12_24.py::test_the_verdict_is_the_one_that_was_shown_or_its_difference_is_listed[2026-12-23-recovery]` — 개발 서버 15개 파일
- `backend/tests/test_stored_values_2026_12_26.py::test_every_copy_keeps_the_row` — 개발 중 첫 실행 오류
- `backend/tests/test_stored_values_2026_12_26.py::test_forms[photo-base2-verdict verdictAtThreshold reason heldModelGood passCriterion passCriterion.rule]` — 개발 중 첫 실행
- `backend/tests/test_stored_values_2026_12_26.py::test_forms[recipe-base1-policy policyState policyState.labels policy.automaticPassSuspended policy.autoOkOverride]` — 개발 중 첫 실행, 부분 재현 1
- `backend/tests/test_stored_values_2026_12_26.py::test_forms[record-base4-policy.passCriterion policy.passCriterion.rule policy.passCriterion.facts policy.passCriterion.facts.missed]` — 개발 중 첫 실행
- `backend/tests/test_stored_values_2026_12_26.py::test_search_and_trends_do_not_trust_a_cached_pass` — 병합 뒤 확인
- `backend/tests/test_v2_operation_trends.py::test_a_damaged_field_cannot_make_the_ledger_unreadable_or_hide_a_rejection[nonboolean-trial]` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_a_damaged_field_cannot_make_the_ledger_unreadable_or_hide_a_rejection[wrong-model-type]` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_a_damaged_field_cannot_make_the_ledger_unreadable_or_hide_a_rejection[wrong-name-type]` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_a_damaged_field_cannot_make_the_ledger_unreadable_or_hide_a_rejection[wrong-part-type]` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_existing_partial_facts_are_reconciled_without_reclassifying_valid_decisions` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_sorting_categories_do_not_mask_unreadable_decisions` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_trends_days_pareto_and_hold` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_unknown_verdict_and_overflowing_time_do_not_disappear_or_count_as_human_reviews[api]` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_unknown_verdict_and_overflowing_time_do_not_disappear_or_count_as_human_reviews[run]` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_v2_operation_trends.py::test_unknown_verdict_and_overflowing_time_do_not_disappear_or_count_as_human_reviews[watch]` — 호스팅 51929586653, 개발 서버 15개 파일
- `backend/tests/test_values_bench_tmp.py::test_cost` — 비용 예비 측정
- `backend/tests/test_values_mutation_tmp.py::test_boolean` — 변경 검출 시험
- `backend/tests/test_values_mutation_tmp.py::test_count` — 변경 검출 시험
- `backend/tests/test_values_mutation_tmp.py::test_hold` — 변경 검출 시험
- `backend/tests/test_values_mutation_tmp.py::test_row` — 변경 검출 시험

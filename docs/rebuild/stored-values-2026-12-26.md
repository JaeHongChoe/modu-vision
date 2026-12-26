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

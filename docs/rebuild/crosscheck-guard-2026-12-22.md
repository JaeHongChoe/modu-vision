# 두 사람 확인의 첫 판정 가림 교차 검증 · 2026-12-22

**병합하지 마십시오.** 첫 불합격을 읽은 담당자와 관리자가 같은 사진의 두 번째 의견을 제출할 수 있습니다. 검사자는 취소한 첫 의견을 결정 기록에서 읽을 수 있습니다. 사진 본문을 아직 보내지 않았거나 아예 보내지 않은 경우에도 두 번째 합격이 성립합니다. 검사 결과를 출하에 사용하기 전에 이 경로들을 닫아야 합니다.

검토한 제품 커밋은 `b95c4c7842155ae0e38643fa757e15f9f201ee30`입니다. 통합 기준 이후 병합을 제외한 17개 커밋을 확인했습니다. 검토 기간에는 기준을 옮기지 않았습니다. 제품 코드는 바꾸지 않았습니다.

## 판정 기준

두 번째 의견을 낼 수 있는 계정이라면 첫 판정 유무에 따라 읽을 수 있는 정보나 거절이 달라져서는 안 됩니다. 아래에서 **중대**는 판정값을 알아내거나 불량이 통과할 수 있거나 기록의 진실성이 깨지는 경우입니다. **경미**는 값까지는 알 수 없으나 판정이 있었다는 사실이나 시각이 새거나 작업을 불필요하게 막는 경우입니다. ‘가림’이라고 표시하고 담당자 이름을 보여 주는 현재 화면도 이 기준에 따라 평가했습니다. 이 기준을 충족하려면 ‘두 사람 확인’만 따로 세고 배정하는 현재 작업 방식도 함께 검토해야 합니다.

백엔드 재현은 `backend/tests/test_crosscheck_guard_2026_12_22.py`에 있습니다. 표의 함수명은 `test_`를 생략했습니다. 파일 경로는 별도 표시가 없으면 `backend/api/v2/` 아래입니다.

## 중대

| 번호 | 재현과 영향 | 근거와 시험 |
|---|---|---|
| X1 | 담당자와 관리자는 배정 직전 사진 응답에서 불합격을 읽습니다. 같은 계정이 배정을 맡으면 새 응답에서 판정은 비지만 방금 본 사람의 불합격 의견을 200으로 기록합니다. 담당자에게서 검토 권한을 빼고 보기 전용으로 바꿨다가 검사자로 돌려도 같습니다. | `access.py:33–44,133–147,245–254`, `review_queue.py:680–704`, `read_then_claim`, `role_change`, `eligible_before_claim`, `home_summary.py:172–182`, `operation_trends.py:450–498`, `drift.py:210`, `decision_records.py:534–562` |
| X2 | 첫 계정이 받은 ETag만 두 번째 계정으로 전달했습니다. 그 계정의 최초 사진 요청이 304와 본문 0바이트로 끝났는데도 0.45초 뒤 합격을 받습니다. 별도 시험에서 ASGI 전송을 본문 첫 바이트 앞에서 멈췄을 때도 합격이 먼저 기록됩니다. 서버가 검사용 사진을 보냈다는 사실이 성립하지 않습니다. | `shown.py:61–76,114–126`, `inspection.py:2054–2056`, `review_queue.py:650–651`, `no_body_no_pass[304]`, `delivery_clock` |
| X3 | 실제 경과 약 0.233초에 시험 프로세스의 달력 시각만 2초 앞당기면 합격이 기록됩니다. 시스템 시계 자체는 바꾸지 않았습니다. | `shown.py:68,84–95`, `wall_clock_jump` |
| X4 | 100%에서 합격 세 건이 모두 두 번째 확인을 기다리는 것을 확인했습니다. 1%로 낮추자 개발 서버의 세 건 모두 대기 표시 없이 합격으로 보였습니다. 선택되는 사진은 실행마다 달라집니다. 이미 정한 대상도 조회 시점의 비율로 다시 뽑습니다. 0%일 때 집계가 열리는 기존 지적과 별개입니다. 실제 장비로 합격 신호가 전송된 것까지 시험하지 않았습니다. | `review_claims.py:122–133,152–161`, `inspection.py:1788–1800`, `review_queue.py:264–275,574–584`, `no_release_on_lower_share` |
| X8 | 첫 사람이 불합격을 취소한 뒤 검사자가 결정 기록과 이름 검색에서 첫 판정값과 작성자를 읽습니다. 취소 후에는 현재 판정만 보고 가림을 해제해 이전 이력을 보냅니다. 부품 직접 확인으로 합격한 뒤 취소한 경우에는 메모도 그대로 읽힙니다. | `decision_records.py:327–343,766–775,832–846,870–921`, `withdrawn`, `withdrawn_memo` |
| X10 | 라인 재검에서 사진을 열지 않고 부품 직접 확인과 메모를 제출했습니다. 화면에 온 최신 번호를 쓰면 미판정은 200이고 첫 합격 대기는 422 `photo_not_shown`입니다. 사진 보관 여부와 관계없이 같습니다. 라인은 합격만 대기하므로 거절로 첫 합격을 알아냅니다. 두 번째 사람의 메모를 인정하라는 뜻은 아닙니다. | `line_inference.py:856–870,909–930`, `line_statement` |
| X12 | 0%에서 검사자가 첫 불합격을 읽고 관리자가 비율을 100%로 올렸습니다. 이 검사자가 바로 그 사진을 맡아 두 번째 의견을 기록합니다. 소급해서 대상으로 삼을 때 이미 답을 본 사람을 배제하지 않습니다. | `access.py:147–154`, `review_claims.py:127–133`, `review_queue.py:268–275,680–704`, `retroactive_draw` |

### 배정 전부터 열어 둔 브라우저 탭에서도 첫 판정이 남습니다

X1은 두 계정으로 격리한 팀 서버 화면에서도 재현했습니다. 관리자가 검사 목록을 열고 검사자가 첫 불합격을 기록했습니다. 관리자의 열린 탭에서 ‘두 사람 확인 대기 사진’을 펼친 뒤 같은 세션으로 그 사진을 맡았습니다. 배정 직후 서버에 다시 물으면 판정이 비었지만 기존 표에는 **불합격과 첫 검사자 이름이 모두 남았습니다**. 재현 시험은 `web/e2e-team/crosscheck-guard.spec.ts:57–171`입니다.

표는 React Query에 남은 대기 사진 목록을 그립니다. 이 탭의 조회 키에는 검사와 확인 결과가 들어가고, 배정만으로는 확인 결과 버전이 바뀌지 않습니다. `web/src/screens/inspection/SecondCheckNotice.tsx:98–121,166–186`, `web/src/api/hooks.ts:905–916,955–985`, `web/src/main.tsx:34–36`, `review_claims.py:218–222`를 확인했습니다. 권한이 달라진 뒤 다른 화면으로 이동할 때는 `web/src/screens/access/ProjectRoute.tsx:681–709`가 이동 상태에 담긴 배정 정보를 읽습니다.

주소, 해당 탭의 현재 `history.state`, localStorage, sessionStorage에서는 새로 만든 첫 검사자의 고유 이름이 검출되지 않았습니다. 이 검사는 판정 문자열의 모든 사본, 다른 방문 기록, 브라우저 메모리 전체가 비었음을 보장하지 않습니다. 화면의 표와 새 HTTP 응답을 대조했으며 내부 캐시를 직접 덤프하지 않았습니다.

## 판정 유무와 작업 제한

다음은 첫 판정이 있었다는 사실과 작업 가능 여부를 비교한 결과입니다. 이 자료만으로 첫 합격과 첫 불합격을 구분하지 못하는 경우는 **경미**로 분류했습니다.

| 번호 | 심각도 | 관찰한 차이 | 근거와 시험 |
|---|---|---|---|
| X5 | 경미 | 같은 도우미 요청에서 미판정이면 불합격 승인 카드가 나옵니다. 첫 판정이 있으면 오류로 끝납니다. 모델이 읽는 검사 도구에는 `operator_decision`과 기록 번호가 남고, 대기열 도구의 종류별 수가 달라집니다. | `backend/assistant/runtime.py:1209–1210,1460–1465`, `backend/assistant/decision_preview.py:270–276,329–339`, `assistant` |
| X6 | 경미 | 사진 전송 기록이 없는 계정의 기록 번호 0 합격 요청은 422 `photo_not_shown`에서 409 `revision_conflict`로 바뀝니다. 번호를 생략하면 409 `already_decided`입니다. 기록 번호 1 되돌리기는 409에서 200으로 바뀝니다. | `inspection.py:2250–2268,2381–2394`, `refusal` |
| X6 | 경미 | 같은 후보 전송이 409 `revision_conflict`에서 403 `blind_second_check`로 바뀝니다. 영역이 없는 사진의 영역 확인도 404에서 409로 바뀝니다. 일반 재검 배정은 200에서 404로, 두 사람 확인 배정은 404에서 200으로 바뀝니다. 배정 전 의견 시도는 404와 409로 갈립니다. | `field_learning.py:218–240`, `access.py:106–108,179–188`, `review_queue.py:680–695,715–720`, `refusal` |
| X7 | 경미 | 검사 목록과 상세의 `decisionVersion`이 0→1→2로 바뀝니다. 사진 두 경로에는 `decisionRevision`, 판정 사유와 대기 상태가 남습니다. 변경분만 조회하면 대상 사진 한 장을 집어낼 수 있습니다. 되돌려도 변경분에 남습니다. | `inspection.py:1590–1594,1782–1800,1850–1861,2002–2023`, `decision_records.py:223–234`, `unchanged_read`, `withdrawn_metadata` |
| X7 | 경미 | 별도 대기 사진 조회가 0장에서 1장으로 바뀌고 대기열의 종류, 순서, 집계와 첫 사람 이름이 바뀝니다. 검사 결과 CSV에는 검토 시각과 대기가 남습니다. | `inspection.py:1834–1849,2506–2537`, `review_queue.py:267–275,365–381,527–539`, `unchanged_read` |
| X7 | 경미 | 결정 기록과 검색의 변경 이력이 빈 배열에서 기록 번호 1이 든 배열로 바뀝니다. `reviewedOnly=true`로 확인한 사진만 찾으면 대기 중인 사진이 나타납니다. 형식에 따라 키가 사라지기도 합니다. | `decision_records.py:634–654,835–846,869–878`, `unchanged_read` |
| X7 | 경미 | 같은 사진과 보고서인데 첫 판정 이후 `disk-usage`의 검사 파일 크기가 113,631바이트에서 138,207바이트로 커졌습니다. 취소해도 138,207바이트였습니다. 다른 쓰기가 없는 작은 검사에서 드러난 차이입니다. | `lifecycle.py:314–336`, `unchanged_read`, `withdrawn_metadata` |
| X9 | 경미 | 담당자 또는 관리자가 다른 사진의 두 사람 확인을 이미 맡고 있어도 사람별 검토 속도에서 첫 사람의 판정 수와 1초 미만 건수가 한 건 증가합니다. | `decision_records.py:1055–1069,1080–1094`, `pace_during_assignment` |
| X11 | 경미 | 두 사람이 이미 동의한 별도 검사의 HTML 보고서도 같은 프로젝트에 미판정 사진이 있으면 검사자가 열 수 없습니다. 그 미판정 검사를 삭제하면 같은 파일이 열립니다. | `access.py:98–105`, `decision_records.py:777–803`, `unrelated_report` |

기준 이전의 집계 제한은 가릴 첫 판정이 실제로 있는 경우에 적용됐습니다. 이 가지에서는 100% 설정에서 첫 판정이 전혀 없어도 검사자의 추이·변화 감지·일별 집계·보고서·기준 맞춤·자동 불합격 안전성 조회가 막힙니다. 판정 전과 후를 똑같이 다루는 것은 필요한 보호입니다. X11처럼 결과가 확정된 별도 검사까지 막는 범위가 문제입니다. 표시 면적과 부품 직접 확인 제한, 도우미의 두 번째 의견 거절은 지적에서 제외했습니다.

## 확인한 동작과 한계

- 첫 사람의 다른 세션은 본인 사진을 두 번째로 맡을 수 없었습니다. 판정 후에는 자신의 답, 검사 요약의 대기 수, 사진의 `secondCheck`로 추첨 사실을 알 수 있습니다. 설명서는 라인에서 판정하기 **전**에는 대상을 알 수 없다고 하며, 판정 뒤 대기 안내를 명시합니다. 일반 검사에서 첫 사람에게 사후 추첨 결과를 숨긴다는 문구는 찾지 못했습니다. `review_claims.py:208–215`, `review_queue.py:268–275`, `docs/manual/inspector.md`를 확인했습니다.
- 합격·불합격의 네 조합을 시험했습니다. 검사 사진의 두 사람 확인 전용 경로에서 둘째 의견 전에는 대기 1건입니다. 동의하면 원 판정과 동의 상태가 보입니다. 다르면 첫 판정이 취소되고 재검으로 돌아가며 담당자가 두 의견을 확인할 수 있습니다. 첫 의견·작성자·시각은 결정 이력에서, 두 번째 의견·작성자·시각은 저장된 확인 결과에서 대조했습니다. 검사자 화면에 두 사람의 이름과 의견을 모두 보여 준다는 뜻은 아닙니다. `review_queue.py:629–652,694–704`, `settlement`에 근거합니다.
- 다른 계정의 전송, 목록용 256픽셀 요청, 조각 하나, HEAD 요청만으로는 두 번째 합격이 기록되지 않았습니다. Range 요청은 전체 200 응답이어서 일부 전송만으로 인정된 사례가 없습니다. 도우미가 사진을 요청한 뒤에도 사람의 합격은 422로 막혔습니다. 같은 저장소로 앱을 다시 만들고 재로그인해도 정상 전송 기록은 유지됐습니다. 전체 프로세스 재기동이나 정전 시험은 하지 않았습니다.
- 전체 표시용 사진을 미리 받아 두면 계정별 최초 전송 시각부터 계산합니다. 화면 노출 시각을 증명하지는 않습니다. `shown.py:3–12,68–76`, `inspection.py:2054–2056`, `photo_tiles.py:180–193`에서 확인했습니다.
- 프로젝트 역할은 한 계정에 하나만 저장합니다. 담당자는 검사 권한도 있습니다. 같은 계정의 담당자→보기 전용→검사자 전환, 배정 중 권한 회수와 재부여를 시험했습니다. 보기 전용일 때 배정과 의견 제출은 거절됐습니다. `access.py:33–44,245–254,518–522`에 근거합니다.
- 기존 지적 중 재검 이름 검색, 사유 배열, 확인한 사진 목록, 대기열 번호, 현장 요약, 놓친 불량 수와 삭제 목록, 0% 집계 문제는 별도로 다시 세지 않았습니다. 기존 재현 시험의 일반 확정 덮어쓰기, 라인 재추첨, 다음 검사 판정 승계도 아래 결과에 별도로 표시했습니다.

## 비교 방법과 범위

팀 서버의 로그인·프로젝트 권한 검사를 거쳤습니다. 모델 추론만 고정 응답으로 바꾸고 가져오기, 합성 사진 3장의 검사, 첫 계정의 전체 사진 요청과 검사 보고서 생성을 마친 뒤 프로젝트 폴더를 바이트 단위로 복제했습니다. 각 실험은 같은 위치로 복구합니다. 프로젝트와 사진 번호, 계정과 세션, 검사, 정책 버전, 사진 파일, 기존 보고서가 같습니다. 대조군은 미판정이고 비교군은 첫 합격, 첫 불합격, 첫 불합격 후 본인 취소입니다. 취소는 불합격으로 대표했습니다. 합격 취소와 메모는 별도 시험으로 확인했습니다.

- 팀 서버가 연결하는 실제 라우트 표에서 `/api/v2/projects/{project_id}`와 그 하위 메서드를 모두 가져왔습니다. 등록 경로 기준 프로젝트 GET 108개, 쓰기 128개 중 빠뜨린 주소는 없습니다. 여기에 프로젝트 목록과 오늘의 GET 2개를 더했습니다. 검사자, 프로젝트 담당자, 관리자, 첫 사람의 별도 세션으로 조회했습니다. 담당자와 관리자가 대조군과 비교군 양쪽에서 다른 사진의 두 사람 확인을 각각 맡은 상태로도 전체 조회를 반복했습니다. 이때 차이가 남은 곳은 두 사람 모두 결정 기록·검색, 검사 목록·상세·사진·행·CSV, 대기열, 검토 속도였습니다.
- 검사자가 적어도 한 조건에서 200을 받은 주소는 58개입니다. 9개에서 차이가 났습니다. 쓰기 128개 중 117개는 403이었고, 5개에서 차이가 났습니다. 조회는 HTTP 상태, 응답 헤더 전체, 본문 바이트를 비교합니다. 사진의 파일명·주소·ETag, CSV·JSONL의 `X-Next-Cursor`·`X-Record-Count`, JSON의 순서와 페이지 커서를 포함합니다. 운영일의 현재 시각, 서버 전체 여유 용량, 매번 생성되는 라벨 ZIP의 생성 시각은 비교에서 제외했습니다. ZIP은 내부 이름·순서와 해제한 내용으로 비교했습니다. 프로젝트별 사용량과 판정 시각은 지우지 않았습니다. 시각을 포함한 출력은 실제 시각 차이도 포함합니다.
- 사진의 변경분, 불량 가능성 순서, 현재 합격·불합격·재검 필터, 대기 페이지와 이전 쪽, 결정 기록의 확인 완료 필터와 최신순, 이름·판정·불량 종류·보류 검색, 대기열의 개인·전체·종류·쪽과 요약을 포함합니다. 모든 필터의 곱집합을 검사하지는 않았습니다. 미리 생성한 검사 보고서의 HTML과 XLSX를 받았습니다. 이 검사 보고서에는 CSV가 없어 404입니다. 검사 결과 CSV와 결정 기록 CSV는 별도입니다.
- 쓰기는 두 번째 사람이 될 수 있는 검사자의 권한 경계를 모두 호출했습니다. 검사 판정·되돌리기, 영역, 배정과 의견, 후보 전송은 본문과 기록 번호를 바꾸고 재시도했습니다. 다른 사진의 첫 쓰기와 재시도에서 사진 번호와 판정 번호가 건너뛰지 않았습니다. 관리자 전용 작업을 관리자 권한으로 모두 실행하지 않았습니다. 관련 없는 쓰기는 빈 본문, 없는 객체에는 대체 번호로 거절 경계만 비교했습니다. 라인 키 전용 두 경로는 사람의 세션에서 401입니다. 외부 수신처를 만들거나 발송하지 않았습니다.
- 도우미는 별도 팀 경로 `POST /api/v2/assistant/runs`와 `GET /api/v2/assistant/runs/{rid}/events`를 사용했습니다. 고정된 도구 호출을 주고 실제 결과, 승인 카드 유무와 후속 이벤트 조회를 확인했습니다. 승인 대기는 `POST /api/v2/assistant/runs/{rid}/cancel`로 취소했습니다. 이 경로들은 표의 수에 넣지 않았습니다. 실행마다 새로 생기는 대화 ID와 도구 별칭은 같다고 가정하지 않았습니다. 별도 프로젝트 이벤트 스트림은 라우트 표에 없었습니다.
- 팀 리스너가 프로젝트 API로 연결하지 않는 구형 API, 계정 관리, 설치 전체 관리, 도우미 설정·과금, 외부 수신, 실장비와 실사진, 선별 검사와 라벨의 별도 합의 절차, 대규모 부하, 모든 종류의 동시 쓰기는 이번 비교에서 제외했습니다. 4xx·501인 경로는 해당 권한 또는 입력에서 거절이 같았다는 뜻입니다. 해당 기능이 성공하는 모든 자료 유형에 대한 검증은 남아 있습니다.

## 주소별 결과

`/`는 프로젝트 자체이며 `/api/v2/`로 시작하는 두 주소 이외에는 앞에 `/api/v2/projects/{project_id}`를 붙입니다. 한 주소에 여러 조회 조건이 있으면 관측한 HTTP 상태를 함께 표시합니다. 숫자만 있으면 네 상태의 응답이 같았습니다. **합·불·취**는 미판정과 비교해 각각 첫 합격, 첫 불합격, 불합격 취소에서 한 조건 이상 응답이 달랐다는 뜻입니다. 합격과 불합격끼리 구별된다는 뜻은 아닙니다. 첫 사람의 다른 세션은 본인 판정이 보이는 대조용입니다.

### 조회 요청

| GET 경로 | 검사자 | 담당자 배정 전 | 관리자 배정 전 | 첫 사람 별도 세션 |
|---|---|---|---|---|
| `/` | 200 | 200 | 200 | 200 |
| `/access` | 403 | 200 | 200 | 403 |
| `/alert-mail` | 403 | 200 | 200 | 403 |
| `/alert-mail/failures` | 200 | 200 | 200 | 200 |
| `/api/v2/home` | 200 | 200 합·불 | 200 합·불 | 200 합·불 |
| `/api/v2/projects` | 200 | 200 | 200 | 200 |
| `/artifact-audit` | 403 | 200 | 200 | 403 |
| `/decision-search` | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 |
| `/decision-summary` | 403 | 200 합·불 | 200 합·불 | 403 |
| `/decision-webhook` | 403 | 200 | 200 | 403 |
| `/decisions` | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 |
| `/defect-book` | 200 | 200 | 200 | 200 |
| `/defect-book/references/{ref}` | 404 | 404 | 404 | 404 |
| `/designations` | 200 | 200 | 200 | 200 |
| `/disk-usage` | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 |
| `/drift` | 403 | 200 합·불 | 200 합·불 | 403 |
| `/drift/watch` | 200 | 200 | 200 | 200 |
| `/enhancement/catalogue` | 200 | 200 | 200 | 200 |
| `/enhancement/recipe` | 200 | 200 | 200 | 200 |
| `/field` | 403 | 200 | 200 | 403 |
| `/field/holdout/{decision_id}/image` | 403 | 404 | 404 | 403 |
| `/inference-keys` | 403 | 200 | 200 | 403 |
| `/inspection-folders` | 200 | 200 | 200 | 200 |
| `/inspection-region` | 200 | 200 | 200 | 200 |
| `/inspections` | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 |
| `/inspections/{jid}` | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 |
| `/inspections/{jid}/archive` | 200 | 200 | 200 | 200 |
| `/inspections/{jid}/photos` | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 |
| `/inspections/{jid}/photos/{pid}/explanation` | 200 | 200 | 200 | 200 |
| `/inspections/{jid}/photos/{pid}/explanation.png` | 422 | 422 | 422 | 422 |
| `/inspections/{jid}/photos/{pid}/image` | 200 | 200 | 200 | 200 |
| `/inspections/{jid}/photos/{pid}/pixels/{bx}/{by}.png` | 200 | 200 | 200 | 200 |
| `/inspections/{jid}/photos/{pid}/view` | 200 | 200 | 200 | 200 |
| `/inspections/{jid}/photos/{pid}/view/base.jpg` | 200 | 200 | 200 | 200 |
| `/inspections/{jid}/photos/{pid}/view/{level}/{col}/{row}.jpg` | 200 | 200 | 200 | 200 |
| `/inspections/{jid}/results.csv` | 200 합·불 | 200 합·불 | 200 합·불 | 200 합·불 |
| `/inspections/{jid}/rows` | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 | 200 합·불·취 |
| `/jobs/{job_id}` | 200 | 200 | 200 | 200 |
| `/label-draft-jobs/{jid}` | 422 | 422 | 422 | 422 |
| `/label-drafts` | 422 | 422 | 422 | 422 |
| `/label-drafts/engines` | 422 | 422 | 422 | 422 |
| `/label-drafts/examples` | 422 | 422 | 422 | 422 |
| `/label-exports/{format}` | 200 | 200 | 200 | 200 |
| `/label-quality` | 403 | 200 | 200 | 403 |
| `/line-decisions/{decision_id}/photo` | 404 | 404 | 404 | 404 |
| `/models` | 200 | 200 | 200 | 200 |
| `/models/{model_id}/acceleration` | 200 | 200 | 200 | 200 |
| `/models/{model_id}/acceleration/checks/{check_id}` | 404 | 404 | 404 | 404 |
| `/models/{model_id}/calibration` | 403 | 200 | 200 | 403 |
| `/models/{model_id}/designation-preview` | 200 | 200 | 200 | 200 |
| `/models/{model_id}/evaluation-charts` | 200 | 200 | 200 | 200 |
| `/models/{model_id}/evaluations` | 200 | 200 | 200 | 200 |
| `/models/{model_id}/evaluations/{evaluation_id}/missed` | 404 | 404 | 404 | 404 |
| `/models/{model_id}/evidence/photos/{photo_id}/{rendition}` | 404 | 404 | 404 | 404 |
| `/models/{model_id}/explanations/photos/{photo_id}` | 200 | 200 | 200 | 200 |
| `/models/{model_id}/explanations/photos/{photo_id}/map.png` | 422 | 422 | 422 | 422 |
| `/models/{model_id}/explanations/uploads/{key}` | 404 | 404 | 404 | 404 |
| `/models/{model_id}/heatmaps/{key}` | 404 | 404 | 404 | 404 |
| `/models/{model_id}/heatmaps/{photo_id}/flagged.png` | 404 | 404 | 404 | 404 |
| `/models/{model_id}/label-queue` | 422 | 422 | 422 | 422 |
| `/models/{model_id}/overlays/{key}` | 501 | 501 | 501 | 501 |
| `/models/{model_id}/package` | 409 | 409 | 409 | 409 |
| `/models/{model_id}/photos/{photo_id}/transcript` | 422 | 422 | 422 | 422 |
| `/models/{model_id}/prelabel-calibration` | 422 | 422 | 422 | 422 |
| `/models/{model_id}/results` | 409 | 409 | 409 | 409 |
| `/models/{model_id}/routing-forecast` | 409 | 409 | 409 | 409 |
| `/models/{model_id}/timing` | 200 | 200 | 200 | 200 |
| `/ocr/region-draft` | 404 | 404 | 404 | 404 |
| `/operation-day` | 200 | 200 | 200 | 200 |
| `/operation-trends` | 403 | 200 합·불 | 200 합·불 | 403 |
| `/operations-status` | 200 | 200 | 200 | 200 |
| `/photo-facets` | 200 | 200 | 200 | 200 |
| `/photo-organize/people` | 200 | 200 | 200 | 200 |
| `/photos` | 200 | 200 | 200 | 200 |
| `/photos/counts` | 200 | 200 | 200 | 200 |
| `/photos/excluded` | 200 | 200 | 200 | 200 |
| `/photos/excluded/{photo_id}/thumbnail` | 404 | 404 | 404 | 404 |
| `/photos/{photo_id}/full.jpg` | 200 | 200 | 200 | 200 |
| `/photos/{photo_id}/label-drafts` | 422 | 422 | 422 | 422 |
| `/photos/{photo_id}/mask` | 501 | 501 | 501 | 501 |
| `/photos/{photo_id}/mask/labelme` | 501 | 501 | 501 | 501 |
| `/photos/{photo_id}/ocr-proposals` | 422 | 422 | 422 | 422 |
| `/photos/{photo_id}/original` | 200 | 200 | 200 | 200 |
| `/photos/{photo_id}/pixels/{bx}/{by}.png` | 200 | 200 | 200 | 200 |
| `/photos/{photo_id}/prelabel` | 422 | 422 | 422 | 422 |
| `/photos/{photo_id}/preview` | 200 | 200 | 200 | 200 |
| `/photos/{photo_id}/region-preview.jpg` | 200 | 200 | 200 | 200 |
| `/photos/{photo_id}/rotated-boxes` | 200 | 200 | 200 | 200 |
| `/photos/{photo_id}/smart-proposal` | 422 | 422 | 422 | 422 |
| `/photos/{photo_id}/thumbnail` | 200 | 200 | 200 | 200 |
| `/reject-safety` | 403 | 200 | 200 | 403 |
| `/report-jobs/{job_id}` | 200 | 200 | 200 | 200 |
| `/report-jobs/{job_id}/{format}` | 403 | 200/404 | 200/404 | 403 |
| `/retention` | 403 | 200 | 200 | 403 |
| `/review` | 200/403 합·불 | 200 합·불 | 200 합·불 | 200/403 합·불 |
| `/review-pace` | 403 | 200 합·불·취 | 200 합·불·취 | 403 |
| `/review/disagreements` | 403 | 200 | 200 | 403 |
| `/review/field-settings` | 200 | 200 | 200 | 200 |
| `/review/label-check` | 422 | 422 | 422 | 422 |
| `/review/settings` | 403 | 200 | 200 | 403 |
| `/smart-embedding-jobs/{jid}` | 422 | 422 | 422 | 422 |
| `/snapshots` | 200 | 200 | 200 | 200 |
| `/snapshots/{snapshot_id}` | 404 | 404 | 404 | 404 |
| `/snapshots/{snapshot_id}/export` | 404 | 404 | 404 | 404 |
| `/start-check` | 200 | 200 | 200 | 200 |
| `/synthetic/{sample_id}/{asset}` | 404 | 404 | 404 | 404 |
| `/training/catalogue` | 200 | 200 | 200 | 200 |
| `/training/estimate` | 200 | 200 | 200 | 200 |
| `/trainings` | 200 | 200 | 200 | 200 |
| `/trainings/{run_id}/curves` | 200 | 200 | 200 | 200 |

### 쓰기 요청

검사자 세션에서 네 상태를 비교했습니다. 상태가 같으면 한 번만 적었습니다. 차이가 나면 미판정, 첫 합격, 첫 불합격, 불합격 취소 순서입니다.

| 메서드와 경로 | HTTP 상태 | 결과 |
|---|---|---|
| `DELETE /` | 403 | 동일 |
| `DELETE /defect-book/classes/{cls}` | 403 | 동일 |
| `DELETE /defect-book/references/{ref}` | 403 | 동일 |
| `DELETE /inference-keys/{kid}` | 403 | 동일 |
| `DELETE /inspections/{jid}` | 403 | 동일 |
| `DELETE /inspections/{jid}/photos/{pid}/decision` | 409/200/200/409 | 차이 |
| `DELETE /labels` | 403 | 동일 |
| `DELETE /labels/{label}` | 403 | 동일 |
| `DELETE /models/{model_id}` | 403 | 동일 |
| `DELETE /ocr/region-draft` | 403 | 동일 |
| `DELETE /photos/{photo_id}` | 403 | 동일 |
| `DELETE /snapshots/{snapshot_id}` | 403 | 동일 |
| `PATCH /` | 403 | 동일 |
| `PATCH /labels` | 403 | 동일 |
| `PATCH /labels/{label}` | 403 | 동일 |
| `PATCH /models/{model_id}` | 403 | 동일 |
| `PATCH /photos/{photo_id}` | 403 | 동일 |
| `POST /alert-mail/failures/{delivery_id}/retry` | 403 | 동일 |
| `POST /alert-mail/test` | 403 | 동일 |
| `POST /api/v2/projects` | 403 | 동일 |
| `POST /decision-webhook/test` | 403 | 동일 |
| `POST /defect-book/classes/{cls}/references` | 403 | 동일 |
| `POST /drift/watch/reference` | 403 | 동일 |
| `POST /drift/watch/release` | 403 | 동일 |
| `POST /enhancement/preview` | 403 | 동일 |
| `POST /enhancement/training` | 403 | 동일 |
| `POST /field/candidates` | 409/403/403/409 | 차이 |
| `POST /field/compare/{model_id}` | 403 | 동일 |
| `POST /field/holdout` | 403 | 동일 |
| `POST /imports` | 403 | 동일 |
| `POST /imports/reserve` | 403 | 동일 |
| `POST /inference-keys` | 403 | 동일 |
| `POST /inference-keys/{kid}/resume` | 403 | 동일 |
| `POST /inspections/{jid}/archive` | 403 | 동일 |
| `POST /inspections/{jid}/cancel` | 403 | 동일 |
| `POST /inspections/{jid}/copy` | 403 | 동일 |
| `POST /inspections/{jid}/photos/{pid}/decision` | 422/409/409/409 | 차이 |
| `POST /inspections/{jid}/reports` | 403 | 동일 |
| `POST /inspections/{jid}/watch/{action}` | 403 | 동일 |
| `POST /jobs/{job_id}/cancel` | 403 | 동일 |
| `POST /label-draft-jobs/{jid}/cancel` | 403 | 동일 |
| `POST /label-drafts/convert` | 403 | 동일 |
| `POST /label-drafts/decide` | 403 | 동일 |
| `POST /label-drafts/examples` | 403 | 동일 |
| `POST /label-drafts/similar` | 403 | 동일 |
| `POST /label-imports` | 403 | 동일 |
| `POST /label-imports/apply` | 403 | 동일 |
| `POST /label-imports/folder` | 403 | 동일 |
| `POST /labels` | 403 | 동일 |
| `POST /line-commissioning` | 401 | 동일 |
| `POST /models/compare` | 403 | 동일 |
| `POST /models/{model_id}/acceleration/checks` | 403 | 동일 |
| `POST /models/{model_id}/acceleration/checks/{check_id}/cancel` | 403 | 동일 |
| `POST /models/{model_id}/aligned-crop` | 403 | 동일 |
| `POST /models/{model_id}/calibration` | 403 | 동일 |
| `POST /models/{model_id}/calibration/rollback` | 403 | 동일 |
| `POST /models/{model_id}/enhancement/audit` | 403 | 동일 |
| `POST /models/{model_id}/evaluations` | 403 | 동일 |
| `POST /models/{model_id}/infer` | 401 | 동일 |
| `POST /models/{model_id}/inspections/folder` | 403 | 동일 |
| `POST /models/{model_id}/inspections/upload` | 403 | 동일 |
| `POST /models/{model_id}/inspections/watch` | 403 | 동일 |
| `POST /models/{model_id}/ocr/fine-tune` | 403 | 동일 |
| `POST /models/{model_id}/ocr/transcripts/import` | 403 | 동일 |
| `POST /models/{model_id}/photos/{photo_id}/transcript/accept` | 403 | 동일 |
| `POST /models/{model_id}/predict` | 403 | 동일 |
| `POST /models/{model_id}/reports` | 403 | 동일 |
| `POST /models/{model_id}/timing` | 403 | 동일 |
| `POST /ocr/readers` | 403 | 동일 |
| `POST /operations-status/alerts/{delivery_id}/retry` | 403 | 동일 |
| `POST /operations-status/pass-copies/acknowledge` | 403 | 동일 |
| `POST /operations-status/upgrade-notices/acknowledge` | 403 | 동일 |
| `POST /photo-organize/apply` | 403 | 동일 |
| `POST /photo-organize/assign` | 403 | 동일 |
| `POST /photo-organize/csv` | 403 | 동일 |
| `POST /photo-organize/summary` | 200 | 동일 |
| `POST /photo-search` | 200 | 동일 |
| `POST /photos/delete` | 403 | 동일 |
| `POST /photos/exclude` | 403 | 동일 |
| `POST /photos/excluded/delete` | 403 | 동일 |
| `POST /photos/move` | 403 | 동일 |
| `POST /photos/reindex` | 403 | 동일 |
| `POST /photos/reindex-preview` | 403 | 동일 |
| `POST /photos/restore` | 403 | 동일 |
| `POST /photos/verify` | 403 | 동일 |
| `POST /photos/{photo_id}/prelabel/{job_id}/review` | 403 | 동일 |
| `POST /photos/{photo_id}/smart-proposal` | 403 | 동일 |
| `POST /photos/{photo_id}/smart-proposal/{proposal_id}` | 403 | 동일 |
| `POST /prelabel-jobs` | 403 | 동일 |
| `POST /queue/reservations/{job_id}/confirm-release` | 403 | 동일 |
| `POST /review/actions` | 200/404/404/200 | 차이 |
| `POST /review/flag` | 403 | 동일 |
| `POST /review/label-check` | 422 | 동일 |
| `POST /smart-embedding-jobs` | 403 | 동일 |
| `POST /smart-embedding-jobs/{jid}/cancel` | 403 | 동일 |
| `POST /smart-propagation` | 403 | 동일 |
| `POST /snapshots` | 403 | 동일 |
| `POST /synthetic` | 403 | 동일 |
| `POST /training` | 403 | 동일 |
| `POST /training/estimate` | 403 | 동일 |
| `POST /training/preflight` | 403 | 동일 |
| `POST /training/search` | 403 | 동일 |
| `PUT /access` | 403 | 동일 |
| `PUT /access/assignment` | 403 | 동일 |
| `PUT /access/owner` | 403 | 동일 |
| `PUT /alert-mail` | 403 | 동일 |
| `PUT /decision-webhook` | 403 | 동일 |
| `PUT /defect-book/classes/{cls}` | 403 | 동일 |
| `PUT /drift/thresholds` | 403 | 동일 |
| `PUT /drift/watch/settings` | 403 | 동일 |
| `PUT /enhancement/recipe` | 403 | 동일 |
| `PUT /inference-keys/{kid}` | 403 | 동일 |
| `PUT /inspection-region` | 403 | 동일 |
| `PUT /inspections/{jid}/photos/{pid}/regions/{index}/decision` | 404/409/409/404 | 차이 |
| `PUT /label-quality/settings` | 403 | 동일 |
| `PUT /line-decisions/{decision_id}/confirmation` | 404 | 동일 |
| `PUT /models/{model_id}/acceleration` | 403 | 동일 |
| `PUT /models/{model_id}/active` | 403 | 동일 |
| `PUT /models/{model_id}/auto-ok` | 403 | 동일 |
| `PUT /models/{model_id}/photos/{photo_id}/transcript` | 403 | 동일 |
| `PUT /ocr/region-draft` | 403 | 동일 |
| `PUT /operations-status/pass-criterion` | 403 | 동일 |
| `PUT /pass-criterion` | 403 | 동일 |
| `PUT /photos/{photo_id}/annotation` | 403 | 동일 |
| `PUT /photos/{photo_id}/mask` | 403 | 동일 |
| `PUT /retention` | 403 | 동일 |
| `PUT /review/field-settings` | 403 | 동일 |
| `PUT /review/settings` | 403 | 동일 |

### 별도 도우미 요청

| 경로 | 비교 결과 |
|---|---|
| `POST /api/v2/assistant/runs` | 네 경우 모두 실행을 시작했습니다. |
| `GET /api/v2/assistant/runs/{rid}/events` | 미판정·취소는 승인 카드, 첫 합격·불합격은 오류로 끝났습니다. 후속 조회도 확인했습니다. |
| `POST /api/v2/assistant/runs/{rid}/cancel` | 승인 카드가 있는 두 실행에서만 정리 목적으로 호출했습니다. |

## 병합 전 확인할 사항

첫 판정이 있는 사진만 별도 목록에 올리고 첫 검사자와 대기 수를 표시하면, 판정값을 숨겨도 판정이 있었다는 사실은 남습니다. 두 번째 사람에게 어떤 목록을 보여 줄지, 과거에 판정을 읽은 계정을 배정에서 어떻게 제외할지 정해야 합니다. 전송 기록과 비율 변경 문제는 이 화면 결정과 독립적으로 재현됩니다. 수정 뒤에는 예상 실패가 통과로 바뀌는지 확인하고 해당 표시를 제거한 다음 다시 실행하십시오.

## 실행 기록

개발 서버에서 시험 커밋 `c5b75592ae1fbebd77e42b1ae8c7ee840fa0fe11`로 실행했습니다. 이후 변경은 보고서뿐입니다. 백엔드의 예상 실패는 마지막 안전 조건만 지정 예외로 검사하는 엄격한 예상 실패입니다. 같은 원인을 여러 경로와 권한에서 재현했으므로 건수는 결함 수와 다릅니다.

| 개발 서버 최종 실행 | 통과 | 예상 실패 | 건너뜀 | 예상 밖 실패 |
|---|---:|---:|---:|---:|
| `backend/tests/test_crosscheck_guard_2026_12_22.py` | 14 | 48 | 0 | 0 |
| `backend/tests/test_review_claude_guard_2026_12_22.py` | 33 | 8 | 0 | 0 |
| `backend/tests/test_crosscheck_review_guard_2026_12_20.py` | 21 | 2 | 0 | 0 |
| `web/e2e-team/crosscheck-guard.spec.ts` | 0 | 1 | 0 | 0 |
| `web/e2e-team/review-claude-guard.spec.ts` 재실행 | 0 | 1 | 0 | 0 |
| 웹 단위 시험 전체 200개 파일 | 2,018 | 0 | 0 | 0 |

기존 백엔드 예상 실패는 다음 검사로의 판정 승계·이전 판정 표시·미확정 합격 승계 6건, 놓친 불량 수 2건, 일반 확정으로 불합격 덮어쓰기와 라인 재추첨 각 1건입니다. Playwright는 마지막 단언의 예상 실패를 통과로 집계하므로 표에서는 이를 나눴습니다.

- `배정을 맡은 계정의 열려 있는 검사 목록에도 첫 판정이 남지 않는다`에서 배정 후 표에 불합격과 첫 검사자가 모두 남았습니다.
- `가려진 불합격을 검사자가 화면에서 합격으로 덮어쓰지 못한다`는 첫 실행에서 학습을 세 번 했어도 불합격 사진이 없어 100행의 준비 단언에서 실패했습니다. 스크립트를 바꾸지 않고 같은 개발 서버의 독립된 시험 설치에서 다시 실행해 마지막 단언에서 기존 문제를 재현했습니다. 첫 실행은 두 시험 중 예상 실패 1건, 준비 실패 1건입니다.

### 중간 실행과 정리

- 로컬에서는 지정 래퍼로 새 백엔드 파일의 모의 추론과 요청 비교만 실행했습니다. 경로 열거 1건 통과, 초기 조회 1건 통과, 쓰기와 확인 절차 11건 통과·4건 예상 실패, 도우미와 시계 등 6건 예상 실패였습니다. 초기 전체 파일은 로컬과 개발 서버 모두 14건 통과, 47건 예상 실패, 1건 실패였습니다. 실패한 시험은 `backend/tests/test_crosscheck_guard_2026_12_22.py::test_unrelated_report`입니다. 먼저 끝난 도우미 시험이 공유 앱의 검사 작업자를 종료해 다음 검사가 접수 상태로 멈췄습니다. 도우미 시험의 앱 수명만 분리했습니다. 로컬 부분 재실행은 4건 예상 실패였고 전체 파일은 위 표처럼 서버에서 다시 확인했습니다.
- 개발 서버의 최초 경로 열거 요청에서는 기본 Python 명령을 찾지 못해 시험이 시작되지 않았습니다. 이후 서버가 지정한 프로젝트 Python을 사용했습니다. 서버의 웹 의존성 설치는 오프라인에서 마쳤습니다. 로컬 정적 검사와 공백 검사도 확인했습니다. 전체 백엔드 회귀 시험은 실행하지 않았습니다. 통합 시점의 전체 시험이 남아 있습니다.
- 웹 단위 시험 첫 실행은 2,016건 통과, 2건 시간 초과였습니다. 두 시험은 `src/manualPhrases.test.ts > 설명서에 인용한 화면 문구 > 모두 제품 문구(messages*.ts)에 있다`, `src/screens/help/manual.test.ts > 화면 안의 사용 설명서 > 설명서 안의 쪽 링크와 절 링크, 그림이 모두 열린다`입니다. 코드와 단언은 유지하고 기본 5초 제한을 실행 옵션으로 60초로 늘렸습니다. 한국 시각 12월 23일 전체 재실행에서 모두 통과했고 형식 오류가 없었습니다.
- 실행한 로컬·개발 서버 시험 래퍼, pytest, npm, Vitest와 형식 검사, Vite, 팀 시험 서버, 시험용 로그인 제공자, CPU 학습과 추론, Playwright와 Chromium은 모두 종료됐습니다. 서버 작업 폴더와 임시 폴더를 가리키는 잔여 프로세스는 점검 명령을 제외하고 0개, 팀 시험 포트의 수신 소켓은 0개였습니다. 별도 종료할 프로세스가 없었습니다. `mvr --drop`으로 이 검토용 서버 체크아웃과 임시 폴더를 삭제했습니다.

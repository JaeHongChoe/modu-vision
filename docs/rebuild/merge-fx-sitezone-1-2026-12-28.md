# 설치와 화면의 현장 시간대 통합 · 2026-12-28

기준 `1613b2cff`에 설치 `1468960c5`를 `31a668f83`에서 병합하고 곧바로 시각 표시 `7fdfee92e`를 `81850c810`에서 병합했다. 서버가 UTC여도 서울을 지정한 현장의 화면은 서울 날짜로 나뉜다. 화면에서 내려받는 자료의 파일 이름도 현장 날짜로 정한다. 기록을 저장하는 형식이나 판단을 바꾸지 않았다.

## 병합에서 정한 사항

- 설치는 서비스 등록 전의 안내와 주소 명령을 각각 닫고 완료 문장을 마지막에 뒀다. 서비스에는 26시간 안내, CUDA 계열 장치 검사와 시간대 안내를 남겼다. 서버 응답과 자동 시작 여부를 확인한 뒤 예약 백업을 묻고, 주소를 보여 준 뒤 자동 시작 확인 결과로 종료한다.
- 배포 문서는 예약 시각 설명과 백업의 성공 기록·손상·보존 조건을 함께 유지했다. 관리자 설명서는 타이머 안내 다음에 판정, 사진, 이름표, 되돌리기와 이동 복구 기록의 포함 범위를 남겼다.
- 로그인 응답의 시간대를 읽는 한 줄과 현재 로그인 요청·만료 구분을 같이 뒀다. 응답 본문보다 먼저 머리글에서 시간대를 읽는다. 단독 서버는 `/api/v2/server/clock`을 읽는다. 설정 오류의 자세한 내용은 관리자와 계정 없는 설치에서만 읽는다.
- 백업 카드는 복원 결과·보관 개수·손상 경고·예약 명령을 유지하고 시각 기준을 밝혔다. 관리 요약도 같은 이름으로 한 번 표시한다.
- 전송 실패 화면은 오류, 읽은 상태, 재전송과 설정 링크를 유지하고 실패 시각 옆에 현장 시간대를 적는다. 웹훅과 메일 표의 열 제목에도 같은 이름을 쓴다.
- 편집은 확인 권한과 변경 내역을 유지하고 저장 시각만 바꿨다. 검출·영역 분할·문자 읽기에서 같은 함수를 쓴다. 자료 정리의 날짜 범위와 결정 기록 파일 이름도 현장 날짜를 쓴다.
- 복원과 복귀의 시각은 현장 시간대에서 초와 UTC 시차까지 보여 준다. 복귀 도구에 표준 라이브러리만 쓰는 `site_time.py`를 함께 보관한다. 검사 사본 정리의 기준 시각과 설치 잠금 안내, 갱신 전 인증서 이름도 현장 시각으로 표시한다. 첫 설치에서 파이썬을 쓸 수 없으면 잠금에는 시각 확인 불가라고 쓰고, 갱신 전 인증서에는 별도 이름을 준다.
- 프로그램용 UTC 예외는 `backup_rotation.success_order`와 `backup_schedule._upgrades`의 백업 이름 비교, `upgrade_comparison.finish`의 대조 번호, `upgrade_return._new_aside`의 보관 폴더와 `_write_again`의 복귀 기록 파일이다. `upgrades_to_remove`에서 시각을 비교하는 부분은 공동 작업본의 `_upgrades`로 옮겨졌다.
- 기존 5차 작업의 모델 이름 예외 두 곳은 현재의 `line_inference._infer`와 `packages.model_package`를 가리키도록 했다. 두 제품 파일은 변경하지 않았다. 예외 수 제한은 늘리지 않았다.
- 두 사람 확인의 지정 파일과 시험, `field_evidence.py`, `field_tally.py`, `operation_trends.py`, `field_learning.py`에 변경이 없다. R81 두 건과 R88은 조정자가 라인 판정 담당에게 넘기기로 했다.
- `8beb9c947`에서 설치 시험과 워크플로, 오프라인 전달 문서에 서울을 지정했다. Windows 클라이언트용 설치에는 이미 지정돼 있었다.
- `b71056f66`에서 서버 시간대라는 말과 설명서 일곱 문장을 수정했다. 날짜 조회 기능이 없는 이전 서버에 대한 문장은 유지했다. 이번 설명서 수정 범위에 따라 Windows 클라이언트 설명서에는 문장을 추가하지 않았다.
- `1469cd35f`에서 복원 시험은 서울 시차를 직접 대조하고 브라우저 시험은 서버에 지정한 시간대로 기대값을 정했다. `b78a39b2f`에서 예약 백업 시험의 서비스 대역이 설치기의 실제 접속을 한 번 받도록 했다. `11359a4ce`에서 설치 잠금, 갱신 전 인증서, 복원과 사본 정리의 시각을 추가로 대조했다.

## 병합 직후 대조

두 번 모두 기능 브랜치에서 사라진 줄과 중복 이름은 0건이다. 사라진 문구는 각각 0개와 1개이고 남은 참조는 0곳이다. 현장 시각으로 기한을 표시하면서 이 컴퓨터라는 말을 뺐다. 예상 실패 표시는 추가하지 않았다. 첫 병합에서 건너뜀 6곳이 늘었다. 사용자 서비스 관리자를 확인하는 두 곳, 리눅스 전용, 이름이 없는 시계, Compose가 없는 환경, 호스팅에서만 만드는 이미지다. 두 번째 병합에서는 변동이 없다.

## 병합 뒤 수정

- `7235730e8` R110a. 업그레이드할 때 알 수 없는 이름은 서비스 환경 파일에서 고치도록 안내한다. 시간대 자료가 없는 경우와 구분한다.
- `bbe1a31ff` R110b. 이름 양끝의 공백만 떼고 가운데 공백은 보존해 잘못된 이름으로 처리한다.
- `f574fc6aa` R109a. 시험용 터미널에 출력이 계속 와도 정해 둔 시간 안에 대기를 끝낸다.
- `6ef378b48` R109b. 터미널로 답을 보내지 못해도 자식 프로세스를 거둔다.
- `4d9d051ac` 운영 현황의 ‘00:00부터’ 옆에 남은 시간대 이름도 현장으로 바꿨다.
- `2fabfa0ba` 날짜 유효성 검사에서 윤일을 파싱한 결과가 UTC 자정과 일치하는지 확인한다.

## 검증

### 두 원본과 대조한 결과

- mvr에서 시각 예외 검사 69건 통과, 2건 실패. 메모리 정리 플러그인을 끄고 다시 돌려도 같은 결과였다. 공동 작업본에 시험이 없고 시각 브랜치 원본은 71건 통과했다. 위 예외를 반영해 해결했다.
- mvr에서 설치·표시·시각·예외 검사 네 파일을 함께 돌렸다. 개발 서버에서 병렬 실행 옵션을 지원하지 않아 첫 명령은 시험 시작 전에 끝났고, 옵션을 빼고 실행했다. 134건 통과, 1건 건너뜀, 6건 실패. 공동 작업본에는 아래 예약 백업 시험이 없고 설치 브랜치 원본에서는 6건 통과했다. 대역을 고친 뒤 플러그인을 끄고 추가 시험 두 건을 포함해 8건 모두 통과했다. R109·R110 관련 시험은 6건 통과, 45건 선택 제외였다.

```
backend/tests/test_site_time_guard.py::test_every_time_a_person_reads_goes_through_the_shared_functions
backend/tests/test_site_time_guard.py::test_the_places_no_syntax_shows_are_still_there
backend/tests/test_site_zone_installation_2026_12_24.py::test_the_installer_says_of_the_backup_only_what_the_service_manager_answers[no next run]
backend/tests/test_site_zone_installation_2026_12_24.py::test_the_installer_says_of_the_backup_only_what_the_service_manager_answers[no answer]
backend/tests/test_site_zone_installation_2026_12_24.py::test_the_installer_says_of_the_backup_only_what_the_service_manager_answers[stopped]
backend/tests/test_site_zone_installation_2026_12_24.py::test_the_installer_says_of_the_backup_only_what_the_service_manager_answers[without a zone]
backend/tests/test_site_zone_installation_2026_12_24.py::test_the_installer_says_of_the_backup_only_what_the_service_manager_answers[not there]
backend/tests/test_site_zone_installation_2026_12_24.py::test_the_installer_says_of_the_backup_only_what_the_service_manager_answers[as installed]
```

- mvr 첫 웹 전체 단위 시험은 3,026건 통과, 1건 실패였다. `src/domain/format.test.ts > 관리 화면의 날짜 형식 > yyyy-mm-dd만 읽고 없는 날짜는 거절한다`에서 UTC 자정을 뉴욕 날짜로 읽었다. 두 원본은 각각 이 파일 6건 모두 통과했다. 공동 작업본은 기기 자정으로 날짜를 만들었고 시각 브랜치에는 윤일 단언이 없었다. 형식 검사·린트·빌드는 통과했다.

### 두 화면 크기에서 본 결과

개발 서버의 Playwright로 1366×768과 1920×1080을 각각 열었다. 실제 HTTP 서버에는 시험 자료를 넣고 백업 이력은 시험 응답으로 채웠다. 화면 사진은 저장소 밖에 두었다.

- 서버 시계는 UTC, 현장은 서울, 브라우저는 뉴욕이다. 12월 23일 21시 08분 UTC에 생긴 기록이 오늘의 기한, 운영 모델, 폴더 검사, 검사 상세와 보고서에서 모두 12월 24일 06시 08분으로 보였다. 프로젝트 생성일은 다음 작업에 속하므로 이 병합에서 바꾸지 않았다.
- 관리 요약은 좁은 창에서 두 열, 넓은 창에서 세 열이었다. 백업 성공·다음 예약·마지막 복원이 모두 06:08:00이었다. 백업 카드의 현장 시간대와 서울 이름은 좁은 창에서 줄이 바뀌어도 읽을 수 있었다. 해시 미확인과 백업 기준 시각 확인 불가가 구분됐다.
- 현장 시간대가 비었을 때는 한 줄, 알 수 없는 이름을 넣었을 때는 두 줄로 상단에 원인과 설정 방법이 보였다. 두 경우 모두 대체 시계가 UTC로 표시됐고 백업 시각은 21:08:00이었다.
- 폴더 검사에서 좁은 창은 검사 가능 여부 확인 중 상태와 운영 모델 시각을 보여 줬고, 넓은 창은 확인 대기 2장까지 한 화면에 나왔다. 검사 보고서에는 조회 기간, 서울 시간대, 재검률 100.0%와 2장, 자동 합격 없음이 함께 나왔다. 좁은 창에서 서명란을 읽으려면 아래로 내려야 했다.
- 모의 서버에서도 뉴욕 브라우저로 봤다. 오늘의 이름표 확인 건수와 이어하기 버튼이 분리돼 있었다. 운영 현황의 ‘오늘 검사’ 오른쪽에 ‘00:00부터 · 현장 시간대 Asia/Seoul’이 한 줄로 보였다. 모의 검사는 230장 중 합격 157장·불합격 32장·재검 41장이며 사람이 확정한 11장은 중복해서 더하지 않는다는 설명이 있었다.
- 결정 기록의 날짜와 시각은 좁은 창에서 두 줄, 넓은 창에서 한 줄이다. 변화 감지 7일과 운영 추이 30일에는 서울 자정, 라인 응답 시간 24시간에는 서울 시각의 시작과 끝이 표시됐다. 단독 설치의 백업 칸에는 기록 대신 직접 백업하는 방법이 나왔다.
- 메일 전송 실패 카드에는 서울 시각 14:20:00, 10회 시도와 다시 보내기 단추가 보였다. 메일과 웹훅의 빈 설정 화면, 사진과 이름표의 촬영일 두 칸, 검출 편집기의 촬영 시각과 초안, 문자 읽기의 참조 사진과 영역이 없는 상태도 두 크기에서 확인했다.

### 추가로 확인한 경계

- `e139c7d83`에서 되돌리기용 사본이 없어 업그레이드 전 백업 중 하나를 고르는 안내도 현장 시각으로 바꿨다. 서비스 환경을 목록을 만들기 전에 읽고, 파일 이름을 읽지 못하면 시각 확인 불가라고 쓴다. 내부 목록 명령에 `--display`를 붙이면 사람이 읽는 시각을 표시한다. 기존 프로그램용 목록과 명령의 UTC 파일 이름은 유지한다.
- mvr 모의 화면 첫 실행은 통과 365건, 실패 1건, 건너뜀 0건이다. `e2e/trends.spec.ts > 검색 결과의 다음 파일은 이어지는 행만 별도 이름으로 받고 실제 건수를 표시한다`는 두 원본에서 각각 1건 통과했다. 공동 작업본은 기기 시각을 파일 이름에 넣었고, 시각 브랜치는 고정 파일 이름을 기대했다. `0e7019a41`에서 이 시험의 18시를 서울 시차까지 지정했다. 파일 이름과 첫 200건·다음 52건의 조건은 유지했다.
- 검출 편집기와 문자 읽기에는 같은 저장 시각 22:56이 보였고, 마스크 편집기는 저장 전 1획을 표시했다. 웹훅 성공과 메일 실패 표 모두 시각 열에 서울 시간대가 붙고, 메일 실패 시각은 운영 현황과 같았다. 모의 화면은 통신 대역을 사용했다.

### 실행한 시험과 결과

아래 숫자는 해당 실행의 결과다. 재실행과 원본 대조의 건수를 더하지 않았다. 통과 건수만 있는 줄은 실패와 건너뜀이 모두 0건이다.

- mvr에서 두 API 자료와 도우미 범위표를 다시 생성해 가져왔다. `0e7019a41`에서 생성기 세 개의 `--check`가 모두 통과했다.
- mvr에서 `0e7019a41`의 시각 예외 검사 전체와 업그레이드 전 백업 선택 안내 시험 72건이 통과했다.
- mvr의 `site-time.spec.ts` HTTP 화면 확인 6건 통과. 모의 화면을 찍는 임시 시험은 처음에는 임시 코드 형식 오류로 시작하지 못했고, 고친 뒤 1건 통과했다.
- mvr에서 모의 운영 추이 18건, 학습 상태 8건, 전송 이력과 편집 화면을 찍는 임시 시험 1건을 함께 실행해 모두 27건 통과했다.
- mvr에서 `0e7019a41`의 웹 형식 검사와 린트, 빌드가 통과했다. 단위 시험은 333개 파일 3,027건 통과다. 빌드에서 기존 큰 번들 경고가 나왔다.
- mvg team 52306019428은 `1469cd35f`에서 104건 통과, 1건 건너뜀, 0건 실패다. 세 작업 모두 성공했다. 이후의 ‘00:00부터’ 변경은 모의 화면에서도 다시 확인했다.
- mvr HTTP 23개 파일에서 153건 통과, 1건 건너뜀(게시자의 원본 파일 필요), 1건 실패. `e2e-http/site-time.spec.ts > 서버 시계 UTC, 현장 서울, 브라우저 뉴욕 > 관리 화면의 시각이 현장의 시각이고 시간대의 이름을 한 번 밝힌다`에 직전 시험의 프로젝트 조회가 끝나지 않은 오류가 붙었다. 공동 작업본에는 이 파일이 없고 시각 브랜치 원본에서는 6건 통과했다. `0b7b0a4ef`에서 시험이 끝날 때 가로챈 요청의 응답을 모두 기다리게 했다.
- mvr에서 고친 HTTP 시각 파일 전체를 두 번 연속 실행해 12건 모두 통과했다.
- mvr에서 실제 팀 서버에 로그인한 뉴욕 브라우저로 두 크기의 오늘·관리 요약·저장 공간을 다시 본 시험 1건 통과. 첫 화면에는 관리자 안내와 검사 유형 세 가지가 함께 보였다. 팀 서버가 만든 백업 1개의 마지막 성공은 요약과 카드 양쪽 모두 서울 시각 23:20:29였다. 예약 미설치와 같은 디스크 보관 경고가 분리됐고 긴 명령은 칸 안에서 가로로 넘겨 읽는다.
- mvr에서 모의 마스크 저장 직후를 찍는 시험 1건 통과. 두 크기 모두 저장 시각 23:21과 사진 확인 전 상태가 구분됐다.
- mvr에서 `0b7b0a4ef`의 공개 실행 제외 파일 21개를 모두 돌렸다. 217건 통과, 기존 예상 실패 16건, 0건 건너뜀, 0건 실패다.
- mvr에서 `0b7b0a4ef`의 도우미 브라우저 시험 전체 47건 통과. 마지막 HTTP 시험 수정 뒤 웹 형식 검사와 린트도 다시 통과했다.
- mvr에서 `0b7b0a4ef`의 `test_site_zone_installation_2026_12_24.py`, `test_site_time_guard.py`, `test_site_time_2026_12_24.py`, `test_display_zone_2026_12_19.py` 전체를 다시 실행했다. 149건 통과, 1건 건너뜀, 0건 실패다. 건너뛴 시험은 호스팅에서만 이미지를 만든다.
- mvg pytest 52310534947은 `0e7019a41`로 한 번 보냈다. `test_one_verdict_at_every_exit.py` 전체와 공통 시험 세 파일을 포함한다. 마지막 확인 때 여섯 작업 모두 실행 중이어서 통과·건너뜀·실패 수가 아직 없다. 이후 바뀐 코드는 HTTP 브라우저 시험의 요청 정리 네 줄뿐이다.
- 개발 서버에서 이 작업의 폴더와 임시 폴더를 쓰는 프로세스를 확인했다. 확인용 셸과 파이썬만 남아 있었고 확인한 시험 포트에서 대기 중인 서버는 없었다. 확인 명령이 끝나고 `mvr --drop`으로 사본과 임시 폴더를 지웠다. 호스팅 작업은 계속 실행되도록 두고 이 컴퓨터의 실행 결과 대기 프로세스만 종료했다.

## 남은 일

- R93은 통합 검증 때 완전한 오프라인 이미지를 한 번 만들고 `MV_TIMEZONE=Asia/Seoul`로 시작해 시각 하나를 대조하는 일이다. 이번에 도커 이미지 전체를 만들지 않았다.
- 시각 기준 2~6차 작업, R81a·b와 R88은 이 병합 범위에서 뺐다. 현장 시간대를 나중에 바꾸면 설치 문서대로 예약 백업 등록도 다시 해야 한다.
- 공동 작업본은 처음 받은 `1613b2cff`를 유지했다. 그 뒤의 공동 작업본은 조정자가 기준을 지정할 때 합친다.

## 실행 범위

호스팅 시험은 바뀐 모듈, 호출 함수, 저장 키, 경로와 문구를 찾은 결과에 설치·시각 시험과 요청받은 공통 시험을 더했다. 전체 백엔드는 통합 때 한 번 돌리므로 여기서 실행하지 않았다.

### 브라우저

각 폴더에서 다음 이름의 `.spec.ts` 파일 전체를 골랐다. 도우미는 해당 폴더 전체다.

- `web/e2e` — admin-frame, admin-setup, alert-mail, apply, clock-independence, drift-watch, editor-history, editor-input, editor-layout, field, field-evidence, help-report, label-drafts, line, operation, operation-notices, organize, photo-work, reading, reading-draft, region, review-state, run-page, sb-start, server-care, sf-admin, today, training-state, trends
- `web/e2e-http` — admin-setup, alert-mail, apply, backup-status, downloads, editor-history, field, line-response, line-review, line, operation-samples, operation, operations-retry, organize, reject-stop, report-cover, sf-admin, site-time, storage-admin, today-aggregate, today-single, trends, upgrade-check
- `web/e2e-team` — accounts, admin-setup, first-guide, help, line-resume, line-review, open-totals, photo-work, reopen, roles, sb-signin, server-care, sf-admin, signin, sso, start-join, team-start, team, waiting-pass

### mvg pytest에 보낸 480개 파일

<details>
<summary>백엔드 474개와 연동 6개</summary>

```
backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py
backend/tests/test_a_project_is_repaired_before_its_first_request_2026_12_26.py
backend/tests/test_acceleration.py
backend/tests/test_acceptance_admission.py
backend/tests/test_acceptance_auth.py
backend/tests/test_acceptance_backup.py
backend/tests/test_acceptance_body_admission.py
backend/tests/test_acceptance_clock.py
backend/tests/test_acceptance_conflicts.py
backend/tests/test_acceptance_disk_faults.py
backend/tests/test_acceptance_gpu_loss.py
backend/tests/test_acceptance_input.py
backend/tests/test_acceptance_inspection_ids.py
backend/tests/test_acceptance_kill_backup.py
backend/tests/test_acceptance_kill_restore.py
backend/tests/test_acceptance_line_burst.py
backend/tests/test_acceptance_line_key_busy.py
backend/tests/test_acceptance_load.py
backend/tests/test_acceptance_object_ids.py
backend/tests/test_acceptance_object_scope.py
backend/tests/test_acceptance_outbound.py
backend/tests/test_acceptance_rollback_2026_12_22.py
backend/tests/test_acceptance_route_matrix.py
backend/tests/test_acceptance_secrets.py
backend/tests/test_acceptance_service_sandbox.py
backend/tests/test_acceptance_sso.py
backend/tests/test_access_review.py
backend/tests/test_alert_mail.py
backend/tests/test_allowed_folders.py
backend/tests/test_annotation_load_failure.py
backend/tests/test_annotation_load_source_spelling.py
backend/tests/test_annotation_save_source_spelling.py
backend/tests/test_annotation_truncated_source.py
backend/tests/test_answer_of_the_model_2026_12_25.py
backend/tests/test_api_endpoints.py
backend/tests/test_api_v2.py
backend/tests/test_api_v2_home_operations.py
backend/tests/test_api_v2_prelabel.py
backend/tests/test_api_v2_report_cover.py
backend/tests/test_api_v2_reports.py
backend/tests/test_archive_import_worker.py
backend/tests/test_archive_labelset_fingerprints.py
backend/tests/test_archive_nested_scopes.py
backend/tests/test_assistant_access_changes.py
backend/tests/test_assistant_approval_delivery.py
backend/tests/test_assistant_collection_pages.py
backend/tests/test_assistant_commit.py
backend/tests/test_assistant_comparison_preview.py
backend/tests/test_assistant_data_boundary.py
backend/tests/test_assistant_decision_preview.py
backend/tests/test_assistant_deletions.py
backend/tests/test_assistant_destination.py
backend/tests/test_assistant_embeddings.py
backend/tests/test_assistant_good_label_2026_12_24.py
backend/tests/test_assistant_job_preview.py
backend/tests/test_assistant_local_provider.py
backend/tests/test_assistant_operation_preview.py
backend/tests/test_assistant_photo_edits.py
backend/tests/test_assistant_product_journeys.py
backend/tests/test_assistant_project_changes.py
backend/tests/test_assistant_project_removal.py
backend/tests/test_assistant_reading_preview.py
backend/tests/test_assistant_registered_labels.py
backend/tests/test_assistant_replies.py
backend/tests/test_assistant_settings_preview.py
backend/tests/test_assistant_subscription.py
backend/tests/test_assistant_task_preview.py
backend/tests/test_assistant_transcript_preview.py
backend/tests/test_assistant_trends.py
backend/tests/test_assistant_write_values.py
backend/tests/test_audit_class_overrides.py
backend/tests/test_audit_data_changes.py
backend/tests/test_audit_data_input.py
backend/tests/test_audit_decision_threshold.py
backend/tests/test_audit_training_setup.py
backend/tests/test_auto_selector_origin.py
backend/tests/test_automation_catalog.py
backend/tests/test_backend_lifespan_cleanup.py
backend/tests/test_backup_holds_what_it_lists_2026_12_25.py
backend/tests/test_backup_lock_wait_2026_12_19.py
backend/tests/test_backup_proof_2026_12_24.py
backend/tests/test_backup_restore_review_2026_12_22.py
backend/tests/test_backup_retry_message.py
backend/tests/test_backup_secrets_by_hand_2026_12_22.py
backend/tests/test_backup_while_writing_2026_12_24.py
backend/tests/test_browser_project_mode.py
backend/tests/test_browser_reopen.py
backend/tests/test_candidate_before_its_answer.py
backend/tests/test_carried_decisions.py
backend/tests/test_check_and_publication_2026_12_23.py
backend/tests/test_class_board_2026_12_24.py
backend/tests/test_compare_readings.py
backend/tests/test_comparison_durable_jobs.py
backend/tests/test_compute_job_api.py
backend/tests/test_container_backup.py
backend/tests/test_copy_folders_follow_2026_12_23.py
backend/tests/test_copy_moves_2026_12_24.py
backend/tests/test_copy_removal_question_2026_12_24.py
backend/tests/test_copy_retention_2026_12_22.py
backend/tests/test_count_of_both_sides_2026_12_25.py
backend/tests/test_crosscheck_allowed_folders_2026_12_20.py
backend/tests/test_crosscheck_allowed_folders_round2_2026_12_22.py
backend/tests/test_crosscheck_astra_fix_2026_12_20.py
backend/tests/test_crosscheck_deploy_2026_12_22.py
backend/tests/test_crosscheck_drift_2026_12_20.py
backend/tests/test_crosscheck_evalsheet_2026_12_22.py
backend/tests/test_crosscheck_existing_linehard_2026_12_22.py
backend/tests/test_crosscheck_existing_verdict_2026_12_22.py
backend/tests/test_crosscheck_existing_verdictout_2026_12_22.py
backend/tests/test_crosscheck_explain_2026_12_20.py
backend/tests/test_crosscheck_explain_round2_2026_12_22.py
backend/tests/test_crosscheck_explain_round3_2026_12_22.py
backend/tests/test_crosscheck_followup_2026_12_19.py
backend/tests/test_crosscheck_guard_2026_12_22.py
backend/tests/test_crosscheck_held_2026_12_28.py
backend/tests/test_crosscheck_join_2026_12_23.py
backend/tests/test_crosscheck_join_3c_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_3_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_6_2026_12_24.py
backend/tests/test_crosscheck_labelask_2026_12_22.py
backend/tests/test_crosscheck_line_round_2026_12_23.py
backend/tests/test_crosscheck_line_server_2026_12_22.py
backend/tests/test_crosscheck_linehard_2026_12_22.py
backend/tests/test_crosscheck_lineorig_2026_12_22.py
backend/tests/test_crosscheck_lineorig_round2_2026_12_22.py
backend/tests/test_crosscheck_linetime_2026_12_22.py
backend/tests/test_crosscheck_linetime_round2_2026_12_22.py
backend/tests/test_crosscheck_mutation_2026_12_17.py
backend/tests/test_crosscheck_paths.py
backend/tests/test_crosscheck_perf_round3_2026_12_22.py
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py
backend/tests/test_crosscheck_resultcounts_2026_12_22.py
backend/tests/test_crosscheck_review_guard_2026_12_20.py
backend/tests/test_crosscheck_security_2026_12_17.py
backend/tests/test_crosscheck_verdict.py
backend/tests/test_crosscheck_verdict_round5_2026_12_22.py
backend/tests/test_crosscheck_verdict_round6_2026_12_22.py
backend/tests/test_crosscheck_verdict_second_2026_12_19.py
backend/tests/test_damaged_history_loses_no_reject_2026_12_26.py
backend/tests/test_data_folder_links.py
backend/tests/test_dataset_reopen_counts.py
backend/tests/test_dataset_source_status.py
backend/tests/test_dataset_usage.py
backend/tests/test_day_one_calibration.py
backend/tests/test_decision_store_creation.py
backend/tests/test_deleted_reject_2026_12_23.py
backend/tests/test_dense_auto.py
backend/tests/test_desktop_api_auth.py
backend/tests/test_display_zone_2026_12_19.py
backend/tests/test_doubted_values_2026_12_26.py
backend/tests/test_drift_hold_paths.py
backend/tests/test_drift_watch.py
backend/tests/test_e05_training_binding_contract.py
backend/tests/test_e08_backup_recovery.py
backend/tests/test_e08_restore_recovery.py
backend/tests/test_earlier_forms_2026_12_24.py
backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py
backend/tests/test_edge_candidate_2026_12_27.py
backend/tests/test_edge_labels_2026_12_27.py
backend/tests/test_edge_rules_2026_12_27.py
backend/tests/test_embedded_search_strategy.py
backend/tests/test_evaluation_by_the_frozen_photos_2026_12_25.py
backend/tests/test_evaluation_calibration_source.py
backend/tests/test_evaluation_orientation_2026_12_22.py
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py
backend/tests/test_evaluation_recovery.py
backend/tests/test_evaluation_sheet_basis.py
backend/tests/test_evaluation_sheets.py
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py
backend/tests/test_evidence_outlook.py
backend/tests/test_explanation_access_2026_12_22.py
backend/tests/test_extension_root_lane_review.py
backend/tests/test_extension_training_api.py
backend/tests/test_factory_security.py
backend/tests/test_factory_webhook.py
backend/tests/test_field_evidence.py
backend/tests/test_field_export_layouts.py
backend/tests/test_field_learning_stops.py
backend/tests/test_first_opinion_join_2026_12_24.py
backend/tests/test_first_opinion_reader_2026_12_23.py
backend/tests/test_first_opinion_unseen_2026_12_22.py
backend/tests/test_flow_class_save_validation.py
backend/tests/test_flow_export_release.py
backend/tests/test_flow_package.py
backend/tests/test_flow_review_guardrails.py
backend/tests/test_flowchart_engine.py
backend/tests/test_flowchart_execution_target.py
backend/tests/test_flowchart_flow_contract.py
backend/tests/test_flowchart_model_verification.py
backend/tests/test_flowchart_partial_cancel.py
backend/tests/test_folder_grants_upgrade_2026_12_22.py
backend/tests/test_getitune_journey.py
backend/tests/test_good_label_change_waits_for_nobody_2026_12_24.py
backend/tests/test_good_label_unread_2026_12_25.py
backend/tests/test_good_label_waiting_2026_12_24.py
backend/tests/test_gpu_pool.py
backend/tests/test_history_belongs_together_2026_12_26.py
backend/tests/test_history_entries_2026_12_24.py
backend/tests/test_history_entries_b_2026_12_24.py
backend/tests/test_history_entries_c_2026_12_24.py
backend/tests/test_history_entries_d_2026_12_24.py
backend/tests/test_history_entries_line_2026_12_24.py
backend/tests/test_index_fill_2026_12_27.py
backend/tests/test_industrial_adapters.py
backend/tests/test_inspection_device.py
backend/tests/test_inspection_history.py
backend/tests/test_inspection_region.py
backend/tests/test_inspection_runs.py
backend/tests/test_inspection_waits_for_its_file_2026_12_25.py
backend/tests/test_install_guards.py
backend/tests/test_installer_first_day.py
backend/tests/test_iteration_switches.py
backend/tests/test_join_admin_2026_12_26.py
backend/tests/test_join_fixes_2026_12_23.py
backend/tests/test_kept_line_photos.py
backend/tests/test_label_quality.py
backend/tests/test_label_requests.py
backend/tests/test_labeling_ai.py
backend/tests/test_labeling_loop_composition.py
backend/tests/test_labeling_workflow_features.py
backend/tests/test_labelset_blank_name_boundary.py
backend/tests/test_ledger_follows_2026_12_23.py
backend/tests/test_ledger_without_records_2026_12_25.py
backend/tests/test_line_answers_2026_12_22.py
backend/tests/test_line_capture_2026_12_22.py
backend/tests/test_line_capture_evidence.py
backend/tests/test_line_commissioning.py
backend/tests/test_line_confirmation_join_2026_12_24.py
backend/tests/test_line_dispute_2026_12_24.py
backend/tests/test_line_first_reject_2026_12_22.py
backend/tests/test_line_inference.py
backend/tests/test_line_join_2026_12_23.py
backend/tests/test_line_key_review.py
backend/tests/test_line_originals.py
backend/tests/test_line_originals_ledger.py
backend/tests/test_line_pass_not_released_2026_12_22.py
backend/tests/test_line_pass_stop_2026_12_22.py
backend/tests/test_line_photo_needs_a_look_2026_12_25.py
backend/tests/test_line_photo_parts.py
backend/tests/test_line_photos_and_first_opinions_2026_12_25.py
backend/tests/test_line_prerequisites_2026_12_22.py
backend/tests/test_line_timing.py
backend/tests/test_line_unjudgeable_photo_2026_12_22.py
backend/tests/test_local_host_launcher.py
backend/tests/test_local_trace.py
backend/tests/test_local_web_app.py
backend/tests/test_local_web_backup_restore.py
backend/tests/test_local_web_cli.py
backend/tests/test_local_web_projects.py
backend/tests/test_local_web_state.py
backend/tests/test_lost_ledger_2026_12_27.py
backend/tests/test_m12_e2e_integration.py
backend/tests/test_manual_earlier_copies_2026_12_25.py
backend/tests/test_many_photos_are_compared_in_a_job_2026_12_25.py
backend/tests/test_member_allowances.py
backend/tests/test_missed_evidence.py
backend/tests/test_misses_before_good_label_2026_12_24.py
backend/tests/test_model_catalog.py
backend/tests/test_model_comparisons.py
backend/tests/test_model_deployments.py
backend/tests/test_model_files_at_a_start_2026_12_23.py
backend/tests/test_model_fingerprint_2026_12_22.py
backend/tests/test_model_identity_after_a_move_2026_12_24.py
backend/tests/test_model_without_the_good_class_2026_12_26.py
backend/tests/test_multiclass_label_inference.py
backend/tests/test_names_of_deleted_labels_2026_12_25.py
backend/tests/test_new_user_access.py
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py
backend/tests/test_notice_fields_2026_12_23.py
backend/tests/test_notice_follow_2026_12_23.py
backend/tests/test_older_anomaly_inputs_after_a_move_2026_12_24.py
backend/tests/test_older_file_loses_no_reject_2026_12_25.py
backend/tests/test_older_inspection_file_2026_12_25.py
backend/tests/test_one_checked_reading_2026_12_25.py
backend/tests/test_one_project_stops_no_start_2026_12_23.py
backend/tests/test_one_record_stops_no_map_2026_12_23.py
backend/tests/test_one_verdict_at_every_exit.py
backend/tests/test_open_request_2026_12_24.py
backend/tests/test_open_totals_2026_12_23.py
backend/tests/test_operating_model.py
backend/tests/test_operations_criterion.py
backend/tests/test_opinions_2026_12_22.py
backend/tests/test_optional_installation.py
backend/tests/test_p04_training_api.py
backend/tests/test_papers_first_page_2026_12_24.py
backend/tests/test_pass_copy_place_2026_12_22.py
backend/tests/test_pass_progress.py
backend/tests/test_patchcore_budget.py
backend/tests/test_photo_hold_gap_2026_12_22.py
backend/tests/test_polish_safety.py
backend/tests/test_pretrained_file_list.py
backend/tests/test_project_annotation_isolation.py
backend/tests/test_project_archive.py
backend/tests/test_project_creation_rule.py
backend/tests/test_project_decision_access.py
backend/tests/test_project_file_availability.py
backend/tests/test_project_labelsets.py
backend/tests/test_project_roles.py
backend/tests/test_project_settings_reload.py
backend/tests/test_project_update_registration.py
backend/tests/test_project_workspace.py
backend/tests/test_provenance.py
backend/tests/test_python_compatibility.py
backend/tests/test_quality_real_data.py
backend/tests/test_quiet_ledger_2026_12_23.py
backend/tests/test_raw_records_tell_no_waiting_pass_2026_12_25.py
backend/tests/test_reading_accuracy_rounding.py
backend/tests/test_reason_of_the_photo.py
backend/tests/test_recheck_reasons_2026_12_23.py
backend/tests/test_record_recovery_2026_12_23.py
backend/tests/test_records_keep_what_judged_2026_12_25.py
backend/tests/test_reject_taken_back_stays_so_2026_12_26.py
backend/tests/test_rejected_picture_elsewhere_2026_12_25.py
backend/tests/test_release_gate.py
backend/tests/test_released_folder_copies_2026_12_22.py
backend/tests/test_repro_review_ops_backup_key_marker.py
backend/tests/test_restore_ends_carried_passes_2026_12_23.py
backend/tests/test_restore_followup.py
backend/tests/test_restored_passes_2026_12_24.py
backend/tests/test_return_copies_2026_12_24.py
backend/tests/test_return_copy_findings.py
backend/tests/test_return_unknown_copies_2026_12_25.py
backend/tests/test_return_waiting_pass_2026_12_24.py
backend/tests/test_review_astra_walk_2026_12_19.py
backend/tests/test_review_claims.py
backend/tests/test_review_claude_allowed_folders_2026_12_22.py
backend/tests/test_review_claude_explain_2026_12_22.py
backend/tests/test_review_claude_guard_2026_12_22.py
backend/tests/test_review_guard_carry_2026_12_22.py
backend/tests/test_review_pace_2026_12_20.py
backend/tests/test_review_realdata_fixes_2026_12_18.py
backend/tests/test_review_security_fixes_2026_12_17.py
backend/tests/test_review_security_second_2026_12_19.py
backend/tests/test_review_verdict_fixes_2026_12_18.py
backend/tests/test_review_verdict_fourth_2026_12_19.py
backend/tests/test_review_verdict_fourth_fixes_2026_12_20.py
backend/tests/test_review_verdict_third_2026_12_19.py
backend/tests/test_rollback_set_aside_2026_12_22.py
backend/tests/test_sample_project.py
backend/tests/test_second_check_draw_2026_12_22.py
backend/tests/test_second_label_2026_12_24.py
backend/tests/test_second_label_answers_2026_12_24.py
backend/tests/test_second_opinion_in_review_2026_12_23.py
backend/tests/test_second_person_and_older_file_2026_12_26.py
backend/tests/test_second_reject_holds_2026_12_25.py
backend/tests/test_secondcheck_undo_2026_12_24.py
backend/tests/test_seen_values_2026_12_24.py
backend/tests/test_self_signed_certificate.py
backend/tests/test_server_care_2026_12_22.py
backend/tests/test_server_care_systemd_2026_12_22.py
backend/tests/test_server_certificate.py
backend/tests/test_server_setup.py
backend/tests/test_service_browser_origins.py
backend/tests/test_service_e03.py
backend/tests/test_service_e04.py
backend/tests/test_service_e05.py
backend/tests/test_service_e07.py
backend/tests/test_service_s0_08.py
backend/tests/test_service_s1_01.py
backend/tests/test_service_s1_02.py
backend/tests/test_service_s1_03.py
backend/tests/test_service_s1_04.py
backend/tests/test_service_s1_05.py
backend/tests/test_service_s1_06.py
backend/tests/test_service_s1_07.py
backend/tests/test_service_s1_08.py
backend/tests/test_service_s1_10.py
backend/tests/test_service_s1_10_types.py
backend/tests/test_service_s2_01.py
backend/tests/test_service_s2_07.py
backend/tests/test_service_s3_01.py
backend/tests/test_service_s3_01_corrupt_gallery.py
backend/tests/test_service_s3_01_import_api.py
backend/tests/test_service_s3_08.py
backend/tests/test_service_s3_10.py
backend/tests/test_service_s6_01.py
backend/tests/test_service_s6_07.py
backend/tests/test_service_text_encoding.py
backend/tests/test_settled_agreement_2026_12_23.py
backend/tests/test_sf_train_measured.py
backend/tests/test_sf_train_waiting.py
backend/tests/test_shared_accounts.py
backend/tests/test_shared_security_review.py
backend/tests/test_shared_web_review.py
backend/tests/test_shown_photo_2026_12_22.py
backend/tests/test_site_time_2026_12_24.py
backend/tests/test_site_time_guard.py
backend/tests/test_site_zone_installation_2026_12_24.py
backend/tests/test_smallest_defect_2026_12_24.py
backend/tests/test_sqlite_schema.py
backend/tests/test_start_folders_2026_12_24.py
backend/tests/test_storage_waits_2026_12_24.py
backend/tests/test_stored_misses_2026_12_24.py
backend/tests/test_stored_values_2026_12_26.py
backend/tests/test_studio_cli.py
backend/tests/test_studio_cli_integration.py
backend/tests/test_task_gallery.py
backend/tests/test_team_account_security.py
backend/tests/test_team_account_storage.py
backend/tests/test_team_addresses.py
backend/tests/test_team_assistant.py
backend/tests/test_team_contents_names_2026_12_23.py
backend/tests/test_team_data_api.py
backend/tests/test_team_operational_storage.py
backend/tests/test_team_relocation.py
backend/tests/test_team_restore_decisions.py
backend/tests/test_team_restore_photos.py
backend/tests/test_team_restore_receipts.py
backend/tests/test_team_server.py
backend/tests/test_team_sso.py
backend/tests/test_team_sso_attacks.py
backend/tests/test_test_store_isolation.py
backend/tests/test_training_after_a_move_2026_12_25.py
backend/tests/test_training_center_recovery.py
backend/tests/test_training_engine.py
backend/tests/test_training_receipt_recovery.py
backend/tests/test_training_runtime_budget.py
backend/tests/test_training_state_in_project_list.py
backend/tests/test_training_status_observation.py
backend/tests/test_unclear_answers_hold_2026_12_25.py
backend/tests/test_undo_recorded_as_disagreement.py
backend/tests/test_unmatched_records_2026_12_23.py
backend/tests/test_unmatched_withheld_2026_12_25.py
backend/tests/test_unproven_side_values_2026_12_22.py
backend/tests/test_unread_notices_2026_12_23.py
backend/tests/test_unreadable_action_2026_12_25.py
backend/tests/test_unreadable_evidence_2026_12_23.py
backend/tests/test_unreadable_files_2026_12_24.py
backend/tests/test_unreadable_results_2026_12_25.py
backend/tests/test_unsupported_good_2026_12_24.py
backend/tests/test_upgrade_changes_2026_12_23.py
backend/tests/test_upgrade_comparison.py
backend/tests/test_upgrade_first_start_2026_12_23.py
backend/tests/test_upgrade_opinions_corpus.py
backend/tests/test_upgrade_precheck_unread_2026_12_24.py
backend/tests/test_upgrade_return_2026_12_22.py
backend/tests/test_upgrade_return_losses_2026_12_24.py
backend/tests/test_upgrade_settings_2026_12_22.py
backend/tests/test_v2_data_readiness.py
backend/tests/test_v2_drift.py
backend/tests/test_v2_evaluation_charts.py
backend/tests/test_v2_explanations.py
backend/tests/test_v2_hardening_contract.py
backend/tests/test_v2_label_io_round_trip.py
backend/tests/test_v2_model_manifests.py
backend/tests/test_v2_model_timing.py
backend/tests/test_v2_operation_trends.py
backend/tests/test_v2_oriented.py
backend/tests/test_v2_photo_organize.py
backend/tests/test_v2_photo_work.py
backend/tests/test_v2_queue_reservations.py
backend/tests/test_v2_training_curves.py
backend/tests/test_v2_training_failures.py
backend/tests/test_v2_training_options.py
backend/tests/test_verdict_enumeration.py
backend/tests/test_verdict_merge_2026_12_22.py
backend/tests/test_verdict_round5_fixes_2026_12_22.py
backend/tests/test_verdict_settlement_2026_12_20.py
backend/tests/test_waiting_inspection_says_so_2026_12_25.py
backend/tests/test_waiting_pass_outputs_2026_12_22.py
backend/tests/test_waiting_passes_have_a_place_2026_12_25.py
backend/tests/test_warm_start.py
backend/tests/test_watch_intake.py
backend/tests/test_watch_replaced_photos.py
backend/tests/test_watch_rule_2026_12_23.py
backend/tests/test_weak_model_no_pass_2026_12_25.py
backend/tests/test_websocket_telemetry.py
backend/tests/test_withdrawn_history.py
backend/tests/test_workflow_lifecycle.py
backend/tests/test_zero_escape_exporter.py
integrations/tests/test_collector.py
integrations/tests/test_doctor.py
integrations/tests/test_line_reasons.py
integrations/tests/test_replay.py
integrations/tests/test_soak.py
integrations/tests/test_spool_hold.py
```

</details>

### 개발 서버 전용 21개 파일

<details>
<summary>공개 실행에서 빠지는 파일</summary>

```
backend/tests/test_crosscheck_assistant_door_2026_12_25_names.py
backend/tests/test_crosscheck_deletion_2026_12_24.py
backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py
backend/tests/test_crosscheck_deletion_recheck_2_2026_12_24.py
backend/tests/test_crosscheck_explain_merge_2026_12_28.py
backend/tests/test_crosscheck_good_label_seams_2026_12_26.py
backend/tests/test_crosscheck_integration_repairs_2026_12_27.py
backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py
backend/tests/test_crosscheck_upgrade_merge_2026_12_28.py
backend/tests/test_review_security_third_2026_12_22.py
backend/tests/test_review_security_third_c_au_manual_a_mounted_2026_12_23.py
backend/tests/test_review_security_third_c_fx_deploy_1_2026_12_23.py
backend/tests/test_review_security_third_c_fx_verdictout_1_2026_12_23.py
backend/tests/test_review_security_third_ft_adminops_1_2026_12_22.py
backend/tests/test_review_security_third_ft_upgradecmp_1_2026_12_22.py
backend/tests/test_review_security_third_fx_linehard_1_2026_12_22.py
backend/tests/test_review_security_third_fx_verdictout_1_2026_12_22.py
backend/tests/test_review_security_third_rc_explain_1_2026_12_22.py
backend/tests/test_review_security_third_rc_guard_1_2026_12_22.py
backend/tests/test_review_security_third_rc_line_1_2026_12_22.py
backend/tests/test_review_security_third_rc_perf_1_2026_12_22.py
```

</details>

# Windows 브라우저 접속 기능 통합 점검

2026-12-26에 공동 트리 `5c2292bb5`와 검토를 통과한 `24c173dd1`을 `ae26af367`로 병합했습니다. Windows 실행 절차 파일은 받은 판 그대로입니다. 두 사람의 판정 확인 규칙과 S170의 엄격한 예상 실패 조건은 바꾸지 않았습니다.

## 충돌 10개와 연결부

| 파일 | 결정과 확인 방법 |
|---|---|
| `backend/api/v2/alert_retries.py`, `notice_body.py` | 운영 모델 파일 변경, 여러 기록의 합격 변경, 서버 인증서 만료를 모두 유지했습니다. |
| `backend/team_server.py` | 라인 응답 측정의 `beside`, `LINE_INFER`, 시작·종료 처리와 주소 처리 함수 4개를 모두 유지했습니다. |
| `backend/team_upgrade_precheck.py` | 고정 경로 거부, 허용 범위 밖 등록 폴더, 이전 인증서 판별을 보존했습니다. 고정 경로 거부로 종료하기 전에 인증서 안내도 보이게 했습니다. `test_precheck_reports_all_three_before_refusing_upgrade`에서 세 문장과 종료 코드 3을 함께 확인합니다. |
| `backend/tests/test_acceptance_auth.py` | 독립 프로세스 16개가 파이프로 동시에 출발하는 첫 관리자 시험을 그대로 유지했습니다. 별도 다중 처리 모듈과 보조 함수는 없습니다. 쿠키만으로 변경할 수 없는지 확인하는 예시는 현재 브라우저의 로그아웃 대신 활동 알림에 적용합니다. |
| `docs/manual/README.md` | 16 라인 응답 시간, 17 설치와 평가 참고 자료, 18 모델이 본 곳, 19 Windows PC에서 접속하기 순서입니다. `manual.ts`가 읽는 `messages.help.ts`의 쪽 목록과 본문 제목을 확인하고 `manual.test.ts`에서 번호와 순서도 맞춥니다. |
| `web/tsconfig.json` | 팀·도우미·Windows 시험 폴더와 각 설정 파일을 모두 포함했습니다. 개발 서버에서 처음 실행한 타입 검사에 Windows 오류가 없어서 이 사양에는 수정이 필요하지 않았습니다. |
| `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`, `docs/rebuild/assistant-coverage.md` | 개발 서버에서 생성기 세 개로 다시 썼습니다. 인증서 조회는 관리자만 화면에서 직접 사용합니다. |

### 알림과 설명서

`AlertKind`에서 만든 `ALERT_KINDS` 14개를 재시도, 읽지 못한 알림, 메일이 같이 씁니다. `test_every_operating_notice_has_a_body_mail_and_page_names`에서 각 웹훅 본문, 메일 제목과 조치 문장, 두 번째 주소를 고른 메일 링크, 메일·운영 화면의 한글 이름과 관리자 설명서를 대조합니다. API 문서에는 모델 파일 변경과 합격 변경의 통보 건수를 보충했습니다. 웹의 가짜 응답 중 기본 전송 실패 사례는 백업 실패 한 건입니다. 통보 표의 시험 응답에 세 종류를 모두 넣었습니다. 사내 계정과 메일의 링크 주소 설명도 배포 안내에서 통일했습니다.

### 서버 주소와 변경 요청

- 시작할 때 `own_address`로 주소를 정리하고 `link_first`로 중복을 뺍니다. 링크 주소는 목록에 있어야 하고, 생략하면 첫 주소입니다.
- `make_app` 안에서 주소 하나를 받던 호출도 목록으로 바꾸고 첫 주소를 링크에 씁니다. `browser_origins`, `TeamAccess`, 비밀번호 로그인에 전체 목록이 전달됩니다. `address_refusal`은 HTTPS와 출처 전체를 대조합니다. 첫 주소는 프록시가 호스트를 가릴 수 있고 나머지는 호스트도 일치해야 합니다. `address_answer`는 거절 사유와 허용 주소를 안내합니다.
- `core.state.public_origin`은 알림 메일의 화면 링크, `install_assistant`는 승인 후 내부 호출의 출처와 기준 주소에 첫 주소를 씁니다. 승인 요청 자체는 같은 사이트의 상대 경로입니다. 별도 승인 주소를 만드는 곳은 없었습니다. `install_sso`는 전체 목록을 받아 다른 등록 주소에서 시작하면 첫 주소로 보내고, 계정 연결과 돌아오는 주소는 첫 주소를 씁니다. 이 부분은 병합 결과에 이미 반영돼 있었습니다.
- `test_every_changing_route_rejects_a_page_outside_the_list`는 실제 등록된 팀·도우미·코어 경로를 열거해 유효한 쿠키를 가진 다른 출처에서 보낸 변경 요청을 확인합니다. 프로세스 키와 라인 키 경로는 세션 검사를 거치지 않아, 출처가 명시된 변경 요청에는 여기서도 허용 목록을 적용했습니다. `test_a_process_or_line_key_does_not_add_a_browser_address`는 목록 밖의 페이지와 출처를 보내지 않는 자동화 요청을 나눠 검사합니다.

### 탭과 브라우저의 로그인 확인 R71

병합 직후에는 다음 9개 모두 확인을 거치지 않았습니다. 응답을 이전 로그인과 구분하는 처리만으로는 요청을 보내기 전에 다른 탭의 로그인을 알 수 없었습니다.

| 요청 | 적용한 검사 |
|---|---|
| 현재 브라우저 로그아웃, 전체 로그아웃 | `logout`, `logout?everywhere=true` 각각 POST 직전 확인 |
| 사내 계정 연결 및 해제 | `sso/link` POST와 DELETE 각각 확인 |
| 활동 알림, 비밀번호 변경, 로그인 연장 | `activity`, `password`, `renew` 각각 POST 직전 확인 |
| 도우미 작업 상태, 파일 내려받기 | `jobCheck.ts`의 HTTP 클라이언트와 `downloads.ts`의 내려받기에 `ownFetch` 적용 |

`ownSignIn.test.ts`에서 다른 탭의 사람이 바뀌면 본인 확인 조회만 남는지 검사합니다. 같은 문서에서 다음 사용자가 처음 비밀번호를 정해야 할 때는 앞사람의 요청을 계속 막고 새 사용자의 비밀번호 변경과 현재 브라우저 로그아웃만 독립적으로 확인합니다. 로그인 자체와 본인 확인 조회에는 이 검사를 다시 걸지 않습니다.

### 브라우저를 닫고 다시 열 때 S182

정상 종료와 재시작으로 읽기와 쓰기가 갈라지지 않습니다. 비밀번호 로그인, 로그인 연장, 사내 계정 로그인 완료 시 `set_session_cookies`가 같은 최대 남은 초를 두 쿠키에 지정합니다. 기본 최대 12시간이고 서버가 마지막 사용 후 8시간의 유휴 한도도 확인합니다. `__Host-mv-session`은 서버만 읽는 세션 값이고 `__Host-mv-csrf`는 화면에서 변경 요청 머리글로 옮기는 값입니다. 둘 다 HTTPS 전용이고 같은 사이트에서만 보내며 경로는 루트입니다. 기기 표시는 로그인 자격이 아닙니다.

- 기한이 있는 쿠키만 남긴 새 창에서 조회, 프로젝트 생성, 로그아웃이 이어지는지 `reopen.spec.ts`와 `test_browser_reopen.py`가 확인합니다.
- 변경용 쿠키가 따로 사라지거나 다른 로그인의 값이면 **일반 조회 API는 세션만으로 읽을 수 있습니다**. 첫 화면의 `me?optional=1`은 사용자가 없다고 답해 로그인 화면을 엽니다. 열린 화면에서 변경을 시도하면 403과 `X-Session-End: missing`으로 다시 로그인하게 합니다. 현재 브라우저만 끝내는 쿼리 없는 로그아웃에는 로그인 쿠키와 허용 출처가 필요하며 변경용 값은 없어도 됩니다. 전체 로그아웃에는 두 값이 필요합니다.
- 변경용 쿠키만 남으면 초기 조회는 사용자 없음, 일반 조회·변경·로그아웃은 401입니다. 반대 방향의 부분 로그인도 생기지 않는지 별도 사례를 추가했습니다. 판정 범위는 새로 연 화면이고, 일반 조회 API의 권한 규칙은 바꾸지 않았습니다.

### 공개 시험 기록 R108

다섯 브라우저 시험 폴더의 TypeScript 단언식을 읽어 쿠키 목록이나 값, 토큰, 비밀번호와 비밀번호 칸의 값이 실패 문장에 나오지 않도록 검사합니다. 임시 비밀번호의 교체·전달·삭제, 입력란 비우기, 도우미 키와 번들 내 토큰 확인은 값의 비교 결과만 남깁니다. 쿠키 이름과 만료 시각은 비교할 수 있습니다. 정적 검사는 자주 쓰는 표현과 변수 대입을 대상으로 하며 임의의 함수가 반환하는 값까지 추적하지 않습니다.

## 자동 병합으로 겹친 파일

양쪽에서 고친 22개 중 충돌 표시가 없던 12개는 파일 전체를 양쪽 원본과 줄 단위로 대조했습니다. 차이가 나는 줄과 주소·알림·권한·도움말이 이어지는 자리를 직접 읽었습니다. 특히 `backend/team_server.py`의 `make_app`, `backend/api/v2/__init__.py`, `web/src/screens/admin/AdminSummary.tsx`, Windows 접속 설명서는 처음부터 끝까지 읽었습니다. 긴 문서와 문구 파일의 공통 줄은 자동 대조에 포함했고, 무관한 문장까지 일일이 교열하지는 않았습니다.

| 전체 대조한 파일 | 확인한 내용 |
|---|---|
| `backend/api/v2/__init__.py`, `access.py`, `backend/assistant/route_policy.py` | 인증서 조회 경로가 등록되어 있고 관리자만 직접 읽습니다. 도우미가 대신 실행하지 않습니다. |
| `backend/api/v2/alert_mail.py`, `operations_status.py` | 인증서 만료를 통보할 때 운영 모델과 합격 변경의 통보 조건, 전송 실패 기록, 메일 링크가 남습니다. |
| `docs/deploy.md`, `docs/rebuild/api-v2.md` | 설치 주소와 링크 주소의 구분, 통보 종류와 건수를 보완했습니다. |
| `web/src/messages.help.ts`, `messages.notify.ts`, `messages.operation.ts`, `messages.ts`, `screens/admin/AdminSummary.tsx` | 설명서 목록, 메일과 운영 현황의 알림 이름, 접속 거절 안내, 관리 요약 위의 인증서 안내가 함께 남습니다. |

두 번째로 공동 트리 `2439bcaae`를 `77987f117`로 병합했습니다. 충돌은 없었습니다. 양쪽이 고친 `docs/manual/administrator.md`에서 메일 알림 목록과 사진 목록 파일 복원 주의사항이 서로 다른 문단에 들어갔습니다.

## 실행 기록

### 공개 실행

아래 숫자는 실행별 결과입니다. 재실행을 합산하지 않았습니다. 마지막 웹 및 팀 실행은 두 번째 병합 직전의 `6d9bd5a62`에서 끝났습니다. 이후 들어온 공동 트리의 네 변경에는 웹 코드가 없습니다.

| 실행 | 대상 | 통과 | 건너뜀 | 실패 |
|---|---|---:|---:|---:|
| mvg team 51889584057 | 팀 7개 파일 | 57 | 1 | 0 |
| mvg assistant 51890319365 | 도우미 | 46 | 0 | 0 |
| mvg http 51891645701 | 메일과 사용 흐름 | — | — | 시험 준비 실패 1 |
| mvg http 51892565083 | 메일과 사용 흐름 | 29 | 1 | 0 |
| mvg web 51894074717 | 웹 단위 시험 | 2445 | 0 | 1 |
| mvg web 51894502787 | 웹 단위 시험 263개 파일 | 2446 | 0 | 0 |
| mvg team 51894977472 | 팀 7개 파일, 마지막 결과 재확인 | 57 | 1 | 0 |

- 팀은 `signin`, `accounts`, `admin-setup`, `sso`, `reopen`, `certificate`, `allowed-folders`를 함께 실행했습니다. HTTP는 `alert-mail`과 `journey`입니다. 완료한 브라우저 실행의 오류와 예상 실패는 각 0건입니다.
- 첫 HTTP 실행은 `web/e2e-http/global-setup.ts:232`에서 `address_unconfirmed`로 멈춰 개별 시험이 시작되지 않았습니다. `web/e2e-http/receiver_backend.py`와 `backend/tests/folder_admin.py`는 `make_app`을 거치지 않고 `TeamAccess`에 주소 하나를 넘깁니다. 문자열의 첫 글자를 대표 주소로 보던 부분을 `b34d4d315`에서 한 항목짜리 목록으로 바꿨습니다. `test_listener_called_directly_treats_one_address_as_one_entry`로 전체 주소가 일치할 때만 받아들이는지 확인합니다.
- 웹의 실패 사례는 `src/ciAssertions.test.ts > 공개 브라우저 시험에서 쿠키와 로그인 비밀을 단언 결과에 내보내지 않는다`입니다. 임시 상태를 나타내는 표의 칸을 임시 비밀번호로 오인했습니다. 파일 이름을 문자열로 읽도록 타입 오류 두 곳도 고치고 도우미 코드의 서식을 맞췄습니다. 다음 실행에서 타입 검사, 서식과 린트, 단위 시험, 빌드가 모두 통과했습니다.

### 개발 서버

`mvr`에서 병합 직후 생성기 세 개와 웹 타입 검사를 실행했습니다. 두 번째 병합 뒤 `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`의 `--check`는 3개 모두 통과했습니다. 처음의 233개 파일 실행은 중간에 중단되어 결과로 세지 않았고 다시 돌리지 않았습니다. 아래 31개 파일만 한 번에 네 묶음으로 나눠 실행했습니다. 공개 실행에 포함되지 않는 검토 시험 7개도 들어 있습니다.

`backend/tests/test_`와 확장자 `.py`를 뺀 파일 이름입니다.

1. `team_addresses`, `acceptance_auth`, `team_server`, `team_assistant`, `alert_mail`, `crosscheck_allowed_folders_2026_12_20`, `review_security_third_2026_12_22`, `review_security_third_rc_guard_1_2026_12_22`
2. `server_certificate`, `acceptance_sso`, `team_account_security`, `assistant_route_metadata`, `unread_notices_2026_12_23`, `allowed_folders`, `review_security_third_c_fx_verdictout_1_2026_12_23`, `review_security_third_rc_line_1_2026_12_22`
3. `browser_reopen`, `team_sso`, `shared_accounts`, `notice_fields_2026_12_23`, `installer_first_day`, `normal_label_upgrade`, `review_security_third_fx_linehard_1_2026_12_22`, `review_security_third_rc_perf_1_2026_12_22`
4. `team_account_storage`, `team_sso_attacks`, `assistant_approval_delivery`, `notice_follow_2026_12_23`, `acceptance_service_sandbox`, `acceptance_route_matrix`, `review_security_third_fx_verdictout_1_2026_12_22`

| mvr 실행 | 통과 | 건너뜀 | 예상 실패 | 실패 |
|---|---:|---:|---:|---:|
| 1 | 220 | 1 | 3 | 0 |
| 2 | 105 | 0 | 0 | 0 |
| 3 | 92 | 0 | 1 | 1 |
| 4 | 324 | 0 | 0 | 0 |
| 최초 합계 | 741 | 1 | 4 | 1 |
| 실패 사례만 앱 정리 플러그인 없이 재실행 | 0 | 0 | 0 | 1 |
| 시험 데이터 수정 뒤 같은 사례만 재실행 | 1 | 0 | 0 | 0 |

- 실패한 사례는 `backend/tests/test_notice_fields_2026_12_23.py::test_every_operating_notice_has_a_body_mail_and_page_names`입니다. 제가 추가한 시험에서 모든 웹훅에 발생 시각 `time`을 기대했지만 하루 단위 알림 `drift_alert`는 날짜 `day`를 보냅니다. `-p no:mv_free_apps`로도 같았습니다. `4590512b7`에서 시험 자료를 구분하고 각 웹훅과 메일에 같은 자료를 넣었습니다. 전송 규칙은 그대로입니다. 마지막 결과만 사례별로 세면 통과 742건, 건너뜀 1건, 예상 실패 4건, 실패 0건입니다. 수정 뒤 31개 파일 전체를 다시 실행하지는 않았습니다.
- 공개 실행에서 빠진 7개 파일은 위 숫자에 포함됩니다. 파일별 시험과 매개변수, 예상 실패 표시를 묶음별 결과와 대조하면 26건 중 통과 23건, 예상 실패 3건입니다. 별도 실행은 하지 않았습니다.
- `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`와 `backend/tests/test_acceptance_service_sandbox.py::test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else`는 모두 개발 서버에서 통과했습니다. 공개 환경에서의 결과는 확인하지 않았습니다.

## 화면 확인과 한계

개발 서버에서 `mvr`로 팀용 웹을 빌드하고, 비어 있는 포트에 시험용 인증서로 별도 팀 서버를 열었습니다. 실제 서버 응답을 받는 Linux Chromium에서 1366×768과 1920×1080을 각각 100%로 열어 아래 다섯 화면씩 총 열 장을 원래 크기로 봤습니다.

- 허용된 주소의 빈 로그인 화면과 등록하지 않은 주소에서 로그인을 거절한 화면 모두 입력 칸과 버튼이 한눈에 보입니다. 거절 사유와 다시 접속할 주소가 비밀번호 아래에 두 줄로 보이고 버튼과 겹치지 않습니다.
- 관리 요약 맨 위에는 만료까지 10일, 만료일 2027-01-05, 교체 후 다시 시작하라는 설명과 `바꾸는 순서 보기`가 함께 보입니다. 백업 기록 없음과 사전 학습 파일 승인 0/2도 구별됩니다. 큰 창에서는 여섯 카드가 세 열로 다 보입니다. 작은 창에서는 두 열이고 두 번째 줄의 버튼이 아래쪽에 걸쳐 있어 그 아래 항목까지 보려면 내려야 합니다.
- 설명서 첫 화면에는 왼쪽의 선택 표시, 제목, 주소와 포트, 두 주소를 등록하는 명령이 가로로 잘리지 않고 보입니다. 본문에서 `--key`가 두 줄로 나뉘는 곳은 있습니다. 관리 요약의 링크로 연 교체 절에서는 제목이 상단 막대에 가리지 않고 갱신 명령과 이전 인증서 제거 안내가 이어집니다.

브라우저가 시험 인증서를 받아들이도록 설정했으므로 Windows 신뢰 저장소 설치와 실제 인증서 경고는 검증하지 않았습니다. Windows에서 브라우저를 완전히 종료하는 시험과 높은 배율의 화면 확인도 이번 실행에는 없습니다. 화면 파일은 저장소 밖에 두었습니다. 시험·빌드와 브라우저 실행이 끝난 뒤 별도 팀 서버를 시작할 때 기록한 프로세스 번호로 종료를 확인했습니다. 작업 폴더와 임시 폴더에서 실행 중인 프로세스 목록은 비어 있었고 `mvr --drop`으로 서버 작업 사본과 임시 자료를 지웠습니다.

## 뒤에 합칠 때 남은 일

- `fx-deploy-1`에서 `deploy/self-signed-cert`는 이쪽 파일 전체를 유지합니다. 긴 이름은 인증서의 공통 이름만 줄이며 대체 이름은 그대로입니다. 갱신에 실패해도 기존 인증서와 키가 남도록 새 파일을 먼저 만듭니다. `install-service`는 배포 쪽 GPU·폴더 처리와 이쪽 전체 주소 처리를 보존합니다. 업그레이드 사전 점검, 배포 안내와 도우미 목록도 다시 대조합니다. 설치한 서비스로 Windows 시험을 세 차례 진행할 일은 남아 있습니다.
- `fx-sitezone-1`에서 `deploy/install`의 두 조건은 따로 닫고 마지막 안내를 맨 뒤에 둡니다. `install-service`는 주소 안내 두 줄 뒤에 `if ((boot))`와 `exit "$boot"`를 유지하고, 부팅 확인 다음 처리도 보존합니다.
- `fx-sitetime-1`에서 `deploy/self-signed-cert` 118행의 기존 인증서 만료 시각을 현장 시간대로 바꾸거나 일괄 변경 대상으로 등록해야 합니다. 이번에는 설치된 기기의 시간 표시를 그대로 두었습니다. `alert_retries.py`, `session.ts`의 탭 확인과 생성 파일을 다시 확인합니다.
- `fx-lowwindow-1`에서 높이 768, 배율 100% 초과일 때 버튼이 가려지는 S170을 고친 뒤에만 Windows 예상 실패 6건을 재검토합니다.
- 공개 로그 필터를 다른 실행 절차에 연결하는 작업은 별도입니다. 이 작업에서는 Windows 실행 절차를 시작하거나 고치지 않았습니다. 전체 백엔드 시험은 통합 단계에서 진행합니다.

## 다음 공동 트리와의 병합
- `94a58eb25`를 `48be0f4dd`로 병합해 계정·도우미 시험과 로그인 변경 뒤 다음 사진 묶음을 보내지 않는 시험을 모두 보존했습니다. `postFormWithProgress`가 닫힌 문서에서도 `signInIsOwn`과 `ownSignIn`을 그대로 사용합니다.
- `mvr`에서 도우미 목록을 다시 생성하고 생성기 3개의 `--check`를 통과했습니다. 남은 프로세스가 없어 서버 작업 사본을 지웠습니다. `mvg web` 51901173745는 타입 검사·린트·빌드와 단위 시험 277개 파일 2,577건이 모두 통과했습니다. 로그인 15건과 공개 기록 검사도 포함돼 단언문을 고칠 필요가 없었습니다.
- `mvg team` 51902786874는 `signin.spec.ts`와 `accounts.spec.ts`만 한 번 요청했으며 기록 시점에 실행 중입니다. 별도의 추가 시험은 실행하지 않았습니다.

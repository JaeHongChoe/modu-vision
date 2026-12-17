# 인수 검토를 위한 방어 시험 (2026-12-14)

고객 IT 검토가 요구하는 일곱 영역(인증과 세션, 경로×역할과 프로젝트 간 식별자, 입력, 송신, 백업·복원·업그레이드, 나쁜 날, 공급망과 구성)을 회귀 시험으로 만들고, 시험이 드러낸 결함을 고쳤다. 시험은 시험이 직접 띄운 루프백 인스턴스와 자기 임시 폴더만 쓴다. 원본 출력은 개발 서버의 개발 폴더 `captures/sec-1/`에 있고 저장소에는 넣지 않았다.

## 읽는 법

- 모든 행은 시험 하나와 변이 하나를 가진다. 변이는 그 행이 지키는 가드를 제품 코드에서 지운 것이다. 변이를 적용한 상태에서 해당 시험이 실패하는 것을 직접 보았고, 변이 이름과 결과는 맨 아래 「변이 기록」에 있다. 구현을 읽고 확인했다는 행이나 함수 위치만 적은 행은 없다.
- 심각도는 critical, high, medium, low다. 결함이 없던 확인은 "없음"이다. 수정 열은 이 브랜치의 커밋이다.
- 고장 주입 시험(SIGKILL, 디스크 가득, 파일 크기 한도)은 시드를 기록한다. 같은 시드로 다시 실행하면 같은 절단 지점을 쓴다.

## 이번 검토에서 찾고 고친 결함

| 결함 | 심각도 | 수정 | 시험 |
|---|---|---|---|
| 분류 판정마다 Grad-CAM이 모델과 계산 그래프를 프로세스 수명 동안 붙잡음. 개발 서버에서 24장 폴더 검사 한 번에 약 2 GB, 라인 요청 한 건에 약 85 MB가 늘었고, 50배 부하 측정 중 프로세스가 강제 종료됨 | high | `af373f2b` | `test_acceptance_memory.py` |
| EPS 등 허용하지 않은 형식을 내용으로 판별해 디코딩함. EPS는 Ghostscript를 실행 | high | `8df59f9b` | `test_acceptance_input.py` |
| 백업에 TLS 개인 키, 메일·SSO 비밀 파일, 도우미 키, 웹훅 서명 키가 들어감 | high | `f32e83ae` | `test_acceptance_backup.py` |
| 가져온 가중치와 서버의 일부 경로가 체크포인트 전체를 언피클(코드 실행 가능) | high | `13b6cd93`, `f2057caf` | `test_acceptance_model_import.py` |
| 경로×역할 시험이 팀 수신기 자신의 경로(도우미 20개)만 돌아 프로젝트 경로를 하나도 확인하지 않음 | high(시험 공백) | `9ce4c908` | `test_acceptance_route_matrix.py` |
| 사진 한 장 저장·삭제·제외·되돌리기가 파일을 옮긴 뒤 카탈로그를 커밋. 그 사이 정전이면 기록이 없는 파일을 가리킴 | medium | `87229c1a`, `2886eef9` | `test_acceptance_kill_label.py`, `test_acceptance_kill_exclude.py` |
| 두 사람이 고칠 수 있는 사진의 이름표 저장이 리비전 없이 마지막 저장을 채택 | medium | `87229c1a` | `test_acceptance_conflicts.py` |
| 중단된 복원이 표시 없이 남아 서버가 반쯤 복원된 폴더로 시작할 수 있음 | medium | `f32e83ae` | `test_acceptance_kill_restore.py` |
| 시계가 뒤로 가면 세션, 표본 검사 기한, 경보·라인 시스템 재전송이 멈춤 | medium | `769c6755` | `test_acceptance_clock.py` |
| 샌드박스 유닛이 데이터·검사 폴더에 쓰지 못함(systemd 249 사용자 관리자에서 확인) | medium | `d19f2e40` | `test_acceptance_service_sandbox.py` |
| 이전 작업의 본문 읽기가 선언된 본문 전체를 메모리에 30초 안에 받음. 약 50 Mbit/s보다 느린 회선에서 200 MiB 가져오기 묶음이 408로 실패 | medium | `e7b1aac5` | `test_acceptance_body_admission.py` |
| 쓰기 도중 디스크가 차면 507 대신 내부 오류 500 | low | `23867124` | `test_acceptance_disk_faults.py` |
| 관리자의 가져오기가 업로드 영수증을 쓰다 디스크가 차면, 없는 할당 임대를 반납하다 500(관리자는 할당에 묶이지 않아 임대가 없음). 디스크 가득 사전 실행 60회 중 5회 | low | `c420faff` | `test_acceptance_disk_faults.py::test_an_administrators_import_that_finds_the_disk_full_is_refused_with_the_free_space_message` |
| 디스크가 가득 차면 WAL 모드 SQLite(작업 원장)는 `SQLITE_FULL`이 아니라 "disk I/O error"로 실패해, 지정·폴더 검사·검토 확정이 507 대신 500(일부는 본문이 JSON이 아님). 운영 디스크 가득 실행 40회 중 8회 | low | `e17e0be5` | `test_acceptance_disk_faults.py::test_a_sqlite_io_error_on_a_full_volume_is_refused_with_the_free_space_message` |
| 변경 요청마다 수신기가 먼저 세션을 연장하는데, 디스크가 가득 차면 이 쓰기가 코어의 507 처리 전에 실패해 500. 운영 디스크 가득 실행 40회 중 1회 | low | `b65dbf82` | `test_acceptance_disk_faults.py::test_a_change_from_a_session_that_cannot_be_extended_on_a_full_disk_still_gets_an_answer` |
| 이 브랜치의 본문 임시 파일(`e7b1aac5`)이 임시 폴더가 가득 차면 500. 자체 재검토에서 발견 | low | `c420faff` | `test_acceptance_body_admission.py::test_a_body_that_finds_no_room_in_the_temporary_folder_is_refused_as_a_full_disk` |
| 학습 작업자가 끝나는 바로 그 순간에 서버가 시작되면, 끝나는 중인 프로세스(작업자 표시가 든 환경을 이미 내려놓았고 아직 좀비가 아님)를 생존 여부 "알 수 없음"으로 한 번 읽고, 다시 보지 않고 장치 예약을 "불확실"로 묶음. 이후 학습은 관리자가 예약을 풀 때까지 기다림. 만든 시험에서만 재현했고 정전 시험에서는 관찰하지 못함. 처음에는 정전 사전 실행의 위반 6회를 이 원인으로 적었으나 틀렸다. 그 위반은 하네스의 재시작이 제품의 시작 절차를 돌리지 않아 생긴 시험 쪽 결함이었다(아래 「정전」, `a28e8d6f`) | low | `4d061735` | `test_acceptance_worker_exit.py` |
| 이 브랜치의 검사 목록 성능 수정(`ce139bce`)이 검사마다 프로젝트를 다시 불러오지 않으려고 작업자를 바로 시작하면서, 단일 검사 조회가 하던 식별자 형식 검사를 빠뜨림. 원장에 검사 식별자 형식이 아닌 이름이 있으면 그 폴더를 열고 작업자를 시작함. 자체 재검토에서 발견 | low | `b5f7eacc` | `test_acceptance_inspection_ids.py` |
| 라인 요청마다 라인 키를 한 SQLite 저장소에서 확인하고 사용 횟수를 세는데, 서버가 바쁠 때 200건이 한꺼번에 오면 일부가 잠금 대기(10초)를 넘겨 본문 없는 서버 오류 500을 받음(전체 백엔드 시험과 함께 돈 동시 요청 시험에서 200건 중 7건). 이제 같은 경우 키를 확인하지 않고 아무것도 기록하지 않은 채 다른 거절과 같은 429 "잠시 뒤 다시 시도"로 답함 | medium | `4bce6a17` | `test_acceptance_line_key_busy.py`, `test_acceptance_line_burst.py` |
| 이 브랜치의 백업 정리 복사본(`f32e83ae`)이 저장소 규칙(저널 방식 전환은 `sqlite_wal.py` 도우미로만)을 어기고 직접 저널 방식을 바꿈. 동작은 같음. 전체 백엔드 시험(`test_sqlite_wal.py`)에서 발견 | low | `8c171a09` | `test_sqlite_wal.py::test_no_store_sets_a_journal_mode_except_through_the_helper` |
| 이 브랜치가 이름표 저장에 리비전을 요구한 뒤(`87229c1a`), 현장 학습 화면의 제안 이름표 확정·되돌리기(`CandidateReview.tsx`)가 리비전 없이 사진을 옮겨 409 `revision_required`로 실패함. 서버의 거절은 의도한 것이고, 화면이 읽은 리비전을 보내야 함. 화면 파일은 고치지 않았다(「코디네이터용」에 정확한 변경). HTTP 브라우저 시험 `e2e-http/field.spec.ts:50`에서 발견. 그 변경을 임시 사본에 적용하면 현장 시험 세 개가 모두 통과 | medium | 열림(화면 변경 필요) | `web/e2e-http/field.spec.ts` |
| 홈·운영 상태·관리자 요약이 폴더 검사마다 작업 원장을 조회하고, 홈이 검사마다 모델 이름 파일을 다시 읽고, 검사 목록이 검사마다 프로젝트를 다시 불러옴 | low(성능) | `ce139bce` | `test_acceptance_load.py`, 아래 「부하」 |

## 1. 인증과 세션

| 확인 | 시험 | 결과 | 심각도 | 수정 | 변이 |
|---|---|---|---|---|---|
| 로그인 차단 | `test_team_server.py::test_expiry_and_throttle` | 계정별 10회 실패 후 15분 차단 | 없음 |  | lockout |
| 비밀번호 규칙 | `test_team_account_security.py::test_password_rules` | 길이·반복·연속·아이디·흔한 목록 거절 | 없음 |  | password-rules |
| 세션 고정 | `test_team_server.py::test_login_rotates_session_and_disable_revokes_access` | 로그인마다 새 토큰 | 없음 |  | session-fixation |
| 쿠키 플래그 | `test_acceptance_auth.py::test_the_session_cookie_is_bound_and_dies_with_every_way_a_session_ends` | `__Host-` 세션 쿠키 Secure·HttpOnly·SameSite=Strict·Path=/·Domain 없음, CSRF 쿠키는 HttpOnly 아님 | 없음 |  | cookie-flags |
| 로그아웃 | 같은 시험 | 복사한 쿠키도 즉시 401 | 없음 |  | logout |
| 모든 곳에서 로그아웃 | 같은 시험 | 다른 세션과 그 복사본 401 | 없음 |  | (logout와 같은 삭제문) |
| 비밀번호 변경 | 같은 시험 | 현재 세션 유지, 다른 세션 401 | 없음 |  | password-change-ends-others |
| 관리자 재설정 | 같은 시험 | 모든 세션 401 | 없음 |  | reset-ends-sessions |
| 관리자 비활성화 | 같은 시험 | 세션 401, 로그인 거절. 세션 삭제와 인증 확인 두 겹 | 없음 |  | disabled-ends-sessions-both(두 겹을 함께 지움. 한 겹만 지우면 다른 겹이 막아 통과) |
| CSRF | 같은 시험, `test_v2_hardening_contract.py::test_v2_browser_route_table_rejects_missing_csrf` | 쿠키만으로 쓰기 불가 | 없음 |  | csrf |
| SSO state·브라우저 결합 | `test_acceptance_sso.py`, `test_team_sso.py::test_the_sign_in_returns_only_to_the_browser_that_started_it`, `test_team_sso_attacks.py::test_another_persons_state_or_code_cannot_be_injected` | 피해자 브라우저가 자기 로그인을 진행 중일 때 공격자의 콜백을 열어도 거절 | 없음 |  | sso-state-browser(새 시험 전에는 기존 두 시험이 이 변이를 놓쳤다) |
| SSO nonce | `test_team_sso_attacks.py::test_nonce_and_subject` | 거절 | 없음 |  | sso-nonce |
| SSO 돌아갈 주소 | `test_team_sso_attacks.py::test_return_paths_stay_on_this_server`, `test_team_sso.py::test_cancel_and_unsafe_return_paths` | 이 서버 경로만 | 없음 |  | sso-redirect |
| 디렉터리에서 중지된 사용자 | `test_team_sso.py::test_disabled_accounts_and_members_cannot_unlink_others` | 로그인 거절 | 없음 |  | sso-disabled-user |
| 최초 관리자 경합 | `test_acceptance_auth.py::test_sixteen_simultaneous_first_administrators_leave_exactly_one` | 16개 프로세스 동시 실행, 정확히 하나 | 없음 |  | first-admin-race |
| 짧은 본문 | `test_acceptance_admission.py::test_a_declared_length_larger_than_the_body_cannot_stall_the_listener` | 400 | 없음(이전 작업 `06a82025`) |  | short-body |
| 본문 임시 파일과 디스크 가득 | `test_acceptance_body_admission.py::test_a_body_that_finds_no_room_in_the_temporary_folder_is_refused_as_a_full_disk` | 507 `disk_nearly_full`, 다음 요청 정상 | low | `c420faff` | spool-full |
| 디스크 가득과 세션 연장 | `test_acceptance_disk_faults.py::test_a_change_from_a_session_that_cannot_be_extended_on_a_full_disk_still_gets_an_answer` | 연장을 건너뛰고(세션은 더 일찍 끝날 뿐 늦게 끝나지 않음) 요청에 응답 | low | `b65dbf82` | session-touch-full |
| 느린 대형 본문 | `test_acceptance_body_admission.py::test_a_large_body_over_a_slow_line_arrives_and_a_stalled_one_is_cut_off` | 48 MiB를 48초에 걸쳐 받아들임, 멈춘 본문 408, 메모리 정점 16 MiB 미만 | medium | `e7b1aac5` | body-deadline, body-spool |

## 2. 인가: 경로×역할과 프로젝트 간 식별자

| 확인 | 시험 | 결과 | 심각도 | 수정 | 변이 |
|---|---|---|---|---|---|
| 모든 경로가 정책 행을 가짐 | `test_acceptance_route_matrix.py::test_every_mounted_v2_route_names_a_policy` | 두 수신기의 v2 경로 261개(팀 수신기 자신의 도우미 경로 20개, 코어로 넘기는 경로 241개) 모두 규칙 보유 | 없음 |  | route-policy-row |
| 역할별 거절 | `…::test_every_role_is_refused_where_the_policy_excludes_it` | 담당자·팀원·라벨러·검사자·보기 전용이 프로젝트 쓰기 경로 118개를 호출(역할마다 새 프로젝트, 프로젝트 삭제는 마지막). 정책이 제외한 역할은 모두 403, 허용한 역할은 403 없음. 라인 추론은 어느 세션에도 401(라인 키 전용) | high(시험 공백) | `9ce4c908` | role-check(수정 전에는 통과했다) |
| 익명 | `…::test_anonymous_is_refused_before_any_handler` | v2 경로 261개와 계정 경로 모두 401, 웹소켓 미마운트 | 없음 |  | anonymous-get |
| 코어의 다른 경로 | `…::test_the_cores_other_routes_are_not_served_by_the_team_listener` | 코어가 데스크톱용으로 마운트한 /api/v2 밖의 경로(정책 행과 팀 역할이 없음)를 관리자가 팀 수신기로 호출. 어느 것도 코어 처리기에 닿지 않음(404/405) | 없음 |  | core-forward-v2-only |
| 라인 키 | `…::test_a_line_key_reaches_only_its_own_infer` | 발급 프로젝트의 추론만 통과, 그 밖의 모든 경로와 다른 프로젝트는 키 없음과 같은 401 | 없음 |  | line-key-project, line-key-route |
| 프로젝트 간 식별자 | `test_acceptance_object_ids.py::test_identifiers_of_one_project_are_missing_identifiers_in_another` | 식별자 13종(cls, decision_id, delivery_id, jid, job_id, kid, label, model_id, photo_id, pid, ref, run_id, snapshot_id)을 담은 경로 105개를 B 경로에 A의 식별자로 호출. 발급한 적 없는 식별자와 상태·코드가 같다. 본문에 식별자를 받는 경로 8개도 같다. 관리자와 B만 관리하는 구성원 두 번, A는 그대로 | 없음 |  | job-scope |
| 검사 목록의 실행 식별자 | `test_acceptance_inspection_ids.py::test_an_inspection_whose_ledger_name_is_not_a_run_identifier_is_never_opened` | 원장의 이름이 검사 식별자 형식이 아니면 폴더를 열지도 작업자를 시작하지도 않음 | low | `b5f7eacc` | inspection-list-id |
| 사용자 기록 | `test_acceptance_object_scope.py::test_a_user_record_is_not_readable_by_its_subject` | `/me`에 해시·솔트·토큰 없음 | 없음 |  | me-fields |
| 도우미 권한 | `test_acceptance_outbound.py::test_the_assistant_acts_with_the_callers_authority_only` | A의 보기 전용이고 B에 역할이 없는 구성원의 도우미가 B 읽기와 A 쓰기·삭제·학습을 시도. 모두 403/404, A 변화 없음 | 없음 |  | assistant-authority |

## 3. 입력

| 확인 | 시험 | 결과 | 심각도 | 수정 | 변이 |
|---|---|---|---|---|---|
| 허용 형식만 디코딩 | `test_acceptance_input.py::test_the_content_decides_the_format_and_only_accepted_formats_are_decoded`, `…::test_a_line_request_with_a_disguised_format_is_held_without_decoding_it` | 확장자를 속인 EPS·GIF 등은 가져오기에서 `unsupported_format`으로 건너뜀, 라인은 재검 | high | `8df59f9b` | format-allowlist |
| 손상된 파일 | `…::test_malformed_files_of_every_accepted_format_are_skipped_and_the_listener_keeps_serving` | PNG·JPEG·BMP·TIFF·WebP 손상본 건너뜀, 수신기 계속 응답 | 없음 |  | malformed-decode |
| 거대 해상도 | `…::test_a_photo_declaring_huge_dimensions_is_refused_before_its_pixels_are_decoded` | 픽셀을 풀기 전에 거절 | 없음 |  | bomb-catch |
| 작은 파일 10만 개 | `…::test_one_request_with_a_hundred_thousand_tiny_files_is_refused_at_once` | 한 요청을 즉시 거절 | 없음 |  | max-files |
| 제어 문자·경로 문법 | `…::test_control_characters_and_path_syntax_in_a_name_refuse_the_request` | 거절 | 없음 |  | control-characters, path-syntax |
| 마크업·수식 이름 | `…::test_markup_and_formulas_in_names_are_data_in_routes_and_text_in_reports`, `test_acceptance_admission.py::test_formula_cells_are_text_in_every_spreadsheet_writer`, `…::test_a_name_with_markup_is_text_in_an_html_report` | 데이터 경로는 문자열 그대로, HTML 보고서는 이스케이프, 표 셀은 텍스트 | 없음(수식 처리는 이전 작업 `06a82025`) |  | html-escape, formula |
| 메일 제목 | `test_acceptance_admission.py::test_a_project_name_cannot_break_out_of_a_mail_header` | 개행이 헤더를 만들지 못함 | 없음 |  | mail-header |
| 요청 크기 | `test_team_server.py::test_script_and_request_limits` | 256 MiB·계정 8 KiB 초과 413 | 없음 |  | upload-limit |
| 아카이브 | `test_acceptance_input.py::test_an_oversized_or_deeply_nested_archive_is_refused_and_leaves_nothing_behind` | 압축 폭탄·선언 크기 초과·깊은 경로·중첩 ZIP을 각각 자기 검사로 거절, 남는 것 없음 | 없음 |  | archive-ratio, archive-total, archive-type, archive-staging. archive-understated는 통과: CPython zipfile이 선언 크기에서 읽기를 멈추고 CRC로 거절해 제품의 두 번째 계수기에 닿지 않는다 |
| 예약 이름·보이지 않는 문자 | `…::test_reserved_device_names_and_invisible_characters_are_kept_as_data` | 데이터로 보존(소유자 결정) | 없음 |  | 해당 없음(거절하지 않는 정책의 시험) |

## 4. 송신

| 확인 | 시험 | 결과 | 심각도 | 수정 | 변이 |
|---|---|---|---|---|---|
| 금지 대상 | `test_acceptance_outbound.py::test_destinations_that_are_refused_or_need_the_allow_list` | 루프백, ::1, 169.254.169.254, fe80::1, 0.0.0.0, 멀티캐스트, 자기 주소, IPv4 매핑·6to4·Teredo는 허용 목록에 있어도 거절. 10/8, 192.168/16, 100.64/10, fd00::/8은 허용 목록이 있어야 함 | 없음 |  | dest-forbidden, dest-allowlist |
| 두 번째 DNS 응답 | `…::test_a_name_that_resolves_elsewhere_at_delivery_is_refused_before_any_connection` | 전달 시 루프백으로 바뀐 이름은 연결 전에 거절 | 없음 |  | dest-recheck |
| 확인한 주소로 연결 | `…::test_a_delivery_connects_to_the_address_it_checked` | 조회 한 번, 그 숫자 주소로 연결, SNI·인증서 확인·Host 헤더 유지 | 없음 |  | dest-pinned |
| 리다이렉트 | `…::test_a_redirect_is_not_followed_and_counts_as_a_failed_delivery` | 따라가지 않고 실패한 전달로 기록 | 없음 |  | redirect |
| 메일 릴레이 | `…::test_mail_goes_only_to_the_installed_relay` | 화면 요청은 릴레이를 바꿀 수 없음(422), 설치된 릴레이로만 연결 | 없음 |  | mail-relay-fields |
| 읽기·로그의 비밀 | `…::test_no_read_route_or_log_line_holds_a_secret_after_every_settings_route` | 라인 키, 서명 키, 도우미 키, 임시·재설정·본인 비밀번호, 메일 비밀번호 파일 내용이 두 수신기의 모든 GET 응답, DEBUG 로그, 표준 출력, 데이터 폴더의 로그 파일 어디에도 없음 | 없음 |  | secret-in-log, secret-in-read |

## 5. 백업·복원·업그레이드

| 확인 | 시험 | 결과 | 심각도 | 수정 | 변이 |
|---|---|---|---|---|---|
| 백업에 비밀 없음 | `test_acceptance_backup.py::test_a_backup_holds_no_secret_the_server_keeps` | 심어 둔 비밀 9종이 어떤 아카이브 멤버의 어떤 바이트에도 없음 | high | `f32e83ae` | backup-scrub |
| 복원 후 시작 | `…::test_a_restored_installation_starts_and_asks_for_the_secrets_it_did_not_carry` | 계정·프로젝트 유지, 빠진 비밀을 요구 | 없음 |  | backup-scrub |
| 버전·외부·위험 항목 | `…::test_a_hostile_or_foreign_archive_is_refused_and_writes_nothing_outside` (12가지) | 새·옛 형식, 외부 tar, ZIP, 빈 파일, 바깥·절대 심볼릭 링크, 하드 링크, 장치 노드, FIFO, 절대·상위 경로를 거절. 바깥에 쓰지 않고 새 폴더 제거 | 없음 |  | backup-version, archive-members |
| 변조 | `…::test_a_tampered_archive_is_refused` | 거절 | 없음 |  | (archive-members와 같은 검사 경로) |
| 중단된 복원 | `test_acceptance_kill_restore.py` 시드 20261216 | 200지점(쓰기 경계 105, 시간 95), 200회 절단, 위반 0(새 폴더 없음 13, 미완료 표시 187). 이전 설치는 항상 사용 가능, 새 폴더는 미완료 표시. 끝까지 간 복원은 끊지 않은 보정 회차가 검사한다 | medium | `f32e83ae` | restore-marker |
| 중단된 백업 | `test_acceptance_kill_backup.py` 시드 20261219 | 200지점(쓰기 경계 40 전부, 시간 160), 177회 절단·23회 완료, 위반 0. 최종 이름의 아카이브는 항상 복원되고, 끊긴 백업의 임시 파일은 다음 백업이 지움 | medium | `f32e83ae` | backup-stale |

## 6. 나쁜 날

### 정전(SIGKILL)

각 회차는 별도 프로세스로 제품을 띄우고, 쓰기 경계(쓰기용 열기, 이름 바꾸기, 삭제, SQLite 문과 커밋) 직전 또는 시드로 정한 시각에 SIGKILL로 끊은 뒤, 남은 것으로 다시 시작해 마지막으로 응답한 상태와 모든 기록을 비교한다.

재시작은 서비스 시작과 같다. 수신기의 시작 절차(중단된 학습·가져오기·검사의 복구)가 돌고, 끊긴 프로세스의 종료 절차는 돌지 않는다. 처음 하네스는 시험 클라이언트만 만들어 시작 절차가 돌지 않았다. 그 상태의 학습 전체 실행에서 229회 중 6회가 위반으로 나왔다. 끝난 학습을 서버가 마무리하는 중에 끊으면, 작업자가 끝나며 남긴 "종료 미확인" 표시가 장치 예약에 남고 이를 정리할 복구가 돌지 않아 다음 학습이 계속 기다렸다. 같은 절단 지점 네 곳을 시작 절차와 함께 다시 돌리자 모두 통과했다(회차당 약 11초, 전에는 300초 대기 끝에 실패). 실제 서비스는 시작 절차를 돌리므로 제품 결함이 아니다. 아래 표와 「디스크 가득과 파일 크기 한도」 표는 모두 고친 하네스(`a28e8d6f`)로 다시 돈 결과다. 백업·복원 검사는 폴더에 서비스를 한 번 시작하고 멈춘다.

학습과 운영 시나리오는 회차마다 모델을 학습하거나 모델로 검사하므로 전체 크기가 몇 시간이다. 정기 시험 묶음은 같은 시드로 짧은 표본(쓰기 경계 8곳과 무작위 시각 4번)을 돌려 위반이 없는지만 보고, `MV_FAULT_FULL=1`이 아래 표의 크기와 횟수 단언으로 돈다. 아래 표의 학습·운영 행은 그 전체 실행이다. 변이 확인은 `MV_FAULT_STOP_FIRST=1`로 첫 위반에서 멈춘다.

회차마다 작업 폴더를 준비 상태로 되돌릴 때, 어느 회차도 건드리지 않은 파일은 그대로 둔다(같은 inode, 같은 변경 시각). 정전도 쓰지 않은 파일은 건드리지 않기 때문이다. 처음에는 준비본을 통째로 복사했는데, 제품이 학습이 끝난 모델을 재시작 뒤 알아보는 지문에 학습 사진의 변경 시각이 들어 있어 운영 시나리오의 모델이 모든 회차에서 끝나지 않은 모델로 읽혔다. 디스크 가득 방식에서는 모델이 학습한 사진 폴더를 tmpfs 사본 위에 실제 폴더로 겹쳐 올린다. 운영 시나리오의 검사는 중단된 검사가 재시작 뒤 이어서 끝난 다음에 결정 기록을 읽는다. 처음 짧은 표본에서 본 "결정 기록 0건"은 이어서 쓰는 중인 기록을 너무 일찍 읽은 시험 쪽 오류였다. 보존한 회차의 데이터에는 기록 네 건이 모두 있었다.

| 작업 | 시험 | 시드 | 지점 | 절단 | 완료 | 위반 | 변이 |
|---|---|---|---|---|---|---|---|
| 가져오기 | `test_acceptance_kill_import.py` | 20261215 | 222(경계 172, 시간 50) | 216 | 6 | 0 | import-recover |
| 이름표 저장·이동·삭제 | `test_acceptance_kill_label.py` | 20261214 | 428(경계 378, 시간 50) | 405 | 23 | 0 | move-journal, delete-defer, revision-required |
| 제외·되돌리기 | `test_acceptance_kill_exclude.py` | 20261225 | 357(경계 307, 시간 50) | 328 | 29 | 0 | exclude-journal, restore-recover |
| 학습 | `test_acceptance_kill_training.py` | 20261217 | 350(경계 1,492곳 중 300, 시간 50) | 343 | 7 | 0 | training-recover, training-journal-recover |
| 지정·폴더 검사·검토 확정 | `test_acceptance_kill_operation.py` | 20261218 | 450(경계 1,159곳 중 400, 시간 50) | 408 | 42 | 0 | operation-record |
| 백업 | `test_acceptance_kill_backup.py` | 20261219 | 200(경계 40, 시간 160) | 177 | 23 | 0 | backup-stale |
| 복원 | `test_acceptance_kill_restore.py` | 20261216 | 200(경계 105, 시간 95) | 200 | 0 | 0 | restore-marker |

### 디스크 가득과 파일 크기 한도

`test_acceptance_disk_faults.py`. 같은 시나리오를 두 방식으로 다시 돈다. full은 회차의 작업 폴더를 tmpfs로 덮고 수신기가 시작한 뒤 남은 공간을 시드로 정한 바이트로 줄인다(ENOSPC, 학습 작업자 포함). 제품의 여유 공간 예약(256 MiB~5 GiB)이 먼저 모든 쓰기를 507로 거절하므로, 회차는 예약을 0으로 보고해 검사를 통과한 뒤 공간이 바닥나게 한다. 예약을 둔 채로 돌린 사전 실행에서는 모든 회차가 쓰기 전에 `disk_nearly_full`로 거절되었다. fsize는 RLIMIT_FSIZE로 파일 오프셋을 제한한다(EFBIG, 4 KiB부터 약 110 MiB까지 1.3배 간격 40단계 중 시드로 선택. 학습은 재개용 상태 파일 하나가 약 171 MiB라 약 520 MiB까지 46단계). 이 상황에서 요청은 507이 아니라 일반 오류 500으로 끝난다. 파일 크기 한도는 디스크 부족이 아니므로 같은 문구를 쓰지 않았고, 기록이 어긋나지 않는지만 본다. 정기 시험 묶음에서 학습·운영의 full은 볼륨 크기 측정만으로 수십 번 학습하므로 건너뛰고 fsize는 6회 표본만 돈다. `MV_FAULT_FULL=1`이 아래 표의 크기로 돈다. 실패 직후 공간을 돌려주고 같은 프로세스가 화면 읽기에 응답해야 하며, 다시 시작한 뒤 시나리오의 검사가 통과해야 한다. full의 재시작과 검사는 그 볼륨 위에서 한다. 회차가 시작한 프로세스를 끊은 뒤 같은 마운트 이름공간에서 새 인터프리터로 서버를 띄운다. 복사본에서 검사하면 회차 중 학습한 모델이 모두 "끝났지만 판정하지 못함"으로 나왔다(40회 중 13회). 학습 사진의 변경 시각이 복사로 바뀌기 때문이다(위 「정전」의 설명과 같은 이유). 디스크가 가득 찬 동안에는 작업 상태와 검사 상태 읽기도 507로 답한다. 상태 읽기가 끝난 작업의 결과를 기록하고(작업), 원장을 WAL로 열기 때문이다(검사). 회차는 이 응답을 거절로 세고, 학습 경우는 공간이 돌아온 뒤 같은 읽기가 끝 상태에 이르는지 확인한다. 같은 상황에서 학습 곡선 기록은 상태 읽기마다 ENOSPC 추적을 로그에 한 번씩 남긴다(사전 실행 한 회차에 432줄). 기록은 어긋나지 않지만 로그가 불어난다. low로 남겨 두었다.

| 작업 | 방식 | 시드 | 지점 | 실패 | 완료 | 위반 |
|---|---|---|---|---|---|---|
| 가져오기 | full | 20261220 | 60 | 48(모두 507) | 12 | 0 |
| 가져오기 | fsize | 20261221 | 60 | 24 | 36 | 0 |
| 이름표 저장·이동·삭제 | full | 20261221 | 60 | 35(모두 507) | 25 | 0 |
| 이름표 저장·이동·삭제 | fsize | 20261222 | 60 | 26 | 34 | 0 |
| 백업(명령) | full | 20261224 | 60 | 46(명령이 오류로 끝남) | 14 | 0 |
| 백업(명령) | fsize | 20261225 | 60 | 15 | 45 | 0 |
| 학습(체크포인트 포함) | full | 20261222 | 40 | 27(상태 읽기 507 22, 학습이 실패로 끝남 5) | 13 | 0 |
| 학습(체크포인트 포함) | fsize | 20261223 | 40 | 33(요청 500 13, 학습이 실패로 끝남 20) | 7 | 0 |
| 지정·폴더 검사·검토 확정 | full | 20261223 | 40 | 33(요청 507 19, 상태 읽기 507 5, 검사가 실패로 끝남 9) | 7 | 0 |
| 지정·폴더 검사·검토 확정 | fsize | 20261224 | 40 | 18(요청 500 15, 검사가 실패로 끝남 3) | 22 | 0 |

위 표는 고친 하네스(`a28e8d6f`)로 다시 돈 결과다. 13개 시험 통과, 3,216초. 모든 행의 수가 시작 절차 없이 돌았던 앞선 실행과 같다. 시드가 같아 같은 한도에서 실패했고, 달라진 것은 재시작 뒤 검사가 시작 절차와 함께 돈 점이다. 위반은 두 실행 모두 0이다.

### 그 밖의 나쁜 날

| 확인 | 시험 | 결과 | 심각도 | 수정 | 변이 |
|---|---|---|---|---|---|
| 학습 중 GPU 상실 | `test_acceptance_gpu_loss.py::test_gpu_lost_mid_training_fails_the_run_with_the_device_as_cause_and_frees_it` | 학습 실패, 원인 장치, 장치 해제 | 없음 |  | gpu-training-cause |
| 검사 중 GPU 상실 | `…::test_gpu_lost_mid_inspection_judges_no_photo_from_a_failed_pass` | 실패한 판정으로 합격 처리된 사진 없음 | 없음 |  | gpu-inspection-hold |
| 시계 점프(세션) | `test_acceptance_clock.py::test_a_session_ends_when_the_clock_jumps_past_its_limit_or_back_behind_its_last_use` | 앞뒤 모두 세션 종료 | medium | `769c6755` | session-clock |
| 시계 점프(표본 검사 기한) | `…::test_a_sample_check_deadline_is_overdue_when_the_clock_jumps_either_way` | 앞뒤 모두 기한 초과로 표시 | medium | `769c6755` | audit-clock |
| 시계 점프(라인 시스템 재전송) | `…::test_a_failed_delivery_to_the_line_system_is_retried_after_the_clock_jumps_either_way` | 재전송 | medium | `769c6755` | outbox-clock |
| 시계 점프(경보 재시도) | `…::test_an_alert_retry_round_is_not_held_back_by_a_clock_that_went_back` | 재시도 | medium | `769c6755` | round-clock |
| 쓰기 도중 디스크 가득 | `test_acceptance_disk_faults.py::test_an_administrators_import_that_finds_the_disk_full_is_refused_with_the_free_space_message` | 507 `disk_nearly_full`, 카탈로그 변경 없음 | low | `23867124` | disk-full-507 |
| 관리자 가져오기와 할당 임대 | 같은 시험 | 임대가 없는 관리자의 가져오기도 507로 끝나고 서버 오류 없음 | low | `c420faff` | receiving-lease |
| 끝나는 순간의 학습 작업자 | `test_acceptance_worker_exit.py::test_a_worker_that_reads_as_unknown_for_a_moment_is_recovered_as_exited` | 잠시 "알 수 없음"으로 읽힌 작업자를 다시 보아 끝난 것으로 복구하고 장치 예약을 풂 | low | `4d061735` | worker-exit-recheck |
| 가득 찬 디스크의 SQLite I/O 오류 | `test_acceptance_disk_faults.py::test_a_sqlite_io_error_on_a_full_volume_is_refused_with_the_free_space_message` | 데이터 볼륨이 여유 공간 예약(최소 1 MiB) 아래이면 507 `disk_nearly_full`. 여유가 있으면 전처럼 서버 오류로 올림 | low | `e17e0be5` | sqlite-ioerr-full |
| 학습 중 라인 요청 200건 동시 | `test_acceptance_line_burst.py` | 실제 루프백 소켓. 두 번 실행에서 판정 120(재검 120 / 재검 92·불합격 28), 429 80, 결정 기록 120. 모든 응답과 기록이 일치하고 서버 오류·유실 없음. 학습은 요청이 시작될 때 진행 중이었고 끝난 뒤에도 진행 중 | medium | `4bce6a17` | line-record |
| 라인 키 저장소 잠김 | `test_acceptance_line_key_busy.py` | 잠금 대기를 넘긴 키 확인은 429와 정식 문구, 다음 요청은 정상 처리. 다른 저장소 오류(I/O 오류, 표 잠금)는 그대로 서버 오류 | medium | `4bce6a17` | line-key-busy |
| 검사 정책 | `test_acceptance_inspection_policy.py` | 실패·미채점·보류 합격 후보가 합격이 되지 않음 | 없음 |  | policy-failed |
| 동시 편집 | `test_acceptance_conflicts.py` | 리비전 없는 저장 409, 옛 리비전 저장 거절, 첫 값 유지 | medium | `87229c1a` | revision-required |
| 장시간 운영 메모리 | `test_acceptance_memory.py` | 분류 판정 뒤 모델이 메모리에 남지 않음. 수정 후 같은 측정에서 RSS가 판정 30회 동안 1,005 MiB로 평탄 | high | `af373f2b` | gradcam-cycle |

## 7. 공급망과 구성

OSV 일괄 조회(2026-12-14)는 잠긴 버전만 묻는다. 결과 원본은 `captures/sec-1/osv-result.json`.

| 확인 | 시험 | 결과 | 심각도 | 수정 | 변이 |
|---|---|---|---|---|---|
| 백엔드 Python 잠금(89개, `build/ci/requirements-ubuntu-py313-cpu.lock`) | OSV 조회 | torch 2.9.1 외 0건. certifi 2026.11.20 0건 | 없음 |  | 해당 없음(조회) |
| torch 2.9.1(백엔드 환경) | OSV 조회 | 다섯 항목 중 둘은 같은 CVE다. 아래 상세 | medium | `13b6cd93`, `f2057caf` | model-import-format, weights-only, exporter-weights-only |
| 엔진 환경 torch 2.14.0 | OSV 조회 | 0건 | 없음 |  | 해당 없음 |
| 웹 잠금(react-router 7.18.7, minimatch 11.0.10, vite 8.4.0) | OSV 조회 | 0건 | 없음 |  | 해당 없음 |
| 루트 데스크톱 패키징(tar 7.5.24, minimatch 10.2.6·9.0.9) | OSV 조회 | tar 22건, minimatch 각 2건(수정판 11.0.1·11.0.8). `app-builder-lib`, `node-gyp`의 개발 의존성으로 팀 서버에 실리지 않음 | low |  | 해당 없음 |
| 가중치 가져오기는 safetensors만 | `test_acceptance_model_import.py::test_weight_import_refuses_everything_but_safetensors` | `.pt`, `.pth`, `.bin`, 피클, 이름만 바꾼 파일 거절 | high | `13b6cd93` | model-import-format |
| 서버의 체크포인트 읽기 | `…::test_inference_reads_a_checkpoint_without_running_code_planted_in_it`, `…::test_export_and_benchmark_read_a_checkpoint_without_running_code_planted_in_it`, `…::test_no_server_route_unpickles_a_checkpoint` | 심어 둔 객체가 실행되지 않고 거절. 백엔드 전체에서 `weights_only=False`는 아래 한 곳뿐 | high | `13b6cd93`, `f2057caf` | weights-only, exporter-weights-only |
| 서비스 유닛 샌드박스 | `test_acceptance_service_unit.py` | 보호 설정이 파일에 있음 | 없음(이전 작업 `68def858`) |  | unit-sandbox-line |
| 샌드박스에서 실제 쓰기 | `test_acceptance_service_sandbox.py` | 설치기가 데이터 폴더와 검사 루트만 쓰기 가능하게 하고, 그 설정으로 띄운 서비스가 데이터 폴더에만 씀 | medium | `d19f2e40` | unit-rw |

torch 2.9.1 권고의 적용 여부:

- CVE-2026-24747(GHSA-63cw-57p8-fm3p, PYSEC-2026-2286은 같은 항목): `weights_only=True` 언피클러가 조작된 체크포인트로 메모리를 손상시키거나 코드를 실행할 수 있다. 2.10.0에서 수정. 백엔드는 자기가 쓴 체크포인트(`best_model.pt` 등)를 이 방식으로 읽으므로 해당한다. 외부 파일은 이 경로로 들어오지 않는다: 가중치 가져오기는 safetensors만 받고 내용을 확인하며, 복원은 서버에서 관리자가 실행하는 명령이고 외부 아카이브를 거절한다. 남는 노출은 데이터 폴더에 쓸 수 있는 사람이 모델 폴더의 파일을 바꾸는 경우다.
- CVE-2025-3000(jit.script, 2.13.0에서 수정): `backend/engine/exporter.py`가 trace에 실패했을 때만 제품 자신의 모델 클래스에 `torch.jit.script`를 쓴다. 입력이 외부에서 오지 않는다.
- CVE-2025-3001(lstm_cell): 제품이 호출하지 않는다.
- CVE-2026-4538(pt2 불러오기, 2.10.0까지): 제품이 pt2 파일을 불러오지 않는다.
- 남은 `weights_only=False`: `backend/engine/getitune_fit.py`가 엔진 환경(torch 2.14.0, 격리된 `-I` 하위 프로세스)에서 방금 자기 작업 폴더에 쓴 Lightning 체크포인트를 safetensors로 바꾸려고 읽는다. 시험의 예외 목록에 이유와 함께 적었다.

certifi: 권고 GHSA-6q48-6c7w-9gw2는 2026.10.18에서 수정되었다. 모든 잠금이 2026.11.20을 고정하므로 해당하지 않고 잠금을 옮길 필요가 없다. 이전 원장의 "certifi 2건"과 "torch 5건"은 잘못 세었다.

systemd: 249의 사용자 관리자는 `PrivateUsers=yes` 없이는 `ProtectSystem=strict`를 적용하지 않는다(개발 서버에서 확인). 유닛은 `ReadWritePaths`에 데이터 폴더와 검사 루트를 두고, 설치기가 실제로 그렇게 렌더링하는지를 위 시험이 확인한다.

## 부하: 1배·10배·50배

`test_acceptance_load.py`. 1배는 연습 프로젝트 크기(사진 24장, 운영 모델, 폴더 검사 1회, 라인 결정 24건)이고 10배·50배는 모든 부분을 곱한다(추가 프로젝트 포함). 홈, 프로젝트, 사진, 학습, 모델, 검사, 결정, 운영 화면이 부르는 GET 32개를 팀 수신기로 호출해 예열 1회 뒤 5회의 중앙값과 최댓값을 잰다. 원본은 `captures/sec-1/load-before.json`, `load-after.json`.

측정 조건: 전(`load-before.json`)은 서버 부하 평균 7~10에서, 후(`load-after.json`)는 다른 고장 주입 실행과 겹쳐 부하 평균 약 23에서 쟀다. 1배·10배의 후 값은 고치지 않은 경로까지 고르게 느린데, 그 부하 때문이다. 50배에서는 고치지 않은 경로가 전후 7% 안에서 같다(`/api/v2/projects` 62.9→63.0 ms). 그래서 비교에는 50배 열을 쓴다. 단위는 ms, 값은 중앙값이다.

고친 경로의 50배 중앙값: 운영 상태 35.4→17.6(−50%), 홈 228.1→129.0(−43%), 관리자 요약 93.8→71.1(−24%), 검사 목록 66.6→55.6(−17%).

고친 내용(`ce139bce`):
- 운영 상태 수집은 실행 사양에 감시가 없는 폴더 검사에서 작업 원장을 열지 않는다.
- 홈은 모델 이름을 모델마다 한 번만 읽는다.
- 검사 목록은 검사마다 프로젝트를 다시 불러오고 준비 폴더를 복구하던 일을 요청당 한 번으로 줄였다.

데이터 생성은 전 22.7/167.9/893.0초, 최대 RSS는 1,017/1,314/1,738 MiB였다. Grad-CAM 수정(`af373f2b`) 전에는 같은 생성이 7,204 MiB와 51,671 MiB까지 늘었고 50배는 강제 종료되었다. 남은 가장 느린 경로는 홈(129 ms)과 디스크 사용량(105 ms, 이번에 고치지 않음)이다.

| 경로 | 1배 전→후 | 10배 전→후 | 50배 전→후 | 50배 최댓값 전→후 |
|---|---:|---:|---:|---:|
| `/api/v2/home` (고침) | 7.4 → 10.8 | 40.4 → 57.3 | 228.1 → 129.0 | 234.5 → 134.4 |
| `/api/v2/server/disk-usage` | 5.9 → 9.2 | 24.4 → 44.0 | 98.2 → 105.1 | 99.5 → 106.5 |
| `/api/v2/server/admin-summary` (고침) | 7.9 → 11.0 | 24.8 → 21.9 | 93.8 → 71.1 | 94.3 → 83.0 |
| `{p}/inspections` (고침) | 5.9 → 7.9 | 18.7 → 29.3 | 66.6 → 55.6 | 70.3 → 60.7 |
| `/api/v2/projects` | 4.1 → 7.1 | 21.3 → 28.4 | 62.9 → 63.0 | 63.3 → 64.4 |
| `/api/v2/projects?filter=active` | 4.1 → 8.2 | 17.7 → 21.1 | 62.1 → 63.0 | 64.1 → 64.5 |
| `{p}/operations-status` (고침) | 8.0 → 12.1 | 13.6 → 18.8 | 35.4 → 17.6 | 37.0 → 18.3 |
| `{p}/models/{model}/designation-preview` | 11.0 → 17.5 | 18.0 → 32.3 | 35.1 → 34.6 | 42.3 → 34.8 |
| `{p}/review` | 7.6 → 16.0 | 9.3 → 17.5 | 25.1 → 25.5 | 25.7 → 26.4 |
| `{p}` | 6.0 → 11.1 | 12.3 → 12.1 | 19.1 → 19.5 | 21.4 → 20.7 |
| `{p}/models/{model}/results` | 7.4 → 10.4 | 13.1 → 18.5 | 18.5 → 19.8 | 19.3 → 20.2 |
| `{p}/training/catalogue` | 8.1 → 11.2 | 11.8 → 19.8 | 17.7 → 17.3 | 18.7 → 20.4 |
| `{p}/trainings` | 6.9 → 12.4 | 9.1 → 17.4 | 15.1 → 16.3 | 15.2 → 20.2 |
| `{p}/models/{model}/evaluation-charts` | 7.5 → 11.8 | 11.9 → 15.2 | 13.2 → 14.5 | 14.8 → 17.8 |
| `{p}/training/estimate?speed=fast` | 5.3 → 10.6 | 8.6 → 12.9 | 9.8 → 11.0 | 10.3 → 11.9 |
| `{p}/models` | 5.1 → 8.4 | 8.6 → 13.7 | 9.8 → 11.2 | 10.6 → 13.8 |
| `{p}/designations` | 5.6 → 7.8 | 6.9 → 13.3 | 9.1 → 9.2 | 9.3 → 12.5 |
| `{p}/jobs/{model}` | 6.2 → 11.5 | 6.7 → 9.7 | 8.3 → 8.6 | 9.0 → 9.4 |
| `{p}/decisions?limit=50` | 7.7 → 10.3 | 9.6 → 16.8 | 7.7 → 7.6 | 8.7 → 7.7 |
| `{p}/inspections/{run}/photos?verdict=REVIEW&limit=50` | 6.8 → 10.7 | 6.0 → 11.2 | 6.2 → 6.1 | 6.4 → 6.2 |
| `{p}/photos?limit=100&label=NG` | 4.9 → 6.2 | 7.1 → 9.2 | 6.1 → 5.9 | 6.2 → 5.9 |
| `{p}/photos?limit=100` | 4.7 → 6.6 | 7.6 → 9.0 | 6.0 → 6.1 | 8.7 → 6.3 |
| `{p}/inspections/{run}/photos?limit=50` | 7.7 → 9.0 | 6.7 → 13.5 | 6.0 → 6.3 | 6.1 → 6.4 |
| `{p}/inspections/{run}` | 6.0 → 11.5 | 6.0 → 12.6 | 5.8 → 6.4 | 6.8 → 6.9 |
| `{p}/alert-mail` | 4.6 → 7.6 | 8.0 → 11.3 | 5.3 → 4.9 | 5.3 → 5.1 |
| `{p}/review/field-settings` | 4.7 → 6.5 | 5.5 → 9.9 | 4.8 → 4.9 | 4.8 → 5.1 |
| `{p}/inspection-folders` | 4.6 → 10.6 | 5.8 → 10.0 | 4.5 → 4.5 | 4.7 → 4.7 |
| `{p}/photos/counts` | 4.6 → 7.5 | 4.7 → 8.6 | 4.4 → 4.5 | 4.6 → 5.0 |
| `{p}/photos/{photo}/thumbnail` | 5.1 → 8.3 | 4.7 → 6.5 | 4.4 → 4.3 | 4.5 → 4.6 |
| `/api/v2/server/queue` | 4.0 → 6.0 | 5.0 → 6.1 | 4.1 → 4.3 | 4.7 → 5.1 |
| `/api/v2/capabilities` | 3.1 → 4.1 | 4.3 → 6.1 | 3.1 → 3.6 | 3.3 → 3.7 |
| `/api/v2/server/member-allowances` | 2.7 → 3.8 | 3.1 → 5.7 | 2.8 → 2.7 | 2.8 → 2.8 |

## 변이 기록

`captures/sec-1/mutrows-next.py`가 각 변이를 적용하고 지정한 시험을 `-x`로 실행한 뒤 파일을 되돌린다. 고장 주입 시험은 `MV_FAULT_STOP_FIRST=1`로 첫 위반에서 멈춘다. 결과는 `captures/sec-1/mutations-final2.jsonl`(84개, 커밋 `b5f7eacc`, 고친 하네스)과 `captures/sec-1/mutations-line.jsonl`(커밋 `4bce6a17`. 새 변이 line-key-busy와, 백업 복사본을 고친 뒤 다시 돌린 backup-scrub·archive-members)이다. 표는 변이마다 마지막 결과다. "실패"가 기대한 결과다. 85개 중 84개가 실패했다. 통과한 하나(archive-understated)는 위 「입력」에 적은 대로 CPython zipfile이 같은 경우를 먼저 거절하기 때문이다. 앞선 실행에서 통과했던 학습 작업자 일지 복구만 지운 변이(training-journal-recover)는 시작 절차를 돌리는 하네스에서 실패한다. 앞선 통과는 재시작이 복구를 돌리지 않던 하네스 탓이었다.

| 변이 | 지운 가드(파일) | 시험 | 결과 |
|---|---|---|---|
| lockout | `backend/engine/shared_accounts.py` | `test_team_server.py::test_expiry_and_throttle` | 실패(1 failed, 10.7 s) |
| password-rules | `backend/password_policy.py` | `test_team_account_security.py::test_password_rules` | 실패(1 failed, 0.5 s) |
| session-fixation | `backend/engine/shared_accounts.py` | `test_team_server.py::test_login_rotates_session_and_disable_revokes_access` | 실패(1 failed, 9.6 s) |
| cookie-flags | `backend/team_server.py` | `test_acceptance_auth.py::test_the_session_cookie_is_bound_and_dies_with_every_way_a_session_ends` | 실패(1 failed, 9.4 s) |
| logout | `backend/engine/shared_accounts.py` | `test_acceptance_auth.py::test_the_session_cookie_is_bound_and_dies_with_every_way_a_session_ends` | 실패(1 failed, 9.7 s) |
| password-change-ends-others | `backend/engine/shared_accounts.py` | `test_acceptance_auth.py::test_the_session_cookie_is_bound_and_dies_with_every_way_a_session_ends` | 실패(1 failed, 10.3 s) |
| reset-ends-sessions | `backend/engine/shared_accounts.py` | `test_acceptance_auth.py::test_the_session_cookie_is_bound_and_dies_with_every_way_a_session_ends` | 실패(1 failed, 10.6 s) |
| disabled-ends-sessions-both | `backend/engine/shared_accounts.py` | `test_acceptance_auth.py::test_the_session_cookie_is_bound_and_dies_with_every_way_a_session_ends` | 실패(1 failed, 10.4 s) |
| csrf | `backend/engine/shared_accounts.py` | `test_v2_hardening_contract.py::test_v2_browser_route_table_rejects_missing_csrf`<br>`test_acceptance_auth.py::test_the_session_cookie_is_bound_and_dies_with_every_way_a_session_ends` | 실패(1 failed, 14.2 s) |
| sso-state-browser | `backend/team_sso.py` | `test_team_sso.py::test_the_sign_in_returns_only_to_the_browser_that_started_it`<br>`test_team_sso_attacks.py::test_another_persons_state_or_code_cannot_be_injected`<br>`test_acceptance_sso.py::test_a_callback_from_another_browsers_attempt_is_refused_while_this_browser_has_its_own` | 실패(1 failed, 22.1 s) |
| sso-nonce | `backend/team_sso.py` | `test_team_sso_attacks.py::test_nonce_and_subject` | 실패(1 failed, 0.5 s) |
| sso-redirect | `backend/team_sso.py` | `test_team_sso_attacks.py::test_return_paths_stay_on_this_server`<br>`test_team_sso.py::test_cancel_and_unsafe_return_paths` | 실패(1 failed, 0.5 s) |
| sso-disabled-user | `backend/team_sso.py` | `test_team_sso.py::test_disabled_accounts_and_members_cannot_unlink_others` | 실패(1 failed, 10.7 s) |
| first-admin-race | `backend/engine/shared_accounts.py` | `test_acceptance_auth.py::test_sixteen_simultaneous_first_administrators_leave_exactly_one` | 실패(1 failed, 2.2 s) |
| short-body | `backend/team_server.py` | `test_acceptance_admission.py::test_a_declared_length_larger_than_the_body_cannot_stall_the_listener` | 실패(1 failed, 9.7 s) |
| route-policy-row | `backend/api/v2/access.py` | `test_acceptance_route_matrix.py::test_every_mounted_v2_route_names_a_policy` | 실패(1 failed, 11.1 s) |
| role-check | `backend/api/v2/access.py` | `test_acceptance_route_matrix.py::test_every_role_is_refused_where_the_policy_excludes_it` | 실패(1 failed, 26.3 s) |
| anonymous-get | `backend/team_server.py` | `test_acceptance_route_matrix.py::test_anonymous_is_refused_before_any_handler` | 실패(1 failed, 9.8 s) |
| line-key-project | `backend/api/v2/line_keys.py` | `test_acceptance_route_matrix.py::test_a_line_key_reaches_only_its_own_infer` | 실패(1 failed, 12.5 s) |
| core-forward-v2-only | `backend/team_server.py` | `test_acceptance_route_matrix.py::test_the_cores_other_routes_are_not_served_by_the_team_listener` | 실패(1 failed, 10.4 s) |
| line-key-route | `backend/team_server.py` | `test_acceptance_route_matrix.py::test_a_line_key_reaches_only_its_own_infer` | 실패(1 failed, 11.8 s) |
| job-scope | `backend/api/v2/store.py` | `test_acceptance_object_ids.py` | 실패(1 failed, 21.9 s) |
| me-fields | `backend/engine/shared_accounts.py` | `test_acceptance_object_scope.py::test_a_user_record_is_not_readable_by_its_subject` | 실패(1 failed, 10.3 s) |
| control-characters | `backend/api/v2/store.py` | `test_acceptance_input.py::test_control_characters_and_path_syntax_in_a_name_refuse_the_request` | 실패(1 failed, 12.0 s) |
| path-syntax | `backend/api/v2/store.py` | `test_acceptance_input.py::test_control_characters_and_path_syntax_in_a_name_refuse_the_request` | 실패(1 failed, 17.0 s) |
| format-allowlist | `backend/api/v2/original_input.py` | `test_acceptance_input.py::test_the_content_decides_the_format_and_only_accepted_formats_are_decoded`<br>`test_acceptance_input.py::test_a_line_request_with_a_disguised_format_is_held_without_decoding_it` | 실패(1 failed, 10.1 s) |
| malformed-decode | `backend/api/v2/routes.py` | `test_acceptance_input.py::test_malformed_files_of_every_accepted_format_are_skipped_and_the_listener_keeps_serving` | 실패(1 failed, 10.4 s) |
| bomb-catch | `backend/api/v2/routes.py` | `test_acceptance_input.py::test_a_photo_declaring_huge_dimensions_is_refused_before_its_pixels_are_decoded` | 실패(1 failed, 11.4 s) |
| max-files | `backend/api/v2/routes.py` | `test_acceptance_input.py::test_one_request_with_a_hundred_thousand_tiny_files_is_refused_at_once` | 실패(1 failed, 39.2 s) |
| html-escape | `backend/api/v2/report_files.py` | `test_acceptance_input.py::test_markup_and_formulas_in_names_are_data_in_routes_and_text_in_reports`<br>`test_acceptance_admission.py::test_a_name_with_markup_is_text_in_an_html_report` | 실패(1 failed, 18.6 s) |
| formula | `backend/api/v2/report_files.py` | `test_acceptance_input.py::test_markup_and_formulas_in_names_are_data_in_routes_and_text_in_reports`<br>`test_acceptance_admission.py::test_formula_cells_are_text_in_every_spreadsheet_writer` | 실패(1 failed, 18.3 s) |
| mail-header | `backend/api/v2/alert_mail.py` | `test_acceptance_admission.py::test_a_project_name_cannot_break_out_of_a_mail_header` | 실패(1 failed, 5.2 s) |
| upload-limit | `backend/team_server.py` | `test_team_server.py::test_script_and_request_limits` | 실패(1 failed, 9.3 s) |
| archive-ratio | `backend/engine/dataset_archive_input.py` | `test_acceptance_input.py::test_an_oversized_or_deeply_nested_archive_is_refused_and_leaves_nothing_behind` | 실패(1 failed, 2.4 s) |
| archive-total | `backend/engine/dataset_archive_input.py` | `test_acceptance_input.py::test_an_oversized_or_deeply_nested_archive_is_refused_and_leaves_nothing_behind` | 실패(1 failed, 2.3 s) |
| archive-type | `backend/engine/dataset_archive_input.py` | `test_acceptance_input.py::test_an_oversized_or_deeply_nested_archive_is_refused_and_leaves_nothing_behind` | 실패(1 failed, 2.3 s) |
| archive-understated | `backend/engine/dataset_archive_input.py` | `test_acceptance_input.py::test_an_oversized_or_deeply_nested_archive_is_refused_and_leaves_nothing_behind` | **통과**(2.1 s) |
| archive-staging | `backend/engine/dataset_archive_input.py` | `test_acceptance_input.py::test_an_oversized_or_deeply_nested_archive_is_refused_and_leaves_nothing_behind` | 실패(1 failed, 2.1 s) |
| dest-forbidden | `backend/webhook_transport.py` | `test_acceptance_outbound.py::test_destinations_that_are_refused_or_need_the_allow_list` | 실패(1 failed, 0.5 s) |
| dest-allowlist | `backend/webhook_transport.py` | `test_acceptance_outbound.py::test_destinations_that_are_refused_or_need_the_allow_list` | 실패(1 failed, 0.5 s) |
| dest-recheck | `backend/webhook_transport.py` | `test_acceptance_outbound.py::test_a_name_that_resolves_elsewhere_at_delivery_is_refused_before_any_connection` | 실패(1 failed, 0.5 s) |
| dest-pinned | `backend/webhook_transport.py` | `test_acceptance_outbound.py::test_a_delivery_connects_to_the_address_it_checked` | 실패(1 failed, 0.4 s) |
| redirect | `backend/webhook_transport.py` | `test_acceptance_outbound.py::test_a_redirect_is_not_followed_and_counts_as_a_failed_delivery` | 실패(1 failed, 0.5 s) |
| mail-relay-fields | `backend/api/v2/alert_mail.py` | `test_acceptance_outbound.py::test_mail_goes_only_to_the_installed_relay` | 실패(1 failed, 10.5 s) |
| secret-in-log | `backend/api/v2/line_keys.py` | `test_acceptance_outbound.py::test_no_read_route_or_log_line_holds_a_secret_after_every_settings_route` | 실패(1 failed, 14.8 s) |
| secret-in-read | `backend/api/v2/decision_records.py` | `test_acceptance_outbound.py::test_no_read_route_or_log_line_holds_a_secret_after_every_settings_route` | 실패(1 failed, 15.1 s) |
| assistant-authority | `backend/assistant/api.py` | `test_acceptance_outbound.py::test_the_assistant_acts_with_the_callers_authority_only` | 실패(1 failed, 15.8 s) |
| backup-version | `backend/team_restore.py` | `test_acceptance_backup.py::test_a_hostile_or_foreign_archive_is_refused_and_writes_nothing_outside` | 실패(1 failed, 4.5 s) |
| gpu-training-cause | `backend/api/v2/training_history.py` | `test_acceptance_gpu_loss.py::test_gpu_lost_mid_training_fails_the_run_with_the_device_as_cause_and_frees_it` | 실패(1 failed, 11.3 s) |
| gpu-inspection-hold | `backend/api/v2/inspection.py` | `test_acceptance_gpu_loss.py::test_gpu_lost_mid_inspection_judges_no_photo_from_a_failed_pass` | 실패(1 failed, 14.2 s) |
| policy-failed | `backend/api/v2/inspection.py` | `test_acceptance_inspection_policy.py` | 실패(1 failed, 4.6 s) |
| line-record | `backend/api/v2/line_inference.py` | `test_acceptance_line_burst.py` | 실패(1 failed, 28.0 s) |
| model-import-format | `backend/engine/training_workspace.py` | `test_acceptance_model_import.py::test_weight_import_refuses_everything_but_safetensors` | 실패(1 failed, 2.5 s) |
| weights-only | `backend/engine/trainer.py` | `test_acceptance_model_import.py::test_inference_reads_a_checkpoint_without_running_code_planted_in_it` | 실패(1 failed, 2.5 s) |
| unit-sandbox-line | `deploy/modu-team.service` | `test_acceptance_service_unit.py` | 실패(1 failed, 0.2 s) |
| move-journal | `backend/api/v2/moves.py` | `test_acceptance_kill_label.py` | 실패(1 failed, 43.6 s) |
| delete-defer | `backend/api/v2/moves.py` | `test_acceptance_kill_label.py` | 실패(1 failed, 400.3 s) |
| import-recover | `backend/api/v2/routes.py` | `test_acceptance_kill_import.py` | 실패(1 failed, 51.7 s) |
| training-recover | `backend/engine/local_training_worker.py` | `test_acceptance_kill_training.py` | 실패(1 failed, 548.2 s) |
| training-journal-recover | `backend/engine/local_training_worker.py` | `test_acceptance_kill_training.py` | 실패(1 failed, 563.1 s) |
| worker-exit-recheck | `backend/engine/local_training_worker.py` | `test_acceptance_worker_exit.py` | 실패(1 failed, 6.0 s) |
| operation-record | `backend/api/v2/inspection.py` | `test_acceptance_kill_operation.py` | 실패(1 failed, 41.8 s) |
| exclude-journal | `backend/api/v2/moves.py` | `test_acceptance_kill_exclude.py` | 실패(1 failed, 69.8 s) |
| restore-recover | `backend/api/v2/moves.py` | `test_acceptance_kill_exclude.py` | 실패(1 failed, 259.9 s) |
| revision-required | `backend/api/v2/routes.py` | `test_acceptance_conflicts.py` | 실패(1 failed, 12.6 s) |
| backup-scrub | `backend/team_restore.py` | `test_acceptance_backup.py::test_a_backup_holds_no_secret_the_server_keeps` | 실패(1 failed, 14.4 s) |
| archive-members | `backend/team_restore.py` | `test_acceptance_backup.py::test_a_hostile_or_foreign_archive_is_refused_and_writes_nothing_outside` | 실패(1 failed, 7.7 s) |
| restore-marker | `backend/team_restore.py` | `test_acceptance_kill_restore.py` | 실패(1 failed, 22.7 s) |
| backup-stale | `backend/team_restore.py` | `test_acceptance_kill_backup.py` | 실패(1 failed, 47.1 s) |
| session-clock | `backend/engine/shared_accounts.py` | `test_acceptance_clock.py::test_a_session_ends_when_the_clock_jumps_past_its_limit_or_back_behind_its_last_use` | 실패(1 failed, 6.4 s) |
| audit-clock | `backend/api/v2/field_evidence.py` | `test_acceptance_clock.py::test_a_sample_check_deadline_is_overdue_when_the_clock_jumps_either_way` | 실패(1 failed, 5.4 s) |
| outbox-clock | `backend/api/v2/decision_records.py` | `test_acceptance_clock.py::test_a_failed_delivery_to_the_line_system_is_retried_after_the_clock_jumps_either_way` | 실패(1 failed, 5.5 s) |
| round-clock | `backend/api/v2/alert_mail.py`, `backend/api/v2/decision_records.py` | `test_acceptance_clock.py::test_an_alert_retry_round_is_not_held_back_by_a_clock_that_went_back` | 실패(1 failed, 5.2 s) |
| unit-rw | `deploy/modu-team.service` | `test_acceptance_service_sandbox.py` | 실패(1 failed, 0.2 s) |
| exporter-weights-only | `backend/engine/exporter.py` | `test_acceptance_model_import.py::test_export_and_benchmark_read_a_checkpoint_without_running_code_planted_in_it` | 실패(1 failed, 3.5 s) |
| gradcam-cycle | `backend/engine/classification/gradcam.py` | `test_acceptance_memory.py` | 실패(1 failed, 3.2 s) |
| body-spool | `backend/team_server.py` | `test_acceptance_body_admission.py::test_a_large_body_over_a_slow_line_arrives_and_a_stalled_one_is_cut_off` | 실패(1 failed, 11.6 s) |
| body-deadline | `backend/team_server.py` | `test_acceptance_body_admission.py::test_a_large_body_over_a_slow_line_arrives_and_a_stalled_one_is_cut_off` | 실패(1 failed, 11.7 s) |
| disk-full-507 | `backend/api/v2/errors.py` | `test_acceptance_disk_faults.py::test_an_administrators_import_that_finds_the_disk_full_is_refused_with_the_free_space_message` | 실패(1 failed, 11.6 s) |
| receiving-lease | `backend/api/v2/receiving.py` | `test_acceptance_disk_faults.py::test_an_administrators_import_that_finds_the_disk_full_is_refused_with_the_free_space_message` | 실패(1 failed, 13.3 s) |
| sqlite-ioerr-full | `backend/api/v2/errors.py` | `test_acceptance_disk_faults.py::test_a_sqlite_io_error_on_a_full_volume_is_refused_with_the_free_space_message` | 실패(1 failed, 12.2 s) |
| session-touch-full | `backend/engine/shared_accounts.py` | `test_acceptance_disk_faults.py::test_a_change_from_a_session_that_cannot_be_extended_on_a_full_disk_still_gets_an_answer` | 실패(1 failed, 11.3 s) |
| spool-full | `backend/team_server.py` | `test_acceptance_body_admission.py::test_a_body_that_finds_no_room_in_the_temporary_folder_is_refused_as_a_full_disk` | 실패(1 failed, 11.4 s) |
| inspection-list-id | `backend/api/v2/inspection.py` | `test_acceptance_inspection_ids.py` | 실패(1 failed, 9.0 s) |
| line-key-busy | `backend/team_server.py` | `test_acceptance_line_key_busy.py` | 실패(1 failed, 12.9 s) |

## 자체 재검토

이 브랜치의 제품 변경을 커밋마다 다시 읽고, 가드를 약하게 하거나 새 실패 경로를 만든 곳이 있는지 보았다.

- `ce139bce`(부하): 검사 목록이 단일 검사 조회의 식별자 형식 검사를 빠뜨렸다. `b5f7eacc`에서 되살렸다(위 결함 표, 변이 inspection-list-id). 홈의 모델 이름 재사용은 한 요청 안에서만 쓴다. 운영 상태가 감시 여부를 원장보다 먼저 읽는 것은 감시 여부가 바뀌지 않는 값이라 결과가 같다.
- `e17e0be5`: SQLite I/O 오류를 507로 답하는 것은 v2 경로에서, 데이터 볼륨이 여유 공간 예약(최소 1 MiB) 아래일 때뿐이다. 여유가 있으면 전처럼 서버 오류로 올라간다(시험의 두 번째 단언). 용량을 읽지 못한 경로는 가득 찬 것으로 보지 않는다.
- `b65dbf82`: 세션 연장을 건너뛰는 것은 `SQLITE_FULL`이거나, 계정 저장소 볼륨의 여유가 1 MiB 아래일 때의 I/O 오류뿐이다. 세션은 더 일찍 끝날 수는 있어도 늦게 끝나지는 않는다. 다른 오류는 전처럼 올라간다.
- `4d061735`: 다시 보는 시간은 연결된 감시가 이미 쓰는 한도와 같고, 끝까지 "알 수 없음"이면 전처럼 예약을 지킨다. 결함 표의 처음 설명(정전 시험에서 관찰)은 틀려서 고쳐 적었다. 시험 파일의 설명도 고쳤다(`b5f7eacc`).
- 하네스: 재시작이 시작 절차를 돌리지 않던 결함을 `a28e8d6f`에서 고치고, 정전·디스크 가득 표를 모두 다시 돌렸다(위 「정전」).
- 최종 전체 백엔드 시험이 두 가지를 더 찾았다. `f32e83ae`의 백업 정리 복사본이 저널 방식을 직접 바꿔 저장소 규칙 시험이 실패했다(`8c171a09`에서 도우미로 옮김, 동작 같음). 동시 라인 요청 시험은 서버가 바쁠 때 라인 키 저장소 잠김으로 500을 받았다(`4bce6a17`에서 429로 답함). 같은 시험은 긴 학습이 요청보다 먼저 끝나면 "진행 중" 단언에서 실패할 수 있었다. 학습 사진을 세 배로 늘리고, 요청 시작 때 진행 중이어야 하며 끝난 뒤에는 진행 중이거나 요청 시작 뒤에 완료로 끝났어야 한다고 바꿨다(`158c15fc`). 판정·기록·거절에 대한 단언은 그대로다.
- 최종 HTTP 브라우저 시험은 `87229c1a`의 리비전 요구가 현장 학습 화면의 제안 이름표 확정을 막는다는 것을 찾았다. 서버 쪽 거절은 맞고 화면이 리비전을 보내야 하므로, 화면은 고치지 않고 한 줄 변경을 「코디네이터용」에 적었다. 시험 코드의 직접 저장 한 곳은 리비전을 보내도록 고쳤다(`a3692b53`).
- 앞선 수정(`87229c1a`, `2886eef9`, `f32e83ae`, `769c6755`, `d19f2e40`, `e7b1aac5`, `23867124`, `c420faff`, `13b6cd93`, `f2057caf`, `8df59f9b`, `af373f2b`)은 첫 재검토에서 읽었다. 그때 `e7b1aac5`의 본문 임시 파일 결함을 찾아 `c420faff`에서 고쳤다. 각 가드는 아래 변이 기록이 최종 커밋에서 다시 확인한다.

## 이전 작업 검증

이전 작업(커밋 `06a82025`부터 `6f2c8c83`까지)은 기존 시험 파일을 하나도 고치지 않았고 새 시험 파일만 더했다. 제품 변경은 수식 셀 처리 통합(앞 공백 뒤의 `= + - @`까지 막아 기존보다 넓음), 메일 제목 정리, 본문 읽기다. 본문 읽기는 가드를 약하게 하지 않았지만 큰 본문을 메모리에 담고 30초 한도로 끊어 대형 가져오기를 막았다. `e7b1aac5`에서 고쳤다. 경로×역할 시험은 통과했지만 아무 프로젝트 경로도 확인하지 않았다. `9ce4c908`에서 고쳤다.

이 브랜치가 기존 시험을 고친 곳은 `87229c1a` 한 커밋이다. 이름표 저장에 리비전이 필요해져서, 저장을 보내는 기존 시험 열 개(`test_api_v2.py`, `test_api_v2_upload_controls.py`, `test_assistant_product_journeys.py`, `test_label_quality.py`, `test_project_roles.py`, `test_review_claims.py`, `test_v2_model_manifests.py`, `test_v2_photo_work.py`, `test_v2_training_options.py`, `test_acceptance_conflicts.py`)가 읽은 리비전을 함께 보내도록 바꿨다. 기대 상태 코드나 값을 바꾼 단언은 없다. `test_acceptance_conflicts.py`는 리비전 없는 저장이 409라는 단언으로 바뀌었다(이전에는 마지막 저장 채택을 기록). 브라우저 시험 중에는 `e2e-http/field.spec.ts`가 API로 직접 이름표를 저장하는 한 곳을 같은 방식으로 바꿨다(`a3692b53`, 사진 목록에서 읽은 리비전을 보냄). `e2e-http/data-readiness.spec.ts`는 이미 리비전을 보내고 있었다. 이 리비전 요구 이후 HTTP 브라우저 시험을 처음 돌린 것이 이번 최종 실행이다.

## 코디네이터용

- 결과 화면의 "오판 수정"은 어댑터(`web/src/api/http/index.ts`의 `resolveWrongPhoto`)가 결과 응답에 이미 있는 사진 리비전을 함께 보내도록 고쳤다. 화면 파일은 고치지 않았다. 화면이 해야 할 일: 이 동작이 `revision_conflict` 또는 `revision_required`(409)로 실패하면 용어집 문구(`messages.ts`의 `server.byCode`에 추가한 `revision_required` 포함)를 보여 주고 결과 목록을 다시 불러온다. 지금은 오류 문구만 보이고 목록은 옛 상태로 남는다.
- 현장 학습 화면의 제안 이름표 확정·되돌리기가 리비전 없이 사진을 옮겨 409 `revision_required`로 실패한다(위 결함 표). 필요한 변경은 `web/src/screens/field/CandidateReview.tsx`의 `decide`에서 `move.mutate({ ids: [photo.id], target }, …)`를 `move.mutate({ ids: [photo.id], target, revisions: { [photo.id]: photo.revision ?? 0 } }, …)`로 바꾸는 한 줄이다. 실패하면(`revision_conflict`, `revision_required`) 용어집 문구를 보여 주고 `['fieldPending', id]`를 다시 읽는다. 이 한 줄을 임시 사본에 적용하고 `e2e-http/field.spec.ts`를 돌리면 세 시험이 모두 통과했다. 다른 화면의 이름표 저장(분류 보드의 이동, 결과 화면의 오판 수정, 검출·분할 편집기)은 이미 리비전을 보낸다.
- 가져오기에서 건너뛴 사진의 새 사유 `unsupported_format`은 `messages.ts`의 `server.skipReason`에 있다. 화면은 기존 건너뜀 목록에 그대로 보여 준다.
- 쓰기 도중 디스크가 차면 이제 507 `disk_nearly_full`이 온다. 화면은 기존 여유 공간 경고와 같은 문구를 보여 준다.
- 학습 상태 `uncertain_reservation`(작업자 종료를 확인하지 못해 장치 예약을 유지함)에 용어집 문구가 없다. 화면은 일반 대기 문구 "학습 준비로 대기 중입니다. 장치가 배정되면 바로 시작합니다."를 보여 주어, 관리자가 해야 할 일이 있다는 것을 알 수 없다. 필요한 것: `messages.ts`에 이 코드의 문구(예: "이전 학습의 종료를 확인하지 못해 장치 예약을 유지하고 있습니다. 관리자에게 문의하십시오.")와, 팀 수신기에서 관리자가 예약을 풀 수 있는 경로. 지금 해제 경로는 데스크톱용 `/reservations/confirm-release`뿐이고 팀 수신기는 이를 제공하지 않는다. 정전 시험에서는 이 상태가 남지 않는다(재시작의 복구가 끝난 작업자를 확인하고 예약을 푼다). 원격 작업자나 종료를 증명할 수 없는 작업자 때문에 이 상태가 되면 팀 화면에서는 풀 길이 없다.
- 마스크 편집기의 "버리기"는 복구본 삭제(`useMaskRecovery.ts`의 `discard`)를 기다리지 않고 알림을 닫는다. 그래서 HTTP 브라우저 시험 `e2e-http/editor-history.spec.ts:31`이 서버가 바쁠 때 71행에서 실패한다(「검증 횟수」, 이 브랜치 이전부터 있음). 사람이 1초 안에 다시 불러오지 않는 한 드러나지 않는다. 둘 중 하나가 필요하다. 시험이 다시 불러오기 전에 복구 저장소가 비기를 기다리거나, `discard`가 삭제를 마친 뒤 알림을 닫는다. 화면 파일과 그 시험은 고치지 않았다.
- 디스크가 가득 찬 동안 작업 상태와 검사 상태 읽기가 507을 돌려준다. 학습·검사 화면이 이 응답을 받으면 작업이 실패한 것으로 보이지 않고 계속 진행 중으로 남을 수 있다. 여유 공간 경고를 보여 주고 공간이 돌아오면 다시 읽어야 한다.

## 소유자 결정

- 백업은 웹훅 서명 키, 도우미 키, TLS 개인 키, 메일·SSO 비밀 파일을 싣지 않는다. 복원한 설치는 이 비밀을 다시 요구하고, 라인 시스템(MES)은 새 서명 키를 등록해야 한다.
- 백업 아카이브는 서명하지도 암호화하지도 않는다. 형식·멤버 검사와 변조 검사는 한다.
- 가중치 가져오기는 safetensors만 받는다. 데스크톱에서 `.pt` 가중치를 쓰던 사람은 변환해야 한다.
- torch를 2.10 이상으로 올리는 일(백엔드 환경). CPU·CUDA 추론과 학습 호환을 다시 확인해야 한다.
- 가져오기의 픽셀 상한은 Pillow의 1억 7,800만 화소뿐이다. 라인 스캔 카메라 사진 때문에 더 낮추지 않았다.
- Windows 예약 이름(CON 등)과 양방향 제어 문자가 든 사진 이름은 데이터로 보존한다.
- 셀프 서비스 비밀번호 재설정은 없다. 복구는 관리자 재설정이다.
- 루트 데스크톱 패키징의 tar·minimatch는 electron-builder가 정한 범위에 묶여 있다.
- 엔진의 검출·분할 학습이 자기 Lightning 체크포인트를 `weights_only=False`로 읽는 한 곳.
- 데이터 폴더를 백업·복원이 아닌 파일 복사(cp, rsync 등)로 옮기면 학습이 끝난 모델이 재시작 뒤 "학습 기록을 찾을 수 없습니다"로 실패 표시된다. 지문에 학습 사진의 절대 경로와 변경 시각이 들어가기 때문이다. 지원하는 이전 방법은 백업·복원이다(`test_team_relocation.py`가 새 경로로 옮긴 뒤 판정까지 확인). 지문에서 변경 시각을 빼면 학습 데이터 변경 감지가 약해지므로 바꾸지 않았다. 운영 문서에 적을지 결정이 필요하다.
- 불확실 예약을 팀 화면에서 관리자가 풀 수 있게 할지(위 「코디네이터용」).

## 검증 횟수

최종 실행은 마지막 코드 커밋 `a3692b53`에서 개발 서버의 깨끗한 체크아웃 하나로, 아래 순서대로 하나씩 돌렸다. 그 뒤의 커밋은 이 문서만 고친다. 각 브라우저 시험은 시작 전에 자기 포트가 비어 있는지 확인했다.

| 단계 | 결과 | 시간 |
|---|---|---:|
| 전체 백엔드 시험(8개 조각) | 7,703 passed, 66 skipped, 58 subtests passed, 1 failed | 2,907 s |
| 웹 형식 검사(`tsc --noEmit`) | 오류 0 | 9 s |
| 린트(`eslint --max-warnings 0`, `prettier --check`) | 통과 | 12 s |
| 웹 단위 시험 | 944 passed(파일 135개) | 4 s |
| 브라우저 시험(가짜 서버) | 376 passed, 53 skipped | 99 s |
| 브라우저 시험(실제 서버, HTTP) | 90 passed, 7 skipped, 2 failed | 2,347 s |
| 브라우저 시험(도우미) | 10 passed | 96 s |
| 브라우저 시험(팀 수신기) | 25 passed, 2 skipped | 96 s |

백엔드 조각별: 857 passed·16 skipped, 798·13, 783·53 subtests, 733·1, 2,034·8, 852·13·5 subtests·1 failed, 803·1, 843·14. 경로×역할 시험(`test_acceptance_route_matrix.py`)은 통과한 조각에 있다. 정전·디스크 가득 시험의 짧은 표본(기본 모드)도 이 실행에 들어 있다.

실패한 시험과 판단:

- `backend/tests/test_api_endpoints.py::TestDatasetRoutes::test_dataset_split`: 기존 결함이다. 이 시험은 같은 모듈의 앞선 시험이 만든 데이터셋을 쓴다. 조각으로 나누어 돌면 앞선 시험이 다른 조각에 가서 404가 된다. `a3692b53`에서 이 시험만 돌리면 3회 모두 실패하고, 파일 전체를 돌리면 26 passed다. 이 브랜치는 이 파일과 데이터셋 경로를 고치지 않았다. 같은 서버에서 돈 다른 브랜치의 전체 시험에서도 같은 실패가 났다.
- `e2e-http/field.spec.ts:50`(현장에서 제안된 이름표를 확인하고 … 사람이 지정합니다): 이 브랜치의 리비전 요구 때문이다. 화면 변경이 필요하다(위 결함 표, 「코디네이터용」). 변경을 임시 사본에 적용하면 통과한다.
- `e2e-http/editor-history.spec.ts:31`(저장하지 않은 마스크 획은 다시 불러온 뒤 복원하거나 버릴 수 있다): 기존 시점 결함이다. 71행에서, "버리기" 뒤에 다시 불러온 화면에 복구 알림이 남아 있었다(획 1개). 분기 기준 커밋 `3c38ae21`에서도 3회 모두 실패한다. `a3692b53`에서는 따로 돌린 6회 중 5회 실패했다. "버리기" 뒤 800 ms 기다리고 브라우저 복구 저장소를 읽은 다음 다시 불러오게 한 임시 사본은 3회 모두 통과했고, 그때 저장소는 비어 있었다. "버리기"가 복구본 삭제(IndexedDB)를 기다리지 않고 알림을 닫는데, 시험이 알림이 사라지자마자 다시 불러와서 삭제가 끝나기 전에 페이지를 떠나는 것으로 보인다. 이 브랜치는 이 시험과 마스크 편집 화면(`web/src/screens/data`)을 고치지 않았다. 사본 실행 기록은 「코디네이터용」.

예행 실행(`b5f7eacc`)과의 차이: 예행 실행의 백엔드 시험은 5개가 실패했다. 그중 `test_sqlite_wal.py::test_no_store_sets_a_journal_mode_except_through_the_helper`는 `8c171a09`에서, `test_acceptance_line_burst.py::test_two_hundred_line_requests_during_training_each_get_one_true_answer`는 `4bce6a17`과 `158c15fc`에서 고쳤다(위 결함 표). `test_operating_model.py::test_new_project_designates_nothing_implicitly_and_records_each_designation`과 `test_inspection_region.py::test_inspection_masks_the_model_input_and_sends_outside_findings_to_review`는 따로 돌리면 통과하고 최종 실행에서도 통과했다. 부하에 따른 기존 불안정으로 본다(앞의 것은 다른 브랜치의 같은 서버 실행에서도 실패). 예행 실행의 HTTP 브라우저 시험에서는 `field.spec.ts:50`만 실패했고 `editor-history.spec.ts:31`은 통과했다.

나머지 측정이 돈 커밋:

- 정전·디스크 가득 표(전체 모드): `a28e8d6f`. 그 뒤의 제품 변경 세 개는 이 표의 경로에서 동작을 바꾸지 않는다. `b5f7eacc`는 검사 목록의 식별자 형식 검사, `8c171a09`는 같은 PRAGMA를 도우미를 거쳐 부르는 것, `4bce6a17`은 라인 키 저장소가 잠긴 경우의 답이다.
- 변이 기록: 84개는 `b5f7eacc`. 그중 백업 복사본 코드를 고친 뒤의 backup-scrub·archive-members와 새 변이 line-key-busy는 `4bce6a17`에서 다시 돌렸다(합계 85개).
- 동시 라인 요청 시험(학습 중 200건): `158c15fc`에서 2회, 그리고 최종 백엔드 실행에서 통과.
- 부하 1배·10배·50배: 전은 `ce139bce` 직전 코드, 후는 `ce139bce`를 포함한 코드(위 「부하」). 그 뒤의 제품 변경은 측정한 GET 경로 가운데 검사 목록에 식별자 형식 검사 하나(`b5f7eacc`)만 더했다.

## 고객 보안 설문이 여전히 물을 항목

1. 백엔드 환경의 torch 2.9.1과 CVE-2026-24747. 서버는 자기가 쓴 체크포인트만 읽고 외부 가중치는 safetensors만 받지만, 데이터 폴더에 쓸 수 있는 사람이 모델 파일을 바꾸면 코드가 실행될 수 있다. 2.10 이상으로 올리는 일은 소유자 결정이다.
2. 백업 아카이브에 서명과 암호화가 없다. 비밀은 빠지지만 사진과 기록은 평문이다. 보관 위치의 접근 통제와 암호화는 설치 환경 몫이다.
3. 저장 데이터 암호화(디스크)와 TLS 개인 키 파일 권한은 설치 환경에서 확인해야 한다.
4. 사용자 관리자가 systemd 249인 배포판에서는 `ProtectSystem=strict`가 적용되지 않는다. 그 환경의 샌드박스는 `ReadWritePaths`와 `NoNewPrivileges` 수준이다.
5. 로그인 실패 한도는 발신지 주소별로도 센다. NAT를 공유하는 현장에서 정상 교대에 미치는 영향은 측정하지 않았다.
6. 운영 연속성: 서버 이전은 백업·복원으로만 된다. 데이터 폴더를 파일 복사로 옮기면 학습이 끝난 모델이 실패로 표시된다. 작업자 종료를 확인하지 못한 장치 예약은 팀 화면에서 풀 수 없다.
7. 분류 판정은 사진마다 체크포인트에서 모델을 다시 만든다. 메모리 누수는 고쳤지만 처리량은 모델을 캐시하는 런타임보다 낮다. 화면 경로는 50배 데이터에서 홈 129 ms가 가장 느리다.
8. 루트 데스크톱 패키징 도구의 tar·minimatch 권고. 팀 서버와 분리되어 있다.

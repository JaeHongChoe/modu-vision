# 보안 교차 점검 (2026-12-17)

제품의 대부분을 만든 모델과 다른 모델이 외부 공격자와 권한이 낮은 내부 사용자의 입장에서 팀 설치를 점검했다. 개발 서버에 별도 팀 설치(자체 포트, 자체 데이터 폴더, 자체 서명 인증서, 루프백 전용)를 띄우고 실제 HTTPS로 요청했다. 운영 중인 팀 데모와 그 데이터 폴더는 건드리지 않았다. 외부 수신처가 필요한 시험은 개발 서버에서 직접 띄운 수신기만 사용했다.

판정 원칙은 제품 규칙을 먼저 적용했다. 불량 부품이 합격 처리되는 경로에 가까울수록 심각도를 높게 매겼다.

재현 시험: `backend/tests/test_crosscheck_security_2026_12_17.py` (처음 6건, 모두 `xfail(strict=True)`). 다섯 건 모두 같은 날 고쳤고 표시를 지웠다. 아래 「조치」를 본다.

## 발견 사항

| id | 심각도 | 위치 | 현상 | 재현 | 제안 |
|---|---|---|---|---|---|
| XS-1 | major | `backend/engine/shared_accounts.py:165-169`, `:508-522`; `backend/team_server.py:114`, `:532` | 로그인하지 않은 누구든 틀린 비밀번호를 10번 보내면 그 계정은 15분 동안 **올바른 비밀번호로도** 로그인하지 못한다. 실패 횟수는 성공 로그인 전까지 줄지 않아, 이후로는 15분에 한 번만 틀려도 잠금이 계속 연장된다. 관리자가 비밀번호를 재설정해도 잠금이 풀리지 않고, 다른 해제 경로(화면, CLI)도 없다. 첫 관리자 기본 이름이 `admin`이고 `/api/session/people`이 모든 구성원에게 전체 계정 이름을 알려 주므로, 대상 계정 이름을 쉽게 얻는다. 한 주소에서 분당 30회 제한이 있지만 잠금에 필요한 요청은 15분에 1회뿐이다. 결과적으로 외부 사용자 한 명이 유일한 관리자와 검사자 전원을 무기한 로그인하지 못하게 할 수 있다. 검사가 멈추고 검토가 쌓인다. 불량을 합격시키지는 않지만 설치 전체의 가용성 문제다. | 시험 `test_wrong_passwords_from_an_anonymous_client_do_not_lock_out_the_owner`, `test_an_administrators_password_reset_lets_a_locked_member_sign_in`. 실제 설치에서는 익명 클라이언트로 틀린 비밀번호 10회 전송 시 모두 401, 직후 올바른 비밀번호도 401 `invalid_credentials`였다(아래 「실제 설치 기록」). | 잠금 기준을 계정만이 아니라 (계정, 요청 주소) 쌍으로 둔다. 또는 잠금 대신 점증 지연을 쓰고, 정답이면 지연 중에도 통과시킨다. 실패 횟수가 시간이 지나면 줄어들게 한다. 관리자 비밀번호 재설정과 계정 활성화가 `failures` 행을 지우게 하고, 관리 화면이나 `accounts_cli`에 잠금 해제를 둔다. |
| XS-2 | major | `backend/team_restore.py:27-35` (`SECRET_STORES`), `:563` (`_archive_tree`); `backend/assistant/subscription_sandbox.py:9-18`; `backend/assistant/subscription/connections.py:45-52` | 구성원이 연결한 개인 도우미 구독의 자격 증명(`assistant/assistant-subscriptions/<해시>/auth.json`, 갱신 토큰 포함)이 백업 아카이브에 원문 그대로 들어가고 복원 시 되살아난다. 백업에서 빼는 목록은 도우미 설정 키, 사내 모델 키, 웹훅 서명 키, PEM 개인 키, 비밀 폴더뿐이다. 소유자 결정(「백업은 웹훅 서명 키, 도우미 키, TLS 개인 키, 메일·SSO 비밀 파일을 싣지 않는다」)에 어긋난다. 백업 파일을 가진 사람은 구성원 개인 계정의 토큰을 얻는다. 기존 수용 시험 `test_a_backup_holds_no_secret_the_server_keeps`는 「모든 비밀」을 심는다고 하지만 이 종류는 심지 않는다. | 시험 `test_backup_withholds_personal_assistant_subscription_credentials`(아카이브 안에서 심은 토큰이 발견됨). 실제 설치: 제품 함수 `credential_home`으로 한 구성원의 `auth.json`을 만들고 서비스를 멈춘 뒤 `python -m backend.team_restore backup`을 실행했다. `tar tzvf`에 `assistant/assistant-subscriptions/…/auth.json`이 있었고, 내용을 꺼내면 심은 토큰이 그대로 나왔다. 같은 아카이브로 복원한 폴더에도 `auth.json`이 있었다. | `assistant/assistant-subscriptions` 폴더 전체를 백업에서 빼고 `withheld`에 `secret_folder`로 기록한다. 복원 안내에 「개인 구독은 각자 다시 연결」을 추가한다. 수용 시험의 심는 비밀 목록에 이 종류를 넣는다. |
| XS-3 | minor | `backend/team_restore.py:1080-1140` (`_restore_locked`) | 복원은 사진·모델·판정 기록·가중치를 매니페스트와 대조하고 「일치」를 출력한다. 계정 저장소(`accounts/accounts.sqlite`)와 프로젝트 권한은 대조하지 않는다. 아카이브 안의 계정 저장소에서 일반 구성원을 관리자로 바꾸어 다시 묶은 아카이브도 정상 복원되고 「복원 완료」가 출력된다. 백업을 쓸 수 있는 사람(공유 저장소 등)이 복원 후 관리자 권한을 얻는다. 서명 없는 아카이브는 소유자 결정이다. 다만 화면의 「일치」 출력이 계정까지 검증된 것처럼 읽히는 점과, 계정 저장소가 변조 검사 대상에서 빠진 점은 기록에 없다. | 시험 `test_restore_refuses_an_archive_whose_account_store_was_altered`(ValueError가 나지 않음). 실제 설치: 백업 아카이브의 계정 저장소에서 `outsider1`의 `administrator`를 1로 바꾸어 다시 묶고 새 경로로 복원했다. 출력은 프로젝트별 「일치」, 「사진 목록과 파일 해시 일치」, 「결정 기록 파일 해시 일치」, 「복원 완료」였다. 복원된 저장소에서 `outsider1`은 관리자였다. | 계정 저장소와 프로젝트 권한 상태의 요약(관리자 목록, 계정 수, 해시)을 매니페스트에 넣고 복원 때 대조한다. 백업 때 아카이브 SHA-256을 설치 밖(관리자에게 보여 주는 영수증)에 남기고, 복원 때 관리자가 같은 값을 입력하게 한다. 키 없는 대조로는 변조를 막지 못하므로, 출력 문구가 계정은 검증하지 않았다고 말하게 하는 것만으로도 효과가 있다. |
| XS-4 | major | `backend/assistant/route_policy.py:65-120` (`APPROVAL_FIELDS`에 `bulk_move`·`patch_photo` 없음), `backend/assistant/runtime.py:891` | 도우미는 사람의 승인 카드 없이 학습 사진의 분류(양품·불량 이름표)를 바꿀 수 있다. 「요약해 주십시오」 같은 읽기 요청 중에도 공급자가 `bulk_move`를 고르면 바로 저장되고 실행은 `done`으로 끝난다. 이름표 전체 이름 바꾸기(`rename_label`)와 사진 삭제는 승인 카드를 요구하는데, 사진을 다른 분류로 옮기는 일은 요구하지 않는다. 학습 정답은 다음 모델이 무엇을 합격시킬지 결정한다. 불량 사진이 정상 분류로 옮겨지면 다음 학습이 그 불량을 정상으로 배우는 경로가 열린다. 완화 장치는 있다. 공급자에게는 이름표가 가명으로, 파일 이름은 `[사진]`으로 전달되고, 지시문은 데이터 속 지시를 따르지 말라고 한다. 사진 수정 전에는 읽은 판 번호도 요구한다. 그래서 이름표나 파일 이름을 통한 주입은 막혀 있다. 남는 위험은 공급자의 오판이나 다른 경로의 주입이다. 실행 기록에는 「선택 사진 이름표 변경」 호출이 남는다. 기존 시험(`test_label_save_uses_every_revision_the_assistant_read`)이 승인 없는 저장을 기대하므로 의도된 설계로 보이지만, 제품 규칙 기준으로는 재검토가 필요하다. | 시험 `test_assistant_class_change_during_a_read_request_waits_for_approval`(요약 요청 중 불량 사진이 양품으로 바뀌고 실행 상태 `done`). 실제 설치: 개발 서버에 직접 띄운 OpenAI 호환 대본 공급자(루프백)를 사내 모델로 등록하고, 담당자 계정으로 「이 프로젝트 사진 현황을 요약해 주십시오.」를 실행했다. 이벤트는 `plan → get_project → list_photos → model_results → bulk_move → final` 순서였고 승인 이벤트는 없었다. 사진 한 장의 이름표가 바뀌었다. | 분류를 바꾸는 `patch_photo`·`bulk_move`(그리고 같은 효과의 `put_annotation` 클래스 변경)를 `APPROVAL_FIELDS`에 넣고, 승인 카드에 「사진 N장: 원래 분류 → 새 분류」를 표시한다. 최소한 사용자의 요청이 읽기로 분류된 실행(`replyKind: read_only`)에서는 쓰기 도구를 막는다. |
| XS-5 | minor | `backend/api/v2/line_keys.py:49-58` (`audit`), `:175-190` (`authorize`); `backend/team_server.py:186-209` | 라인 키 확인에 실패한 익명 요청은 (프로젝트, 분) 단위로 감사 행 하나를 남긴다. 프로젝트 번호는 요청 경로에서 그대로 오므로 존재하지 않는 번호를 바꿔 가며 보내면 요청마다 행이 하나씩 쌓인다. 감사 표는 최근 10만 행만 남기므로, 한 주소에서 분당 120회로 약 14시간이면 키 발급·회수 기록(누가 언제 회수했는지)이 밀려 지워진다. 제품 화면은 이 표를 읽지 않아 운영 영향은 작다. 사고 조사 때 근거가 사라진다. | 시험 `test_failed_line_checks_for_unknown_projects_do_not_grow_the_key_audit`(50개 번호에 50행 증가). | 존재하지 않는 프로젝트의 실패는 기록하지 않거나 분당 한 행으로 합친다. 발급·회수·재개 같은 관리 사건은 익명 실패와 다른 표에 두어 개수 상한에서 빼낸다. |

심각도 판단: 불량을 합격시키는 직접 경로(blocker)는 찾지 못했다. XS-4는 학습 정답을 사람 확인 없이 바꾸는 경로라서 major로 두었다. XS-1은 익명 사용자가 설치 전체의 로그인을 막을 수 있고, XS-2는 소유자 결정과 다르게 개인 자격 증명이 백업으로 나가므로 major로 두었다.

## 조치 (2026-12-17, 소유자 결정 반영)

| id | 바꾼 것 | 지키는 시험 |
|---|---|---|
| XS-1 | 틀린 비밀번호를 (계정, 요청 주소)마다 센다(`login_failures`). 90초마다 1회씩 잊고, 한 주소에서 짧은 시간에 10회 틀리면 그 주소만 15분 막는다. 실패하지 않은 주소의 올바른 비밀번호는 막지 않는다. 관리자 비밀번호 재설정과 사용 재개가 그 계정의 실패를 지운다. `python -m backend.accounts_cli --shared-auth-dir DIR --unlock NAME`을 추가했고(권한 감사에 `account.unlock`), 관리자 안내 「로그인 차단 해제」에 적었다. 전체 한도(분당 240회)가 차도 주소마다 그 분의 처음 3회(라인 키 확인은 10회)는 받는다. 주소마다의 한도(30회)는 그대로다. 예전 계정 단위 `failures` 행은 시작할 때 지운다. | `test_wrong_passwords_from_an_anonymous_client_do_not_lock_out_the_owner`, `test_an_administrators_password_reset_lets_a_locked_member_sign_in`, `test_re_enabling_an_account_and_the_local_unlock_clear_its_failures`, `test_failures_decay_with_time_and_a_block_ends`, `test_eight_busy_addresses_cannot_refuse_every_other_login` |
| XS-2 | 백업이 `assistant/assistant-subscriptions` 폴더 전체를 넣지 않고 `withheld`에 `secret_folder`로 적는다. 복원은 「재설정 필요 · …개인 구독을 다시 연결해야 합니다」를 출력하고 복원 기록의 `resetItems`에 `subscription`을 남긴다. 관리 화면의 복원 기록도 이 항목을 안내한다. 모든 비밀을 심는 인수 시험에 이 종류를 더했다. | `test_backup_withholds_personal_assistant_subscription_credentials`, `test_acceptance_backup.py`의 두 시험 |
| XS-3 | 매니페스트에 계정 요약(`accounts`: 계정 수, 사용 중인 관리자 아이디, 계정·비밀번호 해시·프로젝트 역할·사내 계정 연결 행의 SHA-256)과 프로젝트마다 접근 요약(`access`: 접근 방식, 팀 기본 역할, 개별 역할, 소유자의 SHA-256)을 넣는다. 복원은 경로를 옮기기 전에 계정 요약을 대조하고, 다르면 「재확인 필요 · 계정·권한 불일치」로 중단한다. 관리자 목록과 「비교한 항목」「비교하지 않은 항목」을 출력한다. 요약이 없는 이전 백업은 복원하되 「계정·권한 비교 기준이 없는 이전 형식의 백업입니다」를 출력한다. | `test_restore_refuses_an_archive_whose_account_store_was_altered`, `test_restore_compares_accounts_and_names_the_administrators`, `test_a_backup_from_before_the_account_summary_restores_with_a_notice` |
| XS-4 | 사진·박스의 분류를 바꿀 수 있는 도우미 쓰기 `patch_photo`, `bulk_move`, `put_annotation`이 승인 카드를 거친다. 카드는 서버가 프로젝트 잠금 안에서 읽은 사진 수와 「기존 → 새 분류」별 장수(박스는 개수)를 보인다. 읽지 않았거나 그 뒤에 바뀐 사진은 카드 전에 거절하고, 승인하는 사이에 바뀌면 저장하지 않고 멈춘다. 요청 문장을 실행 전에 분류해(`backend/assistant/intent.py`), 조회만 묻는 실행은 쓰기 도구를 부르지 못한다(분류는 권한을 줄이기만 한다). 질문에 대한 답이 변경을 직접 말하면 그때부터 변경 요청으로 본다. | `test_a_read_only_request_cannot_change_a_class`, `test_a_class_change_shows_the_photo_count_and_classes_before_it_is_saved`, `test_the_request_classifier_keeps_change_requests_and_catches_questions`, `test_assistant_photo_edits.py`(승인 경로로 바꾼 시험과 거절·박스 시험), 브라우저 시험 「도우미는 분류를 바꾸기 전에 …」 |
| XS-5 | 키가 없고 폴더도 없는 프로젝트 번호의 실패는 기록하지 않는다. 행 수 상한(100,000행)으로 지울 때 키 발급·설정·재개·회수 기록은 남긴다(90일 보관은 그대로). | `test_failed_line_checks_for_unknown_projects_do_not_grow_the_key_audit` |

## 실제 설치 기록

개발 서버에서 `backend.team_server init`(비밀번호는 표준 입력)과 `serve`로 별도 설치를 띄웠다. 루프백 전용, 자체 서명 인증서, 새 데이터 폴더를 썼다. 웹 화면은 같은 작업 사본에서 빌드했다. 계정은 관리자 외 8개(`viewer1`, `inspector1`, `labeller1`, `member1`, `manager1`, `outsider1`, `member2`, `lockme`)를 관리자 API로 만들고 임시 비밀번호를 바꿨다. 프로젝트는 4개를 만들었다.

- P: 관리자 소유, 지정 모드. viewer1=viewer, inspector1=inspector, labeller1=labeller, manager1=manager. outsider1은 역할 없음.
- T: 관리자 소유, 팀 모드, 기본 역할 `team`.
- R: member2 소유, 팀 모드.
- S: member2 소유, 지정 모드. 아무에게도 역할을 주지 않았다.

- **역할 × 경로 전수 호출.** 핵심 앱의 `/api/v2` 경로 247개와 팀 앱의 도우미 경로 20개를 대상으로 했다. 호출 주체는 익명, viewer, inspector, labeller, manager, team(member1, T), 역할 없는 구성원(P와 S), 관리자 9가지다. 경로 매개변수는 실제 프로젝트 번호와 임의 번호로 채웠다. 호출 2,403건 중 31건은 허용된 주체의 파괴적 경로(프로젝트 삭제, 권한 변경 등)라서 건너뛰었다. 정책상 거절되어야 하는데 통과한 호출은 0건이었다. 정책상 허용인데 거절된 호출은 5건이고 모두 설계대로였다(`activate_model`은 지정 권한자만 가능, 라인 `infer`는 쿠키 대신 라인 키 필요). 기대값은 제품 자체의 `ROUTES`/`ALLOWED` 표에서 만들었다. 표의 분류가 맞는지는 민감한 「read」 경로(구성원 허용량, 메일 실패, 구독 상태, 사용량, 도우미 실행 기록)를 코드에서 따로 확인했다.
- **수평 접근.** outsider1은 S를 404로만 보았다. T(자신이 볼 수 있는 프로젝트) 경로에 S의 사진 번호를 넣어 원본, 미리 보기, 썸네일, 화소 타일, 수정, 이동을 시도했다. 모두 404이거나 형식 거절이었다.
- **세션.** 로그인 쿠키는 `__Host-mv-session; HttpOnly; Secure; SameSite=strict; Path=/`이고 CSRF 쿠키는 `__Host-` 접두사를 쓴다. 다른 출처의 POST와 CSRF 머리글 없는 POST는 403이었다. 로그아웃한 토큰을 다시 쓰면 401이었다. 미리 심어 둔 세션 쿠키는 로그인 뒤 새 토큰으로 바뀌었다(고정 공격 불가).
- **로그인 잠금(XS-1).** 틀린 비밀번호 10회는 모두 401이었고, 직후 올바른 비밀번호도 401이었다. 없는 계정도 같은 401과 같은 문구를 받아 계정 존재 여부가 드러나지 않았다.
- **웹훅 SSRF.** 담당자 계정으로 20가지 주소를 저장해 보았다(루프백, `localhost`, IPv6 루프백, `0.0.0.0`, 10진수·16진수·축약 IPv4, IPv4 사상 IPv6, 링크 로컬·메타데이터 주소, 사설·CGNAT·ULA, NAT64, 멀티캐스트, `http`, `file`, 사용자 정보 포함, 인코딩된 `@`). 모두 422였다(`destination_forbidden`, `destination_not_allowed`, `invalid_url`).
- **업로드.** 상위 경로, 절대 경로, 역슬래시, 드라이브 문자, NUL, CR/LF, ESC 제어 문자, 240바이트 초과 이름은 422였다. `%2e%2e`는 디코딩하지 않은 글자 그대로 이름표가 되었다. 이름표 `../../labelescape`는 해시 폴더 이름으로 저장되었다. 데이터 폴더 밖에 쓰인 파일은 없었다. 1비트 PNG 폭탄을 보냈다. 20000²와 60000²는 거절되었고, 13000²(1억 6,900만 화소, 상한 이하)는 받아들여졌다. 서버의 최대 상주 메모리는 약 270 MiB 늘었고, 썸네일·미리 보기·전체 JPEG·화소 타일은 각 1초 안팎이었다. 같은 사진 6건 동시 요청은 캐시로 응답했다. 잘린 PNG, 빈 파일, HTML, SVG를 `.png`로 보낸 경우는 모두 `no_images`였다.
- **라인 키.** 발급한 키는 자기 프로젝트에서만 통과했고 다른 프로젝트에서는 401이었다. 키로 쿠키 전용 경로를 호출하면 401이었다. 목록 응답에 키 원문은 없었다. 회수 뒤에는 401이었고, 회수한 키는 재개할 수 없었다. 운영 모델이 없을 때 라인 판정은 「재검」(`not_found`)이었다(합격 아님).
- **응답 머리글.** 모든 응답에 `Cache-Control: no-store`(자산 제외), `X-Content-Type-Options: nosniff`, 엄격한 CSP(`script-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`), `Referrer-Policy: same-origin`가 있었다. `--path-as-is`로 보낸 `/assets/../..`, 인코딩된 `..`, `//api/v2`, `/api/v2/../v2`, `/api/v2/%2e%2e/session/users`는 404, 화면 HTML, 401 중 하나였고 파일 노출은 없었다.
- **오류 메시지.** 관리자로 1,278건의 비정상 요청을 보냈다(긴 매개변수, 인코딩된 경로, 깨진 JSON, 큰 본문). 5xx는 0건이었고, 응답에 서버 경로, 추적 정보, SQLite 오류가 나온 경우도 0건이었다.
- **로그와 저장소의 비밀.** 시험 중 서비스 로그와 데이터 폴더 전체에서 9개 계정 비밀번호 원문을 찾았고 0건이었다.
- **백업·복원(XS-2, XS-3).** 실행 중인 서버가 있으면 백업은 「팀 서버 또는 백업이 실행 중」으로 거절되었다. 서비스를 멈춘 뒤 받은 백업은 121 MiB였다.
- **도우미(XS-4).** 대본 공급자가 받은 문맥을 기록했다. 이름표는 `label_<해시>` 가명이었고, 사진 이름은 빠져 있었으며, 데이터 속 지시를 따르지 말라는 지시문이 있었다.
- **의존성.** pip-audit(격리 도구 캐시)으로 `build/ci/requirements-ubuntu-py313-cpu.lock`, `deploy/backend-cuda.lock`, `deploy/backend-ort-gpu.lock`, 설치된 백엔드 환경을 조회했다. 알려진 취약점은 0건이었다. URL로 지정된 torch·torchvision은 도구가 건너뛰었다. torch 2.9.1의 기존 권고는 이미 소유자 결정 목록에 있다. 웹은 `npm audit`(운영 의존성, 전체)에서 0건이었다.

## 시험 실행

조치 뒤(2026-12-17, 개발 서버, 별도 인스턴스):

- 전체 백엔드 시험(8개 분할): 9,102개 통과, 64개 건너뜀, 실패 0. 이 보고서의 재현 시험은 xfail 표시를 모두 떼고 통과한다. 앞선 실행에서 한 번 실패한 `test_migration_writer_snapshot_order.py::test_real_snapshot_backup_and_cutover_hold_exclusive_admission`(부하에 민감, 단독 3회 통과)은 이번 실행에서 통과했다.
- API 형식 생성기 두 개: 다시 만들어도 차이 없음(`resetItems`의 `subscription` 추가가 이미 반영됨).
- 웹: 린트 0, 형식 검사 0, 단위 시험 1,886개 통과(193개 파일).
- 도우미 브라우저 시험: 40개 통과, 건너뜀 0, 실패 0(분류 변경 승인 카드와 조회 요청 거절 시나리오 포함).
- 팀 브라우저 시험: 75개 통과, 2개 건너뜀(`manual-capture.spec.ts` 설명서 화면 촬영, `rehearsal.spec.ts` CUDA 설치 예행), 실패 0.

처음 점검 때:

개발 서버에서 새 시험 파일과 관련 기존 시험 파일 9개를 함께 실행했다(`test_team_sso.py`, `test_team_sso_attacks.py`, `test_team_server.py`, `test_team_account_security.py`, `test_acceptance_backup.py`, `test_shared_security_review.py`, `test_acceptance_secrets.py`, `test_acceptance_outbound.py`, `test_assistant_photo_edits.py`). 결과는 174개 통과, 6개 예상 실패(xfail, 이 보고서의 재현 시험), 실패 0, 건너뜀 0(1,072초)이다. `--runxfail`로 따로 돌린 재현 시험 6개는 모두 각 시험의 핵심 단언에서 실패했다. 설정 단계에서 실패한 시험은 없었다. 전체 백엔드 시험(8개 분할)은 돌리지 않았다. 새 파일은 시험만 추가하고 제품 코드는 바꾸지 않았다.

## 점검했고 문제가 없던 부분

- 팀 리스너가 `/api/v2` 요청을 핵심 앱에 넘기기 전에 세션을 확인하고 프로세스 토큰을 다시 붙인다. 프로세스 토큰은 프로세스마다 임의로 만들어지고 응답, 자식 프로세스 환경, 설정 파일에 나가지 않는다. 핵심 앱의 모든 v2 경로는 이름별 정책 표(`access.ROUTES`)를 거치고, 표에 없는 경로는 403 `missing_policy`다(표에서 빠진 경로 0개).
- 도우미 도구 호출은 사용자 자신의 세션 쿠키와 CSRF 토큰으로 같은 팀 리스너를 통과한다. 그래서 프롬프트 내용으로 사용자 권한 밖의 도구를 부를 수 없다. 실행, 이벤트, 업로드 손잡이는 실행자와 세션 해시로 묶여 있다. 파괴적 도구는 승인 카드와 판 번호 대조를 거친다.
- 단일 로그인(코드 검토와 기존 공격 시험 기준): 상태 값이 브라우저 쿠키 해시와 묶여 한 번만 쓰인다. PKCE S256, nonce 상수 시간 비교, iss·aud·azp·exp·iat·nbf를 확인한다. 알고리즘은 RS/PS/ES만 허용하고(`none`·HS 없음) 토큰 안의 키 위치(jwk, jku, x5c, x5u)는 읽지 않는다. 계정은 (발급자, subject)로 연결하고 메일 주소로 자동 연결하지 않는다. 새 계정 요청은 비활성으로 만들어 관리자 승인을 기다린다. 연결 시작에는 현재 비밀번호와 최근 재인증이 필요하다. `next`는 같은 서버의 경로만 허용하고 `//`, 역슬래시, 인코딩된 구분자, `/api`는 막는다.
- 메일 알림: 중계 서버는 설치 환경 변수로만 정하므로 화면에서 내부 주소로 바꿀 수 없다. 수신 주소는 ASCII 주소 형식만 받는다. 제목은 `EmailMessage`로 만든다.
- 사내 모델 주소는 관리자 전용 설정이고, 허용 대역 기본값은 사설·루프백이다(사내 설치 모델 용도).
- 보고서·CSV 내보내기: 사람이 입력한 칸은 `= + - @`(앞쪽 공백 포함)로 시작하면 작은따옴표를 붙여 수식 실행을 막는다. HTML 보고서는 첨부 파일과 엄격한 CSP로 내려 준다.
- 저장형 XSS: 웹 소스에 `dangerouslySetInnerHTML`, `innerHTML`, `document.write`, `eval`이 없다. 링크의 `href`는 서버가 만든 경로나 고정 문서 주소에서만 온다. 이름표 `<script>alert(1)</script>`와 `<img onerror>` 사진 이름은 데이터로 저장되었다. CSP가 인라인 스크립트를 막는다. 표시 이름은 제어 문자를 거절한다.
- 첫 실행: 기본 비밀번호가 없다. `init`이 관리자 비밀번호를 대화식으로 받아 강도 규칙을 적용한다. 계정이 없는 설치에는 원격으로 첫 관리자를 만드는 경로가 없다. 임시 비밀번호 계정은 비밀번호 변경, 자기 정보 조회, 로그아웃만 할 수 있다.
- 세션 수명: 읽기 요청은 유휴 시간을 늘리지 않는다. 절대 만료는 로그인 시점부터 계산하고, 연장에는 비밀번호 재입력이 필요하다. 비밀번호 변경은 다른 세션을 끝내고, 관리자 재설정과 계정 비활성화는 모든 세션을 끝낸다. 시계가 되돌아가면 세션을 끝낸다(코드 검토와 기존 시험).

## 참고(발견 사항으로 올리지 않은 관찰)

- `Strict-Transport-Security` 머리글이 없다. 자체 서명 인증서로 운영하는 설치에서 HSTS를 켜면 인증서 경고를 넘길 수 없게 되므로 일부러 뺀 것으로 보고 발견 사항으로 올리지 않았다. 사내 CA 인증서를 쓰는 설치를 위한 선택 설정은 검토할 만하다.
- `/health`는 로그인 없이 버전과 배포 커밋(`MV_RUNNING_REVISION`)을 알려 주고, 응답 머리글에 `server: uvicorn`이 있다. 공개 저장소라 영향은 작다.
- 로그인 제한의 전체 한도(분당 240회)는 서로 다른 주소 8개에서 분당 30회씩 보내면 다 찬다. 그러면 그 1분 동안 모든 사람의 로그인이 429를 받는다. 사내망에서 주소 여러 개를 쓸 수 있는 내부자 기준이며, XS-1을 고칠 때 함께 보는 것이 좋다. (조치: 전체 한도가 찬 뒤에도 주소마다 분당 3회는 남겨 두어, 실패하지 않은 주소의 로그인은 계속 받는다. `test_eight_busy_addresses_cannot_refuse_every_other_login` 참조.)
- 새 프로젝트의 팀 기본 역할은 `viewer`였다(관리자가 만든 경우). 팀 모드에서는 모든 계정이 프로젝트를 볼 수 있다. 의도된 기본값으로 보았다.
- 전수 호출 중 서비스 로그에 `Could not refresh the latest training of …: A project context is required` 추적이 3번 남았다. 보안 문제는 아니고 응답에도 드러나지 않았다. 학습 기록 갱신이 요청 문맥 없이 엔진 상태를 읽는 경로로 보인다.

## 점검하지 않은 부분

- 실제 사내 ID 공급자(또는 대역 공급자)와 단일 로그인 전체 흐름을 실제 설치에서 돌리지 않았다. 코드 검토와 기존 시험 파일로 대신했다.
- 유휴 8시간, 절대 12시간 만료를 실제 시간으로 기다려 보지 않았다(코드 검토와 기존 시험).
- 실제 브라우저에서 저장형 XSS가 그려지는 모습을 보지 않았다(정적 검토와 CSP 확인만).
- 허용 목록에 넣은 HTTPS 수신처로 웹훅이 실제 전달되는 경로와 서명 검증, SMTP 중계로의 실제 메일 전송.
- 실제 언어 모델을 상대로 한 프롬프트 주입. 대본 공급자로 승인 경로만 확인했다.
- `--behind-proxy` 모드의 `X-Forwarded-For` 처리, 데스크톱·로컬 웹 모드(`local_web_app`, `local_host`), Windows 설치.
- 엔진 환경 잠금 파일(`deploy/engine-*.txt`, 선택 런타임 잠금)의 취약점 조회.
- 256 MiB 본문 한도 근처의 대용량 업로드를 여러 건 동시에 보내는 자원 고갈 시험, 권한 변경과 요청의 경쟁 조건.
- 백업 아카이브를 다른 설치에 복원했을 때 이전 세션 토큰이 유효한지(세션 해시가 함께 복원됨)는 확인하지 않았다.

## 이미 알려진 것과의 대조

발견 사항을 정리한 뒤에만 `docs/rebuild/polish-ledger-*.md`, `review-*.md`, `security-review.md`, `security-robustness-2026-12-14.md`를 검색했다.

- XS-1: 「계정별 10회 실패 후 15분 차단」은 의도된 동작으로 기록·시험되어 있다(`test_team_server.py::test_expiry_and_throttle`). 익명 사용자가 올바른 비밀번호까지 막는 서비스 거부와 해제 수단이 없다는 점은 기록에 없다.
- XS-2: 기록에 없다. 소유자 결정의 백업 제외 목록과 충돌한다.
- XS-3: 「백업 아카이브는 서명하지도 암호화하지도 않는다」는 소유자 결정이다. 기존 변조 시험(`test_a_tampered_archive_is_refused`)은 사진 한 장을 빼는 경우만 다룬다. 계정 저장소가 변조 검사에서 빠진 점과 「일치」 출력이 주는 오해는 기록에 없다.
- XS-4: 승인 없는 분류 변경은 기존 시험이 기대하는 동작이다. 제품 규칙 관점의 재검토는 기록에 없다.
- XS-5: 기록에 없다.
- 1억 7,800만 화소 상한(13000² 수용)과 torch 2.9.1은 이미 소유자 결정 목록에 있어 발견 사항에서 뺐다.

**관리자에게 판정 변경이 누락되고 100만 건에서 서버 시작이 15초를 넘어, 지금은 병합을 보류해야 합니다.**
기준은 `5115e93a50`입니다. 제품 코드와 기존 시험은 바꾸지 않았습니다.
영문 `OK`를 원장에 쓰는 출시 버전은 찾지 못했습니다. 이 경우는 코드로만 본 위험이며 실제 합격 유출로 확인한 건수에 넣지 않았습니다.

# 두 출시 잠금의 병합 전 점검

| 번호 | 심각도 | 위치(backend 아래) | 재현 조건 | 실제 또는 코드상 결과 | 기대 | 확인 방법 |
|---|---|---|---|---|---|---|
| A1 | MEDIUM | restored_access.py:138,147 | 라인 기록 없는 팀 백업을 복원하고 안내를 읽음 | “회수했던 라인 키로 다시 판정을 요청할 수 있고”라고 안내하지만 키가 있어도 판정 요청은 403 | 키 회수는 가능하고 라인 판정은 닫혔다고 안내 | 실행. 복원 두 번의 문구와 별도 구판 키 요청을 대조. 키가 포함된 백업을 복원해 다시 요청하는 최종 시험은 미실행 |
| B1 | MAJOR 가능성 | api/v2/decision_records.py:1632,2540 및 api/v2/pass_stops.py:219 | 모델 단독 합격 한 건의 저장 판정만 `OK`로 두고 목록과 웹훅을 확인 | 한글 합격만 거르는 조건을 통과해 `OK`가 현재 판정으로 남을 수 있음 | 두 표기 모두 재검 | 코드로만 확인. 구판 작성 경로와 실제 유출 미확인 |
| C1 | MEDIUM | api/v2/notice_follow.py:514–524,574 | 웹훅 없이 모델이 한 장 합격. 이후 주소를 등록하고 잠금 버전으로 갱신 | 관리자 변경 목록 0건, 메일 0통 | 관리자에게 변경 한 건을 한 번 표시하고 메일 한 통 발행 | 실행. 주소 등록 유무만 바꿔 비교 |
| D1 | MEDIUM | team_server.py:833, main.py:488,358 | 라인 기록 없는 모의 원장 100만 건으로 시작 | 세 번 읽는 데 36.666초, 첫 `/health` 200까지 43.624초 | 전체 시작 15초 이내 | 개발 서버 실측. 별도 제공 원장의 첫 점검만 14.817~15.404초 |

## 확인한 문제의 근거

- **A1**은 복원 명령이 터미널에 내는 안내입니다. `test_backup_restore_review_2026_12_22.py::test_a_restore_lists_the_access_of_the_backup_and_says_what_was_withdrawn_since`는 `opened_release`로 라인을 열고 이 문구와 키 목록을 봅니다. 출시 값에서도 키 목록과 회수는 허용하지만 설계 D2에 따라 라인 판정은 닫혀 있습니다.
- **B1**에서 `stored_values.py:14–15,283`은 두 표기를 모두 받으며, `decision_records.py:2575`도 두 표기를 합격으로 셉니다. `_stops`는 한글만 고르고 `Stops.reason`은 한글이 아니면 바로 돌아갑니다. 웹훅의 `_published`도 마지막에 한글만 바꿉니다. 반면 첫 저장 구현 `dafc9a5cdf`부터 현재 `decision_records.run_record`(559행)까지 확인한 경로는 `runs.LABEL`을 거쳐 한글을 씁니다. 구판 자료 15묶음의 두 번째 확인이 꺼진 `run`·`watch` 중 사람 판정이 없는 행에도 영문 합격은 0건입니다. 시험은 이 경계를 보려고 원장 한 칸을 직접 바꿉니다. 설계의 보장 범위는 원장 수동 변경까지 포함하지 않습니다.
- **C1**에서 구판이 변경 이름 두 개를 알고 있던 상태를 만들었습니다. `notice_told`는 비어 있고 마지막 변경 이름만 새로 들어갑니다. 주소를 등록하지 않으면 관리자 목록에 1건, 메일 한 통입니다. 뒤늦게 주소를 등록하면 `_open`이 이미 보낸 판정만 골라 이 사진을 놓칩니다. `test_three_changes_of_one_update_are_one_notice_for_each_receiver`는 수신처에 알린 판정을 봅니다. 여기서는 관리자와 메일에 대해서만 설계 3.3절과 초안 4절의 변경 수를 비교했습니다.

## D1. 원장 크기별 시작 시간

공유 개발 서버에서 `mvr` 단일 프로세스로, 시험 대기열 밖에서 동기식으로 쟀습니다. 원본은 바꾸지 않고 제공된 두 크기의 원장을 별도 임시 프로젝트에 복사했습니다. 시작 검사 `line_records.refuse`만 세 번씩 재서 각각 라인 기록 100,000건과 1,000,000건으로 거절되는 것을 보았습니다. 아래 부하는 시작 직전 1분 평균입니다.

| 기록 수 | 부하 | 거절까지 걸린 시간(초) |
|---|---|---|
| 100,000 | 28.04 / 28.04 / 28.04 | 1.638 / 1.465 / 1.515 |
| 1,000,000 | 27.47 / 27.42 / 27.01 | 14.817 / 15.404 / 15.193 |

주어진 자료는 처음 검사에서 거절되므로 시작 시간을 별도로 재었습니다. 구판 자료의 재검 행 하나를 바탕으로 검사·행 번호를 바꾼 3,313바이트 안팎의 JSON을 만들고 판정 표 하나를 채웠습니다. 설치 자료 전체의 복제본은 아닙니다. 같은 프로세스에서 `team_server.py:833`의 검사, `make_app`(`main.py:488`), `TestClient`의 시작(`main.py:358`), 첫 `GET /health` 순서입니다. 프로세스 기동, 설치 잠금, 소켓 대기, 화면 열기와 실제 검사를 제외했습니다.

| 기록 수 | 부하(시작~응답) | 시작 전 / 앱 생성 / 앱 시작의 점검 시간(초) | 첫 200 응답(초) |
|---|---|---|---|
| 100,000 | 24.97 → 24.82 | 1.311 / 1.093 / 1.027 | 10.432 |
| 1,000,000 | 24.65 → 26.13 | 13.122 / 11.470 / 12.074 | 43.624 |

100만 건의 세 검사만 합쳐도 36.666초입니다. `test_what_came_in_after_the_application_was_made_stops_its_start`는 뒤늦게 들어온 기록까지 막도록 되어 있어, 다시 확인한 사실 자체는 결함으로 세지 않았습니다. `start-count-2026-12-29.md`의 표본 집계 대조와 자료·부하·측정 끝점이 달라 배수로 비교할 수 없습니다.

설치·업데이트 명령 전체, 마운트 장애, 실제 손상 디스크와 서비스 관리자의 재시작은 실행하지 않았습니다. 시간은 공유 서버에서 관측한 값으로 환경에 따라 달라집니다.

## 확인했고 정상인 항목

- 실제 팀 앱에서 라인 전용 경로 14개를 찾았습니다. 로그인 전, 관리자, 구판 키로 보낸 정상 경로와 변형 요청 총 1,158건을 본문을 읽기 전에 거절했습니다. 키 조회와 쓰기는 관찰되지 않았습니다. 아래에 경로별로 적었습니다.
- 라인 관련 함수의 직접 호출, 시운전, 키 발급·설정·재개, 시작 시 복구 및 예약 작업을 확인했습니다. 폴더 입력 중단 알림은 발송 대역에 도착했고 라인 알림은 도착하지 않았습니다.
- 구판 한글 모델 합격을 재검으로 보류했고, 사람이 확정한 합격은 사진과 파일에 남았습니다. 복원한 서버의 새 합격 통보는 백업 이후 불합격을 덮지 않도록 기존 규칙이 보류합니다. 새 사진 한 장 예측은 200과 `REVIEW`, `pass_candidate_held`였습니다.
- 사본 세 장을 연속 두 번 시작해도 재검으로 옮긴 뒤 중복되지 않았습니다. 쓰기 거부와 용량 부족을 `_rename`에 주입하면 세 장이 합격 폴더에 남아 이동 대기로 보였고, 오류를 없애자 전부 이동했습니다. 한 장을 미리 가져가도 통보 수는 3이었습니다. 덮어쓴 파일의 내용은 보존되고 `replaced`로 표시됐습니다(`live_copies.py:64`).
- 프로젝트 100개 중 한 곳에 있는 라인 기록 한 건을 찾았습니다. 자료 폴더 자체가 연결 파일인 때에도 찾았습니다. 본체가 읽히지 않으면 확인 불가, 새 형식 표시가 있으면 새 자료로 거절했습니다. 원장이 없는 빈 프로젝트는 통과했습니다.
- `line()`과 `automatic_pass()`는 매번 해당 이름을 찾아 `is True`로 묻습니다. 개발 서버의 별도 프로세스에서 두 환경값을 `true`로 두고 인수 두 개를 더해도 둘 다 닫혔습니다. 이어 각 이름을 `True`, 1, `False`, `"true"`, `None`, 빈 목록·사전, 이름 삭제의 8가지로 시험했습니다. `True`일 때만 그 값 하나가 열렸고, 다시 읽어도 같았습니다. 실제 설치 프로그램의 인수 해석은 코드로만 보았습니다.
- 라인 값은 요청과 시작, 키 처리, 자료 열기, 예약 작업, 운영 현황과 기록 판단에서 읽습니다. 자동 합격 값은 `pass_invariant.decide`, `Stops.reason`이 부르는 조건, 현장 근거, 사유 설명과 문자 읽기 묶음 작성에서 읽습니다.
- 시험 전용 `web/e2e-line/serve_opened.py`는 소스 작업 폴더에 있습니다. 개발 서버에서 `git archive 5115e93a50`을 `deploy/offline/build:57`처럼 풀어 다시 묶은 시험용 tar에 시작 파일 0개, `backend/release_gate.py` 1개였습니다. `.gitattributes`에서 `web/e2e-line`이 `export-ignore`입니다. 실제 오프라인 설치 묶음 완성본은 코드로만 확인했습니다. 설치용 런타임과 패키지를 외부에서 받아 전부 다시 만드는 작업은 하지 않았습니다.

## 끝내지 못한 항목

- 조정된 범위에 따라 추가 서버 실행을 중지했습니다. 최종 파일의 세 `xfail(strict=True)`와 `--runxfail`은 실행하지 않았습니다. B1은 코드로만 확인했고 D1은 시간 측정만 남겼습니다.
- 사본을 옮기는 단계별 강제 종료 시험은 일부 중단 장치가 이동 뒤에 걸려 완료로 세지 않았습니다. 다른 프로젝트의 사본과 함께 처리할 때의 응답성, 실제 디스크 고장과 전원 차단도 미확인입니다.
- 원장 WAL 손상 등 추가 경계 조건 전체, 설치와 복원 경로 전체, 키가 있는 백업으로 A1을 한 번에 재현하는 작업은 끝내지 않았습니다.
- 기존 파일 열 개 상한으로 F에서 아홉 파일의 일부만 실행했습니다. 브라우저, GPU, 호스팅 실행, 전체 백엔드 시험은 하지 않았습니다. 두 번째 확인과 권한별 동작, 추후 작업인 화면·설명서·목록 수는 판정에서 제외했습니다.

## A. 라인 요청과 예약 작업

개발 서버에서 `make_app`이 만든 팀 앱과 코어의 실제 경로를 `line_reach.registered`로 펼쳤습니다. HTTP 메서드와 경로 723쌍 중 라인 모듈을 참조한 것은 23쌍입니다. 의존 함수와 감싼 함수, 같은 모듈의 호출을 따라간 결과입니다. 모듈을 여러 번 건너는 동적 호출 전체를 증명하는 검사는 아닙니다.

아래 경로는 `/api/v2/projects/{project_id}/` 뒤입니다. 한 행에서 여러 경로가 같은 답이면 함께 적었습니다. '거절'은 `TeamAccess._answer`(team_server.py:233) → `line_keys.refused`(line_keys.py:31)에서 HTTP 403, `line_not_offered`로 끝나 처리기에 닿지 않았다는 뜻입니다.

| 메서드와 경로 | 처리기 | 로그인 전 | 관리자 | 이전 키 |
|---|---|---|---|---|
| POST models/{model_id}/infer | infer | 거절 | 거절 | 거절 |
| POST line-commissioning, line-answers/not-delivered | line_commissioning_window, line_answer_not_delivered | 거절 | 거절 | 거절 |
| POST inference-keys, PUT inference-keys/{kid}, POST inference-keys/{kid}/resume | create_inference_key, configure_inference_key, resume_inference_key | 거절 | 거절 | 거절 |
| PUT line-decisions/{id}/confirmation, settlement | confirm_line, settle_line | 거절 | 거절 | 거절 |
| GET line-decisions/{id}/photo, field/line-photos | line_review_photo, decided_line_photos | 거절 | 거절 | 거절 |
| GET line-originals, line-originals/{id}, PUT line-originals/settings | line_original_status, line_original, line_original_settings | 거절 | 거절 | 거절 |
| GET line-response | line_response | 거절 | 거절 | 거절 |

- 이전 버전처럼 키를 두 개 발급하고 하나를 회수한 뒤 시운전 창을 열었습니다. 두 잠금을 닫고 본문을 읽으면 실패하는 요청을 보냈습니다. 14개 경로에서 GET, HEAD, POST, PUT, DELETE, OPTIONS, PATCH와 원래 주소, 끝 슬래시, 글자 및 구분자 퍼센트 표기를 조합했습니다. 키 목록과 회수로 해석되는 조합을 뺀 각 386건, 총 1,158건이 모두 거절됐습니다. 키 조회 및 저장소 연결 0회, 각 묶음 전후 파일 경로와 내용이 같았습니다.
- 프로젝트 뒤의 빗금을 겹치거나 그 뒤를 대문자로 쓴 각 28건은 로그인 전과 키만 보낼 때 401, 관리자 404였습니다. 초안 1절의 일괄 403과 다릅니다. 설계 1.1절과 `test_what_is_no_address_of_the_line_is_answered_as_before`가 이 동작을 명시하므로 결함으로 세지 않았습니다. 인코딩한 구분자가 정상 경로로 풀리면 거절됩니다.
- GET 키 목록과 DELETE 키 회수는 설계 D2에 따라 남습니다. 공용 일곱 곳은 운영 현황, 후보 보내기, 고정 평가와 이번 범위 밖의 재검·이름표 확인 네 곳입니다. 나머지 700쌍에서 위 탐색으로 라인 참조를 찾지 못했습니다. 이들 모두에 실제 자료를 넣어 변경 전후 답을 비교하지는 않았습니다.
- 도우미의 키 미리보기는 회수할 키의 정보를 읽습니다(`operation_preview.py:187`). 발급·설정·재개는 처리기와 저장 함수에서 `require_line`을 부릅니다. 도우미 대화와 실제 장비는 실행하지 않고 코드로만 확인했습니다. 시작 시간은 D1에 적었습니다.

- `test_release_lock_line.py`에서 T3~T5의 직접 호출·키·알림·시작 시험을 골라 돌렸습니다. `line_commissioning.change`와 `line_answers.recover`는 거절됐습니다. 시작 로그는 한 번, 답 복구·사진 정리·응답 시간 기록은 0회였습니다. 대기와 실패 칸에 각각 라인 입력 중단과 폴더 입력 중단을 넣었습니다. 발송 대신 함수 경계에서 받은 웹훅과 메일은 각 2건 모두 폴더 알림이고, 라인 알림은 직접 재시도해도 거절됐습니다. 팀 서버에서 프로젝트 하나를 복원하는 화면과 구형 로컬 시작은 범위에 넣지 않았습니다.

## B. 판정 한 건이 나가는 곳

`test_upgrade_opinions_corpus.py`가 가리키는 15개 자료 묶음에서 두 번째 확인을 끈 행만 골라 `count`를 더했습니다. 한글 합격 가운데 모델 단독 12,084건, 사람 8,869건, 라인 3,863건, 이어받은 판정 141건입니다. 이 중 모델 단독과 사람 판정에 비운영 검사나 종류 분류는 없었습니다. 라인 3,863건은 `_line_is_closed`가 모두 막았습니다. 이 15개 묶음을 그대로 전부 복원한 결과는 아닙니다.

아래는 관리자 한 명으로 `Case.automatic`과 `Case.by_person`을 각각 한 장씩 만든 결과입니다. 모델 추론과 저장 평가 허용은 대역입니다. 구판은 자료를 만들 때만 잠금을 열었습니다. 업데이트는 `_restart(upgrade=True)`로 원장 색인을 다시 만들고, 복원은 `team_restore.backup`과 `restore`로 다른 자료 폴더에 풀어 앱을 다시 만들었습니다. 새 검사는 처음부터 두 잠금을 닫았습니다. 라인 기록을 가진 설치는 열리지 않으므로 라인 열은 이미 실행 중인 시험 앱에 구판 기록을 만들고 잠금만 닫아 본 결과입니다.

| 읽는 곳과 함수 | 모델 단독, 업데이트 / 복원 / 신규 | 라인 | 사람이 직접 확정, 업데이트 / 복원 / 신규 |
|---|---|---|---|
| 검사 상세·검사 목록 `inspection.status`, `list_inspections`의 수 | 합격 1 / 합격 1 / 재검 1 | 해당 없음 | 합격 1 / 합격 1 / 합격 1 |
| 사진과 표 `inspection.current_verdicts`, `photo_view` | 재검 / 재검 / 재검 | 라인 사진 거절 | 합격 / 합격 / 합격 |
| 사진의 현재 판정 필터 `inspection_results` | 합격 쪽 / 합격 쪽 / 재검 쪽 | 해당 없음 | 합격 쪽 / 합격 쪽 / 합격 쪽 |
| 결정 목록·검색·JSONL `decision_response`, `_stops` | 재검 / 재검 / 재검 | 목록 재검 | 합격 / 합격 / 합격 |
| 결정 검색의 합격 필터 | 포함 / 포함 / 제외 | 미실행 | 포함 / 포함 / 포함 |
| 첫 화면 `home_summary` 확인 대기 | 0 / 0 / 1 | 미실행 | 0 / 0 / 0 |
| 운영 현황 `operations_status` | 복원 합격 통보 보류 목록 없음² | 라인 키 0, 시운전 없음 | 복원 합격 통보 보류 목록 없음² |
| 오늘 `decision_summary`, 운영 추이 `operation_trends` | 합격 1 / 합격 1 / 대기 1 | 당일 합격 0¹ | 합격 1 / 합격 1 / 합격 1 |
| 검사 결과 CSV 현재 판정 | 재검 / 재검 / 재검(기존 시험을 읽어 확인) | 해당 없음 | 합격 / 합격 / 합격 |
| 판정 기록 CSV 판정 | 재검 / 재검 / 재검 | 재검 | 합격 / 합격 / 합격 |
| 보고서·통합 문서 `report_tables.make_inspection`, 사진별 현재 판정 | 재검 / 재검 / 재검 | 해당 없음 | 합격 / 합격 / 합격 |
| 평가표 `evaluation_records.read_records`, `evaluation_sheets.figures` | 재검 / 재검 / 재검 | 미실행 | 합격 / 합격 / 합격 |
| 실시간 사본의 폴더 선택 `watch_copy_label` | 재검 / 재검 / 재검 | 해당 없음 | 합격 / 합격 / 합격 |
| 판정별 복사 `sorted_copy`와 기존 파일 재대조 | 재검 / 재검 / 재검 | 해당 없음 | 합격 / 합격 / 합격 |
| 웹훅 `decision_records._published`, 전달 대역 | 재검 / 재검 / 재검 | 발송 직전 재검 | 합격 / 새 합격 발송 보류² / 합격 |
| 메일 `alert_mail.enqueue` | 변경 건수는 C1 참조 | 라인 입력 중단 발송 0 | 개별 사진 합격 통보가 아님 |
| 직접 예측 `routes.predict` → `judge_single` | 새 요청 200, REVIEW · pass_candidate_held | 재전송 403 | 저장한 확정은 새 예측의 입력이 아님 |
| 도우미 사진·기록 `Runtime.compact`, `standing_verdicts` | 재검 / 재검 / 재검 | 재검 | 합격 / 합격 / 합격 |
| 도우미 검사 요약 `Runtime.compact` | OK 1 / OK 1 / REVIEW 1 | 해당 없음 | OK 1 / OK 1 / OK 1 |

¹ 라인 시험의 판정일이 실행일과 다릅니다. 오늘 전체가 0건이라 이 값으로 대기 집계까지 검증할 수는 없습니다.

² `operations_status`에서 `restoredPasses`는 재전송을 요청하기 전에 읽었습니다. 복원 후 합격 통보를 새로 발행하면 백업 이후에 나온 불합격을 덮을 수 있어 보류합니다. 대기열을 비우고 새로 통보한 사진에서 전송과 일반 대기 모두 0건이어서 통상 시험의 `notice` 도우미는 실패했습니다. `restored_passes.py:6`과 `test_a_told_pass_is_not_sent_again_after_a_restore`에 따른 처리입니다. 화면과 파일의 판정은 합격으로 남습니다.

- 구판 모델 단독 합격은 상세 행에서 `automatic_pass_not_offered`, 새 사진은 `pass_candidate_held`입니다. 구판의 보고서 표지에 확인 없이 자동 합격한 사진은 0장입니다. 재검률 0%는 검사 당시 처음 재검 비율입니다(`ft-resultcounts-1-2026-12-22.md`의 검사 보고서 항목). 합격 수와 필터가 상세와 다른 곳은 설계 10.4절의 후속 범위라 새 결함으로 세지 않았습니다.
- 평가표는 대상 선정 시점과 기준을 고정해 기록을 읽고 수를 셌습니다. 도우미는 모델에 전달할 구조화된 값을 확인했습니다. 브라우저, 생성한 자연어 답, 실제 장비·메일 서버, 모든 모델 유형과 구판의 모든 상태 조합은 실행하지 않았습니다.

## F. 잠금을 닫은 상태의 기존 시험

`backend/conftest.py:123`의 `opened_release`가 아무것도 열지 않도록 `--shipped-release`로 실행했습니다. 요청한 20개 파일 가운데 기존 파일 실행 상한이 10개여서 A의 `test_release_lock_line.py`를 제외하고 9개 파일의 15개 시험 함수(매개변수 포함 21건)를 실행했습니다. 모두를 파일 단위로 실행한 결과는 아닙니다.

| 파일(`backend/tests/test_`와 `.py` 생략) | 출시 값의 결과 |
|---|---|
| acceptance_clock | 시각을 바꾸기 전부터 전수 확인이라 표본만 확인하는 상태로 들어가지 못함 |
| team_restore_decisions | 출처 없는 다섯 행 또는 라인 한 행이 있어 복원 거절. 설계 2.1절과 같음 |
| field_tally_2026_12_24 | 불량을 39건으로 바로잡아도 이전부터 전수 확인이라 다시 닫는 통보 없음. 97건에도 전수 확인 유지 |
| inspection_region | 검사 실패. 시험 대역이 `certification`을 돌려주지 않아 `designation.py:1581`에서 키 오류. 실제 `pass_criterion`은 1666행에서 이 값을 만듦 |
| normal_label_upgrade | 기존 정상 이름표·분류 역할·구형 자료 사전 확인·업데이트 뒤 정상 종류 시험 통과 |
| reason_of_the_photo | 두 경우 중 하나에서 예전 보류 문구 대신 출시 문구. `test_the_sentence_of_a_held_candidate`에서 정한 대로임 |
| model_input_orientation_2026_12_22 | 새 학습 기준은 `held`. 과거 학습 사진이 사라지면 평가 상태가 `unaffected` 대신 `inputs`이고 합격은 보류 |
| evaluation_sheet_basis | 사진을 비교할 수 없는 불량 97장 외에 합격 후보 20장이 미확정으로 남음. `ready`가 만든 후보 수와 같음 |
| evaluation_orientation_2026_12_22 | 사진 방향의 영향을 받지 않아도 모델이 혼자 통과시킨 사진 0장, 재검 1장 |

나머지 11개는 실행 상한 때문에 코드로만 확인했습니다. `evaluation_identity_2026_12_29`, `model_without_the_good_class_2026_12_26`, `legacy_decision_projection`, `upgrade_precheck_unread_2026_12_24`, `unreadable_files_2026_12_24`, `acceptance_input`, `acceptance_object_ids`, `backup_restore_review_2026_12_22`, `backup_while_writing_2026_12_24`, `inspection_throughput_equivalence`, `held_files_2026_12_27`입니다. 복원 안내는 B의 실제 복원 과정에서 관찰했습니다(A1).

## 실행 기록

개발 서버 `mvr`에서 한 번에 한 작업만 실행했습니다. 첫 명령은 기본 파이썬을 찾지 못해 수집 전에 끝났습니다. 프로젝트 인터프리터로 다시 실행했습니다.

- A·B·D 탐색과 `test_release_lock_line.py` 일부는 통과 25, 실패 3, 건너뜀 0, 선택 제외 17입니다. 복원 두 경우는 시험의 작업 원장 위치, 프로젝트 100개는 시험의 기록 삽입 위치 문제였습니다. 위치를 바로잡은 뒤 세 경우 모두 통과했습니다.
- 복원·사본·통보·직접 예측·프로젝트 100개와 위 F의 아홉 파일 일부를 `--shipped-release -p no:mv_free_apps`로 실행해 통과 29, 실패 11, 건너뜀 0입니다. 실패 11건은 F의 결과입니다. 탐색 시험 일부는 관측값을 출력하므로 통과 수만으로 제품 적합을 판단하지 않았습니다.
- 탐색용 함수는 최종 시험 파일에서 삭제했습니다. 아래는 두 실행의 실패 식별자입니다. 실행을 마친 시험·측정 프로세스와 자식은 종료됐습니다. 후속 실행은 대기 중에 연결을 종료했습니다. 추가 서버 실행을 중단하라는 지시에 따라 원격 대기 종료 확인과 서버 작업 사본 정리는 남았습니다.

```text
backend/tests/test_crosscheck_locks_merge_2026_12_29.py::test_exits[True-restore]
backend/tests/test_crosscheck_locks_merge_2026_12_29.py::test_exits[False-restore]
backend/tests/test_crosscheck_locks_merge_2026_12_29.py::test_odd[many]
backend/tests/test_reason_of_the_photo.py::test_a_photo_keeps_the_reason_of_the_model_that_judged_it[to a model without a cutoff]
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_new_training_records_its_rule_and_needs_no_look_at_its_photos
backend/tests/test_model_input_orientation_2026_12_22.py::test_an_unreadable_training_photo_counts_as_turned
backend/tests/test_evaluation_sheet_basis.py::test_caught_defects_whose_photos_cannot_be_compared_do_not_carry_the_conclusion
backend/tests/test_team_restore_decisions.py::test_an_unreadable_first_time_cannot_create_a_false_latest_decision
backend/tests/test_team_restore_decisions.py::test_receipt_identifies_the_archive_actually_used_and_the_latest_first_decision
backend/tests/test_evaluation_orientation_2026_12_22.py::test_no_photo_is_passed_without_a_person_on_an_affected_evaluation[False]
backend/tests/test_field_tally_2026_12_24.py::test_a_start_counts_each_rule_once_and_repairs_what_differs
backend/tests/test_field_tally_2026_12_24.py::test_what_opened_or_missed_in_a_start_is_told_once
backend/tests/test_acceptance_clock.py::test_a_sample_check_deadline_is_overdue_when_the_clock_jumps_either_way
backend/tests/test_inspection_region.py::test_run_holds_passes_when_the_model_was_not_evaluated_with_the_region
```

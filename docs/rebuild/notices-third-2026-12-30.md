# 12월 30일 판정 정정 통보 3차 확인

W1 `93ffdba077`, W2 `71919d3d63`. 공동 기준점 `ab8749a584`까지 합친 코드 `a9b901f343`.
공동 브랜치와 충돌 없음. 통보 확인이 삭제 등록보다 앞서는 순서를 확인했다. 자체 커밋 정리 때 새 테스트 파일 끝의 충돌 두 번은 W1의 삭제 사례와 W2의 대기 사례를 모두 유지해 해결했다.

## W1 · 삭제
- 비교 전 삭제하면 합격만 나가던 사진은 이제 재검 한 건으로 끝난다. 비교 대기 없이 재검을 먼저 보낸 경우와 비교 실패 후 재검을 보낸 경우에는 더 높은 번호의 합격이 따라갔다. 이제 두 경우 모두 재검 한 건만 남는다.
- 검사 삭제가 비교와 같은 잠금을 잡고 대상이 100장 이하면 한 번에 비교한다. 그보다 많거나 쓰기가 실패하면 원장에 재검과 두 사유(`changed_evidence`, `record_unmatched`)를 기록한다. 원래 불합격은 유지한다.
- 사진은 열 수 없고 처리할 재검 목록에서 빠진다. 판정 기록과 삭제 검사 요약에 재검으로 남는다. 당일 미결 1장으로 집계하며 deletedPending 및 openDeletedReviews에 포함된다.
- 프로젝트 삭제 전에는 대기 중이거나 이미 전송한 합격의 정정만 한 차례 시도한다. 수신처가 응답하지 않으면 409 `corrections_pending`과 `details.count`를 반환하고 원본과 전송 대기를 유지한다.
- “전송하지 못한 판정 정정 통보가 N건 있어 프로젝트를 삭제하지 않았습니다. 전송이 끝난 뒤 다시 승인하거나 설정에서 통보를 해제하십시오.”
- 수신 확인 뒤 다시 승인하면 삭제된다. 수신처를 해제하면 `removed.undeliveredCorrections`에 미전송 건수가 남는다. 애초 수신처가 없던 프로젝트는 그대로 삭제된다. 프로젝트 밖에는 대기열도 주소도 키도 남기지 않는다.
- 개발 서버 mvr, 1·100·2,000장 순으로 비교 잠금 0.215·0.460·5.639초(1분 부하 41.7·43.2·42.8). 100장 초과 시 원장 처리로 변경 후 0.149·0.361·1.857초(37.3·39.7·34.9).

## W2 · 대기
- 다른 프로젝트의 작업만 있어도 5초마다 연장되던 대기를 해당 프로젝트와 사진의 실제 대기·진행 중 작업으로 한정했다. `ACTION_WAIT_SECONDS=5`는 기존 재조회 한 번에 해당한다.
- 대기 중 held=1로 집계하고 원장에 만료 시각과 재검 본문을 남긴다. 만료되면 그때까지 아는 사유로 보내고 이후 비교 결과는 더 높은 noticeRevision으로 보낸다.
- 작업 없이 이름이 남는 경우는 `_later` 시작 실패, `idle(drop=True)`, `_name` 등록과 예약 사이, 프로젝트 조회 실패, 비교 전·실패·건너뜀의 `_found`와 `OWED`, 재시작 때 남은 `OWED`, 잠긴 파일의 `_put_off`다.
- 개발 서버 mvr, 앞선 10개 프로젝트에 각 1장씩 비교. 기본 배포 3.252초(부하 37.9), opened_release 3.219초(45.0). 0.25초마다 전송을 시도했다.

## 검증
- 각 실행은 당시 커밋 기준이다. 마지막 공동 병합 뒤 전부 다시 실행하지 않았다. 도우미 승인 내역이 정정으로 바뀌면 기존 재검증 절차에서 다시 승인을 요구할 수 있다. 승인 화면은 변경하지 않았다.
- 파일별 경로는 [실행 파일 목록](notices-third-files-2026-12-30.txt)에 기록했다. 새 사례는 측정 3건(기본) 외에 모두 기본과 opened_release에서 확인했다. 재시작 사례는 실제 작업도 예약하도록 고쳤다.
- mvr `test_crosscheck_notices_2026_12_30.py` 24 통과. `test_notices_third_2026_12_30.py` 25 통과.
- 앞선 mvr에서 측정 3 통과, 새 파일 24 통과 1 실패. `backend/tests/test_notices_third_2026_12_30.py::test_dropped_work_cannot_keep_its_notice[opened_release]`는 플러그인 없이 단독 1 통과. 모의 대기열의 조건 변수를 분리했다.
- mvr `test_unreadable_action_2026_12_25.py` R661 포함 249 통과. `test_journey_notices_2026_12_30.py` 65 통과.
- mvr 호스팅 제외 파일 `test_crosscheck_assistant_door_2026_12_25.py` 7 통과, `test_crosscheck_assistant_merge_2026_12_29.py` 6 통과, 예상 실패 4.
- mvg pytest 52689054902 1,534 통과, 예상 실패 19, 건너뜀 15, 실패 2. 아래 두 건을 포함한 단일 프로세스 재실행 52696548641 17 통과.
- `backend/tests/test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row`에 새 정정 경로를 등록했다.
- `backend/tests/test_assistant_project_removal.py::test_a_lock_that_the_server_makes_meanwhile_does_not_refuse_the_removal`의 미리보기 실패는 재현되지 않았다.
- mvg pytest 52700083649(2bedb9c164) 30개 파일 재실행 1,536 통과, 예상 실패 19, 건너뜀 15, 실패·오류 0. mvg web 52697565345(f3a24eabb7) 타입 검사·린트·단위 테스트·빌드 성공(건수 미출력).
- 전체 백엔드와 브라우저는 실행하지 않았다. 직접 시작한 mvr·pytest·mvg는 모두 종료했다. 서버에 확인용 셸만 남은 것을 확인한 뒤 mvr --drop을 마쳤다.

## 두 번째 검토 뒤 수정 · 12월 30일
- W3·W4 `fa611565bd` — 화면에서 먼저 읽지 않은 판정도 삭제할 때 이력을 읽는다. 재검 수를 보내지 않고 삭제한 검사의 합격은 전송 전이든 전송 뒤든 재검으로 끝났다. 수신처가 응답하면 프로젝트 삭제도 첫 승인에서 정정 후 끝났다.
- W5 `927caa3042` — 삭제 응답에만 있던 미전송 정정 건수를 승인 전과 삭제 후에 표시하고 `deleted-projects.jsonl`에 기록했다. 0건이면 안내를 생략하고, 모르면 확인할 수 없다고 밝힌다. 변경된 판정은 수신처에 직접 알리도록 안내한다. 미리보기는 전송하거나 작업을 예약하지 않는다.
- W6 `915204a993` — 최대 5초의 비교 대기는 설정을 읽지 못한 통보 수에서 뺐다. W7 `1aa3d620b4` — 권한은 그대로 두고 거절 사유에 “서버 관리자는 설정에서 통보를 해제할 수 있습니다.”를 넣었다.
- `b924811470` — 업데이트 때 통보 이력과 대기 중인 합격에서 채우는 `notice_pass_due`를 전송 기록으로 분류했다. 권한이나 판정을 결정하지 않아 설정 비교에서 제외한다. 새 저장소는 없다.
- 개발 서버 mvr `1aa3d620b4`에서 독자 44, 자체 27, test_opened_server 4, test_service_text_encoding 5, test_release_gate 59 통과. test_one_verdict_at_every_exit 433 통과, 예상 실패 14, 실패 1.
- `backend/tests/test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row`가 목록에 없는 `held_now.model_stops` 때문에 실패했다. 플러그인 없이 단독으로도 실패했고, 목록을 고친 `201d4e6ee4`를 적용해 단독 1 통과했다.
- mvr `b924811470`에서 test_upgrade_changes_2026_12_23 101, test_upgrade_comparison 55 통과. 첫 웹 실행에서 도구가 없어 npm ci 후 서식·타입·린트와 단위 검사 68건 통과(messages.lifecycle 9, HTTP 43, 모의 API 16).
- 같은 코드로 mvr Chromium 모의 화면 6건 통과. 1366×768과 1920×1080에서 오늘 화면의 프로젝트 삭제 확인 창(2건·미확인·0건)과 삭제 후 2건 안내를 확인했다.
- 공동 기준점 `6c18124602`와 이후 `294a77d12f` 모두 충돌 없이 병합했다. mvr 최종 코드 `a1f7db9b46`에서 독자 44, 자체 27, 두 목록 검사 각 1로 73 통과. 두 타입 생성 결과 일치, 웹 서식·타입·린트 및 단위 68건 다시 통과했다.
- 전체 백엔드, 실제 수신처와 팀 서버 브라우저, 호스팅 검사는 실행하지 않았다. 최종 병합 후 위 73건 외 백엔드와 브라우저는 재실행하지 않았다. pytest·웹 검사·브라우저·미리보기 서버 종료 후 확인용 셸만 남은 것을 확인하고 mvr --drop을 마쳤다.

## 세 번째 검토 뒤 수정 · W8–W13

공동 기준점 `90da2e207f`를 충돌 없이 합쳤다. 제품과 백엔드 사례는 `2553d5736a`다. 독자 파일은 예상 실패 표시 7개(8건)만 뺐다. 표와 저장소, 설정 키는 추가하지 않았다.

| 규칙 | 적용한 곳 | 출하 상태에서 추가한 표 형식 시험 (`test_removal_notices.py`) |
| --- | --- | --- |
| 1. 읽지 못한 수는 미확인으로 남긴다 (W8·W10·W11). | 검사 파일이 손상되면 `carried.settle_from_ledger`가 장부에서 찾은 합격을 재검으로 바꾼다. 장부 유실·손상, 판정 손상, 집계 실패는 `null`이다. 수신처가 있으면 미확인을 확인하고 승인해야 한다. 전송할 수 있는 정정은 먼저 보내고, 실패하면 `corrections_pending`으로 거절한다. | `test_known_delivery_and_unknown_loss`는 6가지 상황에서 미리보기, 거절, 재승인, 응답과 삭제 기록을 확인했다. 미확인 건과 전송할 건이 함께 있을 때도 실패한 통보는 같은 번호로 다시 보냈다. |
| 2. 승인한 수와 판정 번호를 대조한다 (W9·W12·W13). | `decision_records.corrections_on_removal` 하나로 미리보기, 삭제 요청, 응답, `deleted-projects.jsonl`, 도우미 카드와 결과를 채운다. 화면에서 확인한 내용과 다르면 409 `project_removal_changed`다. 도우미는 정정 전에 카드를 대조하고 정정으로 바뀐 검사와 장부를 반영해 폴더를 옮기기 직전에도 확인한다. | `test_real_assistant_approval_and_delivery`는 실제 도우미 요청부터 승인, 결과, 기록까지 5가지 상황을 확인했다. 첫 승인으로 재검을 보냈고 외부 변경 거절 시험도 통과했다. |
| 3. 미전송 내역을 다시 읽을 수 있게 한다. | 서버가 판정 번호를 정렬해 앞 5개와 나머지 건수를 ‘외 n건’으로 보낸다. 삭제 기록에 같은 번호와 문장을 남긴다. 오늘 화면은 미전송 또는 미확인 안내를 직접 닫을 때까지 유지한다. | `test_bounded_decision_list_and_stale_approval`는 1·2·10건의 번호와 문장, 이전 승인 거절을 확인했다. |

단일 검사 삭제는 장부와 대기열을 남긴다. 검사 파일 자체가 손상되면 종전처럼 복구를 안내한다. `team_restore.begin_restore`는 기존 자료 위에 복원하지 않는다. 폴더 이전 시 장부가 따라가고, 복원 시 주소를 비워도 대기열은 남는다. 도우미의 다른 삭제·제외·취소 카드는 프로젝트 장부를 지우지 않는다. 같은 문제가 더 있는지는 이 경로들의 코드와 독자 사례 범위에서 확인했다.

개발 서버 mvr에서 425건 통과, 실패·건너뜀·예상 실패 각 0건이다. 아래는 파일별 통과 수다.
- `test_crosscheck_notices_2026_12_30.py` 58, `test_notices_third_2026_12_30.py` 27, `test_removal_notices.py` 14, `test_assistant_project_removal.py` 16, `test_assistant_subscription.py` 15.
- `test_upgrade_changes_2026_12_23.py` 101, `test_upgrade_comparison.py` 55, `test_opened_server.py` 4, `test_service_text_encoding.py` 5, `test_release_gate.py` 59, `test_site_time_guard.py` 71.
- 개발 중 실패 후 통과한 자체 사례는 `backend/tests/test_removal_notices.py::test_known_delivery_and_unknown_loss[missing]`, `backend/tests/test_removal_notices.py::test_known_delivery_and_unknown_loss[record]`, `backend/tests/test_removal_notices.py::test_real_assistant_approval_and_delivery[unknown]`, `backend/tests/test_removal_notices.py::test_real_assistant_approval_and_delivery[ledger]`, `backend/tests/test_removal_notices.py::test_real_assistant_approval_and_delivery[missing]`, `backend/tests/test_removal_notices.py::test_real_assistant_approval_and_delivery[off]`다. 뒤 두 사례는 플러그인을 끈 재실행에서 통과했고, 정기 발송과 승인 시 발송이 겹치지 않게 시험에서 전송 시점을 정한 뒤 기본 환경에서도 통과했다.
- mvr에서 API·웹 타입과 도우미 적용 범위 생성 결과가 일치했다. Prettier·tsc·ESLint 통과. 웹 단위 406개 파일에서 3,789건 통과, 예상 실패 4건, 실패·건너뜀 0건. Chromium 모의 화면 6건 통과. 1366×768과 1920×1080에서 오늘 화면의 삭제 승인(2건·미확인·0건)과 삭제 후 안내(2건·미확인)를 확인했다.
- `3d199795dd`에서 응답 유실·재승인 브라우저 시험이 정정 내역도 대조하도록 했다. 팀 서버와 모의 공급자로 두 사례 및 1920×1080의 승인·결과 확인은 통과했다. 임시 시험 `판정 정정 통보 1366`은 처음에는 패널을 열지 않아 시간 초과, 다시 실행하니 홈으로 돌아갈 때 패널이 저절로 접혀 실패했다. `d0e557e677`에서 정정 안내가 있는 승인에 기존 패널 유지 속성을 적용했다. mvr 재실행에서 1366×768 1건, `RunTimeline.test.ts` 162건 및 tsc·ESLint·Prettier가 통과했다. 두 크기 모두 앞 5건과 ‘외 2건’이 승인과 결과에 잘 보였다.
- 판정 장부를 열 수 없어도 삭제와 도우미의 프로젝트·사진 목록 미리보기에는 실제 설정의 권한을 확인해 접근시킨다. 장부가 전부 사라지면 판정 번호까지 복원할 수는 없다. 전체 백엔드, 외부 수신처, 별도 폴더 이전 실험과 호스팅 검사는 실행하지 않았다. 마지막 화면 수정 뒤에는 위 재실행만 했다. pytest·웹 검사·브라우저·미리보기·팀 서버가 종료돼 확인용 셸만 남았고, 두 포트가 닫힌 것을 확인한 뒤 mvr --drop을 마쳤다.

## 합친 뒤 도우미 삭제 승인 재확인

`dc658349ab`에서 바로 작업했다. 개발 서버(mvr)에서 카드와 승인 때 읽은 값을 비교했다. `notice_corrections`가 처음부터 있던 경우에도 `DecisionIndexFill`이 잘못된 UTF-8을 읽고 `CarriedCompare`가 두 읽기 사이에 검사에서 판정을 복원하면 412가 났다. `damaged_decisions`가 0건에서 1건으로 늘고 `version`이 달라졌으며 `second_checks`와 `undecided`가 각각 미확인에서 0으로 바뀌었다. 정정 건수는 계속 미확인이었다. 도우미의 두 번째 `_sensitive_target`이 먼저 거절했고 `guard_removal`에는 도달하지 않았다.

- `a9b1195280`에서 원래의 `test_real_assistant_approval_and_delivery[unknown]` 단독 실행은 카드 전에 복원이 끝나 1건 통과했다. 두 읽기 사이에 복원을 넣자 임시 시험 `backend/tests/test_removal_notices.py::test_recovered_between`이 같은 세 항목으로 실패했다(1건). 합친 뒤 임시 시험 `backend/tests/test_removal_notices.py::test_join_probe[present]`가 실패했다(4통과 1실패, 플러그인을 끄고 재현한 묶음 2통과 1실패). 두 변경이 들어오기 전부터 순서에 따라 일어나는 제품 오류다.
- `_open_work`의 병합은 맞다. SQL과 읽을 수 있는 행은 같은 판정 기준을 쓰고 본문은 바이트로 읽는다. 이름에 손상된 바이트가 있으면 JSON을 읽는 단계에서 멈추므로 두 수 모두 미확인이다. 합계에서 그 행을 빼거나 합격으로 세지 않는다.
- `129bd781ee1c`에서 삭제용 읽기는 상태 표시용 `notice_corrections`만 빠졌을 때 원본을 그대로 읽는다. 복사본에서 손상된 본문을 JSON null로 바꾸면 원본을 대조할 수 없다. 미리보기와 쓰기 연결 모두 `corrections_on_removal`로 같은 합격 통보 기록을 읽는다.
- 도우미는 정정 건수가 미확인이고 보관된 원문과 시각, 검사, 다른 판정과 나머지 승인 내용이 같을 때만 새로 복원된 판정으로 대기 건수가 드러나는 것을 허용한다. 복원된 본문도 따로 대조한다. 카드에 보인 수를 유지하고 삭제 요청에는 방금 확인한 판정을 넘긴다.
- `OSError`는 파일 접근 실패, `ValueError`는 값이나 형식 오류, `sqlite3.Error`는 장부를 읽거나 잠그지 못한 경우에도 난다. 셋 모두 변경의 증거가 아니다. 마지막 대조 전에는 422 `removal_unavailable`로 자료 확인과 관리자 문의를 안내한다. 용량 부족과 대조 뒤의 오류는 기존 처리를 따르고, 실제 불일치만 412다.
- 출하 상태에서 화면 요청과 도우미 승인 각각 표가 없는 상태, 승인 사이에 만든 상태, 처음부터 있는 상태를 확인했다. 정정 건수와 번호, 안내 문장을 카드·응답·삭제 기록까지 대조했다. 색인 작성과 복원을 사이에 넣은 승인, 복원 뒤 수정 거절과 세 예외도 시험했다. 수정 중 선별 실행은 18통과, 7건 제외였다.

개발 서버(mvr)에서 `129bd781ee1c`의 지정 파일 15개를 한 프로세스로 실행했다. 649건 통과, 예상 실패 2건, 실패·건너뜀 0건이다. 처음 보고된 `test_real_assistant_approval_and_delivery[unknown]`도 통과했다.

| 파일 (`backend/tests/`) | 통과 |
| --- | ---: |
| `test_removal_notices.py` | 25 |
| `test_crosscheck_notices_2026_12_30.py` | 58 |
| `test_notices_third_2026_12_30.py` | 27 |
| `test_assistant_project_removal.py` | 16 |
| `test_assistant_subscription.py` | 15 |
| `test_crosscheck_longlocks_2026_12_30.py` | 48 |
| `test_list_waits_2026_12_30.py` | 27 |
| `test_crosscheck_listwaits_2026_12_30.py` | 66 |
| `test_journey_notices_2026_12_30.py` | 65 |
| `test_life_sentences_2026_12_30.py` | 62 |
| `test_upgrade_changes_2026_12_23.py` | 101 |
| `test_opened_server.py` | 4 |
| `test_service_text_encoding.py` | 5 |
| `test_release_gate.py` | 59 |
| `test_site_time_guard.py` | 71 |

기존 LR3 예상 실패는 `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_cause_put_right_gives_the_photos_back[criterion-False]`와 `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_cause_put_right_gives_the_photos_back[good label-False]`이다. 두 표시를 그대로 두었다. 모든 동시 실행 순서나 여러 구형 표가 동시에 빠진 장부까지 입증하지 않았다. 전체 백엔드와 변경 없는 웹은 실행하지 않았다. 시험을 마치고 작업 폴더의 프로세스 목록에서 확인용 셸만 남은 것을 확인했다. 셸 종료 후 개발 서버 작업 사본을 지웠다.

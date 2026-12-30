# 검사 저장 도중 목록이 멎는 문제 · 2026-12-29

저장하는 쪽은 검사 파일을 잠그고 판정 장부가 풀리기를 기다렸습니다. 장부를 읽는 쪽도 검사 파일을 기다리면 약 5초간 양쪽이 멎고 같은 검사의 다른 화면에서도 503이 났습니다.
이제 일반 화면에서 잠긴 검사 파일을 만나면 판정 장부부터 놓습니다. 남은 시간 안에서 기다렸다가 응답을 보내기 전에 다시 읽습니다.
기다려도 원본과 변경 이력을 확인할 수 없으면 합격을 보류합니다. 오래된 사본과 손상된 파일도 기존대로 보류합니다.
서버가 두 파일을 예약하면 검사 종류만 기억합니다. 파일을 먼저 읽고 잠긴 경우에만 장치 번호와 파일 번호가 맞는 값을 씁니다. 설정만 바꾼 경우도 다시 읽고, 연결이 닫히면 값을 지웁니다. 두 파일을 저장하는 순서와 한 번의 커밋, 저널 방식, 저장 형식은 그대로입니다.

## 검사 파일을 여는 곳

|여는 곳 또는 호출자|기존 잠금과 대기|지금|
|---|---|---|
|decision_records.restore_sorting ← drift_watch 두 곳, field_learning, project_removal, second_check_raise|장부의 다음 행을 남겨 두고 최대 5초|즉시 읽거나 저장 중인 검사 종류 확인|
|같은 함수 ← decision_records, drift, evaluation_records, notice_follow, operation_trends|행을 다 읽었어도 호출자의 장부 트랜잭션이 남을 수 있음, 5초|기다리지 않고 위와 같이 확인|
|decision_records._ends_with_the_second|문서에 넣을 장부 행을 읽는 중 1초|바로 일반 문구 사용|
|pass_stops.Stops._original ← _kept, _original_stop, _actions_read|목록·알림·합격 확인의 장부 트랜잭션이나 커서, 5초|바로 확인 불가|
|pass_stops._inspection → carried.follows|같은 검사면 이미 열린 연결, 다른 검사면 0.25초|다른 검사도 기다리지 않고 확인 불가|
|carried._original, _source_facts|이전 기록 이관 또는 inspection.work가 장부를 예약한 채 30초|즉시 중단, 장부를 닫은 라인 요청은 기존대로|
|drift_watch._receipt|옛 장부의 순번을 매기는 중 5초|모르면 해당 입력에 넣지 않음|
|live_copies._started, _digests|복사 기록 처리 중 또는 공개를 맡긴 쪽이 장부를 잡고 30초|시작일 미상, 잠겼을 때 일부 지문만으로 판단하지 않음|
|held_now._run_name ← name_words ← inspection.shown_photo, review_region|다른 검사에서 불합격한 사진의 표시 이름을 판정 트랜잭션 중 조회, 기본 30초|여전히 기다림. 읽기 전용으로 즉시 시도하고 이름만 생략 권고|
|inspection.connection, preview_connection, csv_chunks, inspection_counts, pass_releases.trial|검사부터 열고 필요한 경우 장부 연결|동일|
|carried._mark, _reread, return_to_review, _as_it_reads, drift_watch.recheck|장부 목록을 다 읽었거나 검사부터 예약|동일|
|live_copies._receipt_from_list, _took_by_receipt, _by_receipt, to_move, _damaged, _watches, _photos, _open|장부를 놓았거나 검사부터 열고 장부 연결|동일|
|review_queue.entries·second_in_review·undo_agreement·_act, explanation_access._asked_of, second_check_raise._read·_follow|장부를 분리하거나 행을 모두 읽은 뒤, 쓰기는 검사부터|동일|
|access.require_own_answer_first, explanations._inspection_source, photo_tiles.display_item·_region, field_learning._inspection_name·record, inspection_evidence._earlier|장부를 잡지 않은 상태|동일|
|evaluation_newness._run_pixels, lifecycle.archive_inspection, leaving.holds, operations_status._watch_source, report_tables.make_inspection·issuing|별도 저장소만 열었거나 장부를 놓은 뒤 또는 검사부터|보고서는 먼저 장부 연결만 열고 검사 파일의 같은 시점에서 변경 표시를 확인|
|model_timing.recent_inspections, ledger_mark._judged, unstarted._broken_rows|파일 상태 확인 또는 대기 없이 조회|동일|
|unstarted._reads_again|장부를 잡지 않고 복구된 검사만 재확인|동일|
|record_wait._Reading._wait|없음|먼저 장부와 검사 파일을 닫고 5초에서 남은 시간만 대기|
|inspection.status·inspection_results·csv_chunks, report_tables.make_inspection → review_claims._ledger 등|검사를 읽는 중 장부를 처음 열 때 인덱스를 다시 만들 수 있었음|검사 읽기 전에 장부 연결을 준비하고 같은 스레드에서만 재사용|

second_check_raise의 분류 복원은 공통 함수에서 고쳤습니다. 설정과 장부를 함께 여는 calibration은 설정만 쓰며 sheet_changes는 조회합니다. 변화 감시와 복사 기록의 별도 저장소에서도 두 파일을 함께 바꾸는 같은 경로는 찾지 못했습니다.

## 무엇을 기다렸는가
- 개발 서버(mvr) 부하 20.85~32.26에서 장부 커서나 트랜잭션을 남기고 저장을 붙잡았습니다. 종전 6곳은 5.005~5.038초가 걸렸습니다. 시험에서는 30초 한도를 5초로 줄였습니다.
- 초기 동시 조회는 복사 파일을 쓰지 않고 두 데이터베이스만 계속 갱신했습니다. 부하 34.68에서 15건 중 503이 7건, 최장 10.160초였습니다. 이후에는 복사 파일을 디스크에 반영할 때마다 쉬지 않고 두 파일을 갱신하며 초당 사진 한 장을 넣었습니다.
- 260f06267의 사진 설명 조회는 개발 서버(mvr) 부하 20.92~21.98에서 2.379초가 걸렸습니다. 이 중 inspection_counts._parts에서 1.631초 동안 기다렸습니다.
- inspection.py:1641의 사진 저장과 시험의 복사 기록(test_lock_order_2026_12_29.py:315, 변경 뒤 363행)이 0.166~0.202초씩 번갈아 파일을 잠갔습니다. 중간에 두 잠금이 풀리는 것을 확인했습니다.
- 첫 조회 때는 대기 한도를 그대로 두고 5밀리초 간격으로 다시 시도합니다. 고친 경로에서는 장부를 잡은 채 검사 파일을 열 때 0초를 유지합니다. 바뀐 시점의 자료를 계속 읽을 수 없다는 오류는 되풀이하지 않습니다.
- 변화 감시 저장소는 drift_gate.py:62에서 저장합니다. 부하 39.34로 시작한 3회에서 finish(127행) 최장 0.264초, number(112행) 0.251초였습니다. 감시 내용을 저장하는 동안 장부를 다시 열지 않습니다.
- 같은 3회의 검사 저장은 최장 0.353초, 복사 기록은 0.437초였습니다. 앞서 부하 32에서 사진 목록이 5.016초 만에 503을 낸 순간과 감시 오류의 실제 점유자, 대량 처리 때의 4.33초 원인은 확인할 수 없었습니다.
- 저장 쪽은 시험용 숫자만 바꾸고 조회 쪽은 검사 두 건의 사진·요약·보고서, 당일 운영, 판정 요약·검색·추이·목록을 비교했습니다. 다시 읽기 전 부하 37.86~39.09에서 33회 중 3회(보고서 2회, 목록 1회)가 달랐습니다.
- 다시 읽기를 적용한 ecf5e4772의 mvr 3회는 부하 39.34로 시작해 도중에 51.21까지 올랐습니다. 99회 중 달라진 답은 0회, GET 396건에서 503은 0건, 최장 각 1.748초, 0.889초, 1.058초였습니다.
- 개발 서버 부하 36.64~47.41에서 검사 파일을 5초 내내 잠갔습니다. 판정 목록은 9회 모두 재검을 표시했고 첫 조회와 대기, 마지막 조회까지 최장 5.038초 걸렸습니다.
- 세션 사용 기록과 요청 집계는 다시 읽는 범위 밖에 있어 GET이 한 번만 기록됩니다. 길이가 없는 응답과 첨부파일은 처음부터 한 번만 만들고 보냅니다.
- 앞선 사진의 원본이 잠시 잠겼을 때는 새 사진을 다시 판정해 불합격을 이어받았습니다. 처리 오류나 재검으로 끝나지 않았습니다. 잠긴 원본을 1,000번 물어도 오류 추적 기록은 없었습니다.
- 합격 해제 질문에서 직접 내용을 바꾸는 곳은 찾지 못했습니다. 알림을 보내지 않아도 뒤에서 비교한 설정을 notice_place에 적으므로 그 표시가 최신이 된 다음 모든 표를 비교합니다.

## 다시 확인한 결과
- 개발 서버(mvr)에서 test_lock_order_2026_12_29.py를 세 번씩 실행했습니다. 장부를 잡고 검사 파일을 기다리거나 검사 트랜잭션 중 새 장부를 여는 곳과 완성된 장부를 다시 열 때의 쓰기를 검사합니다. ecf5e4772는 통과 57, 예상 실패 3입니다. ab2d15042는 통과 57, 실패 6, 예상 실패 3입니다. 경로 검사에서 시험용 잠금까지 요청으로 센 오류를 고쳤습니다.
- 618cb74ee의 세 번은 부하 36.30~41.02에서 통과 62, 실패 1, 예상 실패 3입니다. 별도로 상태 조회 2건과 비공개 점검 11건이 통과했습니다. 예상 실패는 위 표의 held_now._run_name을 확인한 `backend/tests/test_lock_order_2026_12_29.py::test_commit_does_not_wait_for_its_reader[other_name]`입니다.
- 같은 세 번의 시험에서 달라진 답은 99회 중 0회, 503은 396건 중 0건입니다. `backend/tests/test_lk_second_2026_12_29.py::test_every_project_page_during_commits`에서 변화 감지가 한 번 2.311초 걸렸습니다. 장부의 표 목록에서 0.729초, held_now._by_picture에서 0.182초와 0.629초를 기다렸습니다.
- held_now.read는 이제 한 번에 읽습니다. 호출자가 시작한 조회는 끝내지 않고, 직접 시작한 조회는 바로 닫습니다. 변화 감시도 같은 연결로 장부를 확인합니다.
- 판정 요약(decision_summary), 변화 감지(drift_report), 감시 알림(drift.queue_alerts), 검토 대기 목록(review_queue), 홈·검사 목록·보관·사진 필터(Held.of)는 한 응답에서 장부를 여러 번 읽습니다. 추이와 판정 검색은 이미 한 시점에 읽습니다. 다른 경로는 이번에 바꾸지 않았습니다.
- 인덱스를 지정하기 전 mvr 시험은 부하 28.87~39.09에서 한 시점 확인 1건 통과, 동시 조회 10회 중 9회 통과, 1회 실패입니다. 회당 132개 경로에서 잠금 순서 위반과 503은 0건입니다. 없는 대상 등 회당 4xx 51건과 미지원 기능의 501도 포함합니다.
- 변화 감지 최장 0.611초, 전체 최장 2.961초입니다. 사진 필터(photo-facets)가 한 번 늦게 답했습니다(200). 나머지 아홉 번은 0.682~0.830초입니다. 이 화면은 catalog.sqlite를 열며 지연 원인은 확인하지 못했습니다.
- 개발 서버(mvr)에서 합성 판정 100만 건(검사 1,000건, 자동 합격 기준 하나)으로 조회와 두 파일 저장을 10회씩 맞물렸습니다. 부하 35.16~35.75에서 조회 최장 0.988초, 저장 최장 1.231초였습니다. 자동 합격 90만 건을 두 번 정렬했습니다.
- a2ff203136에서는 기존 trend_waiting_model로 기준별 첫 행만 찾습니다. 부하 33.66에서 조회 중앙값 0.098초, 최장 0.104초입니다. 디스크 반영까지 포함한 저장은 중앙값 0.290초, 최장 0.302초입니다. 단독 저장은 0.170·0.187초였습니다.
- 마지막 mvr 10회는 mv_free_apps를 끄고 부하 29.50~35.29에서 실행했습니다. 시험용 저장 527회, 감시 135회, GET 1,320건에서 503과 잠금 순서 위반은 0건입니다. 변화 감지는 모두 0.5초 미만입니다. 한 시점 확인까지 통과 10, 실패 1, 건너뜀 0입니다.
- 2초 기준은 두 차례 모두 10회 중 9회만 충족했습니다. 원본은 `backend/tests/test_lock_order_2026_12_29.py::test_every_project_page_during_commits`, 실패한 반복본은 `backend/tests/test_lk_round_5_2026_12_29.py::test_every_project_page_during_commits`입니다. 마지막에는 운영 현황이 한 번 3.491초 걸렸습니다(200). operations_status._watch_source(567·576행)가 검사 파일을 두 번 열지만 지연 원인은 확인하지 못했습니다.
- mvg http 52524996209·52537200516은 각각 6건 통과입니다. mvg pytest 52544416157은 통합 검사로 교체되어 중단됐습니다. 결과가 남은 것만 통과 793, 실패 0, 예상 실패 2, 건너뜀 3입니다.
- 개발 서버에서 백엔드 전체와 세 파일의 20회 반복은 실행하지 않았습니다. 이전 검사 파일·판정·합격 해제 등 미집계 건은 통합본 전체 검사에 맡겼습니다. 따로 보관하는 시험은 32개 파일 중 2개를 실행했습니다.
- 측정 자료의 초기 생성과 첫 비교는 대기열 밖에서 진행했습니다. 작업 폴더에 확인용 셸만 남은 것을 확인하고 서버 작업 폴더를 지웠습니다.

## 판정 10만 건의 조회 시간
이용 순위 자료가 없어 규모 시험의 30개 화면을 골랐습니다. 개발 서버(mvr)에서 시험용으로 라인 응답과 자동 합격을 켰습니다. 같은 자료에서 이전 함수와 변경한 함수를 번갈아 실행했습니다. 숫자는 밀리초 중앙값이며 초기 측정(변경 전→후) / 최종 측정(변경 전→후) 순입니다.
초기 d5e51d5a0은 부하 25.05~33.81에서 함수 16곳을 바꿔 10쌍씩 쟀습니다. 10% 넘게 느려진 곳은 operation-day(11.14%)와 review/questions(13.45%)입니다.
최종 a2ff203136은 부하 36.08~39.73에서 함수 32곳을 바꿔 50쌍씩 쟀습니다(inspection-folders·photos 12쌍, review-pace 4쌍). review(10.30%), operation-day(20.64%), evaluation-sheets(11.43%)가 10% 기준을 넘었습니다.
측정용 `test_compare_scale.py::test_measurement`가 부하 40.99에서 중단됐고 나머지 두 곳의 재측정도 41.80에서 중단됐습니다. 최종 수치가 없는 곳은 —로 표시했습니다.
- review 114.69→104.15 / 101.93→112.44 · operation-trends 18.22→17.74 / 12.64→13.15 · operations-status 31.02→30.76 / 32.65→33.48 · operations-status/pass-copies 11.42→11.29 / 10.51→10.55 · operation-day 7.57→8.41 / 5.19→6.26
- designations 8.09→8.48 / 6.34→6.08 · decision-summary 84.95→70.98 / 119.96→125.74 · decisions 42.77→44.77 / 57.62→59.19 · decision-search 9.32→9.15 / 15.49→15.25 · review-pace 2482.09→2351.7 / 2914.83→2461.99
- review/settings/raise 1403.38→1386.31 / — · review/disagreements 9.34→9.53 / 11.64→11.67 · review/settings 8.13→7.46 / 9.45→9.0 · review/field-settings 5.84→5.24 / 9.45→9.69 · review/questions 7.68→8.72 / 10.8→10.54
- field 7.1→7.76 / 9.43→9.34 · drift/watch 27.53→28.23 / 44.63→44.32 · drift 4626.46→4889.02 / — · line-response 6.54→5.99 / 11.65→11.3 · line-originals 6.07→6.1 / 9.88→10.24
- project 6.26→6.51 / 10.73→10.64 · models 6.3→5.61 / 8.79→8.91 · trainings 6.67→6.68 / 12.59→12.81 · evaluation-sheets 5.43→5.46 / 10.24→11.41 · defect-book 5.89→5.17 / 9.69→9.77
- inspection-folders 5.57→5.02 / 8.9→8.8 · inspection-region 5.5→5.47 / 10.95→10.99 · inspections 11.09→9.39 / 11.8→12.6 · photos 4.89→4.83 / 12.19→11.26 · photos/counts 5.19→5.44 / 5.38→5.62
- 자료 준비 중 부하 39.18~39.73에서 검사 시작(inspection.py:1365)이 옛 판정에 순번을 매길 때(drift_watch.py:675) 장부 쓰기가 한 번 3.7초 걸렸습니다. 앞서 본 4.33초와 같은 원인인지는 알 수 없습니다.
## 시험용 잠금까지 센 여섯 건(수정 후 통과)
- `backend/tests/test_lock_order_2026_12_29.py::test_only_a_file_still_busy_at_the_deadline_holds_a_page[True]` · `backend/tests/test_lock_order_2026_12_29.py::test_only_a_file_still_busy_at_the_deadline_holds_a_page[False]`
- `backend/tests/test_lk_second_2026_12_29.py::test_only_a_file_still_busy_at_the_deadline_holds_a_page[True]` · `backend/tests/test_lk_second_2026_12_29.py::test_only_a_file_still_busy_at_the_deadline_holds_a_page[False]`
- `backend/tests/test_lk_third_2026_12_29.py::test_only_a_file_still_busy_at_the_deadline_holds_a_page[True]` · `backend/tests/test_lk_third_2026_12_29.py::test_only_a_file_still_busy_at_the_deadline_holds_a_page[False]`

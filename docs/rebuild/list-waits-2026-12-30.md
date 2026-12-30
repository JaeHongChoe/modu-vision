# 확인 목록과 보류 건수 · 2026-12-30

기준은 `3214ae75cf`에 라인 분기를 병합한 `83307ed852`이다. 판정 기록의 색인을 다시 채우거나 색인 밖의 변경이 한 번에 읽을 수 있는 한도를 넘으면, 완성된 내용을 읽을 때까지 한 요청에서 약 4초를 기다린다. 그래도 끝나지 않으면 HTTP 503 `records_preparing`으로 거절한다. 오늘은 다른 프로젝트 하나만 준비 중이어도 빈 목록과 0건으로 대체하지 않는다.

## 병합 직후의 경로 추적

표에서 재작성은 색인 개정·복원·첫 시작으로 채우기가 끝나지 않은 경우, 초과는 색인 밖의 변경이 2,000건을 넘은 경우다. 두 경우 모두 라인 분기가 `Held.ready`를 거짓으로 두고 모델 단독 합격에 보류 사유를 준다. 출고 경로는 코드에서 추적했다. 실제 외부 수신처로 발송하지 않았다.

| 읽는 곳 | 재작성 | 초과 | OK와 REVIEW |
|---|---|---|---|
| 첫 화면과 검사 요약·필터, 삭제 직전 저장하는 요약(`home_summary._runs`, `inspection._held_together`, `lifecycle`) | 보관 수를 믿지 않고 `Held.inside`가 검사 파일에서 모델 단독 합격을 전부 찾는다. | 재작성 때와 같다. | 출시판은 수가 맞지 않으면 검사 파일에서 OK를 잡는다. 자동 합격을 연 경우 색인에 빠진 OK의 보류를 놓칠 수 있다. REVIEW는 검사 파일의 재검이다. |
| 보관 수와 삭제한 검사의 이전 요약(`Held.counted`, `deleted_run`) | 보관 수를 쓰지 않는다. 삭제 요약은 사실 표나 원장을 센다. | 사실 표와 변경된 기록을 합쳐 센다. | OK가 보관 표에서 빠져 삭제 요약도 놓칠 수 있다. REVIEW는 모델 단독 합격 수에 들어가지 않는다. |
| 오늘과 확인 목록(`review_queue.entries`) | 사실 표나 원장을 읽는다. 사실 표까지 없고 원장이 크면 거절하며 오늘은 해당 프로젝트만 누락으로 표시했다. | 사실 표와 변경 기록을 합친다. 본문 조회가 오래 걸린다. | 두 표기가 모두 빠질 수 있다. |
| 일별 추이와 검색 필터(`operation_trends._held_models`, `Held.table`) | 사실 표의 모델 단독 합격을 보류한다. | 사실 표에 변경한 기록까지 합쳐 보류한다. | **LW1**. 유효한 모델 단독 OK 한 건은 사실 표에 P로 들어가도 대기 색인에는 없다. 일별 합격 1건, 대기 0건이 될 수 있다. REVIEW는 R이다. |
| 하루 요약(`decision_records.decision_summary`) | `Held.photo`가 모델 단독 합격을 보류한다. | 같은 방식으로 하루의 각 기록을 확인한다. | 두 표기를 읽는다. 출시판은 OK를 보류한다. 자동 합격을 열면 사진별 반대 의견을 찾는 색인의 누락이 영향을 줄 수 있다. |
| 변화 감지(`drift._shown`, `drift_days.Days`, 배경 알림) | 모델 단독 합격을 보류해 읽는다. | 같은 판독을 쓴다. | 본문 판독은 OK를 안다. 색인에 없는 반대 의견은 위와 같은 한계가 있다. |
| 현장 학습(`field_learning._persons_passes`) | 사람이 합격으로 정한 사진에 대한 다른 판정과 연결 불가 여부만 쓴다. | 같다. | 모델 단독 합격을 사람이 정한 합격으로 쓰지 않는다. |
| 수신처 통지(`decision_records._published`, `notice_follow`) | 개별 기록에 `Stops.reason`을 다시 묻는다. | 같다. | OK도 확인한다. REVIEW는 합격이 아니다. |
| 합격 폴더와 판정별 사본(`live_copies.verdict_now`) | 개별 판정과 근거를 확인하고 보류는 재검으로 돌린다. | 같다. | 두 표기를 구별한다. |
| 판정 내보내기와 검사 CSV(`decision_records._stops`, `inspection.csv_chunks`) | 각 기록과 사진에서 현재 판정을 구한다. | 같다. | OK도 보류를 확인한다. 검색의 대상 선택에는 LW1이 적용된다. |
| 보고서(`report_access._any_open`, `report_tables.make_inspection`, `_standing`) | 기록을 직접 읽어 두 번째 확인자에게 아직 열려 있는 보고서를 거절한다. 인쇄할 때도 각 사진을 확인한다. | 같다. | **LW2**. 색인을 다 채운 뒤에는 OK가 빠져 보고서 요청을 거절하지 못할 수 있다. 인쇄 행 자체는 현재 판정을 확인한다. |

## 바꾼 규칙

- Y1·Y5·R740. `begin_complete`는 읽기 트랜잭션을 풀고 기다린다. 이미 형식을 갱신한 작은 원장은 한 번에 한 묶음씩 채우기를 돕는다. 읽기 전용 미리보기는 원장을 쓰지 않는다. 검색과 같은 `FILL_SECONDS`를 쓰고, 오늘의 여러 프로젝트와 한 페이지를 채우기 위한 재조회는 기한을 공유한다.
- Y2·Y4. 일반 재검, 근거 변경 재검, 두 사람 확인, 보류 합격, 사진 이름을 같은 트랜잭션에서 가져온다. 검사 파일을 열기 전에 원장을 분리한다.
- Y6. 대기 색인 9판은 저장 표기를 `stored_values`에서 해석한다. 같은 입력에서 왔어도 모델·기준·영역·파일이 다른 사진은 다른 묶음으로 둔다.
- Y3·Y7·Y8. 숫자 이름의 디렉터리는 사진 수에서 뺀다. 원본 표를 새로 만들면 보관 수도 함께 초기화하고 마지막 묶음에서 합계를 비교해 다르면 다시 계산하고 로그를 남긴다. 색인 밖의 보류 합격도 원장 시각과 ID로 정렬한다.
- 중지 안내에 프로젝트 이름을 붙일 때 현재 역할을 다시 읽는다. 삭제한 검사의 불합격을 다른 사람이 사유를 적어 합격으로 바꾸는 기능은 이번 버전에서 제공하지 않는다.

## 모델 전체에 공통인 보류

기존 사진에는 `handoutStop`, 홈에는 `passCriterion`·`passAuthority`·`passReason`, 운영 현황에는 최근 변경 이력 `passesChanged`가 있다. 어느 것도 지금 남은 원인별 장수를 주지 않는다. 확인 목록의 `modelStops`는 프로젝트·사유별로 한 줄이며 오늘은 볼 수 있는 다른 프로젝트의 줄도 함께 준다. `count`는 해당 사유로 묶인 모델 단독 합격의 기록 수다. 삭제한 검사와 시험 검사는 제외한다. 한 장에 다른 사진의 불합격 등 사람이 따로 처리해야 하는 사유가 남아 있으면 사진별 확인에서만 센다.

| 원인 | 기존 개별 판정의 사유 | 이동할 곳 |
|---|---|---|
| 운영 모델 변경 | model_not_designated | model |
| 기준·양품 이름표 변경 | pass_rule_changed, normal_label_required, normal_label_changed | settings |
| 검사 영역 변경·가림·확인 불가 | inspection_region_changed, inspection_region_hidden, inspection_region_unreadable | region |
| 모델 파일 변경·확인 불가 | model_files_changed, model_files_unconfirmed | model |
| 평가가 현재 기준을 충족하지 못함 | pass_candidate_held, label_added_after_training | evidence |

## 개발 서버에서 잰 시간

`bench_held_passes_2026_12_29.py`를 mvr에서 한 번 실행했다. pytest 한 프로세스, 시작 부하 17.11, 사용 가능 메모리 103 GB였다. 외부 자료를 쓰지 않았다. 이 한 번의 측정을 위해 기존 벤치에 두 가지 비교를 임시로 추가했다. 측정용 대역은 제품이나 상시 시험에 넣지 않았다.

| 측정 | 원장과 조건 | 시작·종료 부하 | 시간 |
|---|---|---|---|
| 대기 색인 10만 행 | 메모리 SQLite, 짧은 합성 합격 기록, 51묶음 | 17.0 → 17.4 | 10.2초 |
| 대기 색인 100만 행 | 같은 방식, 501묶음 | 17.3 → 14.2 | 97.9초 |
| 기존 벤치의 100,001행 | 디스크, 실제 경로로 만든 한 판정을 검사 20개에 복제, 쉬는 시간 없이 연속 작성 | 벤치 시작 17.11, 첫 페이지 측정 14.6 | 사실 표 33.8초, 대기 색인 18.1초 |

메모리 측정은 실제 `_fill_lookup`을 호출하고 묶음 사이에 0.12초를 쉬었다. 사진, 장기 기록, 디스크 쓰기와 다른 프로젝트를 기다리는 시간은 없다. 라인 분기에서 디스크의 100만 행을 4~7분으로 보고했다. 이번에는 100만 행을 디스크에 복제하지 않았다. 준비가 끝나기 전에는 기존 수치가 0건으로 바뀌지 않는다. 서버가 색인 준비 중이라는 안내와 함께 503을 보내고, 다음 요청에서 준비가 끝났으면 목록과 수를 보낸다. 이 변경에서는 홈도 준비가 끝나지 않으면 거절한다. 일별 추이에서 사실 표 자체가 만들어지는 동안의 기존 진행 표시(`preparing`)는 유지한다.

### Y10

같은 벤치에서 사진 100,001장, 한 페이지 20장, offset 100,000으로 각각 네 번 조회했다. 출시 설정에서는 마지막 한 장이 매번 나왔다. 첫 회와 이후 세 번의 중앙값, 전체 최댓값이다.

| 경로 | 부하 | 첫 회 | 중앙값 | 최댓값 |
|---|---:|---:|---:|---:|
| 자동 합격 허용, 대기 없음 | 14.6 | 2.457초 | 0.027초 | 2.457초 |
| 변경 전 출시 설정 | 15.4 | 3.770초 | 2.972초 | 3.770초 |
| 검사 폴더 한 번 조회, 앞쪽 이름 생략 시제품 | 15.9 | 0.808초 | 0.774초 | 0.808초 |

시제품은 누락·맡기·다른 종류가 없는 벤치에서 처음 10만 장의 이름을 건너뛰었다. 제품에서는 한 요청 안에서만 검사별 루트와 파일 목록을 기억한다. 앞에 나올 수 있는 다른 항목 수를 offset에서 빼고, 그만큼은 이름을 읽지 않는다. 누락과 맡기·제외 조건은 순서대로 적용한다. 이전 페이지의 위치를 클라이언트가 보관할 필요가 없다. 여러 종류가 섞인 목록, 파일 누락, 다른 사람의 맡기, 제외와 이름은 회귀 시험에서 확인한다. 최종 제품을 같은 부하에서 다시 재지는 않았다.

## 검증 이력

- mvr `83307ed852`, `test_crosscheck_listread_2026_12_30.py`에서 9 통과, 9 예상 실패, 3 엄격한 예상 실패의 통과, 건너뜀 0. Y2 두 방향, Y3, Y4, Y6 두 표기, Y7, Y8, Y10을 재현했다. 먼저 기본 인터프리터 명령으로는 수집 전에 끝나 지정된 인터프리터로 실행했다. 엄격한 예상 실패에서 통과한 세 건은 아래와 같다.
  - `backend/tests/test_crosscheck_listread_2026_12_30.py::test_refill_keeps_model_pass`
  - `backend/tests/test_crosscheck_listread_2026_12_30.py::test_refill_hold_input_to_overview`
  - `backend/tests/test_crosscheck_listread_2026_12_30.py::test_dirty_tail`
- mvg 52704400994, `bd3302d591`에서 279 통과, 8 실패, 3 예상 실패, 건너뜀 0. 아래 아홉 파일을 실행했다.
  - `backend/tests/test_list_waits_2026_12_30.py`
  - `backend/tests/test_crosscheck_listread_2026_12_30.py`
  - `backend/tests/test_crosscheck_heldjoin_2026_12_30.py`
  - `backend/tests/test_review_list_grows_2026_12_30.py`
  - `backend/tests/test_queue_scale_2026_12_29.py`
  - `backend/tests/test_held_numbers_2026_12_30.py`
  - `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py`
  - `backend/tests/test_index_fill_2026_12_27.py`
  - `backend/tests/test_v2_operation_trends.py`
- 위 실행에서 실패한 항목
  - `backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h3_while_index_not_ready_rejected_picture_model_pass_counts_as_pass`
  - `backend/tests/test_crosscheck_heldjoin_2026_12_30.py::test_h3_closed_release_while_lookup_is_filling`
  - `backend/tests/test_index_fill_2026_12_27.py::test_rounds_finished_ledgers_and_late_arrival`
  - `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[a person's pass, a reject nobody can link to its photo]`
  - `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_a_later_release_that_opens_the_pass_says_no_more_either[the model's pass]`
  - `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_a_later_release_that_opens_the_pass_says_no_more_either[a person's pass, a reject nobody can link to its photo]`
  - `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_a_large_ledger_gives_no_work_list_before_its_records_are_counted`
  - `backend/tests/test_held_numbers_2026_12_30.py::test_a_page_far_down_costs_its_way_there_once`
- **LW3**. 첫 수정에서 요청이 원장 색인 작성을 도울 때 사실 표보다 대기 색인이 먼저 완성될 수 있었다. 사람의 합격과 어느 사진의 것인지 모르는 불합격이 함께 있으면 홈, 검사 목록과 확인 목록에 보류가 빠졌다. 이제 배경 작업과 같은 순서로 사실 표부터 채우며, 사실 표가 완성되지 않은 동안에는 불합격으로 막히는 사람의 합격을 원문으로 확인한다.
- H3 두 시험은 요청 뒤에도 작은 원장의 색인이 미완성이라고 가정했다. 이제 보류 건수와 함께 요청 안에서 완료됐음을 확인한다. 큰 원장 시험은 채우기를 멈추고 오늘을 포함한 네 경로에 503을 요구한다. 자동 합격을 연 시험은 재작성이 끝난 뒤 돌려준 정상 합격과, 아직 준비 중일 때 검사 파일 자체에서 찾은 보수적 재검을 구분한다. 원장 마지막 변경 시각은 쓰기를 끝낸 뒤 다시 읽고 뒤따른 변경을 확인한다.
- mvr `62e3061af7`의 응답 모델로 두 타입 생성기를 실행했다. 측정은 같은 커밋에 임시 비교 코드를 추가해 2 통과, 실패·건너뜀 0이었다.
- mvr `5b2137c720`에서 검토자의 파일 21 통과, `test_list_waits_2026_12_30.py` 17 통과. 실패·예상 실패·건너뜀 0. 검토자의 기존 기대값을 유지하고 표시 12개를 모두 뺐다.
- mvr `8cd6bc0fb6`에서 공개 실행 제외 대상 중 관련된 파일 1개 2 통과, 실패·건너뜀 0.
- mvg 52706990146, `8eeacd58c1`에서 84 통과, 1 예상 실패(Y10 변경 전), 실패·건너뜀 0. 검토자 파일과 `test_list_waits_2026_12_30.py`, `test_crosscheck_heldjoin_2026_12_30.py`, `test_index_fill_2026_12_27.py`, `test_queue_model_stops_2026_12_30.py`를 실행했다. 추가로 `test_sums_while_the_index_is_filled_2026_12_30.py`의 `test_a_later_release_that_opens_the_pass_says_no_more_either`, `test_a_large_ledger_gives_no_work_list_before_its_records_are_counted`와 `test_two_person_pages_2026_12_29.py`의 `test_a_manager_settles_such_a_reject_with_a_reason`을 실행했다. LW3의 자동 합격 허용 상태와 준비 중 거절을 확인했다.
- mvr `8cd6bc0fb6`의 `test_queue_model_stops_2026_12_30.py` 18 통과, 실패·건너뜀 0. 여덟 가지 변경을 두 설정에서 확인하고, 실제 검사 파일이 있는 프로젝트에서 네 표기와 오늘·확인 목록·홈·보관 수를 비교했다.
- mvr `8cd6bc0fb6`의 `test_held_numbers_2026_12_30.py` 23 통과, 실패·건너뜀 0. 원본 표를 다시 만들 때의 보관 수와 잘못된 합계 복구, 깊은 페이지의 읽기 비용 및 이름을 포함한다.
- mvr `8cd6bc0fb6`에서 LW3의 두 설정을 다시 실행해 2 통과, 실패·건너뜀 0. 위 실패 목록의 `a person's pass, a reject nobody can link to its photo` 두 건이다.
- **LW4**. 일별 추이에서 이전 사실 표까지 다시 채우면 대기 색인을 묻기 전에 진행률을 반환했다. 두 작업이 겹치는 경우에도 대기 색인의 503 거절이 먼저 적용되도록 했다.
- mvr `3fdc1cbfe0`, `test_list_waits_2026_12_30.py` 19 통과, `test_v2_operation_trends.py` 72 통과. 실패·건너뜀 0. 두 표를 함께 다시 채울 때 거절하는 경우와 사실 표만 다시 만들 때의 기존 진행 표시를 구별했다.
- mvr `3fdc1cbfe0`의 `test_crosscheck_listread_2026_12_30.py` 21 통과, 예상 실패·실패·건너뜀 0.
- mvr `3fdc1cbfe0`의 공개 실행 제외 대상 파일 1개도 다시 실행해 2 통과, 실패·건너뜀 0. 이 커밋의 개발 서버 네 파일은 합계 114 통과다.

## 남은 확인

- mvg에서 `8cd6bc0fb6`의 13개 파일 실행을 요청했다. 위 첫 mvg의 아홉 파일과 `test_queue_model_stops_2026_12_30.py`, `test_two_person_pages_2026_12_29.py`, `test_one_verdict_at_every_exit.py`, `test_release_lock_exits.py`이다. 보고 시점에 결과가 나오지 않았다. 이후의 LW4 변경은 개발 서버에서 별도로 확인했다.
- 전체 백엔드 시험은 통합 때 실행한다. 모듈·경로·사유 등으로 찾은 공개 실행용 백엔드·연동 422개 파일과 웹 73개 파일 목록은 통합 담당자에게 전달했다. 이 작업에서 해당 전체 목록이나 웹 단위 시험, 브라우저, 화면 검토, GPU 작업은 실행하지 않았다. 화면 변경과 화면 검토는 페이지 담당자 범위다.
- 중지 안내는 역할이 바뀐 뒤 확인했다. 실제 외부 통지·복사·인쇄와 대규모 복원, 쓰기 도중의 강제 종료는 시험하지 않았다. 이 작업은 대기 목록과 건수, 모델 전체에 대한 안내를 대상으로 한다. 개별 검사 파일만 열어 상태를 보여 주는 경로는 준비 중에도 모델 단독 합격을 보수적으로 재검으로 읽는 기존 동작을 유지한다. 모델 전체 중지는 사진 한 장마다 내려야 할 판정으로 더하지 않는다. 원인별 장수는 보관된 판정 기준이고 개별 사진 파일에 대한 전수 검증은 아니다. 보관 수의 재작성 종료 검사는 합계 비교이므로 서로 상쇄되는 임의의 수동 변경을 검출하는 검사는 아니다.
- 개발 서버의 생성기, pytest와 측정 작업이 모두 끝났다. 측정 후와 마지막 시험 후에 작업 폴더를 사용하는 프로세스를 나열했고 두 번 모두 확인용 셸만 있어 따로 종료할 서버 작업이 없었다. 매번 `mvr --drop`으로 해당 작업 폴더와 임시 폴더를 지웠다. 별도 호스팅 CI 요청은 취소하지 않았다.

## 합친 뒤의 확인과 수정

`3b9deb924a`에서 시작했다. 변경이 계속되는 경우의 시험은 `c62a6c466b`, 모델 조치와 사진별 확인의 중복(LP1)은 `b521caccde`, 홈과 불합격 저장이 겹치는 경우는 `deeadb2867`에서 고쳤다.

### 어느 변경부터 달라졌는가

개발 서버(mvr)에서 아래 두 시험만 골라 각 버전에서 실행했다. 매번 나머지 6건은 선택하지 않았다.

- `backend/tests/test_one_answer_one_moment_2026_12_30.py::test_an_answer_under_steady_change_is_refused_and_not_mixed`
- `backend/tests/test_one_answer_one_moment_2026_12_30.py::test_a_reject_that_comes_in_between_is_in_all_of_the_answer_or_in_nothing[first_page]`

| 버전 | 통과 | 실패 | 확인한 사항 |
|---|---:|---:|---|
| 잠금 변경만 포함한 `84804cc527` | 2 | 0 | 원래 시험 그대로 |
| 변경 직전 `83307ed852` | 2 | 0 | 원래 시험 그대로 |
| `b495b01d26` | 0 | 2 | 부하 21.43에서 원장 쓰기 5.7초 |
| `8c7c993b67` | 0 | 2 | 부하 22.48에서 원장 쓰기 6.0초, `-p no:mv_free_apps` |

첫 시험은 프로젝트 없이 읽기 결과만 대신 돌려줬다. `b495b01d26`부터는 먼저 프로젝트의 결정 원장을 연다. 임시 프로젝트와 빈 원장을 실제로 만들고, 여섯 번의 읽기가 모두 달랐을 때 `settings_changing`으로 거절하는지 확인했다.

두 번째 시험은 `held_now.read` 직후 불합격이 저장될 때까지 5초를 기다렸다. `b495b01d26`에서 이 지점이 원장 트랜잭션 안으로 옮겨졌다. 시험이 원장을 잡고 저장을 기다리는 동안 저장 쪽은 검사 파일을 확보하고 원장을 기다렸다. 실제 읽기는 `Moment.read`에서 원장 트랜잭션을 끝낸 뒤 검사 파일을 연다. 여러 파일을 읽는 시험은 그 반환 직후에 불합격을 저장하고 저장이 끝났는지도 확인한다. 답 전체가 저장 전 또는 저장 후와 같아야 한다는 조건은 그대로다.

### 실제 사용 중에도 생기는 경우

원장 색인을 기다리느라 프로젝트별 대기 시간 1.5초를 다 쓰면 곧 끝나는 검사 파일 쓰기에도 홈의 건수 조회가 즉시 실패했다. 독자에게 프로젝트 카드가 빠질 수 있었다. 원래 시험은 `items`만 봤으므로 별도 안내까지 없었다고 단정할 수 없다.

- 개발 서버에서 `b521caccde`에 새 시험을 넣고 읽기 함수에 개입하지 않은 채 실제 색인 재작성과 검사 파일 쓰기를 겹쳤다. 사진 두 장을 한 장씩 다시 채웠다. 홈 요청 시작 1.9초 뒤 검사 파일을 쓰기 위해 잠그고 색인을 완성한 뒤 0.32초 더 잠갔다. 부하 20.68에서 `backend/tests/test_one_answer_one_moment_2026_12_30.py::test_short_commit_at_the_end_of_a_real_refill`은 카드가 빠져 실패했다. 이 실행은 LP1 두 경우를 포함해 5 통과, 1 실패, 6 선택 제외다.
- 같은 실행에서 HTTP로 3.131초 동안 홈 조회 54회와 불합격 10건을 겹쳤다. 부하 22.64에서 가장 오래 걸린 저장은 0.237초였다. 시험이 원장을 잡고 기다릴 때 관찰한 5초대 지연은 이 실행에서 보이지 않았다.
- 이제 원장을 읽은 시간만큼 검사 파일에 남은 대기 시간을 보전한다. 전체 페이지의 4.5초 한도와 이미 소진한 검사 파일 대기 시간은 그대로다. 잠깐의 쓰기가 끝나면 원래 수치를 돌려준다. 긴 쓰기로 요약할 수 없으면 다른 프로젝트의 카드와 함께 `stoppedProjects`에 프로젝트 이름과 `project_summary_unavailable`을 준다. 안내를 작성할 때 역할을 확인할 수 없어 어느 프로젝트의 수치가 빠졌는지 밝힐 수 없으면 503 `records_preparing`으로 거절한다.
- 중간판 `0bebb93a51`은 긴 잠금에 일괄 503을 주었다. 개발 서버에서 `-p no:mv_free_apps`로 위 파일 전체 10건이 통과했다. 부하 21.34에서 재작성과 짧은 쓰기를 합친 조회는 2.456초였다. 부하 20.53에서 20.33까지 3.301초 동안 홈 60회와 불합격 11건이 모두 성공했고 최장 저장은 0.224초였다. 이후 다른 프로젝트는 계속 보여 주는 기존 안내 계약을 반영해 긴 잠금 처리를 나눴다.

### LP1 한 장은 한 곳에서만 센다

모델을 다시 지정해야 하는 합격 네 장에 어느 사진의 것인지 모르는 불합격이 들어오면 사진별 확인이 먼저다. 예전에는 네 장을 양쪽에 모두 셌다. 이제 사진에 따로 남은 사유가 있는 동안에는 그 장을 모델 조치 수에서 뺀다. 연결된 이의가 있으면 해당 사진만 빼고, 원장에는 반영됐지만 색인에는 아직 반영되지 않은 변경은 이전 장수를 한 번만 뺀 뒤 새 판정을 읽는다.

출시 상태와 자동 합격 허용 상태에서 확인 목록, 그 요약, 오늘의 요약을 각각 확인했다. 아래 각 쌍은 모델 조치 수와 사진별 확인 수다. 이의 해소는 시험이 만든 이의 기록만 지우는 방식으로 모사했다.

| 시점 | 모델 조치 | 사진별 확인 |
|---|---:|---:|
| 다른 운영 모델을 지정함 | 4 | 0 |
| 어느 사진인지 모르는 불합격이 들어옴 | 0 | 4 |
| 그 사유가 해소됨 | 4 | 0 |
| 한 장에만 해당하는 불합격이 들어옴 | 3 | 1 |
| 같은 장의 기록을 고쳐 아직 색인에 반영되지 않음 | 3 | 1 |
| 이 사유도 해소되고 모델 조치만 남음 | 4 | 0 |

### 기존 시험의 추가 확인

- 앞서 결과를 기다리던 mvg 52708290153(`8cd6bc0fb6`, 13개 파일)은 882 통과, 15 예상 실패, 2 실패, 건너뜀 0이었다. 실패는 아래 LW5, LW6 두 건이다.
- **LW5**. `backend/tests/test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row`에서 판정 조건을 직접 묻는 `held_now.model_stops`가 시험의 출력 경로 표에 없었다. 개발 서버(mvr) 중간판 `0bebb93a51`에서도 7개 파일 622 통과, 14 예상 실패, 1 실패, 건너뜀 0 중 유일한 실패였다. `201d4e6ee4`에서 실제로 `modelStops`를 확인하는 `to_confirm`을 이 경로에 연결했다.
- **LW6**. `backend/tests/test_release_lock_exits.py::test_the_review_list_keeps_them_in_a_group_of_their_own_the_oldest_first`는 새 사진을 재검으로 만들 때 저장 평가도 닫아 두었다. 이전 합격들이 모두 모델 조치로 옮겨가 정렬할 사진이 없었다. mvg 52719789899(`201d4e6ee4`, 단일 프로세스)에서 이 파일만 다시 실행해 109 통과, 1 예상 실패, 같은 1 실패, 건너뜀 0이었다.
- LW6에서 평가를 다시 열자 기존 사진별 목록은 순서대로 나왔으나 요약의 첫 사진이 달랐다. 시험이 원장의 시각은 그대로 두고 색인의 시각만 고쳤기 때문이다. `2a94abd955`에서 원장의 시각을 고치고 실제 색인 갱신을 거치게 했다. 평가가 닫혀 있을 때 이전 합격 전부가 모델 조치 한 줄에 있고, 다시 열면 원래의 목록과 요약이 같은 사진부터 시작하는지 확인했다. 기존의 순서·수량 조건은 모두 유지했다.
- 개발 서버(mvr)에서 `-p no:mv_free_apps`로 LW5와 LW6, 홈 시간 시험 두 건을 함께 확인한 중간 실행은 3 통과, LW6의 요약 첫 사진 1 실패였다. 시각을 맞춘 뒤 LW6만 다시 실행해 1 통과했다. 이 단계의 두 시간 시험에서는 부하 16.69에서 짧은 쓰기와 재작성을 합친 조회 2.400초, 부하 16.57에서 3.009초 동안 홈 56회와 불합격 10건 모두 성공, 최장 저장 0.223초였다.

### 첫 인계 시점의 실행

개발 서버(mvr)에서 제품과 시험을 합친 `2a94abd955`를 한 번에 최대 네 프로세스로 실행했다. 아래 파일 이름의 공통 경로는 `backend/tests/`다.

| 파일 | 결과 |
|---|---|
| `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py`, `test_unreadable_files_2026_12_24.py` | 121 통과 |
| `test_one_answer_one_moment_2026_12_30.py`, `test_review_counts.py`, 공개 실행 제외 대상 파일 1개 | 29 통과 |
| `test_crosscheck_listread_2026_12_30.py`, `test_list_waits_2026_12_30.py`, `test_crosscheck_heldjoin_2026_12_30.py` | 52 통과 |
| `test_lock_order_2026_12_29.py`, `test_line_request_leaves_its_number_2026_12_30.py` | 29 통과, 1 예상 실패, 1 시간 초과 |
| `test_two_person_pages_2026_12_29.py`, `test_reports_of_open_photos_2026_12_30.py`, `test_review_list_grows_2026_12_30.py` | 81 통과 |
| `test_sums_while_the_index_is_filled_2026_12_30.py`, `test_held_numbers_2026_12_30.py`, `test_queue_model_stops_2026_12_30.py`, `test_one_verdict_at_every_exit.py`, `test_release_lock_exits.py` | 첫 인계 때 실행 중 |

- 부하 20.95에서 색인 재작성과 짧은 쓰기를 합친 조회가 2.452초 걸렸다. 부하 19.74에서 3.219초 동안 홈 조회 45회에 모두 해당 프로젝트가 있었고 불합격 저장 11건이 모두 성공했다. 가장 긴 저장은 0.219초였다. 4초는 이 시험에서 정한 저장 상한이다. 모든 원장 크기와 부하에서 보장하는 수치가 아니다.
- `backend/tests/test_lock_order_2026_12_29.py::test_a_commit_changes_no_answer`에서 응답 33개는 모두 같았으나 부하 19.84에서 결정 목록 조회 한 건이 2.455초로 2초를 넘었다. 같은 파일 전체를 단독으로 두 번 다시 실행했다. `-p no:mv_free_apps`는 부하 24.07에서 최대 0.216초, 기본 설정은 부하 21.71에서 최대 0.293초로 각각 22 통과, 1 예상 실패였다. 제품과 시간 기준은 바꾸지 않았다.
- mvg team 52731880294의 `web/e2e-team/team-start.spec.ts`는 8 통과했다. mvg http 52726507450에서 `web/e2e-http/` 아래 `evaluation-figures.spec.ts`, `routing.spec.ts`와 아래 세 파일은 43 통과, 6 실패였다. 실패한 파일 세 개를 따로 다시 실행 중이다.

- `web/e2e-http/photo-work.spec.ts :: 오늘의 요약보다 먼저 새 검사를 열어도 고른 유형과 이름, 위치를 지킨다`
- `web/e2e-http/today-single.spec.ts :: 오늘은 장수와 먼저 열 사진을 한 번에 읽고, 그 사진부터 확인한다`
- `web/e2e-http/today-single.spec.ts :: 혼자 쓰는 설치의 재검 확인은 맡지 않고 바로 시작한다`
- `web/e2e-http/today-single.spec.ts :: 오늘은 서버가 멈췄다고 답한 프로젝트와 누가 무엇을 해야 하는지 말한다`
- `web/e2e-http/watch-progress.spec.ts :: 기준을 저장하면 서버에 남고, 그사이 바뀐 기준은 지금 값을 보이며, 뒤처진 감시의 수는 서버의 답과 같다`
- `web/e2e-http/watch-progress.spec.ts :: 오늘: 뒤처진 감시가 있는 프로젝트를 알리고 그 검사를 연다`

전체 백엔드 시험은 통합 때 실행한다. 첫 인계 시점에 개발 서버 시험과 호스팅 재실행이 끝나지 않아 개발 서버 작업 폴더를 유지했다. 관련 키와 경로로 찾은 백엔드 파일 82개의 목록은 통합 담당자에게 전달했다. 전체 목록, 웹 단위 시험, 화면 캡처, GPU 학습은 이 단계에서 실행하지 않았다.

## 재검토 후 적용한 기준

첫 인계 뒤 `e7c1f67d59`를 합쳤다. 아래 기준이 앞의 원인별 집계와 준비 중 응답에 관한 설명에 우선한다. LR1은 `5144e58e1e`, LR2–4는 `e17b2bd90c`, LR5는 `f9bbf3ec03`에 반영했다. 시험과 저장 키 확인은 `e7de4e0016`, `5ad517b807`, `cf3fefabe0`, `57c82e1723`에 담았다.

### 첫 인계의 나머지 결과

- `2a94abd955`의 mvr 두 번째 묶음은 개발 서버 부하 22.41에서 시작해 17.60에서 끝났다. 첫 인계 때 진행 중이던 다섯 파일에서 652 통과, 15 예상 실패였다. 위 표의 20개 파일 전체에서 처음에 964 통과, 16 예상 실패, 1 실패, 건너뜀 0이었다. 시간 기준을 넘은 한 파일의 단독 재실행 결과는 앞에 적었다.
- mvg http 52733596780에서 앞의 실패 여섯 건이 있던 세 파일을 같은 `2a94abd955`에서 함께 다시 실행했다. 28 통과, 실패·건너뜀 0이었다. 처음의 다섯 파일 실행에서 어느 요청이 얼마 동안 잠금을 기다렸는지 알 수 있는 서버 기록이 없다. 여섯 건의 원인을 특정하지 못했다.

### 대기 사진을 세는 기준

- LR1. 삭제 안내는 원장의 검사와 라인 판정 모두에 `stored_values.verdict_sql`과 `stored_values.verdict`를 사용한다. 저장한 원문은 바꾸지 않는다.
- LR2. 한 장의 검사 영역 등 판정 근거를 확인할 수 없으면 그 사진을 기존 사유 `pass_unconfirmed`로 확인 목록에 남긴다. 색인에는 같은 모델·도착 조건이라도 저장한 판정 근거가 다르면 별도 키가 있다. 색인 밖에서 고친 사진은 현재 기록을 직접 읽는다. 이 사유에 `records_preparing`을 쓰지 않는다.
- LR3. 출시 상태에서 모델이 단독으로 합격시킨 사진은 사람이 정할 때까지 사진별 확인에 남는다. 기준을 바꾸거나 다시 되돌려도 네 장이면 네 장이다. 이때 원인별 줄은 없다. 별도의 안내 필드를 추가하지 않았다. 사진에는 자동 합격을 열지 않았다는 기존 사유나 해당 사진에 남은 확인 사유가 있다. 자동 합격을 연 경우에만 모델에 대한 한 조치로 처리할 사진을 원인별 줄에 센다. 사진별 이의와 변화 감지 보류가 먼저다. **자동 합격을 열기 전**에는 같은 값으로 되돌렸을 때 변경 번호가 달라도 조치가 끝나도록 해야 한다. 이 동작은 이번 범위에서 제외했으며 엄격한 예상 실패 두 건으로 남겼다.
- LR4. 파일이 없는 수를 따로 표시하는 대신 양쪽 모두 `held_now.photo_there`로 일반 파일 여부를 확인한다. 자동 합격을 연 경우 원인별 줄은 해당 근거의 사진 번호를 검사별 파일 목록과 비교한다. 삭제된 검사, 디렉터리, 사라진 파일은 세지 않는다. 먼저 색인에서 변경 표시가 있는 번호를 제외한 뒤, 그 번호는 현재 기록으로 한 번만 센다.
- LR5. 한 프로젝트의 목록과 요약은 색인 준비가 끝나지 않으면 503 `records_preparing`으로 거절한다. 여러 프로젝트를 함께 읽는 홈은 그 프로젝트를 `uncounted`에 이름과 함께 넣는다. 오늘은 `unavailable`에 그 프로젝트 번호를 넣고 해당 프로젝트의 장수를 내지 않는다. 나머지 프로젝트는 계속 읽는다. 한 페이지의 모든 원장에 채우기 대기 시간 4초를 한 번만 배정한다.
- 화면 코드에서 `StartScreen.tsx`의 `queue.uncounted`가 이름과 미확인 문구를 표시한다. `TodayQueue.tsx`는 `unavailable`인 프로젝트를 읽지 못한 목록에 이름으로 표시하고 합계에서 제외한다. 웹 파일과 응답 형식은 바꾸지 않았다.

### LR1에서 찾은 다른 비교

제품의 파이썬 코드에서 원장의 `$.verdict`를 뽑는 SQL과 `verdict`를 직접 비교하는 곳을 찾았다. 아래 위치는 `e7c1f67d59`를 합친 뒤의 소스 기준이며 경로를 생략한 파일은 `backend/api/v2/` 아래에 있다. 별도 모듈이 다루는 라인·저장 예전 형식·복사·통지의 쓰기와 복구 동작은 변경하지 않았다. 검색으로 찾은 위치가 모두 같은 오류를 일으킨다고 확인한 것은 아니다.

| 용도 | 한쪽 표기를 직접 비교하거나 자체 조건으로 해석하는 위치 |
|---|---|
| 라인과 다른 검사의 판정 연결 | `carried.py` 77·83·92·102·108·602–669·1386–1387·1499–1530·1593–1645·1720·1753·1808·1857·2035·2596–2610·2707·2941·3044·3225·3494–3497·3591 |
| 라인 판정 이력, 일별 수치와 표본 확인 | `decision_records.py` 184·1087·1234·1424·1753·2130·2195–2238·2937·3236, `access.py` 240–243, `review_claims.py` 681, `explanation_access.py` 254 |
| 현장 근거와 변화 감지 | `field_evidence.py` 66·1121, `drift_watch.py` 1498·1580, `field_learning.py` 330·448·626, `inspection_evidence.py` 228, `inspection_region.py` 317 |
| 기록·사진 보관과 복사 | `line_originals.py` 717–734·1477·1499, `live_copies.py` 454(복사 계획의 의존 여부), `record_recovery.py` 249·506·932–934·978, `restored_passes.py` 91 |
| 통지·해제와 라인 응답 | `notice_follow.py` 120·271, `pass_releases.py` 305, `pass_stops.py` 297·614·981–983, `line_answers.py` 256·332·360–369·520, `line_inference.py` 402–490·626–649·1129–1133·1252–1276·1656–1691·1728·1799·1930 |
| 업그레이드와 사전 확인 | `backend/team_upgrade_precheck.py` 233·238·312·354, `backend/upgrade_return.py` 553·1411 |

두 표기를 직접 열거하는 예도 있다. `decision_records.py` 140–144·188·1216–1244·1465·1739·1776·1836·1864·2854·3012–3014·3071, `drift.py` 199–207, `field_evidence.py` 1079, `notice_follow.py` 649·762 등이다. `review_queue.py`의 사진 행과 `operation_trends.py`의 집계는 공통 함수로 바꾼 뒤의 값을 비교한다. 원장 이외에는 검사 파일의 결과(`inspection.py`, `inspection_counts.py`), 이미 판정한 응답과 표시용 행(`verdicts.py`, `review_counts.py`, `report_access.py`, `backend/assistant/decision_preview.py` 등)에도 같은 단어가 있다. 검사 원본의 모델 판정과 분류 이름은 원장의 최종 판정과 구분했다.

### 기존 시험에서 바꾼 조건

이 표의 수 쌍은 **사진별 확인, 모델 조치** 순서다. 첫 인계의 LP1 표는 열 제목대로 반대 순서다. 파일은 모두 `backend/tests/` 아래에 있다.

| 파일 | 시험 | 이전 | 이후 |
|---|---|---|---|
| `test_one_answer_one_moment_2026_12_30.py` | `test_an_answer_under_steady_change_is_refused_and_not_mixed` | 프로젝트 없이 읽기를 대신함 | 실제 프로젝트 원장을 열고 이전과 같은 여섯 번 및 거절 코드 확인 |
| 같은 파일 | `test_a_reject_that_comes_in_between_is_in_all_of_the_answer_or_in_nothing` | 보류 집계 직후 쓰기를 시도 | 여러 파일을 읽는 경우 원장을 놓은 직후 쓰기 성공까지 확인. 한 시점의 답과 같아야 하는 조건 유지 |
| `test_one_verdict_at_every_exit.py` | `test_every_way_out_has_a_row` | 보류 사진을 확인하는 경로가 등록 목록에 없음 | `held_now.model_stops`와 `to_confirm` 연결을 필수로 확인 |
| `test_scale_requests_2026_12_29.py` | `test_line_pass_rules_match_lookup_revision` | 색인 8까지만 라인 합격의 기준값 지정 | 색인 9도 버전 8과 동일한 값을 요구. 저장 표기와 검사 설정이 바뀌어도 라인 합격 여부는 동일 |
| `test_held_line_sample_2026_12_29.py` | `test_the_list_finds_it_by_the_index_and_the_index_of_an_earlier_version_is_made_anew` | 이전 색인으로 목록을 열 수 있어야 함 | 합류한 `1b21eeb799`의 조건대로 재작성 중 목록 503, 완료 후 원장에 남은 한 장과 목록·요약의 두 수 일치. `ae1cd125c`에서 재작성 중 단독 요약의 503도 확인 |
| `test_crosscheck_listwaits_2026_12_30.py` | `test_deleting_a_project_counts_what_waits` | OK·REVIEW에서 1장 예상 실패 | 같은 1장 조건 |
| 같은 파일 | `test_line_and_list_hold_each_pass_once` | 변경 뒤 두 설정 모두 (0,4) | 출시 (4,0), 허용 (0,4) |
| 같은 파일 | `test_a_pass_with_a_second_cause_stands_in_one_place` | 합계 4만 확인 | 두 설정 모두 합계 4와 (4,0) 확인 |
| 같은 파일 | `test_the_line_counts_only_photos_that_are_there` | 출시에서 파일 한 장을 빼고 (3,0) → (0,3) | 출시 (3,0) 유지, 허용 (0,0) → (0,3) |
| 같은 파일 | `test_unknown_cause_stays_in_the_list` | 출시에서 (4,0) | 두 설정에서 (4,0) |
| 같은 파일 | `test_the_cause_put_right_gives_the_photos_back` | 출시 (0,4) 뒤 복귀 시 사진 4장 | 출시 변경과 복귀 모두 (4,0), 허용 (0,4) 뒤 복귀 (0,0)은 예상 실패 |
| 같은 파일 | `test_one_damaged_record_refuses_no_other_work` | 출시에서 두 프로젝트가 모두 200 | 두 응답 조건을 유지하고 두 설정 및 색인 반영 전후에 해당 사진의 사유와 장수도 확인 |
| 같은 파일 | `test_photos_of_one_arrival_under_two_criteria_are_told_apart` | 출시 (1,3) | 출시 (4,0), 허용 (0,3). 새 기준에 맞는 한 장은 허용 상태에서 보류되지 않음 |
| 같은 파일 | `test_a_deleted_inspection_is_in_no_line` | 출시 (0,1) → (0,0) | 출시 (1,0), 허용 (0,1)에서 삭제 후 모두 (0,0) |
| 같은 파일 | `test_no_line_of_a_project_without_the_right` | 출시에서 권한 있는 사람에게만 줄 한 개 | 두 설정에서 권한이 없으면 둘 다 보이지 않음. 권한이 있으면 출시 사진 한 장, 허용 조치 한 줄 |
| 같은 파일 | `test_today_names_or_refuses_a_project_that_is_filled` | 오늘 전체 503 | 오늘 200과 준비 중인 프로젝트만 미확인. 그 프로젝트 단독 요약은 여전히 503 |
| 같은 파일 | `test_the_overview_goes_on_beside_a_project_that_is_filled` | 200과 다른 프로젝트 및 미확인 프로젝트의 번호 | 동일 |
| 같은 파일 | `test_no_exit_says_pass` | 홈·오늘의 503 허용. 오늘의 사진 누락은 실패 | 홈 카드는 1장이거나 이름만 있는 미확인. 오늘이 미확인이면 그 프로젝트의 수치·사진·조치 줄이 없고 다른 프로젝트에도 그 사진이 없어야 함 |
| `test_queue_model_stops_2026_12_30.py` | `test_one_action_for_the_model` | 두 설정 모두 (0,4) | 여덟 원인별로 출시 (4,0)과 검사 화면 4장, 허용 (0,4) 및 원래의 사유와 페이지 |
| 같은 파일 | `test_a_pass_has_only_one_place_until_the_photo_obligation_ends` | 두 설정에서 (0,4) → 연결 불가 (4,0) → 해소 (0,4) → 한 장만 이의 (1,3) → 변경 후 (1,3) → 해소 (0,4) | 출시에서는 언제나 (4,0), 허용에서는 종전의 모든 이동 조건 유지 |
| `test_release_lock_exits.py` | `test_the_review_list_keeps_them_in_a_group_of_their_own_the_oldest_first` | 저장 평가를 닫으면 이전 합격은 모델 조치에만 있음 | 출시에서는 평가를 다시 열기 전후 동일한 사진과 순서. 허용에서만 모델 조치 한 줄. 새 검사 우선과 이전 합격의 오래된 순서 유지 |
| `test_list_waits_2026_12_30.py` | `test_no_answer_while_incomplete` | 네 경로 모두 503 | 오늘만 해당 프로젝트를 미확인으로 두고 빈 수치 사전 반환. 나머지 503과 경로별 시간 한도 유지 |
| `test_sums_while_the_index_is_filled_2026_12_30.py` | `test_a_large_ledger_gives_no_work_list_before_its_records_are_counted` | 네 경로 모두 503 | 홈과 오늘은 해당 프로젝트를 미확인으로 표기. 단독 목록과 검사 목록의 거절 코드와 문구 유지 |
| `test_crosscheck_listread_2026_12_30.py` | `test_one_waiting_photo_at_both_instants` | 첫 읽기 전 변경 후 합계 1 | 원장을 놓은 직후 양방향으로 변경. 현재 응답은 변경 전 전체와 같고 다음 요청의 사진 이름은 변경 후 값 |
| 같은 파일 | `test_dirty_order` | 뒤 사진만 고쳐 목록 순서 확인 | 앞이나 뒤를 각각 고쳐 전체 목록의 순서와 요약의 첫 사진을 확인 |
| 같은 파일 | `test_skip_avoids_per_photo_lookups` | 24장 끝을 넘겨 파일 확인 호출 수만 확인 | 25장의 마지막 장을 조회해 일반 재검과 보류 합격 두 경로 모두 앞 24장의 이름을 읽지 않는지 확인 |
| `test_list_waits_2026_12_30.py` | `test_another_write_invalidates_finished` | 재작성 뒤 변경 표시가 사라짐 | 쓰기 직후 완료 표식이 달라지는지도 확인. 마지막 확인 직후의 쓰기는 검토자의 `test_a_write_after_the_last_look_is_found_in_the_next_round`로 따로 확인 |

LW3은 `test_a_request_cannot_complete_the_lookup_before_the_facts`를 추가했다. 사실 표를 아직 채우는 중이면 요청이 대기 색인을 먼저 완성하지 못한다. 같은 입력의 두 기준과 삭제된 검사는 표의 검토자 시험을 두 설정으로 확장했다.

### 표시를 없애기 전의 시험

- mvg pytest 52734875021, `f9bbf3ec03`. `test_crosscheck_listwaits_2026_12_30.py`, `test_queue_model_stops_2026_12_30.py`, `test_release_lock_exits.py`, `test_list_waits_2026_12_30.py`, `test_sums_while_the_index_is_filled_2026_12_30.py`, `test_review_counts.py`에서 281 통과, 15 실패, 4 예상 실패, 건너뜀 0. 아래 앞 12건은 예상 실패로 둔 조건을 통과했다. 끝 세 건에서는 앞 시험에서 채우기를 멈춘 프로젝트까지 미확인 명단에 들어갔다. 같은 이유로 LR5 홈 시험은 예상 실패로 남았다. 두 파일에서 매 시험마다 별도 프로젝트 폴더를 쓰는 기존 `test_drift_join_2026_12_23.server`로 바꿨다. 명단을 비교하는 조건은 유지했다.

- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_deleting_a_project_counts_what_waits[OK]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_deleting_a_project_counts_what_waits[REVIEW]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_a_pass_with_a_second_cause_stands_in_one_place[True]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_a_pass_with_a_second_cause_stands_in_one_place[False]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_line_counts_only_photos_that_are_there[True]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_line_counts_only_photos_that_are_there[False]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_cause_put_right_gives_the_photos_back[criterion-True]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_cause_put_right_gives_the_photos_back[good label-True]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_one_damaged_record_refuses_no_other_work[True-True]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_one_damaged_record_refuses_no_other_work[True-False]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_one_damaged_record_refuses_no_other_work[False-True]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_one_damaged_record_refuses_no_other_work[False-False]`
- `backend/tests/test_list_waits_2026_12_30.py::test_no_answer_while_incomplete[shipped-True]`
- `backend/tests/test_list_waits_2026_12_30.py::test_no_answer_while_incomplete[open-False]`
- `backend/tests/test_list_waits_2026_12_30.py::test_no_answer_while_incomplete[open-True]`

- mvg pytest 52737946729, `cf3fefabe0`, 한 프로세스. `test_list_waits_2026_12_30.py`, `test_crosscheck_listread_2026_12_30.py` 전체와 아래 홈 시험에서 50 통과, 1 실패, 예상 실패·건너뜀 0. 아래 한 건은 예상 실패로 둔 조건을 통과했다. 이 실행 후 LR5 표시를 없앴다.

- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_overview_goes_on_beside_a_project_that_is_filled`

### LR6 맨 뒤 페이지와 원장 쓰기

개발 서버에서 `57c82e1723`을 mvr로 실행했다. 시험 프로세스 하나에서 검사 40개에 각각 2만 장씩 합성한 합격 기록 80만 건을 사용했다. 사진은 빈 일반 파일의 하드 링크로 만들었고 보관된 원본을 복사하지 않았다. 마지막의 원장은 1,704,226,816바이트였다. 2만 건 예비 실행과 80만 건 본 실행은 각각 1 통과였다. 측정용 임시 파일과 데이터는 실행을 마치고 지웠다.

출시 설정에서 한 번에 20장씩 `GET /review`를 요청했다. 아래 수치는 조건별 네 번 중 각 열의 최댓값이다. 부하는 14.92–16.96이었다. 원장을 연결한 SQLite의 `BEGIN`부터 `COMMIT` 또는 `ROLLBACK`을 시작하기까지의 시간은 SQL 추적으로 쟀다. 이는 트랜잭션 시간이며 실제 쓰기 대기는 따로 쟀다.

|마지막 페이지의 조건|시작 위치|응답 시간|가장 긴 트랜잭션|한 요청의 트랜잭션 합계|
|---|---:|---:|---:|---:|
|파일 모두 있음|799,980|1.325초|0.522초|0.523초|
|100장마다 한 파일이 없음|791,980|3.053초|0.669초|1.163초|
|위 조건에 색인에 반영되지 않은 변경 2,000건|791,980|6.534초|2.690초|4.796초|

- 마지막 조건에서 한 요청을 더 보내고 첫 검사 조회가 원장을 읽기 시작한 뒤 다른 스레드의 별도 연결이 `BEGIN EXCLUSIVE`를 요청했다. 부하 16.73, 응답 6.028초, 쓰기 대기 2.031초였다. 독점 잠금을 얻자마자 돌려주었다. 실제 불합격 저장 전체의 소요 시간은 이 측정으로 알 수 없다.
- 첫 요청은 첫 페이지였고 부하 15.36에서 4.728초 걸렸다. 그중 관측한 가장 긴 원장 트랜잭션은 0.115초였다. 첫 요청에만 드는 시간의 원인은 분리해 확인하지 않았다.
- 파일이 없으면 먼저 가져온 후보만으로 마지막 페이지가 차지 않아 `_read_queue`가 더 많은 후보를 다시 요청한다. 색인 밖 변경도 있으면 `waiting_rows`가 `_times`로 앞서 읽은 모든 번호의 시각을 다시 가져온다. 한 요청에서 약 80만 건의 시각을 두 번 조회하며 긴 트랜잭션도 두 번 확인했다.
- 제안은 색인을 읽을 때 번호와 시각을 함께 가져오고 변경한 사진만 별도로 시각을 읽어 순서대로 합치는 것이다. 뒤쪽 페이지에서는 여분의 후보를 더 읽어 다시 읽는 경우를 줄일 수 있다. 그래도 부족하면 지금처럼 이어서 읽어야 한다. 짧게 나누어 읽으려면 같은 연결에서 정렬 키로 이어 가되, 읽기 전후 `mes.data_version`과 파일 교체 여부 및 설정을 대조해 달라졌을 때 전부 다시 읽거나 거절해야 한다. 대조 없이 원장을 먼저 놓으면 한 응답에 두 시점이 섞일 수 있다. Y2를 유지하는 것이 전제다. 이 제안은 구현하거나 시간을 재지 않았다. 이번 출시에서는 위 조건에서 사람의 저장이 약 2초 기다리는 경우를 허용한다. 라인을 열기 전에는 목록을 읽느라 라인의 응답이 기다리지 않도록 해야 한다.

### 두 번째 인계의 실행 기록

`57c82e1723`의 개발 서버 mvr 검사에서 부하 19.44로 시작해 16.19로 끝났다. 네 프로세스에서 408 통과, 3 예상 실패, 실패와 건너뜀 0이었다. 아래 파일은 모두 `backend/tests/` 아래에 있다.

| 시험 파일 | 결과 |
|---|---|
| `test_crosscheck_listwaits_2026_12_30.py`, `test_review_counts.py` | 83 통과, 2 예상 실패 |
| `test_release_lock_exits.py`, `test_one_answer_one_moment_2026_12_30.py` | 120 통과, 1 예상 실패 |
| `test_sums_while_the_index_is_filled_2026_12_30.py`, `test_queue_model_stops_2026_12_30.py`, `test_list_waits_2026_12_30.py`, `test_crosscheck_listread_2026_12_30.py` | 135 통과 |
| `test_opened_server.py`, `test_release_gate.py`, `test_service_text_encoding.py`, 공개하지 않는 검사 파일 하나 | 70 통과 |

예상 실패 세 건은 다음과 같다.

- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_cause_put_right_gives_the_photos_back[criterion-False]`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_cause_put_right_gives_the_photos_back[good label-False]`
- `backend/tests/test_release_lock_exits.py::test_every_count_and_filter_follows_every_state_of_an_earlier_version[a person's pass, no identity of the picture, then rejected]`

개발 서버 mvr에서 웹 단위 시험은 의존 파일이 없어 처음에는 시작하지 못했다. 프로젝트의 잠금 파일로 의존성을 설치한 뒤 `web/src/api/http/siteFolders.test.ts` 15건이 통과했다.

`ffcd016f71`을 합친 `ae1cd125c`에는 다음 두 가지 수정이 이미 들어 있다. `d34f392b7c`가 `stored_evaluation_pass` 준비 절차를 다시 등록했고 `1b21eeb799`가 이전 색인에서는 목록을 거절하도록 시험을 고쳤다. 이 두 변경 전의 호스팅 결과와 합친 뒤의 결과를 분리했다. 목록 시험은 `bac39f724`에서 고친 부분과 합류한 시험이 겹쳐서 합류한 쪽의 원래 시간 한도를 유지하고 요약 요청에 대한 거절 검사만 더했다.

분류 시험 4건은 `mvg pytest`에서 사전 학습 파일이 없을 때 건너뛰지 않고 실패한다. 공통 준비 함수 `test_evaluation_proves_its_photos_2026_12_25.trainings`가 학습기를 종료 코드 3을 내는 대역으로 바꾼다. 따라서 실제 엔진으로 학습하는 `mvg engine`보다 일반 `mvg pytest`에서 실행할 시험이다. 그러나 대역을 시작하기 전 제품이 `efficientnet_b0`의 파일을 먼저 확인한다. 두 호스팅 환경 모두 이 파일을 제공하지 않는다. 이 준비 절차는 변경하지 않았다.

#### 관련 파일 전체를 선택한 호스팅 실행

mvg pytest 52738440562는 합류 전 `57c82e1723`의 관련 파일 102개에서 5,798 통과, 18 실패, 113 예상 실패, 20 건너뜀이었다. 아래는 이 실행의 실패 전체다.

- 첫 세 건은 다른 담당자가 확인 중인 간헐적 실패다. 이 작업에서는 수정하지 않았다.
- 네 번째는 새로 등록한 `unsupported_model` 등 판정 사유가 현장 집계의 두 분류에 빠져 있다. 사유를 추가한 담당자가 맡았고 이 작업에서는 해당 시험과 분류를 유지했다.
- 다섯 번째는 색인 버전 9에 해당하는 라인 합격 판정의 기준값을 등록하지 않아 실패했다. 원래 시험이 계산한 값은 버전 8과 같았다. `43da7930f0`에서 같은 값을 요구하도록 등록했다.
- 다음 여덟 건은 합류 전의 저장 평가 준비 절차 누락이다. 합류한 변경으로 해결되어 이 작업에서 다시 고치지 않았다. 그 다음 한 건은 이전 색인의 목록 시험이다.
- 끝 네 건은 앞에서 설명한 분류 시험이다.

- `backend/tests/test_model_files_unreadable_2026_12_27.py::test_neighbour_and_replacement[detection]`
- `backend/tests/test_model_files_unreadable_2026_12_27.py::test_neighbour_and_replacement[segmentation]`
- `backend/tests/test_model_files_unreadable_2026_12_27.py::test_neighbour_and_replacement[anomaly]`
- `backend/tests/test_field_tally_2026_12_24.py::test_every_reason_code_has_its_place_in_the_count`
- `backend/tests/test_scale_requests_2026_12_29.py::test_line_pass_rules_match_lookup_revision`
- `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight[model_deleted]`
- `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight[not_found]`
- `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight[line_model_mode]`
- `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight[enhancement_mismatch]`
- `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight[unsupported_model]`
- `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight[learned_enhancement_requires_review]`
- `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight[calibration_processing_failed]`
- `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight[insufficient_good_score_variation]`
- `backend/tests/test_held_line_sample_2026_12_29.py::test_the_list_finds_it_by_the_index_and_the_index_of_an_earlier_version_is_made_anew`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[classification]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_what_is_not_known_yet_never_reads_as_good[classification]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[classification]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[classification]`

#### 합친 뒤

`ae1cd125c2`의 개발 서버 mvr 검사에서 부하 12.62로 시작해 25.56으로 끝났다. 네 프로세스에서 387 통과, 4 실패, 3 예상 실패, 건너뜀 0이었다. 앞에서 이름을 적은 분류 네 건이 개발 서버에서도 사전 학습 파일이 없거나 손상됐다는 답으로 실패했다. 예상 실패는 앞의 세 건과 같다.

| 시험 파일 | 결과 |
|---|---|
| `test_held_line_sample_2026_12_29.py`, `test_crosscheck_listwaits_2026_12_30.py`, `test_list_waits_2026_12_30.py` | 99 통과, 2 예상 실패 |
| `test_release_lock_exits.py`, `test_one_answer_one_moment_2026_12_30.py` | 120 통과, 1 예상 실패 |
| `test_sums_while_the_index_is_filled_2026_12_30.py`, `test_queue_model_stops_2026_12_30.py`, `test_crosscheck_listread_2026_12_30.py` | 108 통과 |
| `test_no_page_compares_photos_2026_12_25.py`, `test_line_request_leaves_its_number_2026_12_30.py`, `test_two_person_pages_2026_12_29.py`, 공개하지 않는 검사 파일 하나 | 60 통과, 4 실패 |

`43da7930f0`에서 개발 서버 부하 20.40–21.50에 mvr로 두 프로세스를 실행했다. `test_scale_requests_2026_12_29.py` 11건과 공개하지 않는 검사 파일 하나 2건은 모두 통과했다. `test_no_page_compares_photos_2026_12_25.py` 전체는 `-p no:mv_free_apps`로 22 통과, 4 실패였다. 위 목록의 분류 네 건이 같은 이유로 실패했다. 두 프로세스 모두 예상 실패와 건너뜀은 없었다.

같은 커밋의 mvg pytest 52749952051에서는 한 프로세스로 `test_model_files_unreadable_2026_12_27.py`, `test_field_tally_2026_12_24.py`, `test_scale_requests_2026_12_29.py`, `test_held_line_sample_2026_12_29.py` 전체를 다시 실행하도록 요청했다. 인계 시점에 호스팅 실행은 대기 중이며 위 결과에 넣지 않았다. 로컬의 결과 대기 프로세스만 종료했다.

개발 서버에서 시작한 시험과 측정은 모두 끝났다. 작업 폴더를 쓰는 프로세스를 확인했을 때 확인용 셸만 남아 있었고, 셸 종료 후 `mvr --drop`으로 폴더를 정리했다. 전체 백엔드 시험은 통합 때 실행한다. 두 번째 인계분에는 GPU 학습, 전체 웹 단위 시험, 브라우저 재실행, 화면 캡처가 없다. 웹 표시와 새 화면의 확인은 페이지 담당 범위다. 웹 파일과 응답 모델은 바꾸지 않았다.

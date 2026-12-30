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

기존 사진에는 `handoutStop`, 홈에는 `passCriterion`·`passAuthority`·`passReason`, 운영 현황에는 최근 변경 이력 `passesChanged`가 있다. 어느 것도 지금 남은 원인별 장수를 주지 않는다. 확인 목록의 `modelStops`는 프로젝트·사유별로 한 줄이며 오늘은 볼 수 있는 다른 프로젝트의 줄도 함께 준다. `count`는 해당 사유로 묶인 모델 단독 합격의 기록 수다. 삭제한 검사와 시험 검사는 제외한다. 한 사진에 다른 사진의 불합격 등 사람이 따로 처리해야 하는 사유도 있으면 그 일은 남긴다.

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
- mvr `8cd6bc0fb6`에서 공개 실행 제외 대상 중 관련된 `test_review_security_third_fx_verdictout_1_2026_12_22.py` 2 통과, 실패·건너뜀 0.
- mvg 52706990146, `8eeacd58c1`에서 84 통과, 1 예상 실패(Y10 변경 전), 실패·건너뜀 0. 검토자 파일과 `test_list_waits_2026_12_30.py`, `test_crosscheck_heldjoin_2026_12_30.py`, `test_index_fill_2026_12_27.py`, `test_queue_model_stops_2026_12_30.py`를 실행했다. 추가로 `test_sums_while_the_index_is_filled_2026_12_30.py`의 `test_a_later_release_that_opens_the_pass_says_no_more_either`, `test_a_large_ledger_gives_no_work_list_before_its_records_are_counted`와 `test_two_person_pages_2026_12_29.py`의 `test_a_manager_settles_such_a_reject_with_a_reason`을 실행했다. LW3의 자동 합격 허용 상태와 준비 중 거절을 확인했다.
- mvr `8cd6bc0fb6`의 `test_queue_model_stops_2026_12_30.py` 18 통과, 실패·건너뜀 0. 여덟 가지 변경을 두 설정에서 확인하고, 실제 검사 파일이 있는 프로젝트에서 네 표기와 오늘·확인 목록·홈·보관 수를 비교했다.
- mvr `8cd6bc0fb6`의 `test_held_numbers_2026_12_30.py` 23 통과, 실패·건너뜀 0. 원본 표를 다시 만들 때의 보관 수와 잘못된 합계 복구, 깊은 페이지의 읽기 비용 및 이름을 포함한다.
- mvr `8cd6bc0fb6`에서 LW3의 두 설정을 다시 실행해 2 통과, 실패·건너뜀 0. 위 실패 목록의 `a person's pass, a reject nobody can link to its photo` 두 건이다.
- **LW4**. 일별 추이에서 이전 사실 표까지 다시 채우면 대기 색인을 묻기 전에 진행률을 반환했다. 두 작업이 겹치는 경우에도 대기 색인의 503 거절이 먼저 적용되도록 했다.
- mvr `3fdc1cbfe0`, `test_list_waits_2026_12_30.py` 19 통과, `test_v2_operation_trends.py` 72 통과. 실패·건너뜀 0. 두 표를 함께 다시 채울 때 거절하는 경우와 사실 표만 다시 만들 때의 기존 진행 표시를 구별했다.
- mvr `3fdc1cbfe0`의 `test_crosscheck_listread_2026_12_30.py` 21 통과, 예상 실패·실패·건너뜀 0.
- mvr `3fdc1cbfe0`의 공개 실행 제외 대상 `test_review_security_third_fx_verdictout_1_2026_12_22.py`도 다시 실행해 2 통과, 실패·건너뜀 0. 이 커밋의 개발 서버 네 파일은 합계 114 통과다.

## 남은 확인

- mvg에서 `8cd6bc0fb6`의 13개 파일 실행을 요청했다. 위 첫 mvg의 아홉 파일과 `test_queue_model_stops_2026_12_30.py`, `test_two_person_pages_2026_12_29.py`, `test_one_verdict_at_every_exit.py`, `test_release_lock_exits.py`이다. 보고 시점에 결과가 나오지 않았다. 이후의 LW4 변경은 개발 서버에서 별도로 확인했다.
- 전체 백엔드 시험은 통합 때 실행한다. 모듈·경로·사유 등으로 찾은 공개 실행용 백엔드·연동 422개 파일과 웹 73개 파일 목록은 통합 담당자에게 전달했다. 이 작업에서 해당 전체 목록이나 웹 단위 시험, 브라우저, 화면 검토, GPU 작업은 실행하지 않았다. 화면 변경과 화면 검토는 페이지 담당자 범위다.
- 중지 안내는 역할이 바뀐 뒤 확인했다. 실제 외부 통지·복사·인쇄와 대규모 복원, 쓰기 도중의 강제 종료는 시험하지 않았다. 이 작업은 대기 목록과 건수, 모델 전체에 대한 안내를 대상으로 한다. 개별 검사 파일만 열어 상태를 보여 주는 경로는 준비 중에도 모델 단독 합격을 보수적으로 재검으로 읽는 기존 동작을 유지한다. 모델 전체 중지는 사진 한 장마다 내려야 할 판정으로 더하지 않는다. 원인별 장수는 보관된 판정 기준이고 개별 사진 파일에 대한 전수 검증은 아니다. 보관 수의 재작성 종료 검사는 합계 비교이므로 서로 상쇄되는 임의의 수동 변경을 검출하는 검사는 아니다.
- 개발 서버의 생성기, pytest와 측정 작업이 모두 끝났다. 측정 후와 마지막 시험 후에 작업 폴더를 사용하는 프로세스를 나열했고 두 번 모두 확인용 셸만 있어 따로 종료할 서버 작업이 없었다. 매번 `mvr --drop`으로 해당 작업 폴더와 임시 폴더를 지웠다. 별도 호스팅 CI 요청은 취소하지 않았다.

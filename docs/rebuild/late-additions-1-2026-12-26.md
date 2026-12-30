# 미룬 항목 중 먼저 고친 12건

`221e94787`에서 대기 중인 33개 가지와 비교해 [78건의 순서](late-additions-plan-2026-12-26.md)를 먼저 기록했습니다(`7dfb36d80`). 지금 14건, 합친 뒤 58건, 해당 가지와 함께 4건, 결정 필요 2건, 이미 해결 0건입니다. 이후 R88은 배정이 없으면 재검을 유지하고 불합격과 본인 판정 취소만 허용하기로 했습니다. R274는 이 작업에서 제외했습니다.

- R80은 한 프로젝트가 느릴 때 나머지 19개가 기다리는 시간을 재고, 처리 순서를 바꿔도 불합격이 뒤늦게 반영되지 않는지 검증해야 합니다.
- R151은 10만 건에서 목록 조회와 정리 시간을 각각 재야 하며, 1초를 넘을 때만 검색 범위를 줄이는 작업이 필요합니다. 두 측정은 진행하지 않았습니다.

## 재현과 수정

수정 전 제품으로 사례를 먼저 실행했습니다. 아래의 확인 결과는 수정 후 개발 서버에서 같은 조건을 다시 시험한 것입니다.

| 번호 | 원인과 사례 | 수정 후 확인한 결과 |
|---|---|---|
| R105 | 후속 합격의 원장 행만 지워도 색인이 앞선 불합격을 지웠습니다. | 원장에 근거가 없으면 같은 이름의 사진은 재검으로 남고 관계없는 사진은 그대로입니다. |
| R106 | 첫 판정의 차수가 2여도 저장된 `lastEntryOnly` 표시가 검사를 건너뛰게 했습니다. | `carried.unconfirmed`와 `decision_records.decisions`는 저장한 원문을 직접 읽기도 하므로 메모리에서 만든 요약만 예외로 인정합니다. 원본은 두 조회 모두 재검입니다. |
| R40 | 21건을 열고 새 통보를 추가하거나 번호를 재사용해도 한 번에 모두 닫혔습니다. | 표시한 20건 중 채널·번호·발견 시각이 모두 맞는 19건만 닫힙니다. 나머지 3건은 같은 요청을 반복하거나 목록을 생략해도 남습니다. |
| R70 | 첫 사진 묶음 뒤 로그인한 사람이 바뀌어도 다음 전송이 시작됐습니다. | 매번 전송 직전에 확인합니다. 사람이 바뀌면 두 번째 전송을 열지 않습니다. |
| R107 | 폴더를 가져온 뒤 작업 조회가 503이어도 기록이 없었습니다. | 작업이 없다는 404만 조용히 끝납니다. 저장소 오류는 기록하고 완료한 가져오기는 유지합니다. |
| R338 | 촬영 근거를 잃은 불합격이 고정 평가의 정답으로 남았습니다. | 불합격 기록은 보존하고 비교를 보류합니다. 라인 목록에도 평가에 쓸 수 없는 이유를 표시합니다. |
| R348 | 회수 뒤 다시 판정한 이력에서 시각이나 판정자가 빠지면 재시작 후 운영 목록에서만 사라졌습니다. | 회수 표시를 보존하고 기존 색인도 대기열과 같은 조건으로 읽습니다. 두 경우 모두 양쪽에 남습니다. |
| R191 | 대기 시간 반올림, 장치명 검사 누락, 깊은 상태 파일과 다른 과제의 기록이 표시를 왜곡했습니다. | 0초로 반올림되거나 이름을 확인할 수 없으면 값을 비웁니다. 같은 과제의 다른 프로젝트만 100개까지 보며 응답 설명도 보완했습니다. |
| R310 | 백업 중 계속 바뀌는 일반 파일에도 학습 종료를 안내했습니다. | 파일 이름은 남기고 모델 파일일 때만 학습을 언급합니다. |
| R172 | 전혀 다른 이유의 재검과 409도 재전송 시험을 통과했습니다. | 두 응답에 다른 사유를 넣은 임시 시험으로 둘 다 걸러지는지 확인했습니다. 실제 시험은 `inspection_region_hidden`까지 확인합니다. |
| R261 | 오래된 사진을 읽는 동안 프로젝트 잠금이 풀리지 않았습니다. | 디스크 읽기는 최대 네 건으로 제한합니다. 1초가 지나면 사진이 없다고 단정하지 않고 대조를 중단합니다. 지연을 풀면 다시 읽힙니다. |
| R311 | 쓰기 중단으로 남은 임시 파일이 다음 저장 뒤에도 있었습니다. | 같은 폴더의 시간 기록용 임시 파일만 정리합니다. 다른 이름의 파일은 남고 새 기록 파일이 생깁니다. |

## 시험

- 수정 전 `mvg pytest` 51877678966은 3건 통과, 6건 실패, 기존 예상 실패 3건입니다. 51878001367은 1건 통과, 9건 실패입니다. 두 실행 모두 오류와 건너뜀은 없습니다.
- 수정 전 `mvr`에서 웹 시험 도구가 없어 잠금 파일대로 설치한 뒤 재실행했습니다. 5건 통과, 1건 실패(`src/api/ownSignIn.test.ts > 다른 계정으로 바뀌면 다음 사진 묶음을 보내지 않는다`), 건너뜀은 없습니다.
- 수정 후 `mvr`에서 백엔드 집중 시험 38건, 웹 단위 시험 7건, 화면 확인 7건(임시 4건과 `sf-train.spec.ts` 3건)이 각각 통과했습니다. 실패와 건너뜀은 없습니다. R40의 요청 변경으로 두 형식 생성기를 실행해 결과를 반영했습니다.
- 1366×768과 1920×1080에서 예시 자료로 운영 알림 20건과 그 밖의 1건, 빈 알림 화면, 라인 사진 전송 차단 사유와 비활성 버튼, 학습 대기와 모델 설정을 확인했습니다. 작은 화면의 긴 목록은 아래로 내려 확인하며 두 크기 모두 문구와 버튼이 겹치지 않았습니다. 실제 남은 건수는 서버 시험에서 확인했습니다.
- `mvg team` 51878603317의 `signin.spec.ts`는 17건 통과, 1건 건너뜀, 1건 오류입니다. ‘사진 전송을 예약한 뒤 다른 계정으로 바뀌면 사진을 보내지 않는다’가 분류 화면에 없는 사진 선택 버튼을 기다렸습니다. 폴더 선택으로 고친 51879688620은 18건 통과, 1건 건너뜀, 실패·오류 0건입니다.
- `mvg web` 51880187676은 형식 검사·린트·빌드 성공, 단위 시험 258개 파일 2,390건 통과입니다. `mvg browser` 51880520680은 `field.spec.ts`, `operation.spec.ts`, `sf-train.spec.ts` 18건 통과입니다. 두 실행 모두 실패·오류·건너뜀은 없습니다.
- `mvr`에서 변경 모듈을 언급하는 시험과 수정한 시험, 공개 사본 제외 시험 등 240개 파일을 네 묶음으로 실행했습니다. 통합 시험과 겹쳐 중단을 요청받았습니다. 중단 직전 출력에 통과 5,090건, 예상 실패 110건, 건너뜀 16건, 실패 1건이 있었습니다. 끝나지 않은 사례는 세지 않았습니다.
- 저장된 난수값으로 두 번째 묶음의 수집 순서를 복원했습니다. 유일한 실패는 56번째 `backend/tests/test_source_ci_model_lanes.py::test_public_collection_excludes_existing_authentic_weight_qualifications`입니다. 저장소 루트에 `@playwright/test`가 없어 시험 목록을 가져오지 못했습니다. 이 경로는 수정하지 않았습니다.
- `mvr`에서 `mv_free_apps`를 끄고 위 사례와 임시로 요약 표시를 무시한 R106을 실행해 세 건 모두 실패했습니다(통과·건너뜀 0건). 새 시험은 정상적인 두 번째 판정만 읽었을 때 두 조회 모두 이력을 읽을 수 있는지 확인합니다. 표시가 사라지면 아래 두 사례에서 손상으로 읽힙니다.

```
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_both_summary_readers_keep_the_position_of_the_last_decision[ledger]
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_both_summary_readers_keep_the_position_of_the_last_decision[queue]
```

- 마지막 `mvr`에서 루트에 잠금 파일대로 의존성을 설치하고 요약 표시를 복원했습니다. 27건 통과, 예상 실패 3건, 실패·오류·건너뜀 0건입니다. 앞의 목록 수집 1건과 R106의 원본·요약 3건이 모두 통과했습니다. 이 실행에 포함한 공개 사본 제외 파일 7개(`backend/tests/test_review_security_third*.py`)는 23건 통과, 기존 예상 실패 3건입니다.

```
backend/tests/test_review_security_third_rc_guard_1_2026_12_22.py::test_the_part_statement_is_answered_alike_whether_or_not_a_pass_waits[part]
backend/tests/test_review_security_third_2026_12_22.py::test_one_assistant_message_does_not_hold_the_server_loop
backend/tests/test_review_security_third_fx_linehard_1_2026_12_22.py::test_a_pass_that_did_not_arrive_can_be_reported_after_the_key_was_replaced
```

전체 백엔드 시험과 중단한 네 묶음의 남은 사례는 통합 시험에 맡겼습니다. GPU와 실제 장비는 쓰지 않았습니다. 넓은 시험을 중단할 때는 실행 중인 사본을 덮어쓰지 않도록 개발 서버에 직접 연결해 작업 폴더와 부모 번호를 대조한 뒤 시험 네 개와 자식 두 개만 번호로 종료했습니다. 이후 남은 프로세스와 사용한 포트가 없음을 확인하고 `mvr --drop`으로 사본을 지웠습니다.

### 수정 전 실패한 사례

`mvg pytest` 51877678966의 일반 실패 6건과 기존 예상 실패 3건입니다.

```
backend/tests/test_start_folders_2026_12_24.py::test_an_import_stays_finished_when_its_job_cannot_be_read_for_the_record[api]
backend/tests/test_withdrawn_history.py::test_a_withdrawn_pass_with_a_damaged_signature_stays_listed[at]
backend/tests/test_withdrawn_history.py::test_a_withdrawn_pass_with_a_damaged_signature_stays_listed[actor]
backend/tests/test_unread_notices_2026_12_23.py::test_only_the_notices_on_the_page_are_confirmed
backend/tests/test_line_capture_evidence.py::test_a_frozen_defect_without_capture_proof_holds_the_comparison
backend/tests/test_line_capture_evidence.py::test_the_list_names_why_an_unproven_photo_cannot_be_sent
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_a_later_record_missing_from_the_ledger
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_same_name_after_an_earlier_good_is_held
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_a_full_record_with_a_summary_flag
```

`mvg pytest` 51878001367의 실패 9건입니다. `test_late_reason_probe.py`는 사유를 바꿔 넣은 임시 시험입니다.

```
backend/tests/test_sf_train_waiting.py::test_no_zero_time_for_a_training_still_ahead
backend/tests/test_sf_train_waiting.py::test_an_unreadable_device_is_unknown[missing]
backend/tests/test_sf_train_waiting.py::test_an_unreadable_device_is_unknown[nested]
backend/tests/test_kept_line_photos.py::test_a_slow_disk_cannot_block_an_old_record_or_silently_lose_its_picture
backend/tests/test_sf_train_measured.py::test_the_project_limit_counts_only_other_projects_of_the_same_task
backend/tests/test_backup_retry_message.py::test_the_retry_message_names_the_file_and_only_mentions_training_for_models[notes.txt-False]
backend/tests/test_late_reason_probe.py::test_unrelated_reason_must_fail[200]
backend/tests/test_late_reason_probe.py::test_unrelated_reason_must_fail[409]
backend/tests/test_late_timing.py::test_the_next_write_removes_an_interrupted_timing_file
```

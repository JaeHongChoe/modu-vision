# 운영 알림과 학습 종료 기록 · 2026-12-28

1. **R51a** 마지막 점검에서 GPU가 동작했거나 GPU를 쓰도록 설정한 서버가 CPU로 판정하면 관리자 운영 현황에 시작 시각과 조치 방법을 표시합니다. 웹훅과 메일은 수신 설정이 있는 프로젝트마다 전환 시 한 번 보냅니다. CPU 전용 설치는 제외합니다. 다른 모델의 성공으로 경고가 사라지지 않도록 같은 모델 파일이 GPU로 판정할 때 해제합니다. 그 모델을 더 쓰지 않으면 다음 서비스 시작까지 남을 수 있습니다.
2. **R51b** 시작 점검의 입력을 16채널로 바꾸고 오차 한도를 0.0001로 낮췄습니다. 개발 서버 RTX 4090 한 대에서 다른 GPU 작업 없이 측정했습니다. 시작 전 두 장 모두 4 MiB 사용 중이었고 부하 평균은 5.25 / 5.24 / 5.28이었습니다. 엔진 환경에 CPU 실행기만 있어 배포 명세에 고정한 GPU 실행기를 임시 폴더에 설치했습니다. CUDA로 각각 5회 실행한 CPU 대비 최대 절대 오차는 매번 일반 정밀도 0.0000076294, TF32 0.0014572였습니다. 점검과 실제 판정은 TF32를 끕니다.
3. **R50a** 빠른 분류의 점수 보정값이 탐색 경계에 닿으면 `trainingOptions.temperatureAtBound`를 남깁니다. 기존 모델 정보 응답으로 전달하며 결과 점수 옆에 비교할 수 없다고 표시합니다. 이전 기록은 추정하지 않습니다. 탐색 방법 변경은 R50b의 범위입니다.
4. **S348** 별도 학습 환경에서 모듈이 누락되면 `training_package_missing`으로 구분합니다. 관리자는 모듈 이름과 설치 안내를, 구성원은 관리자에게 문의하라는 안내를 봅니다. 문자 읽기와 사진 쌍 복원도 포함합니다.
5. **S75a·b** 사진 목록을 준비하는 동안 페이지에 503과 안내 문구, `Retry-After`를 보내는 처리는 이미 `errors.record_in_use`에 있었습니다. 폴더 검사와 실시간 검사는 판정 결과를 유지한 채 저장을 기다리도록 고쳤습니다. 시험에서 대기 한도를 1초로 줄이고 실제 색인 변경을 한도보다 오래 붙잡아 사진을 빠뜨리거나 두 번 판정하지 않는지 확인했습니다.
6. **R39·R42a·R69** 중지 안내에서 프로젝트 이름을 볼 수 없는 계정에는 사본 문제도 보내지 않습니다. 같은 오류가 이어지면 처음 발생한 시각과 함께 24시간마다 다시 기록합니다. 오늘 요약에 이름이 있는 중지 프로젝트는 목록 수에 한 번만 포함합니다.
7. **R128** 시작할 때 다시 집계한 결과 자동 합격이 닫히면 기존 `field_gate_closed` 알림을 한 번 남깁니다. 특정 사진 한 장 때문에 닫힌 경우가 아니므로 판정 번호는 빈 문자열입니다.
8. **R182a** 작업 종료와 서비스 재시작 때 결과를 저장합니다. 작업·목록·이력 조회는 학습 상태를 바꾸지 않습니다. 장치 반납과 종료 기록이 끝난 뒤 완료를 알리고, 비교 후보는 채점한 뒤에 공개합니다. 조회하지 않은 학습의 저장 평가와 비교, 프로젝트·모델 이름 변경 승인도 확인했습니다.
   - 2차 수정에서는 프로젝트 잠금을 풀고 작업마다 한 번만 평가합니다. 다시 잠근 뒤 삭제·종료 여부를 확인하고 완료를 저장합니다. 완료를 읽을 수 있게 되기 전에 모델 속도 측정을 예약합니다.
   - 재시작 직후 저장에 실패하면 실행 중인 작업이 없어도 다음 정기 점검에서 다시 시도합니다. 예상 시간 자료 저장, 속도 측정 예약, 학습 곡선 기록 중 하나가 실패해도 각각 로그를 남기고 나머지를 진행합니다. 비교할 후보의 학습 시간은 후보 시험 작업이 채점 직전에 기록합니다.
9. **R127a·b** 서로 다르게 예측한 실제 두 사진의 예측과 재검 여부를 따로 확인합니다. 두 번째 사진은 확정 후 서버에서 다시 읽어 종류, 수정 횟수와 원래 예측을 대조합니다. 새 폴더를 등록하지 않았습니다.

## 확인 범위

- 개발 서버에서 합성 사진을 학습한 프로젝트로 운영 현황의 모델 미지정 상태와 CPU 안내, 결과 확인의 점수 안내, 학습 실패의 모듈 이름을 1366×768과 1920×1080에서 확인했습니다. 세 가지 경고 상태만 브라우저 응답에 넣었습니다. 문구와 수치가 잘리지 않았습니다. 화면은 저장소에 넣지 않았습니다.
- mvr에서 API 형식·웹 형식·도우미 범위 생성기 3개 `--check`, 웹 형식 검사와 린트가 통과했습니다. 단위 시험 322개 파일 2,925건 통과, 실패·건너뜀 0건입니다.
- mvr 브라우저 모의 서버 20개 파일 235건 통과, 팀 서버 16개 파일 36건 통과·CUDA 전용 1건 건너뜀, 실제 서버 `operation.spec.ts` 4건 통과입니다. 별도 화면 확인용 `service screens`는 처음에 학습 전 상태에서 운영 모델 미지정 문구를 기다려 실패했고, 학습 후 지정 전 상태에서 다시 확인해 1건 통과했습니다.
- mvr 개발 서버에서 수정 전 S75 두 경우 모두 실패했습니다. 수정 후 관련 4건, GPU 안내 등 44건, 누락 모듈·자동 합격 3건, 학습 종료 15건은 각각 통과했습니다. 43개 파일은 통과 752, 실패 2, 건너뜀 4, 예상 실패 14건이었습니다. 실패한 2건은 아래의 학습 예상 시간과 문자 읽기 재시작 시험입니다. 정리 플러그인을 빼도 같은 2건이 실패했고 비교·승인 5건은 통과했습니다. 기존 예상 실패 표시와 조회로 재시작을 대신한 시험을 고쳐 재확인한 8개 파일은 통과 135건, 선택 설치인 문자 읽기 3건 건너뜀, 실패 0건입니다. 추가 29개 파일은 통과 512, 예상 실패 14건입니다.
- mvr 1차 수정본 `6f216c9511`에서 중단된 실행을 처음부터 다시 돌렸습니다. 공개 검사에서 제외한 14개 파일, 별도 학습 환경과 복원 엔진, 중간 종료·장치 손실, 승인·비교, 알림·집계, 사진 목록 잠금, 공통 웹·문자 인코딩·파이썬 호환성 등 47개 파일에서 통과 743, 예상 실패 14, 실패·건너뜀 0건입니다.
- mvg pytest 52188580241에서 297개 파일을 실행했습니다. 통과 10,341, 실패 17, 준비 오류 1, 건너뜀 60, 예상 실패 92건입니다. 작업 종료 때 평가가 해당 프로젝트의 모델을 찾도록 하고 큰 평가는 기존 평가 작업을 공유하도록 고쳤습니다. 조회가 작업을 끝내던 시절의 시험은 복구 단계에서 확인하도록 바꿨습니다. 해당 8개 파일을 `6f216c9511`에서 한 프로세스로 재실행한 52196758488은 통과 157, 건너뜀 3, 실패·오류 0건입니다.
- `6f216c9511`의 mvg http 52197581070은 45개 파일에서 통과 231, 실패 10, 건너뜀 1건입니다. 최근 프로젝트 표시를 기다린 경우 8건(`evaluation-figures.spec.ts:418,494`), 다시 읽은 뒤 알림 수가 맞지 않은 경우 1건(`operations-retry.spec.ts:518`), 후보 시험이 900초 내에 완료되지 않은 경우 1건(`status-reads.spec.ts:368`)입니다. 같은 커밋에서 파일마다 개발 서버를 새로 띄워 mvr로 다시 확인했습니다. 순서대로 18·19·11건 통과, 실패·건너뜀 0건입니다. 원인을 확정하지 못해 이 결과로 제품이나 시험을 바꾸지 않았습니다.
- 2차 수정에 따라 `6f216c9511`의 mvg pytest 52205129830은 집계 전에 취소했습니다. 2차에서는 화면 변경이 없어 웹 검사를 반복하지 않았습니다.
- mvr 2차 수정본 `6fadf5512b`에서 평가 중 프로젝트 조회와 중복 통지, 재시작 후 재시도, 백업 직전 측정 예약을 확인한 3건이 통과했습니다. 13개 파일에서 통과 258, 실패 3, 건너뜀 3, 예상 실패 10건이었습니다. 비교를 기다리는 후보의 학습 시간이 빠져 다음 학습의 예상 시간을 표시하지 못했습니다. 정리 플러그인을 빼도 자동 학습 4건 중 같은 3건이 실패했습니다.
- mvr `136e343fda`에서 후보 학습 시간 저장에 성공하거나 실패해도 모델이 선택되는 시험 2건이 통과했습니다. 병렬 실행 옵션을 지원하지 않아 수집 전 종료된 뒤 한 프로세스로 13개 파일을 다시 실행했습니다. 통과 263, 실패 0, 건너뜀 3, 예상 실패 10건입니다. 건너뛴 3건은 별도 문자 읽기 가중치나 학습 실행기가 필요합니다. 위에서 실패한 자동 학습 3건과 백업 전 측정 예약 시험이 모두 통과했습니다.
- 실행 범위가 겹치므로 건수를 합산하지 않았습니다. 백엔드 전체 검사는 통합 단계에 남겼습니다. 개발 서버에서 이 작업의 검사·학습·브라우저 프로세스가 모두 종료됐음을 확인하고 `mvr --drop`으로 작업 폴더와 임시 파일을 삭제했습니다.

<details>
<summary>2차에서 전체를 실행한 파일과 이전 실패·오류 목록</summary>

2차 mvr (`backend/tests/`)

```text
test_api_v2.py
test_automatic_training.py
test_candidate_before_its_answer.py
test_crosscheck_firstday_2026_12_22.py
test_crosscheck_rounds_sixth_2026_12_26.py
test_many_photos_are_compared_in_a_job_2026_12_25.py
test_no_page_compares_photos_2026_12_25.py
test_ocr_family.py
test_one_project_stops_no_start_2026_12_23.py
test_sf_train_waiting.py
test_training_state_in_project_list.py
test_v2_model_kinds.py
test_v2_training_failures.py
```

mvr `6fadf5512b` 자동 학습 (정리 플러그인을 뺀 경우도 동일)

```text
backend/tests/test_automatic_training.py::test_budget_from_training_endpoint[4]
backend/tests/test_automatic_training.py::test_budget_from_training_endpoint[few photos and no test photos]
backend/tests/test_automatic_training.py::test_budget_from_training_endpoint[2]
```

수정 전 mvr와 임시 화면 확인

```text
backend/tests/test_waiting_inspection_says_so_2026_12_25.py::test_catalogue_upgrade_waits_without_repeating_a_photo[False]
backend/tests/test_waiting_inspection_says_so_2026_12_25.py::test_catalogue_upgrade_waits_without_repeating_a_photo[True]
service screens
```

mvg pytest 52188580241

```text
FAILURE backend/tests/test_model_binding_2026_12_22.py::test_a_change_holds_every_photo_until_a_manager_designates_again
FAILURE backend/tests/test_service_s1_03.py::test_a_claim_whose_worker_never_launched_is_freed_at_the_next_start
FAILURE backend/tests/test_training_state_in_project_list.py::test_a_waiting_or_running_training_is_read_without_an_error[running-queued]
FAILURE backend/tests/test_training_state_in_project_list.py::test_a_training_that_only_the_ledger_knows_gives_its_own_cause[fail]
FAILURE backend/tests/test_training_state_in_project_list.py::test_a_training_that_only_the_ledger_knows_gives_its_own_cause[interrupt]
FAILURE backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[classification]
FAILURE backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[detection]
FAILURE backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[anomaly]
FAILURE backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[segmentation]
FAILURE backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[classification]
FAILURE backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[detection]
FAILURE backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[anomaly]
FAILURE backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[segmentation]
FAILURE backend/tests/test_many_photos_are_compared_in_a_job_2026_12_25.py::test_the_progress_page_does_not_wait_for_the_first_evaluation
ERROR backend/tests/test_many_photos_are_compared_in_a_job_2026_12_25.py::test_a_job_of_results_is_no_secret_of_the_first_person
FAILURE backend/tests/test_ocr_family.py::test_ocr_tuning_cancel_concurrent_submission_and_restart
FAILURE backend/tests/test_api_v2.py::test_estimate_after_done_before_the_ledger_commits
FAILURE backend/tests/test_v2_model_kinds.py::test_restoration_progress_survives_status_poll_and_interrupted_cleanup
```

mvg http 52197581070

```text
FAILURE evaluation-figures.spec.ts :: 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (binary, light)
FAILURE evaluation-figures.spec.ts :: 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (classes, dark)
FAILURE evaluation-figures.spec.ts :: 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (detection, light)
FAILURE evaluation-figures.spec.ts :: 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (detection, dark)
FAILURE evaluation-figures.spec.ts :: 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (segmentation, light)
FAILURE evaluation-figures.spec.ts :: 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (segmentation, dark)
FAILURE evaluation-figures.spec.ts :: 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (anomaly, light)
FAILURE evaluation-figures.spec.ts :: 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (anomaly, dark)
FAILURE status-reads.spec.ts :: 후보 시험은 모델 목록을 기다리고, 예상 시간 조회를 다시 시도한 뒤 화면에 보인 조건으로 학습한다
FAILURE operations-retry.spec.ts :: 운영 알림과 관리 정보 조회가 끊기면 내용을 구별해 알리고 화면에서 다시 읽는다
```

</details>

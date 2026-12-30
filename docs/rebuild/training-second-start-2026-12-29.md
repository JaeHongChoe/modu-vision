# 처음부터 학습할 때 한 번 더 시작하기 · 2026-12-29

제품 변경은 엔진 `d3ea86c2c6`과 화면 `c8c2baa355`입니다.

사전 학습 파일 없이 양품과 불량을 한 번도 구분하지 못한 분류 학습만 같은 작업에서 한 번 더 시작합니다.
종료 코드 23·25일 때 첫 프로세스를 닫고 시작값을 1 올려 새 모델을 만듭니다. 최댓값 다음은 0입니다.
사진과 분할, 설정, 회차 수, 보관 기준은 그대로입니다. 시험 사진은 학습에 쓰지 않습니다. 후보 수도 늘지 않습니다.
중지 요청, 가중치나 다른 모델로 시작한 학습(24), 그 밖의 오류는 다시 시작하지 않습니다. 두 번 다 실패하면 기존 코드와 안내를 유지합니다.
첫 시작의 결과가 불확실할 때는 종료 시각을 예고하지 않습니다. 회차와 진행률은 누적하고 두 번째 시작 중에는 이유를 알려 줍니다.
완료 곡선에는 모델을 만든 시작의 회차만 남깁니다. 모델 설명의 `trainingOptions.seed`는 실제 시작값이고 두 번째라면 `firstSeed`와 `startNumber=2`도 남깁니다.
실제 엔진에서 첫 시작(6)의 학습률만 0으로 고정해 첫 시작을 실패시켰습니다. 두 번째 모델과 같은 분할에서 저장한 값(7)으로 새로 만든 모델의 가중치 파일은 바이트까지 같았습니다.

## 개발 서버 CPU 측정
mvr에서 `MODU_GETITUNE_PRETRAINED=0`으로 대기열 밖에서 동시 최대 6개로 측정했습니다. 부하는 완료 때의 1분 평균이며 아래 횟수는 2스레드와 4스레드 순입니다.
화면 시험과 같은 픽셀로 만든 색 사진 64장(학습 44, 검증 10, 시험 10)은 시작값 472~491로 각 20회, 25회차 150단계씩 학습했습니다. 회차는 처음 보관 가능한 답을 낸 때입니다.
- 변경 전 기본 증강(부하 15~29)에서 23은 0/40입니다. 8·12·16·20·24회차에 각각 1·11·7·1·0건과 3·10·3·3·1건이었습니다.
- 색 차이를 줄인 32장(부하 24~26, 105단계)에서 23은 0/12입니다. 20·25·35회차에 4·1·1건과 4·2·0건이었습니다. 시간 한도에 맞춰 중지한 6건은 제외했습니다.
- 비슷한 색 20장(부하 31~36, 128픽셀, 강한 증강, 100단계)에서 23은 1/12입니다. 30·35·40·45회차에 2·2·1·0건과 1·3·1·1건이었습니다.
- 실패한 2스레드 학습에서 시작값만 474에서 475로 바꿨더니 30회차에 구분했습니다(부하 27). 한 건으로 일반적인 회복률을 추정할 수는 없습니다.
- 변경 후 같은 64장에 두 번째 후보의 강한 증강을 적용한 엔진 측정(부하 34~57)은 첫 시작에서 40/40건이 모델로 끝났습니다. 23은 0건, 8·12·16·20·24회차에 0·12·7·1·0건과 1·8·7·3·1건이었습니다.

## 확인 결과
mvr에서 변경 전에는 두 번째 시작 없이 실패하거나 첫 시작만으로 완료를 표시해 새 시험 7건이 실패했습니다. 변경 후 백엔드 5건과 웹 2건이 모두 통과했습니다.
- `backend/tests/test_second_start.py::test_only_one_more_start_and_the_same_failure[25]`
- `backend/tests/test_second_start.py::test_no_second_start_after_cancel_or_with_weights`
- `backend/tests/test_second_start.py::test_only_one_more_start_and_the_same_failure[23]`
- `backend/tests/test_second_start.py::test_real_second_start_replays_from_the_recorded_seed`
- `backend/tests/test_second_start.py::test_progress_counts_both_starts_but_the_curve_uses_the_last_one`
- 웹 단위 시험 mapping.test.ts에서 49건 통과, 1건 실패 «두 번째 시작이 남은 동안 완료를 표시하지 않고 같은 작업으로 이어 간다»
- 실제 서버 화면 시험 1건 실패 «첫 학습에서 구분하지 못하면 같은 작업에서 한 번 더 학습하고 중지할 수 있다»

mvr에서 `MODU_GETITUNE_PYTHON`을 지정한 백엔드 40개 파일은 651건 통과, 예상 실패 16건, 건너뜀 0건, 실패 2건입니다.
- `backend/tests/test_v2_training_options.py::test_advanced_journey`는 두 후보가 모델로 끝난 뒤 기존 저장 평가 비교에서 실패했습니다.
- `backend/tests/test_training_rounds_engine.py::test_validation_photos_of_one_kind_still_end_with_a_model`은 병렬 4개(시작 부하 35)에서 900초 초과, 부하 32에서 `mv_free_apps`를 끄고 단독 실행해 448초에 통과했습니다.

mvr 추가 9개 파일은 103건 통과, GPU 4건 건너뜀, 실패 0건입니다. 별도로 아래 4건도 mvr에서 같은 이유로 실패했습니다.
mvg 52400816309에서 백엔드 31개 파일은 783건 통과, 건너뜀 2건, 저장 평가와 보고서 관련 4건 실패입니다.
- `backend/tests/test_api_v2_report_cover.py::test_current_photo_edits_and_original_scores_remain_distinct_in_model_exports`
- `backend/tests/test_api_v2.py::test_wrong_photo_keeps_its_photo_after_it_is_moved`
- `backend/tests/test_api_v2_reports.py::test_sorting_report_separates_prediction_quality_from_review_workload[True-0.6]`
- `backend/tests/test_api_v2_reports.py::test_sorting_report_separates_prediction_quality_from_review_workload[True-0.9]`

mvr에서 API·웹 자료형과 도우미 범위 생성기 3개, 웹 자료형 검사와 린트가 통과했습니다. 웹 단위 시험은 337개 파일 3,118건 통과, 건너뜀·실패 0건입니다.
mvr 실제 서버 화면 시험은 training-rounds, training-failure, training-curves, progress-time, enhancement, training, training-history에서 15건 통과, 건너뜀·실패 0건입니다.
지정한 세 사례는 한 번씩 실행했고 모두 두 후보의 모델을 확인했습니다. mvr 추가 화면 시험 1건도 통과했습니다. 두 번째 시작 중 첫 후보만 실행 중이었고 중지할 수 있었습니다.
1366×768과 1920×1080에서 두 번째 시작, 후보 시험, 학습 실패 화면을 살폈습니다. 안내가 겹치지 않았습니다. 단일 학습의 진행 중 곡선은 다음 조회까지 첫 시작의 값이 잠깐 보였습니다.

## 실행한 백엔드 파일
아래 이름은 `backend/tests/test_이름.py`에서 공통 부분을 뺐습니다.
- mvr automatic_training, finished_model, progress_estimate, search_after_a_failed_candidate, second_start, training_after_a_move_2026_12_25, training_memory_2026_12_27, training_rounds, training_rounds_engine, v2_training_curves, v2_training_failures, v2_training_options
- mvr candidate_before_its_answer, evaluation_files_2026_12_25, getitune_journey, pass_line_2026_12_23, quality_real_data, upright_everywhere_2026_12_22
- mvr 공개 저장소에 올리지 않는 검토 시험 22개 파일
- mvr api_v2_detection, api_v2_patchcore, api_v2_segmentation, assistant_product_journeys, certifying_cohort_2026_12_22, getitune_cuda, no_training_fetches_a_file, v2_explanations, yolox_scratch_start
- mvg 52400816309 a_lost_evaluation_starts_one_job_2026_12_25, acceptance_model_import, anomaly_fit_cancellation, api_v2, api_v2_prelabel, api_v2_report_cover, api_v2_reports, automl_trainer, backup_holds_what_it_lists_2026_12_25, crosscheck_astra_fix_2026_12_20, crosscheck_explain_2026_12_20, crosscheck_fixes, dense_auto, evaluation_identity_2026_12_29, extension_resume_state, isolated_worker_imports, only_the_learned_good_class_passes_2026_12_26, quality_review_share, review_realdata_fixes_2026_12_18, search_the_server_chooses, service_s0_08, service_s1_01, service_s1_04, service_s1_09, service_s5_07, sf_train_device, sf_train_measured, training_failure_wording, training_progress_history, v2_model_kinds, websocket_telemetry

전체 백엔드 시험, 실제 GPU 인계와 두 번째 시작 중 서버 재기동은 실행하지 않았습니다. 새 프로젝트에서 분할까지 다시 만드는 경우는 확인하지 않았습니다. 직접 시작한 프로세스 목록에 확인용 명령만 남은 것을 확인한 뒤 mvr 작업 폴더와 임시 폴더를 정리했습니다.

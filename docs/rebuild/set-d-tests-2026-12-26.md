# 합류 D 간헐 실패 시험 · 2026-12-26

`895c4d3fb`에서 시험과 시험 준비만 바꿨습니다. 제품과 기존 판정 기준은 그대로입니다.

| 항목 | 확인한 원인과 수정 | 확인 결과 |
| --- | --- | --- |
| 1. 알림 번호와 운영 화면 | 계정 저장소 때문에 팀 백업 기한이 적용됐지만 일반 서버는 기산일을 남기지 않았습니다. 계정을 만든 뒤 서버 시작 전에 `backup_schedule.begin_count`를 호출합니다. 기한 초과를 언급한 두 명세는 직접 통보를 넣습니다. | mvr 메일과 운영 각각 3회 통과 |
| 2. 합격 조건 | 운영 모델 지정 이력에 파일 기록이 빠졌습니다. 마지막 점수 파일을 쓴 뒤 `identity` 결과를 트랜잭션 안에서 `record`로 저장합니다. 기존 지정 확인도 유지했습니다. | mvr 두 경우 각각 3회 통과. 기준 맞춤과 다운로드에서도 통과 |
| 3·7. 이상 영역 | 검색·평가의 공통 `create`는 이미 설치를 가정했습니다. 503은 이후 모의 학습 시작 때 발생했습니다. 검색과 평가용 모의 엔진이 학습 중에도 설치된 것으로 응답하도록 했습니다. 직접 프로젝트를 만드는 세 시험은 생성 단계에서 409가 발생해 기존 설치 도우미를 사용했습니다. | mvr 수정 전 48건 실패, 수정 후 48건 모두 통과 |
| 4. 학습 | 마스크는 보이는 찍힘 12장과 보이지 않는 긁힘 4장을 별도 이름표로 표시했습니다. 양품은 12장입니다. 종류별로 나누면 시험 몫에 찍힘 3장과 긁힘 1장이 들어갑니다. 20회 학습 후 실제 놓친 사진을 고칩니다. `photo-work`의 패치 모델도 한 회만으로는 전부 같은 답을 낼 수 있어 128픽셀 패치, 간격 64픽셀, 시드 2로 8회 학습합니다. | mvg team 51930313595에서 11건 모두 통과. 마스크 83.523초, 박스 39.26초, 패치 포함 읽기 시험 127.882초 |
| 5. 이름표 변경 | 저장 안내 뒤 목록이 갱신되며 선택이 풀렸습니다. 불량 칸에 해당 사진이 나타나야 그 안에서 클릭합니다. | mvr 3회 통과 |
| 6. 검출 명령행 | 기존 시험은 캐시에 없는 파일을 학습 중에 가져와야 했습니다. 두 시험이 각각 임시 폴더에 초기화한 검출기를 저장하고 설정에 경로와 해시를 넘깁니다. 파일을 받거나 검사 조건을 바꾸지 않았습니다. | mvr 빈 `TORCH_HOME`에서 `test_training_engine.py`와 `test_service_s1_02.py` 46건 통과, 외부 가중치가 필요한 기존 선택 시험 3건 건너뜀, 실패 0건 |

`criterion-change`의 2회는 사진 복원으로 새 학습 판정을 거치지 않습니다. `training`의 5회는 이미 두 색으로 구분한 사진 320장, 묶음 크기 4, 변형 없음으로 학습합니다. 판정 대상이지만 소량 학습과 같은 실패를 의심할 근거는 찾지 못했습니다. 두 경우는 코드로만 확인했습니다.

## 실행 범위

- 개발 서버 mvr에서 브라우저 작업자 한 개로 `alert-mail`, `operation:19`, `pass-progress`, `operation-samples`, `calibration`, `data-readiness`, `admin-setup`, `backup-status`, `downloads:93`을 실행했습니다. 처음에는 웹 패키지가 없어 시작하지 못했고 `npm ci` 후 64건 통과, 게시자 원본이 필요한 1건 건너뜀, 실패 0건입니다.
- mvr에서 이상 영역 가중치 설정을 비우고 수정 전 검색 시험 10건이 실패했습니다(45건 선택 제외). 추가 후보는 38건 실패, 5건 통과였습니다(329건 선택 제외). 수정 후 10개 파일을 실행해 426건 통과, 1건 실패, 건너뜀 0건이었습니다. 유일한 실패 `backend/tests/test_missed_evidence.py::test_a_start_goes_on_when_the_results_of_one_project_cannot_be_read`는 모의 `scan`이 `refreshing` 인수를 받지 못했습니다. 앱 정리 플러그인을 끄고 빈 캐시 시험과 함께 재실행해도 같았습니다. 합류 쪽 `2806ad05b`에서 고쳤으므로 여기서는 변경하지 않았습니다.
- HTTP 수정 5건을 각각 2회 더 실행해 추가 10건 모두 통과했습니다. 마스크는 mvr에서 2회 모두 통과했습니다(작업자 한 개, 시작 부하 14.18, 약 1.2분·1.3분). mvg team과 합해 3회 통과했습니다. 별도로 실패 시 즉시 이유를 표시하게 한 개발 서버 복사본도 57.4초에 통과했습니다(작업자 한 개, 시작 부하 9.83).
- 이상 영역 시험은 아래 실패 목록의 8개 파일과 `test_crosscheck_firstday_2026_12_22.py`, `test_v2_data_readiness.py`에서 확인했습니다. 설치 환경에서는 두 검색 파일 전체와 나머지 파일의 해당 사례, 호스팅 제외 시험 10개 파일을 골라 mvr에서 실행했습니다. 127건 통과, 기존 예상 실패 3건, 실패·건너뜀 0건, 선택 제외 329건입니다.
- mvr 웹 타입 검사와 변경한 네 파일의 ESLint가 통과했습니다. 첫 Prettier 검사에서 마스크 시험 한 곳의 줄바꿈을 지적해 고쳤습니다. 재실행에서 세 검사 모두 통과했습니다. 백엔드 전체와 호스팅 전체는 실행하지 않았습니다. 남은 작업 프로세스가 없음을 확인하고 개발 서버 작업 폴더를 정리했습니다.

<details>
<summary>수정 전 엔진 설정에 따라 실패한 48건의 시험 이름</summary>

```text
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_a_model_from_before_the_manifests[anomaly]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-another picture]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-in another mode]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-in another size]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-no picture]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-one pixel changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-the original changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-the original missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-the same pixels in other bytes]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-the unmasked original]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[anomaly-turned]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[anomaly-missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[anomaly-one byte changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[anomaly-the same pixels in other bytes]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_page_answers_with_the_name_of_the_photo[anomaly]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photo_that_is_refused_is_the_last_and_the_model_was_given_none[anomaly]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photos_that_are_as_they_were_are_evaluated[anomaly-a masked region]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photos_that_are_as_they_were_are_evaluated[anomaly-no region]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_project_page_opens_beside_an_evaluation_that_is_refused[anomaly]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_a_model_that_was_trained_without_the_region_of_its_search_is_known[anomaly]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_every_candidate_is_trained_with_the_painted_photos[anomaly-automatic]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_every_candidate_is_trained_with_the_painted_photos[anomaly-chosen by a person]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[anomaly-automatic-False]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[anomaly-automatic-True]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[anomaly-chosen by a person-False]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[anomaly-chosen by a person-True]
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_a_search_without_field_photos_has_no_mark[anomaly]
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_every_candidate_carries_the_mark_of_the_first[anomaly-automatic]
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_every_candidate_carries_the_mark_of_the_first[anomaly-chosen by a person]
backend/tests/test_label_requests.py::test_normal_reference_check_refuses_the_direct_change_too
backend/tests/test_missed_evidence.py::test_a_lower_cut_off_adds_misses_and_a_higher_one_keeps_them
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_lost_evaluation_is_not_made_from_a_photo_that_is_another_one[anomaly]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[anomaly]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_whose_evaluation_failed_is_held_until_there_is_one[anomaly]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[anomaly]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_preview_of_the_assistant_does_not_compare_either[anomaly]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[anomaly]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_what_is_not_known_yet_never_reads_as_good[anomaly]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_a_model_without_a_recorded_identity_gets_it_as_before[the comparison of anomaly models]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_a_model_without_a_recorded_identity_gets_it_as_before[the pages of an anomaly model]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_a_reader_does_not_make_the_lost_evaluation_again[the comparison of anomaly models-False]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_a_reader_does_not_make_the_lost_evaluation_again[the comparison of anomaly models-True]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_a_reader_does_not_make_the_lost_evaluation_again[the pages of an anomaly model-False]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_a_reader_does_not_make_the_lost_evaluation_again[the pages of an anomaly model-True]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_other_bytes_are_never_taken_for_the_designated_model[anomaly]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_the_pages_say_it_and_a_manager_designates_the_model_again[anomaly]
backend/tests/test_sf_train_measured.py::test_an_anomaly_model_is_named_by_its_own_record_and_a_broken_folder_is_left_out
```

</details>

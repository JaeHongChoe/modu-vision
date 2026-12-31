# 미룬 항목의 두 번째 수정

기준은 `6f9a1c750`입니다. [작업 순서](late-additions-plan-2026-12-26.md)의 2차 표시는 이 기준으로 다시 확인한 결과입니다.

## R80 프로젝트 20개의 대조 순서

개발 서버에서 임시 프로젝트 20개로 실제 `carried.follow_up`을 돌렸습니다. 파일 처리와 재시도는 생략하고 첫 대조만 지연시켰습니다. 첫 대조 시작부터 뒤의 19개가 차례를 얻기까지, 10초 지연은 10.000~10.001초, 60초 지연은 60.000~60.001초였습니다. 각 순회 전의 5초 대기는 뺐습니다. 1분 부하는 시작 5.97, 각 순회 직후 6.32와 6.09였습니다(`mvr` 1건 통과). 실제 대조에는 뒤의 프로젝트 각각의 처리 시간도 더해집니다.

프로젝트별로 한 번에 처리할 양을 제한하고 다음 순회에 이어 가면 앞 프로젝트 때문에 기다리는 시간은 줄지만 그 프로젝트의 대조 완료는 늦어집니다. 대조가 끝날 때까지 재검을 유지해야 합니다. 멈춘 파일 읽기 자체에는 별도 기한이 필요합니다. 순회 코드는 바꾸지 않았습니다.

## R151 라인 사진 10만 건

개발 서버에서 사람이 합격으로 확정한 기록을 복제해 식별자와 사진 해시가 서로 다른 10만 건을 만들었습니다. 기존에는 한 건만 요청해도 다섯 건 모두의 이력을 읽었습니다. 확정 후보의 최근 변경 시각과 식별자에 부분 색인을 만들고 기존의 손상·이력 검사를 그대로 적용했습니다. 한 건과 다음 쪽 확인에 두 건만 검사합니다. 기존 장부에서 색인을 처음 만드는 비용은 측정에 포함하지 않았습니다.

`GET /field/line-photos` 첫 20건은 3.056초에서 0.373초로 줄었습니다. 같은 장부를 자동 합격 10만 건으로 바꾸고 보관 색인을 채운 뒤 정리 대상 전체를 한 차례 읽는 데는 각각 1.691초와 1.700초가 걸렸습니다. `line_originals._passed`를 끝까지 순회한 값으로 실제 사진 삭제는 제외했습니다. 수정 전후 1분 부하는 각각 6.60~6.51, 8.22~7.80이었습니다. `mvr` 첫 측정 1건 통과, 수정 전 `backend/tests/test_line_originals.py::test_line_page_checks_the_histories_of_one_page_and_its_cursor` 1건 실패, 수정 뒤 재측정과 회귀 시험 2건 통과입니다.

같은 조건으로 다시 측정하니 첫 쪽은 0.461초, 정리 대상 순회는 2.146초였습니다. 보관 기간과 디스크 용량이 충분한 조건에서 `line_originals._clean` 한 차례는 2.191초였습니다. 삭제와 보류는 각각 0건이었고 1분 부하는 12.55~12.46이었습니다. 실제 사진 파일을 열거하거나 지우는 시간은 재지 않았습니다.

## 화면에 나타나는 판정과 기록

- R67. 근거를 목록으로 바꾸거나 지문을 지우면 첫 사진 응답에 불합격과 재검 표시가 함께 남았습니다. 화면은 재검을 먼저 보여 줍니다. 정기 대조는 대기 5초와 앞선 프로젝트의 처리 시간, 대조 성공 여부에 달려 있어 상한이 없습니다. `inspection.photo_view`에서 근거가 손상됐고 불합격인 사진만 그 자리에서 이력과 대조합니다. 현재도 불합격이면 첫 응답부터 재검 표시를 거둡니다. 이 경로로 합격을 되살리는 일은 없습니다.
- R82. 검사 상태 계산이 실패하면 홈에서 프로젝트 수치를 알 수 없다고 표시하고 다른 프로젝트를 계속 보여 줍니다. 모든 호출이 지나는 `unstarted.inspection_unreadable`에서 파일을 읽지 못한 경우와 계산 오류를 구분합니다. 파일을 읽을 수 있는 계산 오류는 복원 표시를 남기지 않고 검사 번호와 예외를 처음 한 번 기록한 뒤 10분, 20분 순으로 기록 간격을 두 배씩 늘립니다.
- R286. 검증 자료를 읽지 못해 자동 확인이 실패하면 모델은 유지하고 경고 표시를 모델 폴더에 남깁니다. 모델 폴더를 복사한 뒤 목록을 다시 읽어도 경고가 보이고 정상 확인 후에는 사라집니다. 목록을 펼치기 전에 볼 수 있도록 `ModelsPanel.NameCell`에 안내를 넣었습니다.
- R135. `b276ecf8b`에서 서버가 덮일 종류를 보내고 편집기가 수락 전에 알립니다. `test_proposal_names_the_kinds_it_would_replace`가 있는 보조 엔진 시험 파일도 통과했습니다.

## 저장과 대기

- R156. 답의 첫 글자만 기다리던 제한 시간을 잠금 대기부터 쓰기와 한 줄 읽기까지 적용했습니다. 큰 요청을 받지 않는 경우와 답의 첫 글자 뒤에 멈추는 경우 모두 기한에 기존 안내로 끝납니다. 자식 프로세스를 핸들로 종료하고 다음 요청은 새 자식이 받습니다.
- R391. 원본을 복사할 때 다른 연결이 즉시 쓰기를 시작할 수 없었습니다. 이제 프로젝트 잠금 안에서 먼저 원본을 보존하고 누락 기록과 확인 표시를 한 번에 저장합니다. 복사 도중 중단한 뒤 한 프로세스 안에서 동시에 두 번 다시 시작해도 한 번만 복사했습니다. 이미 저장된 원본은 내용 해시로 찾아 그대로 둡니다.

## R189 외부 파일을 요청한 시험

빈 모델 보관 폴더와 외부 연결을 거절하는 임시 시험 도구로 재현했습니다. `test_automl_trainer`의 공통 추론 준비 5건, 정밀 설정 4건, 검출 검증 손실 1건과 `test_qa_regressions`의 마지막 묶음 학습 취소 1건이 영향을 받았습니다. 시험에서만 사전 학습을 끄고 검출에는 로컬 코드로 구성하는 Faster R-CNN을 사용했습니다. 평가와 보고서의 준비 과정은 `31e316dd8`에서 이미 수정됐습니다. 전체 시험을 오프라인으로 돌린 결과는 아닙니다.

## 확인 범위와 결과

각 행은 별도 실행입니다. 재현과 재실행이 겹쳐 합산하지 않았습니다. 아래 개발 서버 실행에서 건너뛴 시험은 없습니다.

| 실행 | 통과 | 실패 | 준비 오류 | 범위 |
|---|---:|---:|---:|---|
| mvr 처음 재현 | 1 | 5 | 0 | R82·R156·R286·R391, R67은 판정값만 보면 통과 |
| mvr 첫 수정 | 39 | 3 | 0 | 보조 엔진·학습 성과 두 파일 전체와 R82·R391 통과, R67 대조 자체를 막으면 후속 장부 조회가 거절됨 |
| mvr 자동 정리 기능을 끈 재실행 | 0 | 3 | 0 | 위 R67 세 경우에서 같은 결과 |
| mvr 외부 연결 차단 | 0 | 5 | 5 | R189 추론·검출·정밀 설정 |
| mvr 사전 학습만 끈 뒤 | 37 | 2 | 5 | 검출 준비에서 여전히 연결 시도, R67은 첫 응답의 재검 표시를 관찰 |
| mvr 자동 정리 기능을 끈 재실행 | 4 | 4 | 5 | 검출 두 건과 준비 오류 다섯 건 동일, 첫 응답에서 재검 표시까지 검사하자 R67 두 건 실패 |
| mvr 학습 취소 재현 | 0 | 1 | 0 | 마지막 묶음 뒤 취소 |
| mvr 수정 후 세 묶음 | 41+13+8 | 0 | 0 | 학습기 전체와 평가·보고서, 홈과 검사 손상·불합격 첫 조회, 누락 기록·모델 경고·라인 목록 |
| mvr 마지막 확인 | 3 | 0 | 0 | 학습 취소, 10만 건 재측정, 홈 계산 실패 |
| mvr 브라우저 | 16 | 0 | 0 | `model-names.spec.ts` 14건과 임시 화면 확인 2건 |

임시 화면 확인 첫 시도는 서버 시작 전 빌드에서 종료되어 실행한 사례가 없었습니다. 임시 코드의 화면 크기 자료형을 고치고 다시 실행했습니다. 1366×768과 1920×1080에서 운영 모델 목록을 직접 보니 미확인 모델 이름 아래에만 두 줄로 안내가 나오고 수치나 단추를 가리지 않았습니다. 두 API 타입 생성기를 개발 서버에서 실행했고 웹 타입만 달라졌습니다. 다른 작업과 같은 파일에서 수정한 곳은 `inspection.photo_view`와 `ModelsPanel.NameCell`입니다. 검사 실행과 서비스 종료, 학습 화면의 진행·예측·보고서는 바꾸지 않았습니다.

백엔드 전체, 실제 장치·가속기, 두 서비스 프로세스 사이의 동시 기동, 실물 사진이 있는 디스크의 정리 시간은 확인하지 않았습니다. 개발 서버에서 시험·측정과 임시 웹 서버가 모두 끝난 뒤 상태 확인용 셸만 남은 것을 확인하고 `mvr --drop`으로 작업 폴더를 정리했습니다.

`237c21713`에서 시작한 `mvg web` 51918749887은 인계 뒤 형식 검사, 코드 검사, 단위 시험과 빌드가 모두 통과했습니다.

### 재현 및 중간 실행에서 실패하거나 준비하지 못한 사례

R151은 해당 단락에 기재했습니다. R67의 대조 자체를 막았던 시험은 실제 화면 동작을 검증하도록 바꿨습니다.

- `backend/tests/test_api_v2_smartlabel.py::test_a_blocked_write_or_an_unfinished_line_ends_at_the_same_limit[read -r line; printf '{'; exec sleep 3]`
- `backend/tests/test_api_v2_smartlabel.py::test_a_blocked_write_or_an_unfinished_line_ends_at_the_same_limit[exec sleep 3]`
- `backend/tests/test_missed_evidence.py::test_refresh_copies_before_writing_and_can_resume`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_a_fault_in_status_is_an_unknown_summary_and_never_a_restore`
- `backend/tests/test_finished_model.py::test_failed_learning_check_follows_the_model_but_a_checked_model_has_no_warning`
- `backend/tests/test_unreadable_evidence_2026_12_23.py::test_the_first_read_of_a_reject_after_evidence_damage[no fingerprint]`
- `backend/tests/test_unreadable_evidence_2026_12_23.py::test_the_first_read_of_a_reject_after_evidence_damage[a list]`
- `backend/tests/test_unreadable_evidence_2026_12_23.py::test_the_first_read_of_a_reject_after_evidence_damage[no identity of the picture]`
- `backend/tests/test_automl_trainer.py::TestPrecisionPresetInferenceRemediation::test_precision_preset_infer_all_tasks[classification]`
- `backend/tests/test_automl_trainer.py::TestPrecisionPresetInferenceRemediation::test_precision_preset_infer_all_tasks[detection]`
- `backend/tests/test_automl_trainer.py::TestPrecisionPresetInferenceRemediation::test_precision_preset_infer_all_tasks[anomaly]`
- `backend/tests/test_automl_trainer.py::TestPrecisionPresetInferenceRemediation::test_precision_preset_infer_all_tasks[segmentation]`
- `backend/tests/test_automl_trainer.py::TestDetectionValidationLossRemediation::test_detection_validation_loss_not_constant_0_05`
- `backend/tests/test_automl_trainer.py::TestUnifiedInferenceAPI::test_infer_anomaly`
- `backend/tests/test_automl_trainer.py::TestUnifiedInferenceAPI::test_infer_detection`
- `backend/tests/test_automl_trainer.py::TestUnifiedInferenceAPI::test_infer_rgba_input`
- `backend/tests/test_automl_trainer.py::TestUnifiedInferenceAPI::test_infer_segmentation`
- `backend/tests/test_automl_trainer.py::TestUnifiedInferenceAPI::test_infer_classification`
- `backend/tests/test_qa_regressions.py::test_cancel_after_last_batch_skips_validation_and_checkpoint`

## 추가 확인 · R151 첫 실행과 한 건 저장

개발 서버에서 합성 사진의 확정 기록을 복제해 10만 건과 100만 건을 만들었습니다. 모두 색인에 들어가는 조건이며, 식별자와 사진 해시는 서로 다릅니다. 기존 색인을 지운 뒤 실제 생성문부터 커밋까지 쟀습니다. 저장은 자동 합격과 사람의 확정을 나눠 각 51회씩 장부에 한 건 삽입하고 커밋한 값입니다. HTTP 처리, 사진 저장과 모델 추론은 제외했습니다. 1분 부하는 각각 9.10~9.00, 8.70~8.46이었습니다.

| 장부 건수 | 색인 생성 | 한 건 저장 | 색인 전 중앙값 / 95백분위 | 색인 후 중앙값 / 95백분위 |
|---:|---:|---|---:|---:|
| 10만 | 0.499초 | 자동 합격 | 56.29 / 65.35 ms | 60.82 / 73.34 ms |
| 10만 | 0.499초 | 사람 확정 | 62.07 / 71.79 ms | 62.71 / 76.47 ms |
| 100만 | 4.283초 | 자동 합격 | 62.84 / 71.91 ms | 54.83 / 72.47 ms |
| 100만 | 4.283초 | 사람 확정 | 60.70 / 71.16 ms | 59.31 / 71.92 ms |

100만 건에서 10초 미만이므로 생성 시점을 유지했습니다. 한 건 저장의 차이는 건수별로 방향이 달라 속도가 개선됐다고 단정할 수 없습니다. 첫 측정은 준비에 쓴 한 건이 남아 `backend/tests/test_la3_index.py::test_page`의 10만 건 단언에서 실패했습니다. 임시 측정 코드에서 준비 기록을 지워 건수를 맞춘 뒤 `mvr` 1건 통과입니다.

통상 시작 시 `inspection.recover_watches → start_project → carried.start_check → ensure` 순으로 실행됩니다. `record_recovery.set_aside`가 기존 장부를 먼저 열고 잘못된 행을 확인합니다. 이어 `end_carried_passes`에서 `decision_records.connection → attach → _schema`를 거쳐 색인을 만듭니다. 구버전의 정책이나 지정 상태를 고치는 프로젝트는 앞선 `designation.migrate_all`에서 장부를 먼저 열 수도 있습니다. 서비스 시작은 프로젝트 대조를 3초까지 기다립니다. 이후에도 해당 프로젝트는 대조가 끝나야 판정에 답합니다. `line_inference._infer`에서 `routes._project`가 `carried.require_ready`를 거쳐 아직 대조 중이면 503을 돌려줍니다. 위 시간은 색인만 잰 값이며 전체 대조와 서비스 시작 시간은 더 걸립니다.

## 추가 확인 · R82 검사 재시작과 복원 안내

서비스가 시작할 때 검사를 열지 못하면 다음 순회에서 다시 열도록 따로 기록합니다. 잠금과 `TypeError`를 한 번씩 일으켰을 때 모두 목록을 열기 전에 감시가 다시 시작됐고 복원 안내는 나오지 않았습니다. 목록에서 상태를 계산하지 못한 검사는 운영 현황에서 건수와 함께 서버 로그를 확인하라고 안내합니다. 같은 검사에서 두 번 실패해도 한 건으로 세며, 상태 계산이 성공하면 안내를 거둡니다.

계산이 실패하거나 손상 표시를 거두려 할 때만 검사 설정과 사진 결과, 증거, 집계에 쓰인 JSON을 확인합니다. 사진 결과, 증거, 집계 값을 각각 중간에서 잘랐습니다. 두 번 더 순회해도 해당 검사만 복원 대상으로 남고 첫 화면에 다른 검사가 보였습니다. 장부는 합격을 내주지 않았고 합격 사본은 재검 폴더로 옮겨졌습니다.

| `inspection_unreadable` 호출 지점 | 다시 시도하는 경로 |
|---|---|
| `inspection.resume_inspections` | 일시적인 오류도 손상 표시에 의존하던 곳입니다. 이제 시작하지 못한 검사를 따로 기억해 다음 순회에서 재시도합니다. |
| `inspection.launch` | 파일 자체가 열리지 않을 때 대기·손상 표시를 통해 재개합니다. 이 경로를 유지했습니다. |
| `inspection.work` | 잠시 쓰지 못하면 대기하고 파일이 열리지 않으면 표시합니다. 두 경우 모두 직접 `launch_later`를 예약합니다. |
| `unstarted.inspections_again` | 매번 디렉터리를 살피고 대기·손상 표시가 있는 검사를 재확인합니다. 시작 실패도 따로 확인합니다. |
| `inspection.list_inspections` | 다음 목록 요청에서 다시 계산합니다. 누락 건수를 별도로 알립니다. |
| `home_summary.summarize` | 계산 오류일 때 프로젝트 수치를 알 수 없다고 표시하고 다음 조회에서 다시 계산합니다. |
| `carried.source_facts` | 근거를 읽지 못하면 값을 돌려주지 않고 다음 조회에서 다시 읽습니다. |
| `carried.follows` | 두 오류 처리 경로 모두 다음 대조 요청에서 표시를 다시 읽습니다. |
| `inspection_evidence.history` | 장부로 이력을 보완하고 다음 이력 요청에서 다시 읽습니다. |
| `review_queue.entries` | 해당 요청에서만 검사를 제외하고 다음 요청에서 다시 읽습니다. |
| `lifecycle.references` | 모델을 사용 중으로 보아 삭제를 막고 다음 요청에서 다시 확인합니다. |
| `pass_stops._inspection` | 요청마다 열 수 있는지 다시 확인합니다. 파일이 열려도 손상 표시가 남아 있으면 합격을 막습니다. |

## 추가 확인 · R286 결과 확인 화면

결과 확인 화면에서 현재 보고 있는 모델의 자동 확인 실패 여부를 읽어 모델 이름 밑에 모델 목록과 같은 안내를 표시합니다. 확인을 마친 모델로 바꾸면 안내가 사라집니다. 개발 서버에서 합성 자료로 운영 현황과 결과 확인 화면을 각각 1366×768, 1920×1080으로 열어 안내문과 주변 수치가 잘리지 않는 것을 확인했습니다.

## 보완 시험

- `mvr` 백엔드에서 처음 5건이 실패했습니다. 첫 수정 뒤 3건 통과, 2건 실패였습니다. 수동 순회 시험이 감시 작업자를 관리하는 내부 앱을 사용하도록 고친 뒤 10건이 통과했습니다. 추가 시험은 재시작 2건이 통과했고 집계 손상 1건이 실패했습니다. 집계까지 확인하도록 고친 뒤 최종 10건 통과, 건너뜀 0건, 실패 0건입니다. `test_unreadable_files_2026_12_24.py`, `test_inspection_waits_for_its_file_2026_12_25.py`에서 관련 사례를 골랐습니다.
- `mvr` 브라우저 시험은 수정 전 2건 실패, 수정 후 `model-names.spec.ts` 15건, `operation.spec.ts` 10건, 임시 화면 확인 4건으로 총 29건 통과, 건너뜀 0건, 실패 0건입니다.
- 개발 서버에서 API 타입 두 벌을 다시 생성했습니다. 전체 백엔드 시험과 실제 설비, GPU 검사는 하지 않았습니다. 시험과 화면 확인을 마치고 작업 폴더에 남은 프로세스가 확인용 셸뿐이며 시험 포트가 닫힌 것을 확인한 뒤 개발 서버의 작업 사본을 삭제했습니다.

수정 전 또는 시험 준비 중 실패한 사례는 다음과 같습니다.

- `backend/tests/test_unreadable_files_2026_12_24.py::test_start_retries_a_live_inspection_without_a_restore_notice[locked]`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_start_retries_a_live_inspection_without_a_restore_notice[calculation]`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_truncated_photo_stays_unreadable_across_rounds[evidence-details]`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_truncated_photo_stays_unreadable_across_rounds[photos-result]`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_the_operation_page_counts_a_run_the_list_could_not_summarize`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_truncated_photo_stays_unreadable_across_rounds[status_counts-bucket]`
- `결과 확인에서 보고 있는 모델의 자동 확인 실패를 알린다`
- `운영 현황에 상태 계산 오류로 빠진 검사 수와 복원하지 말라는 안내가 보인다`

`05de66f28`에서 한 번 실행한 `mvg web` 51920429863은 인계 시점에 진행 중입니다. 로컬 대기 명령만 종료했습니다.

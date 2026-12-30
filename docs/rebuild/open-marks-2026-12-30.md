# 학습 시간, 판정 사유, 사전 학습 파일, 묶음 크기, 서버 시작과 평가 대상 점검

페이지는 수정하지 않았습니다. 예상 시간의 `basis`는 기존 사전 형식을 유지합니다. R753에서만 응답 모델과 웹의 사유 코드 형식 및 예비 문장을 변경했습니다. 개발 서버에서 `scripts/generate_api_types.py`와 `scripts/generate_web_api_types.py`를 실행하고 두 생성물을 가져왔습니다. 두 파일 모두 새 사유 코드만 추가됐습니다. 조정자의 승인에 따라 선택한 모델을 전달하는 `routes.py`와 판정 사유를 분류하는 `pass_stops.py`도 수정했습니다.

## R357 · 기본 모델별 예상 시간

분류 모델이 바뀌어도 사진 수와 크기, 장치 등이 같으면 이전 모델의 학습 시간이 표시됐습니다. 기본 학습 예상, 후보별 예상, 작업 시작 기록에서 이미 선택한 `backbone`을 `durations.basis`로 전달해 분류의 비교 조건에 `model`을 넣었습니다. 모델 선택이나 장치 조회를 추가하지 않았습니다.

- `test_estimate_separates_the_two_default_models`에서 빠른 분류로 기록한 123초가 분류 경량형으로 바뀐 뒤 사라졌습니다.
- `test_duration_basis_matches_the_engine_start`에서 빠른 분류, 분류 경량형, 분류 정밀형에 각각 CPU와 CUDA를 지정했습니다. 실제 사진을 가져오고 작업을 접수한 뒤 엔진 호출 직전의 설정을 대역으로 받았습니다. 시작 전 조회 조건, 저장한 작업의 `durationBasis`, 엔진에 넘긴 모델이 일치했습니다. 두 장치의 선택을 모사했으며 이 사례에서 GPU 학습은 하지 않았습니다.
- 같은 사례에서 변경 전 작업이 뒤늦게 끝나면 `_record_training_duration`이 작업에 저장된 옛 조건 그대로 999초를 기록합니다. 옛 조건으로는 이 값이 조회됩니다. 새 조건은 키까지 일치하는 행만 읽으므로 예상값이 비어 있다가 새 측정 45초를 넣은 뒤에는 기본·후보 조회 모두 45초만 표시합니다.

## R359 · 판정 사유 여덟 개

기존 공통 문구로는 조치할 내용을 알 수 없었습니다. 각 코드에 원인과 조치가 담긴 문장을 추가했습니다. `test_other_reasons_have_sentences`는 여덟 코드를 확인합니다. `test_every_server_reason_has_its_own_sentence`는 `pass_stops.REASONS` 전체를 순회해 빈 문장과 공통 문구도 거부합니다.

| 코드 | 분류 | 개별 기록에 남는 경로 |
| --- | --- | --- |
| `model_deleted` | RECORD | `routes._model`이 삭제된 모델을 거절하면 `_predict_from`을 호출한 `inspection.work`가 사진별 오류로 저장합니다. |
| `not_found` | RECORD | `model_kind.require_model_kind`에서 `store.job_entry`가 모델을 찾지 못하면 `inspection.work`가 해당 오류를 남깁니다. |
| `line_model_mode` | RECORD | 접수 전에 거절할 수도 있습니다. 접수 뒤 `evaluate`의 `prepare_line_model`에서 발생하면 `line_inference._infer`가 `failed(exc.code)`를 거쳐 `record_line`으로 저장합니다. |
| `enhancement_mismatch` | RECORD | `routes._predict_photo`가 화질 개선 설정 불일치를 거절하면 `inspection.work`가 처리 오류를 기록합니다. |
| `unsupported_model` | RECORD | 라인에서는 `REFUSALS`에 있어 HTTP 오류로 거절합니다. 사진 검사에서는 `_predict_photo`의 `require_model_kind`가 거절하면 `inspection.work`가 처리 오류를 기록합니다. |
| `learned_enhancement_requires_review` | RECORD | `_predict_photo`가 학습한 모델로 개선한 사진의 판정을 재검으로 바꾸고 그 사유를 남깁니다. |
| `calibration_processing_failed` | RECORD | `anomaly.assessment`가 검증 점수 계산 실패를 기록하고 `_anomaly_predict`가 그 사유를 사진에 전달합니다. |
| `insufficient_good_score_variation` | RECORD | 같은 경로에서 양품 점수가 구분되지 않을 때의 사유를 사진에 전달합니다. |

여덟 코드 모두 개별 판정으로 저장될 수 있습니다. 라인 응답으로만 끝나는 `ANSWER`는 없습니다. 각 오류를 실제 장비로 유발하는 시험은 하지 않았습니다.

## 엔진 시작 직전에 사라진 파일

시작 알림이나 화질 개선 준비 도중 사라진 파일을 엔진이 다시 받으려 할 수 있었습니다. 두 시작 경로에서 `_run_engine`을 부르기 직전에 사전 학습을 요청한 분류 경량형과 정밀형의 파일을 다시 확인합니다. 파일이 없거나 비었거나 확인 도중 읽을 수 없게 되면 기존 모델별 안내로 중단합니다. 재시도는 현재 사전 학습을 사용하지 않는 경우에만 가능하므로 파일을 요구하지 않습니다.

개발 서버의 격리된 학습 환경에서 두 분류 설정과 라이브러리 소스를 확인했습니다.

- 경량형은 `PytorchcvWeightsLoader` → `pytorchcv.models.common.model_store.download_model` → `get_model_file` → `_download` → `requests.get`입니다. 파일 경로를 넘겨도 상위 폴더에서 파일을 찾고 누락되거나 해시가 맞지 않으면 받으려 합니다.
- 정밀형은 `TorchvisionWeightsLoader` → `torchvision.models.get_model` → `torch.hub.load_state_dict_from_url` → `download_url_to_file` → `urllib.request.urlopen`입니다. 명시한 로컬 파일도 없으면 기본 가중치로 돌아갑니다.

두 경로 모두 설치된 버전에 로컬 파일만 허용하는 환경 변수나 인자가 없습니다. 캐시 위치만 바꿔서는 다운로드 시도를 막을 수 없습니다. 엔진은 수정하지 않았습니다. 최종 확인을 통과한 뒤 사라지거나 손상된 경우에는 기존 `getitune_fit.py`의 `stay_offline.install()`이 프록시 설정을 제거하고 외부 주소 조회와 연결을 차단합니다. 이때 라이브러리 내부의 다운로드 함수 호출 자체까지 막지는 못합니다.

`test_file_gone_at_engine_handoff`와 `test_disappearing_file_refuses_before_any_fetch`는 시작 알림에서 파일이 사라졌을 때 두 모델 모두 대역에 도달하지 않는지 확인합니다. 후자는 기본·직접 선택 각각에 실제 임시 파일을 만들고 지운 뒤 거절 문장도 대조합니다. `test_no_training_fetches_a_file.py`는 마지막 확인 후의 차단과 실제 CPU 엔진의 누락·빈 파일·손상 사례까지 확인합니다. 실제 외부 다운로드는 하지 않았습니다.

## 학습 사진 네 장의 묶음 크기

분류 설정 화면에서 서버의 기본 묶음 크기가 학습 사진 수보다 커도 그대로 보였습니다. `training_catalogue`는 두 분류 모델에 대해 `getitune_fit.fit`처럼 학습용 사진 수와 기본 묶음 크기 중 작은 값을 표시합니다. 검증·시험 사진은 제외하며 학습 요청과 엔진 설정은 그대로입니다. `test_form_batch_fits_the_training_split`에서 학습 4장, 검증 2장, 시험 2장일 때 두 모델 모두 4장을 표시했습니다. 이 사례에서는 모델을 학습하지 않았습니다.

## R751 · 서버 시작 전 데이터 폴더 확인 (첫 수정 당시)

아래의 계정 저장소 열기 방식과 서비스 재시작 정책은 이 문서 뒤의 OM9와 OM6에서 변경했습니다.

개발 서버에서 실제 명령과 앱 구성을 사용하고 수신 함수만 대역으로 바꿨습니다. 수정 전에는 폴더가 없으면 운영체제 오류 번호와 경로만 나왔습니다. 빈 폴더를 주면 계정 0개로 수신 함수에 도달하고 프로젝트 저장소까지 생겼습니다. 첫 관리자 입력을 마치지 못한 설치에서도 서버가 시작됐습니다.

- `team_restore.data_lock`은 폴더를 여는 단계에서 경로가 없으면 폴더 이름과 디스크 연결·마운트, 폴더 이동 여부를 확인하라는 문장을 전합니다. 잠금을 얻은 뒤 다른 파일을 열다가 난 오류는 구분합니다.
- `team_server serve`는 잠금을 잡은 상태에서 이관과 앱 생성 전에 기존 계정 저장소를 읽기 전용으로 확인합니다. `init`과 설치 도구가 남긴 `accounts/accounts.sqlite`의 계정 한 개 이상이 기준입니다. 위치 기록이나 파일 생성은 첫 관리자 등록 전에 끝나므로 그것만으로는 부족합니다. 새 표시는 만들지 않았습니다. 비어 있으면 경로와 함께 디스크가 마운트되지 않았거나 설치가 끝나지 않았을 가능성을 알립니다. 두 경우 모두 종료 코드는 78입니다.
- 관리자 비밀번호 재설정도 같은 조건을 확인합니다. 백업·사전 점검·이관은 없는 폴더와 빈 폴더를 먼저 거부합니다. 백업 실패 이력도 쓰지 않으며 기존의 프로젝트만 있는 저장소를 처리할 수 있습니다. 복원은 아직 없는 경로에 백업을 풀 수 있습니다. 빈 일반 폴더는 안내 후 그대로 두며 실제 마운트된 빈 폴더로 복원하는 경로는 유지했습니다.
- `test_team_data_start.py`에서 경로 누락과 빈 폴더를 명령별로 검사하고 첫 설치 중단 후 재개, 백업부터 새 경로 복원 후 시작까지 확인합니다.
- 처음 확인한 시작 스크립트는 파이썬 명령 전에 일반 실행은 `state`, 오프라인 실행은 `weights`를 만들었습니다. 조정자의 승인에 따라 두 스크립트와 서비스 단위를 수정했습니다. 두 경로 모두 계정 파일이 없을 때 장치 확인이나 가중치 복사 전에 멈춥니다. 오프라인 첫 준비인 `--init-only`는 예외입니다. 스크립트 두 개 각각에서 경로 누락, 빈 폴더, 기존 파일만 있고 계정 파일은 없는 폴더로 두 번씩 실행하고 매번 상위 폴더 아래 파일과 디렉터리가 그대로인지 비교합니다. 시험용 장치 확인은 실행되면 `state`를 남기고, 수신 함수는 계정 수만 출력합니다. 준비된 폴더에서는 두 스크립트 모두 첫 계정으로 시작합니다.
- 변경 전 두 시작 스크립트와 서버 소스에 78을 종료 코드로 쓰는 다른 경로가 없음을 확인했습니다. 개발 서버의 `systemd-analyze exit-status 78 226`은 각각 CONFIG와 NAMESPACE입니다. 새 서비스 단위에 [RestartPreventExitStatus](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html#RestartPreventExitStatus=)를 설정해 78일 때 자동 재시작하지 않습니다. 이 경우 상태는 `failed (Result: exit-code)`, 주 프로세스는 `code=exited, status=78/CONFIG`로 표시됩니다. 저널에는 경로와 함께 디스크 연결·마운트, 서비스 설정 경로, 첫 설치 명령을 알리는 한국어 문장이 남습니다. 이미 등록된 단위는 재등록 전까지 5초마다 재시도합니다. 위의 두 번 연속 실행으로 재시도 때도 쓰지 않음을 확인했습니다.
- `ReadWritePaths`는 그대로입니다. 등록한 경로 자체가 없으면 실행 명령 전에 서비스 관리자가 멈춥니다. 개발 서버에 설치된 서비스 관리자 249의 메시지 형식과 [해당 소스](https://github.com/systemd/systemd/blob/v249/src/core/execute.c#L3904-L3905)를 확인했습니다. 영문 환경에서 경로를 자리표시자로 쓰면 다음과 같습니다. 이 경우에는 78 예외가 적용되지 않습니다.

```text
Failed to set up mount namespacing: <데이터 경로>: No such file or directory
Failed at step NAMESPACE spawning <실행 경로>: No such file or directory
code=exited, status=226/NAMESPACE
```

실제 디스크를 분리하거나 서비스 단위를 등록하지 않았습니다. 실제 서비스 상태와 저널을 수집한 결과가 아니며 버전과 언어 설정에 따라 표시가 다를 수 있습니다.

## R753 · 저장된 평가에 포함되지 않은 사진

시험 사진을 평가한 모델에서 검증 사진의 근거 지도를 요청하면 판정에 실패했다고 안내했습니다. `_evaluated_with`가 저장된 평가에서 해당 사진의 행을 찾지 못하고 학습 당시 사진의 분할도 평가 분할과 다르면 `not_evaluated`와 ‘이 사진은 이번 평가 대상에 포함되지 않았습니다.’를 돌려줍니다. 평가한 분할에서 행 또는 판정이 없으면 기존 `no_prediction`을 유지합니다. 검사 사진의 동작은 바꾸지 않았습니다.

`test_explanation_scope.py`는 동일한 모델의 시험 사진과 검증 사진으로 두 사유를 확인합니다. 두 경우 모두 응답에는 지도와 판정이 없으며 그림을 직접 요청해도 같은 문장과 상태 422가 나옵니다.

## 화면 확인

개발 서버에서 임시 팀 서버 두 대와 예제 사진을 사용했습니다. 브라우저에서 1366×768과 1920×1080으로 학습 요약, 고급 학습 설정, 판정 목록과 상세를 캡처해 원래 크기로 확인했습니다. 화면 파일은 바꾸지 않았으며 캡처는 저장소에 넣지 않았습니다.

- 학습 가능 사진 18장에 측정이 없으면 ‘이 조건으로 학습한 기록이 없습니다’가 보입니다. 6장이라 시작할 수 없으면 대시와 시작 불가 안내가 나옵니다. 두 경우 모두 예상 초·분은 나오지 않습니다. 고급 설정의 분류 경량형 묶음 기본값은 4였습니다.
- 판정 기록 저장 경로를 통해 사유 여덟 개를 각각 넣었습니다. 목록과 상세에 조치 문장이 나왔습니다. 사진이 연결되지 않은 상세에는 사진 없음 안내도 함께 보였습니다. 작은 화면에서 양품 점수 문장의 끝이 잘려 문장을 줄였습니다.

## 검증 경과

- 네 건의 수정은 `225b66d20c`, 재시도 사례의 설치 환경 의존 제거는 `dd8fc3d0f4`, 판정 목록의 안내 단축은 `6b66ba3ddf`, 학습 시간의 실제 비교 조건을 쓰는 시험은 `03b3505413`입니다. 서버 시작과 설치는 `df3f4fe4fb`, `10c8472a99`, 평가 사유와 타입은 `93fc83dd92`, `a3266707b6`입니다.
- 개발 서버에서 한 번에 한 작업, pytest는 최대 네 프로세스로 실행했습니다. 전체 백엔드 모음은 병합 후 통합 단계에서 실행하므로 여기서는 실행하지 않았습니다. 관련 모듈·함수·경로·사유 코드 검색 결과 중 공개 실행 대상 734개 파일 목록은 조정자에게 전달했습니다. 이 목록 전체를 개별 시험 결과에 합산하지 않았습니다.
- 아래 수치는 같은 시험을 여러 번 실행한 경우가 있어 실행별로 구분합니다. 처음 네 건을 고친 뒤 `mvr`에서 표시가 있던 파일, 정적 검사 세 파일과 다운로드 방지 시험은 147개 통과했습니다. `dd8fc3d0f4`에서 확장한 여덟 파일은 252개 통과, 1개 실패였습니다. `backend/tests/test_training_from_nothing.py::test_every_strength_that_can_arrive_is_the_same_training`의 대역이 다섯 인수만 받아 실제 함수로 바꿨습니다.
- R751의 첫 번째 `mvr` 설치 시험 12개 파일은 276개 통과, 2개 건너뜀, 1개 실패였습니다. `backend/tests/test_team_data_start.py::test_restore_uses_a_new_destination_and_refuses_an_unmounted_empty_folder`에서 첫 시작 없이 백업해 프로젝트 저장소가 없었습니다. 시험에 첫 시작을 넣었습니다. 대상은 `test_team_data_start`, `test_backup_lock_wait_2026_12_19`, `test_installer_first_day`, `test_install_guards`, `test_offline_bundle`, `test_container_backup`, `test_site_zone_installation_2026_12_24`, `test_team_addresses`, `test_team_operational_storage`, `test_optional_installation`, `test_offline_license_wheels`, `test_service_image_path_alias`입니다.
- `93fc83dd92`의 `mvr` 12개 파일은 254개 통과, 1개 건너뜀, 2개 실패였습니다. `backend/tests/test_team_data_start.py::test_offline_init_only_prepares_a_folder_both_launchers_can_start`의 시험용 실행기가 시간대 확인까지 가로채서 일반 파이썬 호출은 그대로 실행하도록 고쳤습니다. `backend/tests/test_explanation_scope.py::test_explanation_distinguishes_another_split_from_an_unanswered_photo`와 재확인 때 추가한 `backend/tests/test_crosscheck_explain_2026_12_20.py::test_stored_class_overrides_argmax_and_missing_class_is_unavailable`에서는 판정이 누락된 시험 사진까지 평가 대상 밖으로 분류했습니다. 저장된 행이 사라질 수 있어 학습 당시 분할을 확인하도록 고쳤습니다. 세 사례는 `-p no:mv_free_apps`로도 같은 실패를 확인했습니다.
- 수정 전 `mvr` 재현 사례는 `backend/tests/test_team_data_start.py::test_no_command_writes_to_a_missing_or_empty_disk[serve-missing]`, `backend/tests/test_team_data_start.py::test_no_command_writes_to_a_missing_or_empty_disk[serve-empty]`, `backend/tests/test_team_data_start.py::test_interrupted_first_setup_cannot_serve_until_init_finishes`, `backend/tests/test_team_data_start.py::test_launcher_refuses_before_writing_and_an_old_unit_can_retry[missing-run]`, `backend/tests/test_team_data_start.py::test_launcher_refuses_before_writing_and_an_old_unit_can_retry[empty-offline/start]`, 위의 평가 사유 시험입니다. 화면 대역을 고친 뒤 빈 폴더와 첫 설치 중단 상태에서 계정 없는 시작을 다시 확인했습니다. 임시 화면 시험 `training and decision reasons`는 첫 시도에 시작할 수 없는 사진 수로 예상 시간 문장을 찾아 실패했고, 두 상태를 나누어 확인했습니다.

## 최종 코드 `a3266707b6`의 확인 결과

- `mvr` 백엔드 14개 파일에서 334개 통과, 2개 건너뜀, 0개 실패입니다. 두 건은 명령이 없는 환경을 요구하는 사례와 호스팅 환경에서만 이미지를 만드는 사례입니다. 설치 도구와 오프라인 실행은 모의 환경과 실제 첫 계정 등록으로 확인했습니다. 실제 이미지는 만들지 않았습니다.
  - `test_crosscheck_rounds_sixth_2026_12_26`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`
  - `test_training_from_nothing`, `test_second_start`, `test_no_training_fetches_a_file`
  - `test_team_data_start`, `test_installer_first_day`, `test_kept_memory_limit_2026_12_30`, `test_backup_lock_wait_2026_12_19`, `test_site_zone_installation_2026_12_24`
  - `test_explanation_scope`, `test_crosscheck_explain_2026_12_20`
- `mvr` 별도 검토 시험 14개 파일에서 41개 통과, 기존 예상 실패 2개, 건너뜀과 일반 실패는 없었습니다. 이 두 건은 처음 요청한 네 건과 별개입니다.
- `mvr` 팀 브라우저에서 6개 통과, 1개 건너뜀, 0개 실패입니다. `label-correction`, `line-resume`, `recheck-reasons`, `rehearsal`과 임시 화면 시험을 실행했습니다. 전용 CUDA 리허설 설치가 없어 해당 사례는 건너뛰었습니다. 줄인 안내까지 여덟 문장이 두 화면 크기에서 모두 끝까지 보였습니다.
- `mvr` 실제 백엔드 브라우저에서 7개 통과, 0개 건너뜀, 0개 실패입니다. `apply`, `operation`, `explanation`의 전체 흐름을 실행했습니다. 마지막 파일은 임시 사본 끝에 평가 대상 밖 사진을 요청하는 경우를 덧붙였습니다. 보통 결과 목록에서는 평가에 포함된 사진만 엽니다. 시험에서는 검증 사진을 지정해서 실제 서버가 답한 내용을 크게 보기의 지도 응답으로 연결했습니다. 1366×768과 1920×1080 모두 아래쪽에 ‘이 사진은 이번 평가 대상에 포함되지 않았습니다.’가 한 줄로 보이고 지도는 나오지 않았습니다.
- `mvr` 웹 타입 검사와 린트가 통과했습니다. 단위 시험은 401개 파일에서 3,720개 통과, 예상 실패 16개, 0개 건너뜀, 일반 실패 0개입니다. 시험 어댑터로 `train`, `explanation`, `crosscheck-explain-2026-12-20`, `help-report`, `review-walk`, `stage-pages` 브라우저 시험을 실행해 85개 통과, 0개 건너뜀, 0개 실패였습니다.
- `mvr` 연동 시험 `test_server_reasons`, `test_doctor`, `test_replay`, `test_soak`에서 72개 통과, 2개 건너뜀, 0개 실패였습니다. 장치와 영상 시험에 필요한 외부 도구를 지정하지 않았습니다.
- 초기 네 건을 반영한 `225b66d20c`의 `mvg http` 실행 번호 `52711364494`는 보고 시점에 진행 중이어서 통과 여부를 합산하지 않았습니다. 대상은 `compare-unseen`, `criterion-change`, `data-readiness`, `enhancement`, `first-day`, `journey`, `ocr`, `sb-training`, `sf-train`, `status-reads`, `storage-admin`, `training-facts`, `training-navigation`, `training-retry`, `training-rounds`, `training-sample`, `training`, `training-curves`입니다. 이 18개 파일은 최종 코드에서 다시 실행하지 않았습니다.
- 개발 서버에서 실행한 pytest와 하위 시험 명령, 타입 생성기, 임시 설치·연동 환경, CPU 학습 엔진, 웹 빌드와 단위 시험, 브라우저, 임시 팀·HTTP 서버와 수신기 모두 종료했습니다. 작업 폴더와 임시 폴더를 기준으로 실행 중인 프로세스를 나열했을 때 확인용 셸 하나만 남았고 시험 포트에 열린 수신기는 없었습니다. `mvr --drop`으로 작업 폴더와 임시 폴더를 제거했습니다. 로컬의 호스팅 결과 대기 프로세스만 종료했고 호스팅 실행은 취소하지 않았습니다.

## 관리자 안내서와 업데이트 안내에 넣을 문장

**데이터 폴더를 옮기거나 별도 디스크를 쓸 때**

서버가 데이터 폴더나 계정 저장소를 찾을 수 없다고 알리면 새로 초기화하지 마십시오. 데이터 디스크가 연결되고 마운트되었는지, 서비스 설정의 경로가 실제 데이터 폴더와 같은지 확인하십시오. 디스크를 다시 연결한 뒤에는 기존 계정 저장소가 보이는지 확인하고 `systemctl --user start modu-team`으로 직접 시작하십시오. 첫 설치에서만 `deploy/install` 또는 오프라인 설치의 `deploy/offline/start --init-only`로 관리자 계정을 준비하십시오.

**업데이트 후 서비스 등록**

이 단락은 첫 수정 당시의 안내입니다. 아래 OM6 결정으로 대체했습니다. 서비스는 5초마다 시작을 다시 시도하며 누락된 데이터 폴더를 만들지 않습니다. 서비스 상태에 `226/NAMESPACE`가 보이면 실행 전에 서비스 관리자가 쓰기 허용 경로를 찾지 못했을 수 있습니다. 저널에 나온 경로와 마운트 상태부터 확인하십시오.

## R751 후속 점검 · 데이터 디스크가 보이지 않을 때의 설치와 유지 관리

서버 시작을 막아도 설치를 다시 실행하면 빈 마운트 지점에 관리자를 만들 수 있었습니다. 예약 백업은 실패 표시와 잠금 파일을 남겼고, 백업 뒤 재시작과 인증서 발급, 선택 파일 설치, 판정 장치 확인, 업그레이드도 원래 디스크가 없는 곳에 폴더를 만들었습니다.

### 확인 기준과 기록

셸 명령은 `deploy/require-data`를 거쳐 Python 명령과 같은 `deploy/prepared.py`의 `require_prepared`를 실행합니다. 표준 라이브러리로 기존 `accounts/accounts.sqlite`만 읽기·쓰기 모드로 열어 미완료 쓰기를 복구한 뒤 `users`에 계정이 하나라도 있는지 확인합니다. 경로 기록이나 빈 계정 파일만으로는 시작할 수 없습니다. 준비되지 않았으면 경로와 디스크 연결, 마운트, 서비스 설정을 확인하는 방법을 알리고 78로 끝냅니다. 데이터 폴더 아래에 잠금 파일이나 실패 표시를 남기지 않습니다.

첫 설치와 복원은 계정이 없을 때도 가능합니다. 이때는 서비스 계정의 설정 폴더(`XDG_CONFIG_HOME` 또는 홈의 `.config`)에서 웹 서버와 예약 백업 유닛의 데이터 경로, 환경 파일의 `MV_DATA`, 별도 지정한 `MODU_SERVICE_ENV`와 설치 폴더의 `.team-backend/.installed-data`를 확인합니다. 설치할 때 만든 유닛의 `ReadWritePaths` 중 첫 경로가 데이터 폴더입니다. 어느 한 곳이라도 같은 경로를 가리키면 디스크를 확인하라는 문장을 출력하고 중단합니다. 운영자가 이 경로에 새로 설치하거나 복원하기로 결정한 경우에만 첫 준비 명령에 `--new-installation`을 붙입니다. 이 옵션으로 기존 자료를 덮어쓸 수는 없습니다. 경로가 등록되지 않았다면 인증서나 첫 관리자 비밀번호 파일만 있어도 첫 설치를 진행합니다.

`.team-backend/.installed-data`에는 데이터 폴더의 절대 경로 한 줄만 저장합니다. 계정이 만들어진 것을 확인한 뒤 같은 폴더의 임시 파일을 이름 변경으로 교체합니다. 이전 설치는 준비된 폴더에서 설치, 업그레이드, 시작 중 처음 실행한 명령이 기록을 채웁니다. 이동한 폴더에 계정이 있으면 새 경로를 기록합니다. `.team-backend/.installed-options`는 장치와 설치 옵션을, `.team-install-lock.log`는 설치 작업을 기록합니다. 둘 다 데이터 경로 기록을 대신하지 않습니다. `deploy/uninstall:75–78`에서 실행 환경과 함께 경로 기록도 지웁니다. 남겨 둔 서비스 환경 파일은 이후에도 확인합니다. 경로 기록은 백업 대상이 아닙니다.

기록은 설치 폴더와 서비스 계정 단위입니다. 이전 버전에서 서비스를 등록하지 않았고 경로 기록도 남기기 전에 디스크를 분리했다면 첫 설치와 구별할 수 없습니다. 읽기 전용 서비스나 컨테이너에서는 설치 폴더의 기록을 만들거나 바꿀 수 없을 때 경고하고 준비된 데이터로 시작합니다. 이때 서비스 등록 정보가 있으면 그 정보가 보호합니다. 쓰기 가능한 설치 환경에서 설치나 업그레이드를 실행하면 기록이 남습니다.

### 명령별 확인 위치

| 명령 | 처음 확인하는 곳과 동작 |
| --- | --- |
| `deploy/install` | 47행에서 첫 설치 여부를 확인하며, 123–125행에서 관리자 준비와 경로 기록을 마치고 실행 환경을 설치합니다. |
| `deploy/offline/start`, `deploy/offline/prove-service` | 12·14행에서 첫 준비와 시작을 구분합니다. 검증용 서버도 6행에서 인증서를 만들기 전에 확인합니다. |
| `deploy/run`, `deploy/install-service` | 각각 17행과 68행에서 포트 확인이나 인증서 생성에 앞서 확인합니다. |
| `deploy/self-signed-cert`, `deploy/install-optional` | 각각 56행과 42행입니다. 등록되지 않은 경로에서는 계정보다 먼저 실행할 수 있습니다. 인증서 조회와 선택 파일 검증은 쓰지 않습니다. |
| `deploy/install-runtime`, `deploy/register-pretrained` | 각각 175행과 6행에서 확인합니다. 설치 상태 조회는 쓰지 않습니다. |
| `deploy/backup`, `deploy/backup-scheduled`, `deploy/resume-after-backup` | 각각 17행, 5행, 15행입니다. 예약 백업은 실패 표시를 쓰는 처리기를 등록하기 전에, 재시작은 이 백업이 서비스를 멈춘 경우에 잠금을 잡기 전에 확인합니다. |
| `deploy/upgrade` | 44행에서 확인합니다. 이전 설치에 검사 도구가 없으면 52행에서 대상 커밋의 같은 Python 코드를 실행합니다. |
| `deploy/restore` | 21행에서 첫 준비 여부를 확인한 뒤 같은 옵션을 복원 명령에 전달합니다. |
| `backend/team_server.py` | 851행에서 초기화, 856행에서 비밀번호 재설정, 964행에서 시작을 확인합니다. 870행은 초기화 성공 뒤 경로를 기록합니다. |
| `backend/team_restore.py` | 2254행에서 백업, 점검, 이관, 복원을 확인합니다. `data_lock`도 폴더가 사라졌을 때 같은 오류를 냅니다. |
| `backend/inspection_device.py` | 308행에서 장치 확인 전, 240행에서 기록 직전에 확인합니다. |

### 복원과 예약 백업

아직 없는 새 경로로 복원할 수 있습니다. 이미 있는 빈 폴더는 `team_restore.is_mount`가 운영체제의 마운트 여부와 `/proc/self/mountinfo`에서 확인합니다. 빈 마운트 지점에 디스크가 붙지 않았으면 명시 옵션을 주어도 복원하지 않습니다. 이 확인으로 연결된 디스크가 의도한 디스크인지는 구별할 수 없습니다. 등록된 경로에 새로 복원하는 방법은 배포 안내와 관리자 안내서에 반영했습니다.

예약 백업을 거절하면 `modu-team-backup.service`가 실패 상태가 되고 원인은 `journalctl --user -u modu-team-backup.service`에 남습니다. 이 유닛은 한 번 실행하고 끝납니다. 다음 예약 시각은 타이머가 정합니다. 디스크를 다시 연결한 뒤에도 같은 설치의 유닛에 실패 상태와 종료 시각이 남아 있으면 `backup_schedule.read`와 `cut_short`가 이를 읽습니다. `operations_status.storage_issues`는 `backup_failed`, 백업 화면은 `scheduledCutAt`을 표시합니다. 자세한 문장은 저널에서 확인해야 합니다. 다음 성공이 있거나 재부팅 등으로 유닛 상태가 사라지면 이 실패를 데이터 폴더에서 복원해 표시할 수 없습니다. `test_a_run_killed_before_it_wrote_anything_is_a_failure_without_a_result`가 실패 표시 파일 없이 유닛 상태만 남은 경우와 다음 성공을 다룹니다.

### 판정 장치 확인 명령을 부르는 곳

- `deploy/install-runtime:151`의 `|| true`는 그대로입니다. GPU 선택 시에도 첫 계정을 만든 뒤 `install-runtime auto`를 부릅니다. 직접 실행해도 175행에서 먼저 확인하므로 시작부터 계정이 없으면 78로 끝납니다. 확인 뒤에 디스크가 사라지면 장치 확인 명령이 쓰기를 거절하지만 이 줄은 오류를 전달하지 않습니다. 실제 GPU 설치는 실행하지 않고 순서를 코드로 확인했습니다.
- `deploy/run:63`은 17행을 통과한 폴더만 사용합니다. 이후의 장치 확인 실패는 기존처럼 CPU로 처리하며 서버 시작에서도 계정 저장소를 확인합니다.
- `scripts/rebuild/gpu_install_check.py:17`은 `gpu_exercises.settings`가 `GPU_SET_DATA`에서 얻은 `args.data`를 넘깁니다. 설치한 폴더가 준비되지 않았으면 `check_output`이 78을 받아 중단합니다.
- `backend/upgrade_comparison.py:902`는 대조할 버전에서 `probe-read-only --print-device`를 실행합니다. 경로나 계정이 필요 없고 `checked_probe()`의 결과만 출력합니다. 명령행 해석기가 새 명령을 모른다고 답할 때만 이전 방식으로 임시 폴더에 기록하고 지웁니다. 시간 초과, 다른 오류와 잘못된 출력은 다시 실행하지 않습니다. 답이 없으면 CPU를 쓰는 기존 규칙은 유지했습니다.

### 설치와 복구 절차를 읽어 본 결과

- `.github/workflows/installed-service.yml`에서 `service_settings.sh`는 서비스의 쓰기 제한을 조사합니다. `installed_service.sh:19–28`은 사전 점검 뒤 첫 비밀번호 파일만 있는 미등록 경로에 설치합니다. 계정을 만든 뒤 선택 파일을 설치하고 자체 서명 인증서를 발급하며 서비스를 등록합니다. 시작과 로그인, 학습, 판정, 쓰기 제한 확인은 모두 준비된 경로에서 진행합니다.
- `.github/workflows/customer-life.yml`의 A는 `customer_life.sh`에서 공개 버전을 설치한 뒤 인증서와 서비스를 준비합니다. 백업과 업그레이드, 되돌리기와 재업그레이드는 계정이 있는 폴더에서 실행합니다. 복원 두 번은 타이머와 서버를 멈추고 각각 기록에 없는 새 경로로 진행합니다. 복원 뒤 서비스 설정과 인증서를 옮겨 등록합니다. 삭제 후 다시 설치할 때는 기존 계정이 남아 있습니다.
- B는 이전 버전을 백업하고 서비스 설정과 유닛을 옮긴 뒤 `deploy/offline/build`와 묶음 검증을 실행합니다. 묶음의 `install --no-init`은 실행 환경만 준비합니다. 첫 설치는 인증서만 있는 미등록 경로에서 `--init-only`를 실행하며, 오프라인 업데이트는 계정이 남아 있는 기존 경로를 사용합니다. 되돌릴 때는 새 데이터를 옮기고 **이전 공개 버전**의 `deploy/restore`를 실행합니다(362행). 현재 고정된 공개 버전에는 경로 확인과 새 옵션이 없습니다. 앞으로 이 규칙을 포함한 버전으로 기준을 올리면 이 단계는 등록된 경로로 복원하므로 디스크를 확인한 뒤 `--new-installation`을 명시해야 합니다.
- C는 별도 디스크를 마운트한 뒤 첫 설치를 하고 공간 부족, 백업·설치·이관 중단과 포트 충돌을 재현합니다. 업그레이드와 복구 명령을 시작할 때 계정이 남아 있습니다. `upgrade_rehearsal.sh`도 준비된 경로에서 업그레이드하고 서로 다른 새 경로로 복원합니다. 이들 여정의 스크립트와 워크플로는 바꾸지 않았습니다.
- `web/scripts/team-e2e.sh`와 `web/e2e-tour/first-two-days.sh`는 복원 점검과 첫날 화면에서 사용할 예약 백업을 준비합니다. 계정 없는 폴더의 백업을 시험하는 절차는 아니었습니다. 전자는 백업용 관리자를 따로 준비하고 후자는 첫 관리자 준비를 백업 앞으로 옮겼습니다. 계정이 없는 백업의 거절은 `test_team_data_start.py`에서 확인합니다.

### OM4·OM5·OM9 · 계정 저장소 확인 결과

아래 ‘경로’ 자리에는 실제 절대 경로가 나옵니다. 종료 코드는 이 확인에서 중단했을 때의 값입니다. 통과한 명령의 최종 결과는 각 명령이 결정합니다.

| 상태 | 종료 코드 | 안내 |
| --- | --- | --- |
| 경로 없음 | 78 | 데이터 폴더 ‘경로’를 찾을 수 없습니다. 디스크가 연결되고 마운트되었는지, 폴더를 다른 위치로 옮겼는지, 서비스 설정의 폴더 경로가 맞는지 확인하십시오. 처음 설치할 때만 `deploy/install` 또는 `deploy/offline/start --init-only`로 설치를 완료하십시오. |
| 계정 파일 없음 | 78 | 데이터 폴더 ‘경로’에 설치가 완료된 기록이 없습니다. 데이터 디스크가 마운트되지 않았거나 설치가 끝나지 않았을 수 있습니다. 디스크 연결과 서비스 설정의 폴더 경로를 확인하십시오. 처음 설치할 때만 `deploy/install` 또는 `deploy/offline/start --init-only`로 설치를 완료하십시오. |
| 등록된 경로에서 첫 설치 또는 복원 시도 | 78 | 데이터 폴더 ‘경로’에 설치가 등록되어 있습니다. 디스크가 연결되지 않았을 수 있습니다. 마운트 상태와 서비스 설정의 경로를 확인하십시오. 이 경로에 새로 설치할 때만 첫 설치 명령에 `--new-installation`을 붙여 다시 실행하십시오. 복원 명령에서는 마지막 문장이 ‘이 경로에 새로 복원할 때만 복원 명령에 `--new-installation`을 붙여 다시 실행하십시오.’입니다. |
| 등록 정보 확인 실패 | 78 | 데이터 폴더 ‘경로’의 설치 등록 여부를 확인할 수 없습니다. 서비스 설정을 확인하십시오. |
| 폴더에 쓰기 불가 | 78 | 데이터 폴더 ‘경로’에 쓸 수 없어 계정 저장소를 복구할 수 없습니다. 디스크가 읽기 전용인지, 서비스 계정에 쓰기 권한이 있는지 확인하십시오. |
| 미완료 복원 | 78 | 데이터 폴더 ‘경로’의 복원이 끝나지 않았습니다. 같은 백업과 경로로 복원을 다시 실행하십시오. 복원 명령 자체는 기존 중단 기록을 검증합니다. |
| 폴더 밖을 가리키는 계정 파일 | 1 | 데이터 폴더 ‘경로’의 계정 저장소가 폴더 밖을 가리킵니다. 바로 가기를 지운 뒤 다시 실행하십시오. |
| 일반 파일 아님 | 78 | 데이터 폴더 ‘경로’의 계정 저장소가 일반 파일이 아닙니다. 설치 경로를 확인하십시오. |
| 하드 링크 | 1 | 데이터 폴더 ‘경로’의 계정 저장소에 하드 링크가 있습니다. 다른 이름을 지운 뒤 다시 실행하십시오. |
| 읽기 권한 없음 | 78 | 데이터 폴더 ‘경로’의 계정 파일을 읽을 수 없습니다. 서비스 계정의 읽기 권한을 확인하십시오. |
| 계정 파일이나 상위 폴더에 쓰기 불가 | 78 | 데이터 폴더 ‘경로’의 계정 저장소에 쓸 수 없습니다. 파일과 상위 폴더의 쓰기 권한을 확인하십시오. |
| 저널에 접근하거나 복구할 수 없음 | 78 | 데이터 폴더 ‘경로’의 계정 저장소를 복구할 수 없습니다. 디스크 상태와 계정 파일 및 저널의 읽기·쓰기 권한을 확인하십시오. |
| 빈 파일 | 78 | 데이터 폴더 ‘경로’의 계정 파일이 비어 있습니다. 원래 디스크와 백업의 계정 파일을 확인하십시오. |
| 형식 오류 | 78 | 데이터 폴더 ‘경로’의 계정 파일 형식이 올바르지 않습니다. 원래 계정 저장소의 위치를 확인하십시오. |
| 잘린 파일 | 78 | 데이터 폴더 ‘경로’의 계정 파일이 일부만 남아 있습니다. 디스크를 점검하고 온전한 백업에서 복원하십시오. |
| 무결성 또는 구조 오류 | 78 | 데이터 폴더 ‘경로’의 계정 저장소가 손상되었거나 구조가 다릅니다. 백업을 확인하고 복원하십시오. |
| 계정 0개 | 78 | 데이터 폴더 ‘경로’의 계정 저장소에 계정이 없습니다. 원래 디스크와 백업을 확인하십시오. |
| 다른 작업이 사용 중 | 1 | 데이터 폴더 ‘경로’의 계정 저장소를 다른 작업이 사용 중입니다. 작업이 끝난 뒤 다시 시도하십시오. |
| 그 밖의 접근 오류 | 78 | 데이터 폴더 ‘경로’의 계정 저장소를 읽을 수 없습니다. 디스크와 접근 권한을 확인하십시오. |
| 설치 경로 기록 실패 | 78 | 데이터 폴더 ‘경로’의 경로를 저장할 수 없습니다. 설치 폴더의 쓰기 권한을 확인하십시오. 시작 때 설치 폴더가 읽기 전용이면 경고 후 진행합니다. |
| 정상 계정 또는 원상 복구된 계정, 허용된 첫 준비 | 통과 | 추가 안내 없음 |
| 사람이 만든 빈 일반 폴더에 복원 | 1 | 복원 대상이 이미 있습니다. 아직 없는 새 데이터 경로를 지정하십시오. |

계정 저장소는 `shared_accounts.AccountStore`가 SQLite 기본 롤백 저널 방식(`DELETE`)으로 엽니다. 정전으로 커밋 전의 변경이 본 파일에 남은 경우 읽기 전용 연결에서 되돌릴 수 없었습니다. 이제 공통 검사에서 기존 파일만 여는 `mode=rw`로 연결해 첫 읽기(`PRAGMA schema_version`)에서 SQLite가 복구하도록 합니다. 그 뒤에 헤더, 페이지 길이, `quick_check`, 계정 열과 첫 행을 확인합니다. 계정이 없던 위치에는 파일을 만들지 않습니다. 복구할 저널은 지우거나 무시하지 않습니다. OM9 사례는 커밋되지 않은 변경과 저널을 함께 되놓고 첫 시작과 두 번째 시작이 모두 성공하며 저널이 처리된 것을 확인합니다. 별도 사례가 저널 모드와 읽기 불가능한 저널의 거절도 확인합니다.

시작 전에 이번 수정으로 여는 데이터베이스는 계정 저장소 하나입니다. 장치 확인과 기록 전, 설치 경로 기록 전에도 같은 검사를 통과합니다. 장치 기록 자체는 JSON이고 경로 기록은 텍스트입니다. 둘 다 SQLite를 열지 않습니다. `team_server`에서 시작 전에 `team_restore.account_summary`를 부르던 경로는 없어졌습니다. `team_restore`의 백업에서 계정 요약과 비밀 설정을 뺀 사본을 읽기 전에는 명령 진입 때 원본 계정을 복구합니다. 복원할 때 계정 요약은 백업에서 꺼낸 사본을 검사합니다. 이 함수들은 독립적으로 읽기 전용 연결을 열면 저널을 복구하지 못합니다. 그 밖에 판정 기록의 목록과 시각, 사진 유실, 알림 수신처를 읽는 연결은 백업·복원용입니다. 이번에 시작 전에 새로 여는 WAL 저장소는 없습니다.

### OM6 · 늦게 연결된 디스크

서비스의 `RestartPreventExitStatus=78`을 없앴습니다. `Restart=on-failure`와 `RestartSec=5`로 재시도합니다. 관리자는 상태에서 `activating (auto-restart)`와 `status=78/CONFIG`를, 저널에서 위의 경로와 조치 문장을 볼 수 있습니다. 디스크가 돌아오면 별도 시작 명령이 필요 없습니다. 이전에 등록한 서비스도 실패 후 재시도합니다. 새로 등록할 때 데이터 경로만 `ReadWritePaths=-…`로 지정하여 경로 자체가 없어도 서비스 관리자가 실행 전에 `226/NAMESPACE`로 끝내지 않게 했습니다. 기존 등록을 바꾸지 않으면 경로가 없을 때 종전 시스템 문장이 보일 수 있습니다.

쓰기 제한이 적용된 경우 해당 경로가 사라지면 상위 폴더는 `ProtectSystem=strict`와 `ProtectHome=read-only` 범위에 남아 있어 서비스가 경로를 만들 수 없습니다. 별도 허용한 검사 폴더와 가중치 경로, 격리된 임시 폴더의 권한은 그대로입니다. 운영체제에서 이 제한을 지원하지 않아 설치 시 제한을 뺀 경우에도 시작 스크립트가 먼저 중단합니다.

`mvg workflow installed-service.yml` 실행 52733719496(`23ff0ec2ff`)은 두 작업 모두 통과했습니다. 각 운영체제에서 빈 폴더와 없는 폴더를 차례로 두고, 각 상태에서 두 차례 한국어 거절과 경로 불변을 확인했습니다. 실제 폴더를 되놓은 뒤 자동으로 다시 응답하기까지 호스팅 환경의 Ubuntu 24.04에서는 각각 19초, Ubuntu 22.04에서는 각각 24초가 걸렸습니다. 두 작업 모두 원래 데이터 폴더에서 서비스가 실행 중임을 마지막에 확인했습니다.

계정 복구까지 포함한 `2d49483aa`에서 같은 `mvg` 실행 52736174590의 두 작업도 통과했습니다. 빈 폴더와 없는 경로 순으로 Ubuntu 24.04에서 15초와 14초, Ubuntu 22.04에서 24초와 24초였습니다. 각 경우에 거절 두 번, 경로 불변, 시작 명령 없는 회복과 최종 정상 기동을 확인했습니다. 두 실행의 시간은 각 호스팅 작업에서 기존 설치 여정을 마친 뒤 측정한 값이며 개발 서버나 실제 장비의 복구 시간은 아닙니다.

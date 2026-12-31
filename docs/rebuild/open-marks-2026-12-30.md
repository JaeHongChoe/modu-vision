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
| `deploy/upgrade` | 46행에서 확인합니다. 이전 설치에 검사 도구가 없으면 61행에서 대상 커밋의 같은 Python 코드를 실행합니다. 되돌리는 도중 이전 코드로 바뀌었다면 53행에서 보관한 검사 도구를 확인한 뒤 실행합니다. |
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
| 사람이 만든 빈 일반 폴더에 복원 | 1 | 복원 대상 ‘경로’이 이미 있습니다. 디스크를 마운트한 빈 폴더나 아직 없는 새 데이터 경로를 지정하십시오. |

계정 저장소는 `shared_accounts.AccountStore`가 SQLite 기본 롤백 저널 방식(`DELETE`)으로 엽니다. 정전으로 커밋 전의 변경이 본 파일에 남은 경우 읽기 전용 연결에서 되돌릴 수 없었습니다. 이제 공통 검사에서 기존 파일만 여는 `mode=rw`로 연결해 첫 읽기(`PRAGMA schema_version`)에서 SQLite가 복구하도록 합니다. 그 뒤에 헤더, 페이지 길이, `quick_check`, 계정 열과 첫 행을 확인합니다. 계정이 없던 위치에는 파일을 만들지 않습니다. 복구할 저널은 지우거나 무시하지 않습니다. OM9 사례는 커밋되지 않은 변경과 저널을 함께 되놓고 첫 시작과 두 번째 시작이 모두 성공하며 저널이 처리된 것을 확인합니다. 별도 사례가 저널 모드와 읽기 불가능한 저널의 거절도 확인합니다.

시작 전에 이번 수정으로 여는 데이터베이스는 계정 저장소 하나입니다. 장치 확인과 기록 전, 설치 경로 기록 전에도 같은 검사를 통과합니다. 장치 기록 자체는 JSON이고 경로 기록은 텍스트입니다. 둘 다 SQLite를 열지 않습니다. `team_server`에서 시작 전에 `team_restore.account_summary`를 부르던 경로는 없어졌습니다. `team_restore`의 백업에서 계정 요약과 비밀 설정을 뺀 사본을 읽기 전에는 명령 진입 때 원본 계정을 복구합니다. 복원할 때 계정 요약은 백업에서 꺼낸 사본을 검사합니다. 이 함수들은 독립적으로 읽기 전용 연결을 열면 저널을 복구하지 못합니다. 그 밖에 판정 기록의 목록과 시각, 사진 유실, 알림 수신처를 읽는 연결은 백업·복원용입니다. 이번에 시작 전에 새로 여는 WAL 저장소는 없습니다.

### OM6 · 늦게 연결된 디스크

서비스의 `RestartPreventExitStatus=78`을 없앴습니다. `Restart=on-failure`와 `RestartSec=5`로 재시도합니다. 관리자는 상태에서 `activating (auto-restart)`와 `status=78/CONFIG`를, 저널에서 위의 경로와 조치 문장을 볼 수 있습니다. 디스크가 돌아오면 별도 시작 명령이 필요 없습니다. 이전에 등록한 서비스도 실패 후 재시도합니다. 새로 등록할 때 데이터 경로만 `ReadWritePaths=-…`로 지정하여 경로 자체가 없어도 서비스 관리자가 실행 전에 `226/NAMESPACE`로 끝내지 않게 했습니다. 기존 등록을 바꾸지 않으면 경로가 없을 때 종전 시스템 문장이 보일 수 있습니다.

쓰기 제한이 적용된 경우 해당 경로가 사라지면 상위 폴더는 `ProtectSystem=strict`와 `ProtectHome=read-only` 범위에 남아 있어 서비스가 경로를 만들 수 없습니다. 별도 허용한 검사 폴더와 가중치 경로, 격리된 임시 폴더의 권한은 그대로입니다. 운영체제에서 이 제한을 지원하지 않아 설치 시 제한을 뺀 경우에도 시작 스크립트가 먼저 중단합니다.

`mvg workflow installed-service.yml` 실행 52733719496(`23ff0ec2ff`)은 두 작업 모두 통과했습니다. 각 운영체제에서 빈 폴더와 없는 폴더를 차례로 두고, 각 상태에서 두 차례 한국어 거절과 경로 불변을 확인했습니다. 실제 폴더를 되놓은 뒤 자동으로 다시 응답하기까지 호스팅 환경의 Ubuntu 24.04에서는 각각 19초, Ubuntu 22.04에서는 각각 24초가 걸렸습니다. 두 작업 모두 원래 데이터 폴더에서 서비스가 실행 중임을 마지막에 확인했습니다.

계정 복구까지 포함한 `2d49483aa`에서 같은 `mvg` 실행 52736174590의 두 작업도 통과했습니다. 빈 폴더와 없는 경로 순으로 Ubuntu 24.04에서 15초와 14초, Ubuntu 22.04에서 24초와 24초였습니다. 각 경우에 거절 두 번, 경로 불변, 시작 명령 없는 회복과 최종 정상 기동을 확인했습니다. 두 실행의 시간은 각 호스팅 작업에서 기존 설치 여정을 마친 뒤 측정한 값이며 개발 서버나 실제 장비의 복구 시간은 아닙니다.

### OM7·OM8 · 학습 묶음과 판정 사유

검출과 영역 분할의 `training_catalogue`는 두 작업의 학습 입력을 만드는 `snapshot`과 같은 `detection.assign_state`를 확인한 사진의 사본에 적용합니다. 학습 배정 결과만 세고 분류와 같은 곳에서 묶음 크기의 상한을 적용합니다. 웹에서 다시 계산하지 않습니다. 훈련 자료의 분할과 엔진 코드는 그대로입니다. 별도 엔진인 회전 박스 실험 모델은 `rfdetr_fit`이 설정값을 그대로 사용해 표시값도 4입니다.

검토자가 넣은 12장(학습 2장, 검증 10장)은 사진별 표시는 있으나 이전 학습과 분할 기록이 모두 없었습니다. 개발 서버에서 확인한 결과 이 상태에서는 두 작업 모두 첫 학습 규칙대로 9장과 3장으로 다시 나눠 묶음이 4였습니다. 같은 사진의 분할 기록이 있으면 두 작업 모두 2장과 10장이 유지돼 묶음이 2였습니다. 이 차이는 입력을 직접 만든 사례에서 확인했으며 화면에서 정한 분할이 유실되는 현상은 확인되지 않았습니다. `test_dense_batch_catalogue.py`는 첫 학습, 일부만 배정된 자료, 입력 참조가 없는 옛 학습을 두 작업에서 검사합니다. 옛 학습은 `splits.record`가 사진별 표시를 분할 기록으로 쓰므로 2장과 10장을 유지합니다.

판정 결과와 웹의 `enhancement_mismatch` 문장을 ‘학습 기록과 모델 파일의 화질 개선 설정이 다릅니다. 모델 담당자가 다시 학습해야 합니다.’로 통일했습니다. 개발 서버의 임시 팀 서버에 예제 사진과 판정 기록을 넣고 1366×768과 1920×1080에서 위치 검출·영역 분할 경량형의 고급 학습 설정, 결정 기록 목록과 상세를 원래 크기로 확인했습니다. 학습 두 장을 기록했을 때 두 화면에서 모두 ‘한 번에 보는 사진 수’의 빈칸과 기본값에 2가 보였습니다. 작은 화면의 목록에서 긴 안내가 잘려 문장을 줄이고, 다시 캡처해 두 줄 안에 조치까지 나오는 것을 확인했습니다. 상세에는 원본 사진을 찾지 못한 안내도 따로 표시됩니다. 캡처는 저장소 밖에 두었습니다.

### 검토자가 작성한 시험의 변경 내역

기준은 `e702f46855`에 합쳐진 `test_crosscheck_openmarks_2026_12_30.py`입니다. 검토자가 복구한 가져오기와 검출용 이름표 및 12장 준비 자료를 유지했습니다. 예상 실패 표시를 모두 걷어낸 뒤 표시를 만들던 공통 함수도 지웠습니다.

| 사례 | 변경 | 이유 |
| --- | --- | --- |
| `prepared` 공통 준비 | 첫 준비에 `--new-installation` 추가 | 이 대역은 준비하기 전부터 서비스가 경로를 등록해 두었습니다. 명시한 첫 설치만 허용합니다. |
| `test_a_start_after_a_power_failure_in_a_write_of_the_accounts` | OM9 예상 실패 표시 제거 | 복구 가능한 저널로 두 번 시작하고 자동 복구를 확인했습니다. |
| `test_a_repeated_installation_does_not_begin_a_second_one_on_a_missing_disk` | OM1 표시 제거, 설치 대역의 인터프리터 교체 대상 줄을 현재 대역에 맞춤 | 공통 대역도 준비된 저장소를 만듭니다. 이 사례는 계속 실제 계정 프로그램을 사용합니다. |
| `test_no_entry_writes_where_the_disk_is_not_mounted` | OM2·OM3의 매개변수별 표시와 표시용 사전 제거 | 쓰기 전후 비교와 명령별 매개변수를 모두 유지했습니다. |
| `test_no_entry_writes_where_the_disk_is_not_mounted`의 두 서비스 등록 경로 | 설치 자료를 저장소 안의 임시 폴더로 옮기고 78과 경로·디스크 안내까지 확인 | 호스팅 환경의 임시 경로는 서비스에서 볼 수 없어 디스크 확인보다 먼저 거절됐습니다. 기존 비교를 통과해도 OM3가 해결됐다는 뜻은 아니었습니다. |
| `test_a_chosen_model_is_asked_and_recorded_under_the_same_basis`, `test_a_file_that_vanishes_after_the_last_check_ends_the_job_without_a_model` | 두 모델에 대해 이 사례 안에서만 사전 학습 금지 설정을 해제 | CPU 실행에서 요청 자체가 422로 끝났습니다. 앞 사례는 파일 확인을 대역으로 처리하고 뒤 사례는 임시 파일을 만들었다가 없앱니다. 기존 검증은 유지했습니다. |
| `test_an_upgrade_leaves_an_empty_mount_point_as_it_is` | OM2 표시 제거 | 백업 폴더보다 먼저 설치를 확인합니다. |
| `test_a_start_beside_an_account_store_that_cannot_be_used`, `test_a_start_on_a_folder_that_became_read_only` | OM4 표시 제거 | 계정과 폴더의 이상을 장치 기록 전에 거절합니다. |
| `test_a_restore_into_a_folder_the_operator_made_says_what_path_to_name` | OM5 표시 제거 | 복원할 수 있는 경로를 안내합니다. |
| `test_the_form_of_every_task_shows_the_batch_the_engine_uses` | 조정자의 결정에 따라 기존 12장의 학습 2장·검증 10장을 `frozenTrainingSplits`에 기록하고 OM7 표시 제거 | 실제로 2장을 유지하는 상태에서 확인합니다. 검토자의 마지막 검증문은 한 글자도 바꾸지 않았습니다. |
| `test_a_photo_judged_with_other_enhancement_settings_than_the_training` | OM8에서 두 문구가 같고 담당자와 재학습을 말하는지 추가 확인. 웹 형식 검사에 따라 속성명과 값 사이에 줄바꿈도 허용하고 문자열 전체는 그대로 대조 | 기존 판정과 사유 코드 확인만으로는 잘못된 안내를 잡을 수 없었습니다. |

개발 서버에서 `3234766e34`의 시험 자료와 분할 기록을 그대로 두고 `training_options.py`만 `e702f46855`의 수정 전 파일로 바꾼 뒤 `--runxfail`로 실행했습니다. 검출 세 모델과 영역 분할 두 모델이 모두 4를 보여 두 사례가 원래 검증문에서 실패했습니다. 파일을 되돌린 뒤 `2598b17fe`에서 같은 두 사례와 첫 학습·이전 버전·일부 배정 여섯 사례, 되돌리기 세 사례를 실행해 11개 모두 통과한 다음 OM7의 예상 실패 표시를 제거했습니다.

### 업그레이드를 되돌리다가 중단된 경우

업그레이드를 되돌리는 중간에도 복원 중단과 같은 파일 이름을 사용합니다. 이때 계정 폴더 자체가 이미 옮겨졌을 수 있습니다. 처음에는 이 상태를 전부 거절해 파일 이동이나 코드 교체 도중 실패하면 안내받은 재개 명령까지 막혔습니다. 이제 `deploy/upgrade --return`으로 이어서 실행할 때만 중단 표시의 내용, 설치 폴더에 보관된 기록의 해시, 되돌리기 단계와 설치 경로를 대조한 뒤 진행합니다. 실제 이동 전에는 기존 도구가 사본과 도구 전체를 다시 확인합니다. 일반 시작과 업그레이드에는 이 예외가 적용되지 않습니다. 미완료 표시만 만들어 둔 경우도 두 번 거절하고 경로가 바뀌지 않는지 점검했습니다.

### 후속 수정의 검증 기록

`cc3844f027` 이후 검토본 `0de613025e`, `294a77d12f`, `e702f46855`와 R760이 포함된 `5a680c2db9`를 차례로 합쳤습니다. 공통 확인은 `558ba8c3b1`, 설치 경로 기록과 첫 준비 예외는 `6530a7b5be`·`6bc4a10a45`, 기록 없는 장치 확인은 `4c2e072f7a`, 계정 검사와 서비스 재시도는 `41c9aa66ac`·`23ff0ec2ff`·`88d0a9bc51`, 중단된 되돌리기 재개는 `2598b17fe6`입니다. 묶음 크기와 사유 안내는 `20b020f4eb`·`d8ce8254ad`·`76c438514b`, 검토 사례와 새 분할 시험은 `cd927eca75`·`0e1bec515c`입니다. 요청·응답 모델을 바꾸지 않아 형식 생성기는 실행하지 않았습니다.

#### 수정 도중 실패한 사례와 재확인

아래는 개발 서버 `mvr`의 실행별 수치입니다. 중복 실행을 합산하지 않았습니다.

- 첫 11개 파일은 404개 통과, 1개 건너뜀, 2개 실패였습니다. `backend/tests/test_crosscheck_deploy_2026_12_22.py::test_refusal_cleans_up_before_restart`에서 대상 밖에 둔 손상 파일을 백업이 건너뛰었습니다. `backend/tests/test_second_start.py::test_real_second_start_replays_from_the_recorded_seed`는 별도 문제 R760으로 중단됐습니다.
- 자동 정리 플러그인을 끄고 위 백업 사례, `backend/tests/test_backup_secrets_by_hand_2026_12_22.py::test_a_failed_backup_leaves_nothing_behind_and_starts_the_service_again`, `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_the_form_of_every_task_shows_the_batch_the_engine_uses[detection]`, `backend/tests/test_crosscheck_openmarks_2026_12_30.py::test_the_form_of_every_task_shows_the_batch_the_engine_uses[segmentation]`을 실행해 4개가 실패했습니다. 당시 검출의 이름표와 검토 사진 수가 잘못됐고 분할 기록이 없었습니다. 위 표의 최종 준비 자료를 적용했습니다.
- `88d0a9bc51`에서 정전·권한·잠금 등 9개는 통과하고 `test_refusal_cleans_up_before_restart`는 여전히 실패했습니다. 읽을 수 없는 학습 시간 저장소도 일반 파일로 백업할 수 있었습니다. `2d49483aa8`에서 백업할 때 반드시 설정을 읽고 지워야 하는 도우미 저장소를 손상시키도록 시험 자료를 바꿨습니다. 중단 뒤 재시작과 파일 정리에 관한 검증문은 유지했습니다.
- `2d49483aa8`의 12개 파일에서 439개 통과, 2개 건너뜀, 1개 실패였습니다. `backend/tests/test_data_folder_links.py::test_a_link_that_stays_inside_the_data_folder_is_no_reason_to_stop`이 바로 가기에서 계정을 만들려다 멈췄습니다. 플러그인을 끄고 이 사례와 위 백업 거절을 다시 실행했을 때도 바로 가기 사례만 실패했습니다. `47b6c47ca1`에서 계정부터 준비하고 옮긴 뒤 연결하니 해당 파일 23개가 통과했습니다.
- `47b6c47ca1`의 10개 파일에서 441개 통과, 1개 실패였습니다. `backend/tests/test_server_setup.py::test_forced_stop_preserves_unconfirmed_attempt_and_previous_backup`은 백업을 끊기 전에 계정이 없어 거절됐습니다. 플러그인을 끈 재실행도 같았습니다. `b9433fc524`에서 계정이 있는 상태로 바꿔 해당 파일 60개가 통과했습니다.
- `76c438514b`의 15개 파일은 542개 통과, 3개 실패였습니다. `backend/tests/test_crosscheck_deploy_2026_12_22.py::test_rollback_failures_keep_a_recoverable_copy[git]`과 `backend/tests/test_crosscheck_deploy_2026_12_22.py::test_rollback_failures_keep_a_recoverable_copy[mv]`는 플러그인을 꺼도 실패해 위와 같이 재개 조건을 고쳤습니다. R760은 pytest의 루트가 `backend`여서 전체 경로를 준 제외 옵션이 듣지 않고 다시 실행됐습니다. 두 차례 멈춘 엔진은 담당 조정자가 해당 프로세스 번호와 작업을 확인하고 종료했습니다. 최초 실행에서 제 TERM 신호만으로는 종료되지 않았습니다. 조정자의 지시에 따라 R760 수정본을 합친 뒤 `3234766e34`에서 해당 파일 전체를 실행해 5개 통과했습니다. 최종 실행에서도 제외하지 않았습니다.

#### 화면과 브라우저

- 개발 서버 `mvr`에서 임시 팀 서버로 `admin-setup.spec.ts`, `server-care.spec.ts`, `rehearsal.spec.ts`와 화면 확인용 임시 시험을 실행했습니다. 첫 실행은 19개 통과, 1개 건너뜀, 1개 실패였습니다. `[team] › e2e-team/server-care.spec.ts:69:1 › 업그레이드 준비는 상태와 명령을 보이고 사전 점검만 실행한다`에서 제가 화면 확인용으로 넣은 판정 기록 8건이 업그레이드 점검에 잡혔습니다. 화면 확인을 해당 점검 뒤로 옮겨 20개 통과, 1개 건너뜀, 실패 없음이었습니다. 전용 GPU 설치가 필요한 사례는 실행하지 않았습니다.
- `mvg http` 실행 52737456061(`9c6fca11f9`)은 57개 통과, 1개 건너뜀, 실패 없음입니다. `criterion-change`, `enhancement`, `ocr`, `site-time`, `status-reads`, `training-facts`, `training-rounds`, `training` 여덟 브라우저 파일을 실행했습니다.

#### 최종 검증

개발 서버에서 진행한 백엔드 검사는 한 번에 한 작업, 최대 네 프로세스였습니다. 아래 두 묶음은 `0e1bec515c`에서 실행했습니다. 30개 파일에서 1,138개 통과, 2개 건너뜀, 실패와 예상 실패는 없었습니다.

- `mvr` 첫 묶음은 621개 통과, 2개 건너뜀입니다. `test_crosscheck_deploy_2026_12_22.py`, `test_crosscheck_openmarks_2026_12_30.py`, `test_site_zone_installation_2026_12_24.py`, `test_crosscheck_firstday_2026_12_22.py`, `test_backup_restore_review_2026_12_22.py`, `test_server_care_2026_12_22.py`, `test_team_data_start.py`, `test_installer_first_day.py`, `test_dense_batch_catalogue.py`, `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py`, `test_site_time_guard.py`, `test_second_start.py`, `test_kept_memory_limit_2026_12_30.py`를 실행했습니다. 검토자의 105개와 재시작 5개가 모두 통과했습니다. 개발 서버에 장치 조회 명령이 있어 명령이 없을 때의 한 사례를 건너뛰었고, 호스팅 환경에서만 허용하는 이미지 빌드도 건너뛰었습니다.
- `mvr` 둘째 묶음은 517개 통과입니다. `test_crosscheck_allowed_folders_round2_2026_12_22.py`, `test_release_lock_records.py`, `test_backup_secrets_by_hand_2026_12_22.py`, `test_crosscheck_joins_2026_12_29.py`, `test_folder_grants_upgrade_2026_12_22.py`, `test_team_restore_photos.py`, `test_upgrade_comparison.py`, `test_server_setup.py`, `test_team_relocation.py`, `test_data_folder_links.py`, `test_install_guards.py`, `test_inspection_device.py`, `test_inspection_probe_process.py`, `test_acceptance_service_sandbox.py`, `test_container_backup.py`를 실행했습니다.
- 공개 실행에서 제외된 시험의 첫 `mvr` 실행은 40개 통과, 2개 예상 실패, 1개 실패였습니다. 공개 실행에서 제외된 파일 한 개의 `test_a_failed_scheduled_backup_never_writes_outside_the_data_folder`가 계정부터 확인하면서 원래의 실패 처리에 도달하지 못했습니다. 플러그인을 끈 재실행도 같은 결과였습니다. `f3aeda70b0`에서 이 시험의 계정만 준비한 뒤 공개 실행에서 제외된 시험을 모두 다시 실행해 41개 통과, 2개 예상 실패, 실패 없음이었습니다.
- `f3aeda70b0`의 `mvr` 브라우저 시험에서 `install-guidance.spec.ts`와 `admin-setup.spec.ts`는 10개 모두 통과했습니다.
- `f3aeda70b0`에서 개발 서버의 `sh integrations/tests/server-test.sh`로 `test_doctor.py`, `test_replay.py`, `test_soak.py`를 실행했습니다. 63개 통과, 2개 건너뜀, 실패 없음입니다.
- 웹 검사의 첫 실행은 개발 서버 `mvr`과 호스팅 `mvg web` 52746081149 모두 형식 검사에서 중단됐습니다. 형식 검사기가 지적한 `messages.enhancement.ts`의 한 줄을 `9e225d9609`에서 나눴습니다. 문구는 같습니다.

### 사전 학습 파일이 없는 환경에서의 시험

학습을 지시하는 서버에서만 `training_options.available`을 바꾼 탓에 학습 작업을 받은 별도 프로세스에는 가중치가 없었습니다. 그 프로세스는 학습 직전에 같은 함수를 다시 호출합니다. 시험용 엔진이 종료 코드 3을 내기 전에 ‘분류 경량형’의 파일이 없다고 거절했습니다. 또 후보 비교 시험은 학습 입력 기록만 남으면 모든 실패를 완료로 간주해 이 문제를 드러내지 않았습니다.

`1472924435`에서 평가와 후보 비교에 쓰는 준비 함수 `stopping_engines`를 하나로 모았습니다. 이 시험에서만 두 엔진 실행 파일을 종료 코드 3을 내는 프로그램으로 지정하고, 임시 폴더에 경량형과 정밀형 각각의 대역 파일을 만듭니다. 실제 파일 이름은 제품의 `CACHE_FILES`에서 가져오며 서버와 작업 프로세스가 같은 폴더를 읽습니다. 후보 비교에서도 종료 코드 3을 확인해야 완료로 간주합니다. 제품 코드, 파일이 없어지는 시험, 실제 학습을 시작하는 환경은 바꾸지 않았습니다.

새 시험 `backend/tests/test_stand_in_training_weights.py`는 두 폴더를 비운 상태에서 시작합니다. 실제 학습 입력에 경량형과 사전 학습이 지정되고 작업 프로세스가 대역 엔진까지 도달하며 처음의 빈 폴더에는 아무것도 쓰지 않는지 확인합니다. 이 파일은 `scripts/ci/suite.py`가 모든 백엔드 시험을 모으는 호스팅 `backend` 작업에서 실행합니다. 가중치나 별도 학습 환경이 있어야만 실행하는 조건은 없습니다.

호스팅 `engine` 작업은 CPU용 별도 파이썬을 설치하고 `MODU_GETITUNE_PRETRAINED=0`으로 실행합니다. 분류 가중치는 제공하지 않습니다. `test_getitune_journey.live_daemon`도 기본값이 0이며 도우미의 `product_session`도 0을 지정합니다. 이 경로의 실제 경량형·정밀형 학습과 자동 후보 비교는 처음부터 학습합니다. 사전 학습을 명시적으로 요구하고 파일이 없는 경우에는 거절하는 것이 제품 규칙입니다. 이 거절과 파일 삭제, 비어 있거나 손상된 파일을 확인하는 시험은 각자 파일 상태를 정합니다. 재시작·후보 선택에서 직접 어댑터를 부르는 대역 시험은 같은 프로세스에서 파일의 유무를 지정하며 실제 재시작은 처음부터 학습합니다. 업그레이드 비교의 장치 확인은 모델을 학습하지 않습니다.

#### 빈 폴더에서 재현한 실패

개발 서버 `mvr`에서 수정 전 `f3aeda70b0`의 두 캐시 환경 변수 `PRETRAINED_WEIGHTS_CACHE_DIR`, `TORCH_HOME`을 같은 빈 임시 폴더와 그 아래 경로로 지정하고 별도 엔진 설정을 해제했습니다. 네 파일에서 228개 통과, 39개 실패, 건너뜀과 예상 실패 없음입니다. `test_no_page_compares_photos_2026_12_25.py`에서 22개 통과와 4개 실패, `test_evaluation_proves_its_photos_2026_12_25.py`에서 155개 통과와 35개 실패였습니다. `test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py`의 19개와 `test_every_candidate_sees_the_region_of_its_search_2026_12_25.py`의 32개가 통과했습니다. 마지막 파일은 대역 엔진까지 가지 않아도 통과하던 상태입니다. 아래 39개 모두 같은 경량형 파일 거절로 종료 코드 3을 보지 못했습니다.

```text
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_a_model_from_before_the_manifests[classification]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-another picture]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-in another mode]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-in another size]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-no picture]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-one pixel changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-the original changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-the original missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-the same pixels in other bytes]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-the unmasked original]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[classification-turned]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-another picture]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-in another mode]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-in another size]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-no picture]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-one pixel changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-the original changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-the original missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-the same pixels in other bytes]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-the unmasked original]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_under_a_masked_region[validation scores-turned]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[classification-missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[classification-one byte changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[classification-the same pixels in other bytes]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[validation scores-missing]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[validation scores-one byte changed]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_an_evaluation_without_a_region[validation scores-the same pixels in other bytes]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photo_that_is_refused_is_the_last_and_the_model_was_given_none[classification]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photo_that_is_refused_is_the_last_and_the_model_was_given_none[validation scores]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photos_that_are_as_they_were_are_evaluated[classification-a masked region]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photos_that_are_as_they_were_are_evaluated[classification-no region]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photos_that_are_as_they_were_are_evaluated[validation scores-a masked region]
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py::test_the_photos_that_are_as_they_were_are_evaluated[validation scores-no region]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[classification]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[classification]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[classification]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_what_is_not_known_yet_never_reads_as_good[classification]
```

`1472924435`에서 `mvg web` 52750624170은 형식 확인, 린트, 단위 시험과 빌드를 모두 통과했습니다. 이 작업의 출력에는 단위 시험 수가 없습니다.

### R359 후속 · 사유의 분류와 표본 집계

`36c2a15d93`에서 다섯 거절 사유(`model_deleted`, `not_found`, `line_model_mode`, `enhancement_mismatch`, `unsupported_model`)를 모델이 판정하지 못한 경우로 분류했습니다. 라인 시간의 실패 목록과 현장 근거의 판정 없음 목록, 알림과 공유 사유 처리 시험, 재검 안내 설계표에 반영했습니다. `learned_enhancement_requires_review`, `calibration_processing_failed`, `insufficient_good_score_variation`은 모델 답이나 점수가 있어 기존 라인 시간 분류를 유지했습니다. 여덟 사유의 통지와 확인 절차는 개별 기록을 따릅니다.

학습한 화질 개선 모델 때문에 재검이 된 사진은 실제 정책에서 표본에 들지 않았습니다. 나머지 두 점수 보류 사유는 사람이 확인하면 양품이나 검출한 불량으로 집계됐습니다. `b3f1362899`에서 `field_evidence.word`가 표본을 뽑을 때의 사유를 확인해 해당 부품을 두 수에서 뺐습니다. 사람의 결정으로 화면의 사유가 바뀌어도 이 규칙이 적용됩니다. 모델이 양품으로 보았으나 사람이 불량으로 확인한 경우에는 놓친 검사 기록 한 건이 그대로 남습니다.

#### 개발 서버에서 수정 전후 확인한 경우

- `mvr`에서 `1472924435`의 빈 가중치 폴더 15개 파일은 583개 통과, 1개 실패였습니다. `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[anomaly]`가 평가 작업 두 개를 보았습니다. 플러그인을 끈 단독 재확인과 기본 설정으로 파일 전체를 다시 실행했을 때는 통과했습니다. 원인을 단정하지 않았습니다.
- `mvr`에서 `17b9c188b0`의 사유 분류 시험은 686개 통과, 10개 예상 실패입니다. `test_line_timing` 81개, `test_field_tally_2026_12_24` 180개, `test_notice_fields_2026_12_23` 32개, `test_every_shared_reason_ends_in_a_round_2026_12_25` 60개, `test_acceptance_service_unit` 4개가 모두 통과했습니다. 나머지는 `test_no_page_compares_photos_2026_12_25` 26개, 라인 시간 교차 확인 두 파일 29개와 37개, `test_evidence_outlook` 237개 통과와 10개 예상 실패입니다.
- `mvr`에서 `17b9c188b0`의 표본 시험과 위 이상 탐지 한 사례를 플러그인 없이 실행해 9개 통과, 6개 실패였습니다. 이 중 화질 개선 두 사례는 실제 정책을 건너뛰고 표본을 만든 준비가 잘못됐습니다. `6f8d5817d2`에서 실제 정책을 거치도록 고치고 `e01c24f85c`에서 확인한 결과 9개 통과, 아래 화질 개선 이외의 네 사례가 실패했습니다. 이 네 사례에서 점수 보류의 유리한 집계를 재현했습니다.

```text
backend/tests/test_answer_of_the_model_2026_12_25.py::test_a_held_score_can_charge_a_miss_but_never_give_credit[True-OK-insufficient_good_score_variation]
backend/tests/test_answer_of_the_model_2026_12_25.py::test_a_held_score_can_charge_a_miss_but_never_give_credit[False-NG-insufficient_good_score_variation]
backend/tests/test_answer_of_the_model_2026_12_25.py::test_a_held_score_can_charge_a_miss_but_never_give_credit[False-NG-learned_enhancement_requires_review]
backend/tests/test_answer_of_the_model_2026_12_25.py::test_a_held_score_can_charge_a_miss_but_never_give_credit[True-OK-learned_enhancement_requires_review]
backend/tests/test_answer_of_the_model_2026_12_25.py::test_a_held_score_can_charge_a_miss_but_never_give_credit[False-NG-calibration_processing_failed]
backend/tests/test_answer_of_the_model_2026_12_25.py::test_a_held_score_can_charge_a_miss_but_never_give_credit[True-OK-calibration_processing_failed]
```

#### 사전 학습 파일 없이 실행한 과정

`mvr`에서 `e01c24f85c`의 가중치 캐시 두 곳을 비우고 GPU와 이상 탐지 엔진을 끈 채 자동 학습, 도우미, 자동 학습 재시작, 실제 CPU 엔진, 샘플 프로젝트, 후보의 평가 전 상태, 처음부터 학습, 여섯 번째 교차 확인을 실행했습니다. 8개 파일 171개 통과, 3개 건너뜀, 실패와 예상 실패 없음입니다. 건너뛴 것은 `test_getitune_journey`의 오프라인 특징 추출 1개와 `test_sample_project`의 특징 모델 2개입니다. 분류 가중치가 없어 건너뛴 과정은 없습니다.

`mvr`에서 `5bd7f52250`의 가중치 폴더를 비우고 호스팅 CPU 실행과 같이 `MODU_GETITUNE_PRETRAINED=0`을 지정했습니다. 검토자의 `test_crosscheck_openmarks_2026_12_30`은 105개 모두 통과했습니다. 경량형과 정밀형의 시간 산정 및 파일 소실 네 사례도 실행했습니다. 두 서비스 설치 사례는 호스팅 환경에서 경로가 임시 폴더라는 이유만으로 먼저 중단되는 일을 막고, 폴더가 없거나 비어 있을 때 디스크 안내와 78을 확인했습니다.

### 현장 근거 재집계와 업그레이드 안내

`62be646661`에서 처음 여는 프로젝트별 판정 저장소의 `field_repairs`에 새 집계 기준 `stored_evidence_without_uncalibrated_credit`을 남깁니다. `field_evidence._recount_stored_evidence`가 이전 요약과 부품별 집계, 판정 기록에 나타난 기준을 함께 찾습니다. 운영 모델이 없는 프로젝트도 새 버전의 `upgrade_comparison.compare`가 보고서를 쓰기 전에 저장소를 엽니다. 기존 프로젝트에 저장소가 없으면 빈 저장소를 만들지 않습니다. 비교 전의 점검이나 이전 버전의 답을 기록할 때에는 이 절차를 실행하지 않습니다.

이전 수와 새 수의 차이를 기준별로 구해 줄어든 양품과 검출한 불량을 각각 합합니다. 다른 기준에서 늘어난 수로 감소분을 상쇄하지 않습니다. 집계 결과와 기준 표시, `field_credit_recounts`의 두 수는 같은 저장점 안에서 바뀝니다. 이 표는 `backend/upgrade_changes.py`에 다시 만들 수 있는 집계로 등록했습니다. `test_held_score_recount`는 기록을 쓰는 순간에 오류를 일으켜 옛 요약만 남는지, 다음 시작에서 한 번만 다시 계산하는지, 시작과 비교를 반복해도 같은 숫자를 한 번만 기록하는지 확인합니다. 이전 요약의 기준을 뒷받침할 판정이 없거나 기존 집계에 포함된 판정 일부가 없어졌으면 두 수 모두 미상으로 남깁니다. `8447e4f838`은 손상된 판정의 색인을 만들지 못하는 경우에도 미상으로 안내하고, 기존 보고서가 읽지 못한 기록 목록을 유지합니다. 잠금이나 쓰기 실패를 완료로 처리하지 않습니다.

업그레이드 명령의 출력과 저장한 보고서의 `notices` 및 기존 API에 추가한 문구는 다음 두 가지입니다. 관리자 화면의 기존 대조 카드는 이 목록을 표시하지 않습니다. 해당 화면과 응답 형식은 변경하지 않았습니다.

- {name} · 판정 기록을 다시 집계해 확인한 양품 {good:,}개와 검출한 불량 {caught:,}개를 현장 근거에서 제외했습니다.
- {name} · 판정 기록이 부족해 현장 근거에서 제외한 양품과 불량 수를 알 수 없습니다. 판정 기록과 백업을 확인하십시오.

| 집계가 쓰이는 곳 | 보류한 점수로 할 수 없는 일 | 이번 배포에서 가능한 일 |
| --- | --- | --- |
| `field_evidence.permission`, `authority`, 검사·라인의 합격 조건 | 같은 모델과 기준으로 보정에 성공한 뒤에도 예전 검출 수로 목표를 충족하거나 자동 합격을 열 수 없습니다. | 자동 합격은 배포 설정으로도 닫혀 있습니다. 실제 배포 설정과 잠금을 푼 시험 설정에서 모두 확인합니다. |
| `reentry_facts`, `pass_progress.conditions` | 재지정 뒤의 양품 한 개나 필요한 검출 수를 채울 수 없습니다. | 부품 집계와 사람 확인은 계속합니다. 재지정으로 자동 합격이 열리지 않습니다. |
| `evidence_outlook.settled`와 `plan`, `routing_forecast.forecast` | 확인을 마친 검출 수나 목표 충족 여부를 부풀려 남은 검사량을 줄이지 못합니다. | 현재 배포는 자동 합격까지의 전망을 내지 않습니다. 잠금을 풀어도 근거가 된 불량이 없다고 답합니다. |
| `routes._evidence_view`, `home_summary`, `report_cover.inspection_cover` | 검증된 모델이나 목표 충족으로 표시할 수 없습니다. | 새 검사 보고서와 현장 수는 표시됩니다. 과거 검사 시점의 기록 및 이미 출력한 문서는 바꾸지 않습니다. |
| `calibration.proposal` | 이 표의 두 수를 사용해 기준 완화를 제안하는 경로가 없습니다. 별도로 확인한 분류 사진을 읽습니다. | 문제가 된 두 사유는 이상 탐지에서 나오며 이 제안은 분류만 지원합니다. |

`5bd7f52250`의 개발 서버 `mvr` 15개 파일은 1,057개 통과, 10개 예상 실패, 2개 실패, 건너뜀 없음입니다. 위 교차 확인 외에 `test_held_score_recount`, `test_journey_notices_2026_12_30`, `test_life_sentences_2026_12_30`, `test_upgrade_changes_2026_12_23`, `test_upgrade_comparison`, `test_release_lock_upgrade`, `test_upgrade_report_words_2026_12_30`, `test_answer_of_the_model_2026_12_25`, `test_field_tally_2026_12_24`, `test_pass_progress`, `test_field_evidence`, `test_evidence_outlook`, `test_release_lock_pass`, `test_review_realdata_fixes_2026_12_18`을 실행했습니다.

- `backend/tests/test_upgrade_comparison.py::test_an_approval_names_the_records_nobody_could_read`에서 잘린 판정 때문에 색인을 만들지 못했습니다. 위의 손상된 기록 처리로 이어진 사례입니다.
- `backend/tests/test_upgrade_report_words_2026_12_30.py::test_the_release_comes_first_without_changing_which_photos_wait`에서 문구 비교 전에 검토 대기열의 `modelStops` 키가 없어 중단됐습니다. 공유 브랜치의 대기열 변경과 겹치는 사례여서 담당자에게 알렸습니다.

`a5630980d0`에서 개발 서버 `mvr`의 `mv_free_apps`를 끄고 위 두 실패를 다시 확인했습니다. 같은 두 사례가 실패했고 8개가 통과했습니다. 현장 근거와 새 검사 보고서의 문구를 확인하는 다섯 사례는 모두 통과했습니다.

#### 판정 100만 건의 첫 집계

`2eb76271c8`의 개발 서버에서 `mvr`로 한 번 측정했습니다. 시험 대기열을 거치지 않은 단일 측정이며 이 작업의 다른 서버 실행은 없었습니다. 시작할 때 데이터 볼륨의 여유 공간은 321.881 GiB였습니다. 임시 프로젝트 한 곳에 판정마다 별도의 부품을 두고 보정에 실패한 점수와 사람이 확인한 불량을 100만 건 넣었습니다. 저장된 옛 요약은 검출 100만 개였습니다. 부품별 집계는 새로 구성했습니다. 기록 생성 시간과 애플리케이션의 나머지 초기화 시간은 포함하지 않았습니다.

| 개발 서버에서 측정한 구간 | 시작 당시 부하 평균(1·5·15분) | 판정 저장소를 열고 집계와 변경 기록을 읽은 시간 | 제외한 양품·검출한 불량 | 남은 검출 수 |
| --- | --- | --- | --- | --- |
| 업데이트 후 첫 열기 | 20.27 · 39.54 · 45.45 | 152.167초 | 0개 · 1,000,000개 | 0개 |
| 다시 열기 | 46.46 · 38.88 · 44.07 | 0.006초 | 0개 · 1,000,000개 | 0개 |

프로세스의 저장소 준비 표시를 비운 뒤 두 번째로 열었습니다. 임시 폴더에 할당된 디스크 블록을 0.2초마다 확인한 최대 크기는 2,549,088,256바이트입니다. 측정 직후 판정 기록과 집계를 포함한 임시 폴더를 지웠고 여유 공간은 323.517 GiB였습니다. 실제 현장의 사진과 모델, 사용자 데이터는 사용하지 않았습니다.

### 대조 도중 판정 기록을 쓰고 있을 때

`2eb76271c8`의 개발 서버 `mvr` 실행에서 616개 통과, 1개 예상 실패, 7개 실패, 건너뜀 없음이었습니다. 잘린 판정의 보고와 승인 사례는 이때부터 통과했습니다. 앞서 적은 `backend/tests/test_upgrade_report_words_2026_12_30.py::test_the_release_comes_first_without_changing_which_photos_wait`의 대기열 키 오류와 아래 여섯 실패가 남았습니다. `4b224aca9f`에서 `mv_free_apps`를 끄고 `test_upgrade_record_busy`를 다시 실행해 같은 여섯 사례가 실패하고 3개가 통과했습니다.

```text
backend/tests/test_upgrade_record_busy.py::test_upgrade_waits_for_record_file[slow_request-preview]
backend/tests/test_upgrade_record_busy.py::test_upgrade_waits_for_record_file[persistent-preview]
backend/tests/test_upgrade_record_busy.py::test_upgrade_waits_for_record_file[persistent-predict]
backend/tests/test_upgrade_record_busy.py::test_upgrade_waits_for_record_file[slow_request-predict]
backend/tests/test_upgrade_record_busy.py::test_upgrade_waits_for_record_file[short-preview]
backend/tests/test_upgrade_record_busy.py::test_upgrade_waits_for_record_file[short-predict]
```

판정 대조가 끝나기 전에 집계 결과를 읽으면서, 미리 보기와 판정 요청이 잠긴 저장소를 다시 확인할 기회를 잃었습니다. `a355bd89e0`에서 판정 대조를 먼저 마친 뒤 보고서를 만들기 직전에 집계 결과를 읽도록 했습니다. 기록 본문을 담을 열조차 없는 저장소에는 빈 표를 만들지 않습니다. 보고 단계에도 잠겨 있으면 종료 코드 5로 다시 시도하라고 안내합니다. 이때 추가한 문장은 “서버가 바빠 판정 기록을 확인하지 못했습니다. 잠시 후 업그레이드를 다시 시도하십시오.”입니다.

- 위 15개 파일은 `test_held_score_recount`, `test_upgrade_comparison`, `test_upgrade_changes_2026_12_23`, `test_journey_notices_2026_12_30`, `test_life_sentences_2026_12_30`, `test_upgrade_report_words_2026_12_30`, `test_release_lock_upgrade`, `test_upgrade_record_busy`, `test_upgrade_first_start_2026_12_23`, `test_start_count_2026_12_29`, `test_complete_counts_2026_12_29`, `test_evaluation_identity_2026_12_29`, `test_crosscheck_drift_round3_2026_12_22`, `test_second_check_recount_2026_12_29`, `test_count_of_both_sides_2026_12_25`입니다.
- 개발 서버 `mvr`에서 `8031536f3c`의 집계·잠금·대조·업그레이드 변경 목록·고객 여정 안내·문구·배포 잠금·서버 시작·서비스 설정·정적 검사 4개를 다시 확인했습니다. 공개 실행에서 제외된 검사까지 포함해 560개 통과, 2개 예상 실패, 건너뜀과 실패 없음입니다. `test_held_score_recount` 6개, `test_upgrade_record_busy` 9개 모두 통과했습니다. 이 실행에서는 공개 실행 제외 검사에 쓰던 파일 패턴이 14개로 풀려 13개와 함께 총 27개가 됐습니다. 한 번에 약 15개로 제한하라는 지시를 초과했습니다. 동시에 4개 프로세스만 실행했고 다른 서버 실행과 겹치지 않았습니다. 조정자에게 알렸습니다.
- `mvg pytest` 52753660367에서 `e01c24f85c`의 학습 시작 관련 133개 파일은 4,285개 통과, 121개 건너뜀, 10개 예상 실패, 2개 실패였습니다. `backend/tests/test_model_files_unreadable_2026_12_27.py::test_neighbour_and_replacement[anomaly]`의 목록 비교와 `backend/tests/test_scale_requests_2026_12_29.py::test_line_pass_rules_match_lookup_revision`의 조회 버전 9가 실패했습니다. 후자의 기준은 합친 `43da7930f0`에 있습니다. 분류 가중치가 없다는 이유로 실패한 사례는 없었습니다.

### 빈 가중치 폴더와 복원 경로의 최종 확인

`8031536f3c`에서 `test_stand_in_training_weights`가 두 준비 경로를 모두 거칩니다. 평가의 마스크 없는 분류 학습과 페이지의 마스크가 있는 다른 프로젝트 학습을 같은 빈 캐시에서 시작했습니다. 두 작업 모두 실제 작업 프로세스가 제품의 파일 확인을 거쳐 대역 엔진의 종료 코드 3까지 도달했습니다. 가중치가 없는 호스트의 기본 폴더는 비워 둡니다. 엔진과 제품의 파일 요구 조건은 바꾸지 않았습니다.

- `mvr`에서 가중치 폴더를 비운 7개 파일은 302개 통과, 1개 실패, 예상 실패와 건너뜀 없음입니다. 공통 준비 확인 1개, `test_evaluation_proves_its_photos_2026_12_25` 190개, `test_no_page_compares_photos_2026_12_25` 26개, `test_rollback_set_aside_2026_12_22` 23개, `test_acceptance_service_unit` 4개, `test_scale_requests_2026_12_29` 11개가 모두 통과했습니다. `test_model_files_unreadable_2026_12_27`은 47개 통과, 1개 실패입니다.
- 실패한 `backend/tests/test_model_files_unreadable_2026_12_27.py::test_neighbour_and_replacement[detection]`은 파일을 지운 뒤 254행의 `pages() == before`에서 이웃 프로젝트의 홈 목록 값(인덱스 2)이 달랐습니다. 같은 검증이 앞서 호스팅 52753660367에서는 `[anomaly]`에서 실패했습니다. 조정자가 다른 브랜치에서도 여러 종류로 재현돼 담당자가 따로 확인 중이라고 알려 왔습니다. 이 사례와 대기열의 `modelStops`는 이 작업에서 바꾸지 않았습니다.
- `test_restore_into_an_empty_mounted_folder`는 원문 그대로 실행했습니다. 일반 폴더가 이미 있으면 “이미 있습니다”로 거절합니다. 마운트한 것으로 설정한 폴더에 파일을 두면 “이미 자료가 있습니다”와 종료 코드 1을 받고 기존 내용이 보존됩니다. 파일을 치우고 같은 폴더에 복원하면 0으로 끝나고 새 경로가 기록됩니다. 계정 저장소가 생기고 복원 중 표시가 사라지며, 복원 기록에 검증 완료와 스냅숏 시각이 모두 남았습니다. 이 시험은 마운트 판별만 대역으로 두었습니다.
- `46225b3817`의 개발 서버 `mvr`에서 `integrations/tests/test_server_reasons.py`와 `test_replay.py` 11개가 통과했습니다. 실패, 건너뜀, 예상 실패는 없습니다.

### 마지막 재확인과 정리

- `4b224aca9f`의 호스팅 단일 프로세스 재실행(`mvg pytest` 52765885302)은 `test_model_files_unreadable_2026_12_27`과 `test_scale_requests_2026_12_29` 두 파일 59개 모두 통과했습니다. 조정자가 이웃 프로젝트 비교의 담당자를 확인해 개발 서버에서 이 사례만 따로 다시 실행하지 않았습니다.
- `46225b3817`의 개발 서버 `mvr`에서 웹 타입 검사, 린트, 형식 검사와 빌드가 통과했습니다. 단위 시험은 406개 파일에서 3,801개 통과, 9개 예상 실패, 실패와 건너뜀 없음입니다. 빌드에 큰 묶음 안내가 남았습니다.
- 마지막 제품 변경은 `a355bd89e0`, 두 번째 사용처까지 확인하는 마지막 시험 변경은 `8031536f3c`입니다. 이후에는 보고서만 수정했습니다. `8031536f3c`에서 개발 서버의 두 실행은 합계 862개 통과, 1개 실패, 2개 예상 실패, 건너뜀 없음입니다. 두 실행에서 서비스 설정 시험 4개가 중복됩니다. 이번 작업에서 전체 백엔드 시험은 실행하지 않았습니다. 집계와 업그레이드, 사유 코드에 직간접으로 의존하는 공개 시험 153개 파일의 별도 호스팅 목록은 조정자에게 전달했습니다. 이 목록 전체를 한 번 더 실행한 결과는 없습니다. 대기열 키 오류는 조정자가 합친 버전에서 확인합니다.
- 계정·설치와 복원 검사는 실제 서비스 등록이나 디스크 분리 없이 실행했습니다. 개발 서버에서 GPU 설치와 실장비 시험은 하지 않았습니다. 응답 모델이 바뀌지 않아 이번 후속 수정에서는 타입을 다시 생성하지 않았습니다. 업그레이드 알림은 터미널과 저장된 보고서에만 추가했고 새로 바꾼 화면은 없습니다.
- 직접 실행한 시험과 그 하위 학습·웹 서버, 브라우저, 측정 프로세스, 호스팅 실행을 기다리는 명령은 모두 종료했습니다. 개발 서버에서 작업 및 임시 폴더를 사용하는 프로세스를 확인했을 때 목록 확인용 셸만 남았고, 화면 확인에 썼던 세 포트에는 수신 중인 프로그램이 없었습니다. `mvr --drop`으로 서버 작업 폴더와 임시 폴더를 지웠습니다.

## 두 번째 판독 후 수정 (2026-12-31)

조정 브랜치 `b766914bb6`에 판독 브랜치 `6ac7279c12`를 병합한 `f51ce9ef74`에서 시작했습니다. 복원과 되돌리기는 `3cd36cd9e3`, 중지한 서비스에서의 복원 시험은 `02d6cd3073`, 재집계와 장치 안내는 `db6676a6ce`입니다.

| 항목 | 변경한 곳과 결과 |
| --- | --- |
| OM11 | `deploy/prepared.py`의 `require_stopped`가 복원 대상에 등록된 서비스의 `ActiveState`를 확인합니다. 중지 또는 실패가 확인되지 않으면 쓰기 전에 78로 끝내고 `deploy/teamctl stop`을 안내합니다. 폴더가 사라졌거나 비어 있을 때의 시작 안내에도 이 명령을 넣었습니다. `deploy/restore`는 성공 후 백업 시점으로 돌아간 라인 키, 계정 중지, 역할과 비밀번호를 재검토하도록 안내하고 서비스를 시작하지 않습니다. |
| OM12 | `backend/upgrade_comparison.py`의 `recount_notices`에서만 제외 사유와 놓친 불량의 집계 여부를 씁니다. 터미널과 보고서 파일, 서버의 `UpgradeReport.notices`가 같은 문장을 반환하는지 확인했습니다. |
| OM13 | `carried.ensure`에서 `field_evidence.together`로 진행 상황을 알리는 함수를 넘깁니다. 한 기준을 다시 집계할 때 기록 1,024건마다, 큰 집계의 부품을 합칠 때 1,024개마다, 각 기준을 마칠 때 수가 바뀝니다. 시작 중에도 새 집계와 제외 수는 같은 저장점 안에서 확정합니다. 운영 모델이 없어 대조 요청을 거치지 않으면 집계를 시작할 때 프로젝트별로 한 줄을 출력합니다. 중단된 집계를 이어서 실행하지는 않습니다. |
| OM14 · R759 | `upgrade_comparison.compare`가 `inspection_device.read`의 서비스 장치와 이전·새 버전의 대조 장치를 비교합니다. 장치 확인에 답이 없을 때 CPU를 사용하는 동작은 그대로입니다. 장치가 다르면 두 이름을 적고, 같으면 이 안내를 싣지 않습니다. |
| OM15 | 판정 저장소가 없으면 기존 `ledger_mark.nothing_judged`로 저장소를 만든 기록, 검사 사진의 결과와 판정, 라인 키의 사용 기록을 봅니다. 검사한 적이 없으면 안내를 생략하고 저장소가 사라진 흔적이나 손실 기록이 있으면 제외 수를 알 수 없다고 안내합니다. |
| OM16 | `upgrade_comparison.finish`가 보고서를 저장한 뒤 기존 `field_repairs`에 집계 기준별 보고 완료 표시를 남깁니다. 다음 업데이트에서 같은 제외 수를 다시 알리지 않습니다. 보고서 저장이 실패하면 다음 시도에서 알립니다. 기존 집계 결과는 보존하며 표, 저장소, 설정 키를 추가하지 않았습니다. |
| OM17 | `deploy/prepared.py`의 `_unfinished`가 복원과 업그레이드 되돌리기를 구별합니다. `backup`, `install`, `install-service`, `run`이 같은 함수에서 안내를 받습니다. 되돌리기 도중이면 `deploy/upgrade --return`과 설치 폴더에 보관한 도구로 실행할 명령을 알립니다. 일치하는 봉인을 확인한 되돌리기만 이어서 실행할 수 있습니다. |

### 복사 중인 폴더와 보고서 제목

- OM11의 수동 복사 중 시작은 여전히 가능합니다. `.team-backend/.installed-data`와 `.team-data-root.json`에는 경로만 있습니다. `team_contents.ROOT`는 허용 목록입니다. `team_server init` 직후에는 정상 설치에도 `accounts`만 있고 `projects`가 없을 수 있습니다. 판독자의 `test_a_retry_in_the_middle_of_a_copy_starts_on_half_of_it`도 이 상태를 관찰하며 그대로 통과합니다. 누락된 폴더 이름을 말하려면 설치별 생성 목록을 별도로 보존하고 첫 시작, 이전 설치의 갱신, 복원과 이동에서 그 목록을 관리해야 합니다. 한 함수와 호출부라는 범위를 넘으므로 추가하지 않았습니다. 복사하기 전에 서비스를 중지해야 합니다.
- OM14에서 터미널 제목은 “업그레이드 전후 판정 대조 · {버전} · 장치 확인 필요”입니다. 본문에는 “확인 필요 · 서비스의 판정 장치 {서비스 장치}에서 대조하지 못해 {대조 장치}에서 대조했습니다.”가 나옵니다. 서버의 결과 구분은 `passed`, `blocked`, `overridden`뿐이며 확인 사항이 있는 통과를 따로 나타낼 값은 없습니다. 결과는 차단 사유가 없으면 `passed`입니다. 현재 관리자 화면의 `UpgradeComparisonCard`는 “새로 합격한 사진 없음”을 표시하고 `notices`를 보여 주지 않습니다. 화면은 변경하지 않았습니다.
- OM12의 문장은 “{프로젝트} · 점수 보정이 적용되지 않아 보류한 판정을 다시 집계해 확인한 양품 {수}개와 검출한 불량 {수}개를 현장 근거에서 제외했습니다. 놓친 불량은 계속 집계합니다.”입니다. OM13의 진행 안내는 “{프로젝트} · 판정 기록을 다시 집계하고 있습니다.”입니다.

### 개발 서버 시험

- `mvr`에서 예상 실패 처리를 끈 채 OM11·OM17 관련 15개가 모두 통과한 뒤 두 항목의 표시를 지웠습니다. `test_upgrade_changes_2026_12_23` 101개가 통과했습니다. 나머지 수정 후 두 번째 판독 파일과 `test_held_score_recount`를 예상 실패 처리 없이 실행해 36개 통과, OM10 두 개 제외를 확인하고 OM12·OM13·OM15·OM16의 표시와 OM14에서 서비스 장치가 `cuda:0`인 경우의 표시를 지웠습니다. 판독자의 조건과 단언은 바꾸지 않았습니다. OM10의 두 사례와 예상 실패 표시, 목록 및 저장 공간 화면의 코드는 다른 담당자에게 맡겼습니다.
- `db6676a6ce`의 15개 파일은 475개 통과, 3개 실패, 2개 예상 실패, 건너뜀 없음이었습니다. `backend/tests/test_upgrade_first_start_2026_12_23.py`는 15개 통과, 1개 실패였습니다. 실패한 `backend/tests/test_upgrade_first_start_2026_12_23.py::test_no_file_leaves_an_output_folder_before_the_new_release_starts`는 조정자가 다른 담당자에게 맡긴 건입니다. 해당 파일을 재실행하거나 고치지 않았습니다.
- 나머지 두 실패는 `backend/tests/test_team_data_start.py::test_maintenance_never_replaces_a_registered_disk[missing-restore save.tar.gz]`와 `backend/tests/test_team_data_start.py::test_maintenance_never_replaces_a_registered_disk[empty-restore save.tar.gz]`입니다. `-p no:mv_free_apps`로 복원 관련 네 사례를 다시 확인해 같은 두 개가 실패했고 두 개는 통과했습니다. 서비스 상태에 답이 없을 때 중지 안내에 등록된 경로와 디스크, 새 복원 옵션 설명이 빠졌습니다. `ce4da5978b`에서 한 문장에 모두 넣고 같은 단언으로 통과했습니다.
- `ce4da5978b`의 15개 파일은 **521개 통과, 2개 예상 실패, 실패와 건너뜀 없음**입니다. `test_crosscheck_openmarks_2026_12_30` 105개, `test_crosscheck_openmarks_second_2026_12_31` 28개가 통과했고 두 번째 파일의 OM10만 두 건 예상 실패했습니다. 그 외에는 `test_held_score_recount`, `test_team_data_start`(68개), `test_acceptance_service_unit`, `test_acceptance_service_sandbox`, `test_upgrade_comparison`, `test_upgrade_record_busy`, `test_start_count_2026_12_29`, `test_every_test_has_a_lane_2026_12_30`, `test_repository_checks`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`, `test_site_time_guard`를 실행했습니다. 이전 실행과 중복되므로 합산하지 않았습니다.
- 같은 `ce4da5978b`에서 공개 실행에서 빠지는 검사들은 별도 실행으로 41개 통과, 2개 예상 실패, 실패와 건너뜀 없음이었습니다.

### 추가 확인 R778과 공백이 든 설치 경로

`backend/tests/test_backup_holds_what_it_lists_2026_12_25.py::test_a_file_that_never_rests_fails_the_backup_by_name[changes each time]`과 `backend/tests/test_backup_holds_what_it_lists_2026_12_25.py::test_a_file_that_never_rests_fails_the_backup_by_name[is gone]`은 프로젝트만 만든 까닭에 백업하는 도중 파일이 바뀌기 전에 준비 확인에서 78로 끝났습니다. 조정자가 알려 준 호스팅 결과입니다. `b4f7491980`에서 두 경우의 준비에만 `prepared_installation.prepare`를 넣었습니다. 설치와 같은 `AccountStore.bootstrap`으로 첫 계정을 만듭니다. 파일을 복사하면서 계속 바꾸거나 없애면 종료 코드 1과 파일 이름, 실패 이력, 남은 파일까지 원래 단언이 모두 확인합니다. 반대 경우는 `backend/tests/test_team_data_start.py::test_no_command_writes_to_a_missing_or_empty_disk[backup-empty]`가 계정 없는 폴더에서 한국어 안내와 경로, 78, 남은 압축 파일이 없음을 두 번 확인합니다.

- `b4f7491980`의 `mvr` 15개 파일은 752개 통과, 1개 실패, 예상 실패와 건너뜀 없음입니다. `test_backup_holds_what_it_lists_2026_12_25`는 48개, `test_team_data_start`는 68개 모두 통과했습니다. 그 밖에 `test_rollback_set_aside_2026_12_22`, `test_server_care_2026_12_22`, `test_team_restore_receipts`, `test_team_relocation`, `test_container_backup`, `test_upgrade_settings_2026_12_22`, `test_field_tally_2026_12_24`, `test_field_evidence`, `test_release_lock_upgrade`, `test_journey_notices_2026_12_30`, `test_life_sentences_2026_12_30`, `test_crosscheck_upgrade_merge_2026_12_28`, `test_held_score_recount`를 실행했습니다.
- 제 변경 때문에 `backend/tests/test_rollback_set_aside_2026_12_22.py::test_a_return_that_is_cut_goes_on_with_the_same_command[while the data moves]`가 실패했습니다. 설치 경로에 공백이 있을 때 실행 파일 전체를 따옴표로 감싸면서 `upgrade`와 `--return` 사이에 닫는 따옴표가 들어갔습니다. `6d46295edf`는 경로에서 설치 폴더만 인용하므로 명령 이름과 인자가 원래 안내대로 이어집니다.
- `b4f7491980`에서 이 한 건을 `-p no:mv_free_apps`로 다시 실행해 같은 실패를 확인했습니다.

### 추가 확인 R778의 계정 준비

`e4c99039a1`에서 두 파일의 준비만 고쳤습니다. `test_data_names_2026_12_29`의 예약 백업과 잠금 확인에는 세션 표만 있었습니다. 이제 이 경우에만 `prepare`를 호출합니다. `test_compare_readings`의 `earlier`도 같은 함수로 첫 계정을 만든 뒤 백업합니다. 조정자가 호스팅 실행에서 확인한 다음 13건은 준비 확인에서 멈춰 잠금과 예약 백업 기록, 복원 뒤의 대조를 확인하지 못했습니다.

```text
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[backup-link]
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[backup-folder]
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[backup-pipe]
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[resume-after-backup-link]
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[resume-after-backup-folder]
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[resume-after-backup-pipe]
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[upgrade-link]
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[upgrade-folder]
backend/tests/test_data_names_2026_12_29.py::test_a_script_does_not_open_a_foreign_lock[upgrade-pipe]
backend/tests/test_data_names_2026_12_29.py::test_no_tool_leaves_the_data_folder_or_waits_for_ever[scheduled backup-last-scheduled-failure-link]
backend/tests/test_compare_readings.py::test_a_backup_of_an_earlier_release_is_compared_once_its_records_are_checked
backend/tests/test_compare_readings.py::test_a_check_that_does_not_end_is_said_and_no_photo_is_called_unavailable
backend/tests/test_compare_readings.py::test_a_project_that_cannot_be_opened_ends_the_comparison
```

별도의 임시 pytest 관찰기로 개발 서버의 각 잠금 사례에서 검사한 내용입니다. `inotify`의 `IN_OPEN`이 별도 파일을 여는 동작을 잡는지 먼저 확인했습니다. 그 뒤 바로 가기가 가리키는 파일, 폴더를 가리킬 때는 그 폴더와 파일, 파이프일 때는 파이프 자체를 감시했습니다. 공통 함수 `refuse_foreign`을 따로 호출하고 각 스크립트가 끝날 때까지 확인했습니다. 공통 함수가 거절할 때마다 바로 가기 또는 일반 파일이 아닌 항목이라고 밝히고 문제가 된 경로를 알려 주었습니다.

| 명령 | 대상 | 공통 함수 종료 코드 | 명령 종료 코드 | 대상 열기 |
| --- | --- | --- | --- | --- |
| `backup` | 파일 바로 가기, 폴더 바로 가기, 파이프 | 각각 1 | 각각 1 | 0건 |
| `upgrade` | 같은 세 경우 | 각각 1 | 각각 1 | 0건 |
| `resume-after-backup` | 같은 세 경우 | 각각 1 | 각각 0 | 0건 |

세 번째 명령은 다른 두 명령과 달리 잠금 거절 안내를 숨기고 중단된 예약 백업이 멈춘 서비스를 다시 시작합니다. 이 세 사례가 원래 요구한 결과가 종료 코드 0과 서비스 활성 상태입니다. 아홉 명령 모두가 1로 끝났다고 할 수는 없습니다. 계정 확인 중에도 대상을 연 경우는 없었습니다. 관찰기는 임시 폴더와 함께 지웠습니다.

- `e4c99039a1`의 `mvr` 15개 파일은 **547개 통과, OM10 두 개 예상 실패, 실패와 건너뜀 없음**입니다. `test_data_names_2026_12_29` 183개, `test_compare_readings` 7개, `test_rollback_set_aside_2026_12_22` 23개가 모두 통과했습니다. 공백이 든 경로에서 출력된 명령으로 실제 되돌리기를 마쳤습니다. 그 밖에 `test_crosscheck_openmarks_second_2026_12_31`, `test_backup_holds_what_it_lists_2026_12_25`, `test_team_data_start`, `test_upgrade_settings_2026_12_22`, `test_acceptance_rollback_2026_12_22`, `test_held_score_recount`, `test_acceptance_service_unit`, `test_acceptance_service_sandbox`, `test_opened_server`, `test_release_gate`, `test_site_time_guard`, `test_service_text_encoding`을 확인했습니다.
- 같은 `e4c99039a1`에서 첫 판독 파일과 공개 실행에서 빠지는 검사는 `mvr` 146개 통과, 2개 예상 실패, 실패와 건너뜀 없음입니다. 이 두 실행은 파일이 겹치지 않습니다. **최종 시험 커밋 `e4c99039a1`에서 합계 693개 통과, 4개 예상 실패, 실패 0개, 건너뜀 0개**입니다. 앞선 커밋에서만 실행한 파일은 이 합계에 넣지 않았습니다.
- 개발 서버에서 한 번에 한 실행, 최대 네 프로세스로 진행했습니다. 전체 백엔드와 관련 파일 89개 전부, 웹·브라우저, 실장비와 GPU, 실제 서비스 등록과 디스크 분리, 백만 건 재측정은 하지 않았습니다. 서비스 유닛과 인수 시험 스크립트가 바뀌지 않아 호스팅 설치 시험을 새로 실행하지 않았습니다. 응답 모델 변경이 없어 타입을 다시 생성하지 않았습니다. 조정자가 별도 담당자에게 맡긴 화면 대기와 함수 이름, 대기열 문구 검사는 수정하지 않았습니다.
- 모든 시험 명령과 하위 프로세스가 끝난 뒤 작업 폴더와 임시 폴더를 쓰는 프로세스를 확인했습니다. 확인용 셸만 남았고 그 셸도 종료했습니다. `mvr --drop`으로 서버 작업 폴더와 임시 폴더를 지웠습니다.

## 세 번째 판독 뒤 수정 · 2026-12-31

`bb150661a4`에서 시작했습니다. 시작과 복원 안내는 `a3b2a2ae7e`, 재집계는 `eeb9e8e84a`, 전환 승인과 화면 안내 및 판독 사례는 `263d3ab54d`에 담았습니다.

| 항목 | 바꾼 내용 |
| --- | --- |
| OM18 | `deploy/prepared.py`의 `require_stopped`에서 상태 조회에 실패하면 서비스 계정의 로그인 세션이 없을 수 있다고 알리고 그 계정으로 직접 로그인하도록 안내합니다. 조회가 안 된 터미널에서 중지 명령을 반복하라고 하지 않습니다. 쓰기 전 종료 코드는 78입니다. |
| OM19 | `deploy/restore`와 `docs/deploy.md`에 외부 접속과 라인 입력을 끊고 기존 `deploy/run --host 127.0.0.1`로 서버 안에서만 접속하는 순서를 적었습니다. 프록시가 전달하지 않는 포트와 인증서 이름을 씁니다. 관리 화면에서 키와 역할을 회수하고 계정과 비밀번호를 정리한 뒤 임시 서버를 종료하고 이름 설정을 되돌려 상시 서비스를 시작합니다. 복원 명령은 서비스를 시작하지 않습니다. |
| OM20 | `field_evidence`는 기준별로 같은 조회 조건에서 기록 총수와 진행 수를 구합니다. `field_tally`가 세는 부품 묶음과 구별해 `carried`가 503 응답 및 `start-check`의 선택 항목 `recount`에 단계와 단위를 보냅니다. 머리글과 대조 도구도 이 문장을 씁니다. 두 타입 생성기를 실행했습니다. |
| OM21 | `deploy/install-service`가 없는 검사 폴더를 하나씩 알려 줍니다. `inspection`, `operations_status`, 관리 요약과 운영 화면에서도 쓰기 제한이 적용된 서비스를 시작한 뒤 만든 폴더나 연결한 폴더는 다시 시작해야 쓸 수 있다고 안내합니다. |
| OM22 | `upgrade_comparison`은 차단 항목, 프로젝트별로 읽지 못한 기록의 번호(번호가 없으면 수), 프로젝트와 모델별 대조 사진 수를 승인 한 건과 비교합니다. 악화되면 보고서에 차이를 적고 종료 코드 4로 다시 승인을 기다립니다. 사진 대조를 시작할 수 있는지 미리 확인하는 단계는 읽을 수 있는 사진을 그대로 넘깁니다. 최종 대조는 읽지 못한 기록만 있어도 멈추고, 그 수와 판정 변경 여부를 알 수 없다는 점을 밝힙니다. 이전 보고서도 승인할 수 있으며 터미널과 관리자 카드 모두 최신 보고서가 있다고 알립니다. |

기존 승인 파일의 `covers`에서 여섯 요소인 차단 항목과 구별되는 두 요소의 항목 하나에 대조한 장수를 보관합니다. 원본 보고서의 보관 기한이 끝나도 비교할 수 있습니다. 새 저장소나 테이블, 설정 키는 없습니다. 이 항목이 없는 구버전 승인은 읽지 못한 기록이나 대조하지 못한 사진이 없는 실행에만 적용합니다. 대조 없이 전환하는 데 명시적으로 동의하는 `capture_failed`, `comparison_failed`는 종전대로 처리합니다.

안내서 6절은 첫 파일을 복사하기 전에 서비스와 예약 백업을 중지하고 마지막 파일까지 원본과 대조한 뒤 다시 시작하도록 고쳤습니다. 수동 복사가 끝났는지 서비스가 판별하지는 못합니다. 복사 도중 내린 판정이 덮어써지는 판독 사례는 그대로 두었습니다.

### 판독 사례와 역검증

`backend/tests/test_crosscheck_openmarks_third_2026_12_31.py`의 다음 여섯 사례에서 예상 실패 표시만 뺐습니다. `mvr`에서 원래 제품에 `--runxfail`을 적용한 실행과, 고친 뒤 제품 파일만 `bb150661a4`로 되돌린 실행은 각각 1개 통과, 6개 실패, 35개 선택 제외, 예상 실패와 건너뜀 0개였습니다. 통과한 것은 이미 있는 검사 폴더입니다. 수정한 제품에서 표시를 떼기 전 `--runxfail`로 추가 사례까지 19개 통과, 103개 선택 제외, 실패·예상 실패·건너뜀 0개를 확인했습니다.

| 사례 | 수정 전과 되돌린 뒤 같은 지점에서 실패한 이유 |
| --- | --- |
| `test_a_state_that_cannot_be_read_is_told_as_such` | 상태를 확인하지 못했다는 문장이 없었습니다. |
| `test_what_is_asked_after_a_restore_can_be_done` | 접속을 제한하고 회수할 수 있는 절차를 찾지 못했습니다. |
| `test_the_progress_counts_what_its_sentence_says` | 기록 8건의 총수에 1이 섞였습니다. |
| `test_the_installer_names_an_inspection_folder_that_is_left_out[False]` | 누락된 검사 폴더를 알린 줄이 없었습니다. |
| `test_an_approval_does_not_cover_records_it_did_not_name` | 읽지 못한 기록이 늘었는데 4 대신 0으로 끝났습니다. |
| `test_an_approval_of_eight_compared_photos_does_not_cover_none` | 대조한 사진이 8장에서 0장으로 줄었는데 4 대신 0으로 끝났습니다. |

조정자의 OM22 결정에 따라 별도의 관찰 사례 `test_records_nobody_could_read_block_no_run_by_themselves`는 `test_unread_records_alone_block_until_approved`로 바꿨습니다. 기존 `assert status == 0 and report["result"] == "passed"`를 `assert status == comparison.BLOCKED and report["result"] == "blocked"`로 고쳤습니다. 3건이라는 검사는 그대로 두고, 경고 문장과 승인 뒤 같은 조건으로 다시 실행하면 통과하는지까지 확인했습니다.

### 개발 서버에서 확인한 결과

모두 `mvr`에서 한 번에 한 실행, 한 실행에 최대 네 프로세스로 확인했습니다. 설치 경로 경고와 서비스 제한 확인 문구를 구별한 커밋은 `04995b3b5f`, 저장소에 고정된 도구로 서식을 맞춘 최종 시험 커밋은 `f9c631c23b`입니다. 아래 백엔드 집계에는 같은 사례를 두 번 넣지 않았습니다.

| 최종 시험 커밋의 백엔드 실행 | 통과 | 실패 | 예상 실패 | 건너뜀 |
| --- | ---: | ---: | ---: | ---: |
| 요청 파일과 직접 수정한 파일 및 가드 15개 | 561 | 0 | 1 | 0 |
| 업그레이드와 집계 관련 파일 15개 | 705 | 1 | 0 | 0 |
| 재집계와 시작 확인을 부르는 파일 11개 | 274 | 1 | 2 | 0 |
| 공개 실행에서 빠지는 검사 묶음 | 41 | 0 | 2 | 0 |
| 합계 | 1,581 | 2 | 5 | 0 |

- 첫 묶음은 세 판독 파일(차례로 105개, 30개, 42개 전부 통과), `test_upgrade_comparison`, `test_held_score_recount`, `test_crosscheck_allowed_folders_2026_12_20`, `test_acceptance_service_sandbox`, `test_every_test_has_a_lane_2026_12_30`, `test_repository_checks`, `test_upgrade_report_words_2026_12_30`, `test_team_data_start`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`, `test_site_time_guard`입니다. 예상 실패는 기존 `test_windows_path_parser_contract`입니다.
- 둘째 묶음은 `test_upgrade_changes_2026_12_23`, `test_upgrade_first_start_2026_12_23`, `test_field_evidence`, `test_field_tally_2026_12_24`, `test_release_lock_upgrade`, `test_upgrade_return_2026_12_22`, `test_crosscheck_upgrade_merge_2026_12_28`, `test_crosscheck_followup_2026_12_19`, `test_crosscheck_writes_operation_2026_12_29`, `test_data_names_2026_12_29`, `test_upgrade_held_candidate`, `test_upgrade_record_busy`, `test_start_count_2026_12_29`, `test_compare_readings`, `test_acceptance_service_unit`입니다. `test_upgrade_changes_2026_12_23`은 승인 저장 형식을 바꾸기 위한 검사로 먼저 별도 실행한 때에도 101개가 모두 통과했습니다.
- 셋째 묶음은 `test_complete_counts_2026_12_29`, `test_crosscheck_drift_round2_2026_12_22`, `test_crosscheck_drift_round3_2026_12_22`, `test_crosscheck_join_3c_2026_12_24`, `test_crosscheck_longlocks_2026_12_30`, `test_drift_hold_paths`, `test_held_files_2026_12_27`, `test_legacy_decision_projection`, `test_line_join_2026_12_23`, `test_line_prerequisites_2026_12_22`, `test_scale_requests_2026_12_29`입니다.

실패한 두 사례는 `-p no:mv_free_apps`로 다시 실행해도, 제품 파일을 `bb150661a4`로 돌려놓아도 각각 같은 지점에서 실패했습니다. 두 번의 별도 실행은 각각 실패 2개, 통과·예상 실패·건너뜀 0개였습니다. 두 사례 모두 이번 수정에 포함하지 않았습니다.

- `backend/tests/test_upgrade_first_start_2026_12_23.py::test_no_file_leaves_an_output_folder_before_the_new_release_starts`에서 새 버전 시작 전에 남아 있어야 할 출력 파일이 없었습니다.
- `backend/tests/test_complete_counts_2026_12_29.py::test_delivery_loops_leave_the_opening_ledger_to_its_start`에서 두 번째 프로젝트의 `copy`와 `follow` 호출이 빠졌습니다. 시험의 `OneRound`는 대기 간격마다 한 번만 진행을 허용합니다. 먼저 시작하는 `live_copies.short_round`와 `carried.follow_up`의 후속 처리 스레드가 같은 간격을 씁니다.

중간 실행 `263d3ab54d`의 첫 묶음은 통과 560개, 실패 1개, 예상 실패 1개, 건너뜀 0개였습니다. `backend/tests/test_acceptance_service_sandbox.py::test_the_installer_confirms_a_restriction_that_holds`에서 폴더 누락 안내의 ‘쓰기 제한’이 제한 적용 실패에 대한 경고와 구별되지 않았습니다. 플러그인을 끈 반복도 이 한 건이 실패했습니다. 문구를 고친 뒤 원래 단언 그대로 15개가 모두 통과했습니다.

### 화면과 실행 범위

- 개발 서버의 새 작업 폴더에 웹 의존성이 없어 첫 형식 검사·린트·단위 시험과 팀 브라우저 시험은 시작하지 못했습니다. `npm ci`로 고정 버전을 설치한 뒤 `04995b3b5f`에서 형식 검사가 통과했고 린트가 서식 두 곳을 지적했습니다. 고정 버전으로 서식을 다시 맞추고 `f9c631c23b`에서 `npm run typecheck`와 `npm run lint`가 통과했습니다. 두 커밋에서 각각 `npm test -- --maxWorkers=4`는 414개 파일, 통과 3,915개, 예상 실패 14개, 실패·건너뜀 0개였습니다.
- 같은 두 커밋에서 각각 팀 서버의 `upgrade-notices.spec.ts`, `crosscheck-warnpages.spec.ts`와 화면 확인용 임시 사례를 실행했습니다. Playwright가 통과로 집계한 19개에는 기존 예상 실패 W3~W6 네 개가 들어 있습니다. 실제 통과 15개, 예상 실패 4개, 실패·건너뜀 0개입니다. `f9c631c23b`에서 HTTP 서버의 `upgrade-check.spec.ts`도 통과 1개, 실패·예상 실패·건너뜀 0개였습니다.
- 팀 시험 서버에 로그인하고 대조 보고서, 사본 대기 상태, 긴 확인 중의 503 응답을 시험 자료로 지정했습니다. 1366×768과 1920×1080의 화면을 원래 크기로 보았습니다. 관리의 업그레이드 준비에서 이전 보고서를 열자 더 최근의 보고서가 있다는 안내와 읽지 못한 세 건의 번호가 승인 입력란 위에 나왔습니다. 관리 요약에는 출력 폴더를 연결한 뒤 언제 다시 시작할지와 기다리는 사본 7장이 표시됐습니다. 사진과 이름표 화면에서는 집계 기준 1/2와 부품 묶음 7개 중 2개라는 진행 안내가 막대와 함께 나왔습니다. 글자와 단추가 겹치거나 잘리지 않았습니다. 503 응답 동안 머리글 아래의 기존 ‘불러오지 못했습니다’ 안내도 함께 남습니다. 확인이 끝나면 자동으로 다시 읽는 동작은 HTTP 시험으로 확인했습니다. 화면과 임시 시험 파일은 저장소에 넣지 않았습니다.
- 전체 백엔드, 모든 브라우저 시나리오, 호스팅 시험, GPU 학습, 실제 설치 환경의 디스크 분리와 서비스 등록, 복원 후 실제 인증서를 이용한 접속과 권한 회수는 실행하지 않았습니다. 등록 시험은 임시 환경을 사용하며 서비스 격리 검사는 기존 시험의 일회성 실행을 사용했습니다. 저장소의 다른 시험 중 위 목록 밖의 파일은 실행하지 않았습니다.
- 시험과 하위 프로그램이 끝난 뒤 개발 서버의 작업 폴더와 임시 폴더에서 실행 중인 프로세스와 사용한 네 포트를 확인했습니다. 조회 셸만 남았고 그 셸도 종료했습니다. `mvr --drop`으로 작업 폴더와 임시 폴더를 지웠습니다.

## Repairs after the fourth reading

합친 기준은 `69eb2d0785`입니다. 개발 서버에서 네 번째 판독 파일을 `--runxfail`로 실행하니 아래 14개가 실패했습니다. 수정한 뒤 같은 방식으로 43개 모두 통과한 것을 확인하고 `61f7a5b692`에서 `@om` 여덟 줄만 지웠습니다. 판독자의 자료와 단언은 그대로입니다.

### 바뀐 점과 근거

아래 사례는 모두 `backend/tests/test_crosscheck_openmarks_fourth_2026_12_31.py`에 있습니다.

| 항목 | 커밋과 바뀐 곳 | 수정 전에 실패하고 수정 후 통과한 사례 |
| --- | --- | --- |
| OM24 | `3006f8e388`의 `upgrade_comparison._differences`, `_legacy_notice`와 `docs/deploy.md`. 장수 없는 승인은 빠진 것이 없을 때만 받아들입니다. 거절할 때 새 보고서 번호를 넣어 서버 터미널 명령을 적습니다. | `test_a_person_who_approves_on_the_page_of_the_running_release_can_go_on` |
| OM25 | `3006f8e388`의 `_read_approval`, `_limits`, `approval_for`, `approval`, `finish`. 파일마다 형식을 검사합니다. 읽지 못한 승인은 건너뛰고 계속 대조하며, 통과하거나 전환을 막거나 다른 승인을 적용해도 파일 이름을 알립니다. | `test_a_damaged_approval_does_not_stop_a_clean_run[empty]`, `test_a_damaged_approval_does_not_stop_a_clean_run[cut off]`, `test_a_damaged_approval_does_not_stop_a_clean_run[a list]`, `test_a_damaged_approval_does_not_stop_a_clean_run[no fields]`, `test_a_damaged_approval_does_not_stop_a_clean_run[a count of another form]` |
| OM26 | `3006f8e388`의 `approve`, `_limits`, `_differences`와 `2ac32c9511`의 `upgradeComparison.approveBody`. 프로젝트와 모델마다 대조한 장수의 하한과 대조하지 못한 장수의 상한을 같은 승인에서 확인합니다. 10장 중 8장을 승인하면 100장 중 98장은 계속하고 100장 중 8장, 12장 중 9장, 9장 중 7장은 다시 막습니다. | `test_an_approval_does_not_cover_more_photos_without_a_comparison` |
| OM27 | `3006f8e388`의 `_each`, `select`, `_differences`. 번호 없는 기록은 출처별 순번으로 세어 같은 원장을 두 번 읽어도 한 번만 셉니다. 보고서에는 건마다 ‘번호 없음’을 적고 승인과 비교할 때도 건수를 보존합니다. | `test_records_without_a_number_are_counted` |
| OM28 | `3006f8e388`의 `compare`, `_model_name`, `approve`, `_differences`. 판정에 쓰는 프로젝트와 모델의 표시 이름을 남겨 다음에 프로젝트가 사라져도 어느 모델에서 몇 장이 줄었는지 알립니다. 별도 차단 항목이 없어도 줄어든 장수로 막는 결정 1을 유지했습니다. | `test_a_refusal_names_the_project_as_people_do` |
| OM29 | `bf0ef0c78e`의 `carried.ensure`, `field_evidence.together`, `_RecountProgress.begin`, `recount_withdrawals`, `finish`. 중간 진행 수치가 없는 작은 집계 기준 사이에서도 중지 요청을 확인합니다. | `test_a_stop_between_two_small_rules_ends_the_recount` |
| OM30 | `ce3621d648`의 `inspection_folders.open_directory`, `inspection.write_watch_copies`, `operations_status._storage_notices`와 관리·운영 문구, `c2fbc6e1dd`의 `inputAlerts`와 `copiesWaiting`. 읽기 전용일 때만 조건부로 서비스 재시작을 안내합니다. 권한, 경로에 놓인 파일, 끊긴 공유는 각각 확인할 곳을 적습니다. 중지 사유가 있으면 같은 안내를 반복하지 않습니다. | `test_a_restart_is_not_named_where_it_cannot_help[EACCES]`, `test_a_restart_is_not_named_where_it_cannot_help[ENOTDIR]`, `test_a_restart_is_not_named_where_it_cannot_help[ESTALE]` |
| OM32 | `baaf91fb25`의 `deploy/backup`, `deploy/teamctl`, `deploy/resume-after-backup`과 배포 안내 6절. 서비스 상태를 확인하기 전부터 재시작이 끝날 때까지 설치본의 `deploy` 디렉터리에 잠금을 겁니다. 수동 중지가 성공하면 강제 종료된 백업이 남긴 재시작 표시를 지웁니다. 복구 도구는 잠금을 얻은 뒤 표시를 다시 읽습니다. | `test_the_guide_waits_for_a_backup_that_runs_already` |

- 승인 파일의 기존 `covers` 안에 있는 `judged` 항목에서 앞 두 요소를 유지하고, 세 번째에 같은 순서로 미대조 장수와 두 이름을 넣었습니다. 새 저장소·표·설정 키를 만들지 않았습니다. 대조한 장수만 남긴 중간 버전은 그 하한을 지키고 미대조 장수는 0장까지만 허용합니다. 장수 자체가 없는 이전 승인은 읽지 못한 기록도 허용하지 않습니다. 예전 보고서에 이름이 없고 현재 자료에서도 찾지 못하면 ‘이전 프로젝트’, ‘운영 모델’로 표시합니다.
- `test_upgrade_comparison`은 승인 뒤 원본 보고서 또는 프로젝트가 사라진 경우, 번호 없는 기록의 증감, 잘못된 장수 여섯 형식과 온전한 별도 승인도 대조합니다. `test_storage_waits_2026_12_24`는 폴더 등록 도구가 감싼 오류 네 가지에서 중지 사유가 통보에 남는지 확인합니다.
- `test_install_guards`의 `test_manual_stop_waits_for_the_scheduled_backup_to_restart_the_service`는 백업이 서비스를 중지한 동안 수동 중지 두 번이 거절되고 백업이 서비스를 다시 시작한 뒤 수동 중지가 성공하는지 봅니다. `test_manual_stop_cancels_the_pending_restart_of_a_killed_backup`은 백업을 강제로 끝내고 직접 중지한 뒤 복구 도구가 서비스를 다시 켜지 않는지 봅니다. 서비스 관리자는 대역을 썼습니다.

### 화면과 터미널의 문장

대괄호로 줄이지 않고 실제 형식을 적었습니다. 중괄호 안은 실행할 때 파일 이름, 전환할 버전의 앞 12자리와 새 보고서 번호로 바뀝니다.

1. 승인 파일을 읽지 못했을 때

   `승인 파일 ‘{path.name}’을 읽을 수 없어 이 승인을 적용하지 않았습니다. 파일과 백업을 확인하십시오.`

2. 이전 버전의 관리 화면에서 승인했지만 대조한 장수가 없을 때

   `이전 버전의 관리 화면에서 승인한 기록에는 대조한 사진 수가 없어 이번 전환에 적용할 수 없습니다. 설치 폴더에서 MV_DATA를 데이터 폴더로 지정하고 새 보고서를 확인한 뒤 서버 터미널에서 다음 명령으로 승인하십시오. MV_DATA="$MV_DATA" bash <(git -C "$PWD" show {following[:12]}:deploy/upgrade) --approve-comparison "$PWD" {identifier}`

3. 백업이 서비스를 중지해 둔 동안 수동으로 중지했을 때

   `백업이 진행 중입니다. 백업이 끝나면 서비스가 다시 시작됩니다. systemctl --user status modu-team-backup.service로 백업이 끝났는지 확인한 뒤 deploy/teamctl stop을 다시 실행하십시오.`

배포 안내 6절의 순서는 다음과 같습니다.

> 데이터 폴더를 복사하거나 다시 놓을 때는 먼저 `systemctl --user stop modu-team-backup.timer`로 예약을 멈추십시오. 이미 시작한 백업은 끝날 때 서비스를 다시 시작합니다. `systemctl --user status modu-team-backup.service`에서 백업이 끝나 비활성 상태인지 확인한 뒤 `deploy/teamctl stop`으로 서비스를 중지하십시오. 중지 명령이 성공한 뒤에만 첫 파일을 복사하십시오. 마지막 파일까지 원본과 대조한 다음 `deploy/teamctl start`로 서비스를 시작하고 `systemctl --user start modu-team-backup.timer`로 예약을 다시 켜십시오.

### 다른 작업과 겹치는 곳

직전 제출 `e119c69f0c`에서 합친 기준 `69eb2d0785`까지의 변경과, 그 뒤 제출 전 공동 브랜치 `a0a14abe4e`까지의 변경을 이번 작업과 대조했습니다. 추가로 병합하지 않았습니다.

- `deploy/backup`은 이번 작업에서만 바뀌었습니다. 서비스 중지와 백업 뒤 재시작을 잠금 안에서 처리합니다.
- `deploy/resume-after-backup`은 이번 작업에서만 바뀌었습니다. 수동으로 중지한 뒤에는 복구 도구가 다시 켜지 않습니다.
- `deploy/teamctl`은 이번 작업에서만 바뀌었습니다. 잠금이 걸려 있으면 수동 중지를 거절합니다.
- `web/src/messages.adminSetup.ts`의 `upgradeComparison`에서 이 작업은 `approveBody`를, 경고 화면 작업은 다시 읽기와 보고서 교체, 승인 전송에 관한 문구를 바꿨습니다. 같은 속성은 바꾸지 않았습니다.
- `test_crosscheck_openmarks_fourth_2026_12_31.py`는 판독자가 추가했습니다. 위 표에 적은 여덟 함수에서 이번 작업은 예상 실패 표시만 뺐습니다. 그 밖에 양쪽이 함께 바꾼 함수나 스크립트는 없습니다.

### 개발 서버에서 실행한 검사

모두 `mvr`로 실행했고 한 번에 최대 네 프로세스를 사용했습니다. 중간 실행은 마지막 실행과 합산하지 않았습니다.

| 커밋과 범위 | 통과 | 실패 | 예상 실패 | 건너뜀 |
| --- | ---: | ---: | ---: | ---: |
| `69eb2d0785` 네 번째 판독 파일, 예상 실패 표시 끔 | 29 | 14 | 0 | 0 |
| `baaf91fb25` 설치 검사, 데이터 폴더 연결과 이름, 업그레이드 변경 목록 | 336 | 0 | 0 | 0 |
| `2ac32c9511` 네 번째 판독 파일, 업그레이드 대조, 사본 대기, 보류 점수 재집계, 예상 실패 표시 끔 | 149 | 0 | 0 | 0 |
| `c2fbc6e1dd` 첫 묶음 | 540 | 0 | 0 | 0 |
| 같은 커밋 둘째 묶음 | 662 | 0 | 1 | 0 |
| 같은 커밋 셋째 묶음 | 1,438 | 4 | 2 | 0 |
| 같은 커밋 공개 실행에서 제외한 파일 14개 | 41 | 0 | 2 | 0 |
| 같은 커밋 웹 단위 시험 417개 파일 | 4,022 | 0 | 12 | 0 |
| 같은 커밋 팀 브라우저 | 26 | 0 | 6 | 0 |

- 첫 묶음은 `test_crosscheck_openmarks_2026_12_30`, `test_crosscheck_openmarks_second_2026_12_31`, `test_crosscheck_openmarks_third_2026_12_31`, `test_crosscheck_openmarks_fourth_2026_12_31`, `test_upgrade_comparison`, `test_held_score_recount`, `test_storage_waits_2026_12_24`, `test_install_guards`, `test_every_test_has_a_lane_2026_12_30`, `test_repository_checks`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`, `test_site_time_guard`, `test_upgrade_report_words_2026_12_30`입니다. 네 판독 파일은 차례로 105개, 30개, 42개, 43개가 모두 통과했습니다.
- 둘째 묶음은 `test_upgrade_changes_2026_12_23`, `test_data_folder_links`, `test_data_names_2026_12_29`, `test_team_data_start`, `test_acceptance_service_unit`, `test_acceptance_service_sandbox`, `test_crosscheck_allowed_folders_2026_12_20`, `test_start_count_2026_12_29`, `test_upgrade_record_busy`, `test_crosscheck_upgrade_merge_2026_12_28`, `test_release_lock_upgrade`, `test_server_setup`, `test_pass_copy_publications_2026_12_22`, `test_field_evidence`, `test_upgrade_held_candidate`입니다. 기존 예상 실패는 `test_crosscheck_allowed_folders_2026_12_20.py::test_windows_path_parser_contract`입니다.
- 셋째 묶음은 `test_crosscheck_drift_round2_2026_12_22`, `test_crosscheck_drift_round3_2026_12_22`, `test_crosscheck_join_3c_2026_12_24`, `test_crosscheck_writes_operation_2026_12_29`, `test_day_input_reads`, `test_held_files_2026_12_27`, `test_legacy_decision_projection`, `test_line_join_2026_12_23`, `test_line_prerequisites_2026_12_22`, `test_scale_requests_2026_12_29`, `test_backup_restore_review_2026_12_22`, `test_copy_folders_follow_2026_12_23`, `test_copy_folder_mark_2026_12_24`, `test_copy_moves_2026_12_24`, `test_acceptance_guards_2026_12_30`입니다. 기존 예상 실패는 R11과 T12입니다.
- 웹은 고정된 의존성을 설치하고 `npm run typecheck`, `npm run lint`, `npm test -- --maxWorkers=4`를 실행했습니다. 린트는 통과했습니다. OM23인 `web/src/screens/admin/UpgradeComparisonCard.tsx(543,47)`의 TS2739 한 건으로 형식 검사가 실패했습니다. 단위 시험도 개별 사례 실패 없이 같은 소스 오류 한 건으로 종료 코드 1을 냈습니다. 이 파일은 경고 화면 담당자가 고치므로 건드리지 않았습니다.
- 팀 서버에 로그인해 `upgrade-notices.spec.ts`, `crosscheck-warnpages.spec.ts`, `held-watch.spec.ts`와 화면 확인용 임시 사례를 실행했습니다. Playwright가 통과로 표시한 32개 중 기존 W7~W12 여섯 개가 예상 실패입니다. 대조 결과와 사본 대기 상태를 시험 자료로 지정하고 1366×768, 1920×1080에서 관리 요약, 운영 현황, 업그레이드 준비의 안내와 승인 양식을 원래 크기로 확인했습니다. 운영 현황에는 공유 연결 확인과 대기 사본 7장이 한 번씩 나왔습니다. 관리 요약에는 폴더 경로, 공유 연결과 쓰기 권한을 확인하라는 문장이 나왔습니다. 긴 명령은 줄을 바꾸어 끝까지 보였고, 승인 사유·비밀번호 입력란과 단추가 겹치지 않았습니다. 캡처와 임시 사례는 커밋하지 않았습니다.
- 전체 백엔드, 위에 적지 않은 브라우저 시나리오, 호스팅 시험, 실제 서비스 등록, 실제 디스크 분리와 GPU 학습은 실행하지 않았습니다. 요청·응답 모델은 바꾸지 않아 형식 생성기를 실행하지 않았습니다.

### 이번 작업과 별도로 남은 실패

시험한 마지막 코드 `c2fbc6e1dd`의 백엔드 네 묶음을 합하면 통과 2,681개, 실패 4개, 예상 실패 5개, 건너뜀 0개입니다. 위 중간 실행과 아래 두 번의 반복은 이 합계에 넣지 않았습니다.

- `backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move[a person rejects-watch]`
- `backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move[a label changes-watch]`
- `backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move[a label changes-sorted]`
- `backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move[a person rejects-sorted]`

네 경우 모두 폴더를 열 때 같은 이름으로 다른 파일을 저장했습니다. 650행은 합격 폴더에서 이동을 기다리는 상태(`waiting`)를 기대했으나 실제 상태는 이동한 불합격 또는 재검 폴더에서의 교체(`replaced`)였습니다. 개발 서버에서 이 네 경우만 `-p no:mv_free_apps`로 실행했을 때와 이번에 바꾼 백엔드 제품 파일 여섯 개를 모두 합친 기준 `69eb2d0785`로 돌려 실행했을 때 각각 같은 단언에서 실패했습니다. 두 번 모두 통과 0개, 실패 4개, 예상 실패 0개, 건너뜀 0개입니다. `home-under-load-2026-12-30.md`에도 같은 네 건이 보고되어 있습니다. 사본 이동 동작과 해당 시험은 고치지 않았습니다.

마지막으로 개발 서버의 작업 폴더와 임시 폴더에서 실행 중인 프로세스와 팀 시험 포트 두 개를 확인했습니다. 조회 셸만 남았고 그 셸도 종료했습니다. 두 포트는 비어 있었습니다. `mvr --drop`으로 작업 폴더와 임시 폴더를 지웠습니다.

## 다섯 번째 판독 뒤의 수정

`dfebbeea0d`를 합친 뒤 OM33~OM35를 고쳤습니다. `e658cec917`에서 판독자의 다섯 번째 파일을 `--runxfail`로 실행해 29개가 모두 통과한 뒤 `d5b257ccca`에서 `@om` 세 줄만 지웠습니다. 판독자의 다른 파일과 단언은 그대로입니다.

- **OM33 · `e3900ba708`.** `upgrade_comparison.judged`와 `registered`가 번호를 바이트로 읽습니다. `_each`가 그 값으로 중복을 제거한 뒤 `_record_number`가 보고서와 승인에 쓸 문자열로 바꿉니다. 읽을 수 없는 번호는 `바이트[ff 31]`과 `바이트[fe 31]`처럼 구별합니다. 이 표기로 시작하는 실제 번호, ‘번호 없음’과 같은 번호, 대체 문자가 든 번호도 원래 바이트를 적습니다. 건수가 같아도 번호가 바뀌면 다시 막습니다.
- **OM34 · `c41ea30bdd`.** `_model_name`에서 목록을 읽거나 표시 이름을 짓지 못하면 `compare`가 ‘표시 이름을 읽을 수 없는 운영 모델’로 대조하고 ‘운영 모델의 표시 이름을 읽을 수 없습니다. 모델 목록을 확인하십시오.’라고 알립니다. 실제 모델의 응답 확인은 그대로입니다. 모델이 없어 답과 자동 합격 기준을 얻지 못한 사례는 `not_compared`와 `pass_unknown`으로 막히고 답에는 `model_missing`이 남았습니다.
- **OM35 · `e658cec917`.** `deploy/teamctl stop`과 배포 안내 6절에 같은 안내를 적었습니다. 예약 백업은 `systemctl --user status modu-team-backup.service`로, `deploy/backup --stop-service`로 직접 시작한 백업은 실행한 터미널에서 종료 여부를 확인하고 백업이 끝난 뒤 중지를 다시 요청합니다.

**번호와 이름을 다시 쓰는 곳.** 같은 바이트 손실은 더 찾지 못했습니다.

| 확인한 곳 | 비교와 표시 |
| --- | --- |
| 사진 선택과 고정 검사 | `_take`는 원본 파일의 해시으로 중복을 가립니다. `pinned_size`와 `pinned`가 경로에 쓰는 행 번호는 정수이고, 파일 이름을 판정의 식별자로 쓰지 않습니다. |
| 승인 파일 | `covers`의 차단 항목은 종류, 프로젝트·모델 번호, 사진의 요약값, 전후 판정으로 구별합니다. `shown`은 판정 문구를 만들며 분류명은 그대로 붙입니다. 장수는 프로젝트·모델 번호로 대조합니다. 표시 이름은 안내에만 씁니다. 읽지 못한 기록은 별개인 `unread`에 남겨 `_differences`가 번호별 건수를 비교합니다. |
| 터미널 | `records_text`는 전체 건수를 세고 번호 세 개까지 예로 보여 줍니다. `summary`나 터미널 승인이 예시로 원본을 대체하지 않습니다. |
| 관리 화면 | `upgrade_comparisons._report`는 전체 길이를 먼저 구하고 번호를 200개까지 보냅니다. 카드의 요약은 세 개까지 표시합니다. `approve_upgrade_comparison`은 보고서 번호로 서버의 전체 기록을 다시 읽어 승인합니다. |

**개발 서버 확인.** 모든 검사는 `mvr`에서 한 번에 최대 네 프로세스로 실행했습니다. `d5b257ccca`에서 하나씩만 되돌린 결과는 다음과 같습니다. 기준 파일은 `backend/tests/test_crosscheck_openmarks_fifth_2026_12_31.py`이고 각 실행의 통과·예상 실패·건너뜀은 모두 0개입니다.

- OM33만 되돌리면 `test_two_records_with_a_damaged_number_are_two` 1개가 실패합니다. 두 번호를 1건으로 보고 종료 코드 4 대신 0을 냈습니다.
- OM34만 되돌리면 `test_a_display_name_that_cannot_be_read_ends_no_comparison[{]`, `test_a_display_name_that_cannot_be_read_ends_no_comparison[[1]]`, `test_a_display_name_that_cannot_be_read_ends_no_comparison[{"created_at":"yesterday"}]` 3개가 실패합니다. 차례로 종료 코드 1, `AttributeError`, `TypeError`였습니다.
- OM35만 되돌리면 `test_a_stop_beside_a_backup_run_by_hand_names_that_backup` 1개가 실패합니다. 수동 백업 명령이 거절 안내에 없습니다.

추가 시험 `cdca6a02b`를 포함한 첫 15개 파일 실행은 통과 569개, 실패 1개, 예상 실패·건너뜀 0개였습니다. `backend/tests/test_upgrade_comparison.py::test_an_unread_number_must_match_the_bytes_even_at_the_same_count`에서 번호 6개 중 특정 번호가 처음 세 예에 들어간다고 잘못 가정했습니다. `-p no:mv_free_apps`로 이 사례만 실행해도 실패 1개, 나머지 0개였습니다. `52612be356`에서는 두 번호의 표시를 2건 보고서로 확인하고 6건 보고서는 전체 건수와 관리 화면·승인 파일의 여섯 번호를 확인합니다.

**최종 코드 `52612be356`.** 개발 서버 백엔드 합계는 통과 2,076개, 실패 0개, 예상 실패 2개, 건너뜀 0개입니다. 위 중간 실행은 합산하지 않았습니다.

- 570개 모두 통과했습니다. 첫째부터 다섯째 판독 파일이 각각 105·30·42·43·29개이고 나머지는 `test_upgrade_comparison`, `test_install_guards`, `test_storage_waits_2026_12_24`, `test_held_score_recount`, `test_every_test_has_a_lane_2026_12_30`, `test_repository_checks`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`, `test_site_time_guard`입니다.
- 관련 1,431개 모두 통과했습니다. `test_acceptance_guards_2026_12_30`, `test_compare_readings`, `test_crosscheck_deletion_recheck_2026_12_24`, `test_crosscheck_life_2026_12_30`, `test_crosscheck_longlocks_2026_12_30`, `test_crosscheck_upgrade_merge_2026_12_28`, `test_crosscheck_writes_operation_2026_12_29`, `test_data_names_2026_12_29`, `test_model_fingerprint_2026_12_22`, `test_release_lock_upgrade`, `test_team_data_start`, `test_upgrade_first_start_2026_12_23`, `test_upgrade_held_candidate`, `test_upgrade_record_busy`, `test_upgrade_report_words_2026_12_30`입니다.
- `test_upgrade_return_2026_12_22`는 34개 모두 통과했고 공개 실행에서 제외한 14개 파일은 통과 41개, 예상 실패 2개입니다.
- 팀 브라우저의 `upgrade-notices.spec.ts`, `crosscheck-warnpages-third.spec.ts`와 임시 화면 확인 사례는 통과 21개, 예상 실패 1개(W14), 실패·건너뜀 0개입니다. 팀 시험 서버에서 대조 응답만 시험 자료로 바꾸어 1366×768과 1920×1080에서 확인했습니다. 표시 이름에 대한 안내와 읽지 못한 두 번호가 잘리지 않았고 승인란에도 두 번호가 구별됐습니다.
- 웹 파일과 응답 모델은 바꾸지 않았습니다. 웹 형식 검사·린트·단위 시험, 전체 백엔드, 호스팅 작업, 실제 서비스 등록과 GPU 학습은 실행하지 않았습니다. 서비스 관리자는 대역을 썼습니다. 서버 작업 폴더와 임시 폴더에는 조회 셸만 남았고 그 셸도 종료했습니다. 두 시험 포트가 비었음을 확인하고 `mvr --drop`으로 정리했습니다.

## 여섯 번째 판독 뒤의 수정

기준은 `e0c633050c`입니다. OM38은 지시대로 예상 실패로 남겼습니다.

| 항목 | 수정과 확인 |
|---|---|
| OM36 · `6255a34ce0` | `upgrade_comparison._each`는 표와 `rowid`로 읽지 못한 행을 구별합니다. 같은 표를 다시 훑어도 한 행은 한 번만 셉니다. 글자와 바이트열로 각각 저장한 번호는 보고서에 `["r1","r1"]`, 카드에 2건과 `r1, r1`, 터미널에 `읽을 수 없어 제외한 기록 2건(r1, r1)`로 나옵니다. 한 건의 승인으로 두 건을 넘길 수 없습니다. |
| OM37 · `820a3e3e34`, `324a66bd54` | `_projects`는 운영 모델을 찾기 전에 같은 번호의 폴더를 모두 찾습니다. 보고서와 카드, 터미널에 폴더 이름과 사본을 projects 밖으로 옮기는 방법이 나옵니다. 기존 승인도 쓸 수 없습니다. 사본을 치운 뒤에도 중복 자체를 담은 보고서는 승인할 수 없습니다. `test_upgrade_return_2026_12_22.py::test_a_second_project_folder_stops_before_the_service_stops_and_offers_no_approval`에서 실제 업그레이드 명령이 승인 안내나 자동 재시도 없이 5로 끝났습니다. 기존 버전과 서비스가 유지되고 상태 요청은 200이었습니다. |
| OM39 · `1395de79d8` | `_model_name`이 이름 변경에 쓰는 `ModelDescription`을 따릅니다. 줄바꿈 방지 공백, 전각 공백, 결합 이모지를 그대로 표시합니다. |
| OM40 · `aa3dd768eb` | `_project_name`과 `recount_notices`는 이름이 글자가 아니면 폴더 이름으로 안내하고 비교를 계속합니다. |

판독 파일은 여섯 번째 파일의 예상 실패 표시 네 줄(여섯 사례, `4ee734d4d0`)과 조정자가 허용한 OM37 본문만 바꿨습니다. `test_a_second_folder_of_the_project_does_not_hide_the_first`의 옛 104행 `assert way.run()[0] == 0`과 112행 `assert [row["records"] for row in approved(way)["unreadRecords"]] == [["r1"]]`은 사본이 있는 상태에서 전환과 승인을 요구했습니다. 새 105~107행에서 두 확인을 복사 전에 하고, 115행에서 `assert check(way.data) == 5`, 118~124행에서 세 곳의 두 이름과 조치, 카드 409와 명령 5를 확인합니다. 125~129행은 사본을 치운 뒤 기록이 늘어도 막히는지 확인합니다. 별도 시험의 손상된 설정 두 개는 서로 다른 프로젝트 번호로 준비했습니다(`a47e390a87`).

**운영 중의 사본**은 관찰만 했습니다(`a8c7504258`, `cb3724dc87`, `test_upgrade_comparison.py`의 `test_*_after_a_folder_was_copied`). 다시 색인한 목록(`paging.visible_projects`)에는 같은 번호가 두 번 나옵니다. `inspection.resume_inspections`는 작업에 등록된 원본 경로에서만 감시를 재개하고 사본은 연결되지 않은 검사로 남깁니다. 출하 설정에서는 라인 요청이 403 `line_not_offered`, 라인을 열면 `ContextRegistry.local_project`의 중복이 503 `project_file_unavailable`로 전달돼 판정이 없습니다. `lifecycle.server_disk_usage`는 양쪽을 합산해 모델 용량이 두 배였습니다.

### R809 · 백업 중단

`50094981b7`에서 `test_rollback_set_aside_2026_12_22`의 대역이 해당 서비스의 직접 중지만 기록합니다. INT, TERM, HUP 모두 `["stop", "working", "start"]` 그대로입니다. 제품 코드는 바꾸지 않았습니다. 네 번째 수정 때 실행한 파일은 이 문서의 ‘Repairs after the fourth reading’의 세 묶음(각 15개), 공개 실행에서 뺀 파일 14개, 웹 단위·팀 브라우저 시험입니다. 그 목록에 이 파일이 빠졌습니다.

다른 중지 관찰 사례 중 같은 방식으로 누락되는 사례는 찾지 못했습니다. `test_install_guards`의 `test_an_interrupted_backup_starts_the_service_again`, `test_a_killed_scheduled_backup_leaves_the_service_to_its_unit`, `test_a_finished_backup_leaves_nothing_for_the_unit_to_do`, `test_manual_stop_waits_for_the_scheduled_backup_to_restart_the_service`, `test_manual_stop_cancels_the_pending_restart_of_a_killed_backup`은 서비스 대역의 상태와 호출을 봅니다. `test_server_care_2026_12_22`의 `test_a_full_disk_during_the_backup_keeps_the_old_ones_and_records_the_reason`과 `test_backup_restore_review_2026_12_22`의 `test_a_backup_that_grew_ends_before_it_takes_the_space_the_server_needs`는 직접 호출을 봅니다. 이 일곱 사례와 다섯·여섯 번째 판독의 수동 중지 사례는 모두 통과했습니다. `test_backup_secrets_by_hand_2026_12_22`의 teamctl 기록은 업그레이드용입니다.

### R810 · 복사본의 건수와 목록

`67045bd375`, `239c8390b2`의 시험에서 합격 폴더에 남은 수와 대기 수가 각각 1인데 목록에는 두 행이 나왔습니다. `f6f354f61b`의 `live_copies.issues`는 같은 연결의 `pragma mes.data_version`이 바뀌면 집계부터 다시 읽습니다. 세 번 모두 바뀌면 기존 사용 중 응답으로 다시 요청하도록 합니다. 장부가 DELETE 방식이므로 여러 문장에 걸쳐 읽기 잠금을 잡지 않습니다. 목록 직전 별도 연결에서 대기 시간 0으로 두 번째 행을 커밋했고, 건수와 목록이 모두 2였습니다.

합격으로 옮긴 뒤 디스크 확인이 실패하면 이전 위치와 `entering=1`, `not_flushed:합격`이 남습니다. 다음 시도 전에 합격이 철회되면 목적지만 재검으로 바뀌어, 행의 위치가 합격인데도 종전 집계에서 빠졌습니다. 다음 이동이 확인될 때까지이며 드라이브가 돌아오지 않으면 기한이 없습니다. 다음 오류로 상세 사유가 바뀌어도 진입 흔적이 남습니다. `_STILL_IN_PASS`를 집계와 사진 경고, 각 행의 `PassCopyIssue.inPassFolder`에 함께 씁니다. 장부 대신 남은 인수 기록으로 안내할 때도 표시합니다. 11개 상태를 포함한 20행 중 여섯 행이 해당했고 전체와 두 페이지에서 일치했습니다. 두 API 생성기와 각각의 `--check`를 개발 서버에서 실행했습니다(`0d073ff64b`). 철회 경고 화면은 바꾸지 않았습니다.

다른 응답 중 `operations_status.py:840,841,843`의 `returnedInheritedDecisions`, `withdrawnLinePasses`, `singlePersonLinePasses`는 각각 `carried.py:3611~3617,3641~3645,1889~1894`에서 건수와 목록을 다른 문장으로 읽습니다. 삭제된 검사를 목록에서 빼거나 최근 일부만 보이는 조건도 있습니다. 이 세 곳은 수정하거나 경합을 재현하지 않았습니다. `operations_status.py:588,855~895`의 감시 및 알림 목록은 읽기 트랜잭션 안입니다. `live_copies.py:1266,4713`은 메모리의 같은 목록이나 잠금 안의 자료를 쓰고, 5838행 부근의 `upgraded`는 건수와 시각만 돌려줍니다. 5912행은 확인 요청의 검증입니다.

### 실행 결과

개발 서버에서 `mvr`로 한 번에 한 묶음씩, pytest는 최대 네 프로세스로 실행했습니다. 반복 실행을 구분했습니다.

| 실행 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| 표시 제거 전 여섯 번째 파일(OM38 제외)과 실제 명령 사례 | 39 | 0 | 0 | 0 |
| 운영 중 사본 관찰 등 초안과 라인 단독 재현 | 6 + 0 | 1 + 1 | 0 | 0 |
| 첫 판독·검증 묶음과 설정 사례 단독 재현 | 606 + 0 | 2 + 2 | 1 | 0 |
| 수정을 한 개씩 뺀 네 번의 실행 | 0 | 1 + 1 + 3 + 1 | 0 | 0 |
| 설정 준비 수정 후 대조·보류 점수·변경 목록·홈 조회·사전 검사와 변경 목록 단독 재현 | 214 + 0 | 1 + 1 | 8 | 0 |
| 대조 호출부와 시작·업데이트 관련 15개 파일 | 1,449 | 0 | 3 | 0 |
| 업그레이드 복귀 전체와 공개 실행에서 뺀 14개 파일 | 76 | 0 | 2 | 0 |
| R810 수정 전 세 사례, 수정 후 R809 포함 여섯 사례 | 0 + 6 | 3 + 0 | 0 | 0 |
| `ad11621408` 판독 6개 파일, 업그레이드 대조, 설치·저장 공간, 시험 배정·저장소 및 정적 검사 네 파일 | 609 | 0 | 1 | 0 |
| 같은 커밋 백업·복원과 복사본 15개 파일 | 549 | 0 | 0 | 0 |
| 같은 커밋 웹 단위 시험 425개 파일 | 4,174 | 0 | 3 | 0 |
| 팀 브라우저와 화면 재촬영 | 63 + 1 | 0 | 1 | 0 |

판독 파일은 순서대로 105, 30, 42, 43, 29, 38개가 통과했고 여섯 번째의 OM38 한 건만 예상 실패입니다. 네 수정을 하나씩 뺐을 때 다음 사례가 각각 실패했습니다. 파일은 `backend/tests/test_crosscheck_openmarks_sixth_2026_12_31.py`입니다.

- OM36 `test_two_records_with_the_same_number_are_two`는 4 대신 0을 받았습니다.
- OM37 `test_a_second_folder_of_the_project_does_not_hide_the_first`는 5 대신 0을 받았습니다.
- OM39 `test_a_name_that_people_gave_is_not_called_unreadable[\uac80\uc0ac \U0001f469\u200d\U0001f527]`, `test_a_name_that_people_gave_is_not_called_unreadable[\ub77c\uc778\u30001]`, `test_a_name_that_people_gave_is_not_called_unreadable[\ub77c\uc778\xa01]`에서 이름이 사라졌습니다.
- OM40 `test_a_project_name_that_is_no_text_ends_no_comparison`은 정수에서 split을 호출했습니다.

수정 전 R810 실패는 `backend/tests/test_copy_waiting_receipt.py`의 `test_copy_totals_and_page_observe_one_commit_without_delaying_a_writer`, `test_the_list_names_each_copy_counted_in_the_pass_folder`, `test_a_waiting_receipt_says_that_the_pass_copy_still_needs_checking`입니다. 나머지 실패는 플러그인을 끈 단독 재현에서도 같았습니다. `backend/tests/test_upgrade_comparison.py`의 `test_line_after_a_folder_was_copied`는 출하 설정이 먼저 막아 설정별로 나눴고, `test_an_approval_without_any_comparison_says_so_and_why[capture_failed]`와 `test_an_approval_without_any_comparison_says_so_and_why[comparison_failed]`는 위의 번호 중복을 바로잡았습니다. 최종 대조 파일 98개가 모두 통과했습니다. `backend/tests/test_upgrade_changes_2026_12_23.py::test_every_table_and_store_of_the_product_is_placed`는 기준 커밋에 들어 있던 `trend_waiting_changes`가 변경 목록에 없어 실패했습니다. 이 표와 목록은 수정하지 않았습니다.

웹 타입 검사와 린트가 통과했습니다. 팀 브라우저가 성공으로 집계한 64건 중 W14는 예상 실패였습니다. 임시 명세에서 대조 답을 지정하고 관리자 업그레이드 준비 화면을 1366×768과 1920×1080에서 원본 크기로 봤습니다. 첫 작은 화면이 스크롤 중에 찍혀 다시 촬영했습니다. 두 크기에서 중복 폴더 두 이름과 조치가 잘리지 않고 승인 단추가 없었습니다. 이름 오류와 기록 두 건은 각각 한 줄로 읽혔습니다.

### 고객 사용 과정과 합친 뒤의 확인

`mvg workflow customer-life.yml`을 위해서만 분기를 등록했다가 각각 바로 다음 커밋에서 뺐습니다. 첫 등록과 해제는 `8d0d488370`과 `42755d6f45`, R810을 담은 두 번째는 `b99bb3f6fe`와 `ad11621408`입니다. 작업 흐름 파일은 최종 차이에 없습니다.

| 실행한 작업 | 52922155484 | 52936472679 |
|---|---|---|
| A · Ubuntu 22.04 | 실패 | 실패. 검사 요약·사진·행의 correctionWarning을 규칙이 받지 못했습니다. |
| A · Ubuntu 24.04 | 실패 | 실패. 검사 요약과 사진, 운영 현황의 correctionWarning 외에 운영 현황의 passCopyIssues도 거부했습니다. |
| B · Ubuntu 22.04 | 실패 | 실패. 오프라인 교체 뒤 사진 1~8의 correctionWarning이 달랐습니다. |
| C · Ubuntu 22.04 | 실패 | 실패. 포트 문제 뒤 복귀 명령이 3으로 끝나 이전 버전과 기록을 확인하지 못했습니다. |
| C · Ubuntu 24.04 | 실패 | 실패. 같은 복귀 명령과 기록 확인에서 멈췄습니다. |

첫 실행도 A 두 곳의 검사 요약·사진·행, B의 사진 여덟 장에서 correctionWarning이 달랐고 C의 복귀에는 `--accept-loss`가 빠졌습니다. 두 번째 A 24.04에서 추가로 드러난 문제는 새 필드를 허용하지 않는 `holds`였습니다. 조정자 지시로 `scripts/acceptance/customer_api.py:3226`의 `UNLISTED`에만 `inPassFolder=exactly(False)`를 더했습니다(`2158fe8ac5`). 목록에 없던 파일은 철회한 합격 사본 수에 넣지 않습니다. 이어서 경고와 복귀 명령의 수정이 포함된 `c2e4aaea4b`를 합쳤습니다(`b9588ff059`). 조정자가 합친 버전에서 고객 사용 과정을 다시 실행합니다. 이 분기에서 세 번째 실행은 하지 않았습니다.

추가 복사본 호출부 15개 파일은 합치기 전 개발 서버에서 1,650개 통과, 2개 실패, 11개 예상 실패, 건너뜀 0개였습니다. 두 건 모두 `backend/tests/test_crosscheck_longlocks_third_2026_12_31.py`입니다.

- `test_a_person_hears_that_it_can_be_in_the_pass_folder[label unknown]`은 예상 실패로 표시한 사례가 통과했습니다. 조정자 허락으로 STATES의 표시만 없앴습니다(`77bedb0291`). R810 제품 수정만 뺀 실행은 1개 실패였습니다. 사진·검사·운영 현황 경고가 `[false,false,false]`, 합격 폴더 수가 0, 알림은 `[]`였습니다. 수정 후 경고는 `[true,true,true]`, 수는 1, 알림은 `[]`입니다. 양쪽 모두 목록은 `[["waiting",null,false]]`였습니다.
- `test_a_pass_from_before_the_history_is_withdrawn_later`는 204 응답 뒤에도 경고가 세 곳에 남았습니다. 조정자가 합친 버전에서도 알려진 수신 기록 문제로 분류했습니다. 아래의 재실행에서는 통과했습니다.

**합친 뒤 개발 서버에서 실행한 결과**는 다음과 같습니다. 첫 묶음과 둘째 묶음 사이의 차이는 시험 준비와 추가 사례뿐입니다.

| mvr 실행 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| `77bedb0291` 변경한 파일과 고객 사용 과정 전반부 등 14개 파일, 플러그인 끔 | 1,508 | 1 | 14 | 0 |
| `3f80cbc6d6`과 W31 두 경우, LL18, 수신 기록, 고객 사용 과정의 사본 조건 | 5 | 0 | 0 | 0 |
| `b20fdb3790` 고객 사용 과정 나머지와 사본 호출부·변경 목록·검증 등 15개 파일 | 1,542 | 1 | 0 | 0 |
| 같은 커밋 RV3-5 재현과 서버 공개·문자 인코딩, 플러그인 끔 | 9 | 1 | 0 | 0 |

- 첫 묶음의 `backend/tests/test_acceptance_guards_2026_12_30.py::test_the_copy_that_no_record_names_is_told_once`에서 시험 답에 새 필드가 없었습니다. `3f80cbc6d6`에서 거짓을 명시하고 참이면 거부하는 단언을 더했습니다. 해당 파일은 둘째 묶음에서 852개 모두 통과했습니다. 수신 기록 사례는 합친 뒤 파일 전체와 기본 플러그인을 쓴 단독 확인에서 모두 통과했습니다. 기존 변경 목록 오류도 합친 뒤 사라졌습니다.
- 합친 뒤 변경한 시험 파일 일곱 개의 마지막 실행은 **1,120개 통과, 실패 0개, 예상 실패 4개, 건너뜀 0개**입니다. 사본 인수 기록 31개, 긴 대기 세 번째 판독 43개(예상 실패 3개 별도), 이 문서의 여섯 번째 판독 38개(OM38 별도), 복귀 중단 23개, 대조 98개, 업그레이드 복귀 35개, 고객 사용 과정 검증 852개입니다. `customer_api`를 이름으로 참조한 12개 파일은 모두 통째로 실행했습니다. `test_acceptance_comparison`, `test_acceptance_guards`, `test_acceptance_old_python`, `test_closed_release_answers`, `test_crosscheck_comparison`, `test_crosscheck_life`, `test_crosscheck_nightjoins`, `test_held_passes_answers`, `test_journey_notices`, `test_life_sentences`, `test_preview_comparison`(이상 날짜 2026_12_30), `test_published_evaluations`입니다.
- W31은 `b20fdb3790`의 `test_copy_waiting_receipt.py::test_unconfirmed_pass_is_counted_before_and_after_the_withdrawal_times_out`에서 실제 감시와 판정 요청을 사용했습니다. 합격으로 옮긴 뒤 폴더 동기화 실패를 일으키고 불합격으로 확정한 뒤 이름 변경을 막았습니다. 첫 요청이 돌아온 때(합격 → 불합격)와 이동 제한 시간이 지나 기록을 정리한 때(재검 → 불합격)에 합격 폴더의 파일과 운영 현황 응답을 확인했습니다. 두 시점 모두 경고가 있었고 해당 행은 `inPassFolder=true`, 합계는 1이었습니다. 다른 검사에도 합격 철회 사본이 있으면 두 파일이 모두 합격 폴더에 있고 두 행 모두 참이며 합계는 두 번 다 2였습니다. 초 단위로 기다리는 대신 두 상태를 확인했습니다.
- 별도 호출부 `backend/tests/test_review_verdict_third_2026_12_19.py::test_rv3_5_a_watch_copy_of_a_photo_rejected_during_the_backup_leaves_the_pass_folder_after_the_restore`는 두 번 모두 백업 전 253행에서 합격 파일을 기다리다 실패했습니다. 재현 때 개발 서버 시작 부하 32.20, 가용 메모리 98 GB, 데이터 디스크 여유 313 GB였습니다. 시간 초과 때 판정과 사유만 읽으니 기본 입력에 완료 신호가 없어 `REVIEW`, `no_completion_signal`이었습니다. `unsteady-cases-2-2026-12-31.md`에도 기록된 실패로 이 사례는 바꾸지 않았습니다.

합친 뒤 두 API 타입 검사와 웹 타입 검사, 린트가 모두 통과했습니다. 개발 서버에서 업그레이드 카드 단위 시험은 28개 통과, 실패·예상 실패·건너뜀 모두 0개였습니다. 백엔드 전체, 실제 서비스 등록과 디스크 분리, GPU 학습, 세 번째 호스팅 실행은 하지 않았습니다. 종료 때 작업 경로와 임시 경로의 프로세스 및 두 시험 포트를 확인했습니다. 확인용 셸만 남았고 명령이 끝나면서 종료됐습니다. `mvr --drop`으로 개발 서버의 작업 경로와 임시 자료를 지웠습니다.

## 여덟 번째 수정 · 운영 현황의 사본 순서

`f098ad9949`에 합친 `5a38d14f52`에서 `live_copies.issues`의 정렬만 바꿨습니다. 사람이 확인할 행을 먼저 보여 줍니다. 그다음은 대기 중 목적지가 합격 이외의 폴더로 정해진 사본, 마지막은 합격으로 가는 사본과 목적지가 아직 없는 게시 기록입니다. 각 묶음에서 시각 내림차순, 동률이면 기존 `run, pid, publication, finding` 순입니다. `_STILL_IN_PASS`로 세는 행은 모두 두 번째 묶음입니다. 폴더가 바뀌어도(`folderChanged`) 목적지가 재검·불합격이면 같은 묶음입니다. 목적지가 없으면 여기에 넣지 않습니다. 합계·행 필드·`next`와 R810의 장부 버전 확인은 그대로입니다.

`test_copy_waiting_receipt.py::test_waiting_withdrawals_precede_newer_incoming_copies`에서 확인할 2건 뒤에 오래된 3건(합격 폴더 집계 2건, 폴더 변경 1건 포함)이 먼저 나오고 새로 합격으로 갈 22건이 이어졌습니다. 새 사본 하나를 게시 미완료로 바꿔도 같았습니다. 합격 외의 목적지로 가는 사본이 22건이면 첫 20칸에 확인할 2건과 그중 최근 18건만 나옵니다. 나머지 4건은 다음 쪽입니다. 쓰기가 없거나 쪽 사이에 다른 연결이 다음 쪽의 표시 이름만 바꾸면 새 이름도 반영하고 27건이 정확히 한 번씩 나옵니다. 한 답을 읽는 도중의 쓰기는 기존 시험에서 집계와 목록을 함께 다시 읽는지 확인합니다. 목록 전체에 걸친 한 시점은 보장하지 않습니다. 두 요청 사이에 앞쪽 행이 사라지면 누락, 추가되면 중복이 가능하며 목적지 변경으로 쪽 경계를 넘어도 같습니다. 기존 위치 기반 쪽 번호의 한계입니다(LL17).

| 읽는 곳 | 달라지는 점 |
|---|---|
| `operations_status.operations_status`, `list_pass_copies`, `_copies_of_stopped` | 첫 쪽과 이후 쪽에 같은 순서를 적용합니다. 장부를 잃어 인수 기록으로 답하는 `left_by_receipts`는 별도입니다. `server_setup._project_alerts`의 `_copy_notices`는 건수와 미대조 폴더만 읽습니다. |
| 운영 현황의 `OperationOverview → OperationalNotices → PassCopyNotice` | 서버 순서로 보여 주고 다음 쪽을 이어 붙이면서 중복을 거릅니다. 첫 답이 바뀌면 이어 읽은 부분을 버립니다. `ProjectSettings`의 두 사람 확인 변경은 대기 건수만 읽습니다. |
| 도우미 `backend/assistant/runtime.py`, `tool_help.py` | `operations_status`는 첫 답을, `list_pass_copies`는 요청한 쪽을 전달합니다. 순서를 다시 정하거나 건수를 계산하지 않습니다. |
| `docs/rebuild/api-v2.md`의 `passCopyIssues` | 열 번째 수정에서 합격 폴더 수·경고 행 수와 페이지 순서를 반영했습니다. |
| `withdrawalWarnings.ts`와 `statusReads.ts` | 열 번째 수정에서 웹은 `inPassFolder`로 행과 건수를 대조합니다. `FOR_PERSON`은 사람이 확인할 종류를 별도로 보며 `WithdrawalBook.copies`는 그 수가 양수면 제목의 수를 숨깁니다. 두 수를 더하지 않으며, 새 `warnsPhoto`를 읽는 변경은 화면 담당자에게 남았습니다. 프로젝트 상단과 관리자 결정 기록(`ProjectWarnings`), 검사·재검·두 번째 확인 화면(`ProjectRoute`, `RunView`, `RunReadError`, `ReviewMode`, `SecondCheckNotice`)이 이 기록을 읽습니다. `LineReview`의 라인 사진 표시는 쓰기 응답에서 옵니다. |
| 확인·등록 해제 | `PassCopyNotice`는 대기 행을 확인 대상으로 보내지 않습니다. `acknowledge_pass_copies → live_copies.acknowledge`는 검사·사진·게시·발견 번호로 확인합니다. `inspection_folders._withdrawn_copies`와 `_release`의 `listed`는 별도 조회 `left_in`의 목록을 사용합니다. |
| 고객 사용 과정 `customer_api.py` | `copies_told`와 `UNLISTED`는 미등록 한 건, `between`은 이동 후 그 한 건이 사라지는 경우를 확인합니다. `set_aside_unlisted_pass`, `verify_passes`는 상태와 경로로 찾습니다. 대기 행의 순서에 의존하지 않습니다. |

개발 서버 `mvr`에서 최대 네 프로세스로 실행했습니다. 수정 전 `backend/tests/test_copy_waiting_receipt.py::test_waiting_withdrawals_precede_newer_incoming_copies`의 `[3-False-False]`, `[3-False-True]`, `[3-True-False]`, `[3-True-True]`, `[22-False-False]`, `[22-False-True]`는 모두 세 번째 칸에서 3번 또는 22번 대신 25번을 받아 실패했습니다. 같은 실행의 R810은 통과했습니다. 수정 후 같은 7개 모두 통과했습니다. 두 번 모두 예상 실패·건너뜀은 0개, 선택에서 뺀 사례는 30개입니다.

| `5a38d14f52` 파일 전체 실행 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| `test_copy_waiting_receipt` | 37 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_third_2026_12_31` | 43 | 0 | 3 | 0 |
| 위의 `customer_api` 참조 12개 파일 | 1,509 | 0 | 10 | 0 |
| `test_upgrade_changes_2026_12_23`, `test_install_guards`, `test_every_test_has_a_lane_2026_12_30`, `test_repository_checks`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`, `test_site_time_guard` | 311 | 0 | 0 | 0 |
| 합계 | 1,900 | 0 | 13 | 0 |

응답 모델과 웹 코드를 그대로 두어 타입 생성·웹 검사·브라우저는 실행하지 않았습니다. 백엔드 전체와 호스팅 실행도 하지 않았습니다. 종료 때 작업 경로와 임시 경로에 확인용 셸 외의 프로세스가 없었고 셸 종료 후 `mvr --drop`으로 정리했습니다.

## 아홉 번째 수정 · 합격 폴더 수에 들어가는 사본 우선

`f26244857c`의 `live_copies.issues`는 사람이 확인할 행과 발견 사항, `_STILL_IN_PASS`로 집계한 대기 행(기존 열에 붙인 이름 `in_pass_folder`), 그 밖에 재검·불합격으로 가는 행, 합격으로 가거나 목적지가 없는 행 순으로 보여 주며 각 묶음의 정렬과 집계·응답 필드·쪽 번호·`listed`·장부 버전 확인은 그대로입니다.

| 개발 서버 `mvr` 실행 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| 수정 전 `fe5b89bf74`에서 새 순서 확인 7건, 시작 부하 33.10 | 0 | 7 | 0 | 0 |
| 수정 후 `f26244857c`에서 14개 파일 전체, 시작 부하 28.25 | 463 | 0 | 3 | 0 |

수정 전 실패는 `backend/tests/test_copy_waiting_receipt.py`의 `test_waiting_withdrawals_precede_newer_incoming_copies` 여섯 경우(위의 여덟 번째 수정과 같은 여섯 입력)와 `test_files_still_in_pass_precede_newer_moves_from_review_to_reject`입니다. 수정 후에는 1·2번이 3번보다 먼저 나옵니다. 새 사례에서 합계는 전후 모두 3건이고 첫 쪽에 보인 해당 사본은 0건에서 3건으로 늘었습니다. 사람이 확인할 2건, 합격 폴더의 3건, 더 최근에 재검에서 불합격으로 보내려던 25건 중 15건 순입니다.

사본 조회 다섯 파일(`test_copy_waiting_receipt`, `test_crosscheck_allowed_folders_round2_2026_12_22`, `test_interrupted_copies_2026_12_23`, `test_pass_copy_place_2026_12_22`, `test_per_verdict_copy_files_2026_12_23`) 109개, `test_crosscheck_longlocks_third_2026_12_31` 43개(기존 예상 실패 3개 별도), 위 표의 정적·설치 등 여덟 파일 311개가 통과했습니다. 고객 사용 과정 12개 파일, 호스팅 실행, 웹 검사와 백엔드 전체는 제외했습니다. 종료 확인용 셸 외에 남은 프로세스가 없어 셸 종료 뒤 `mvr --drop`으로 정리했습니다.

## 열 번째 수정 · 사진과 검사에 남기는 합격 사본 경고

기준 `7ad7ba327e`에서 `ea15d49c1a`와 `f967d1cb28`로 WP1~WP5의 서버 쪽을 고쳤습니다. 추가 지시를 받고 `976e7f3d98`을 병합한 뒤 `7067cc0bbb`에서 OM44·OM48의 집계와 순서를 반영하고 `ff784d866f`에서 판독 사례를 조정했습니다.

`live_copies._COPY_ROWS`에서 이동 기록과 열린 발견 기록에 경고의 우선순위를 한 번 매깁니다. `warnsPhoto`는 행에서는 경고 여부, 목록에서는 모든 쪽을 합한 해당 **행 수**입니다. 같은 사진의 두 사본도 각각 셉니다. OM44에 따라 `inPassFolder`는 `_STILL_IN_PASS`와 직접 제거 대상(등록 해제·미확인·합격 폴더에 있는 발견 파일)을 셉니다. `warnsPhoto`는 여기에 합격 이력이 가능한 미발견을 더합니다. OM48에 따라 직접 제거 대상, 합격 폴더에서 서버가 옮길 대기 사본, 그 밖의 경고 행, 나머지 행 순이며 각 묶음 안에서는 기존 순서입니다. 좁은 수가 필요한 곳은 없었습니다. 서버가 다시 옮길 행은 `waiting`이면서 `inPassFolder`가 참입니다. 경고가 20건 이상이면 첫 쪽에 경고가 없는 확인 대상이 안 보일 수 있습니다. 합계와 `next`는 전체를 기준으로 하며 장부 버전이 바뀌면 다시 읽습니다.

여러 사본이 있으면 사진·검사·프로젝트별로 아래에서 먼저 나오는 문구 하나를 씁니다. 첫 쪽에 없는 행도 포함합니다.

1. **직접 확인** — 이 사진은 합격이 아닙니다. 사본이 합격 폴더에 남아 있을 수 있으나 서버에서 옮길 수 없습니다. 출하에 사용하지 마십시오. 운영 현황에서 사본을 확인하고 조치 내용을 기록하십시오.
2. **부품 확인** — 합격 폴더에 사본이 없었습니다. 부품이 다음 공정으로 넘어갔을 수 있습니다. 부품을 확인하고 운영 현황에 조치 내용을 기록하십시오.
3. **재시도** — 합격 폴더에서 사본을 옮기지 못했습니다. 합격 폴더에 남은 사본을 출하에 사용하지 마십시오. 서버가 다시 시도합니다. 운영 현황에서 확인하십시오.

### 장부에서 읽는 상태

아래 표에서 ‘가능’은 해당 사진의 사본을 뜻합니다. 미발견은 마지막 폴더가 합격 또는 미상인 경우와 합격으로 옮기던 경우(`entering=1`)에만 경고합니다. 복사 기록이 없을 때도 마지막 폴더를 미상으로 봅니다. `leftAt`으로 이탈이 확인되었거나 사람이 조치를 기록한 행은 제외합니다.

| 이동 기록 또는 표시 | 현재 합격 | 합격 폴더에 있을 가능성 | warnsPhoto와 문구 | 경고가 끝나는 때 또는 표시 처리 |
|---|---|---|---|---|
| waiting 중 inPassFolder | 아니요 | 있음 | 참 · 재시도 | 이탈 확인, 이동 완료 또는 다시 합격 |
| waiting 중 이탈 후 대기, 재검과 불합격 사이 이동 | 아니요 | 없음 | 거짓 | 이동·기록 완료 |
| waiting 중 합격으로 이동, 발행 미완료 | 합격 또는 미정 | 있음 | 거짓 | 이동·발행 결과 확인 |
| released, unconfirmed | 합격 취소 또는 미확인 | 있음 | 참 · 직접 확인 | 직접 제거 기록 또는 이탈 확인 |
| missing · not_in_pass_folder | 취소 | 확인 때 없음 | 참 · 부품 확인 | 조치 기록 또는 재확인 후 이동 |
| missing · not_in_any_folder | 취소 | 확인 때 없음 | 참 · 부품 확인 | 위와 같음 |
| missing · copy_folder_gone | 취소 | 복사 폴더가 없어 찾지 못함 | 참 · 부품 확인 | 위와 같음 |
| missing · NO_PASS_FOLDER | 취소 | 다시 연결되면 있을 수 있음 | 참 · 직접 확인 | 위와 같음. 기록 뒤에도 서버는 다시 찾음 |
| missing · REPLACED | 취소 | 같은 이름의 다른 파일만 확인 | 참 · 부품 확인 | 조치 기록 또는 재확인 후 이동 |
| missing 중 합격 이력 가능성이 없는 행 | 무관 | 없음 | 거짓 | 조치 기록 |
| unclear | 합격 | 미상 | 거짓 | 발행 결과 확인 또는 조치 기록 |
| recording, moved | 무관 | 이탈 확인 또는 목적지 도착 | 거짓 | 목록 밖 |
| gone | 합격 당시 반출 등 | 없음 | 거짓 | 목록 밖 |
| acknowledged | 무관 | 조치 기록 있음 | 거짓 | 목록 밖 |

발견 기록은 `settledAt`과 `ackAt`이 모두 없고 `went`가 null이 아닌 행만 열립니다. 아래 세 열은 각각 그 위치에서 해당 사진의 사본이 남아 있을 가능성과 경고를 나타냅니다. 다른 폴더에는 빈 문자열(이미 사라짐)도 포함합니다. 실제로 생성하지 않는 조합도 조회 조건을 확인했습니다.

| 종류 | 현재 합격 | went 합격 | went 다른 폴더 | went null | 끝나는 때 |
|---|---|---|---|---|---|
| found | 확인된 합격 없음 | 가능 · 참 · 직접 확인 | 이탈 · 거짓 | 미정 · 목록 밖, 이동 행에서 판단 | 이탈 확인 또는 직접 제거 기록 |
| elsewhere | 합격 | 해당 없음 · 거짓 | 없음 · 거짓 | 목록 밖 | 재판정·정리 또는 확인 기록 |
| foreign | 무관 | 다른 내용의 파일 · 거짓 | 없음 · 거짓 | 목록 밖 | 정리 또는 확인 기록 |
| replaced | 취소 | 다른 내용의 파일 · 거짓 | 다른 파일 이동 · 거짓 | 목록 밖 | 정리 또는 확인 기록 |
| unlisted | 연결된 사진 없음 | 파일 있음 · 거짓 | 무관 · 거짓 | 목록 밖 | 정리 또는 확인 기록 |
| noted | 연결된 사진 없음 | 작업 기록 · 거짓 | 작업 기록 · 거짓 | 목록 밖 | 정리 또는 확인 기록 |

`_left_open`은 출력 폴더 등록 해제를 막아야 하는지 묻습니다. `_MAY_HAVE_PASSED`를 이동 재시도·사진 경고와 공유하지만, 등록 해제 전에는 이동 대기와 실패도 보수적으로 확인하고 미발견 중에서는 합격 폴더 자체가 없을 때만 막습니다. 이미 부품이 넘어갔을 가능성이나 별도 발견 기록은 등록 해제 조건이 아닙니다. 사진에서는 그 두 경우도 확인해야 합니다.

### 응답과 확인 사례

- `ea15d49c1a`에서 `withdrawal_warnings`의 사진과 검사 상세, `inspection_warnings`의 검사 목록(삭제 시 저장한 요약 포함)과 감시 제어 응답이 같은 장부를 봅니다. `inspection.shown_photo`와 `_answered_region`도 판정 직후 사진에서 열린 행을 확인합니다. `_before_commit`은 즉시 옮기지 못했을 때 같은 기준으로 해당 사진을 읽고 같은 그림의 다른 사본 경고도 보존합니다. `review_queue`와 `drift_watch`가 전달하고 `line_inference`와 `drift`가 쓰는 문구는 그 쓰기 결과를 따릅니다. 수신처 경고는 그대로입니다.
- `operations_status`와 `_copies_of_stopped`는 장부 버전을 확인한 목록의 최고 우선순위를 받습니다. 장부를 잃어 `left_by_receipts`만 읽을 때는 사본 기록으로 재시도하는 건만 있으므로 모두 재시도 경고입니다.
- `test_a_pass_withdrawn_after_the_release_is_shown_until_a_person_records_the_removal`은 실제 파일과 함께 직접 제거 기록 전후의 사진·검사·운영 현황을 봅니다. `test_an_open_copy_warns_on_the_photo_and_inspection_until_settled`는 실제 검사에서 합격을 거둔 뒤 마지막 관찰을 장부에 넣어 미확인, 미발견 다섯 경우, 발견 후 직접 제거와 이동을 확인합니다. 나머지 사례는 여러 쪽·사진 한 장의 여러 사본·동시 쓰기·이탈과 확인 기록을 대조합니다. WP5는 합격 이동 직후 `place=합격`, 철회 시간 초과 뒤 `place=null`입니다. 두 시점 모두 디스크의 파일은 합격 폴더에 있고 두 수에 모두 들어갑니다.
- `f967d1cb2`에서 웹 대역과 `PassCopyNotice.test.tsx`의 입력에 필수 필드를 채웠습니다. 경고를 읽는 화면과 판독 사례는 그대로입니다.

### 고객 사용 과정 비교

`scripts/acceptance/customer_api.py`의 사용 순서를 코드로 확인했습니다. 아래 모든 단계에서 새로 경고할 사진이나 검사는 없고 `inPassFolder`도 달라지지 않습니다. `copies_told`와 `UNLISTED`는 그 수 0과 행의 거짓도 요구합니다.

| 단계 | 사본 상태와 비교 |
|---|---|
| 첫 설치·오프라인 설치, 갱신과 복귀 | `small`, `check_small`은 사진 8장의 판정만 비교하며 판정별 사본을 만들지 않습니다. |
| 이전 버전 작업·저장·백업, 전환 중단 | `work`에서 판정과 취소가 끝난 뒤 6장을 복사합니다. `sorting`에서는 합격 폴더를 쓰지 않습니다. 중단 시험은 이 작업을 고정합니다. |
| 갱신·비교 | 이전 버전의 사본과 사진을 연결할 기록이 없어 `unlisted` 한 행입니다. `ADDED`의 `copies_told`와 `UNLISTED`가 해당 폴더와 함께 `warnsPhoto=0`, 행의 `false`를 확인합니다. `copy_warned`는 종전과 같이 실제 파일과 당시 사진을 대조합니다. |
| 계속 작업·재백업 | `work(again=True)`에서 `set_aside_unlisted_pass`가 먼저 파일을 재검으로 옮깁니다. 그 뒤 같은 그림을 불합격으로 판정합니다. `verify_passes`에서 남은 합격 사본이 없는지 확인합니다. |
| 이전 버전 복귀·재갱신, 복원 두 번, 제거·재설치 | 복귀는 이전 버전의 응답입니다. 복원은 출력 폴더가 열리지 않은 상태입니다. `between`은 직접 옮긴 파일을 반영합니다. 재설치 때는 보존한 응답을 다시 대조합니다. |

### 추가 지시 전 개발 서버 확인

| 개발 서버 `mvr` 실행 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| `ea15d49c1a` 아홉 번째 수정의 14개 파일과 `test_released_folder_copies_2026_12_22` 전체, 시작 부하 31.68 | 492 | 0 | 3 | 0 |
| `f967d1cb28`의 `test_acceptance_guards_2026_12_30` 전체, 시작 부하 35.41 | 852 | 0 | 0 | 0 |
| 합계 | 1,344 | 0 | 3 | 0 |

예상 실패는 `test_crosscheck_longlocks_third_2026_12_31`의 기존 LL16 두 건과 LL17 한 건입니다. 두 쪽 사이에 목록이 바뀌어도 오프셋을 보정하는 기능은 추가하지 않았습니다.

두 타입 파일을 생성해 가져왔습니다. 개발 서버에서 처음에 `python` 명령이 없어 지정된 인터프리터를 사용했습니다. 첫 웹 타입 검사에서 필수 필드가 빠진 대역과 시험 입력 두 파일에 진단 25건이 나왔습니다. 두 파일을 고친 뒤 타입 생성기의 `--check` 두 건과 `web`의 `npm run typecheck`가 통과했습니다.

### 일곱 번째 판독 사례 변경 내역

`backend/tests/test_crosscheck_openmarks_seventh_2026_12_31.py`에서 기존 304·315행의 OM44, 326행의 OM48(두 입력) 예상 실패 표시를 제거했습니다. 그 외에는 조정자가 허용한 아래 세 곳만 고쳤습니다. 행 번호는 `bf93ef6719`에서 `ff784d866f`로 바뀐 위치입니다.

| 사례 | 이전 | 변경 후 |
|---|---|---|
| `test_every_state_is_marked_and_counted_alike` | 278행. 경고를 받은 사진 집합이 `set(marked)`와 같다고 했습니다. | 278~282행. `warned = [row["photoId"] for row in rows if row["warnsPhoto"]]`로 모읍니다. 모든 `inPassFolder` 행이 경고 대상이고 이 입력에는 `set(warned) - set(marked)`도 있습니다. `len(warned) == page["warnsPhoto"]`와 경고 사진 집합 `== set(warned)`를 확인합니다. 274행의 기존 집계 확인은 그대로입니다. |
| `test_a_page_is_of_one_version_or_there_is_none` | 282행. 쓰기를 끼운 위치는 `select count(*) from mes.live_copy_returns q join`, `union all select f.run,f.pid`였습니다. | 286행. 실제로 따로 실행되는 집계 `select shown,count(*),sum(in_pass_folder)`와 목록 `publication, finding limit ? offset ?`로 옮겼습니다. 두 위치 각각 1·2·3·9회 쓰기의 실행 횟수와 결과를 확인하는 여덟 사례의 단언은 그대로입니다. |
| `test_the_first_answer_names_a_file_in_the_pass_folder` | 335~336행. `first["next"]`가 있으면 둘째 쪽이 `[(99, state)]`여야 했습니다. 마지막 단언과 양립할 수 없었습니다. | 336~337행. 두 쪽의 사진 번호와 상태를 합쳐 정렬한 `both`가 `[(pid, live_copies.MISSING) for pid in range(1, 21)] + [(99, state)]`와 같은지 확인합니다. 두 입력 모두 99번이 첫 쪽에 있어야 한다는 마지막 단언은 그대로입니다. |

`bf93ef6719`의 개발 서버에서 표시를 무시하고 네 건만 실행했을 때 시작 부하는 31.68이었습니다. 통과 0건, 실패 4건, 예상 실패 0건, 건너뜀 0건, 선택 제외 42건입니다. 앞 두 건은 합격 폴더 수에서 빠졌고 뒤 두 건은 99번이 첫 쪽에 없었습니다.

- `backend/tests/test_crosscheck_openmarks_seventh_2026_12_31.py::test_an_unconfirmed_folder_counts`
- `backend/tests/test_crosscheck_openmarks_seventh_2026_12_31.py::test_a_released_folder_with_the_file_in_it_counts[released]`
- `backend/tests/test_crosscheck_openmarks_seventh_2026_12_31.py::test_the_first_answer_names_a_file_in_the_pass_folder[waiting]`
- `backend/tests/test_crosscheck_openmarks_seventh_2026_12_31.py::test_the_first_answer_names_a_file_in_the_pass_folder[released]`

### 추가 지시 후 개발 서버 확인

| 개발 서버 `mvr` 실행, 검사한 커밋 `ff784d866f` | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| 아홉 번째 수정의 14개 파일과 일곱 번째 판독 파일 전체, 시작 부하 21.98 | 511 | 1 | 10 | 0 |
| `test_released_folder_copies_2026_12_22` 19건과 `test_acceptance_guards_2026_12_30` 852건, 시작 부하 20.19 | 871 | 0 | 0 | 0 |
| 위 17개 파일 합계 | 1,382 | 1 | 10 | 0 |
| 별도 재실행 `test_every_test_has_a_lane_2026_12_30` 전체, `-p no:mv_free_apps`, 시작 부하 20.58 | 21 | 1 | 0 | 0 |

일곱 번째 판독 파일은 39건이 통과했습니다. OM44와 OM48 네 건, 쓰기를 끼운 여덟 건도 모두 통과했습니다. 99번은 두 경우 모두 첫 쪽에 나오며 두 쪽에 걸쳐 21건이 한 번씩 나옵니다. 남은 예상 실패는 이 파일의 OM41·42·43·45(두 건)·46·47과 기존 LL16(두 건)·LL17입니다. `test_copy_waiting_receipt`는 48건 모두 통과했습니다.

실패한 `backend/tests/test_every_test_has_a_lane_2026_12_30.py::test_every_test_runs_in_some_lane`은 플러그인을 끄고 재실행해도 결과가 같았습니다. 합친 기준 커밋 `976e7f3d98`에 있는 `backend/tests/test_crosscheck_life_2026_12_30.py::test_r808_earlier_copy`의 2123~2124행에서 환경에 있을 때만 복사하는 `LD_LIBRARY_PATH`를 검사 도구가 요구 사항으로 잡았습니다. 조정자에게 알렸으며 이 두 파일은 수정하지 않았습니다.

마지막 개발 서버 실행(시작 부하 18.60)에서 `generate_api_types.py`와 `generate_web_api_types.py`를 다시 실행했습니다. 두 `--check`와 `web`의 `npm run typecheck`가 통과했고 가져온 생성 파일은 커밋과 같았습니다. 백엔드 전체, 호스팅 고객 사용 과정, 웹 단위 시험과 브라우저는 실행하지 않았습니다. 웹 판독 WP1~WP4의 예상 실패 표시와 화면의 표시 유지·해제 처리는 화면 담당자에게 남겼습니다. 개발 서버에서 동시에 실행한 pytest 프로세스는 최대 네 개였습니다. 작업 경로와 임시 경로의 프로세스를 확인했을 때 확인용 셸만 남아 있었습니다. 셸이 끝난 뒤 `mvr --drop`으로 두 경로를 정리했습니다.

## 열한 번째 수정 · 승인할 수 없는 프로젝트와 운영 현황의 건수

기준은 `57323a1edd`입니다. 첫 수정은 `1c4db4c69a`입니다. `30b321a3e2`에서 사전 점검과 복귀 안내도 같은 이름 표시 함수를 쓰도록 했고, `c6216ed4d1`에서 OM42의 두 경우를 나누었습니다. 이후 `f349506dcb`를 병합했습니다(`520bda5f22`).

| 항목 | 변경과 확인 |
| --- | --- |
| OM41·46·47 | `data_names.web_manifest`와 `project_info`를 백업과 대조가 함께 사용합니다. 백업 대상의 프로젝트 정보 파일이 없거나 읽히지 않거나 번호가 유효하지 않으면 서비스 중지 전에 폴더와 복구 방법을 알립니다. `upgrade_comparison.approval_problem`은 중복을 먼저 알립니다. 이 문제가 남은 동안 이전 보고서도 승인할 수 없습니다. `deploy/upgrade`의 `blocked_help`는 대조 도구가 4로 끝날 때만 승인 명령을 안내합니다. `missing`에서 발견해도 5로 끝나면 승인 안내가 없습니다. |
| OM42 | `finish`가 보고서 번호를 이번 실행의 임시 폴더에 남깁니다. `tool_note`가 종료 코드 대신 그 번호를 사용하므로 중복을 발견해 5로 끝나도 되돌린 보고서에는 `returned`가 남습니다. 사용 중이라 보고서가 없으면 이전 실행을 건드리지 않습니다. 전환을 확인하기 전에는 `stopped`(전환하지 않았습니다.)입니다. `test_every_upgrade_ending_names_its_outcome_on_its_own_report`에서 이 값과 `opened`, `returned`, `kept`, `return_failed`, `returned_by_person`을 파일과 카드 응답에서 읽었습니다. |
| OM43 | `shown_name`은 줄바꿈, 제어 문자, 줄·문단 구분 문자를 각각 `�`로 표시합니다. 파일을 찾는 경로와 저장한 원래 이름은 그대로입니다. 예전 보고서도 읽을 때 적용하며, 띄어쓰기와 결합 문자는 보존합니다. |
| OM45 | `live_copies.issues`에서 쓰던 검사를 `decision_records.consistent_read`로 옮겨 `carried.waiting`, `returned`, `single_passes`에서도 씁니다. 같은 연결에서 읽기 전후의 `mes.data_version`이 세 번 모두 바뀌면 503 `record_file_in_use`로 답합니다. 쓰기를 막는 장기 거래는 열지 않습니다. 되돌린 판정은 목록과 같은 `carry_returned`에서 삭제된 검사를 제외하고 쪽 제한 전에 검사 번호와 사진 번호의 쌍을 셉니다. 같은 사진이 두 번 되돌아와도 한 장입니다. 종전의 누적 사건 수는 그대로 두고 응답에 쓰지 않습니다. |
| OM36 | `docs/deploy.md`에 승인의 기준은 표시한 기록 번호와 건수이며 같은 번호의 내용을 바꿔도 구별하지 않는다고 명시했습니다. |

고객 사용 과정의 `customer_api.py`는 `/server/upgrade-comparisons`나 승인 명령 출력을 대조하지 않습니다. 3455~3460행의 `ADDED`는 운영 현황의 위 세 항목이 모두 비어 있는 경로를 확인합니다. 이 경로에 추가된 필드나 상태가 없어 비교 규칙은 그대로입니다.

### 일곱 번째 판독 사례의 변경

`test_crosscheck_openmarks_seventh_2026_12_31.py`에서 130(OM47), 147(OM41), 158(OM42), 190(OM43), 214(OM46), 385·395(OM45)행의 예상 실패 표시와 더 이상 쓰지 않는 24~27행의 표시 함수를 제거했습니다. OM41·43·45의 검증은 그대로입니다. 다음은 승인이나 서비스 중지를 전제로 하던 부분의 변경입니다.

| 기존 행과 조건 | 변경 행과 조건 | 이유 |
| --- | --- | --- |
| 88~105행, 손상된 정보 파일 다섯 가지에서 `check == 1`, 대조 누락 4, 승인 200, 재시도 0 | 83~97행, 사전 점검과 누락 모두 5, 폴더와 사유 표시, 현재·이전 보고서 모두 승인 409, 승인 파일 없음 | 백업이 거부할 상태에서 승인할 수 없습니다. 파일을 복원하면 중복으로 차단하는 검증도 유지했습니다. |
| 108~110행, 정보 파일을 지운 사본에서 진행 0 | 100~103행, 중지 5, 승인 불가 | 웹 프로젝트의 상태 파일이 남아 있어 백업이 정보 파일을 요구합니다. |
| 131~144행, 중지 4, 승인 뒤 다시 멈추고 이전 서비스 시작 | 123~138행, 두 번 모두 5, 승인 저장 거절, 시작 기록 한 번, 기존 버전 정상, 두 번 모두 승인 명령 없음 | 처음부터 서비스가 계속 실행되므로 다시 시작할 이유가 없습니다. |
| 159~175행, 전환 뒤 프로젝트를 통째로 복사하고 자동 복귀와 `returned` 확인 | 152~181행, 번호만 중복되면 기존 복귀 검증과 `returned` 유지, 전체 사본이면 `kept`와 사본 보존 확인 | 백업 이후 생긴 새 프로젝트를 지우지 않는 R808 보호가 적용됩니다. 두 경우 모두 중복 보고, 종료 5, 승인 안내 없음도 확인합니다. |
| 215~222행, 숫자 번호에서 대조 4와 승인 200을 거친 뒤 재시도 | 219~226행, 두 번 모두 점검 5, 승인 409, 파일명과 폴더 표시, 승인 파일 없음 | 승인을 저장하기 전에 거절합니다. |
| 225~231행, 백업에서 1, 보고서 없음 | 229~236행, 사전 점검 5, 같은 사유와 복구 대상, 보고서에 `stopped`, 서비스 중지 없음 | 백업까지 기다리지 않고 같은 검증을 먼저 수행합니다. |

### R825 · 사본 이동 시험

개발 서버에서 `c3a5ef77c8`의 `test_copy_moves_2026_12_24.py` 전체를 실행했습니다(시작 부하 35.86). 통과 159, 실패 9, 예상 실패와 건너뜀은 각각 0입니다. 실패한 사례는 다음과 같습니다.

```text
backend/tests/test_copy_moves_2026_12_24.py::test_a_reject_is_named_in_the_pass_folder_while_another_file_lies_there[another-watch]
backend/tests/test_copy_moves_2026_12_24.py::test_only_the_foreign_finding_can_be_acknowledged_while_the_original_folder_is_away[watch]
backend/tests/test_copy_moves_2026_12_24.py::test_a_stop_while_the_pass_folder_does_not_answer[watch-a person rejects the photo-\ubd88\ud569\uaca9]
backend/tests/test_copy_moves_2026_12_24.py::test_what_leaves_by_its_receipt_is_recorded_at_its_new_place[True-watch]
backend/tests/test_copy_moves_2026_12_24.py::test_only_the_foreign_finding_can_be_acknowledged_while_the_original_folder_is_away[sorted]
backend/tests/test_copy_moves_2026_12_24.py::test_a_reject_is_named_in_the_pass_folder_while_another_file_lies_there[another-sorted]
backend/tests/test_copy_moves_2026_12_24.py::test_a_stop_while_the_pass_folder_does_not_answer[sorted-a person rejects the photo-\ubd88\ud569\uaca9]
backend/tests/test_copy_moves_2026_12_24.py::test_a_free_name_given_after_the_time_limit_is_kept
backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_an_older_ledger_has_in_the_pass_folder_does_not_go_back_by_itself[sorted]
```

첫 부모를 따라 `59b23070a4` 이후의 병합을 반씩 좁혔습니다. 위 목록의 1·3·5·4번째 사례 순서로 각각 행 순서, 현재 위치, 복사 요청, 감시 대기를 보았습니다. 처음 두 중간 지점에서는 pytest가 순서를 정했고 19번째 지점부터는 임시 수집 훅으로 이 순서를 고정했습니다. 아래 모든 행에서 예상 실패와 건너뜀은 각각 0입니다.

| 개발 서버 mvr · 시작 부하 | 통과 | 실패 | 관찰 |
| --- | ---: | ---: | --- |
| 12 `030fbc5821` 23.81, 18 `7e05f96fe0` 28.82, 19 `8367d96d5d` 27.34, 20 `de3b002e12` 29.78 | 각 4 | 각 0 | 네 종류 모두 통과 |
| 21 `df12ac9184` 27.38, `-p no:mv_free_apps`, 순서 지정 전 | 1 | 3 | 4번 통과 뒤 3번 위치 실패, 1번 감시 대기 만료, 5번 503 |
| 같은 병합 30.90, 순서 고정 | 0 | 4 | 1번 순서, 3번 위치, 5번 503 `copy_folder_no_answer`(대역에서 응답 코드만 출력), 4번 대기 만료 |
| 같은 병합 34.43, 순서 고정, 시험에서 정리만 보장 | 1 | 3 | 4번 통과. 5번도 복사가 끝나 1번과 같은 순서 검증까지 도달. 3번은 기존 위치 검증에서 실패 |

네 종류 모두 열 번째 수정의 병합 `df12ac9184`에서 시작했습니다. 앞의 두 가지는 의도한 표시 변경입니다. 세 번째와 네 번째는 위치 검증이 실패할 때 시험용 이동 스레드가 60초 동안 `sorted`를 붙잡은 결과입니다. `live_copies._in_time`은 그 이름으로 앞선 스레드가 살아 있으면 시간 초과로 답합니다. 직접 복사는 503을 받고 감시는 첫 사본을 기다리므로 어느 사례가 뒤에 오느냐에 따라 실패 목록이 달라집니다. 이 병합에는 이후 `9c920d7ed5`의 별도 오류 Y19가 없습니다. Y19를 고친 기준에서 마지막 확인을 했습니다.

`5a9b652ec946`은 시험만 고쳤습니다.

| 기존 행 | 변경 행 | 남긴 검증 |
| --- | --- | --- |
| 711·806행 `foreign, item = items(floor)` | 711·808행 `item, foreign = items(floor)` | 회수 대기 사본이 먼저입니다. 두 행의 상태, 폴더 변경, 다른 파일의 내용과 확인 권한은 그대로 검증하며, 사본의 두 표시와 검사의 `WITHDRAW_WARNING`도 확인합니다. |
| 1092행 `("waiting", REVIEW, PASS if ends != REJECT else REJECT)` | 1097~1102행, 거부 시 `("waiting", None, REJECT)`, 그 외 `("waiting", REVIEW, PASS)` | 이전 영수증과 원장의 재검 위치는 그대로 확인합니다. 현재 위치가 불명이어도 두 표시와 검사의 출하 금지 문구가 있어야 합니다. |
| 1102~1105행, 검증을 통과해야 대기 해제 | 1112~1117행, `finally`에서 해제와 스레드 종료 대기 | 재시작 뒤 실제 사본의 위치와 내용 검증을 유지했습니다. |

앞 세 차례에 지정된 좁은 목록은 `live_copies.issues`를 직접 쓴 파일 위주였습니다. 이 파일은 14행에서 `live_copies as live`로 가져와 667행에서 `live.issues`를 부르고, 다른 곳은 운영 현황을 거칩니다. 앞으로 이 모듈의 기본 실행 목록은 `git grep -l live_copies -- 'backend/tests/test_*.py' 'integrations/tests/test_*.py'` 전체입니다. 기준 `f349506dcb`에서 82개, 이후 `6f0ef1baf9`에서 85개입니다. 두 사본 파일은 매번 포함하며 목록을 조정자에게 전달했습니다. 이번에는 지정한 파일과 추가한 사본 이동 시험을 실행했습니다.

추가된 `test_copy_folders_follow_2026_12_23.py`도 같은 원인이었습니다. 여섯 변형을 소스 순서로 실행한 결과, 개발 서버 `de3b002e12`(시작 부하 25.71)는 6건 모두 통과했고 바로 다음 `df12ac9184`(25.04)는 2건 통과, 4건 실패했습니다. 두 실행 모두 예상 실패와 건너뜀은 0입니다. NG 검증이 실패해 다음 검사도 같은 이름의 폴더에서 대기했습니다. `865a66ab92`에서 기존 537행의 `("waiting", REVIEW, expected)`를 538~542행에서 NG일 때만 `("waiting", None, REJECT)`로 바꾸고 출하 금지 경고를 확인합니다. 기존 538행의 해제는 543~544행의 `finally`에서 실행합니다. 해제 뒤 실제 위치와 목록에서 사라지는지 확인하는 검증은 그대로입니다.

```text
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again[the folder-NG-\ubd88\ud569\uaca9]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again[the folder-None-\uc7ac\uac80]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again[the rename-NG-\ubd88\ud569\uaca9]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again[the rename-None-\uc7ac\uac80]
```

### 실행 내역

개발 서버 `mvr`에서 한 번에 최대 네 프로세스를 사용했습니다. 아래 건수는 재실행과 앞선 실패를 섞지 않았습니다.

- `1c4db4c69a`(시작 부하 29.57)의 판독 1~7차와 `test_upgrade_return_2026_12_22`, `test_upgrade_comparison`, `test_copy_waiting_receipt`, `test_upgrade_record_busy`, `test_held_score_recount`, `test_team_data_start`, `test_acceptance_guards_2026_12_30`, `test_crosscheck_upgrade_merge_2026_12_28`에서 통과 1,479, 실패 4, 예상 실패 1(OM38), 건너뜀 0이었습니다. `30b321a3e2`에서 아래 네 건만 `-p no:mv_free_apps`로 다시 실행해도 같았습니다(시작 부하 33.43, 실패 4, 나머지 0). 첫 건은 위의 OM42입니다. 나머지 세 건은 `826c28ee05`의 복귀 전 재확인 때문에 `retry, = made.asked`에 두 건이 와서 실패했습니다. 담당 범위 밖이라 조정자에게 알리고 변경하지 않았습니다.

```text
backend/tests/test_crosscheck_openmarks_seventh_2026_12_31.py::test_a_duplicate_found_after_the_switch_returns_and_its_report_says_so
backend/tests/test_crosscheck_upgrade_merge_2026_12_28.py::test_f4_interrupted_return_records_new_place_before_receipt[after_record]
backend/tests/test_crosscheck_upgrade_merge_2026_12_28.py::test_f4_interrupted_return_records_new_place_before_receipt[before_record]
backend/tests/test_crosscheck_upgrade_merge_2026_12_28.py::test_f4_interrupted_return_records_new_place_before_receipt[after_receipt]
```

- `5a9b652ec946`(시작 부하 34.80)에서 판독 1~7차, `test_copy_moves_2026_12_24`, `test_upgrade_comparison`, `test_copy_waiting_receipt`, `test_upgrade_record_busy`, `test_held_score_recount`, `test_team_data_start`, `test_acceptance_guards_2026_12_30`, `test_crosscheck_longlocks_2026_12_30`을 실행했습니다. 통과 1,667(사본 이동 168, 7차 판독 47 포함), 실패 0, 예상 실패 1(OM38), 건너뜀 0입니다. 프로세스 종료 중 `carried._compare`가 작업을 제출하려다 `RuntimeError: cannot schedule new futures after shutdown`을 한 번 기록했습니다. 이 경로는 수정하지 않았습니다.
- `865a66ab9241`(시작 부하 34.66)에서 `test_copy_folders_follow_2026_12_23`, `test_upgrade_changes_2026_12_23`, `test_install_guards`, `test_every_test_has_a_lane_2026_12_30`, `test_repository_checks`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`, `test_site_time_guard`, `test_carried_decisions`, `test_backup_restore_review_2026_12_22`, `test_upgrade_report_words_2026_12_30`, `test_team_restore_photos`, `test_team_restore_decisions`, `test_team_restore_receipts`를 실행했습니다. 통과 650(사본 추적 168 포함), 실패·예상 실패·건너뜀 모두 0입니다.

### 여덟 번째 판독 추가분

`6f0ef1baf9`를 병합한 `dc0044b16d`에서 시작했습니다. `cc796754dd`에서 판독 파일의 92, 122, 134, 146, 199~200, 249, 284행에서 여덟 경우의 예상 실패 표시만 지웠습니다. 검증 내용은 바꾸지 않았습니다.

| 항목 | 달라진 점 |
| --- | --- |
| OM49 | 대체 파일의 발견 기록과 같은 검사·사진·발행 건의 원본이 `gone/replaced`인 경우에만 그 행이 부품 확인을 요청합니다. 원본도 옆에서 찾았으면 알리지 않습니다. 행을 중복해 만들지 않으며 조치를 기록하면 경고가 끝납니다. |
| OM50 | 원래 합격 폴더에서 파일을 다시 발견하면 일괄 이동 계획이나 개별 이동에서 `_reappeared`가 과거의 부재 확인을 해제합니다. 이동할 수 없으면 대기 중으로 두고 두 수에 포함해 재시도를 알립니다. |
| OM51 | 이전에 옮긴 곳을 찾는 데 필요한 `not_flushed:`는 새 합격 폴더 이동을 시작할 때 `entering=1`과 함께 지웁니다. 새 이동 도중 불합격 판정이 내려지면 제한 시간이 지나기 전에도 경고합니다. |
| OM52 | 예전 사본 목록이 없어도 합격 폴더를 떠났다는 확인이 없는 회수 대기 행은 두 수에 포함합니다. |
| OM53 | 지침에 따라 프로젝트 보류만으로는 개별 부품을 거둔 것으로 보지 않습니다. 자동 합격 잠금을 풀기 전에는 보류 안내에 합격 폴더에 남았을 수 있는 사본 수를 한 문장으로 표시해야 합니다. 표시를 유지했습니다. |
| OM54 | 미발견 기록은 보존하되 목적지를 새 판정으로 갱신합니다. 목적지가 합격인 미발견·등록 해제·위치 미확인 행에는 합격이 아니라는 문구가 없습니다. |
| OM55 | 한 줄로 고칠 수 없어 표시를 유지했습니다. `review_queue.review_settings`의 요청과 응답은 같은 `Settings`이며 요청 필드를 그대로 저장합니다. 경고 전달에는 응답 모델 분리와 `second_check_raise.follow` 뒤의 경고 수집이 필요합니다. 뒤이어 읽는 화면에는 경고가 나옵니다. |
| OM56 | `Runtime.compact`가 서버의 고정 문구 세 가지와 `passCopyIssues`의 `inPassFolder`, `warnsPhoto`를 보존합니다. 경로와 임의 문구는 보내지 않습니다. 호스팅 도우미 검사는 조정자가 실행합니다. |
| WP20 | `9e80f934e`에서 `_COPY_ROWS`가 미발견 행의 `NO_PASS_FOLDER` 여부를 한 번 계산합니다. `passFolderMissing`은 해당 행에서만 참·거짓으로 표시하고 전체 수는 쪽과 무관하게 합산합니다. 영수증만 읽는 경우에는 0입니다. `customer_api.ADDED`의 `copies_told`는 대조 단계의 유일한 미등록 사본에 대해 합계 0, 행에는 키 없음만 허용합니다. 다른 프로젝트나 복원에서는 목록이 없습니다. 새 행 상태나 사유는 없습니다. |

개발 서버의 판독 8차 원본에 `--runxfail`을 적용한 결과는 시작 부하 21.30, 통과 6, 실패 10, 예상 실패·건너뜀 0이었습니다. 실패한 경우는 아래와 같습니다.

```text
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_an_unclear_copy_of_a_held_pass_warns
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_a_file_that_came_back_warns_although_its_absence_was_recorded
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_a_pass_whose_file_was_exchanged_warns_after_its_reject[watch]
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_a_photo_that_passes_again_is_not_called_no_pass
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_a_pass_whose_file_was_exchanged_warns_after_its_reject[sorted]
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_a_reject_warns_while_the_file_may_have_entered_the_pass_folder
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_a_file_that_came_back_is_counted
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_a_waiting_copy_of_an_earlier_version_is_counted[True]
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_the_assistant_is_given_the_sentence
backend/tests/test_crosscheck_openmarks_eighth_2027_01_01.py::test_the_setting_that_takes_passes_back_answers_with_the_warning
```

첫 수정안에서 이전 이동 정보를 판정 시점에 지워 OM51의 사본을 찾지 못했습니다. 개발 서버에서 같은 옵션으로 판독 파일과 `test_copy_waiting_receipt`를 함께 실행했습니다(시작 부하 22.39). 통과 67, 실패 3(위 목록 중 OM51·53·55), 예상 실패·건너뜀 0이었습니다. 지우는 시점을 바꾼 뒤 `-p no:mv_free_apps --runxfail`로 OM51과 종전의 두 경과 시점 검사 두 건 모두 통과했습니다(시작 부하 13.00, 통과 3, 나머지 0). 종전 시점 검증은 처음에 합격, 시간 초과 뒤 위치 불명으로 유지했습니다.

### 최종 확인 · `9e80f934e6d9`

두 번의 개발 서버 `mvr` 실행에서 아래 28개 파일을 통째로 확인했습니다. 앞의 진단·재실행은 합산하지 않았습니다.

| 시작 부하 | 범위 | 통과 | 실패 | 예상 실패 | 건너뜀 |
| --- | --- | ---: | ---: | ---: | ---: |
| 14.39 | 판독 1~8차, `test_copy_moves_2026_12_24`, `test_copy_folders_follow_2026_12_23`, `test_copy_waiting_receipt`, `test_released_folder_copies_2026_12_22`, `test_acceptance_guards_2026_12_30`, `test_upgrade_comparison`, `test_join_repaired_copies_2026_12_24` | 1,756 | 0 | 3 | 0 |
| 21.57 | 위의 상시 검사 8개(`test_upgrade_changes_2026_12_23`부터 `test_site_time_guard`까지), `test_assistant_comparison_preview`, `test_assistant_decision_preview`, `test_copy_notices_are_told_2026_12_25`, `test_ended_copies_leave_first_2026_12_25`, `test_crosscheck_longlocks_third_2026_12_31` | 470 | 0 | 3 | 0 |
| 합계 | | 2,226 | 0 | 6 | 0 |

사본 이동과 추적은 각각 168건 모두 통과했습니다. 판독 7차는 47건 모두 통과했고 8차는 14건 통과, 예상 실패 2건입니다. 예상 실패는 OM38(같아 보이는 번호), OM53, OM55, LL16 두 건(이전 기록을 동시에 여는 경우), LL17(쪽 사이에 행이 줄어드는 경우)입니다.

개발 서버에서 두 형식 생성기와 각각의 `--check`를 실행했습니다(첫 변경 시 시작 부하 28.67, WP20 추가 후 13.91). 모두 통과했습니다. WP20의 두 형식은 각각 `passFolderMissing?: boolean`, `passFolderMissing?: number`입니다. 행은 미발견일 때만 키를 내보내며 합계는 항상 보냅니다.

웹 검사도 개발 서버에서 실행했습니다. 새 작업 폴더에 의존성이 없어서 첫 실행(시작 부하 28.46)은 `tsc`를 찾지 못했습니다. `npm ci` 뒤(26.63) 형식 검사와 ESLint는 통과했고 `npm run lint` 중 Prettier만 실패했습니다. 유일한 지적은 `web/src/screens/access/homeLoadSecond.test.tsx`의 서식입니다. `d6eddb7e21`의 파일로 기준 `6f0ef1baf9`와 같아 조정자에게 알리고 변경하지 않았습니다. 바꾼 두 웹 파일의 서식과 `UpgradeComparisonCard.test.tsx`를 따로 확인했습니다(20.37). 서식 통과, 단위 시험 통과 28, 실패·예상 실패·건너뜀 모두 0입니다. 서버 렌더링의 `useLayoutEffect` 경고가 출력됐습니다.

백엔드 전체, 사본 모듈을 참조하는 85개 전체, 웹 단위 시험 전체, 브라우저와 화면 캡처, GPU, 실제 서비스 등록, 호스팅 고객 사용 과정과 도우미 검사는 실행하지 않았습니다. 이전 버전의 카드가 새로운 `stopped` 값을 읽는지는 확인하지 않았습니다. 현행 카드에서는 기존 ‘전환하지 않았습니다.’ 문구를 사용합니다. 개발 서버의 작업·임시 경로를 확인했을 때 확인용 셸만 남아 있었습니다. 셸이 끝난 뒤 `mvr --drop`으로 두 경로를 정리했습니다.

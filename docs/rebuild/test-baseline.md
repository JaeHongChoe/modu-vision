# Linux 백엔드 전체 회귀 기준선

변경 전 커밋 `0606a531`에서 최초 단일 프로세스 실행은 **5,297건 수집, 5,139 통과, 120 실패, 2 준비 오류, 36 건너뜀, 3,427.70초**였다. 당시 새 체크아웃에는 루트 Node 패키지가 없었다. 수정 후 수집 수가 3건 줄었다. 원격 제안 생성 3건을 과거 결과 조회·변조 거부 1건으로 대체했고, 삭제된 비공개 재현 모듈을 불러오던 1건을 제거했다.

## 최종 결과

시험 대상 커밋은 `ee4303bf`이다. 테스트 이름별 JUnit 결과를 대조해 두 번 모두 같은 5,294건에서 같은 결과가 나왔음을 확인했다.

| 실행 | 전체 경과 | 통과 | 조건부 건너뜀 | 예상 실패 | 예상 밖 실패·오류 |
|---|---:|---:|---:|---:|---:|
| 1회 | 9분 29초 (568.96초) | 5,250 | 35 | 9 | 0 |
| 2회 | 9분 8초 (547.85초) | 5,250 | 35 | 9 | 0 |

경과는 첫 샤드의 pytest 세션 시작부터 마지막 샤드 종료까지다. 패키지 설치와 체크아웃 동기화 시간은 제외했다. 최초 단일 프로세스 실행과 최종 샤드 실행은 코드와 캐시 상태가 달라 성능 개선율로 비교할 수 없다.

| 샤드 | 모듈 수 | 테스트 수 | 1회 시간 | 2회 시간 |
|---:|---:|---:|---:|---:|
| 0 | 48 | 653 | 9분 25초 | 9분 8초 |
| 1 | 47 | 525 | 6분 0초 | 5분 50초 |
| 2 | 47 | 743 | 8분 12초 | 8분 3초 |
| 3 | 47 | 846 | 9분 29초 | 9분 0초 |
| 4 | 47 | 735 | 8분 17초 | 8분 6초 |
| 5 | 47 | 651 | 7분 11초 | 6분 54초 |
| 6 | 47 | 419 | 9분 24초 | 8분 58초 |
| 7 | 47 | 722 | 4분 14초 | 4분 4초 |

## 실행 환경과 재현

Ubuntu 22.04 x86_64 개발 서버에서 저장소의 Linux CPU 잠금 파일로 구성한 Python 3.13 환경을 사용했다. 분류와 검출 실학습은 서버에 설정된 별도 CPU GetiTune 인터프리터를 사용한다. 서버 환경을 불러온 뒤 저장소 루트에서 실행한다. Mac에서는 작업 트리 안에서 `mvr '<서버 명령>'`으로 실행한다.

새 서버 체크아웃에는 루트 Node 패키지를 한 번 설치한다. 백엔드 테스트 중 네 건은 실제 TypeScript를 불러오고 한 건은 Playwright의 테스트 목록을 조회한다. 브라우저 바이너리는 이 조회에 필요하지 않다.

```bash
ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci --cache="$TMPDIR/npm-cache" --no-audit --no-fund
export CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
"$VISION_AI_PYTHON" -m pytest backend/tests -q --basetemp="$TMPDIR/pytest" --durations=30
```

pytest-xdist와 pytest-timeout은 설치되어 있지 않았다. Python 패키지를 추가하지 않았다. 전체 단일 프로세스 실행에는 테스트별 공통 시간 제한이 없으며 개별 테스트의 프로세스·스레드 대기 제한은 적용된다.

## 실패 원인과 처리

| 분류 | 실패 위치 | 근거와 조치 |
|---|---|---|
| 삭제된 기능 | `test_service_s1_02` 4건 | 회전 작업이 준비 단계에서 거부되어 원장 검증까지 도달하지 못했다. 검출 작업과 해당 작업의 설정으로 바꾸고 중복 제출, 충돌, 시도 횟수, 취소, 동시 제출 단언을 유지했다. |
| 삭제된 기능 | `compute_label_review`, `flow_workspace_upgrade`, `evaluation_metadata_callsite_scope` | 원격 라벨 제안 POST는 404, 선택한 SSH 프로필은 거부, 원격 공통 평가 함수는 삭제됐다. 과거 원격 결과 조회의 해시 확인, 로컬 장치별 흐름 비교, 현재 평가 아카이브의 메타데이터 격리는 유지했다. |
| 삭제된 기능 | `private_qa_fixtures`, `service_s0_08`, `service_s1_05`, `service_s6_07`, `studio_cli_integration` | 삭제된 원본 재현 모듈, 두 번째 conftest, 원격 큐 감시 스레드, 기여 가이드의 원격 디렉터리, 과거 CLI 경로 수 하한이 남아 있었다. 현행 격리 파일과 로컬 감시 스레드를 검증하고 CLI 전체 작업 집합을 실제 OpenAPI와 대조한다. |
| 기존 테스트 준비 오류 | `api_endpoints`, `automl_trainer`, `owned_comparison_fixture_snapshot`, `korean_condition_vlm` | 프로젝트 라벨 삭제에 원본과 수정 번호가 없어서 422, 이상검출 보정용 정상 검증 사진이 없어 학습 실패, 장치 선택 인수와 권한 판정의 scoped 인수를 테스트 대역이 받지 못해 TypeError가 발생했다. 실제 계약을 따르는 입력과 대역으로 수정했다. |
| 실행 환경 | `service_s1_01`, `source_ci_model_lanes` | 새 서버 체크아웃에 루트 Node 의존성이 없었다. 잠금 파일로 설치한 뒤 같은 검사를 실행했다. |
| 플랫폼·런타임 가정 | `service_s3_01_archive`, `service_text_encoding` | CP949 ZIP 테스트 작성기가 Python 3.13에서 UTF-8 플래그를 남겼다. CP949 항목에만 플래그를 명시적으로 지웠다. Linux에서 ASCII 로케일로 프로세스를 시작하면 한글 파일명 생성부터 실패한다. 자식 프로세스 시작 후 텍스트 로케일만 ASCII로 바꿔 실제 한글 경로와 비 UTF-8 기본 인코딩을 함께 검증했다. |
| 제품 결함 | `beginner_errors_korean`, `service_text_encoding` | SSH 거부 메시지에 다음 행동이 없었고 소스 검사에서 파일 및 파이프 인코딩 미지정 47곳을 찾았다. 학습·내보내기 안내와 각 호출을 수정했다. GetiTune 파일 변경은 JSON 읽기 3곳이다. |
| 제품 결함 | `local_training_process`, `service_score_contract` | 시작 확인 전에 자식이 죽으면 BrokenPipeError가 비정상 학습 실패로 처리됐다. 종료 감시기가 원래 상태를 기록하도록 했다. 파일 크기·수정 시각을 보존해 모델을 덮어쓰자 이전 임계값 8.0이 반환됐다. 선택한 파일에서 교정 규격을 읽어 새 임계값 0.1과 새 교정 ID를 확인했다. |
| 순서·경합 | `comparison_durable_jobs`·`comparison_compute_target` 뒤의 `local_location_recovery`·`local_project_assets` | 실행하지 않도록 보류한 비교 작업이 프로세스 전역 예약 집합에 남았다. 개별로 통과하던 폴더 복구가 비교 원장 테스트 직후 409 location_recovery_busy를 반환했다. 가짜 예약을 만드는 모듈에서 작업별 집합을 격리했다. |
| 순서·경합 | `local_location_recovery` 웹소켓 3건 | 다른 순서에서는 앞선 앱이 닫은 전역 텔레메트리 객체가 새 연결을 거부했다. 독립 테스트 앱마다 실제 TelemetryBroadcaster를 새로 제공하고 연결·철회 검증을 유지했다. |
| 순서·경합 | `local_training_process`, `service_s1_03`, `qa_regressions` | 복구 테스트가 색인보다 먼저 쓰는 폴더 내 저널을 기다렸다. 예약 해제 테스트는 해제 직전 커밋되는 원장 상태에서 대기를 끝냈다. 각각 복구 색인 공개와 fenced 해제 완료를 기다린다. 임베디드 학습 테스트는 시작 호출이 반환된 뒤에도 상태가 running이었고 다음 사례에서 409가 발생했다. 예약 DB를 사례별로 격리했다. 장치 정리만 2.5초 늦추자 2초 뒤 같은 running 단언 실패가 재현됐다. 잠금 검사에서는 전역 GC 대신 정리 호출을 기록하고 장치 모듈과 지연 정리 검사는 별도로 실행했다. 다른 전체 실행에서는 호출 자체도 1초를 넘겼다. 작업을 호출 반환까지 유지한 뒤 종료시키고, 시간 초과 시 호출 스택을 출력한다. 당시 호출 지연 위치와 GC 소요 시간은 측정하지 못했다. 1초 시작·2초 완료 한계와 상태 단언을 유지했다. |
| 순서·경합 | `service_s1_08` 마이그레이션 6건 | 원래 단일 프로세스에서 이전 장치 테스트의 정리가 중간에 실패한 뒤, 다음 사례의 설치 경로에 작업 원장이 생성되어 WAL·스냅샷 변경 검사가 거부했다. 과거 장치 정리 코드를 다시 넣어 장치 테스트 한 건과 마이그레이션 모듈을 연속 실행하니 4건 실패했고, 현행 정리 코드로 같은 27건이 통과했다. |
| 비결정적 학습 | `service_s6_07` CPU 데모 | 실제 학습이 끝났으나 시드가 없는 ResNet18 초기화로 독립 사진 16장의 정확도가 0.5였다. 기존 0.75 하한과 사진을 유지하고 데모 시작 시드 42를 지정했다. 별도 프로세스 3회에서 같은 검사를 통과했다. |
| 반복 실행 격리 | `service_text_encoding` 한글 라벨 시나리오 | 같은 체크아웃과 임시 경로에서 다시 실행하면 이전 실행이 상대 경로에 남긴 라벨을 먼저 읽었다. 자식 프로세스 전용 작업 디렉터리와 저장소에서 한글 파일명·라벨 단언을 그대로 반복 검증했다. |
| 제품 경합 | `model_lifecycle_evidence` | 증거 경로 밖에서 다른 프로세스가 형제 디렉터리를 만들면 상위 디렉터리의 수정 시각이 변해 정상 기록도 거부했다. 증거를 읽는 도중 형제 디렉터리를 만드는 사례를 검증했다. 외부 상위 경로에는 장치·아이노드·모드 검사를 적용하고 증거 루트와 파일은 기존 전체 속성과 해시로 검사한다. |
| 시간 의존 | `workflow_lifecycle` 장치 예약 갱신 | 60ms 짜리 예약을 만든 뒤 150ms 자는 검사가 전체 실행에서 다른 소유자에게 예약을 내줬다. 예약 시각을 단계별로 이동하고 실제 백그라운드 갱신이 SQLite에 기록될 때까지 기다려, 최초 만료 뒤에도 두 번째 소유자가 거절되고 예외 종료 후에는 획득하는지 확인했다. 실패 순간의 스레드 지연 원인은 관측하지 못했다. |
| 패키징 결함 | 기존 ONNX 내보내기 | 백엔드 잠금 파일에는 onnxruntime만 있다. 실제 torch.onnx.export가 onnx를 가져오다가 OnnxExporterError로 종료된다. 아래 예상 실패로 추적한다. |

<details>
<summary>최초 120개 실패와 2개 준비 오류의 모듈별 집계</summary>

| 테스트 모듈 (test_ 접두사 생략) | 실패 | 준비 오류 | 원인 |
|---|---:|---:|---|
| `api_endpoints` | 1 | 0 | 오래된 라벨 수정 입력 |
| `automl_trainer` | 1 | 0 | 정상 검증 자료 누락 |
| `beginner_errors_korean` | 2 | 0 | 거부 메시지 안내 누락 |
| `compute_label_review` | 3 | 0 | 원격 제안 생성 삭제 |
| `dino_anomaly_export` | 1 | 0 | ONNX 작성 패키지 누락 |
| `evaluation_metadata_callsite_scope` | 2 | 0 | 원격 평가 함수 삭제 |
| `evaluation_recovery` | 1 | 0 | ONNX 작성 패키지 누락 |
| `export_calibration_integrity` | 1 | 0 | ONNX 작성 패키지 누락 |
| `flow_workspace_upgrade` | 1 | 0 | 원격 장치 선택 삭제 |
| `korean_condition_vlm` | 4 | 0 | 권한 함수 대역의 인수 불일치 |
| `local_location_recovery` | 15 | 0 | 이전 비교 작업 예약 잔류 |
| `local_project_assets` | 51 | 0 | 이전 비교 작업 예약 잔류 |
| `local_training_process` | 3 | 0 | 자식 시작 파이프 종료 및 복구 색인 공개 경합 |
| `owned_comparison_fixture_snapshot` | 1 | 0 | 장치 선택 대역의 인수 불일치 |
| `private_qa_fixtures` | 1 | 0 | 비공개 재현 모듈 삭제 |
| `qa_regressions` | 2 | 0 | 학습 종료 시점과 전역 장치 정리 경합, 후속 예약 충돌 |
| `service_s0_08` | 1 | 0 | 삭제된 conftest 경로 |
| `service_s1_01` | 4 | 0 | 루트 Node 의존성 미설치 |
| `service_s1_02` | 2 | 2 | 회전 작업 삭제 |
| `service_s1_03` | 1 | 0 | 원장 상태와 예약 해제 간 경합 |
| `service_s1_05` | 2 | 0 | 원격 큐 감시기 삭제 |
| `service_s1_08` | 6 | 0 | 이전 테스트 정리 실패로 원장 잔류 |
| `service_s3_01_archive` | 1 | 0 | CP949 자료 생성기의 런타임 가정 |
| `service_s6_07` | 3 | 0 | 삭제된 기여 가이드 경로 2건, CPU 데모 학습 편차 1건 |
| `service_text_encoding` | 2 | 0 | Linux 프로세스의 파일 시스템 인코딩과 명시적 텍스트 인코딩 누락 |
| `source_ci_model_lanes` | 1 | 0 | 루트 Node 의존성 미설치 |
| `studio_cli_integration` | 1 | 0 | 과거 CLI 경로 수 하한 |
| `zero_escape_exporter` | 6 | 0 | ONNX 작성 패키지 누락 |

</details>

### 수정 커밋

| 변경 | 커밋 |
|---|---|
| SSH 거부 안내, ONNX 작성 패키지 예상 실패 | `853a2ebd`, `57e6a5cf` |
| 시작 파이프 종료 처리, 체크포인트 보정값 읽기 | `623542f3`, `8b49a519` |
| 명시적 텍스트 인코딩, 삭제 작업·예약 상태 테스트 정비 | `5d5c1505`, `8ac00d97` |
| 웹소켓 앱 격리, CPU 데모 시드, 한글 테스트 임시 경로 | `4c0558b9`, `efbd730c`, `47fd65f8` |
| 증거 디렉터리 경합, 학습 관리자 잠금 검사, 장치 예약 갱신 검사 | `cd67343f`, `45150101`, `ee4303bf` |

## 예상 실패와 검증 범위

`onnx` 작성 패키지가 없는 환경에서만 엄격한 예상 실패를 적용한다. 실제 내보내기를 계속 실행하며 다른 종류의 예외 또는 예상 밖 통과는 실패로 보고한다.

- `test_dino_anomaly_export`의 보정 임계값 경계, `test_export_calibration_integrity`의 이진 분류 보정값 보존, `test_evaluation_recovery`의 형식별 패키지 보존.
- `test_zero_escape_exporter`의 분류 내보내기, 독립 추론 실행, 분할 내보내기·이상검출 제한, 검출 내보내기, 동적 배치, 임계값 재설정·검출. ONNX 단계 뒤의 검증까지 도달하지 못하는 복합 사례가 있다.

별도로 [제품 상태](../STATUS.md)에 기록된 기존 Faster R-CNN MobileNet의 ONNX 내보내기·상자 일치 문제도 남아 있다. 이번 Linux 환경은 ONNX 작성 단계에서 먼저 실패하므로 그 결함의 해소 여부까지 검증할 수 없다.

기존 조건부 건너뜀은 35건이다. 실데이터·런타임 패키지 경로 미지정 11건, OpenVINO 환경 미설정 7건, SAM2·Grounding DINO 로컬 모델 미설정 4건, DINOv3 가중치·캐시 미설정 5건, macOS 메타데이터·ACL·Metal 5건, Windows 파일 공유 2건, 대소문자를 구분하는 파일시스템 1건이다. Linux에서 해결할 수 있는 테스트는 실제로 실행했고 새 플랫폼 건너뜀은 추가하지 않았다. 최초 실행에서는 공식 ResNet18 캐시가 없어 오프라인 복원 1건도 건너뛰었다. 이후 서버 캐시가 있는 상태에서는 같은 검사가 실행됐다.

## 검사가 드문 기능

새 웹 경로에서 분할은 `test_api_v2.py`의 미지원 응답과 작업 목록 계약만 있다. 기존 분할 엔진 단위 테스트가 새 웹 화면에서의 학습·판정 여정을 입증하지 않는다. 새 GetiTune 실제 분류·검출 여정은 각각 한 건이며 합성 자료와 CPU만 사용한다. 분류 여정은 서버 재시작 후 작업 복구·새 사진 판정·취소까지 확인하며, 별도 엔진 인터프리터가 모델을 생성한다. 이번 실행에서 해당 여정은 기존 백엔드 내보내기 9건과 별개로 검증했다. 삭제된 회전·OCR·원격 실행의 과거 경로는 이번 회귀 범위에서 제외됐다. 이 범위 평가는 테스트 이름과 호출 경로를 대조한 것으로 줄 단위 커버리지 측정값은 없다.

## 병합 조건: 검사 순서

병합 전에 개발 서버에서 아래 순서로 하나씩 실행하고(서로 겹쳐 실행하지 않음), 각 단계의 통과·건너뜀·실패 수와 실패한 시험 이름을 병합 기록에 남긴다. 서버 부하가 40을 넘으면 내려갈 때까지 기다린다.

1. 루트에서 `npm ci`. 백엔드 요청·응답 모델을 바꿨으면 `python scripts/generate_api_types.py`와 `python scripts/generate_web_api_types.py`를 실행하고 생성 파일을 함께 커밋한다.
2. 백엔드 전체: `bash scripts/rebuild/run_backend_tests.sh`.
3. `web/`에서 타입 검사(`npm run typecheck`), 린트(`npm run lint`), 단위 시험(`npm test`).
4. 가짜 서버 브라우저 시험(`npx playwright test`), 실제 백엔드 브라우저 시험(`npm run test:e2e:http`), 팀 브라우저 시험(`npx playwright test -c playwright.team.config.ts`), 도우미 브라우저 시험(`npm run test:e2e:assistant`).
5. **설치본 연기 시험**: `scripts/rebuild/installed_smoke.sh --pretrained <검출·분할 사전 학습 파일 폴더>`. 문서의 설치 명령(`deploy/install`)으로 새 폴더에 설치한 제품을 개발 환경 변수 없이 띄워 다섯 검사 방식의 가져오기 → 학습 → 평가 → 지정 → 검사 → 보고서를 진행한다. 개발 체크아웃에서는 통과하지만 설치본에서만 깨지는 결함(예: 격리된 학습 프로세스가 `backend` 패키지를 가져오지 못함)을 잡는다. GPU 서버에서는 판정이 GPU에서 실행되는지도 확인한다. `SUMMARY passed`와 종료 코드 0이어야 병합한다. 자세한 옵션은 [서버 운영 안내](../deploy.md#설치본-연기-시험).

2026-12-13 기준 연기 시험은 GPU 서버에서 설치부터 다섯 방식까지 3분 22초(부하 약 11)였고, 서버 부하가 높으면 더 걸린다. 학습 프로세스가 `backend` 패키지를 가져오던 결함을 다시 넣은 작업 트리에서는 검출 학습이 `ModuleNotFoundError: No module named 'backend'`로 실패해 `SUMMARY failed: detection`, 종료 코드 1을 냈다. `backend/tests/test_isolated_worker_imports.py`는 같은 종류의 가져오기를 정적으로 막는다.

## 매 병합과 야간 검사

매 병합에서는 새 웹 API의 사진·라벨·판정, 작업 원장의 재시도·취소·예약 해제, 한글 경로를 먼저 검사한다. 다음 명령은 같은 CPU 서버에서 **100 통과, 실학습 여정 1건 선택 제외, 239.68초**였다. 기존 CI의 변경 파일별 검사에 이 묶음을 더할 수 있다.

```bash
"$VISION_AI_PYTHON" -m pytest -q --basetemp="$TMPDIR/pytest-merge" \
  backend/tests/test_api_v2.py backend/tests/test_api_v2_detection.py \
  backend/tests/test_service_s1_02.py backend/tests/test_service_s1_03.py \
  backend/tests/test_service_text_encoding.py -k 'not test_cpu_journey'
```

야간에는 GetiTune 실학습·서버 재시작·취소, 외부 프로세스를 실행하는 패키지 내보내기, SQLite 경합, 기존 데스크톱 경로까지 포함한 전체 백엔드 검사를 실행한다. ONNX 작성 환경을 제공하는 별도 잡에서는 예상 실패 조건이 꺼지므로 실제 내보내기부터 판정값 비교까지 검증할 수 있다.

## 전체 검사 샤드 명령

서버 Bash에서 실행한다. 저장소의 테스트 모듈 377개를 파일명 순서대로 여덟 묶음에 교대로 배정한다. 한 모듈의 테스트는 같은 프로세스에서 순차 실행된다. 각 프로세스에 pytest 임시 디렉터리·캐시·JUnit 파일을 따로 주고, backend/conftest.py가 세션마다 별도의 저장소를 만들도록 한다. HTTP 테스트는 TestClient 또는 임시 포트를 사용한다. 아래 명령은 한 샤드가 실패해도 나머지 샤드의 종료 상태까지 확인한다.

```bash
export LC_ALL=C.UTF-8 CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
unset MODU_TEST_DATA_DIR
files=(backend/tests/test_*.py)
pids=()
for n in {0..7}; do
  shard=()
  for ((i=n; i<${#files[@]}; i+=8)); do shard+=("${files[i]}"); done
  "$VISION_AI_PYTHON" -m pytest "${shard[@]}" -q --tb=short --durations=30 \
    --basetemp="$TMPDIR/pytest-$n" -o cache_dir="$TMPDIR/cache-$n" \
    --junitxml="$TMPDIR/r$n.xml" >"$TMPDIR/r$n.log" 2>&1 &
  pids+=($!)
done
rc=0
for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
for n in {0..7}; do tail -1 "$TMPDIR/r$n.log"; done
exit "$rc"
```

## 가장 오래 걸린 테스트 30건

두 번째 최종 실행의 JUnit testcase 시간 순이다. 준비·실행·정리를 합산하며 같은 테스트의 첫 번째 실행 시간도 함께 표시했다.

| 순위 | 테스트 | 1회(초) | 2회(초) |
|---:|---|---:|---:|
| 1 | `test_getitune_journey.py::test_real_classification_restart_predict_and_cancel` | 46.10 | 43.32 |
| 2 | `test_api_v2_detection.py::test_cpu_journey` | 38.98 | 35.59 |
| 3 | `test_training_engine.py::test_real_detection_cli_outputs_reusable_config_evaluation_and_predictions` | 34.34 | 32.76 |
| 4 | `test_service_e07.py::test_an_exported_package_checks_itself_from_its_cli_and_keeps_the_report` | 30.03 | 30.56 |
| 5 | `test_sqlite_schema.py::test_the_dataset_index_opened_at_once_on_an_older_file_reads_its_own_schema` | 26.73 | 27.34 |
| 6 | `test_flow_export_release.py::test_approved_release_policy_is_issued_only_with_a_passed_cohort_receipt` | 27.58 | 24.88 |
| 7 | `test_training_engine.py::test_actual_background_cli_owner_and_repeat_result_publication` | 19.65 | 17.98 |
| 8 | `test_flow_export_release.py::test_export_records_passed_cohort_parity_in_the_library_and_package` | 17.67 | 17.00 |
| 9 | `test_flow_export_release.py::test_cohort_parity_runs_each_frozen_image_on_the_explicit_device` | 17.27 | 16.56 |
| 10 | `test_service_s6_07.py::test_the_cpu_demo_trains_and_evaluates_a_real_model_on_the_cpu` | 17.23 | 16.16 |
| 11 | `test_flow_export_release.py::test_one_mismatched_image_fails_the_cohort_and_names_the_field` | 17.09 | 16.14 |
| 12 | `test_flow_batch_cli.py::test_delivered_batch_cli_retains_order_hashes_full_graph_and_input_errors` | 17.05 | 16.00 |
| 13 | `test_flow_runtime_process.py::test_runtime_ignores_unlisted_bytecode_and_preserves_all_package_bytes` | 16.55 | 15.88 |
| 14 | `test_service_s0_06.py::test_restart_restores_confirmed_terminal_history_without_reattaching` | 16.48 | 15.38 |
| 15 | `test_service_s0_06.py::test_reboot_session_collision_before_exit_confirmation[legacy_journal_without_boot_id]` | 16.48 | 15.33 |
| 16 | `test_zero_escape_exporter.py::test_standalone_infer_torchscript_detection_subprocess` | 16.18 | 15.31 |
| 17 | `test_flow_package.py::test_flow_package_contains_saved_graph_and_checksum_bound_model` | 15.58 | 15.02 |
| 18 | `test_service_s0_06.py::test_reboot_session_collision_before_exit_confirmation[boot_id_changed]` | 16.84 | 14.84 |
| 19 | `test_service_s0_06.py::test_reused_leader_pid_before_exit_confirmation_is_resolved` | 15.54 | 14.71 |
| 20 | `test_service_s0_06.py::test_restart_with_reused_owner_pid_does_not_block_new_training` | 14.72 | 14.64 |
| 21 | `test_service_s1_02.py::test_a_restart_reattaches_the_live_owned_worker_under_its_attempt_without_launching_again` | 13.34 | 12.97 |
| 22 | `test_service_release_eligibility.py::test_export_rechecks_truth_changed_during_real_cpu_parity` | 14.66 | 12.53 |
| 23 | `test_service_integrity.py::test_export_rechecks_truth_changed_during_real_cpu_parity` | 12.57 | 12.44 |
| 24 | `test_flow_export_release.py::test_failed_parity_export_keeps_a_failure_receipt_instead_of_not_run` | 12.70 | 12.24 |
| 25 | `test_flow_export_release.py::test_package_changed_during_export_parity_keeps_a_failed_library_record` | 12.59 | 12.10 |
| 26 | `test_api_v2.py::test_journey_results_list_wrong_photos_from_engine_facts_only` | 12.21 | 11.11 |
| 27 | `test_flow_export_release.py::test_bytes_changed_during_parity_fail_the_report[checkpoint]` | 11.04 | 11.04 |
| 28 | `test_runtime_release_evidence.py::test_real_matching_cohort_is_bound_to_manifest_graph_models_and_device` | 11.21 | 11.01 |
| 29 | `test_sqlite_schema.py::test_inspection_history_opened_at_once_on_an_older_file_never_adds_a_column_twice` | 11.71 | 10.98 |
| 30 | `test_flow_runtime_cancellation.py::test_python_cancellation_reaps_child_and_reuses_handle` | 11.17 | 10.86 |

<details>
<summary>최초 단일 프로세스 실행에서 오래 걸린 30개 pytest 단계</summary>

| 초 | 단계 | 테스트 |
|---:|---|---|
| 42.82 | call | `tests/test_getitune_journey.py::test_real_classification_restart_predict_and_cancel` |
| 35.81 | call | `tests/test_training_engine.py::test_real_detection_cli_outputs_reusable_config_evaluation_and_predictions` |
| 32.57 | call | `tests/test_service_e07.py::test_an_exported_package_checks_itself_from_its_cli_and_keeps_the_report` |
| 31.66 | call | `tests/test_api_v2_detection.py::test_cpu_journey` |
| 28.19 | call | `tests/test_flow_export_release.py::test_approved_release_policy_is_issued_only_with_a_passed_cohort_receipt` |
| 23.52 | call | `tests/test_service_s6_07.py::test_the_cpu_demo_trains_and_evaluates_a_real_model_on_the_cpu` |
| 23.48 | call | `tests/test_sqlite_schema.py::test_the_dataset_index_opened_at_once_on_an_older_file_reads_its_own_schema` |
| 21.37 | call | `tests/test_training_engine.py::test_actual_background_cli_owner_and_repeat_result_publication` |
| 21.34 | call | `tests/test_flow_export_release.py::test_export_records_passed_cohort_parity_in_the_library_and_package` |
| 21.19 | call | `tests/test_zero_escape_exporter.py::test_standalone_infer_torchscript_detection_subprocess` |
| 21.16 | call | `tests/test_service_s0_06.py::test_reboot_session_collision_before_exit_confirmation[boot_id_changed]` |
| 20.94 | call | `tests/test_service_s0_06.py::test_reboot_session_collision_before_exit_confirmation[legacy_journal_without_boot_id]` |
| 20.93 | call | `tests/test_service_s0_06.py::test_reused_leader_pid_before_exit_confirmation_is_resolved` |
| 20.60 | call | `tests/test_flow_export_release.py::test_cohort_parity_runs_each_frozen_image_on_the_explicit_device` |
| 20.48 | call | `tests/test_service_s0_06.py::test_restart_with_reused_owner_pid_does_not_block_new_training` |
| 20.42 | call | `tests/test_service_s0_06.py::test_restart_restores_confirmed_terminal_history_without_reattaching` |
| 20.33 | call | `tests/test_flow_export_release.py::test_one_mismatched_image_fails_the_cohort_and_names_the_field` |
| 19.72 | call | `tests/test_flow_package.py::test_flow_package_contains_saved_graph_and_checksum_bound_model` |
| 18.86 | call | `tests/test_flow_batch_cli.py::test_delivered_batch_cli_retains_order_hashes_full_graph_and_input_errors` |
| 17.09 | call | `tests/test_service_s1_04.py::test_each_step_of_a_local_cancel_is_its_own_ledger_event[cooperative]` |
| 15.57 | call | `tests/test_flow_runtime_process.py::test_runtime_ignores_unlisted_bytecode_and_preserves_all_package_bytes` |
| 14.45 | call | `tests/test_local_training_process.py::test_default_manager_runs_tiny_cpu_training_in_owned_cli_and_keeps_progress` |
| 14.27 | call | `tests/test_flow_export_release.py::test_package_changed_during_export_parity_keeps_a_failed_library_record` |
| 13.91 | call | `tests/test_service_s1_02.py::test_a_restart_reattaches_the_live_owned_worker_under_its_attempt_without_launching_again` |
| 13.62 | call | `tests/test_flow_export_release.py::test_bytes_changed_during_parity_fail_the_report[checkpoint]` |
| 13.33 | setup | `tests/test_runtime_release_evidence.py::test_real_matching_cohort_is_bound_to_manifest_graph_models_and_device` |
| 13.31 | call | `tests/test_service_s1_04.py::test_each_step_of_a_local_cancel_is_its_own_ledger_event[terminate]` |
| 13.29 | call | `tests/test_flow_export_release.py::test_bytes_changed_during_parity_fail_the_report[runtime]` |
| 13.09 | call | `tests/test_service_integrity.py::test_export_rechecks_truth_changed_during_real_cpu_parity` |
| 12.90 | call | `tests/test_service_release_eligibility.py::test_export_rechecks_truth_changed_during_real_cpu_parity` |

</details>

### 검사·내보내기 추가 후

위의 9건은 이전 환경 기준이다. 백엔드 의존성에 ONNX 작성기와 해시 잠금을 추가하고 기존 내보내기 기능을 유지했다. 9건의 조건부 예상 실패 표시는 제거했다. `test_dino_anomaly_export`, `test_export_calibration_integrity`, `test_evaluation_recovery`, `test_zero_escape_exporter` 네 모듈은 ONNX 1.22.0을 사용한 CPU 시험에서 82건 통과했다.

검사·모델 패키지 브랜치에서 분류·검출·이상 탐지 합성 데이터 여정과 엔드포인트·어시스턴트 메타데이터를 합친 선택은 15건 통과(126.65초), 위 매 병합 선택은 101건 통과·1건 선택 제외(162.66초)였다. 각 여정은 ZIP을 풀고 저장소 PYTHONPATH를 제거한 별도 Python 프로세스에서 예제를 실행해 해당 사진의 서버 판정과 비교했다. 전체 스크립트는 한 번 실행해 5,313건 통과, 55건 건너뜀, 4건 실패, 예상 실패 0건(634초)이었다. 누락된 ONNX 고지와 구독 테스트의 긴 Unix 소켓 경로를 수정한 뒤 실패한 4건만 같은 서버에서 재실행해 모두 통과했다(17.99초). 수정 후 전체 재실행은 하지 않았다.

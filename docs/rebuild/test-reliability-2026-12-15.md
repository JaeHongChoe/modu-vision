# 시험 순서와 화면 대기 점검 (2026-12-15)

기준 `2e2dc1a1`에 시험만 수정했습니다. 전체 시험 대상은 `cd1ae326`입니다.

## 데이터 분할 (`a7c150c0`)

`backend/tests/test_api_endpoints.py::TestDatasetRoutes`의 `test_dataset_generation_and_import`가 모듈 범위 `app_and_client`의 임시 폴더에 `generated_dataset`을 남겼습니다. `test_dataset_split`은 그 폴더를 만들지 않고 사용했습니다. 먼저 실행된 시험이 데이터를 망가뜨린 것이 아니라, 생성 시험이 먼저 실행될 때만 누락된 준비 과정이 가려졌습니다. 분할 경로는 폴더가 없으면 404를 반환합니다.

`pytest-randomly`가 두 시험의 순서를 바꾸는 것을 확인했습니다. 아래 두 건의 순서는 재현용으로만 `--randomly-dont-reorganize`로 고정했습니다. 실제 시험은 순서를 지정하지 않습니다.

| 실행 순서 | 수정 전 | 수정 후 |
| --- | --- | --- |
| `test_dataset_split` → `test_dataset_generation_and_import` | 분할 404 실패, 생성 통과 | 2 통과 |
| `test_dataset_split` 단독 | 404 실패 | 1 통과 |
| `TestDatasetRoutes` 전체, 무작위 순서 | 4 통과, 분할 404 실패 | 5 통과 |

수정 전 생성 → 분할 순서는 2건 모두 통과했습니다. 이제 생성·가져오기, 분할, 사진 목록 시험이 각각 함수 범위 `generated_dataset` 픽스처에서 `tmp_path`에 새 자료를 만듭니다. 생성 응답 검증도 그대로 픽스처로 옮겼습니다.

## 한 장씩 확인 (`cd1ae326`)

`web/e2e/viewer.spec.ts:303` — **한 장씩 확인 › 검사 사진을 확대·이동하고, 찾은 박스 테두리는 배율과 무관하게 같은 굵기로 원본 좌표에 그린다**

수정 전 재시도 없이 일반 실행 30회(작업자 4개), 작업자 10개로 60회, CPU 2개에 작업자 6개로 30회, CPU 1개에 작업자 10개로 30회 모두 통과했습니다(자연 실패 0/150). 과거 실패가 같은 원인이었는지는 확인할 수 없습니다.

`web/src/api/fake/inspection.ts`는 위치 검출의 불합격 사진마다 박스를 만듭니다. 그런데 시험은 1.5초 안에 테두리가 보이지 않으면 모든 대기 오류를 무시하고 박스가 없는 사진으로 간주해 다음으로 넘어갔습니다. 진단용으로 첫 사진과 제목이 바뀔 때마다 테두리를 2.5초간 숨기자 마지막 사진에서 더 넘기지 못해 `No. 35` 제목 변경 검증이 실패했습니다(1회 실패). 같은 지연에서 수정 후 1회 통과했고 진단 코드는 제거했습니다. 지연 없이 `viewer.spec.ts:303 --repeat-each=30 --workers=4 --retries=0`으로 **30회 연속 통과**했습니다.

- 이전 `outlines.first().waitFor({ timeout: 1500 })`의 실패를 넘김 신호로 쓰는 대신 `await expect(outlines.first()).toBeVisible();`로 첫 사진에서 직접 검증합니다. 마지막에 다음 사진도 필요하므로 열기 전에 `await expect(rows.nth(1)).toBeVisible();`을 추가했습니다.
- 조건부 탐색 반복문의 `await expect(heading).not.toHaveText(before);`와 `await expect.poll(() => zoomOf(v)).toBeGreaterThan(0);`은 이제 반드시 실행되는 마지막 이동에서 `await expect(heading).not.toHaveText(no);`(기존 제목 검증)와 `await expect.poll(() => zoomOf(v)).toBeGreaterThan(0);`(추가)로 확인합니다. 박스 개수, 선 굵기, 좌표 오차, 표시 전환 검증은 그대로입니다.

## 전체 시험

개발 서버에서 순차 실행했습니다. 작업 환경 재시작 뒤에도 실행이 이어진 웹 시험은 저장된 로그에서 집계했습니다. 첫 백엔드 실행은 표준 출력이 유실되어 집계할 수 없었으므로 같은 커밋에서 8분할 전체를 다시 실행했습니다. 타입 검사와 린트는 명령 단위로 셌습니다.

| 시험 | 통과 | 건너뜀 | 실패 |
| --- | ---: | ---: | ---: |
| 백엔드 8분할 | 7,696 | 66 | 3 실패 + 5 준비 오류 |
| 웹 타입 검사 | 1 | 0 | 0 |
| 웹 린트 | 1 | 0 | 0 |
| 웹 단위 시험 | 944 | 0 | 0 |
| 가짜 서버 브라우저 | 376 | 53 | 0 |
| 실제 서버 브라우저 | 92 | 7 | 0 |
| 팀 브라우저 | 25 | 2 | 0 |

백엔드 통과 수에는 별도 하위 시험 58건을 더하지 않았습니다. `web/e2e-http/editor-history.spec.ts:31`의 “저장하지 않은 마스크 획은 다시 불러온 뒤 복원하거나 버릴 수 있다”도 이번 실행에서는 통과했습니다.

### 백엔드 실패와 기준 커밋 대조

같은 개발 서버 작업 사본에서 `2e2dc1a1`로 전환해 아래 8건만 한 번에 다시 실행했습니다(8 통과, 0 건너뜀, 0 실패). 기준 커밋 전체를 같은 부하로 비교한 결과는 아니므로 회귀 여부는 단정할 수 없습니다. 두 수락 시험은 보정 실패를 보고했고, 학습 곡선 다섯 건은 공통 준비 작업이 180초 안에 끝나지 않았습니다. 운영 모델 시험에서는 비어 있기를 기대한 값에 작업 식별자가 있었습니다.

| 시험 | 전체 실행 | `2e2dc1a1` 선별 실행 |
| --- | --- | --- |
| `backend/tests/test_acceptance_disk_faults.py::test_a_write_that_fails_part_way_keeps_every_record_true[operation-fsize]` | 실패 | 통과 |
| `backend/tests/test_acceptance_kill_operation.py::test_power_cut_during_designation_inspection_and_review_keeps_records_true` | 실패 | 통과 |
| `backend/tests/test_operating_model.py::test_new_project_designates_nothing_implicitly_and_records_each_designation` | 실패 | 통과 |
| `backend/tests/test_v2_training_curves.py::test_a_candidate_not_yet_handed_to_the_engine_is_queued_not_failed` | 준비 오류 | 통과 |
| `backend/tests/test_v2_training_curves.py::test_a_finished_training_serves_its_recorded_curve` | 준비 오류 | 통과 |
| `backend/tests/test_v2_training_curves.py::test_a_search_returns_one_curve_per_candidate_and_marks_the_selected_one` | 준비 오류 | 통과 |
| `backend/tests/test_v2_training_curves.py::test_the_curve_survives_a_restart_and_an_engine_that_forgot_the_job` | 준비 오류 | 통과 |
| `backend/tests/test_v2_training_curves.py::test_unknown_runs_and_other_projects_runs_are_not_found` | 준비 오류 | 통과 |

백엔드 분할과 학습 작업자, 웹 빌드·시험 실행기, 브라우저, 미리 보기·실제 백엔드·팀 서버, 로컬 수신기와 인증 공급자는 시험 종료 시 정리됐습니다. 작업 폴더와 임시 폴더를 작업 위치로 쓰는 프로세스는 확인용 셸 외 0개였고 시험 포트 세 곳에 수신 소켓이 없었습니다. `mvr --drop`으로 작업 사본과 임시 폴더를 삭제했습니다.

## 부하와 순서를 분리한 재시험 (`0fc8f36b` 기준)

위 표의 순서대로 1~8번입니다. 이전 실행의 임시 로그는 삭제되어 아래 오류 내용은 개발 서버에서 다시 얻었습니다. (a)는 제품 결함, (b)는 시험 전제·순서·시간 문제, (c)는 자원 부족만 있는 경우입니다. 이전 실행의 내부 오류까지 같았다고 단정할 수는 없습니다.

일반 부하는 시험마다 CPU 한 개에 시험과 연산 작업 하나를 함께 고정하고 둘 다 `nice +10`으로 실행했습니다. 강한 부하는 시험을 `nice +19`로 실행하고 첫 검사 DB 또는 학습 모델 폴더가 생길 때 같은 CPU에서 `nice +1` 연산 작업 두 개를 202초간 실행했습니다. 두 조건 모두 별도 작업이 임시 파일의 같은 64 KiB를 50 ms 간격으로 덮어쓰고 `fsync`했습니다. GPU는 사용하지 않았습니다.

### 1·2. 파일 크기 제한과 전원 차단 (`57aab21b`)

일반 부하에서는 각각 0/2 실패, 강한 부하에서는 1번 1/2 실패, 2번 0/2 실패였습니다. 1번의 `fault_harness.sweep`에서 `assert "fatal" not in summary, summary`가 실패했습니다. 내부 오류는 `Operation.operate`의 `assert len(held) >= 2, held`에서 `held == []`였습니다. 운영 모델 지정, 검사 접수, 네 장 처리 완료까지 응답을 받았고 **아직 파일 크기 제한이나 전원 차단을 걸기 전**이었습니다. 검사 DB에서 네 장 모두 불합격(확신도 0.6050~0.6064)이었습니다. `routes._predict_model` → `verdict.verdict`에서 기본 불합격 기준 0.60 이상이면 재검을 거치지 않을 수 있습니다. 합격으로 잘못 처리된 사진은 없었습니다.

1번은 **(b)**입니다. 2번은 같은 `Operation.prepare`와 `operate`를 쓰므로 이 전제 오류가 그대로 있어 **(b) 추정**입니다. 2번 자체의 과거 실패 원인은 확인하지 못했습니다. 임의 학습 결과가 재검을 두 장 이상 만든다고 가정하는 대신 시험 프로젝트를 만들 때 `reviewThreshold` 미지정 → `1.0`으로 설정했습니다. 재검 수, 두 번의 확인, 재시작 뒤 지정 이력·사진별 판정·확인 보존·새 검사 검증은 그대로입니다.

강한 부하에서 수정 후 각각 **0/20 실패**였습니다(4회와 16회, 매번 일반 시험의 파일 크기 제한 6회 또는 전원 차단 시도 12회). 2번에서도 네 장 모두 `NG` 예측과 0.60 이상의 확신도가 나왔지만 설정한 기준에 따라 네 장 모두 재검이 된 사례를 확인했습니다.

### 3. 새 프로젝트의 운영 모델 (`f886c8ef`)

**(b)** `test_automatic_pass_changes_require_reason_and_are_logged` → 3번 순서로 고정했을 때 일반 부하에서 수정 전 22/22 실패, 수정 후 0/20 실패였습니다. `assert view["activeModelId"] is None and view["latestModelId"] == second`의 첫 조건에서 작업 식별자가 나왔습니다. 앞 시험이 모듈 범위 `two_models` 프로젝트에서 `_designate(api, pid, first)`를 호출했기 때문입니다. 제품은 요청한 지정을 보존했습니다. 3번은 이제 별도 프로젝트에서 두 번 학습합니다. 기존 지정을 전제로 하던 일회성 검사 시험도 첫 모델을 직접 지정합니다. 검증식은 바꾸지 않았습니다.

### 4~8. 학습 곡선 공통 준비

다섯 건 모두 **(b)**입니다. 각 시험은 일반 부하에서 0/2 오류(준비 14.86초씩), 강한 부하에서 2/2 오류였습니다. 모듈 범위 `trained`에서 학습 요청은 202로 접수됐지만 `assert wait(api, project, model)["state"] == "done"`의 `wait`가 181초와 182초에 `AssertionError`를 냈습니다. 두 작업 모두 `running`/`preparing`, 0 에포크였고 이후 작업자의 상태 파일은 `completed`, 1/1 에포크였습니다. 곡선 검증에 들어가기 전의 공통 대기 실패입니다.

이 준비에서만 `assert wait(api, project, model)["state"] == "done"`(기본 180초) → `assert wait(api, project, model, timeout=240)["state"] == "done"`으로 바꿨습니다. 처음으로 진행 상황을 보고하기 전에 180초를 넘기므로 진행 중일 때만 연장하는 방식으로는 해결되지 않습니다.

기한만 변경한 무작위 순서 20회에서 준비 오류는 사라졌지만 5번은 11회 실패했습니다(나머지 각 0/20). 이 중 일부는 직전 실패의 임시 폴더 때문에 부하가 학습 전부터 걸려 최종 반복 횟수에서 제외했습니다. 부하 없이 4번 → 5번은 2/2 실패, 6·7·8번 각각 → 5번은 각 0/1 실패였습니다. `assert series["method"] == "epochs" and series["state"] == "done" and series["candidate"] is None`에서 `state`가 `failed`였습니다. 4번은 `routes._engine`의 **모든** 응답을 `idle`로 대체했습니다. 실제 학습에 대한 동시 조회도 이 응답을 받으면 `routes._training_view`는 기록이 없다고 판단하고 작업 조회 경로가 `last_state`에 실패를 저장합니다. 최종 곡선은 `training_curves._series`에서 그 상태를 읽습니다. 이제 4번은 호출을 기록하면서 실제 응답을 전달합니다. `assert "job_cand_new" not in asked`를 포함한 모든 검증은 유지했습니다.

매번 새 임시 폴더에서 강한 부하를 걸고 4 → 5 → 6 → 7 → 8 순서로 실행해 **각 0/20 실패·오류**였습니다. 공통 준비는 208.80~209.98초 걸렸습니다. 240초는 이 최댓값보다 약 30초 깁니다.

### 수정 후 전체 시험 (`5a3c054c`)

`bash scripts/rebuild/run_backend_tests.sh` 1회(2,494초): **7,705 통과, 64 건너뜀, 1 실패, 준비 오류 0**. 별도 하위 시험 58건 통과는 합산하지 않았습니다. 분할별 결과 파일에서 1번(7분할), 2번(0분할), 3번(6분할), 4~8번(3분할)은 각각 0/1 실패·오류임을 확인했습니다. 전체 실행은 수정 후에만 했습니다. 장시간 전수 절단 시험(`MV_FAULT_FULL=1`)은 실행하지 않았습니다.

별도 실패는 `backend/tests/test_acceptance_kill_import.py::test_power_cut_during_imports_leaves_whole_batches_and_a_truthful_ledger`입니다. 222회 모두 중단되어 완료 0회, 보정 오류와 기록 위반은 0건이었습니다. `assert summary["acks"] == list(range(2 * BATCHES + 1))`에서 `[0, 1, 2, 3, 4]` 중 4가 없었습니다. 이 가져오기 시험의 절단 시점 범위는 별도 확인이 필요합니다.

CPU 연산·디스크 쓰기 작업, 반복 실행기, 백엔드 분할, 학습 작업자와 수락 시험 하위 프로세스는 모두 종료했습니다. 작업 사본과 임시 폴더를 작업 위치로 쓰는 프로세스는 확인용 프로세스 외 0개였습니다. `mvr --drop`으로 두 폴더를 삭제했습니다.

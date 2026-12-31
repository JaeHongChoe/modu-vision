# 팀 서버 코드 안내

Linux x86_64 한 대가 화면과 API를 함께 제공합니다. Windows PC에서는 브라우저로 HTTPS 주소를 엽니다. Windows 서버는 없으며 개발 계획도 없습니다. [현재 범위와 근거](STATUS.md) · [설치와 운영](deploy.md)

**불량 부품을 합격시켜서는 안 됩니다. 사람이 더 많이 확인하는 것은 감수합니다.** 새 화면이나 출력 파일을 만들 때 판정 규칙을 복사하지 마십시오. 같은 기록이라도 당시의 판정과 지금 유효한 판정이 다를 수 있습니다.

## 처음 열 파일

1. [설치](../deploy/install)가 Python 실행 환경과 웹 빌드를 준비합니다. [실행](../deploy/run)은 [팀 서버](../backend/team_server.py)의 `main` → `serve` → `make_app`으로 이어집니다. 이곳에서 데이터 경로, 계정, 로그인과 API 연결을 확인합니다.
2. [화면](../web/src/screens/)의 호출은 [HTTP 어댑터](../web/src/api/http/index.ts)의 `createHttpApi`에서 서버 요청과 화면 자료로 바뀝니다. 화면을 고칠 때는 [문구 파일 첫머리](../web/src/messages.ts), [공통 구성 요소](../web/src/components/), [색상과 간격](../web/src/styles/tokens.css)을 함께 봅니다.
3. [v2 API](../backend/api/v2/)의 기준 경로는 `/api/v2`입니다. 아래에서 `routes`는 [프로젝트·사진·학습 경로](../backend/api/v2/routes.py), `store`는 [프로젝트 저장](../backend/api/v2/store.py)을 가리킵니다. 모듈 이름 뒤의 점은 그 파일에서 찾을 함수나 상수를 뜻합니다.

## 사진 한 장을 따라가기

학습용 사진은 자료를 고정하는 시점까지, 검사할 새 사진은 선택한 모델을 불러오는 시점부터 따라갑니다. 학습에 쓴 사진을 다시 검사한 결과로 새 부품의 품질을 판단하지 마십시오.

### 사진을 받아 학습 자료로 고정하기

1. `routes.import_photos` → [receiving.reserve](../backend/api/v2/receiving.py) → `routes._receive_files` → `routes._import`. 사진과 상대 경로를 짝지어 읽습니다. 재전송 키가 같으면 요청 내용도 대조합니다. 다르면 `idempotency_conflict`입니다.
2. `routes.patch_photo`와 `routes._patch_photo`가 사진의 이름표를 바꿉니다. 박스와 마스크는 `routes.put_annotation`에서 시작합니다. 기존 이름표 파일을 가져오면 [label_exchange.stage_upload와 apply_staged](../backend/api/v2/label_exchange.py)에서 미리보기와 적용을 구분합니다.
3. 이름표 문자열과 디스크 폴더를 분리합니다. `store.class_folder`, `store.move_photo`와 [moves.journaled](../backend/api/v2/moves.py)를 따라가면 이름표를 바꿔도 사진 번호로 이력을 찾을 수 있는 이유가 보입니다.
4. `store.assign_splits`와 [splits.assign](../backend/api/v2/splits.py)이 학습·검증·시험 사진을 배정합니다. 기존 배정과 부품 묶음 제약은 `splits.record`, `require_consistent`에서 확인합니다. 묶음이 갈라지면 배정 난수만 바꿔 해결하지 마십시오.

### 학습을 접수하고 결과를 확인하기

1. `routes.start_training`에서 일반 요청은 [training_preparation.submit](../backend/api/v2/training_preparation.py)으로, 후보 탐색은 [search_jobs.submit](../backend/api/v2/search_jobs.py)으로 갑니다. 접수 번호가 생겨도 학습이 끝난 것은 아닙니다.
2. 준비 작업의 `worker`에서 `routes._start_training`으로 들어갑니다. [model_manifests.freeze](../backend/api/v2/model_manifests.py)가 학습 시점의 자료를 고정합니다. 이후의 이름표 수정은 그 결과를 덮어쓰지 않습니다.
3. [routes_training.start_training](../backend/api/routes_training.py)이 실제 실행을 접수합니다. 로컬 실행은 [run_owned_training](../backend/engine/local_training_worker.py), 작업 상태와 사건은 [작업 원장](../backend/engine/job_store.py), 화면 조회는 `routes.get_job`입니다. 작업 종료 후 `routes.record_training`과 `record_training_files`를 확인합니다.
4. `routes.model_results`와 `read_model_results`가 저장 결과를 읽습니다. [stored_results](../backend/api/v2/stored_results.py)의 `row`, `file`, `require`에서 손상 여부를 확인합니다. 읽지 못한 미검 수는 0이 아닙니다. `routes.reevaluate`는 현재 이름표 기준의 별도 평가입니다. [고정 자료와 재평가](rebuild/model-manifests.md)
5. [designation.designation_preview와 designate](../backend/api/v2/designation.py)에서 지정 전 근거와 변경 요청을 대조합니다. `record_designation`은 이력을 남깁니다. 가장 최근에 학습한 모델이 곧 운영 모델이라는 가정을 두지 마십시오.

### 검사, 사람의 판정과 전달

- **폴더**. [inspection.inspect_folder](../backend/api/v2/inspection.py)에서 [등록 폴더](../backend/api/v2/inspection_folders.py)를 확인합니다. PC 사진은 `inspect_uploaded`로 받습니다. `is_trial`은 운영 모델이 아닌 모델로 한 일회 검사를 비운영 검사로 구분합니다. `stage_run`과 `work`에서 입력을 준비하고 사진별 결과를 기록합니다.
- **실시간**. `inspection.start_watch` → [watch.scan](../backend/api/v2/watch.py) → [watch_intake.secure와 snapshot](../backend/api/v2/watch_intake.py). 작성 중이거나 바뀐 파일과 접수한 사진을 구분합니다. `inspection.pending_rows`와 `load_watch_model`에서 운영 모델이 바뀌는 경계를 확인합니다.
- **라인**. Linux 또는 Windows 라인 PC의 [수집기](../integrations/collector/collector.py)의 `main`에서 사진 보관을, [게이트웨이](../integrations/gateway/gateway.py)의 `run`에서 전송을, [점검 도구](../integrations/gateway/doctor.py)의 `run`에서 연결 확인을 시작합니다. [line_inference.infer](../backend/api/v2/line_inference.py) → `_infer` → `record_line`에서 요청 키, 기한과 판정을 다룹니다. 재전송은 `current_answer`를 확인하고, 원본 보관은 [line_originals.keep](../backend/api/v2/line_originals.py)로 분리합니다. [PLC 신호 제한](rebuild/line-no-pass-2026-12-22.md)
- **재검**. `inspection.review_inspection` → `change_decision` → `_commit_review`에서 수정 번호를 확인하고 검사와 결정 기록을 저장합니다. 되돌리기는 `undo_inspection`, 라인 기록은 `line_inference.confirm_line`입니다. [verdicts.fold](../backend/api/v2/verdicts.py)가 이력을 다시 해석합니다.

<!-- second-person: 사람의 판정 절차에 필요한 추가 확인 규칙을 여기에 적습니다. -->

- **판정별 복사**. `inspection.copy_inspection`과 `sorted_copy`는 검사 후 복사, `copy_watch_results`는 실시간 복사입니다. [copy_verdict](../backend/api/v2/copy_verdict.py)로 판정을 읽고 [copy_records](../backend/api/v2/copy_records.py)에 쓴 파일의 근거를 남깁니다. 판정 수정 후 `inspection.after_decision`과 [live_copies.settle](../backend/api/v2/live_copies.py)이 사본을 다시 맞춥니다. 폴더에 파일이 있다는 사실만으로 반출하지 마십시오.
- **기록**. [decision_records.run_record와 save](../backend/api/v2/decision_records.py)가 검사별 결과를 프로젝트 결정 기록에 반영합니다. 목록은 `decisions`와 `decision_response`, 검사 CSV는 `inspection.csv_chunks`입니다. 발급된 보고서는 그날의 기록입니다. [reports.submit, generate와 download_report](../backend/api/v2/reports.py)에서 새 발급과 내려받기를 구분합니다.
- **통보**. `decision_records.queue_notice`가 전송할 내용을 남기고 `deliver`가 보냅니다. [notice_body](../backend/api/v2/notice_body.py)에서 외부로 내보낼 필드를 제한합니다. [alert_mail](../backend/api/v2/alert_mail.py)은 운영 알림 전용입니다. 개별 판정은 메일로 보내지 않습니다.
- **백업과 복원**. [백업](../deploy/backup)과 [복원](../deploy/restore)은 [team_restore.backup과 restore](../backend/team_restore.py)를 호출합니다. 서비스를 정지하고 백업한 뒤 새 경로에 복원해 원본·모델·판정·외부 통보 설정을 확인합니다.
- **교체와 되돌리기**. 대상 버전의 [업그레이드 도구](../deploy/upgrade)가 `precheck`와 `comparison`으로 교체 조건과 판정을 대조합니다. [판정 비교](../backend/upgrade_comparison.py), [되돌리기](../backend/upgrade_return.py), [사라지는 설정](../backend/upgrade_changes.py)을 함께 읽습니다. `deploy/upgrade --return`을 쓰기 전에 교체 후 쌓인 기록과 철회한 설정을 확인합니다. 인수와 복구 순서는 [운영 안내 6절](deploy.md#6-백업복구업그레이드)을 따릅니다.

## 같은 질문에 답하는 곳은 하나입니다

| 질문 | 먼저 볼 함수 |
| --- | --- |
| 이 모델로 검사해도 됩니까? | 검출·분할의 평가 근거는 [localization_gate.inspection_refusal](../backend/api/v2/localization_gate.py)과 `_cohort_refusal`에서 판정합니다. 사전 학습 파일은 `designation.needs_pretrained_file`, 실시간·라인의 현재 지정은 `designation.require_designated`가 확인합니다. [model_use.answer](../backend/api/v2/model_use.py)는 화면 안내용입니다. |
| 지정한 파일이 그대로입니까? | [model_binding.load](../backend/api/v2/model_binding.py)와 `still`이 지정 당시와 판정 전후의 파일을 대조합니다. 평가에 쓴 파일은 `current_evaluation`에서 따로 봅니다. |
| 어느 합격 기준을 씁니까? | `designation.operating_criterion`에서 `stored_pass_facts`, `model_criterion`과 `pass_criterion`을 따라갑니다. 현장 근거에 따른 허용은 [field_evidence.permission](../backend/api/v2/field_evidence.py), 완성된 결과의 마지막 방어는 [pass_invariant.enforce와 enforce_line](../backend/api/v2/pass_invariant.py)입니다. |
| 이력에서 지금 남는 판정은 무엇입니까? | [stored_values.record와 photo](../backend/api/v2/stored_values.py)가 저장값을 읽고 `verdicts.photo`와 `verdicts.line`이 이력과 현재 사실에서 판정을 도출합니다. 취소 전의 값을 통째로 복원하지 않습니다. |
| 저장된 합격을 지금도 보여 주거나 보내도 됩니까? | [pass_stops.Stops.reason과 Stops.photo](../backend/api/v2/pass_stops.py)가 원장과 검사 사진에 같은 `CONDITIONS`를 적용합니다. `current`가 보류된 합격을 재검으로 바꿉니다. 라인 기록은 `decision_records.passes_for_everybody`와 `stands_now`를 봅니다. `recordedVerdict`는 당시 판정에만 씁니다. |

## 저장 위치와 잠금 순서

아래 경로는 서버 데이터 폴더 안의 예입니다. 프로젝트 안의 경로는 각 프로젝트 폴더를 기준으로 적었습니다.

| 범위 | 위치와 내용 | SQLite 저널 |
| --- | --- | --- |
| 프로젝트 | v2/catalog.sqlite의 meta, photos, jobs가 현재 상태입니다. v2/state.json은 이전 상태를 옮기는 출발점입니다. [photo_pages.metadata, records와 replace](../backend/api/v2/photo_pages.py) | 롤백 |
| 사진 | v2/photos와 v2/unlabeled에 원본을 두고 카탈로그에 사진 번호, 분할과 해시를 둡니다. [저장 규칙](../backend/api/v2/store.py) | 파일 이동은 별도 [복구 기록](../backend/api/v2/moves.py) |
| 검사 | v2/inspections 아래 각 검사의 run.sqlite에 사진별 결과와 사람의 조치를 둡니다. 실시간 검사의 watch_frames, watch_models와 임시 보관 폴더 .spool도 검사별입니다. 폴더에서 본 파일(arrivals)과 판정을 기다리는 사본의 목록은 같은 폴더의 intake.sqlite에 있으며 폴더를 확인하는 쪽만 추가합니다. [접수 기록](../backend/api/v2/watch_journal.py), [폴더 확인](../backend/api/v2/watch_looks.py) [검사 연결](../backend/api/v2/inspection.py) | 롤백 |
| 결정 기록 | v2/line-decisions.sqlite에 폴더·실시간·라인 판정, 조회표와 통보 대기열을 둡니다. [원장 연결](../backend/api/v2/decision_records.py) | 롤백 |
| 서버 폴더 | inspection-folders.sqlite는 감시할 폴더 등 입출력 등록부입니다. [registry](../backend/api/v2/inspection_folders.py) | 롤백 |
| 출력 사본 | inspection-copies.sqlite에 서버가 복사한 경로와 파일 정보를 남깁니다. [copy_records.connection](../backend/api/v2/copy_records.py) | 롤백 |
| 계정 | accounts/accounts.sqlite에 계정과 세션을 둡니다. [AccountStore](../backend/engine/shared_accounts.py) | 롤백 |
| 작업 | state/jobs/ledger.sqlite3에 실행 상태와 사건을 남깁니다. 결정 기록과 구분합니다. [저장소 점검](rebuild/backup-stores-report-2026-12-24.md) | WAL |

- `inspection.review_write`는 프로젝트 잠금 안에서 검사 파일을 먼저 엽니다. `decision_records.begin_run_write`가 결정 원장을 `mes`로 붙이고 `BEGIN IMMEDIATE`로 양쪽을 확보한 뒤 읽고 씁니다. 한쪽만 따로 커밋하거나 임의로 WAL로 바꾸지 마십시오.
- 원장과 카탈로그를 함께 쓸 때는 프로젝트 잠금 → 결정 원장 → 카탈로그 순서를 지킵니다. [photo_pages.upgrade](../backend/api/v2/photo_pages.py)는 카탈로그를 잡은 채 프로젝트 잠금을 다시 얻지 않습니다. 검사 시작의 등록 순서는 프로젝트 → 폴더 등록부 → 작업 원장입니다.
- 새 코드는 `store.project_lock` 아래에서 수 초 걸리는 일을 하지 마십시오. 잠금 안에서 필요한 값과 수정 번호를 확보하고, 학습·파일 복사·외부 전송은 밖에서 수행합니다. 저장 직전에 기준이 그대로인지 다시 확인합니다. `store.transaction`은 블록이 끝날 때까지 잠금을 유지합니다. 기존 `routes._import`에는 잠금 안에서 사진을 순회하는 구간이 남아 있으므로 새 작업의 본보기로 삼지 마십시오.

## 하나를 바꾸면 함께 바꿀 곳

| 변경 | 함께 확인할 곳 | 막아 주는 시험 |
| --- | --- | --- |
| 재검 사유 | [decision_reasons.MESSAGES](../backend/api/v2/decision_reasons.py), `pass_stops`, [line_timing.JUDGED_REASONS](../backend/line_timing.py)를 확인합니다. 모델이 판정했는지에 따라 판정 사유와 실패를 나눕니다. [안내 표](rebuild/design-recheck-guidance-2026-12-22.md)도 맞춥니다. | [시간 분류](../backend/tests/test_line_timing.py) · [PLC 응답](../integrations/tests/test_server_reasons.py) |
| 합격 보류 조건이나 출력 경로 | `pass_stops.CONDITIONS`와 판정 당시 근거를 추가합니다. 시험의 `STATES`, `NOT_ASKED` 또는 `WAYS_OUT`에 조건이나 출력을 등록합니다. | [출력별 판정](../backend/tests/test_one_verdict_at_every_exit.py) |
| 운영 알림 | [alert_retries.AlertKind](../backend/api/v2/alert_retries.py), `notice_body.ALERTS`, `alert_mail.TITLES`와 `ACTIONS`, [읽지 않은 알림](../backend/api/v2/unread_notices.py)을 맞춥니다. [OperationalNotices](../web/src/screens/operation/OperationalNotices.tsx)에 표시할 항목과 문구, 관리자 설명서도 확인합니다. | [통보 필드](../backend/tests/test_notice_fields_2026_12_23.py) · [화면](../web/e2e/operation-notices.spec.ts) |
| 프로젝트 키나 저장 기록 | [upgrade_changes](../backend/upgrade_changes.py)의 `SETTINGS`와 `RECORDS`에 설정과 기록을 나눕니다. DB와 표는 `STORES`, `TABLES`, 비교에서 제외하는 표는 `LEFT`를 확인합니다. | [되돌리기 비교](../backend/tests/test_upgrade_changes_2026_12_23.py) |
| 데이터 폴더의 파일 | [team_contents](../backend/team_contents.py)의 해당 위치 목록과 `team_restore`의 백업 제외·비밀값 처리 규칙을 검토합니다. 목록에 없는 파일은 백업에서 빠집니다. | [파일 이름](../backend/tests/test_team_contents_names_2026_12_23.py) |
| 쓰기 요청 필드 | [route_policy.APPROVAL_FIELDS](../backend/assistant/route_policy.py)에서 승인할 작업을 확인합니다. [approval_labels.FIELDS](../backend/assistant/approval_labels.py)에서 사람이 읽을 이름을 정하고 [approval_values](../backend/assistant/approval_values.py)에서 중첩값까지 최종 요청에 묶습니다. 비밀값은 표시하지 않습니다. | [승인값](../backend/tests/test_assistant_write_values.py) |
| API 경로 | 요청·응답과 [도우미 분류](../backend/assistant/catalogue.py)를 갱신하고 아래 생성기 세 개를 확인합니다. | [화면 계약](../web/src/api/contract.test-d.ts)과 생성기 검사 |
| CSV 열 | 공개된 선택 열도 이름·순서·위치를 유지합니다. 새 열은 기존 열 뒤에 추가하며 시간대가 붙은 시각 열을 맨 끝에 둡니다. | [공개 열 순서](../backend/tests/test_published_csv.py) |
| 기존 기록의 조회표 채우기 | [operation_trends](../backend/api/v2/operation_trends.py)에서 같은 기록의 조회·평가표 선택·대기 행이 달라지면 `LOOKUP_REVISION`, 집계 기초 행을 다시 만들면 `FILL_REVISION`을 올립니다. | [시작 후 채우기](../backend/tests/test_index_fill_2026_12_27.py) · [운영 추이](../backend/tests/test_v2_operation_trends.py) |
| 양품 이름표를 읽는 곳 | `store.normal_label`, `normal_names`, [verdict.project_normal_classes](../backend/api/v2/verdict.py)를 사용합니다. 새 호출부가 미검 기록을 어떻게 처리하는지 시험의 `CALLERS`에 분류합니다. | [양품 이름표 호출부](../backend/tests/test_good_label_readers_2026_12_24.py) |
| 시각 | 기록에는 UTC를 저장합니다. 화면과 날짜 경계는 [서버 현장 시간](../backend/site_time.py)과 [웹 현장 시간](../web/src/domain/siteTime.ts)을 씁니다. | [서버](../backend/tests/test_site_time_guard.py) · [웹](../web/src/domain/siteTimeGuard.test.ts) |
| 기록을 쓰는 중인 화면 | [읽기 대기](../backend/api/v2/record_wait.py)가 끝난 파일 잠금은 503 `record_file_in_use`, [판정 변경 반영 대기](../backend/api/v2/carried.py)는 503 `decision_change_pending`입니다. 빈 목록이나 성공으로 바꾸지 않습니다. | [잠긴 파일](../backend/tests/test_held_files_2026_12_27.py) · [화면 응답](../web/src/api/recordFiles.test.ts) · [시작 확인](../web/src/api/startCheck.test.ts) |

## 변경에 맞는 검사

[기여 안내](../CONTRIBUTING.md)의 환경에서 저장소 루트를 기준으로 실행합니다. 서버는 바꾼 영역의 시험 파일을 지정합니다. 경로와 형식을 바꾸면 생성기에서 `--check`를 빼고 생성한 뒤 변경을 검토하고 다시 검사합니다.

```bash
python -m pytest backend/tests/test_project_documents_2026_12_29.py -q
python scripts/generate_api_types.py --check
python scripts/generate_web_api_types.py --check
python scripts/generate_assistant_coverage.py --check
```

[웹 개발 검사](../README.md#개발-검사) 후 브라우저 시험은 `web/`에서 실행합니다. Chromium이 필요하면 `npx playwright install chromium`으로 준비합니다. 실제 서버를 띄울 때 `MV_E2E_PYTHON`에는 백엔드 Python의 절대 경로를 지정합니다. 실제 학습은 별도 엔진 환경도 필요합니다.

| 폴더 | 실행과 확인 대상 |
| --- | --- |
| `web/e2e/` | `npm run test:e2e`로 모의 자료를 쓰는 빌드 화면을 봅니다. |
| `web/e2e-http/` | `npm run test:e2e:http`로 실제 백엔드를 연결합니다. [실행 준비](../web/e2e-http/global-setup.ts)에서 `MV_E2E_ENGINE_PYTHON`을 확인합니다. |
| `web/e2e-team/` | `bash scripts/team-e2e.sh`로 임시 HTTPS 팀 서버에서 로그인과 저장을 확인합니다. |
| `web/e2e-assistant/` | `npm run test:e2e:assistant`로 팀 서버에 모의 공급자를 연결해 도우미를 확인합니다. |
| `web/e2e-windows/` | [Windows 클라이언트 작업](../.github/workflows/windows-client.yml)에서 [브라우저 설정](../web/playwright.windows.config.ts)에 따라 실행합니다. |
| `web/e2e-tour/` | 저장소 밖의 빈 절대 경로 `WALK`와 `SHOTS`, 빈 포트 `PORT`를 정하고 `bash e2e-tour/first-two-days.sh`로 첫 사용 과정을 기록합니다. |

라인 시험은 [연결 도구의 환경 준비](../integrations/README.md)와 [Windows 라인 PC 작업](../.github/workflows/line-windows.yml)을 따릅니다. [서비스 설치](../.github/workflows/installed-service.yml)와 [설치부터 제거까지](../.github/workflows/customer-life.yml)는 운영 자료와 분리한 환경에서 확인합니다.

## 이전 데스크톱 경로

루트의 `npm run dev`와 `npm run web`은 개발이 끝난 이전 제품 경로입니다. [Electron 진입점](../src/main/index.ts) → [백엔드 관리자](../src/main/supervisor.ts) → [호스트 어댑터](../src/renderer/services/hostAdapter.ts)를 따라갑니다. 이전 [학습 화면 상태](../src/renderer/stores/useTrainingStore.ts)와 서버의 작업 원장은 구분합니다. [흐름 편집기](../src/renderer/components/flowchart/FlowchartStudio.tsx)와 [흐름 엔진](../backend/engine/flowchart_engine.py)은 이전 검사 흐름을 읽을 때 참고합니다.

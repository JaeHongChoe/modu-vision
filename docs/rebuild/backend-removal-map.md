# 백엔드 삭제 지도

기준 커밋 `783018b3` · Linux Python 서버와 브라우저 · 분류, 검출, 분할. 기존 진단의 main 이후 테스트 파일 수가 바뀌어 이 브랜치에서 다시 셌다.

## 먼저 보존할 계약

프로젝트 ID와 경로, dataset index의 활성 revision, labelset ID, 이미지별 annotation JSON·mask PNG, checkpoint 및 평가 split을 고정한다. 학습 접수 시 project와 idempotency key를 원장에 묶고 진행·취소·재시작 복구·종료 확인 후 장치 반환을 검증한다. 단일/폴더 검사의 좌표와 판정, ONNX 입력·출력 및 라이선스 인벤토리는 각각 독립 검증 대상이다.

## 단계별 예상 감축

셀은 추적 파일 수/물리 줄 수다. B는 backend 제품·설정, T는 backend/tests 및 루트 conftest.py·pytest.ini, S는 scripts(검사 도구·fixture 포함), E는 Playwright spec, W는 전용 workflow, D는 docs, X는 외부 플랫폼/SDK 트리다. 0은 전용 파일을 배정하지 않았다는 뜻이다. 한 파일은 한 번만 센다.

|실행 순서|B|T|S|E|W|D|X|
|---|---:|---:|---:|---:|---:|---:|---:|
|1. Geti 플랫폼|11/2,178|12/2,049|8/1,255|1/186|1/95|1/57|10/527|
|2. AI 도우미|6/1,079|2/1,022|9/1,092|9/1,419|0/0|1/42|0/0|
|3. DICOM|3/225|3/426|2/102|4/556|0/0|0/0|0/0|
|4. 관리 실행·portable 업데이트|44/27,789|135/37,718|2/1,593|6/1,122|0/0|1/259|0/0|
|5. 런타임 팩|2/490|3/436|2/55|2/215|0/0|2/188|0/0|
|6. 네이티브 런타임·SDK|2/40|2/422|1/48|0/0|2/146|0/0|11/477|
|7. 현장 장치·서비스|30/7,670|33/6,240|10/713|16/2,407|0/0|4/170|0/0|
|8. OCR|3/927|3/352|2/54|7/1,329|0/0|1/32|0/0|
|9. 회전 검출|4/1,736|7/905|2/65|7/1,685|0/0|0/0|0/0|
|10. 회전 정렬|2/526|3/327|3/214|2/492|0/0|1/21|0/0|
|11. 화질 개선|2/892|4/706|2/52|1/47|0/0|0/0|0/0|
|12. 결함 GAN|4/1,317|7/737|2/47|1/43|0/0|0/0|0/0|
|13. 패치 분류|4/837|9/936|0/0|3/421|0/0|0/0|0/0|
|14. 특수 모델 공통 제어|6/1,021|9/1,489|0/0|2/119|0/0|0/0|0/0|
|15. 원격·분산|22/6,956|29/6,506|1/324|1/54|0/0|1/67|0/0|
|16. Electron localhost helper·기존 웹 실행기|18/4,055|17/4,147|8/1,286|0/0|2/130|2/309|0/0|
|17. 계정·공유 서버·팀 검수|7/2,160|8/2,155|1/18|6/1,208|0/0|1/36|0/0|
|18. 선택 사항 · 이상검출|13/1,660|15/1,979|2/96|1/37|0/0|0/0|0/0|

제품·설정 기준 **419/129,380** → 이상검출 유지 **249/69,482**, 선택 단계까지 제거 **236/67,822**.

백엔드 테스트·설정 기준 **692/150,909** → 이상검출 유지 **406/84,336**, 선택 단계까지 제거 **391/82,357**.

잔여치는 전용 파일 전체를 걷어낸 시나리오다. 혼합 파일에 남은 삭제 대상 분기와 향후 대체 코드의 줄 수는 계산할 수 없어 포함된 상태다. 전용 테스트 안에 잔존 기능을 보호하는 단언이 있으면 먼저 분리하므로 실제 감축량은 달라진다.

## 단계 실행과 승인 조건

각 단계는 먼저 진입 차단·기존 자료 읽기, 이어서 호출부 분리, 마지막에 전용 파일과 CI 항목 삭제로 나눈다. 뒤 단계에 있는 import도 해당 단계의 파일을 제거하기 전에 수정한다. 각 변경에서 해당 절의 파일을 `python -m pytest -q`로 실행한다. API 변경은 `python scripts/generate_api_types.py`로 생성 후 `--check`로 검증한다. 생성기는 `scripts/generate_api_types.py:125–147`에서 등록된 핸들러의 타입 힌트를 읽으므로 라우터 하나를 빼도 이름이 같던 **다른** 모델의 TS 이름이 바뀔 수 있다.

- **1–3.** Geti는 main:773 등록과 private child의 시작·정지, `geti:` 모델 해석(flowchart_engine:80–89)을 함께 끊는다. 기존 bindings.sqlite3와 준비·학습 operation ID의 처리 방침을 확인한다. getitune 라이브러리 채택은 별도 결정이다. 도우미는 main:728–729, DICOM은 :733을 해제한다. DICOM thumbnail·decoder 경로만 잘라 PNG/JPEG의 인덱스와 썸네일을 재검증한다.
- **4a.** flowchart의 일반 router decorator를 먼저 복원한다(:114,289,311,402,1345). :79–80의 모델 조회·템플릿 재할당, :98의 엔진 관찰, :180–200의 파일 관측을 분리하되 잠금, flush, atomic replace, 예외 시 정리를 보존한다. `test_flowchart_drafts.py` 및 `test_flowchart_model_verification.py`로 확인한다.
- **4b.** dataset:8–11,33의 이미지·파일·SQLite 래퍼, :566,918,1413의 라우트, compute:35,70,91,122,143,161,251과 accounts:90,106,121,171의 decorator를 해제한다. 함수 반환값과 기술적 접근제어는 각 handler에 남긴다. `test_dataset_import_contract.py`, `test_shared_accounts.py`, `test_compute_inventory.py`를 이 시점에 검증한다.
- **4c.** main:304–312 요청 scope와 :784–799 bind, :632–670 상태 진단, :439–489 시작·종료 observer를 걷어낸 뒤 전용 모듈을 제거한다. 초기화 시 로컬 학습·가져오기 복구, 종료 시 실제 child 정리까지 유지한다. `job_observation`, `job_store`, `job_scheduler`, `shared_scheduler`는 제품 원장·장치 lease다. `test_service_s1_02.py`, `test_service_s1_03.py`, `test_service_s1_04.py`의 로컬 접수·취소·종료·예약 반환 사례를 계속 실행한다. 기존 stdin EOF 전용 lifespan 사례는 Linux 종료 신호 사례로 바꾼다.
- **5–6.** product_delivery:102,108의 pack 조회·설치와 RuntimePackInput, export의 pack/SDK 복사 분기를 먼저 제거한다. 단일 모델 `routes_export.py:747–758`에서 `exporter.py:997–998`의 ONNX 생성까지 유지한다. 세 과제 각각 모델을 내보내 ONNX Runtime으로 같은 사진을 읽고 클래스, box, mask와 원래 결과를 비교한 후 SDK 워크플로를 제거한다.
- **7.** 장치·서비스 등록 main:745–747,767과 product_delivery:143–327의 operator·queue/replay를 먼저 끊고 capture → field protocol → daemon/SCM → fleet 순서로 지운다. 단계마다 단일 사진 및 폴더 검사 실행·CSV 결과가 재현되어야 한다. `routes_inspections.py:592,753,869,914`의 run/row/finish/export와 inspection_history.sqlite3는 보존한다. operator_reviews.sqlite3, agents.sqlite3, inspection_service.sqlite3, capture-groups DB의 이력 내보내기는 별도 승인 대상이다.
- **8–14.** main:753–755,758,764–765에서 각 모델의 router 하나씩 제거한다. 이어 모델 목록, 요청 Literal, 준비·학습·평가 dispatch, 그래프 노드와 저장 모델 해석, exporter를 같은 family 단위로 축소한다. 세 과제의 공통 ID 판정이 `specialized_models.FLOW_TASKS`를 쓴다. 그 상수를 존치 코드로 옮긴 후에만 14단계를 실행한다. 이상검출 유지 시 공통 checkpoint 조회 중 필요한 부분도 먼저 옮긴다.
- **15.** compute:76–107의 SSH profile/probe와 :292의 reconnect를 끊고 training/evaluation/flow의 remote 분기를 제거한다. trainer:322,353,543,823의 분산 context·cancel·sampler·unwrap을 단일 프로세스 구현으로 치환한다. main:449–451에서 remote 복구만 제거한다. 원격 작업이 살아 있는 상태에서 lease를 해제하지 않도록 기존 진행 중 작업을 먼저 종료하거나 원격 운영자에게 인계한다.
- **16–17.** Linux 기동과 브라우저 업로드·이미지 읽기를 먼저 검증한다. localhost helper router 등록은 local_host/launcher:48–50, projects:213,216, project_assets:311이다. main:730,768에서 account/team router를 제거하기 전 브라우저 접근 경계와 요청별 프로젝트 선택을 확정한다. shared bearer/cookie, CSRF, membership 전제를 기존 방식 그대로 제거하면 프로젝트 접근 범위가 달라진다. annotation 저장에서는 편집 lease·review 상태 갱신만 분리하고 JSON/PNG의 동시 쓰기와 rollback을 보존한다.
- **18.** 소유자가 이상검출 지원을 종료하기로 한 경우에만 진행한다. 전용 router 없이 training, evaluation, flow, exporter가 task 값으로 분기한다. 정상 참조 이미지, 임계값, 기존 anomaly checkpoint의 보관·조회 정책을 정한 뒤 모델 선택지와 분기를 함께 걷어낸다.

**데이터 결정.** 실제 고객 DB는 조사하지 않았다. 기존 데이터 승계 여부, 읽기 전용 보관 기간, 이전 사용자·공유 프로젝트의 소유권 매핑, 단종 모델이 들어 있는 저장 플로우를 어떻게 표시할지는 소유자가 정한다. 승계 대상이면 데이터 사본에서 project.json, 원본 이미지/등록 경로, 활성 dataset/label revision, 마스크, 모델·평가 이력, ledger.sqlite3의 job/attempt/event를 대조하고 새 서버 재시작 뒤 그대로 열리는지 확인한다. 결정 전에는 서버의 삭제 작업이나 DB 마이그레이션을 실행하지 않는다.

**공통 통과 조건.** 독립된 임시 저장소에서 `docs/rebuild/api-journey.md`의 HTTP 여정과 `scripts/rebuild/journey_smoke.py`를 실행한다. 이 스모크는 분류 경로를 다룬다. 검출·분할, 폴더 검사, ONNX 재추론과 Linux 브라우저 접속은 별도 실행 항목이다. 라이선스는 `scripts/license_inventory.py`, `third_party/`, `docs/model-license-matrix.md`, `backend/tests/test_service_s6_01.py`를 유지하고 제거한 의존성과 개별 가중치의 출처를 대조한다. 공유 ci.yml과 release.yml의 실행 목록, requirements/lock, package.json, CODE_GUIDE의 참조도 단계별로 갱신한다.

**측정 경계.** git ls-files -z의 파일을 read_bytes().splitlines()로 집계했다. Geti upstream gitlink는 추적 항목 하나·본문 0줄이다. backend Python 전체를 ast.parse한 뒤 함수 내부를 포함한 Import/ImportFrom의 상대 경로를 정규화해 유입과 테스트 결합을 계산했다. 파일 소속과 삭제 순서는 전용 경로·테스트 목적·코드와 이 그래프에 근거한 추정이다. 동적 import, 문자열 CLI, 패키지 안에 복사되는 Python, HTTP/TS 호출은 정적 유입에 잡히지 않는다. 외부 목록은 전용 후보와 직접 참조의 집계이며 전체 프런트 삭제량은 제외했다. 혼합 파일은 남는 것으로 계산했다. 표의 테스트는 제거 이후의 검증 계획이다.

## 파일 목록과 결합

각 단계에서 파일 목록은 디렉터리별로 묶었다. 각 목록의 경로는 해당 디렉터리 기준이다. “유입”은 남는 backend 제품 파일에서 해당 단계 모듈로 들어오는 정적 import의 정확한 행이다(backend/ 기준). 함수 내부·TYPE_CHECKING import도 포함한다. 다른 삭제 단계에서의 참조는 단계 간 선행 수정 대상으로 따로 표시했다.

### 1. Geti 플랫폼

- 제품 디렉터리별 파일/줄 — backend/api 1/432 · backend/platforms/geti 10/1,746
- `backend/api/` routes_platform_geti.py · `backend/platforms/geti/` __init__.py, activity.py, bindings.py, client.py, dataset_transfer.py, inspection.py, installation.py, model_runtime.py, policy.py, runtime.py
- `backend/tests/` geti_platform_application, geti_platform_authority, geti_platform_authority_images, geti_platform_dataset_transfer, geti_platform_flow, geti_platform_flow_boundary, geti_platform_installation, geti_platform_jobs, geti_platform_jobs_activity, geti_platform_model_runtime, geti_platform_runtime, geti_platform_runtime_build (테스트 단축명은 test_이름.py)
- `scripts/` build_geti_runtime.py, geti-package-runtime.cjs, geti-platform.cjs · `scripts/e2e/` geti-platform.spec.ts · `scripts/qa/` geti_browser_model_results.cjs, geti_integrated_cycle.py, geti_packaged_ui.cjs · `scripts/tests/` geti-package-runtime.test.cjs, geti-platform.test.cjs
- `.github/workflows/` ci-geti-platform.yml · `docs/` geti-platform.md · `platforms/geti/` README.md, UPSTREAM-NOTICES.md, upstream, upstream.lock.json · `platforms/geti/runtime/` correlation.py, image_input.py, network_guard.py, server.py, sitecustomize.py, worker_status.py
- 생성 타입에 연결된 요청·응답 모델 — AdoptBody, PredictBody, PrepareBody, StartBody, TrainBody, WeightsBody
- 유입 — api/routes_flowchart:562,660,793,809,1396,1470,1532 · api/routes_inspections:84,191,559 · engine/flowchart_engine:82,89 · main:78,574,575,578
- 잔존 검증 — `backend/tests/test_flowchart_model_verification.py` `backend/tests/test_dataset_import_contract.py`

### 2. AI 도우미

- 제품 디렉터리별 파일/줄 — backend/api 2/181 · backend/engine 4/898
- `backend/api/` routes_assistant.py, routes_assistant_tasks.py · `backend/engine/` assistant_log.py, assistant_qualification.py, assistant_run.py, assistant_tasks.py
- `backend/tests/` assistant_run_log, assistant_tasks (테스트 단축명은 test_이름.py)
- `scripts/e2e/` assistant-chatgpt-setup.spec.ts, assistant-common-errors.spec.ts, assistant-config-wait.spec.ts, assistant-confirmed-split.spec.ts, assistant-continuous-preparation.spec.ts, assistant-diagnostics.spec.ts, assistant-easy-use-supplemental.spec.ts, assistant-task-plan.spec.ts, browser-local-assistant-provider.spec.ts · `scripts/e2e/fixtures/` localAssistantBackend.py, localAssistantBrowser.ts, localAssistantHelper.cjs · `scripts/qa/` assistant-safe-storage.cjs, chatgpt-account-acceptance.cjs, chatgpt-native.cjs · `scripts/tests/` assistant-safe-storage-qa.test.cjs, chatgpt-account-acceptance.test.cjs, local-assistant-provider-fixture.test.cjs
- `docs/` assistant-tasks.md
- 생성 타입에 연결된 요청·응답 모델 — AssistantRunEntry
- 존치 테스트 중 직접 import 수정 대상 — embedded_label_quality
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci-fast.yml:61 · ci.yml:58,245,246,482
- 유입 — api/routes_flow_evaluation:52 · automation/catalog:14 · engine/dataset_metadata:222 · engine/job_store:197 · engine/migration_guard:138 · main:98,99,102,184
- 다른 단계의 유입 — api/routes_model_operations:72,88,89,100 · api/shared_authorization:13
- 잔존 검증 — `backend/tests/test_project_workspace.py`

### 3. DICOM

- 제품 디렉터리별 파일/줄 — backend 1/2 · backend/api 1/36 · backend/engine 1/187
- `backend/api/` routes_dicom.py · `backend/engine/` dicom_input.py · `backend/` requirements-dicom.txt
- `backend/tests/` dicom_compressed_decoders, dicom_input, dicom_thumbnails (테스트 단축명은 test_이름.py)
- `scripts/e2e/` dicom-empty-owned-abort.spec.ts, dicom-first-frame-thumbnail-owned-abort.spec.ts, dicom-integrity-rle.spec.ts, dicom-runtime-pack.spec.ts · `scripts/e2e/fixtures/` dicom_control.py · `scripts/tests/` dicom-owned-capture.test.cjs
- 생성 타입에 연결된 요청·응답 모델 — ViewRequest
- 존치 테스트 중 직접 import 수정 대상 — service_s3_01, service_s3_01_index, service_text_encoding
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:194
- 유입 — api/routes_dataset:32,1210,1448 · api/routes_flow_workspace:20 · api/routes_label_candidates:12 · engine/annotation_formats:327 · engine/compute_label_results:36 · engine/data_workbench:19 · engine/dataset_index:325 · engine/dataset_loaders:35 · engine/dataset_metadata:31 · engine/foundation_labeling:76 · engine/grouped_dataset_views:14 · engine/industrial_adapters:31 · engine/korean_condition_vlm:13 · engine/label_candidate_providers:12 · engine/training_engine:176,559 · main:111
- 다른 단계의 유입 — engine/original_owned_UI_ancillary_request:390 · platforms/geti/dataset_transfer:75 · remote/evaluation_cohort:173 · remote/specialist_inference:6
- 잔존 검증 — `backend/tests/test_dataset_loaders.py`

### 4. 관리 실행·portable 업데이트

- 제품 디렉터리별 파일/줄 — backend/engine 44/27,789
- `backend/engine/` _runtime_path_guard.c, application_launch_controller.py, application_launch_execution.py, application_launch_handshake.py, application_launch_lease.py, application_launch_quiescence.py, application_node_writer_authority.py, application_owned_cpu_child_relay.py, application_preflight_child_relay.py, application_shutdown_transaction.py, application_store_writer_archive.py, application_store_writer_closure.py, approved_paired_restore.py, global_migration.py, historical_control_schema.py, historical_job_binding.py, installed_home_adoption.py, live_control_migration.py, live_remote_control.py, live_specialist_control.py, original_current_project_request.py, original_desktop_auth_denial.py, original_fresh_startup.py, original_included_current_project.py, original_lock_acquisition.py, original_owned_UI_ancillary_request.py, original_owned_account_request.py, original_owned_flow_execution_request.py, original_owned_flow_request.py, original_owned_selected_compute_request.py, original_owned_telemetry_socket_request.py, original_preflight_sweep_outcome.py, original_request_activity.py, original_shared_auth_denial.py, original_shared_current_project.py, original_shared_required_flow.py, owned_stdin_lifetime.py, required_flow_http_capture.py, required_flow_passive_capture.py, runtime_update.py, staged_canary_frozen_execution.py, staged_update_canary.py, startup_recovery_outcomes.py, startup_thread_lifetime.py
- `backend/tests/` controls_original_included_current_project.py, application_admitted_exit_scheduling, application_authentication_entry_contention, application_backend_end_lifetime, application_backend_intent_composition, application_backend_registration_ack, application_bootstrap_publication_contention, application_cached_bootstrap_deadline, application_controller_main_exit, application_cpu_publication_admission, application_cpu_reserve_transition_deadline, application_cpu_writer_lifetime, application_damaged_frame_fixture_contract, application_drain_transition_busy, application_final_drain_diagnostic, application_frozen_cpu_entry_deadline, application_frozen_cpu_settlement_busy, application_frozen_service_authentication_deadline, application_launch_agent_environment, application_launch_controller, application_launch_electron, application_launch_execution, application_launch_frozen_execution, application_launch_handshake, application_launch_inspection_snapshot, application_launch_lease, application_launch_quiescence, application_launch_quiescence_bridge, application_native_original_process_exit, application_node_socket_type_identity, application_node_writer_authority, application_original_recovery_reason, application_owned_cpu_child_relay, application_owned_cpu_controller_relay, application_owned_cpu_node_relay, application_owned_source_cpu_relay_actual, application_preflight_child_relay, application_preflight_child_relay_actual, application_preflight_socket_identity, application_runtime_home_paths, application_start_identity, application_store_writer_closure, application_terminal_drain_closing, application_transition_entry_deadline, application_writer_control_paths, approved_paired_restore, final_drain_stderr_transport, installed_home_adoption, original_account_role_parent_binding, original_authenticated_unselected_denial, original_current_project_request, original_current_summary_saved_metadata, original_desktop_auth_denial, original_fresh_startup, original_job_list_lock_binding, original_middleware_configuration, original_owned_UI_ancillary_reads_lifetime, original_owned_account_request_lifetime, original_owned_ancillary_project_context, original_owned_divergent_draft_write, original_owned_flow_change_history_lifetime, original_owned_flow_draft_write, original_owned_flow_lifetime, original_owned_global_UI_read_controls, original_owned_internal_image_read, original_owned_job_event_poll_lifetime, original_owned_library_no_revision, original_owned_model_verification_guards, original_owned_model_verification_lifetime, original_owned_mounted_UI_read_cohort, original_owned_populated_package_library, original_owned_populated_provenance_UI_lifetime, original_owned_preflight_list_lifetime, original_owned_prepared_patch_catalog, original_owned_preview_role_denial, original_owned_run_export_lifetime, original_owned_superseded_flow_draft, original_owned_telemetry_periodic_lifetime, original_owned_telemetry_server_close_lifetime, original_owned_telemetry_socket_lifetime, original_owned_telemetry_stream_event_cap_lifetime, original_owned_telemetry_task_instance_binding, original_preflight_sweep_outcome, original_request_activity_witness, original_request_route_projection, original_resident_execution_resources, original_selected_profile_generation, original_shared_auth_denial, original_shared_current_request, original_telemetry_connection_send_join, original_thumbnail_lock_binding, original_unchanged_flow_save_lifetime, owned_health_diagnostic, owned_health_failure_diagnostic, owned_stdin_lifetime, owned_stdin_node_transport, portable_update_review, required_flow_capture_runtime_snapshot, required_flow_current_capture_cohort, required_flow_current_source_cohort, required_flow_http_capture, required_flow_http_framework, required_flow_http_readback, required_flow_http_readback_source, required_flow_native_wire_graph, required_flow_original_worker_start_ticks, required_flow_passive_startup_binding, required_flow_save_export, required_flow_saved_record_fence, required_flow_selected_gpu_uuid, required_flow_shared_authorized_continuation, runtime_update_application_prefix_slices, runtime_update_large_file_readinto, runtime_update_namespace_names, runtime_update_native_parent_strings, runtime_update_overlap_intent, runtime_update_parallel_intent, runtime_update_parallel_namespace, runtime_update_parallel_namespace_fastpath, runtime_update_recovery, runtime_update_safe_path_bound_regex, runtime_update_small_file_reads, runtime_update_small_native_readinto, runtime_update_unlinked_clone_elision, runtime_update_unlinked_path_guard, staged_canary_frozen_execution, staged_update_canary, startup_recovery_outcomes, startup_thread_lifetimes, telemetry_original_task_lifetime, service_s6_04, bounded_history_live_telemetry, store_closure_terminal_validation, telemetry_startup_caller_wiring, writer_guard_finalization (테스트 단축명은 test_이름.py)
- `scripts/ci/` canary_unknown_observer.py, test_canary_unknown_observer.py · `scripts/e2e/` portable-abort-recovery.spec.ts, portable-home-refusal.spec.ts, portable-pending-handoff.spec.ts, portable-status-recovery.spec.ts, portable-update-review.spec.ts, native-update-layout.spec.ts
- `docs/operations/` offline-portable-update.md
- 존치 테스트 중 직접 import 수정 대상 — _source_cpu_completion_boundary, bounded_settled_history, errors_request_admission, first_unsupported_origin_diagnostic, flow_open_additional_route_labels, flow_writer_lifetime, flowchart_partial_cancel, frozen_canonical_main_startup, frozen_openvino_discovery, global_migration, global_restore_recovery, global_schema_scratch_ownership, historical_control_schema, historical_job_binding, live_control_migration, live_update_inspection, migration_guard_writer_ownership, native_update_layout, owned_ancillary_failure_attribution, portable_flow_history, privileged_reader_ownership, shutdown_private_registry_publication, terminal_failed_artifact_history, terminal_operation_history, terminal_runtime_history, warm_scoped_get_lifetime, worker_preflight_writer_lifetime
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:81,114,118,159,161,162,163,166,167,168,169,171,172,173,269,270,271,325,326,327,328,329,330,331,332,333,334,335,336,337,338,339,340,341,342,343,344,345,346,347,348,349,350,351,352,354,355,356,357,358,359,360,361,362,363,364,365,366,368,369,370,371,372,373,374,375,376,377,378,379,380,381,388
- 유입 — api/routes_compute:4 · api/routes_data_workbench:3 · api/routes_dataset:8,9,10,11 · api/routes_dataset_imports:9,281 · api/routes_dataset_metadata:3 · api/routes_dataset_versions:9 · api/routes_export:13,45 · api/routes_flow_workspace:2,3 · api/routes_flowchart:10,11,12,67,68,1497 · api/routes_image_library:16 · api/routes_job_events:17 · api/routes_onboarding:16 · api/routes_product_delivery:2 · api/routes_project:34,35 · api/routes_project_preferences:1 · api/routes_provenance:3 · api/routes_training:13,118,933,1106,1159,1211,1278 · api/routes_workers:85,166 · api/websocket_telemetry:31 · contracts/context:93 · engine/class_rename:34 · engine/config_audit:24 · engine/data_backup_job:148 · engine/data_restore_job:250 · engine/dataset_import_job:431 · engine/dataset_index:38 · engine/dataset_loaders:15 · engine/dataset_metadata:9,10 · engine/dataset_summary:3 · engine/evaluation_history:3 · engine/flow_executor:4 · engine/flow_package:23 · engine/flow_package_runtime:4,223 · engine/flow_preflight:38 · engine/flow_workspace:3 · engine/flowchart_engine:67 · engine/global_store_paths:67,137 · engine/grouped_dataset_views:7 · engine/job_store:12,15 · engine/local_training_worker:53,418,436 · engine/migration_guard:3,105 · engine/product_delivery:3,4,23 · engine/project_labelsets:19,20 · engine/project_migration:10 · engine/project_preferences:3 · engine/retained_preprocessors:9 · engine/runtime_deadline:6 · engine/runtime_process_control:12 · engine/shared_scheduler:3,4,40 · engine/source_text:11 · engine/terminal_runtime_history:312 · engine/worker_preflight:409,459,486,491,512 · engine/workflow_impact:3,4 · main:35,282,304,305,306,307,308,309,310,311,350,359,404,439,463,480,647,784,786,788,790,792,794,796,798,801,803,869,907
- 다른 단계의 유입 — api/routes_accounts:12 · api/routes_team_data:2 · api/shared_authorization:15,16,277 · engine/runtime_deployment:11 · engine/shared_accounts:16,17 · engine/specialist_training_queue:155,157 · engine/team_data:8,9 · remote/coordinator:9,126,598,905 · remote/operations:5,927,955 · remote/profiles:4,6 · remote/worker:1087
- 잔존 검증 — `backend/tests/test_backend_lifespan_cleanup.py` `backend/tests/test_flowchart_drafts.py` `backend/tests/test_dataset_summary.py`

### 5. 런타임 팩

- 제품 디렉터리별 파일/줄 — backend/engine 2/490
- `backend/engine/` runtime_pack.py, runtime_pack_store.py
- `backend/tests/` runtime_pack_installation, runtime_pack_inventory, runtime_pack_studio (테스트 단축명은 test_이름.py)
- `scripts/e2e/fixtures/` runtime_pack_control.py · `scripts/e2e/` runtime-pack-installation.spec.ts, runtime-pack-picker-cancel.spec.ts · `scripts/` runtime_pack.py
- `docs/operations/` optional-openvino-runtime-pack.md · `docs/` runtime-pack-inventory.md
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:192,193
- 유입 — api/routes_product_delivery:104,114 · engine/product_delivery:217
- 다른 단계의 유입 — engine/application_store_writer_closure:324
- 잔존 검증 — `backend/tests/test_exported_inference_verdict.py`

### 6. 네이티브 런타임·SDK

- 제품 디렉터리별 파일/줄 — backend/engine 2/40
- `backend/engine/` native_runtime_bridge.py, native_sdk.py
- `backend/tests/` sdk_cancellation, runtime_deadline_sdk (테스트 단축명은 test_이름.py)
- `scripts/tests/` test_windows_sdk_build_layout.py
- `.github/workflows/` linux-sdk.yml, windows-sdk.yml · `native_runtime/` CMakeLists.txt, README.md, VisionRuntime.cs, VisionRuntime.csproj, build_native.py, cancel.cpp, execute.cpp, predict.cpp, vision_runtime.cpp, vision_runtime.h, vision_runtime.hpp
- 존치 테스트 중 직접 import 수정 대상 — binary_export_resources, flow_batch_cli, native_multifamily_runtime, openvino_runtime, product_delivery, runtime_deadline_tree, runtime_optimization_api, runtime_precision_approval, runtime_target_profiles, runtime_workspace_retention
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:249,250,260 · windows-native.yml:106
- 유입 — engine/flow_package:318
- 다른 단계의 유입 — engine/gan_package_runtime:36
- 잔존 검증 — `backend/tests/test_exported_inference_verdict.py` `backend/tests/test_packaged_license_texts.py`

### 7. 현장 장치·서비스

- 제품 디렉터리별 파일/줄 — backend/api 4/718 · backend/engine 26/6,952
- `backend/api/` routes_capture_intake.py, routes_fleet.py, routes_model_operations.py, routes_runtime_services.py · `backend/engine/` camera_adapters.py, camera_admission.py, capture_drift.py, capture_groups.py, capture_intake.py, edge_runtime.py, field_adapters.py, fleet.py, fleet_agent.py, fleet_secret_store.py, inspection_service.py, managed_service.py, model_operations.py, native_autostart.py, operations_delivery.py, operations_review.py, operations_worker.py, runtime_deployment.py, service_bootstrap.py, service_capture_groups.py, service_listener_security.py, service_runtime.py, windows_inspection_service.py, windows_scm_registration.py, intake_sampling.py, protocol_exercise.py
- `backend/tests/` camera_admission_provenance, camera_sdk_contract, capture_group_deadline_delivery, capture_intake, daemon_command_preparation, daemon_lifecycle, e01_service_capture_groups, edge_runtime, field_adapters, field_export_layouts, fleet, fleet_emergency_rollback, fleet_reopen_metadata, fleet_secret_store, frozen_inspection_service_dispatch, inspection_endurance, inspection_service, inspection_service_loopback_delivery, managed_service, managed_service_child_environment, managed_service_exit, managed_service_first_read, managed_service_initial_identity, runtime_deployment_connection_lifetime, runtime_deployment_sqlite_handles, service_e01, service_e06, service_s5_01, service_s5_02, service_s5_03, service_s5_04, service_s5_05, service_s5_06 (테스트 단축명은 test_이름.py)
- `scripts/acceptance/` inspection_endurance.py · `scripts/e2e/` camera-input-identity.spec.ts, capture-intake-closure.spec.ts, field-protocols.spec.ts, fleet-actual-rollout.spec.ts, fleet-credential-migration.spec.ts, fleet-emergency-rollback.spec.ts, inspection-service-lifecycle-controls.spec.ts, inspection-service-studio-exit.spec.ts, operations-candidate-flow.spec.ts, operations-manual-handoff.spec.ts, operations-observability.spec.ts, review-queue-content.spec.ts, review-queue-handoff.spec.ts, review-queue-lifecycle.spec.ts, review-queue-open-project-handoff.spec.ts, review-queue-progress-lifecycle.spec.ts · `scripts/e2e/fixtures/` capture_intake_records.py, fleet-child-lifetime.cjs, fleet-cleanup.cjs, fleet_runtime.py, review_queue_reports.py, review_queue_stale_origin.py · `scripts/tests/` fleet-child-lifetime.test.cjs, fleet-cleanup.test.cjs · `scripts/` verify-edge-deployment.cjs
- `docs/` camera-adapters.md, camera-inputs.md, field-protocols.md, fleet-rollout.md
- 생성 타입에 연결된 요청·응답 모델 — ApplyRequest, CandidateFlowPreparationRequest, CaptureGroupPolicyRequest, CredentialMigrationRequest, DeployRequest, DriftReferenceRequest, EmergencyRollbackRequest, FieldAdapterConfig, LegacyImpactReport, ModelQualificationRequest, OperationsPolicy, RegisterRequest, RolloutActionRequest, RolloutAdvanceRequest, RolloutPauseRequest, RolloutRequest, SamplingPolicyRequest, ScmConfiguration, TargetRequest, backend__api__routes_capture_intake__AdoptRequest, backend__api__routes_capture_intake__ReviewRequest, backend__api__routes_fleet__RollbackRequest, backend__api__routes_model_operations__RunRequest, backend__api__routes_runtime_services__RollbackRequest
- 존치 테스트 중 직접 import 수정 대상 — inspection_abrupt_exit_fixture, archive_nested_scopes, extension_integration_review, extension_root_lane_review, flow_export_release, frozen_canonical_main_startup, heldout_split_formats, inspection_daemon_recovery, inspection_process_recovery, inspection_queue, intake_lineage, model_operations, model_operations_real_cycle, multiclass_label_inference, native_autostart, operations_deployment_flow, operations_policy_revision, operations_review_handoff, operations_security_review, policy_qualification, product_delivery, runtime_lifecycle_review, runtime_precision_approval, runtime_release_evidence, runtime_target_profiles, service_e04, service_integrity, service_legacy_impact, service_release_eligibility, service_s0_06, service_s1_07, service_s3_09_extensions, service_s3_10, service_s5_07, service_s5_08_drift, service_s5_08_feedback, service_s5_09, service_s6_10, sqlite_schema, sqlite_wal, whole_flow_approval, whole_flow_runtime_review, whole_flow_service, workflow_lifecycle
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:80,83,124,157,158,188,196,221,223,266,285,286,307,308,312,314,401 · windows-native.yml:60,71,72,76,78,92,94,113,114,118,119
- 유입 — api/routes_data_workbench:214,222,234 · api/routes_export:50 · api/routes_product_delivery:13 · contracts/extensions:108 · engine/config_audit:143,161 · engine/derived_adoption:15 · engine/flow_package:22 · engine/flow_package_runtime:150 · engine/flow_preflight:145 · engine/flowchart_schema:65 · engine/input_adapters:38 · engine/intake_lineage:12 · engine/model_deployments:30,67,234 · engine/openvino_runtime:342 · engine/product_delivery:290,325,336,343,352 · main:40,72,84,85,86,917,921
- 다른 단계의 유입 — api/routes_assistant_tasks:106 · engine/application_launch_execution:284 · engine/original_owned_flow_request:201,584,1084 · engine/staged_canary_frozen_execution:349 · engine/staged_update_canary:414 · remote/package_parity:201
- 잔존 검증 — `backend/tests/test_flowchart_engine.py` `backend/tests/test_audit_inspection_csv.py`

### 8. OCR

- 제품 디렉터리별 파일/줄 — backend/api 1/287 · backend/engine 2/640
- `backend/api/` routes_ocr.py · `backend/engine/` ocr.py, ocr_recipe.py
- `backend/tests/` extension_ocr_flow_evidence, ocr, ocr_api (테스트 단축명은 test_이름.py)
- `scripts/e2e/fixtures/` ocr_korean_data.py, ocr_package_readback.py · `scripts/e2e/` ocr-actual-training.spec.ts, ocr-alphabet-prepare-controls.spec.ts, ocr-empty-workbench-controls.spec.ts, ocr-fitting-content.spec.ts, ocr-prepared-unsent-handoff.spec.ts, ocr-saved-truth-project-handoff.spec.ts, ocr-truth-error-cancel-lifecycle.spec.ts
- `docs/` ocr-recognition-recipe.md
- 생성 타입에 연결된 요청·응답 모델 — OCREvaluateRequest, OCRManifestRequest, OCRPredictRequest, OCRPrepareRequest, OCRTrainRequest
- 존치 테스트 중 직접 import 수정 대상 — archive_nested_scopes, compute_job_api, family_warm_start, flow_class_evidence, flow_model_handoff, flow_writer_lifetime, openvino_runtime, p04_training_api, product_training_workflow, service_s3_10, service_s4_06, service_s4_08, workflow_lifecycle
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:200
- 유입 — api/routes_evaluation_history:113 · api/routes_model_execution:44 · engine/execution_recipe:43,88,123 · engine/flowchart_engine:1479 · engine/openvino_runtime:196,233,254 · engine/prepared_family_datasets:32,62 · engine/training_engine:531,575 · engine/training_provenance:211 · main:89
- 다른 단계의 유입 — engine/model_operations:278 · engine/specialist_automated_trials:37 · engine/specialized_models:43,153 · engine/specialized_warm_start:61 · remote/specialist_inference:18
- 잔존 검증 — `backend/tests/test_annotation_formats.py`

### 9. 회전 검출

- 제품 디렉터리별 파일/줄 — backend/api 1/590 · backend/engine 3/1,146
- `backend/api/` routes_rotated_detection.py · `backend/engine/` rotated_detection.py, rotated_label_reuse.py, yolo_obb_adapter.py
- `backend/tests/` audit_rotated_reuse, rotated_detection, rotated_detection_api, rotated_detection_lifecycle_evidence, rotated_multi, yolo_obb_cpu_device_contract, service_s4_07_evaluation_contract (테스트 단축명은 test_이름.py)
- `scripts/e2e/fixtures/` yolo_obb_data.py, yolo_obb_package_readback.py · `scripts/e2e/` obb-center-fit-empty-reset.spec.ts, obb-center-fit-invalid.spec.ts, obb-face-irregular-empty-reset.spec.ts, obb-face-irregular-invalid.spec.ts, obb-fitting-project-handoff.spec.ts, obb-mode-fit-source-change-error.spec.ts, yolo-obb-closure.spec.ts
- 생성 타입에 연결된 요청·응답 모델 — FitBoxRequest, ManifestRequest, backend__api__routes_rotated_detection__EvaluateRequest, backend__api__routes_rotated_detection__PredictRequest, backend__api__routes_rotated_detection__PrepareRequest, backend__api__routes_rotated_detection__TrainRequest
- 존치 테스트 중 직접 import 수정 대상 — archive_nested_scopes, class_rename, extension_adapter_review, family_warm_start, flow_model_handoff, object_direction, service_s4_07, service_s4_08
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:234,277,282,405 · windows-native.yml:103
- 유입 — api/routes_dataset:1570 · api/routes_evaluation_history:118 · api/routes_model_execution:44 · api/routes_training_workspace:188 · engine/class_rename:513 · engine/data_workbench:291 · engine/evaluation_evidence:9 · engine/execution_recipe:44,91,138 · engine/flow_operators:68 · engine/flowchart_engine:1410,1511,1972,2463 · engine/openvino_runtime:196,236 · engine/prepared_family_datasets:35,65 · engine/training_engine:534,578 · engine/training_provenance:215 · main:97
- 다른 단계의 유입 — engine/model_operations:282 · engine/specialist_automated_trials:48 · engine/specialized_models:46,157 · engine/specialized_warm_start:66 · local_host/location_recovery:353 · remote/specialist_inference:21
- 잔존 검증 — `backend/tests/test_detection_geometry_contract.py`

### 10. 회전 정렬

- 제품 디렉터리별 파일/줄 — backend/api 1/210 · backend/engine 1/316
- `backend/api/` routes_rotation.py · `backend/engine/` rotation.py
- `backend/tests/` rotation, rotation_lifecycle_evidence, rotation_parameterless_runtime (테스트 단축명은 test_이름.py)
- `scripts/e2e/fixtures/` retained_rotation_inspection.py, rotation_direction_data.py, rotation_package_readback.py · `scripts/e2e/` retained-rotation-inspection-package.spec.ts, rotation-actual-training.spec.ts
- `docs/` rotation-alignment.md
- 생성 타입에 연결된 요청·응답 모델 — ExportRequest, backend__api__routes_rotation__EvaluateRequest, backend__api__routes_rotation__PredictRequest, backend__api__routes_rotation__PrepareRequest, backend__api__routes_rotation__TrainRequest
- 존치 테스트 중 직접 import 수정 대상 — geometry_flow_completion, native_multifamily_runtime, p04_training_api, retained_preprocessor_binding, service_s4_08
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:268
- 유입 — api/routes_evaluation_history:106,107 · api/routes_model_execution:44 · engine/execution_recipe:43,85,118 · engine/flowchart_engine:2369 · engine/model_execution:43 · engine/openvino_runtime:196,227,257 · engine/training_engine:258,528,572 · engine/training_provenance:195 · main:104
- 다른 단계의 유입 — engine/original_owned_flow_request:584 · engine/required_flow_passive_capture:687 · engine/specialist_automated_trials:26 · engine/specialized_models:40,116 · engine/specialized_warm_start:57 · remote/specialist_inference:14
- 잔존 검증 — `backend/tests/test_flowchart_engine.py`

### 11. 화질 개선

- 제품 디렉터리별 파일/줄 — backend/api 1/410 · backend/engine 1/482
- `backend/api/` routes_enhancement.py · `backend/engine/` enhancement.py
- `backend/tests/` enhancement, enhancement_device_contract, enhancement_gan_lifecycle_evidence, enhancement_routes (테스트 단축명은 test_이름.py)
- `scripts/e2e/` enhancement-pair-closure.spec.ts · `scripts/e2e/fixtures/` enhancement_package_readback.py, enhancement_pair_data.py
- 생성 타입에 연결된 요청·응답 모델 — Evaluate, ImportPairs, Predict, Prepare, Train
- 존치 테스트 중 직접 import 수정 대상 — archive_nested_scopes, class_rename, family_warm_start, service_s4_09, workflow_lifecycle
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:278
- 유입 — api/routes_evaluation_history:101 · api/routes_model_execution:44 · api/routes_training_workspace:185 · engine/class_rename:512 · engine/execution_recipe:43,94,129 · engine/flowchart_engine:2364 · engine/model_execution:46 · engine/openvino_runtime:196,230 · engine/project_archive:575 · engine/training_engine:217,268,537,581 · engine/training_provenance:223 · main:90
- 다른 단계의 유입 — engine/specialist_automated_trials:63 · engine/specialized_models:48,123 · engine/specialized_warm_start:78 · remote/specialist_inference:29
- 잔존 검증 — `backend/tests/test_dataset_loaders.py`

### 12. 결함 GAN

- 제품 디렉터리별 파일/줄 — backend/api 1/469 · backend/engine 3/848
- `backend/api/` routes_defect_gan.py · `backend/engine/` defect_gan.py, gan_adoption_comparison.py, gan_package_runtime.py
- `backend/tests/` defect_gan, defect_gan_api, gan_adoption, gan_adoption_comparison, gan_generation_lifecycle_evidence, gan_generation_package, gan_source_composition (테스트 단축명은 test_이름.py)
- `scripts/e2e/fixtures/` gan_adoption_data.py, gan_generation_package_readback.py · `scripts/e2e/` gan-adoption-closure.spec.ts
- 생성 타입에 연결된 요청·응답 모델 — GANDownstreamComparisonRequest, GANEvaluateRequest, GANExportRequest, GANGenerateRequest, GANManifestRequest, GANPrepareRequest, GANTrainRequest, backend__api__routes_defect_gan__AdoptRequest
- 존치 테스트 중 직접 import 수정 대상 — archive_nested_scopes, execution_recipes, family_warm_start, flow_package_raster_parity, geometry_flow_completion, native_multifamily_runtime, runtime_deadline_tree, runtime_workspace_retention, service_s1_09
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:253,279,406
- 유입 — api/routes_evaluation_history:60,61,63 · api/routes_model_execution:44 · engine/execution_recipe:44,97,100 · engine/model_execution:49 · engine/training_engine:265,540,585 · engine/training_provenance:219 · main:96
- 다른 단계의 유입 — engine/native_runtime_bridge:10 · engine/specialist_automated_trials:76 · engine/specialized_models:35 · engine/specialized_warm_start:74,118,122 · remote/specialist_inference:33
- 잔존 검증 — `backend/tests/test_classification.py`

### 13. 패치 분류

- 제품 디렉터리별 파일/줄 — backend/api 1/241 · backend/engine 3/596
- `backend/api/` routes_patch_classification.py · `backend/engine/` patch_classification.py, patch_evaluation_evidence.py, patch_preparation.py
- `backend/tests/` flowchart_patch_nodes, patch_classification, patch_execution_recipes, patch_export_native, patch_preparation, patch_preparation_api, patch_prepare_response, patch_training_scheduling, patch_warm_start_scope (테스트 단축명은 test_이름.py)
- `scripts/e2e/` patch-evaluation-target.spec.ts, patch-prepare-empty-invalid-controls.spec.ts, patch-prepare-reopen-error-controls.spec.ts
- 생성 타입에 연결된 요청·응답 모델 — RecipeFlowRequest, backend__api__routes_patch_classification__EvaluateRequest, backend__api__routes_patch_classification__PredictRequest, backend__api__routes_patch_classification__PrepareRequest, backend__api__routes_patch_classification__TrainRequest
- 존치 테스트 중 직접 import 수정 대상 — evaluation_archive_scope, service_s4_03
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:135,139 · windows-native.yml:40
- 유입 — api/routes_evaluation:72 · api/routes_model_comparisons:29 · api/routes_model_execution:44,89,212 · api/routes_training:39,1562,2355 · engine/automated_trials:99 · engine/execution_recipe:44,133 · engine/flowchart_engine:60,771,1862,2474 · engine/model_execution:40 · engine/trainer:74 · engine/training_engine:274 · engine/training_provenance:191 · engine/warm_start:123 · main:103
- 다른 단계의 유입 — engine/original_owned_flow_request:587,588,1703
- 잔존 검증 — `backend/tests/test_classification.py` `backend/tests/test_evaluation_integrity.py`

### 14. 특수 모델 공통 제어

- 제품 디렉터리별 파일/줄 — backend/engine 5/981 · backend/remote 1/40
- `backend/engine/` specialist_automated_trials.py, specialist_training_queue.py, specialized_models.py, specialized_training_jobs.py, specialized_warm_start.py · `backend/remote/` specialist_inference.py
- `backend/tests/` flow_specialized_api, live_specialist_control, specialist_automated_trials, specialist_cancel_observation, specialist_runtime_limits, specialist_training_queue, specialized_flow_export_route, specialized_training_jobs, terminal_specialist_history (테스트 단축명은 test_이름.py)
- `scripts/e2e/` service-s2-09-specialist-runtime-native.spec.ts, service-s2-09-specialist-runtime.spec.ts
- 존치 테스트 중 직접 import 수정 대상 — class_rename, execution_recipes, family_warm_start, parent_selector_summary, retained_preprocessor_binding, review_flow_lifecycle, runtime_optimization_api, service_s3_10, service_s4_07
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:136,140,141,323,395 · windows-native.yml:41
- 유입 — api/routes_automated_training:167 · api/routes_evaluation_history:71 · api/routes_export:48,591 · api/routes_flow_workspace:24 · api/routes_flowchart:64 · api/routes_inspections:37,102 · api/routes_model_comparisons:110 · api/routes_training:2363 · api/routes_training_workspace:182 · engine/automated_trials:320,558 · engine/class_rename:494 · engine/evaluation_history:300,359 · engine/flow_evaluation:23 · engine/flow_package:18,261 · engine/flow_package_runtime:17 · engine/flow_preflight:240 · engine/flow_workspace:12 · engine/intake_lineage:134 · engine/model_execution:62 · engine/portable_flow_history:20 · engine/retained_preprocessors:156 · engine/trainer:317 · engine/training_engine:505 · engine/training_workspace:138 · engine/warm_start:260,343,392
- 다른 단계의 유입 — api/routes_defect_gan:18,21,227,239 · api/routes_enhancement:191,198,240,293,318,320,343,347 · api/routes_ocr:19,22,186,198 · api/routes_rotated_detection:27,63,314,419,431,455,495,497 · api/routes_rotation:20,21,126,142 · engine/defect_gan:249 · engine/enhancement:273 · engine/gan_package_runtime:24 · engine/model_operations:182,460 · engine/ocr:390 · engine/operations_review:134 · engine/original_owned_flow_request:584 · engine/rotated_detection:574,749 · engine/rotation:193 · remote/operations:875 · remote/worker:913,947
- 잔존 검증 — `backend/tests/test_local_training_process.py`

### 15. 원격·분산

- 제품 디렉터리별 파일/줄 — backend/engine 2/179 · backend/remote 20/6,777
- `backend/engine/` distributed_training.py, remote_automated_trials.py · `backend/remote/` __init__.py, artifact_relocation.py, coordinator.py, detection_validation.py, distributed.py, distributed_worker.py, evaluation_cohort.py, file_replace.py, flow_preflight.py, operations.py, package_parity.py, preparation.py, process_control.py, profiles.py, recipe.py, snapshot.py, ssh_transport.py, training_state_transfer.py, transfer.py, worker.py
- `backend/tests/` distributed_compute, extension_remote_autodl, live_remote_control, remote_agent_forwarding_policy, remote_all_families, remote_compute_reliability, remote_coordinator, remote_debug_flow_upgrade, remote_detection_contract, remote_detection_validation, remote_evaluation_cohort, remote_operations, remote_package_parity, remote_portable_flow, remote_preparation, remote_pretrained_transfer, remote_profiles, remote_queue_shutdown_admission, remote_snapshot, remote_source_aliases, remote_terminal_receipt_identity, remote_training, remote_training_controls, remote_training_state_transfer, remote_worker, ssh_keychain_transport, terminal_remote_epoch_history, terminal_remote_history, terminal_remote_label_history (테스트 단축명은 test_이름.py)
- `scripts/e2e/` remote-resume-selection.spec.ts · `scripts/` verify-remote-compute-ui.js
- `docs/` REMOTE_COMPUTE.md
- 존치 테스트 중 직접 import 수정 대상 — backend_lifespan_cleanup, comparison_compute_target, comparison_metric_export, compute_capacity, compute_inventory, compute_job_api, compute_memory_budget, compute_queue, core_cohort_recipes, core_execution_recipes, detection_ap_contract, detection_geometry_contract, embedded_label_quality, embedded_search_strategy, evaluation_calibration_source, evaluation_source_handoff, execution_recipes, extension_training_api, flow_package, flowchart_execution_target, global_migration, inspection_execution_choice, inspection_retained_preprocessor_binding, live_control_migration, migration_guard_writer_ownership, operation_download_capability_scope, portable_flow_history, privileged_reader_ownership, product_delivery, release_delivery, retained_preprocessor_binding, selected_core_cohort_task, selected_flow_preflight, service_file_identity, service_s1_04, service_s1_06, service_s1_09, service_s2_09, service_score_contract, terminal_failed_artifact_history, terminal_operation_history, terminal_runtime_history, training_progress_history, version_metadata_registration, whole_flow_evaluation
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci-embedded-oss.yml:49,50 · ci.yml:142,143,144,145,146,147,201,306,315,322,392,393,394 · windows-native.yml:42,70,79
- 유입 — api/routes_automated_training:115,118 · api/routes_compute:14,15,137,220,230,233,329 · api/routes_evaluation:1268,1269,1278,1279,1280,1281,1324,1338,1371,1372,1578,1579,1863,1864 · api/routes_export:38,51,129,340,395,443,444,523,765,766 · api/routes_flowchart:1442,1443,1451,1483,1484,1485,1518,1519 · api/routes_inspections:246,262 · api/routes_model_comparisons:64,562,563 · api/routes_model_execution:16,77,158,159,160,161 · api/routes_product_delivery:73 · api/routes_training:44,363,895,917,1080,1472,1473,1766,1827,1922,1926,2041,2367 · api/routes_training_workspace:42,46,110,115 · engine/automated_trials:294,297,450,529 · engine/classification_label_quality:19,63 · engine/core_evaluation_recipe:7,8,18,39,93 · engine/flow_evaluation:63 · engine/flow_package:413 · engine/local_training_worker:28,724 · engine/portable_flow_history:18 · engine/product_delivery:164 · engine/runtime_process_control:14 · engine/terminal_operation_history:13 · engine/terminal_runtime_history:90,152,211 · engine/trainer:322,353,543,823 · main:449
- 다른 단계의 유입 — engine/dicom_input:159 · engine/global_migration:57,99,171 · engine/installed_home_adoption:243 · engine/live_control_migration:250 · engine/live_remote_control:91,92,182,183 · engine/original_fresh_startup:252 · engine/original_owned_UI_ancillary_request:393,2004 · engine/original_owned_flow_execution_request:196 · engine/original_owned_selected_compute_request:204,244,287,391,430,459,583,631 · engine/patch_evaluation_evidence:5 · engine/required_flow_passive_capture:668
- 잔존 검증 — `backend/tests/test_training_receipt_recovery.py` `backend/tests/test_local_training_process.py`

### 16. Electron localhost helper·기존 웹 실행기

- 제품 디렉터리별 파일/줄 — backend 4/795 · backend/local_host 14/3,260
- `backend/` local_web_app.py, local_web_runtime.py, local_web_state.py, web.py · `backend/local_host/` __init__.py, body_limit.py, client.py, controller.py, grants.py, launcher.py, lifecycle.py, linked_sources.py, location_identity.py, location_recovery.py, project_assets.py, projects.py, routes.py, staging.py
- `backend/tests/` local_host_body_limit, local_host_client, local_host_grants, local_host_launcher, local_host_linked_sources, local_host_remote_assistant, local_host_revocation, local_host_routes, local_host_selection_identity, local_host_service_gate, local_host_snapshot_writer, local_host_staging, local_web_app, local_web_backup_restore, local_web_cli, local_web_projects, local_web_state (테스트 단축명은 test_이름.py)
- `scripts/` local-web.cjs, verify_windows_packaged.cjs, watch_windows_packaged.py · `scripts/qa/` local-browser-acceptance.cjs · `scripts/tests/` local-browser-acceptance.test.cjs, local-web.test.cjs, test_watch_windows_packaged.py, windows-packaged.test.cjs
- `.github/workflows/` ci-local-browser.yml, windows-packaged.yml · `docs/` local-browser.md, windows-packaged-qualification.md
- 존치 테스트 중 직접 import 수정 대상 — automation_catalog, local_location_recovery, local_project_assets, project_update_registration
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:84,85,86,87,88,89,90,91,92,93,94,95,96,97,98,100,101
- 유입 — api/routes_dataset_imports:23 · api/routes_training_workspace:242 · api/websocket_telemetry:421
- 잔존 검증 — `backend/tests/test_dataset_import_source_authority.py` `backend/tests/test_project_workspace.py`

### 17. 계정·공유 서버·팀 검수

- 제품 디렉터리별 파일/줄 — backend 1/21 · backend/api 3/745 · backend/engine 2/932 · backend/local_host 1/462
- `backend/` accounts_cli.py · `backend/api/` routes_accounts.py, routes_team_data.py, shared_authorization.py · `backend/engine/` shared_accounts.py, team_data.py · `backend/local_host/` remote.py
- `backend/tests/` local_host_remote, shared_accounts, shared_security_review, shared_web_review, team_data, team_data_api, team_model_workflow, service_e05 (테스트 단축명은 test_이름.py)
- `scripts/e2e/` team-edit-lease-lifecycle.spec.ts, service-e05-gold-review.spec.ts, service-e05-image-open.spec.ts, service-e05-native-review.spec.ts, service-e05-review-race.spec.ts, shared-account-header-hydration.spec.ts · `scripts/` verify-shared-session.js
- `docs/` shared-project-server.md
- 생성 타입에 연결된 요청·응답 모델 — AccountState, ActorRequest, AssignmentRequest, BookRequest, Credentials, Enrollment, GoldPolicyRequest, IdentityEnrollment, LeaseRequest, Login, Membership, NewUser, OidcCallback, OidcStart, OwnedLeaseRequest, ProjectSelection, QualityProfileRequest, SettingsRequest, backend__api__routes_team_data__ReviewRequest
- 존치 테스트 중 직접 import 수정 대상 — annotation_recovery, archive_import_worker, automation_catalog, class_rename, draft_adoption_undo, e05_training_binding_contract, global_migration, global_restore_recovery, historical_control_schema, korean_condition_vlm, local_location_recovery, retained_preprocessor_binding, service_s1_07, service_s3_07, upgrade_authorization, version_metadata_registration
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:99,238,303 · windows-native.yml:67
- 유입 — api/routes_annotation:386,396,398,400,698,699 · api/routes_class_rename:15 · api/routes_data_workbench:195,205,361 · api/routes_dataset:47 · api/routes_dataset_metadata:158,275 · api/routes_dataset_versions:31,387 · api/routes_evaluation:1552 · api/routes_flow_evaluation:13 · api/routes_image_truth:9 · api/routes_label_suggestions:942,1059 · api/routes_mask_exchange:31 · api/routes_provenance:119 · api/routes_training_workspace:54 · engine/class_overrides:123 · engine/class_rename:28 · engine/dataset_metadata:262,265,271,283,315,331 · engine/dataset_usage:41 · engine/project_archive:390,527,558 · engine/training_provenance:12,105,253 · engine/workflow_impact:56 · main:73,107,586,593
- 다른 단계의 유입 — api/routes_assistant:15 · api/routes_capture_intake:11 · api/routes_model_operations:203 · api/routes_runtime_services:9 · engine/global_migration:55 · engine/original_current_project_request:291,423 · engine/original_owned_UI_ancillary_request:386,390,396,397,779,810,2406 · engine/original_owned_account_request:121,122,201,732 · engine/original_owned_flow_request:582,584,859 · engine/original_owned_telemetry_socket_request:265 · engine/original_shared_auth_denial:48 · engine/original_shared_current_project:97,98,99 · engine/original_shared_required_flow:49,50,51 · local_host/launcher:15 · platforms/geti/dataset_transfer:387 · web:76
- 잔존 검증 — `backend/tests/test_annotation_save_transactions.py` `backend/tests/test_project_annotation_isolation.py`

### 18. 선택 사항 · 이상검출

- 제품 디렉터리별 파일/줄 — backend/engine 1/47 · backend/engine/anomaly 12/1,613
- `backend/engine/anomaly/` __init__.py, cancellation.py, dino_export.py, dino_synthetic.py, evaluation.py, feature_extractor.py, metrics.py, normal_calibration.py, padim.py, patchcore.py, reconstruction.py, synthetic_defects.py · `backend/engine/` anomaly_split.py
- `backend/tests/` anomaly, anomaly_evaluation_evidence, anomaly_fit_cancellation, anomaly_flat_name_layout, anomaly_folder_case, anomaly_name_prefixes, anomaly_offline_reconstruction, anomaly_owned_evidence_output, anomaly_pixel_handoff, dino_anomaly_export, dino_anomaly_runtime_contract, dino_flow_threshold_precision, dino_synthetic_anomaly, dino_synthetic_training_interface, trainer_native_anomaly_payload (테스트 단축명은 test_이름.py)
- `scripts/e2e/` anomaly-calibration-closure.spec.ts · `scripts/e2e/fixtures/` anomaly_calibration_data.py, anomaly_package_readback.py
- 존치 테스트 중 직접 import 수정 대상 — core_cohort_recipes, core_execution_recipes, evaluation_integrity, family_warm_start, m12_e2e_integration, service_s4_05_calibration, service_score_contract, training_review_regressions, zero_escape_exporter
- 공유 workflow에서 전용 테스트·스크립트 경로를 직접 지명한 행 — ci.yml:219,220,254,274,404 · windows-native.yml:90,91,107
- 유입 — api/routes_evaluation:49 · engine/dataset_loaders:1127 · engine/exporter:38,127 · engine/flowchart_engine:47,48,49,50 · engine/industrial_adapters:35 · engine/score_contract:74,75 · engine/trainer:67,73,498,566,592 · engine/trainer_models:13
- 다른 단계의 유입 — remote/evaluation_cohort:701
- 잔존 검증 — `backend/tests/test_classification.py` `backend/tests/test_detection.py` `backend/tests/test_segmentation.py`

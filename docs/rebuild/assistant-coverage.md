# 도우미 API 적용 범위

`scripts/generate_assistant_coverage.py`로 팀 서버의 OpenAPI 계약에서 생성합니다.

| HTTP 작업 | 도구 | 위험 | 사람 승인 | 역할 | 프로젝트 작업 권한 | 직접 사용 이유 |
|---|---|---|---|---|---|---|
| `GET /api/v2/assistant/runs` | 직접 사용 | direct | — | 구성원 | read | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `POST /api/v2/assistant/runs` | 직접 사용 | direct | — | 구성원 | operate | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `POST /api/v2/assistant/runs/{rid}/answer` | 직접 사용 | direct | — | 구성원 | operate | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `POST /api/v2/assistant/runs/{rid}/approval` | 직접 사용 | direct | — | 구성원 | operate | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `POST /api/v2/assistant/runs/{rid}/cancel` | 직접 사용 | direct | — | 구성원 | operate | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `GET /api/v2/assistant/runs/{rid}/events` | 직접 사용 | direct | — | 구성원 | read | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `POST /api/v2/assistant/runs/{rid}/files` | 직접 사용 | direct | — | 구성원 | operate | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `GET /api/v2/assistant/settings` | 직접 사용 | direct | — | 관리자 | admin | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `PUT /api/v2/assistant/settings` | 직접 사용 | direct | — | 관리자 | admin | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `DELETE /api/v2/assistant/settings/key` | 직접 사용 | direct | — | 관리자 | admin | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `POST /api/v2/assistant/settings/test` | 직접 사용 | direct | — | 관리자 | admin | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `GET /api/v2/assistant/status` | 직접 사용 | direct | — | 구성원 | read | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `DELETE /api/v2/assistant/subscription` | 직접 사용 | direct | — | 구성원 | operate | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `GET /api/v2/assistant/subscription` | 직접 사용 | direct | — | 구성원 | read | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `GET /api/v2/assistant/subscription/admin` | 직접 사용 | direct | — | 관리자 | admin | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `PUT /api/v2/assistant/subscription/admin` | 직접 사용 | direct | — | 관리자 | admin | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `DELETE /api/v2/assistant/subscription/admin/{user_id}` | 직접 사용 | direct | — | 관리자 | admin | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `POST /api/v2/assistant/subscription/login` | 직접 사용 | direct | — | 구성원 | operate | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `POST /api/v2/assistant/uploads` | 직접 사용 | direct | — | 구성원 | operate | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `GET /api/v2/assistant/usage` | 직접 사용 | direct | — | 구성원 | read | 도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다. |
| `GET /api/v2/capabilities` | `v2_capabilities` | read | — | 구성원 | read | — |
| `GET /api/v2/home` | `home_summary` | read | — | 구성원 | read | — |
| `GET /api/v2/projects` | `list_projects` | read | — | 구성원 | read | — |
| `POST /api/v2/projects` | `create_project` | write | — | 구성원 | operate | — |
| `DELETE /api/v2/projects/{project_id}` | `delete_project` | destructive | 필수 | 관리자 | manage | — |
| `GET /api/v2/projects/{project_id}` | `get_project` | read | — | 구성원 | read | — |
| `PATCH /api/v2/projects/{project_id}` | `patch_project` | verdict | 필수 | 구성원 | operate | missRateTarget, targetReviewShare 변경은 담당자 권한이 필요합니다. |
| `GET /api/v2/projects/{project_id}/access` | `project_access` | read | — | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/access` | `set_access` | access | 필수 | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/access/assignment` | `assign_role` | access | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/artifact-audit` | `artifact_audit` | read | — | 관리자 | manage | — |
| `GET /api/v2/projects/{project_id}/decision-webhook` | `webhook_state` | read | — | 관리자 | manage | — |
| `PUT /api/v2/projects/{project_id}/decision-webhook` | `configure` | transfer | 필수 | 관리자 | admin | — |
| `POST /api/v2/projects/{project_id}/decision-webhook/test` | 직접 사용 | direct | — | 관리자 | admin | 등록된 외부 주소에 실제 요청을 보냅니다. |
| `GET /api/v2/projects/{project_id}/decisions` | `decisions` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/disk-usage` | `project_disk_usage` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/drift` | `drift_report` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/drift/thresholds` | `drift_thresholds` | verdict | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/enhancement/catalogue` | `enhancement_catalogue` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/enhancement/preview` | `preview_enhancement` | compute | — | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/enhancement/recipe` | `get_enhancement_recipe` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/enhancement/recipe` | `set_enhancement_recipe` | write | — | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/enhancement/training` | `paired_training` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/field` | `field_summary` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/field/candidates` | `send_candidate` | transfer | 필수 | 구성원 | review | — |
| `POST /api/v2/projects/{project_id}/field/compare/{model_id}` | `compare_field` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/field/holdout` | `freeze_holdout` | state | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/imports` | `import_photos` | upload | — | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/imports/reserve` | `reserve_import` | write | — | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/inference-keys` | `list_inference_keys` | read | — | 관리자 | manage | — |
| `POST /api/v2/projects/{project_id}/inference-keys` | 직접 사용 | direct | — | 관리자 | admin | 발급 응답에 생산 라인 비밀 키가 포함됩니다. |
| `DELETE /api/v2/projects/{project_id}/inference-keys/{kid}` | `revoke_inference_key` | access | 필수 | 관리자 | admin | — |
| `GET /api/v2/projects/{project_id}/inspection-folders` | `inspection_folders` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/inspections` | `list_inspections` | read | — | 구성원 | read | — |
| `DELETE /api/v2/projects/{project_id}/inspections/{jid}` | `delete_inspection` | destructive | 필수 | 관리자 | manage | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}` | `inspection_status` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/archive` | `inspection_archive_status` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/archive` | `archive_inspection` | write | 필수 | 관리자 | manage | — |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/cancel` | `cancel_inspection` | destructive | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/copy` | `copy_inspection` | transfer | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos` | `inspection_results` | read | — | 구성원 | read | — |
| `DELETE /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/decision` | `undo_inspection` | write | 필수 | 구성원 | inspect | — |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/decision` | `review_inspection` | write | 필수 | 구성원 | inspect | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/image` | `inspection_image` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/regions/{index}/decision` | `review_region` | write | 필수 | 구성원 | inspect | — |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/reports` | `create_inspection_report` | compute | — | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/results.csv` | `inspection_csv` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/rows` | 직접 사용 | read | — | 구성원 | read | 도우미는 같은 사진과 정렬을 inspection_results로 조회합니다. |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/watch/{action}` | `watch_control` | state | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/jobs/{job_id}` | `get_job` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/jobs/{job_id}/cancel` | `cancel_job` | destructive | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/label-exports/{format}` | `export_labels` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/label-imports` | `import_labels` | upload | — | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/label-imports/apply` | `import_staged_labels` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/label-imports/folder` | `import_labels_folder` | write | 필수 | 구성원 | label | — |
| `DELETE /api/v2/projects/{project_id}/labels` | `delete_label` | destructive | 필수 | 구성원 | operate | — |
| `PATCH /api/v2/projects/{project_id}/labels` | `rename_label` | verdict | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/labels` | `create_label` | write | — | 구성원 | label | — |
| `DELETE /api/v2/projects/{project_id}/labels/{label}` | 직접 사용 | destructive | — | 구성원 | operate | 도우미는 이름표를 쿼리로 받는 delete_label을 사용합니다. |
| `PATCH /api/v2/projects/{project_id}/labels/{label}` | 직접 사용 | write | — | 구성원 | label | 도우미는 이름표를 쿼리로 받는 rename_label을 사용합니다. |
| `PUT /api/v2/projects/{project_id}/line-decisions/{decision_id}/confirmation` | `confirm_line` | verdict | 필수 | 구성원 | inspect | — |
| `GET /api/v2/projects/{project_id}/line-decisions/{decision_id}/photo` | 직접 사용 | read | — | 구성원 | read | 작업자가 생산 라인 검토 화면에서 원본 크기의 사진을 확인합니다. |
| `GET /api/v2/projects/{project_id}/models` | `project_models` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/compare` | `compare_models` | compute | 필수 | 구성원 | operate | — |
| `DELETE /api/v2/projects/{project_id}/models/{model_id}` | `delete_model` | destructive | 필수 | 관리자 | manage | — |
| `PATCH /api/v2/projects/{project_id}/models/{model_id}` | `describe_model` | write | — | 구성원 | operate | — |
| `PUT /api/v2/projects/{project_id}/models/{model_id}/active` | `activate_model` | verdict | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/aligned-crop` | `align_part_crop` | upload | — | 구성원 | operate | — |
| `PUT /api/v2/projects/{project_id}/models/{model_id}/auto-ok` | `anomaly_auto_ok` | verdict | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/enhancement/audit` | `audit_enhancement` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/evaluations` | `model_evaluations` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/evaluations` | `reevaluate` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/evidence/photos/{photo_id}/{rendition}` | `model_photo` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/explanations/photos/{photo_id}` | `result_heatmap` | compute | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/explanations/uploads/{key}` | 직접 사용 | read | — | 구성원 | read | 업로드한 검사 사진의 판정 근거 이미지는 브라우저에 직접 표시합니다. |
| `GET /api/v2/projects/{project_id}/models/{model_id}/heatmaps/{key}` | `anomaly_heatmap` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/infer` | 직접 사용 | direct | — | 구성원 | operate | 생산 장비의 전용 키가 필요하며 결정·외부 통보 기록을 생성합니다. |
| `POST /api/v2/projects/{project_id}/models/{model_id}/inspections/folder` | `inspect_folder` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/inspections/upload` | `inspect_uploaded` | upload | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/inspections/watch` | `start_watch` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/label-queue` | `label_queue` | compute | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/ocr/fine-tune` | `fine_tune_ocr_reader` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/ocr/transcripts/import` | 직접 사용 | write | — | 구성원 | label | 문자 원문을 담은 CSV는 작업자가 직접 가져옵니다. |
| `GET /api/v2/projects/{project_id}/models/{model_id}/overlays/{key}` | `mask_overlay` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/package` | `download_model_package` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/photos/{photo_id}/transcript` | `get_ocr_transcript_status` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/models/{model_id}/photos/{photo_id}/transcript` | 직접 사용 | write | — | 구성원 | label | 원문을 공급자에게 보내지 않으므로 전사 수정은 작업자가 직접 합니다. |
| `POST /api/v2/projects/{project_id}/models/{model_id}/photos/{photo_id}/transcript/accept` | `accept_ocr_transcript` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/predict` | `predict` | upload | — | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/prelabel-calibration` | `get_prelabel_calibration` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/reports` | `create_model_report` | compute | — | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/results` | `model_results` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/ocr/readers` | `create_ocr_reader` | verdict | 필수 | 구성원 | operate | — |
| `DELETE /api/v2/projects/{project_id}/ocr/region-draft` | `delete_region_draft` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/ocr/region-draft` | `get_region_draft` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/ocr/region-draft` | `put_region_draft` | write | — | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/photos` | `list_photos` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/counts` | `photo_counts` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photos/delete` | `delete_photos` | destructive | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/photos/move` | `bulk_move` | write | — | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/photos/reindex` | `reindex_photos` | destructive | 필수 | 관리자 | manage | — |
| `POST /api/v2/projects/{project_id}/photos/verify` | `verify_photos` | read | — | 관리자 | manage | — |
| `DELETE /api/v2/projects/{project_id}/photos/{photo_id}` | `delete_photo` | destructive | 필수 | 구성원 | operate | — |
| `PATCH /api/v2/projects/{project_id}/photos/{photo_id}` | `patch_photo` | write | — | 구성원 | label | — |
| `PUT /api/v2/projects/{project_id}/photos/{photo_id}/annotation` | `put_annotation` | write | — | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/mask` | `get_mask` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/photos/{photo_id}/mask` | 직접 사용 | write | — | 구성원 | label | 브라우저에서 원본 위에 마스크를 그리고 직접 저장합니다. |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/mask/labelme` | `mask_labelme` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/ocr-proposals` | `find_ocr_regions` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/original` | `detection_original` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/prelabel` | `get_prelabel_photo` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photos/{photo_id}/prelabel/{job_id}/review` | `review_prelabel` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/preview` | `photo_preview` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/rotated-boxes` | `preview_oriented_boxes` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/smart-proposal` | `get_smart_proposal` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photos/{photo_id}/smart-proposal` | `create_smart_proposal` | compute | — | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/photos/{photo_id}/smart-proposal/{proposal_id}` | 직접 사용 | direct | — | 구성원 | label | 원본 위에 제안 마스크를 열고 작업자가 직접 판단합니다. |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/thumbnail` | `photo_thumbnail` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/prelabel-jobs` | `start_prelabel` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/report-jobs/{job_id}` | `report_status` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/report-jobs/{job_id}/{format}` | `download_report` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/retention` | `retention_settings` | read | — | 관리자 | manage | — |
| `PUT /api/v2/projects/{project_id}/retention` | `set_retention` | destructive | 필수 | 관리자 | admin | — |
| `GET /api/v2/projects/{project_id}/review` | `review_queue` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/review/actions` | `review_action` | state | 필수 | 구성원 | review | — |
| `GET /api/v2/projects/{project_id}/review/disagreements` | `disagreements` | read | — | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/review/field-settings` | `get_field_settings` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/review/field-settings` | `field_settings` | verdict | 필수 | 구성원 | manage | — |
| `POST /api/v2/projects/{project_id}/review/flag` | `flag_expert` | state | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/review/settings` | `get_review_settings` | read | — | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/review/settings` | `review_settings` | state | 필수 | 구성원 | manage | — |
| `POST /api/v2/projects/{project_id}/smart-embedding-jobs` | `start_embeddings` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/smart-embedding-jobs/{jid}` | `embedding_status` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/smart-embedding-jobs/{jid}/cancel` | `cancel_embeddings` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/smart-propagation` | `propagate_smart_prompt` | compute | — | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/synthetic` | `generate_synthetic_preview` | write | — | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/synthetic/{sample_id}/{asset}` | `synthetic_asset` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/training` | `start_training` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/training/catalogue` | `training_catalogue` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/training/estimate` | `training_estimate` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/training/estimate` | `candidate_training_estimate` | read | — | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/training/preflight` | `training_preflight` | compute | — | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/training/search` | `search_models` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/sample-project` | 직접 사용 | direct | — | 구성원 | operate | 개인 연습용 샘플 프로젝트는 시작 화면에서 사용자가 직접 만듭니다. |
| `GET /api/v2/server/disk-usage` | `server_disk_usage` | read | — | 관리자 | admin | — |
| `GET /api/v2/server/gpus` | `server_gpus` | read | — | 구성원 | read | — |
| `GET /api/v2/server/gpus/settings` | `get_gpu_settings` | read | — | 구성원 | read | — |
| `PUT /api/v2/server/gpus/settings` | `set_gpu_settings` | capacity | 필수 | 관리자 | admin | — |
| `GET /api/v2/server/inspection-folders` | `list_registered_folders` | read | — | 관리자 | admin | — |
| `POST /api/v2/server/inspection-folders` | 직접 사용 | direct | — | 관리자 | admin | 서버 파일에 접근할 경로는 관리자가 직접 등록합니다. |
| `DELETE /api/v2/server/inspection-folders/{identifier}` | 직접 사용 | direct | — | 관리자 | admin | 공유 폴더 접근 해제는 관리자가 직접 수행합니다. |
| `PATCH /api/v2/server/inspection-folders/{identifier}` | 직접 사용 | direct | — | 관리자 | admin | 다른 검사에서 참조하는 서버 경로의 이름은 관리자가 직접 변경합니다. |
| `GET /api/v2/server/member-allowances` | 직접 사용 | direct | — | 구성원 | read | 로그인한 계정의 허용량 잔여 상태는 화면에서 직접 확인합니다. |
| `GET /api/v2/server/original-transfers` | 직접 사용 | direct | — | 관리자 | admin | 설치 전체 프로젝트의 원본 이전 상태는 관리자 화면에서 확인합니다. |
| `GET /api/v2/server/queue` | `server_queue` | read | — | 관리자 | admin | — |

전체 175개 중 도구 137개.
프로젝트에 대한 실제 접근과 작업 권한은 제품 경로가 세션을 기준으로 확인합니다.

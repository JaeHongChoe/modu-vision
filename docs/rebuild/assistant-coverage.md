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
| `POST /api/v2/projects` | `create_project` | write | 필수 | 구성원 | operate | — |
| `DELETE /api/v2/projects/{project_id}` | `delete_project` | destructive | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}` | `get_project` | read | — | 구성원 | read | — |
| `PATCH /api/v2/projects/{project_id}` | `patch_project` | verdict | 필수 | 구성원 | operate | fieldSettings, missRateTarget, normalLabel, reviewThreshold, targetReviewShare 변경은 담당자 권한이 필요합니다. |
| `GET /api/v2/projects/{project_id}/access` | `project_access` | read | — | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/access` | `set_access` | access | 필수 | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/access/assignment` | `assign_role` | access | 필수 | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/access/owner` | 직접 사용 | destructive | — | 구성원 | admin | 프로젝트 소유권은 서버 관리자가 직접 이전합니다. |
| `GET /api/v2/projects/{project_id}/alert-mail` | `alert_mail_state` | read | — | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/alert-mail` | 직접 사용 | direct | — | 구성원 | manage | 메일 알림을 받을 주소는 담당자가 화면에서 직접 정합니다. |
| `GET /api/v2/projects/{project_id}/alert-mail/failures` | `alert_mail_failures` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/alert-mail/failures/{delivery_id}/retry` | 직접 사용 | direct | — | 구성원 | admin | 등록된 메일 주소로 실패한 운영 알림을 다시 보냅니다. |
| `POST /api/v2/projects/{project_id}/alert-mail/test` | 직접 사용 | direct | — | 구성원 | manage | 등록된 메일 주소로 실제 메일을 보냅니다. |
| `GET /api/v2/projects/{project_id}/artifact-audit` | `artifact_audit` | read | — | 관리자 | manage | — |
| `GET /api/v2/projects/{project_id}/decision-search` | `search_decisions` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/decision-summary` | `decision_summary` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/decision-webhook` | `webhook_state` | read | — | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/decision-webhook` | `configure` | transfer | 필수 | 구성원 | manage | — |
| `POST /api/v2/projects/{project_id}/decision-webhook/test` | 직접 사용 | direct | — | 구성원 | manage | 등록된 외부 주소에 실제 요청을 보냅니다. |
| `GET /api/v2/projects/{project_id}/decisions` | `decisions` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/defect-book` | `defect_book` | read | — | 구성원 | read | — |
| `DELETE /api/v2/projects/{project_id}/defect-book/classes` | 직접 사용 | write | — | 구성원 | manage | 불량 정의서는 담당자가 화면에서 기준 사진과 함께 직접 고칩니다. |
| `PUT /api/v2/projects/{project_id}/defect-book/classes` | 직접 사용 | write | — | 구성원 | manage | 불량 정의서는 담당자가 화면에서 기준 사진과 함께 직접 고칩니다. |
| `POST /api/v2/projects/{project_id}/defect-book/classes/references` | 직접 사용 | write | — | 구성원 | manage | 불량 정의서는 담당자가 화면에서 기준 사진과 함께 직접 고칩니다. |
| `DELETE /api/v2/projects/{project_id}/defect-book/classes/{cls}` | 직접 사용 | write | — | 구성원 | manage | 불량 정의서는 담당자가 화면에서 기준 사진과 함께 직접 고칩니다. |
| `PUT /api/v2/projects/{project_id}/defect-book/classes/{cls}` | 직접 사용 | write | — | 구성원 | manage | 불량 정의서는 담당자가 화면에서 기준 사진과 함께 직접 고칩니다. |
| `POST /api/v2/projects/{project_id}/defect-book/classes/{cls}/references` | 직접 사용 | write | — | 구성원 | manage | 불량 정의서는 담당자가 화면에서 기준 사진과 함께 직접 고칩니다. |
| `DELETE /api/v2/projects/{project_id}/defect-book/references/{ref}` | 직접 사용 | write | — | 구성원 | manage | 불량 정의서는 담당자가 화면에서 기준 사진과 함께 직접 고칩니다. |
| `GET /api/v2/projects/{project_id}/defect-book/references/{ref}` | 직접 사용 | read | — | 구성원 | read | 불량 정의서의 기준 사진은 화면에서 직접 봅니다. |
| `GET /api/v2/projects/{project_id}/designations` | `designations` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/disk-usage` | `project_disk_usage` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/drift` | `drift_report` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/drift/thresholds` | `drift_thresholds` | verdict | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/drift/watch` | `drift_watch_status` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/drift/watch/passes` | `drift_earlier_passes` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/drift/watch/recheck` | 직접 사용 | direct | — | 구성원 | manage | 보류하기 전의 자동 합격은 관리 담당자가 목록과 부품의 위치를 확인한 뒤 직접 다시 확인으로 보냅니다. |
| `POST /api/v2/projects/{project_id}/drift/watch/reference` | 직접 사용 | direct | — | 구성원 | manage | 변화 감지의 비교 기준은 관리 담당자가 운영 현황에서 직접 만듭니다. |
| `POST /api/v2/projects/{project_id}/drift/watch/release` | 직접 사용 | direct | — | 구성원 | manage | 변화 감지로 보류한 자동 합격은 관리 담당자가 원인을 확인하고 내용을 적어 직접 해제합니다. |
| `PUT /api/v2/projects/{project_id}/drift/watch/settings` | 직접 사용 | direct | — | 구성원 | manage | 변화 감지의 자동 합격 보류 시점은 관리 담당자가 운영 현황에서 직접 정합니다. |
| `GET /api/v2/projects/{project_id}/enhancement/catalogue` | `enhancement_catalogue` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/enhancement/preview` | `preview_enhancement` | compute | — | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/enhancement/recipe` | `get_enhancement_recipe` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/enhancement/recipe` | `set_enhancement_recipe` | write | 필수 | 구성원 | manage | — |
| `POST /api/v2/projects/{project_id}/enhancement/training` | `paired_training` | compute | 필수 | 구성원 | operate | — |
| `PUT /api/v2/projects/{project_id}/evaluation-sheet-capacity` | 직접 사용 | write | — | 구성원 | manage | 교대당 재검 한도는 담당자가 화면에서 직접 정합니다. |
| `GET /api/v2/projects/{project_id}/evaluation-sheet-preview` | 직접 사용 | read | — | 구성원 | read | 품목 평가표는 담당자가 화면에서 분모와 보류 사유를 직접 확인합니다. |
| `GET /api/v2/projects/{project_id}/evaluation-sheets` | 직접 사용 | read | — | 구성원 | read | 품목 평가표는 담당자가 화면에서 분모와 보류 사유를 직접 확인합니다. |
| `POST /api/v2/projects/{project_id}/evaluation-sheets` | 직접 사용 | write | — | 구성원 | manage | 품목 평가표는 담당자가 화면에서 분모와 보류 사유를 직접 확인합니다. |
| `GET /api/v2/projects/{project_id}/evaluation-sheets/{sheet_id}` | 직접 사용 | read | — | 구성원 | read | 품목 평가표는 담당자가 화면에서 분모와 보류 사유를 직접 확인합니다. |
| `POST /api/v2/projects/{project_id}/evaluation-sheets/{sheet_id}/reports` | 직접 사용 | compute | — | 구성원 | read | 품목 평가표는 담당자가 화면에서 분모와 보류 사유를 직접 확인합니다. |
| `GET /api/v2/projects/{project_id}/field` | `field_summary` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/field/candidates` | `send_candidate` | transfer | 필수 | 구성원 | review | — |
| `POST /api/v2/projects/{project_id}/field/compare/{model_id}` | `compare_field` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/field/holdout` | `freeze_holdout` | state | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/field/holdout/{decision_id}/image` | 직접 사용 | read | — | 구성원 | operate | 고정한 평가 사진은 모델 비교 화면에서 담당자가 직접 봅니다. |
| `GET /api/v2/projects/{project_id}/field/line-photos` | 직접 사용 | read | — | 구성원 | read | 사람이 확정한 라인 사진은 현장에서 배운 것 화면에서 원본과 함께 확인합니다. |
| `POST /api/v2/projects/{project_id}/imports` | `import_photos` | upload | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/imports/reserve` | `reserve_import` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/inference-keys` | `list_inference_keys` | read | — | 구성원 | manage | — |
| `POST /api/v2/projects/{project_id}/inference-keys` | 직접 사용 | direct | — | 구성원 | manage | 발급 응답에 생산 라인 비밀 키가 포함됩니다. |
| `DELETE /api/v2/projects/{project_id}/inference-keys/{kid}` | `revoke_inference_key` | access | 필수 | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/inference-keys/{kid}` | 직접 사용 | destructive | — | 구성원 | manage | 생산 라인 이름과 사진 도착 감시는 작업자가 직접 설정합니다. |
| `POST /api/v2/projects/{project_id}/inference-keys/{kid}/resume` | 직접 사용 | direct | — | 구성원 | manage | 운영 모델을 확인한 후 담당자가 라인 입력을 재개합니다. |
| `GET /api/v2/projects/{project_id}/inspection-folders` | `inspection_folders` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/inspection-folders/photos` | 직접 사용 | read | — | 구성원 | read | 검사를 시작하기 전에 고른 폴더의 사진 수는 시작 화면이 직접 읽습니다. |
| `GET /api/v2/projects/{project_id}/inspection-region` | `inspection_region` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/inspection-region` | 직접 사용 | direct | — | 구성원 | manage | 검사 영역과 가릴 영역은 담당자가 사진 위에 직접 그리고 사유를 적습니다. |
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
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/explanation` | 직접 사용 | read | — | 구성원 | read | 검사자가 재검 화면에서 모델이 본 곳의 지도를 켭니다. |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/explanation.png` | 직접 사용 | read | — | 구성원 | read | 검사자가 재검 화면에서 모델이 본 곳의 지도 그림을 겹쳐 봅니다. |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/handled` | 직접 사용 | direct | — | 구성원 | inspect | 사진이 없어 판정할 수 없는 기록입니다. 부품을 어떻게 처리했는지 아는 사람이 화면에서 직접 닫습니다. |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/image` | `inspection_image` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/pixels/{bx}/{by}.png` | 직접 사용 | read | — | 구성원 | read | 작업자가 화면의 사진 보기에서 포인터 아래 픽셀 값을 읽습니다. |
| `PUT /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/regions/{index}/decision` | `review_region` | write | 필수 | 구성원 | inspect | — |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/settlement` | 직접 사용 | write | — | 구성원 | manage | 이견 정리는 담당자가 두 판정을 화면에서 보고 사유를 직접 입력해 기록합니다. |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/view` | 직접 사용 | read | — | 구성원 | read | 작업자가 화면의 사진 보기에서 확대해 확인합니다. |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/view/base.jpg` | 직접 사용 | read | — | 구성원 | read | 작업자가 화면의 사진 보기에서 확대해 확인합니다. |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/view/{level}/{col}/{row}.jpg` | 직접 사용 | read | — | 구성원 | read | 작업자가 화면의 사진 보기에서 확대해 확인합니다. |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/reports` | `create_inspection_report` | compute | 필수 | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/results.csv` | `inspection_csv` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/rows` | 직접 사용 | read | — | 구성원 | read | 도우미는 같은 사진과 정렬을 inspection_results로 조회합니다. |
| `GET /api/v2/projects/{project_id}/inspections/{jid}/unjudged` | 직접 사용 | read | — | 구성원 | read | 중지한 검사가 판정하지 않은 사진의 이름은 검사 화면에서 확인합니다. |
| `POST /api/v2/projects/{project_id}/inspections/{jid}/watch/{action}` | `watch_control` | state | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/jobs/{job_id}` | `get_job` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/jobs/{job_id}/cancel` | `cancel_job` | destructive | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/label-draft-jobs/{jid}` | 직접 사용 | direct | — | 구성원 | read | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `POST /api/v2/projects/{project_id}/label-draft-jobs/{jid}/cancel` | 직접 사용 | direct | — | 구성원 | label | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `GET /api/v2/projects/{project_id}/label-drafts` | 직접 사용 | direct | — | 구성원 | read | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `POST /api/v2/projects/{project_id}/label-drafts/convert` | 직접 사용 | direct | — | 구성원 | label | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `POST /api/v2/projects/{project_id}/label-drafts/decide` | 직접 사용 | direct | — | 구성원 | label | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `GET /api/v2/projects/{project_id}/label-drafts/engines` | 직접 사용 | direct | — | 구성원 | read | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `GET /api/v2/projects/{project_id}/label-drafts/examples` | 직접 사용 | direct | — | 구성원 | read | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `POST /api/v2/projects/{project_id}/label-drafts/examples` | 직접 사용 | direct | — | 구성원 | label | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `POST /api/v2/projects/{project_id}/label-drafts/similar` | 직접 사용 | direct | — | 구성원 | label | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `GET /api/v2/projects/{project_id}/label-exports/{format}` | `export_labels` | read | — | 구성원 | export | — |
| `POST /api/v2/projects/{project_id}/label-imports` | `import_labels` | upload | — | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/label-imports/apply` | `import_staged_labels` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/label-imports/folder` | `import_labels_folder` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/label-imports/folders` | `label_import_folders` | read | — | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/label-quality` | `label_quality` | read | — | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/label-quality/settings` | 직접 사용 | write | — | 구성원 | manage | 라벨 일치 기준은 담당자가 화면에서 직접 바꿉니다. |
| `GET /api/v2/projects/{project_id}/label-quality/waiting` | 직접 사용 | read | — | 구성원 | manage | 두 사람 확인을 켜기 전에 설정 화면이 기다릴 이름표의 수를 보여 줍니다. |
| `GET /api/v2/projects/{project_id}/label-requests` | `list_label_requests` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/label-requests` | `ask_label_confirmation` | state | 필수 | 구성원 | review | — |
| `GET /api/v2/projects/{project_id}/label-requests/photo/{photo_id}` | 직접 사용 | read | — | 구성원 | read | 한 장의 현재 이름표와 고를 수 있는 제안은 확인 요청 창이 직접 읽습니다. |
| `GET /api/v2/projects/{project_id}/label-requests/{request_id}` | 직접 사용 | read | — | 구성원 | read | 요청할 때의 원래 박스와 마스크는 화면에서 사진과 함께 직접 확인합니다. |
| `POST /api/v2/projects/{project_id}/label-requests/{request_id}/withdraw` | 직접 사용 | write | — | 구성원 | review | 확인 요청의 취소는 요청한 사람이나 담당자가 화면에서 사유를 적어 직접 합니다. |
| `DELETE /api/v2/projects/{project_id}/labels` | `delete_label` | destructive | 필수 | 구성원 | operate | — |
| `PATCH /api/v2/projects/{project_id}/labels` | `rename_label` | verdict | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/labels` | `create_label` | write | 필수 | 구성원 | label | — |
| `DELETE /api/v2/projects/{project_id}/labels/{label}` | 직접 사용 | destructive | — | 구성원 | operate | 도우미는 이름표를 쿼리로 받는 delete_label을 사용합니다. |
| `PATCH /api/v2/projects/{project_id}/labels/{label}` | 직접 사용 | write | — | 구성원 | label | 도우미는 이름표를 쿼리로 받는 rename_label을 사용합니다. |
| `POST /api/v2/projects/{project_id}/line-answers/not-delivered` | 직접 사용 | direct | — | 구성원 | operate | 생산 장비가 전용 키로 합격 답을 제어기에 전달하지 못했다고 알립니다. |
| `POST /api/v2/projects/{project_id}/line-commissioning` | 직접 사용 | direct | — | 구성원 | operate | 라인 PC의 시운전 도구가 생산 장비의 전용 키로 시운전 기간을 엽니다. |
| `PUT /api/v2/projects/{project_id}/line-decisions/{decision_id}/confirmation` | `confirm_line` | verdict | 필수 | 구성원 | inspect | — |
| `GET /api/v2/projects/{project_id}/line-decisions/{decision_id}/pass-basis` | 직접 사용 | read | — | 구성원 | read | 합격에 부품 직접 확인이 필요한지는 생산 라인 검토 화면이 직접 읽습니다. |
| `GET /api/v2/projects/{project_id}/line-decisions/{decision_id}/photo` | 직접 사용 | read | — | 구성원 | read | 작업자가 생산 라인 검토 화면에서 원본 크기의 사진을 확인합니다. |
| `PUT /api/v2/projects/{project_id}/line-decisions/{decision_id}/settlement` | 직접 사용 | write | — | 구성원 | manage | 이견 정리는 담당자가 두 판정을 화면에서 보고 사유를 직접 입력해 기록합니다. |
| `GET /api/v2/projects/{project_id}/line-originals` | 직접 사용 | read | — | 구성원 | read | 라인 사진 보관 현황은 저장 공간과 운영 현황 화면에서 확인합니다. |
| `PUT /api/v2/projects/{project_id}/line-originals/settings` | 직접 사용 | direct | — | 관리자 | admin | 라인 사진의 보관 기간과 한도는 서버 관리자가 저장 공간 화면에서 직접 정합니다. |
| `GET /api/v2/projects/{project_id}/line-originals/{decision_id}` | 직접 사용 | read | — | 구성원 | read | 라인 사진의 보관 여부는 결정 기록 화면에서 사진과 함께 확인합니다. |
| `GET /api/v2/projects/{project_id}/line-response` | `line_response` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models` | `project_models` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/compare` | `compare_models` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/unseen` | 직접 사용 | read | — | 구성원 | operate | 두 모델이 학습하지 않은 사진의 수와 판정 차이는 담당자가 비교 화면에서 직접 확인합니다. |
| `POST /api/v2/projects/{project_id}/models/unseen` | 직접 사용 | compute | — | 구성원 | operate | 두 모델이 학습하지 않은 사진의 수와 판정 차이는 담당자가 비교 화면에서 직접 확인합니다. |
| `POST /api/v2/projects/{project_id}/models/unseen/stop` | 직접 사용 | compute | — | 구성원 | operate | 두 모델이 학습하지 않은 사진의 수와 판정 차이는 담당자가 비교 화면에서 직접 확인합니다. |
| `DELETE /api/v2/projects/{project_id}/models/{model_id}` | `delete_model` | destructive | 필수 | 관리자 | manage | — |
| `PATCH /api/v2/projects/{project_id}/models/{model_id}` | `describe_model` | write | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/acceleration` | `acceleration_status` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/models/{model_id}/acceleration` | 직접 사용 | write | — | 구성원 | manage | 이전 버전에서 남은 가속 실행 적용 기록은 프로젝트 담당자가 화면에서 직접 지웁니다. |
| `POST /api/v2/projects/{project_id}/models/{model_id}/acceleration/checks` | 직접 사용 | direct | — | 구성원 | operate | 동등성 확인은 서버의 처리 장치를 오래 쓰므로 작업자가 화면에서 직접 시작합니다. |
| `GET /api/v2/projects/{project_id}/models/{model_id}/acceleration/checks/{check_id}` | `acceleration_check` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/acceleration/checks/{check_id}/cancel` | 직접 사용 | direct | — | 구성원 | operate | 진행 중인 동등성 확인은 작업자가 화면에서 직접 취소합니다. |
| `PUT /api/v2/projects/{project_id}/models/{model_id}/active` | `activate_model` | verdict | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/aligned-crop` | `align_part_crop` | upload | — | 구성원 | operate | — |
| `PUT /api/v2/projects/{project_id}/models/{model_id}/auto-ok` | `anomaly_auto_ok` | verdict | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/calibration` | `calibration_preview` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/calibration` | 직접 사용 | direct | — | 구성원 | operate | 운영 모델 지정 담당자가 확인한 현장 사진의 전후 비교를 보고 사유를 입력해 판정 기준을 맞춥니다. |
| `POST /api/v2/projects/{project_id}/models/{model_id}/calibration/rollback` | 직접 사용 | direct | — | 구성원 | operate | 운영 모델 지정 담당자가 화면에서 사유를 입력하고 판정 기준 맞춤을 되돌립니다. |
| `GET /api/v2/projects/{project_id}/models/{model_id}/designation-preview` | `designation_preview` | compute | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/enhancement/audit` | `audit_enhancement` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/evaluation-charts` | `evaluation_charts` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/evaluations` | `model_evaluations` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/evaluations` | `reevaluate` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/evaluations/{evaluation_id}/missed` | `missed_evaluation_photos` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/evidence/photos/{photo_id}/{rendition}` | `model_photo` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/explanations/photos/{photo_id}` | `result_heatmap` | compute | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/explanations/photos/{photo_id}/map.png` | 직접 사용 | read | — | 구성원 | read | 작업자가 결과 화면에서 모델이 본 곳의 지도 그림을 겹쳐 봅니다. |
| `GET /api/v2/projects/{project_id}/models/{model_id}/explanations/uploads/{key}` | 직접 사용 | read | — | 구성원 | read | 업로드한 검사 사진의 판정 근거 이미지는 브라우저에 직접 표시합니다. |
| `GET /api/v2/projects/{project_id}/models/{model_id}/heatmaps/{key}` | `anomaly_heatmap` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/heatmaps/{photo_id}/flagged.png` | 직접 사용 | read | — | 구성원 | read | 작업자가 크게 보기에서 이상 영역의 원본 해상도 경계를 봅니다. |
| `POST /api/v2/projects/{project_id}/models/{model_id}/infer` | 직접 사용 | direct | — | 구성원 | operate | 생산 장비의 전용 키가 필요하며 결정·외부 통보 기록을 생성합니다. |
| `POST /api/v2/projects/{project_id}/models/{model_id}/inspections/folder` | `inspect_folder` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/inspections/upload` | `inspect_uploaded` | upload | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/inspections/watch` | `start_watch` | compute | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/label-queue` | `label_queue` | compute | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/ocr/fine-tune` | `fine_tune_ocr_reader` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/ocr/transcripts/import` | 직접 사용 | write | — | 구성원 | manage | 문자 원문을 담은 CSV는 작업자가 직접 가져옵니다. |
| `GET /api/v2/projects/{project_id}/models/{model_id}/overlays/{key}` | `mask_overlay` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/package` | `download_model_package` | read | — | 구성원 | export | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/photos/{photo_id}/transcript` | `get_ocr_transcript_status` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/models/{model_id}/photos/{photo_id}/transcript` | 직접 사용 | write | — | 구성원 | label | 원문을 공급자에게 보내지 않으므로 전사 수정은 작업자가 직접 합니다. |
| `POST /api/v2/projects/{project_id}/models/{model_id}/photos/{photo_id}/transcript/accept` | `accept_ocr_transcript` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/predict` | `predict` | upload | — | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/prelabel-calibration` | `get_prelabel_calibration` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/reports` | `create_model_report` | compute | 필수 | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/results` | `model_results` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/routing-forecast` | `routing_forecast` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/models/{model_id}/timing` | `model_timing` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/models/{model_id}/timing` | `measure_model_timing` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/ocr/readers` | `create_ocr_reader` | verdict | 필수 | 구성원 | operate | — |
| `DELETE /api/v2/projects/{project_id}/ocr/region-draft` | `delete_region_draft` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/ocr/region-draft` | `get_region_draft` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/ocr/region-draft` | `put_region_draft` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/operation-day` | `operation_day` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/operation-trends` | `operation_trends` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/operations-status` | `operations_status` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/operations-status/alerts/{delivery_id}/retry` | 직접 사용 | direct | — | 구성원 | admin | 등록된 수신 주소에 실패한 운영 알림을 다시 보냅니다. |
| `POST /api/v2/projects/{project_id}/operations-status/ledger-loss/acknowledge` | 직접 사용 | direct | — | 구성원 | manage | 담당자가 판정 기록 유실과 통보 중단 안내를 화면에서 직접 확인합니다. |
| `GET /api/v2/projects/{project_id}/operations-status/pass-copies` | `list_pass_copies` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/operations-status/pass-copies/acknowledge` | 직접 사용 | direct | — | 구성원 | manage | 합격 폴더에 없던 사본은 담당자가 해당 부품을 확인한 뒤 화면에서 직접 확인 내용을 기록합니다. |
| `PUT /api/v2/projects/{project_id}/operations-status/pass-criterion` | 직접 사용 | direct | — | 구성원 | operate | 운영 현황에서 담당자가 자동 합격 기준을 대조하고 사유를 직접 입력합니다. |
| `POST /api/v2/projects/{project_id}/operations-status/upgrade-notices/acknowledge` | 직접 사용 | direct | — | 구성원 | manage | 업데이트가 끄거나 되돌린 자동 합격 설정은 담당자가 알림을 읽은 뒤 화면에서 직접 확인합니다. |
| `PUT /api/v2/projects/{project_id}/operations-status/watch-limit` | 직접 사용 | direct | — | 구성원 | manage | 감시 지연을 알리는 기준은 담당자가 화면에서 직접 정합니다. |
| `PUT /api/v2/projects/{project_id}/pass-criterion` | 직접 사용 | direct | — | 구성원 | operate | 운영 모델 지정 담당자가 화면에서 사유를 입력하고 자동 합격 기준을 변경합니다. |
| `GET /api/v2/projects/{project_id}/photo-facets` | `photo_facets` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photo-organize/apply` | `apply_photo_info` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/photo-organize/assign` | `assign_photos` | write | 필수 | 구성원 | manage | — |
| `POST /api/v2/projects/{project_id}/photo-organize/csv` | 직접 사용 | write | — | 구성원 | label | 사진 정보 CSV는 작업자가 화면에서 미리 보고 직접 적용합니다. |
| `GET /api/v2/projects/{project_id}/photo-organize/people` | `assignable_people` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photo-organize/summary` | `photo_selection_summary` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photo-search` | `photo_search` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos` | `list_photos` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/counts` | `photo_counts` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photos/delete` | `delete_photos` | destructive | 필수 | 구성원 | manage | — |
| `POST /api/v2/projects/{project_id}/photos/exclude` | `exclude_photos` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/photos/excluded` | `excluded_photos` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photos/excluded/delete` | `purge_excluded` | destructive | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/photos/excluded/{photo_id}/thumbnail` | `excluded_thumbnail` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photos/move` | `bulk_move` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/photos/move/undo` | 직접 사용 | write | — | 구성원 | label | 되돌리기는 이름표를 붙인 사람이 사진 화면에서 바로 누릅니다. |
| `POST /api/v2/projects/{project_id}/photos/reindex` | `reindex_photos` | destructive | 필수 | 관리자 | manage | — |
| `POST /api/v2/projects/{project_id}/photos/reindex-preview` | 직접 사용 | read | — | 관리자 | manage | 재색인 전 사진 폴더의 변경 수량을 확인합니다. 대조 값은 승인 절차 안에서만 사용합니다. |
| `POST /api/v2/projects/{project_id}/photos/restore` | `restore_photos` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/photos/verify` | `verify_photos` | read | — | 관리자 | manage | — |
| `DELETE /api/v2/projects/{project_id}/photos/{photo_id}` | `delete_photo` | destructive | 필수 | 구성원 | label | — |
| `PATCH /api/v2/projects/{project_id}/photos/{photo_id}` | `patch_photo` | write | 필수 | 구성원 | label | — |
| `PUT /api/v2/projects/{project_id}/photos/{photo_id}/annotation` | `put_annotation` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/full.jpg` | 직접 사용 | read | — | 구성원 | read | 작업자가 화면의 사진 보기에서 확대해 확인합니다. |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/label-drafts` | 직접 사용 | direct | — | 구성원 | read | 작업자가 라벨링 화면에서 초안을 보고 직접 채택하거나 제외합니다. |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/mask` | `get_mask` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/photos/{photo_id}/mask` | 직접 사용 | write | — | 구성원 | label | 브라우저에서 원본 위에 마스크를 그리고 직접 저장합니다. |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/mask/labelme` | `mask_labelme` | read | — | 구성원 | export | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/ocr-proposals` | `find_ocr_regions` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/original` | `detection_original` | read | — | 구성원 | export | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/pixels/{bx}/{by}.png` | 직접 사용 | read | — | 구성원 | read | 작업자가 화면의 사진 보기에서 포인터 아래 픽셀 값을 읽습니다. |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/prelabel` | `get_prelabel_photo` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photos/{photo_id}/prelabel/{job_id}/review` | `review_prelabel` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/preview` | `photo_preview` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/region-preview.jpg` | 직접 사용 | read | — | 구성원 | read | 담당자가 검사 영역 화면에서 모델이 보는 사진을 직접 확인합니다. |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/rotated-boxes` | `preview_oriented_boxes` | read | — | 구성원 | export | — |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/smart-proposal` | `get_smart_proposal` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/photos/{photo_id}/smart-proposal` | `create_smart_proposal` | compute | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/photos/{photo_id}/smart-proposal/{proposal_id}` | 직접 사용 | direct | — | 구성원 | label | 원본 위에 제안 마스크를 열고 작업자가 직접 판단합니다. |
| `GET /api/v2/projects/{project_id}/photos/{photo_id}/thumbnail` | `photo_thumbnail` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/prelabel-jobs` | `start_prelabel` | compute | 필수 | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/queue/reservations/{job_id}/confirm-release` | 직접 사용 | direct | — | 관리자 | admin | 서버 관리자가 학습 종료와 장치 사용 여부를 대조한 뒤 확인 근거를 입력합니다. |
| `GET /api/v2/projects/{project_id}/reject-safety` | `reject_safety` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/removal-holds` | 직접 사용 | direct | — | 관리자 | manage | 삭제로 끝나는 합격 보류 건수는 삭제 확인 창에서 직접 확인합니다. |
| `GET /api/v2/projects/{project_id}/report-jobs/{job_id}` | `report_status` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/report-jobs/{job_id}/{format}` | `download_report` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/restored-state` | 직접 사용 | write | — | 구성원 | manage | 백업에서 복원한 상태는 담당자가 복원 시각을 보고 화면에서 직접 확인합니다. |
| `GET /api/v2/projects/{project_id}/retention` | `retention_settings` | read | — | 관리자 | manage | — |
| `PUT /api/v2/projects/{project_id}/retention` | `set_retention` | destructive | 필수 | 관리자 | admin | — |
| `GET /api/v2/projects/{project_id}/review` | `review_queue` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/review-pace` | 직접 사용 | manage | — | 구성원 | manage | 사람별 검토 시간은 프로젝트 담당자와 관리자가 화면에서 직접 확인합니다. |
| `POST /api/v2/projects/{project_id}/review/actions` | `review_action` | state | 필수 | 구성원 | review | — |
| `GET /api/v2/projects/{project_id}/review/disagreements` | `disagreements` | read | — | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/review/field-settings` | `get_field_settings` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/review/field-settings` | `field_settings` | verdict | 필수 | 구성원 | manage | — |
| `POST /api/v2/projects/{project_id}/review/flag` | `flag_expert` | state | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/review/label-check` | 직접 사용 | read | — | 구성원 | review | 독립 라벨은 맡은 사람이 화면에서 먼저 라벨을 보지 않고 직접 그립니다. |
| `POST /api/v2/projects/{project_id}/review/label-check` | 직접 사용 | write | — | 구성원 | review | 독립 라벨은 맡은 사람이 화면에서 먼저 라벨을 보지 않고 직접 그립니다. |
| `POST /api/v2/projects/{project_id}/review/label-check/agree` | 직접 사용 | write | — | 구성원 | review | 내가 찾은 불량을 이름표에 더할지는 맡은 사람이 사진을 보며 화면에서 직접 고릅니다. |
| `GET /api/v2/projects/{project_id}/review/questions` | 직접 사용 | read | — | 구성원 | label | 사진에 남긴 질문은 확정하는 사람이 사진 화면에서 직접 읽습니다. |
| `GET /api/v2/projects/{project_id}/review/questions/answers` | 직접 사용 | read | — | 구성원 | read | 받은 답은 물은 사람이 화면에서 직접 읽습니다. |
| `POST /api/v2/projects/{project_id}/review/questions/read` | 직접 사용 | write | — | 구성원 | read | 받은 답을 읽었다는 표시는 물은 사람이 화면에서 직접 남깁니다. |
| `GET /api/v2/projects/{project_id}/review/settings` | `get_review_settings` | read | — | 구성원 | manage | — |
| `PUT /api/v2/projects/{project_id}/review/settings` | `review_settings` | state | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/review/settings/raise` | 직접 사용 | read | — | 구성원 | manage | 두 사람 확인을 켜거나 끄기 전에 설정 화면이 이전 판정에 미치는 건수를 보여 줍니다. |
| `GET /api/v2/projects/{project_id}/smallest-defect` | 직접 사용 | read | — | 구성원 | read | 작업자가 보는 검토 화면이 필요한 배율을 정할 때만 읽습니다. |
| `PUT /api/v2/projects/{project_id}/smallest-defect` | 직접 사용 | write | — | 구성원 | manage | 찾아야 하는 가장 작은 불량의 크기는 담당자가 프로젝트 설정에서 직접 정합니다. |
| `GET /api/v2/projects/{project_id}/smallest-defect/model-inputs` | 직접 사용 | read | — | 구성원 | read | 학습된 모델의 입력 크기와 가장 작은 불량을 결과 화면에 표시할 때만 읽습니다. |
| `POST /api/v2/projects/{project_id}/smart-embedding-jobs` | `start_embeddings` | write | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/smart-embedding-jobs/{jid}` | `embedding_status` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/smart-embedding-jobs/{jid}/cancel` | `cancel_embeddings` | write | 필수 | 구성원 | label | — |
| `POST /api/v2/projects/{project_id}/smart-propagation` | `propagate_smart_prompt` | compute | 필수 | 구성원 | label | — |
| `GET /api/v2/projects/{project_id}/snapshots` | `list_snapshots` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/snapshots` | `create_snapshot` | write | 필수 | 구성원 | label | — |
| `DELETE /api/v2/projects/{project_id}/snapshots/{snapshot_id}` | `delete_snapshot` | destructive | 필수 | 구성원 | manage | — |
| `GET /api/v2/projects/{project_id}/snapshots/{snapshot_id}` | `snapshot_detail` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/snapshots/{snapshot_id}/export` | `export_snapshot` | read | — | 구성원 | export | — |
| `GET /api/v2/projects/{project_id}/start-check` | 직접 사용 | direct | — | 구성원 | read | 업그레이드 확인의 진행 정도는 화면이 직접 읽습니다. 확인 중인 프로젝트의 요청은 진행 정도가 적힌 응답을 받습니다. |
| `POST /api/v2/projects/{project_id}/synthetic` | `generate_synthetic_preview` | write | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/synthetic/{sample_id}/{asset}` | `synthetic_asset` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/training` | `start_training` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/training/catalogue` | `training_catalogue` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/training/estimate` | `training_estimate` | read | — | 구성원 | read | — |
| `POST /api/v2/projects/{project_id}/training/estimate` | `candidate_training_estimate` | read | — | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/training/preflight` | `training_preflight` | compute | — | 구성원 | operate | — |
| `POST /api/v2/projects/{project_id}/training/search` | `search_models` | compute | 필수 | 구성원 | operate | — |
| `GET /api/v2/projects/{project_id}/trainings` | `training_history` | read | — | 구성원 | read | — |
| `GET /api/v2/projects/{project_id}/trainings/{run_id}/curves` | `training_curves` | read | — | 구성원 | read | — |
| `PUT /api/v2/projects/{project_id}/unnumbered-parts` | 직접 사용 | write | — | 구성원 | manage | 번호 없이 찍은 사진이 부품 하나에 한 장인지는 담당자가 화면에서 직접 확인합니다. |
| `PUT /api/v2/projects/{project_id}/upgrade-reference` | 직접 사용 | direct | — | 관리자 | admin | 업그레이드 대조에 쓸 기준 자료는 관리자가 화면에서 직접 고정합니다. |
| `POST /api/v2/sample-project` | 직접 사용 | direct | — | 구성원 | operate | 개인 연습용 샘플 프로젝트는 시작 화면에서 사용자가 직접 만듭니다. |
| `GET /api/v2/server/admin-summary` | 직접 사용 | direct | — | 관리자 | admin | 관리 요약은 관리 화면 첫 화면에서 확인합니다. |
| `GET /api/v2/server/backups` | 직접 사용 | direct | — | 관리자 | admin | 백업 기록은 관리 화면의 저장 공간에서 확인합니다. |
| `GET /api/v2/server/backups/controls` | 직접 사용 | direct | — | 관리자 | admin | 백업 시작 조건과 보관 개수는 관리 화면의 저장 공간에서 확인합니다. |
| `DELETE /api/v2/server/backups/drill` | 직접 사용 | direct | — | 관리자 | admin | 복원 점검은 관리자가 화면에서 직접 취소합니다. |
| `POST /api/v2/server/backups/drill` | 직접 사용 | direct | — | 관리자 | admin | 복원 점검은 디스크 공간을 씁니다. 관리자가 비밀번호를 다시 입력하고 직접 시작합니다. |
| `PUT /api/v2/server/backups/keep` | 직접 사용 | direct | — | 관리자 | admin | 보관 개수를 줄이면 이전 백업이 지워집니다. 관리자가 비밀번호를 다시 입력하고 직접 바꿉니다. |
| `POST /api/v2/server/backups/start` | 직접 사용 | direct | — | 관리자 | admin | 백업은 서비스를 멈춥니다. 관리자가 비밀번호를 다시 입력하고 직접 시작합니다. |
| `GET /api/v2/server/certificate` | 직접 사용 | direct | — | 관리자 | admin | 서버 인증서의 만료일은 관리 화면 첫 화면에서 확인합니다. |
| `GET /api/v2/server/clock` | 직접 사용 | direct | — | 구성원 | read | 도우미는 프로젝트의 검사 날짜와 시간대를 operation_day로 조회합니다. |
| `GET /api/v2/server/copy-reports` | 직접 사용 | direct | — | 관리자 | admin | 검사 사본의 정리 결과는 관리 화면의 저장 공간에서 확인합니다. |
| `POST /api/v2/server/copy-reports/confirm` | 직접 사용 | direct | — | 관리자 | admin | 한 번에 많은 사본을 지웁니다. 관리자가 서버 날짜와 장수를 보고 비밀번호를 다시 입력해 직접 확인합니다. |
| `GET /api/v2/server/copy-retention` | 직접 사용 | direct | — | 관리자 | admin | 출력 사본의 보관 기한은 관리 화면의 저장 공간에서 확인합니다. |
| `PUT /api/v2/server/copy-retention` | 직접 사용 | direct | — | 관리자 | admin | 보관 기한이 지난 사본은 지워집니다. 관리자가 비밀번호를 다시 입력하고 직접 바꿉니다. |
| `GET /api/v2/server/disk-usage` | `server_disk_usage` | read | — | 관리자 | admin | — |
| `GET /api/v2/server/gpus` | `server_gpus` | read | — | 구성원 | read | — |
| `GET /api/v2/server/gpus/settings` | `get_gpu_settings` | read | — | 구성원 | read | — |
| `PUT /api/v2/server/gpus/settings` | `set_gpu_settings` | capacity | 필수 | 관리자 | admin | — |
| `GET /api/v2/server/held-work` | 직접 사용 | direct | — | 관리자 | admin | 맡은 확인의 수는 관리자가 사용자 관리에서 사용을 중지할 때 확인합니다. |
| `GET /api/v2/server/inspection-folders` | `list_registered_folders` | read | — | 관리자 | admin | — |
| `POST /api/v2/server/inspection-folders` | 직접 사용 | direct | — | 관리자 | admin | 서버 파일에 접근할 경로는 관리자가 직접 등록합니다. |
| `POST /api/v2/server/inspection-folders/roots` | 직접 사용 | direct | — | 관리자 | admin | 서버가 읽을 수 있는 경로는 관리자가 비밀번호를 다시 입력하고 직접 허용합니다. |
| `DELETE /api/v2/server/inspection-folders/roots/{identifier}` | 직접 사용 | direct | — | 관리자 | admin | 서버가 읽을 수 있는 경로의 허용 해제는 관리자가 직접 수행합니다. |
| `DELETE /api/v2/server/inspection-folders/{identifier}` | 직접 사용 | direct | — | 관리자 | admin | 공유 폴더 접근 해제는 관리자가 직접 수행합니다. |
| `PATCH /api/v2/server/inspection-folders/{identifier}` | 직접 사용 | direct | — | 관리자 | admin | 다른 검사에서 참조하는 서버 경로의 이름은 관리자가 직접 변경합니다. |
| `POST /api/v2/server/inspection-folders/{identifier}/confirm-output` | 직접 사용 | direct | — | 관리자 | admin | 판정별 복사 폴더의 확인은 관리자가 공유 폴더 연결을 직접 확인한 뒤 수행합니다. |
| `POST /api/v2/server/inspection-folders/{identifier}/release` | 직접 사용 | direct | — | 관리자 | admin | 합격 폴더에 사본이 남은 등록의 해제는 관리자가 비밀번호를 다시 입력하고 직접 수행합니다. |
| `GET /api/v2/server/member-allowances` | 직접 사용 | direct | — | 구성원 | read | 로그인한 계정의 허용량 잔여 상태는 화면에서 직접 확인합니다. |
| `GET /api/v2/server/original-transfers` | 직접 사용 | direct | — | 관리자 | admin | 설치 전체 프로젝트의 원본 이전 상태는 관리자 화면에서 확인합니다. |
| `GET /api/v2/server/pretrained` | 직접 사용 | direct | — | 구성원 | read | 사전 학습 파일의 설치·승인 상태는 관리 화면과 새 검사 안내에서 확인합니다. |
| `DELETE /api/v2/server/pretrained/uploads/{upload_id}` | 직접 사용 | direct | — | 관리자 | admin | 사전 학습 파일 업로드는 관리자가 화면에서 취소합니다. |
| `GET /api/v2/server/pretrained/uploads/{upload_id}` | 직접 사용 | direct | — | 관리자 | admin | 사전 학습 파일 업로드는 관리자가 화면에서 이어 갑니다. |
| `PUT /api/v2/server/pretrained/uploads/{upload_id}` | 직접 사용 | direct | — | 관리자 | admin | 사전 학습 파일 업로드는 관리자가 화면에서 이어 갑니다. |
| `POST /api/v2/server/pretrained/uploads/{upload_id}/complete` | 직접 사용 | direct | — | 관리자 | admin | 사전 학습 파일의 승인 근거는 관리자가 직접 기록합니다. |
| `POST /api/v2/server/pretrained/{recipe}/approval` | 직접 사용 | direct | — | 관리자 | admin | 사전 학습 파일의 승인 근거는 관리자가 직접 기록합니다. |
| `POST /api/v2/server/pretrained/{recipe}/uploads` | 직접 사용 | direct | — | 관리자 | admin | 사용 조건을 검토한 관리자가 사전 학습 파일을 직접 올립니다. |
| `GET /api/v2/server/queue` | `server_queue` | read | — | 관리자 | admin | — |
| `GET /api/v2/server/upgrade-comparisons` | 직접 사용 | direct | — | 관리자 | admin | 업그레이드 전후 판정 대조는 관리자가 업그레이드 준비 화면에서 확인합니다. |
| `POST /api/v2/server/upgrade-comparisons/{report_id}/approval` | 직접 사용 | direct | — | 관리자 | admin | 막힌 업그레이드는 관리자가 비밀번호와 사유를 입력해 직접 승인합니다. |
| `GET /api/v2/server/upgrade-readiness` | 직접 사용 | direct | — | 관리자 | admin | 업그레이드 준비 상태와 명령은 관리 화면에서 확인합니다. |
| `POST /api/v2/server/upgrade-readiness/check` | 직접 사용 | direct | — | 관리자 | admin | 업그레이드 사전 점검은 관리자가 화면에서 직접 실행합니다. |

전체 349개 중 도구 183개.
프로젝트에 대한 실제 접근과 작업 권한은 제품 경로가 세션을 기준으로 확인합니다.

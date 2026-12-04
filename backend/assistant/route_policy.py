"""Assistant-specific authorization in addition to the product's route checks."""

EXCLUSIONS = {
    "rename_label_legacy": "도우미는 이름표를 쿼리로 받는 rename_label을 사용합니다.",
    "delete_label_legacy": "도우미는 이름표를 쿼리로 받는 delete_label을 사용합니다.",
    "line_review_photo": "작업자가 생산 라인 검토 화면에서 원본 크기의 사진을 확인합니다.",
    "inspection_rows": "도우미는 같은 사진과 정렬을 inspection_results로 조회합니다.",
    "server_original_transfers": "설치 전체 프로젝트의 원본 이전 상태는 관리자 화면에서 확인합니다.",
    "member_allowances": "로그인한 계정의 허용량 잔여 상태는 화면에서 직접 확인합니다.",
    "create_sample_project": "개인 연습용 샘플 프로젝트는 시작 화면에서 사용자가 직접 만듭니다.",
    "create_inference_key": "발급 응답에 생산 라인 비밀 키가 포함됩니다.",
    "infer": "생산 장비의 전용 키가 필요하며 결정·외부 통보 기록을 생성합니다.",
    "uploaded_preview": "업로드한 검사 사진의 판정 근거 이미지는 브라우저에 직접 표시합니다.",
    "test_webhook": "등록된 외부 주소에 실제 요청을 보냅니다.",
    "add_registered_folder": "서버 파일에 접근할 경로는 관리자가 직접 등록합니다.",
    "rename_registered_folder": "다른 검사에서 참조하는 서버 경로의 이름은 관리자가 직접 변경합니다.",
    "remove_registered_folder": "공유 폴더 접근 해제는 관리자가 직접 수행합니다.",
    "review_smart_proposal": "원본 위에 제안 마스크를 열고 작업자가 직접 판단합니다.",
    "put_mask": "브라우저에서 원본 위에 마스크를 그리고 직접 저장합니다.",
    "correct": "원문을 공급자에게 보내지 않으므로 전사 수정은 작업자가 직접 합니다.",
    "import_csv": "문자 원문을 담은 CSV는 작업자가 직접 가져옵니다.",
}

CONTROL_NAMES = {
    "subscription_status", "subscription_disconnect", "subscription_login",
    "subscription_admin", "subscription_configure", "subscription_force_disconnect",
    "availability", "test_connection", "usage", "read_settings", "settings",
    "delete_settings_key", "upload", "start", "past", "events",
    "attach_files", "answer", "approve", "cancel",
}

# Operation-level approval. Fields are shown alongside the validated request
# body on the human-only card. The underlying route still authorizes the call.
APPROVAL_FIELDS = {
    "field_settings": ("project_id",),
    "confirm_line": ("project_id", "decision_id"),
    "set_access": ("project_id",),
    "assign_role": ("project_id",),
    "configure": ("project_id",),
    "send_candidate": ("project_id",),
    "freeze_holdout": ("project_id",),
    "compare_field": ("project_id", "model_id"),
    "drift_thresholds": ("project_id",),
    "review_settings": ("project_id",),
    "flag_expert": ("project_id",),
    "review_action": ("project_id",),
    "reindex_photos": ("project_id",),
    "delete_project": ("project_id",),
    "delete_model": ("project_id", "model_id"),
    "delete_inspection": ("project_id", "jid"),
    "delete_photo": ("project_id", "photo_id"),
    "delete_photos": ("project_id",),
    "delete_label": ("project_id", "label"),
    "cancel_job": ("project_id", "job_id"),
    "start_watch": ("project_id", "model_id"),
    "watch_control": ("project_id", "jid", "action"),
    "revoke_inference_key": ("project_id", "kid"),
    "cancel_inspection": ("project_id", "jid"),
    "copy_inspection": ("project_id", "jid"),
    "anomaly_auto_ok": ("project_id", "model_id"),
    "patch_project": ("project_id",),
    "activate_model": ("project_id", "model_id"),
    "start_training": ("project_id",),
    "search_models": ("project_id",),
    "start_prelabel": ("project_id",),
    "review_prelabel": ("project_id", "photo_id", "job_id"),
    "create_reader": ("project_id",),
    "fine_tune": ("project_id", "model_id"),
    "paired_training": ("project_id",),
    "start_embeddings": ("project_id",),
    "cancel_embeddings": ("project_id", "jid"),
    "audit_enhancement": ("project_id", "model_id"),
    "compare_models": ("project_id",),
    "reevaluate": ("project_id", "model_id"),
    "inspect_folder": ("project_id", "model_id"),
    "inspect_uploaded": ("project_id", "model_id", "handle"),
    "set_gpu_settings": (),
    "set_retention": ("project_id",),
    "archive_inspection": ("project_id", "jid"),
    "review_region": ("project_id", "jid", "pid", "index"),
    "review_inspection": ("project_id", "jid", "pid"),
    "undo_inspection": ("project_id", "jid", "pid"),
    "delete_region_draft": ("project_id", "revision"),
    "import_labels_folder": ("project_id",),
    "import_staged_labels": ("project_id",),
    "rename_label": ("project_id", "label"),
    "accept": ("project_id", "model_id", "photo_id"),
}

EXPOSED_RISKS = {
    "field_settings": "verdict",
    "confirm_line": "verdict",
    "project_access": "read",
    "set_access": "access",
    "assign_role": "access",
    "configure": "transfer",
    "drift_report": "read",
    "drift_thresholds": "verdict",
    "send_candidate": "transfer",
    "field_summary": "read",
    "freeze_holdout": "state",
    "compare_field": "compute",
    "review_queue": "read",
    "review_settings": "state",
    "flag_expert": "state",
    "disagreements": "read",
    "review_action": "state",
    "result_heatmap": "compute",
    "label_queue": "compute",
    "create_smart_proposal": "compute",
    "get_smart_proposal": "read",
    "propagate_smart_prompt": "compute",
    "start_watch": "compute",
    "watch_control": "state",
    "inspect_folder": "compute",
    "crop": "upload",
    "revoke_inference_key": "access",
    "patch_project": "verdict",
    "activate_model": "verdict",
    "create_reader": "verdict",
    "anomaly_auto_ok": "verdict",
    "set_gpu_settings": "capacity",
    "set_retention": "destructive",
    "copy_inspection": "transfer",
    "rename_label": "verdict",
}


def classify(name, path, declared):
    result = dict(declared)
    reason = EXCLUSIONS.get(name)
    if path.startswith("/api/v2/assistant/") and name in CONTROL_NAMES:
        reason = "도우미 제어, 사용자 입력 및 비밀 설정은 로그인한 사용자가 직접 호출합니다."
    if reason:
        return dict(result, exposed=False, approval=False, reason=reason)
    result["risk"] = EXPOSED_RISKS.get(name, result["risk"])
    if result["risk"] == "direct":
        raise ValueError(f"Assistant exclusion requires a reason: {name}")
    if result["approval"] and name not in APPROVAL_FIELDS:
        raise ValueError(f"Assistant operation requires an approval preview: {name}")
    return dict(result, exposed=True, approval=name in APPROVAL_FIELDS)

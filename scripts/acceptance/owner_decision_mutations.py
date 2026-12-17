"""Run isolated owner-decision mutation checks against the committed backend."""
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tarfile
import tempfile
from xml.etree import ElementTree

API = "backend/api/v2/"
OPERATING = "backend/tests/test_operating_model.py::"
OPERATIONS = "backend/tests/test_operations_stage2.py::"
STORAGE = "backend/tests/test_team_operational_storage.py::"

# Each altered source exists only inside a temporary copy of the committed tree.
CASES = [
    (API + "designation.py", 'facts.get("defects", 0) >= minimum', 'facts.get("defects", 0) > minimum',
     OPERATING + "test_designation_requires_current_evaluation"),
    (API + "designation.py", 'facts.get("missed") == 0', 'facts.get("missed") in (0, 1)',
     OPERATING + "test_stored_automatic_pass_criterion"),
    (API + "designation.py", 'if entry.get("evaluations") or', 'if False or',
     OPERATING + "test_designation_requires_current_evaluation"),
    (API + "designation.py", 'state.pop("autoPassException", None)', 'state.get("autoPassException")',
     OPERATING + "test_concurrent_criterion_updates_preserve_history_and_bind_exception"),
    (API + "line_inference.py", '            designation.require_designated(project, model_id, "line")',
     '            model_id = admission[0]', OPERATING + "test_watch_and_line_refuse_a_model_never_designated"),
    (API + "line_inference.py", 'if crossed and item["verdict"] != "불합격":', 'if crossed:',
     OPERATIONS + "test_model_change_during_line_inference_keeps_a_reject"),
    (API + "line_inference.py", 'facts = designation.stored_pass_facts(project, state, item["modelId"])',
     'facts = item["policy"]["passCriterion"]["facts"]',
     OPERATIONS + "test_line_publication_checks_the_current_stored_evaluation_minimum"),
    (API + "designation.py", 'if preview.get("pretrainedRequired"):', 'if False:',
     OPERATING + "test_team_weight_registration_and_upgrade"),
    ("backend/team_upgrade_precheck.py", 'if rows and "--ack-pretrained-removal" not in sys.argv[2:]:',
     'if False:', OPERATING + "test_team_weight_registration_and_upgrade"),
    (API + "operations_status.py", 'result["backupScheduleRequired"] = not backup_timer_enabled()',
     'result["backupScheduleRequired"] = False', STORAGE + "test_schedule_warning_tracks_changes_while_prediction_continues"),
    (API + "decision_records.py", 'ALERT_ROUND_INTERVAL = 3600', 'ALERT_ROUND_INTERVAL = 3599',
     OPERATIONS + "test_automatic_alert_readmission_respects_interval_and_first_failure"),
    (API + "decision_records.py", 'a.at<=? and o.id not in', 'a.at<0 and ?<0 and o.id not in',
     OPERATIONS + "test_operational_alerts_reach_receiver_once_after_retry"),
    ("backend/team_installation.py", 'if marker and marker[1] != own_identity:', 'if marker:',
     STORAGE + "test_running_installation_warning_scope"),
    (API + "decision_records.py", '        _deliver_one(directory)', '        return',
     OPERATIONS + "test_concurrent_dispatch_claims_one_attempt_and_filters_legacy_message"),
    (API + "inspection.py", 'designation.stored_pass_facts(project, current_state, recipe["modelId"]),',
     'recipe["policy"]["passCriterion"]["facts"],', OPERATIONS + "test_current_controls_at_publication"),
    (API + "report_tables.py", 'if criterion.get("rule") in PASS_RULE_LABELS:', 'if False:',
     OPERATING + "test_report_identifies_pass_rule"),
    (API + "designation.py", "if not reason or (body.minimumDefects", "if (body.minimumDefects",
     OPERATING + "test_automatic_pass_changes_require_reason_and_are_logged"),
    (API + "designation.py", "ge=1, strict=True", "ge=0, strict=False",
     OPERATING + "test_automatic_pass_changes_require_reason_and_are_logged"),
    (API + "designation.py", "if not can_designate(state, actor):", "if False:",
     OPERATING + "test_only_admin_and_project_owner_may_designate"),
    ("backend/team_pretrained.py", "if digest == args.sha256 and", "if digest.startswith(args.sha256) and",
     OPERATING + "test_team_weight_registration_and_upgrade"),
    ("backend/team_pretrained.py", "if not note or len(note) > 1000:", "if len(note) > 1000:",
     OPERATING + "test_team_weight_registration_and_upgrade"),
    ("backend/engine/training_recipes.py", "require_approval = model in DENSE_WEIGHTS or",
     "require_approval = False or", OPERATING + "test_team_weight_registration_and_upgrade"),
    (API + "designation.py", 'meta["activeModelId"] = None', 'meta["activeModelId"] = model',
     OPERATING + "test_team_weight_registration_and_upgrade"),
    ("deploy/teamctl", 'exit "$rc"', 'exit 0', STORAGE + "test_boot_check_names_missing_settings"),
    (API + "decision_records.py", 'if key in allowed}', 'if True}',
     OPERATIONS + "test_concurrent_dispatch_claims_one_attempt_and_filters_legacy_message"),
    (API + "decision_records.py", 'delivery_id = str(oid)', 'delivery_id = str(oid + 1)',
     OPERATIONS + "test_concurrent_dispatch_claims_one_attempt_and_filters_legacy_message"),
    (API + "decision_records.py", 'where unixepoch(failed_at) is not null',
     'where 0 and unixepoch(failed_at) is not null',
     OPERATIONS + "test_operational_alerts_reach_receiver_once_after_retry"),
    (API + "decision_records.py", 'stack.enter_context(runtime_state_lock(directory, filename="alert-delivery.lock"))',
     'pass', OPERATIONS + "test_operational_alerts_reach_receiver_once_after_retry"),
    (API + "designation.py", 'facts = summarize(project, state, validation)', 'facts = summarize(project, state, saved)',
     OPERATING + "test_designation_requires_current_evaluation[anomaly]"),
    (API + "inspection.py", 'cells.extend([PASS_RULE_LABELS.get(criterion.get("rule")), criterion.get("reason")])',
     'cells.extend([None, None])',
     "backend/tests/test_api_v2_reports.py::test_inspection_report_refuses_active_and_exports_overrides"),
    (API + "report_tables.py", 'row.extend([PASS_RULE_LABELS.get(criterion.get("rule")), criterion.get("reason")])',
     'row.extend([None, None])',
     "backend/tests/test_api_v2_reports.py::test_inspection_report_refuses_active_and_exports_overrides"),
    (API + "decision_records.py", 'val = PASS_RULE_LABELS.get(criterion.get("rule")) if col == "passRule"',
     'val = None if col == "passRule"', OPERATIONS + "test_current_controls_at_publication"),
    (API + "designation.py", 'if model_id == state.get("activeModelId"):',
     'if model_id == state.get("activeModelId") or any(row["modelId"] == model_id for row in history(state)):',
     OPERATING + "test_watch_and_line_refuse_a_model_never_designated"),
    (API + "line_inference.py", 'return json.loads(row[1])', 'return None',
     OPERATING + "test_watch_and_line_refuse_a_model_never_designated"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--first", type=int, default=1, help="first one-based case to run")
    parser.add_argument("--last", type=int, default=len(CASES), help="last one-based case to run")
    args = parser.parse_args()
    if not 1 <= args.first <= args.last <= len(CASES):
        parser.error("requested mutation cases are out of range")
    cases = CASES[args.first - 1:args.last]
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        folder = Path(tmp) / "source"
        folder.mkdir()
        archive = Path(tmp) / "source.tar"
        subprocess.run(["git", "archive", "HEAD", "-o", str(archive)], check=True)
        with tarfile.open(archive) as source:
            source.extractall(folder, filter="data")
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", CUDA_VISIBLE_DEVICES="",
                           PYTHONPATH=str(folder))
        suite = dict.fromkeys(case[-1] for case in cases)
        subprocess.run([sys.executable, "-m", "pytest", "-q", "--tb=line", *suite], cwd=folder,
                       env=environment, check=True)
        for number, (filename, original, replacement, node) in enumerate(cases, args.first):
            print(f"Mutation {number}: {filename} {node}", flush=True)
            target = folder / filename
            saved = target.read_text(encoding="utf-8")
            if original not in saved:
                raise ValueError(f"Mutation no longer matches {filename}")
            xml = Path(tmp) / "result.xml"
            xml.unlink(missing_ok=True)
            try:
                target.write_text(saved.replace(original, replacement, 1), encoding="utf-8")
                result = subprocess.run([sys.executable, "-m", "pytest", "-q", "--tb=line",
                                         "--junitxml", str(xml), node], cwd=folder, env=environment)
            finally:
                target.write_text(saved, encoding="utf-8")
            if result.returncode != 1 or not xml.exists():
                raise RuntimeError(f"Expected an assertion failure in {node}")
            failures = ElementTree.parse(xml).findall(".//failure")
            if not failures or not any("assert " in (failure.text or "") or "DID NOT RAISE" in (failure.text or "") for failure in failures):
                raise RuntimeError(f"Expected an assertion failure in {node}")
        print(f"{len(cases)} mutations detected")


if __name__ == "__main__":
    main()

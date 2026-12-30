"""Source CI reporting and workflow runtime contracts."""
import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_ci_receipt_records_failed_skipped_and_missing_tests_without_release_claims(tmp_path):
    spec = importlib.util.spec_from_file_location("ci_receipt", ROOT / "scripts/write_ci_receipt.py")
    ci = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ci)
    missing = tmp_path / "missing.xml"
    assert ci.test_counts(missing) == {"status": "not_recorded"}
    junit = tmp_path / "failed.xml"
    junit.write_text('<testsuites><testsuite tests="4" failures="1" errors="0" skipped="2"/></testsuites>')
    observed = ci.receipt(ROOT, junit)
    assert observed["pytest"] == {"tests": 4, "failures": 1, "errors": 0, "skipped": 2, "status": "failed"}
    assert "Windows 11 installer" in observed["gates_not_covered"]
    assert "model quality approval" in observed["gates_not_covered"]


def test_runtime_artifact_path_uses_step_context_instead_of_job_context():
    # The runner context exists in step env, but is not permitted in job env.
    # YAML parsing alone cannot detect the rejection before a hosted job starts.
    for name in ["legacy-ci.yml", "legacy-windows-native.yml"]:
        workflow = yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))
        e2e_steps = []
        for job in workflow["jobs"].values():
            assert all("runner." not in str(value) for value in job.get("env", {}).values()), name
            e2e_steps.extend(step for step in job["steps"] if
                             "test:e2e:browser" in step.get("run", "") or
                             "test:e2e:electron" in step.get("run", ""))
        # CPU-only jobs have no runtime E2E step; the workflow must still have one.
        assert e2e_steps, name
        assert all(step.get("env", {}).get("MV_E2E_ARTIFACT_DIR") ==
                   "${{ runner.temp }}/modu-e2e" for step in e2e_steps), name

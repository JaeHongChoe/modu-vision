"""The comparison of the customer journey (scripts/acceptance/customer_api.py) on answers of the present routes."""
import json
from types import SimpleNamespace

import pytest

from backend.api.v2 import evaluation_sheets
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_evaluation_sheets import item  # noqa: F401  (fixture)
from scripts.acceptance import customer_api


@pytest.mark.parametrize("step", ("reinstall", "compare", "return"))
def test_two_questions_for_the_evaluation_sheet_differ_in_their_time_and_number_only(  # noqa: F811
        item, tmp_path, monkeypatch, capsys, step):
    """R678: the same version on the same data failed for the time and the number of the question."""
    pid = item.pid
    item.add("NG", count=3)
    item.preview()      # what takes longer the first time is done
    url = f"/api/v2/projects/{pid}/evaluation-sheet-preview"

    def get(path):
        assert path == "/projects"
        return dict(items=[dict(id=pid, name="customer goodbad 1")])
    for name, value in dict(root=tmp_path, step=step, get=get, routes=lambda: [url], verify_passes=lambda copies: None,
                            expected_copies=dict, api=SimpleNamespace(origin="", http=item.api)).items():
        monkeypatch.setattr(customer_api, name, value, raising=False)
    customer_api.snapshot("before", True)
    kept = tmp_path / "before/0"
    first = json.loads(kept.read_text(encoding="utf-8"))
    assert first["misses"]["defectiveParts"] == 3
    evaluation_sheets._shared.clear()     # another process: it has no answer of the last minute
    customer_api.snapshot("before", False)
    second = json.loads((tmp_path / step / "0").read_text(encoding="utf-8"))
    assert first["countedAt"] != second["countedAt"] and first["inputs"]["previewId"] != second["inputs"]["previewId"]
    assert "FAILED" not in capsys.readouterr().out and not (tmp_path / "failed").exists()

    # A count that changed is still a failure, and so is every other field of the question.
    first["misses"]["defectiveParts"] = 2
    first["inputs"]["modelId"] = "another"
    kept.write_text(json.dumps(first), encoding="utf-8")
    customer_api.snapshot("before", False)
    assert ("FAILED " + step + ": /api/v2/projects/*/evaluation-sheet-preview .inputs.modelId,.misses.defectiveParts\n"
            in capsys.readouterr().out)

"""Time the first list of thirty detectors on one 2,000 photo validation set."""
import os
import shutil
import time
from copy import deepcopy
from pathlib import Path

from backend.api.v2 import store
from backend.tests import stored_result_models as models
from backend.tests.stored_result_models import two  # noqa: F401
from backend.tests.test_api_v2 import server  # noqa: F401


def test_list(two, monkeypatch):
    monkeypatch.setattr(models, "DEFECTS", 1994)
    api, base, project = two("detection", frozen=False)
    root = Path(project["models_dir"])
    with store.transaction(project) as state:
        for i in range(28):
            name = f"job_bench_{i}"
            shutil.copytree(root / models.WHOLE, root / name)
            state["jobs"][name] = deepcopy(state["jobs"][models.WHOLE])
    start = time.perf_counter()
    response = api.get(base + "/models")
    print("seconds", time.perf_counter() - start, "load", os.getloadavg())
    response.raise_for_status()
    assert len(response.json()["items"]) == 30

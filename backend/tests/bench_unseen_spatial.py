"""Opt-in preview timing. Real originals under the server fixture, two models with stored evaluations."""
import hashlib
import os
from pathlib import Path
from time import perf_counter

import pytest

from backend.api.v2 import store
from backend.tests.stored_result_models import HARMED, WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import png, server  # noqa: F401


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_twenty_thousand_unseen(two, task, monkeypatch):
    api, base, project = two(task)
    root = store.photos_dir(project)
    with store.transaction(project) as state:
        originals = list(state["photos"].values())
        examples = [originals[-1], originals[0]]
        for i in range(20000):
            name = f"unseen-{i}.png"
            data = png(shade=150 + i // 4096, dot=i)
            (root / name).write_bytes(data)
            state["photos"][store.new_photo_id()] = dict(
                examples[i % 2], file=name, name=name, sha256=hashlib.sha256(data).hexdigest(),
                added_at=5000. + i, split=None)
    opened = Path.open

    def records_only(path, *args, **kwargs):
        assert not path.is_relative_to(root)
        return opened(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", records_only)
    before = os.getloadavg()[0]
    times = []
    for _ in range(4):
        start = perf_counter()
        preview = api.get(base + "/models/unseen", params=dict(first=WHOLE, second=HARMED)).raise_for_status().json()
        times.append(round(perf_counter() - start, 4))
        assert preview["good"] == preview["defects"] == 10000
    print(task, "load", before, os.getloadavg()[0], "seconds", times)

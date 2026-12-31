"""A watch can commit just after the job was checked."""
from contextlib import ExitStack

from backend.api.v2 import inspection, operations_status
from backend.tests.test_long_ledger_waits import blocked
from backend.tests.test_copy_folders_follow_2026_12_23 import floor, team, stored_evaluation_pass  # noqa: F401


def test_status_reads_the_watch_after_a_commit(floor, monkeypatch):  # noqa: F811
    # A real watch includes the intake journal, the original arrivals table and its photos.
    # Its worker has stopped, so the only concurrent commit belongs to the hook below.
    part = floor.copied("watch")
    root = inspection.home(floor.project) / part.id
    path = root / "run.sqlite"

    with monkeypatch.context() as patch, ExitStack() as stack:
        def registered(*_):
            writer = stack.enter_context(blocked(patch, path, "select"))
            writer.execute("update watch_state set paused=1")
            return {"state": "running"}

        patch.setattr(inspection, "registered_job", registered)
        result = operations_status._watch_source(floor.project, root, None, 30, 1)
        assert result["state"] == "paused"

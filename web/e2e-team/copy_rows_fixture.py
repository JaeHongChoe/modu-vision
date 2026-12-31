"""Give one disposable team project synthetic receipts. The running server reads its own ledger."""
import os
from pathlib import Path
import sys


def seed(data, project_id):
    data = Path(data).resolve()
    os.environ["VISION_AI_STUDIO_USER_DATA_DIR"] = str(data / "state")
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import decision_records, live_copies as copies, store

    folder, = (data / "projects").glob(f"*-{project_id}")
    project = _load_project_unfenced(folder)
    run, stamp = "b" * 32, "2026-12-31T12:00:00Z"
    with decision_records.connection(store.v2_dir(project)) as db:
        queue = [
            (copies.FAILED, None, copies.REVIEW),
            (copies.FAILED, copies.PLACE_CHANGED, copies.REVIEW),
            (copies.FAILED, copies.RELEASED, None),
            (copies.FAILED, copies.PLACE_UNKNOWN, None),
            (copies.MISSING, None, None),
            (copies.MISSING, copies.NO_PASS_FOLDER, None),
            (copies.UNCLEAR, None, None),
            (copies.PENDING, None, copies.PASS),
        ]
        for pid, (state, detail, target) in enumerate(queue, 1):
            name = f"sample-{pid}.png"
            db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,label,published,at)
                          values(?,?,'','out',?,?,1,?)""",
                       (run, pid, name, copies.REVIEW if target == copies.PASS else copies.PASS, stamp))
            db.execute("""insert into mes.live_copy_returns(run,pid,folder,name,photo,state,at,detail,target,snapshot)
                          values(?,?,'out',?,?,?,?,?,?,'')""",
                       (run, pid, name, name, state, stamp, detail, target))
        findings = [
            (copies.FOUND, copies.PASS, None),
            (copies.FOUND, copies.REVIEW, None),
            (copies.ELSEWHERE, copies.REJECT, None),
            (copies.FOREIGN, copies.PASS, None),
            (copies.REPLACED, copies.REJECT, None),
            (copies.NOTED, copies.REVIEW, copies.STAGE),
            (copies.NOTED, copies.REVIEW, copies.TAKEN),
            (copies.UNLISTED, copies.PASS, None),
        ]
        for pid, (kind, went, reason) in enumerate(findings, 9):
            name = f"sample-{pid}.png"
            unlisted = kind == copies.UNLISTED
            db.execute("""insert into mes.copy_findings(run,pid,publication,kind,name,photo,folder,went,reason,foundAt,other)
                          values(?,?,'',?,?,?,'out',?,?,?,?)""",
                       ("" if unlisted else run, 0 if unlisted else pid, kind, name, None if unlisted else name,
                        went, reason, stamp, "other.png" if reason == copies.TAKEN else None))


if __name__ == "__main__":
    seed(*sys.argv[1:])

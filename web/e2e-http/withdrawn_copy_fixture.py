"""A finished watch copied a pass, a person took the pass back, and the output folder did not answer when the server
tried to take the copy out. Only the ledger row that such a watch leaves behind: no inspection, no photo.

  python -m web.e2e-http.withdrawn_copy_fixture PROJECTS PROJECT_ID FOLDER_NAME PHOTO_NUMBER [DETAIL]
"""
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

from backend.api.v2 import decision_records, store

RUN = "c" * 32


def main(projects, project_id, folder, number, detail="folder_missing"):
    home = next(path for path in Path(projects).glob("*-" + project_id))
    name = f"part-{int(number):04d}.png"
    file = f"{RUN}-{number}-{name}"
    with decision_records.connection(store.v2_dir(dict(id=project_id, project_dir=str(home)))) as db:
        db.execute("""insert into mes.live_copy_returns(run,pid,name,photo,folder,state,reason,actor,at,detail)
                      values(?,?,?,?,?,'failed','decision_changed','inspector',?,?)""",
                   (RUN, int(number), file, name, folder, datetime.now(timezone.utc).isoformat(), detail))
    print(json.dumps(dict(file=file, name=name)))


if __name__ == "__main__":
    main(*sys.argv[1:])

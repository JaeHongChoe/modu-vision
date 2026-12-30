"""A line key that an earlier version issued. This version issues none, so only the row that is left behind is written.

  python -m web.e2e-http.left_line_key_fixture PROJECTS PROJECT_ID NAME
"""
import hashlib
from pathlib import Path
import secrets
import sys
import uuid

from backend.api.v2 import line_keys


def main(projects, project_id, name):
    kid = uuid.uuid4().hex
    with line_keys.connect(Path(projects)) as db:
        db.execute("insert into keys(id, project, digest) values(?,?,?)",
                   (kid, project_id, hashlib.sha256(secrets.token_bytes(32)).hexdigest()))
        db.execute("insert into key_settings values(?,?,?)", (kid, name, None))
        line_keys.audit(db, kid, project_id, "created", "inspector")
    print(kid)


if __name__ == "__main__":
    main(*sys.argv[1:])

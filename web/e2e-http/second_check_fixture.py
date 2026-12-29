"""The two-person check of a project of an installation without accounts, as an earlier version let somebody turn it on. The
settings do not offer it there any more (``review_queue.require_accounts``).

  python -m web.e2e-http.second_check_fixture PROJECTS PROJECT_ID PERCENT
"""
from pathlib import Path
import sys

from backend.api.v2 import store


def main(projects, project_id, percent):
    home = next(path for path in Path(projects).glob("*-" + project_id))
    with store.transaction(dict(id=project_id, project_dir=str(home))) as state:
        state["secondCheckPercent"] = int(percent)


if __name__ == "__main__":
    main(*sys.argv[1:])

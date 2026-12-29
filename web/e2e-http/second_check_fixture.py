"""The two-person check of a project of an installation without accounts, as an earlier version let somebody turn it on. The
settings do not offer it there any more (``review_queue.require_accounts``).

  python -m web.e2e-http.second_check_fixture PROJECTS PROJECT_ID PERCENT
"""
import sys

from backend.api.v2 import store

from .evaluation_charts_fixture import project_of


def main(projects, project_id, percent):
    with store.transaction(project_of(projects, project_id)) as state:
        state["secondCheckPercent"] = int(percent)


if __name__ == "__main__":
    main(*sys.argv[1:])

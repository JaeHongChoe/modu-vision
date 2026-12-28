"""Out of the pass folders before a return to the previous release (backend/upgrade_return.py).

The data that is put back knows nothing of what was decided since. A copy that lies in a pass folder although the kept
data has no such pass would stay there for good, so it is moved while the data and the program of the new release are
still in place and the service is stopped. The rules are those of every move (``live_copies``): only what is proven to
be the copy leaves, nothing is replaced, and a folder that does not answer keeps nobody waiting for long.

Asked by upgrade_return._ask_copies in a process of its own: the data folder and "look" or "move" as arguments, the rows
as JSON on the input. One line of JSON for each row: ``state`` is "out" (it is, or with "look" would be, out of the pass
folder), "gone" (no such file is there) or "stays", with ``why`` (and ``other``: where a file of somebody else went
instead of the copy). With "move" the lines go to the file named third as
soon as each is done: a return that goes on after a stop does not ask about those again.
"""
import json
import os
from pathlib import Path
import sys

from . import live_copies


def leave(data, outputs, row, look):
    asked = dict(run=row["run"], pid=row["pid"], snapshot=row["snapshot"], folder=row["output"], name=row["file"],
                 exact=True, target=row["target"], look=look, seen={})
    project = dict(project_dir=str(Path(data) / "projects" / row["project"]), outputs=outputs)
    state, why, place = live_copies._bounded(project, asked, True)
    if state == live_copies.MISSING:
        return dict(state="gone")
    if state not in (live_copies.MOVED, live_copies.NOTED, live_copies.FOUND):
        return dict(state="stays", why=why or "timeout", other=asked.get("other"))
    return dict(state="out", place=place, name=asked.get("renamed") or asked["name"])


def main():
    data, look = Path(sys.argv[1]), sys.argv[2] == "look"
    asked = json.load(sys.stdin)
    with (os.fdopen(os.dup(1), "w", encoding="utf-8") if look else open(sys.argv[3], "a", encoding="utf-8")) as answers:
        for row in asked["rows"]:
            try:
                answer = leave(data, asked["outputs"], row, look)
            except Exception as exc:
                answer = dict(state="stays", why=type(exc).__name__)
            if not look:
                # The single writer must finish this move before a receipt can make a restart skip it.
                live_copies._recorder.submit(lambda: None).result()
            answers.write(json.dumps(dict(answer, id=row["id"])) + "\n")
            answers.flush()
            if not look:
                os.fsync(answers.fileno())
    live_copies._recorder.shutdown(wait=True)   # the record of each new place (copy_records)

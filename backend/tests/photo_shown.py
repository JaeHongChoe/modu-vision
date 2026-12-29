"""A person opens a photo and takes the time the pass rule asks for (``backend.api.v2.shown``).

Nothing in the product is switched off: the photo is fetched through its route with the caller's own session, and
only the waiting is not done. The server's record of that one photo and account is put back by a second.
"""
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from backend.api.v2 import shown


def store_of(api, project_id):
    app = api._transport.app   # the application itself, the team server's, or its access layer
    core = app.core if hasattr(app, "core") else getattr(app.state, "core", app)
    found, = Path(core.state.project_dir).glob(f"*-{project_id}/v2")
    return found / shown.FILE


def records(api, project_id):
    path = store_of(api, project_id)
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path)) as db:
        return {(item, account): at for item, account, at in db.execute("select item,account,at from sent")}


def waited(api, project_id, item, seconds=1.0):
    path = store_of(api, project_id)
    if path.is_file():
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("update sent set at=at-? where item=?", (seconds, item))


def look(api, run, *photos):
    """``run`` is the path of an inspection. A photo that cannot be shown stays unseen, as for a person."""
    project_id, jid = run.split("/projects/")[1].split("/inspections/")
    for photo in photos:
        api.get(f"{run}/photos/{photo}/image")
        if not hasattr(api, "_transport") or not hasattr(api._transport, "app"):
            time.sleep(shown.MIN_SHOWN + .1)  # a real server in its own process: the person waits
            continue
        waited(api, project_id, shown.inspected(jid, photo))


def look_line(api, base, decision_id):
    api.get(f"{base}/line-decisions/{decision_id}/photo")
    waited(api, base.rsplit("/", 1)[1], shown.line(decision_id))


def look_line_of(api, url):
    """``url`` is the path of the answer to a line record: ``…/line-decisions/<id>/confirmation``."""
    base, rest = url.split("/line-decisions/")
    look_line(api, base, rest.split("/")[0])


def settled_line(api, url, revision, verdict="OK", reason="부품을 다시 확인했습니다."):
    """A manager settles a line record as the page sends it: as good, they have opened its photo, or state that they checked
    the part itself where no photo can be shown. ``url``: the record, or its confirmation."""
    url = url.removesuffix("/confirmation")
    said = dict(revision=revision, verdict=verdict, reason=reason)
    if verdict == "OK":
        base, _, decision = url.rpartition("/line-decisions/")
        look_line(api, base, decision)
    answer = api.put(url + "/settlement", json=said)
    if answer.status_code == 422 and answer.json()["code"] == "part_check_required":
        answer = api.put(url + "/settlement", json=dict(said, partChecked=True))
    return answer


def keep_line_photo(project, decision_id, data):
    """The line record as the server stores one whose photo it keeps for a person."""
    import json

    from backend.api.v2 import decision_records, store

    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
        body = json.loads(db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()[0])
        db.execute("insert or ignore into mes.field_images values(?,?)", (body["photoHash"], data))
        body["fieldImageAvailable"] = True
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body, ensure_ascii=False), decision_id))
        db.commit()

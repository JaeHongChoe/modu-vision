"""Verify or rebuild a project's field evidence cache from its decision ledger."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.api.v2 import decision_records, drift_watch, field_evidence, field_reviews


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="project v2 directory")
    parser.add_argument("--repair", action="store_true")
    args = parser.parse_args()
    if not (args.directory / decision_records.FILE).is_file():
        parser.error("decision ledger does not exist")
    with decision_records.connection(args.directory) as db:
        db.execute("begin immediate")
        catalog = args.directory / "catalog.sqlite"
        state = None
        if catalog.is_file():
            with closing(sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro", uri=True)) as meta:
                record = meta.execute("select body from meta where id=1").fetchone()
                if record:
                    state = json.loads(record[0])
        if state is None and db.execute("select 1 from mes.field_review_state where version!='off'").fetchone():
            parser.error("project catalog required to verify second reviews")
        mismatches = int(state is not None and field_reviews.sync(db, state, verify=True))
        keys = db.execute("""select distinct json_extract(body,'$.fieldAssignment.key') from mes.decisions
                             where json_extract(body,'$.fieldAssignment.key') is not null union select key from mes.field_summary union select key from mes.field_policy""")
        for key, in keys.fetchall():
            rows = list(field_evidence.assignments(db, key))
            saved = db.execute("select config,at,gate from mes.field_policy where key=?", (key,)).fetchone()
            if saved:
                config, at, gate = json.loads(saved[0]), saved[1], json.loads(saved[2])
            elif rows and rows[-1]["fieldAssignment"]["config"].get("version") == 2:
                config, at, gate = rows[-1]["fieldAssignment"]["config"], time.time(), None
                if state is not None:
                    config = field_evidence.current_controls(config, state, stream=drift_watch.ANY_INPUT)
            else:
                config = None
            stored = field_evidence.read(db, key)
            other_stops = stored.pop("_otherStops", [])
            expected = field_evidence.summarize(rows)
            since = (stored.get("reentryEvidence") or {}).get("since") or (config or {}).get("reentryAt")
            if since:
                expected["reentryEvidence"] = field_evidence.summarize_reentry(rows, since)
            if expected != stored:
                mismatches += 1
                if args.repair:
                    db.execute("insert or replace into mes.field_summary values(?,?)", (key, json.dumps(expected)))
            if config is None:
                continue
            recomputed = field_evidence.permission(config, dict(expected, _otherStops=other_stops), at=at)
            # A gate that an earlier version stored open is held by this release for the lock alone (release_gate.py)
            # until its next photo: that is no damage to the evidence.
            if recomputed != gate and (gate is None or recomputed != field_evidence.hold_for_release(gate)):
                mismatches += 1
                if args.repair:
                    db.execute("insert or replace into mes.field_policy values(?,?,?,?)",
                               (key, json.dumps(config), at, json.dumps(recomputed)))
        if not args.repair:
            db.rollback()
        print(f"{mismatches} mismatches")
    return bool(mismatches and not args.repair)


if __name__ == "__main__":
    sys.exit(main())

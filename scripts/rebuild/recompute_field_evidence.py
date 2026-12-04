"""Verify or rebuild a project's field evidence cache from its decision ledger."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.api.v2 import decision_records, field_evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="project v2 directory")
    parser.add_argument("--repair", action="store_true")
    args = parser.parse_args()
    if not (args.directory / decision_records.FILE).is_file():
        parser.error("decision ledger does not exist")
    with decision_records.connection(args.directory) as db:
        db.execute("begin immediate")
        keys = db.execute("""select distinct json_extract(body,'$.fieldAssignment.key') from mes.decisions
                             where json_extract(body,'$.fieldAssignment.key') is not null union select key from mes.field_summary""")
        mismatches = 0
        for key, in keys.fetchall():
            expected = field_evidence.summarize(field_evidence.assignments(db, key))
            if expected != field_evidence.read(db, key):
                mismatches += 1
                if args.repair:
                    db.execute("insert or replace into mes.field_summary values(?,?)", (key, json.dumps(expected)))
        print(f"{mismatches} mismatches")
    return bool(mismatches and not args.repair)


if __name__ == "__main__":
    sys.exit(main())

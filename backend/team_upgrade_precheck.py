"""Inspect old catalogue records without modifying the source installation."""

import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata


def readable_review(text):
    """Shared with administration. This precheck must also run from stdin before the upgrade."""
    # Whitespace, format controls, combining marks and the blank Hangul and braille fillers
    # do not make a readable entry on their own. Keep ordinary accents and multi-script names.
    return isinstance(text, str) and any(
        unicodedata.category(ch)[0] in "LNPS" and ch not in "\u115f\u1160\u2800\u3164\uffa0" for ch in text
    )


def weight_approved(cache, digest):
    path = cache / f"{digest}.approval.json"
    try:
        receipt = json.loads(path.read_text(encoding="utf-8")) if not path.is_symlink() else {}
        note = receipt.get("licenceNote")
        return receipt.get("sha256") == digest and readable_review(note)
    except (OSError, ValueError, AttributeError):
        return False


def records_unapproved_weights(project_dir, model_id, cache):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", model_id):
        return True
    model = project_dir / "models" / model_id / "model_meta.json"
    if model.is_symlink() or model.parent.is_symlink():
        return True
    try:
        metadata = json.loads(model.read_text(encoding="utf-8"))
        digest = metadata.get("initialWeightsSha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            return True
        return metadata.get("pretrained") is not True or not weight_approved(cache, digest)
    except (OSError, ValueError, TypeError, AttributeError):
        return True


def implicit_goodbad(state):
    """Only an old good/bad project still using the implicit, name-based rule."""
    return (state.get("variant") == "goodbad" and "explicit_roles" not in state
            and not state.get("normal_label") and not state.get("normalRevision")
            and not state.get("normalLabelCleared") and not state.get("normalLabelRequired"))


def affected(data, cache, *, normal_checks=None):
    for directory in sorted((data / "projects").glob("*")):
        catalogue = directory / "v2" / "catalog.sqlite"
        legacy = directory / "v2" / "state.json"
        if any(p.is_symlink() for p in (directory, directory / "v2", catalogue, legacy)):
            continue
        if not legacy.is_file():
            continue
        manifest = directory / "project.json"
        if manifest.is_symlink():
            continue
        project = json.loads(manifest.read_text(encoding="utf-8"))
        if project["task"] not in ("detection", "segmentation") and not (
                normal_checks is not None and project["task"] == "classification"):
            continue
        if catalogue.is_file():
            with sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True) as db:
                row = db.execute("select body from meta where id=1").fetchone()
                state = json.loads(row[0]) if row else {}
        else:
            state = json.loads(legacy.read_text(encoding="utf-8"))
        if project["task"] == "classification":
            if implicit_goodbad(state):
                normal_checks.append(directory)
            continue
        model = state.get("activeModelId")
        if model and records_unapproved_weights(directory, model, cache):
            yield directory, model


def unsupported_copies(rows):
    """Inherited decisions that the people who decided the photo no longer all support.

    ``rows`` are the decided photos of every inspection in one project:
    ``run, pid, decision, pixels, source_run, source_pid, held, trial, sorting, disputed``. A row with
    ``source_run`` repeats a person's decision from that inspection; any other row is the person's own
    decision. No pass is carried (this release): a repeat of a pass is returned in any case
    (``carried_pass_ended``, the server: carried.end_carried_passes). A repeat of a reject stands only while its
    original still says the same and no other person's decision on the same pixels differs (a reject by anyone
    counts, and so does a decision a second person disagreed with: ``disputed``, with the disputed decision as
    ``decision``). A row without a decision only says that its inspection exists. The server applies the same
    rule to its ledger (carried.py).
    """
    own, by_pixels, runs = {}, {}, set()
    rows = list(rows)
    for row in rows:
        runs.add(row["run"])
        if row.get("held") or (row.get("source_run") and not row.get("disputed")) or row.get("decision") is None:
            continue
        own[row["run"], row["pid"]] = row
        if row.get("pixels"):
            by_pixels.setdefault(row["pixels"], []).append(row)
    stale = []
    for row in rows:
        if row.get("held") or row.get("disputed") or not row.get("source_run") or row.get("decision") is None:
            continue
        if not (row["decision"] == "NG" and not row.get("sorting")):
            stale.append((row["run"], row["pid"], "carried_pass_ended"))
            continue
        source = row["source_run"]
        same = by_pixels.get(row.get("pixels"), [])
        if source in runs:
            if row.get("source_pid") is not None:
                originals = [own[source, row["source_pid"]]] if (source, row["source_pid"]) in own else []
            else:
                # Earlier versions did not record the photo number. The same pixels identify it.
                originals = [o for o in same if o["run"] == source]
            originals = [o for o in originals if o["decision"] == row["decision"]]
            if not originals:
                stale.append((row["run"], row["pid"], "source_decision_changed"))
                continue
            if originals[0].get("disputed"):
                stale.append((row["run"], row["pid"], "conflicting_decisions"))
                continue
        reject = row["decision"] == "NG" and not row.get("sorting")
        for other in same:
            other_reject = other["decision"] == "NG" and not other.get("sorting")
            weighs = other_reject or bool(other.get("disputed") and not other.get("sorting"))
            peer = bool(other.get("trial")) == bool(row.get("trial")) and bool(other.get("sorting")) == bool(row.get("sorting"))
            if (weighs or peer) and (other.get("disputed") or (other["decision"], other_reject) != (row["decision"], reject)):
                stale.append((row["run"], row["pid"], "conflicting_decisions"))
                break
    return stale


def inspection_rows(project_dir):
    """Decided photos of one project's inspections, read without changing the old installation."""
    deleted = set()
    catalogue = project_dir / "v2" / "catalog.sqlite"
    if catalogue.is_file() and not catalogue.is_symlink():
        with sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True) as db:
            row = db.execute("select body from meta where id=1").fetchone()
            archives = (json.loads(row[0]) if row else {}).get("archivedInspections") or {}
            deleted = {run for run, entry in archives.items() if isinstance(entry, dict) and entry.get("deletedAt")}
    folder = project_dir / "v2" / "inspections"
    if folder.is_symlink() or not folder.is_dir():
        return
    for root in sorted(folder.iterdir()):
        path = root / "run.sqlite"
        if (root.name.startswith(".") or root.name in deleted or root.is_symlink() or path.is_symlink()
                or not path.is_file()):
            continue
        try:
            with sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True) as db:
                tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
                if "photos" not in tables or "evidence" not in tables or "run" not in tables:
                    continue
                spec = json.loads(db.execute("select spec from run").fetchone()[0])
                # The inspection exists even when nothing in it is decided now (its only decision was
                # undone): a repeat of that decision elsewhere has lost its original.
                yield dict(run=root.name, pid=None, decision=None)
                for pid, decision, raw in db.execute("""select photos.id,decision,details from photos
                        join evidence on evidence.pid=photos.id
                        where decision is not null or json_extract(details,'$.disagreedRevision') is not null"""):
                    details = json.loads(raw)
                    disputed = False
                    if decision is None:
                        # Two people disagreed and nobody has decided since. What the first one said still weighs.
                        said = db.execute("select previous from decisions where pid=? and revision=?",
                                          (pid, details["disagreedRevision"])).fetchone() if "decisions" in tables else None
                        if not said or said[0] is None:
                            continue
                        decision, disputed = said[0], True
                    yield dict(run=root.name, pid=pid, decision=decision, pixels=details.get("pixels"),
                               source_run=None if disputed else details.get("sourceRun"),
                               source_pid=details.get("sourcePhotoId"), disputed=disputed,
                               held=not disputed and bool(details.get("needsReview") or details.get("inputIssue")
                                                          or details.get("modelInputIssue")),
                               trial=bool(spec.get("trial")), sorting=spec.get("mode") == "sorting")
        except (sqlite3.Error, ValueError, TypeError, AttributeError, OSError):
            continue  # An unreadable receipt is reported by the upgrade itself, never guessed at here.


def inherited_to_review(data):
    """Per project folder, how many inherited decisions the upgrade returns to review."""
    for directory in sorted((data / "projects").glob("*")):
        if directory.is_symlink() or (directory / "v2").is_symlink() or not (directory / "v2").is_dir():
            continue
        count = len(unsupported_copies(inspection_rows(directory)))
        if count:
            yield directory, count


LINE_REPEAT = ("json_extract(body,'$.source')='api' and json_extract(body,'$.verdict')='합격' "
               "and json_extract(body,'$.carriedDecision.sourceRun') is not null "
               "and json_extract(body,'$.humanVerdict') is null")


LINE_UNLINKED = ("json_extract(body,'$.source')='api' and json_extract(body,'$.verdict')='합격' "
                 "and json_extract(body,'$.humanVerdict') is not null "
                 "and json_extract(body,'$.carriedDecision') is null "
                 "and json_extract(body,'$.initialCarriedDecision') is null "
                 "and json_extract(body,'$.sourceDecisionChanged') is null "
                 "and json_extract(body,'$.initialReasons[0]')='operator_decision'")


def _unlinked(item):
    """The server: carried.unlinked_line."""
    return (isinstance(item, dict) and item.get("humanVerdict") is not None
            and not any(isinstance(entry, dict) and entry.get("act") for entry in item.get("overrideHistory") or []))


# One damaged row must not hide the others: SQLite stops at a text that is no JSON, Python at one that is no UTF-8.
# (The server: record_recovery. This file also runs from stdin, without the rest of the program.)
RECORDS = "(select id,case when json_valid(body) then body end as body from decisions)"


def _undecoded(raw):
    return raw.decode(errors="surrogateescape")


def _is_text(value):
    try:
        value.encode() if isinstance(value, str) else value.decode()
    except (UnicodeError, AttributeError):
        return False
    return True


def unreadable_records(project_dir):
    """How many stored decision records cannot be read. The counts below leave them out."""
    ledger = project_dir / "v2" / "line-decisions.sqlite"
    if ledger.is_symlink() or not ledger.is_file():
        return 0
    try:
        with sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True) as db:
            if not db.execute("select 1 from sqlite_master where type='table' and name='decisions'").fetchone():
                return 0
            db.create_function("is_text", 1, _is_text)
            return db.execute("""select count(*) from decisions where coalesce(case when json_valid(body)
                then json_type(body)='object' and is_text(cast(body as blob)) end,0)=0""").fetchone()[0]
    except sqlite3.Error:
        return 0  # the file itself: reported by the upgrade


def line_passes(project_dir):
    """How many stored line passes the upgrade takes back, as ``(kept, withdrawn, unverified)``.

    No pass is carried (this release): every line record that is a pass only because it repeated a person's
    decision becomes a re-check, followed or not, and so does an earlier version's such pass that one person then
    confirmed (the server: carried.end_carried_passes). ``kept`` and ``unverified`` are therefore 0; the three
    numbers stay for the report's line."""
    ledger = project_dir / "v2" / "line-decisions.sqlite"
    if ledger.is_symlink() or not ledger.is_file():
        return 0, 0, 0
    try:
        with sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True) as db:
            db.text_factory = _undecoded
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            if "decisions" not in tables:
                return 0, 0, 0
            found = set()
            if "line_copies" in tables:
                found |= {identifier for identifier, decision in db.execute(
                    "select id,decision from line_copies where state in ('carried','decided')") if decision != "NG"}
            found |= {identifier for identifier, in db.execute(f"select id from {RECORDS} where {LINE_REPEAT}")}
            found |= {identifier for identifier, body in db.execute(f"select id,body from {RECORDS} where {LINE_UNLINKED}")
                      if _unlinked(json.loads(body))}
            withdrawn = 0
            for identifier in found:
                row = db.execute(f"select body from {RECORDS} where id=?", (identifier,)).fetchone() if _is_text(identifier) else None
                item = json.loads(row[0]) if row and row[0] and _is_text(row[0]) else {}
                withdrawn += bool(item.get("verdict") == "합격" and not item.get("sourceDecisionChanged"))
    except (sqlite3.Error, ValueError, TypeError):
        return 0, 0, 0  # An unreadable ledger is reported by the upgrade itself, never guessed at here.
    return 0, withdrawn, 0


def line_passes_to_review(data):
    """Per project folder with such line passes, the three counts of ``line_passes``."""
    for directory in sorted((data / "projects").glob("*")):
        if directory.is_symlink() or (directory / "v2").is_symlink() or not (directory / "v2").is_dir():
            continue
        counts = line_passes(directory)
        if any(counts):
            yield directory, counts


def single_person_line_passes(project_dir):
    """How many stored line passes stand by one person's decision alone although the project's two-person
    confirmation selects them. The upgrade lists them for the administrator and leaves them as they are
    (the server applies the same rule: carried.single_line_passes)."""
    ledger = project_dir / "v2" / "line-decisions.sqlite"
    catalogue = project_dir / "v2" / "catalog.sqlite"
    if any(path.is_symlink() or not path.is_file() for path in (ledger, catalogue)):
        return 0
    try:
        with sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True) as db:
            row = db.execute("select body from meta where id=1").fetchone()
            value = (json.loads(row[0]) if row else {}).get("secondCheckPercent", 0)
        # The check is off (0) or on for every pass; a stored value between is read as on (review_claims.percent).
        if type(value) is int and value == 0:
            return 0
        with sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True) as db:
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            if "decisions" not in tables or "line_single_checked" in tables and db.execute(
                    "select 1 from line_single_checked where id=1").fetchone():
                return 0  # no records, or an installation that has listed them already
            count = 0
            db.text_factory = _undecoded
            for identifier, body in db.execute(f"""select id,body from {RECORDS}
                    where json_extract(body,'$.source')='api' and json_extract(body,'$.humanVerdict')='OK'
                    and json_extract(body,'$.verdict')='합격' and json_extract(body,'$.lineSecondCheck') is null"""):
                if not _is_text(body):
                    continue
                history = json.loads(body).get("overrideHistory") or []
                last = history[-1] if history and isinstance(history[-1], dict) else None
                if last is None or last.get("decision") != "OK":
                    continue
                count += 1
            return count
    except (sqlite3.Error, ValueError, TypeError):
        return 0  # An unreadable ledger is reported by the upgrade itself, never guessed at here.


if __name__ == "__main__":
    data = Path(sys.argv[1])
    cache = Path(os.environ.get("PRETRAINED_WEIGHTS_CACHE_DIR") or data / "state/getitune-weights")
    normal_checks = []
    rows = list(affected(data, cache, normal_checks=normal_checks))
    for directory in normal_checks:
        print(f"업그레이드 시 양품 이름표 확인 예정 | {directory.name} | "
              "기존 이름에서 하나로 정해지면 기록합니다. 그 외에는 라인 검사를 중지하고 사진을 재검으로 보냅니다.",
              file=sys.stderr)
    for directory, count in inherited_to_review(data):
        print(f"업그레이드 시 이어받은 판정 재검 예정 | {directory.name} | {count}장 | "
              "이번 판부터 합격은 이어받지 않습니다. 이어받은 합격과, 원래 검사에서 판정이 바뀌었거나 같은 사진의 판정이 "
              "서로 다른 이어받은 판정을 재검으로 되돌립니다.", file=sys.stderr)
    for directory, (tracked, withdrawn, unverified) in line_passes_to_review(data):
        print(f"업그레이드 시 라인 합격 확인 예정 | {directory.name} | 사람의 판정을 이어받아 라인에 합격으로 답한 기록 "
              f"{tracked + withdrawn + unverified}건 | 그대로 유지 {tracked}건 | 이어받은 합격 종료로 재검 {withdrawn}건 | "
              f"원래 판정을 확인할 수 없어 재검 {unverified}건 | 재검으로 바뀐 기록은 합격으로 세지 않으며 "
              "운영 현황에 알립니다. 이미 보낸 답은 바꾸지 않습니다.", file=sys.stderr)
    for directory in sorted((data / "projects").glob("*")):
        if directory.is_symlink() or (directory / "v2").is_symlink() or not (directory / "v2").is_dir():
            continue
        if count := unreadable_records(directory):
            print(f"업그레이드 시 읽을 수 없는 결정 기록 확인 예정 | {directory.name} | {count}건 | 이 안내의 다른 건수에는 "
                  "포함하지 않았습니다. 업그레이드 뒤 처음 시작할 때 원문을 따로 보관하고, 검사 기록으로 다시 만들 수 없으면 "
                  "재검으로 둡니다.", file=sys.stderr)
        if count := single_person_line_passes(directory):
            print(f"업그레이드 시 라인 합격 두 사람 확인 안내 예정 | {directory.name} | 두 사람 확인 대상인데 한 사람의 "
                  f"판정만으로 합격이 된 라인 기록 {count}건 | 기록은 바꾸지 않고 운영 현황에 목록과 건수를 알립니다.",
                  file=sys.stderr)
    for directory, model in rows:
        print(f"업그레이드 시 운영 모델 지정 해제 예정 | {directory.name} | {model}", file=sys.stderr)
    if rows and "--ack-pretrained-removal" not in sys.argv[2:]:
        print("지정 해제 대상을 확인한 뒤 --ack-pretrained-removal 옵션으로 다시 실행하십시오.", file=sys.stderr)
        sys.exit(3)

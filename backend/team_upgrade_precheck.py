"""Inspect old catalogue records without modifying the source installation."""

import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata


# Operating-system trees: an allowed folder may be neither inside one nor contain one (that refuses "/" and "/var").
SYSTEM_TREES = tuple(Path(item) for item in (
    "/proc", "/sys", "/dev", "/etc", "/boot", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/usr",
    "/run", "/var/run", "/var/lib", "/var/log", "/var/cache", "/var/spool", "/var/mail", "/root", "/snap",
    "/lost+found"))
# Shared top-level folders hold unrelated data: allow a folder inside them, not the folder itself.
TOO_BROAD = frozenset(Path(item) for item in ("/home", "/tmp", "/var", "/var/tmp", "/mnt", "/media", "/opt", "/srv"))


def one_line(path):
    """A folder path without control characters or line breaks. Shared with the server's own check."""
    return not any(ord(ch) < 32 or 127 <= ord(ch) < 160 or ch in "\u2028\u2029" for ch in path)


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
    decision. A repeat stands only while its original still says the same and no other person's decision
    on the same pixels differs (a reject by anyone counts, and so does a decision a second person disagreed
    with: ``disputed``, with the disputed decision as ``decision``). A row without a decision only says
    that its inspection exists. The server applies the same rule to its ledger (carried.py).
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


def line_original(project_dir, carried, deleted):
    """The photo a stored line pass repeated: ``(pid, pixels)``, or None when its record does not identify
    exactly one photo of an inspection that is still there (the server: carried._original)."""
    run, decision = carried.get("sourceRun"), carried.get("decision")
    reviewer, at = carried.get("reviewer"), carried.get("reviewedAt")
    if not isinstance(run, str) or not re.fullmatch("[a-f0-9]{32}", run) or run in deleted or not reviewer or not at:
        return None
    path = project_dir / "v2" / "inspections" / run / "run.sqlite"
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return None
    try:
        with sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True) as db:
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            if "id" not in {row[1] for row in db.execute("pragma table_info(photos)")}:
                return None
            found = {row[0] for row in db.execute(
                "select id from photos where decision=? and reviewer=? and reviewedAt=?", (decision, reviewer, at))}
            if "decisions" in tables:
                found |= {row[0] for row in db.execute(
                    "select pid from decisions where event='decision' and decision=? and actor=? and at=?",
                    (decision, reviewer, at))}
            if len(found) != 1:
                return None
            pid, = found
            row = db.execute("select details from evidence where pid=?", (pid,)).fetchone() if "evidence" in tables else None
            return pid, (json.loads(row[0]).get("pixels") if row else None)
    except (sqlite3.Error, ValueError, TypeError, AttributeError, OSError):
        return None


def line_passes(project_dir):
    """What the upgrade does with stored line passes that repeated a person's decision and that the old
    version did not follow: ``(tracked, withdrawn, unverified)``.

    ``tracked`` still stand and are followed from then on. ``withdrawn`` repeated a decision that has changed
    or is contradicted. ``unverified`` cannot be matched to their original with certainty. The last two stop
    counting as passes and wait for a person. The server applies the same rule (carried.adopt_lines)."""
    ledger = project_dir / "v2" / "line-decisions.sqlite"
    if ledger.is_symlink() or not ledger.is_file():
        return 0, 0, 0
    try:
        with sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True) as db:
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            if "decisions" not in tables:
                return 0, 0, 0
            followed = ({name for name, in db.execute("select id from line_copies")} if "line_copies" in tables else set())
            records = [json.loads(body) for identifier, body in db.execute(f"select id,body from decisions where {LINE_REPEAT}")
                       if identifier not in followed]
    except (sqlite3.Error, ValueError, TypeError):
        return 0, 0, 0  # An unreadable ledger is reported by the upgrade itself, never guessed at here.
    if not records:
        return 0, 0, 0
    rows = list(inspection_rows(project_dir))
    deleted = set()
    catalogue = project_dir / "v2" / "catalog.sqlite"
    if catalogue.is_file() and not catalogue.is_symlink():
        with sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True) as db:
            row = db.execute("select body from meta where id=1").fetchone()
            archives = (json.loads(row[0]) if row else {}).get("archivedInspections") or {}
            deleted = {run for run, entry in archives.items() if isinstance(entry, dict) and entry.get("deletedAt")}
    unverified, repeats = 0, []
    for number, record in enumerate(records):
        carried = record["carriedDecision"]
        found = line_original(project_dir, carried, deleted)
        if found is None:
            unverified += 1
            continue
        repeats.append(dict(run="line", pid=number, decision=carried["decision"], pixels=found[1],
                            source_run=carried["sourceRun"], source_pid=found[0]))
    withdrawn = sum(run == "line" for run, _, _ in unsupported_copies(rows + repeats))
    return len(repeats) - withdrawn, withdrawn, unverified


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
            percent = (json.loads(row[0]) if row else {}).get("secondCheckPercent", 0)
        if not percent:
            return 0
        with sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True) as db:
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            if "decisions" not in tables or "line_single_checked" in tables and db.execute(
                    "select 1 from line_single_checked where id=1").fetchone():
                return 0  # no records, or an installation that has listed them already
            count = 0
            for identifier, body in db.execute("""select id,body from decisions
                    where json_extract(body,'$.source')='api' and json_extract(body,'$.humanVerdict')='OK'
                    and json_extract(body,'$.verdict')='합격' and json_extract(body,'$.lineSecondCheck') is null"""):
                history = json.loads(body).get("overrideHistory") or []
                last = history[-1] if history and isinstance(history[-1], dict) else None
                if last is None or last.get("decision") != "OK":
                    continue
                key = f"line/{identifier}/{last.get('revision') or len(history)}"
                count += percent == 100 or int(hashlib.sha256(key.encode()).hexdigest(), 16) % 100 < percent
            return count
    except (sqlite3.Error, ValueError, TypeError):
        return 0  # An unreadable ledger is reported by the upgrade itself, never guessed at here.


def service_setting(data, name):
    """The upgrade runs in a terminal. The service that starts afterwards reads its own environment file."""
    file = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "modu-team/env"
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        lines = []
    values = dict(line.split("=", 1) for line in lines if "=" in line and not line.lstrip().startswith("#"))
    values = {key.strip(): value.strip("\"'") for key, value in values.items()}
    if values.get("MV_DATA") and Path(values["MV_DATA"]).resolve() == data.resolve():
        return values.get(name, "")
    return os.environ.get(name, "")


def refused_roots(data):
    """Fixed inspection folders the new version refuses to start with (inspection_folders.validate_startup)."""
    own = [path.resolve() for path in (data, Path.cwd(), *(Path.home() / name for name in (".ssh", ".config", ".gnupg")))]

    def overlaps(first, second):
        return first.is_relative_to(second) or second.is_relative_to(first)

    for value in filter(None, service_setting(data, "MODU_INSPECTION_ROOTS").split(os.pathsep)):
        path = Path(value)
        plain = value == value.strip() and path.is_absolute() and path.anchor == "/" and ".." not in path.parts
        if not plain or not one_line(value) or any(place in TOO_BROAD or any(overlaps(place, tree) for tree in (*SYSTEM_TREES, *own))
                            for place in (path, path.resolve())):
            yield value


def closed_registrations(data):
    """Registered folders outside every allowed folder. The new version keeps them and opens none of them."""
    file = data / "inspection-folders.sqlite"
    if file.is_symlink() or not file.is_file():
        return
    fixed = [Path(value) for value in service_setting(data, "MODU_INSPECTION_ROOTS").split(os.pathsep) if value]
    try:
        with sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True) as db:
            tables = {name for name, in db.execute("select name from sqlite_master where type='table'")}
            rows = db.execute("select name,input,output from folders order by name").fetchall() if "folders" in tables else []
            added = []
            if "roots" in tables:
                waiting = "pending" in {column[1] for column in db.execute("pragma table_info(roots)")}
                added = [Path(path) for path, in db.execute(
                    "select path from roots" + (" where pending=0" if waiting else ""))]
    except sqlite3.Error:
        return  # An unreadable registry is reported by the server itself, never guessed at here.
    allowed = fixed + [path for path in added if not any(other.is_relative_to(path) for other in fixed)]
    for name, *paths in rows:
        if any(path and not any(Path(path).is_relative_to(root) for root in allowed) for path in paths):
            yield name


if __name__ == "__main__":
    data = Path(sys.argv[1])
    for name in closed_registrations(data):
        print(f"업그레이드 후 열 수 없는 서버 폴더 | {name} | 등록할 수 있는 경로 밖에 있습니다. 업그레이드한 뒤 "
              "관리 → 서버 폴더에서 입력과 복사 경로를 각각 추가하십시오. 그 전에는 이 폴더로 검사할 수 없습니다.", file=sys.stderr)
    if refused := list(refused_roots(data)):
        for value in refused:
            print(f"업그레이드 후 서비스를 시작할 수 없는 설정 | MODU_INSPECTION_ROOTS | {value if one_line(value) else ascii(value)} | "
                  "운영체제 폴더, 여러 용도의 최상위 폴더, 제품의 데이터 폴더나 설치 폴더와 겹치는 경로와 제어 문자가 있는 "
                  "경로는 쓸 수 없습니다. 그 안의 검사용 폴더로 바꾸십시오.",
                  file=sys.stderr)
        sys.exit(3)
    cache = Path(os.environ.get("PRETRAINED_WEIGHTS_CACHE_DIR") or data / "state/getitune-weights")
    normal_checks = []
    rows = list(affected(data, cache, normal_checks=normal_checks))
    for directory in normal_checks:
        print(f"업그레이드 시 양품 이름표 확인 예정 | {directory.name} | "
              "기존 이름에서 하나로 정해지면 기록합니다. 그 외에는 라인 검사를 중지하고 사진을 재검으로 보냅니다.",
              file=sys.stderr)
    for directory, count in inherited_to_review(data):
        print(f"업그레이드 시 이어받은 판정 재검 예정 | {directory.name} | {count}장 | "
              "원래 검사에서 판정이 바뀌었거나 같은 사진의 판정이 서로 달라 재검으로 되돌립니다.", file=sys.stderr)
    for directory, (tracked, withdrawn, unverified) in line_passes_to_review(data):
        print(f"업그레이드 시 라인 합격 확인 예정 | {directory.name} | 사람의 판정을 이어받아 라인에 합격으로 답한 기록 "
              f"{tracked + withdrawn + unverified}건 | 그대로 유지 {tracked}건 | 원래 판정이 바뀌어 재검 {withdrawn}건 | "
              f"원래 판정을 확인할 수 없어 재검 {unverified}건 | 재검으로 바뀐 기록은 합격으로 세지 않으며 "
              "운영 현황에 알립니다.", file=sys.stderr)
    for directory in sorted((data / "projects").glob("*")):
        if directory.is_symlink() or (directory / "v2").is_symlink() or not (directory / "v2").is_dir():
            continue
        if count := single_person_line_passes(directory):
            print(f"업그레이드 시 라인 합격 두 사람 확인 안내 예정 | {directory.name} | 두 사람 확인 대상인데 한 사람의 "
                  f"판정만으로 합격이 된 라인 기록 {count}건 | 기록은 바꾸지 않고 운영 현황에 목록과 건수를 알립니다.",
                  file=sys.stderr)
    for directory, model in rows:
        print(f"업그레이드 시 운영 모델 지정 해제 예정 | {directory.name} | {model}", file=sys.stderr)
    if rows and "--ack-pretrained-removal" not in sys.argv[2:]:
        print("지정 해제 대상을 확인한 뒤 --ack-pretrained-removal 옵션으로 다시 실행하십시오.", file=sys.stderr)
        sys.exit(3)

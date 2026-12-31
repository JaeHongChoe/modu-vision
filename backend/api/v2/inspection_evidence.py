"""Frozen inference evidence and human decisions for inspection receipts."""

import hashlib
import importlib.metadata
import io
import json
import logging
import os
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps

from . import stored_values


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


DIGEST = "photoDigest"
"""In the stored result of a photo: the SHA-256 of the bytes that were judged. A verdict goes out with these alone
(``image_cache``)."""
RECORDS = "recordsPhotoDigests"
"""In the settings of an inspection: it was made by a release that writes ``DIGEST`` into the result of every photo it reads."""


def record_digest(result, data):
    """Every kind of inspection writes down here, with the result, which bytes it was made from."""
    result[DIGEST] = hashlib.sha256(data).hexdigest()


def runtime_stamp(root):
    """A cheap sign, taken for every photo, that what ``runtime_identity`` names was replaced. None (a file went away
    meanwhile) counts as changed."""
    from backend.engine import model_files
    try:
        return tuple((str(path.relative_to(root)), stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns,
                      stat.st_ctime_ns) for path in model_files.paths(root) for stat in [path.lstat()])
    except OSError:
        return None


def runtime_identity(root, held=None):
    """``held`` (``model_files.ModelFiles``): the model as it was read for judging, instead of the files as they are."""
    files = {}
    from backend import engine
    modules = ["inspection_session", "patch_inspection", "dense_patch", "patch_runtime", "getitune_runtime",
               "getitune_detection", "patchcore_runtime", "segmentation_runtime", "segmentation_geometry", "patchcore_tiles", "getitune_portable"]
    from backend.engine import model_files
    with model_files.using(held):
        from . import model_description
        settings = model_description.file(root / "model_meta.json")
    if settings.get("enhancement"):
        modules.extend(["enhancement_assets", "enhancement_runtime", "enhancement_portable"])
    if ("orientation.onnx" in held) if held is not None else (root/"orientation.onnx").is_file():
        modules.append("oriented_portable")
    sources = [Path(engine.__file__).parent / (name + ".py") for name in modules]
    sources.extend(Path(__file__).with_name(name + ".py") for name in ["routes", "segmentation", "verdict", "anomaly"])
    models = model_files.paths(root)
    if held is None and not any(path.suffix != ".json" for path in models) or any(model_files.linked(root, path) for path in models):
        return None
    if held is not None:
        if all(name.endswith(".json") for name in held.digests):
            return None  # a reader without weights of its own: the ones it uses are not named here
        files.update(held.digests)
        models = []
    for path in models + sources:
        with path.open("rb") as stream:
            files[str(path.relative_to(root)) if path in models else path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    versions = {}
    for name in ("onnxruntime", "onnxruntime-gpu", "numpy", "pillow", "torch", "openvino"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    return digest([files, versions, os.getenv("MODU_PATCH_ORT_DEVICE", "cpu")])


def pixel_identity(data):
    """The photo as people saw it: the same for every file that decodes to the same picture."""
    with Image.open(io.BytesIO(data)) as image:
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        return digest([rgb.size, hashlib.sha256(rgb.tobytes()).hexdigest()])


def evidence(data, spec, result, runtime, *, pixels=None):
    """``pixels``: the identity of the picture, where the caller has taken it from these bytes already."""
    pixels = pixels or pixel_identity(data)
    context = [pixels, spec["modelId"], runtime, spec["policyState"], spec["policy"], spec["mode"], spec["classes"]]
    regions = result.get("candidates", result.get("regions", result.get("boxes", [])))
    keys = [digest([context, region]) for region in regions]
    # What the model answered is said by its score and regions already; earlier versions did not keep it beside them.
    fields = {k: v for k, v in result.items() if k not in {"name", "processingMs", "heatmapOverlay", "modelWouldPass"}
              and not k.endswith("Url")}
    return dict(trial=bool(spec.get("trial")), pixels=pixels, fingerprint=digest([context, fields]) if runtime else None,
                regions=[dict(evidenceHash=k, decision=None, sourceRun=None) for k in keys],
                sourceRun=None, needsReview=False, blockOnUndo=False)


def _origin(prior, jid, region=None):
    """Keep the photo number from the run that made the decision, never from a later copy."""
    source = prior if region is None else region
    copied = source.get("sourceRun")
    origin = dict(sourceRun=copied or jid)
    photo_id = source.get("sourcePhotoId") if copied else prior.get("photoId")
    if type(photo_id) is int and photo_id > 0:
        origin["sourcePhotoId"] = photo_id
    if region is None:
        sorting = source.get("sourceSorting") if copied else prior.get("sorting")
        if type(sorting) is bool:
            origin["sourceSorting"] = sorting
    return origin


def deleted_source(archives, source_run, regions):
    """A copied photo or region can still name the original, now deleted, inspection."""
    return bool(archives and (
        archives.get(source_run, {}).get("deletedAt")
        or any(archives.get(region.get("sourceRun"), {}).get("deletedAt") for region in regions)
    ))


def inherit(current, previous, jid, *, archives=None):
    """Project one previous decision snapshot onto new, immutable evidence."""
    prior, decision = previous
    if archives and (archives.get(jid, {}).get("deletedAt")
                     or deleted_source(archives, prior.get("sourceRun"), prior["regions"])):
        current.update(needsReview=True, blockOnUndo=True)
        return None
    same_use = bool(current.get("trial")) == bool(prior.get("trial"))
    usable = same_use and current["fingerprint"] and prior["fingerprint"]
    exact = usable and current["fingerprint"] == prior["fingerprint"]
    current["needsReview"] = bool(prior["needsReview"] or (decision == "NG" and not exact))
    remaining = {r["evidenceHash"]: r for r in prior["regions"] if r["decision"]}
    for region in current["regions"]:
        old = remaining.pop(region["evidenceHash"], None) if usable else None
        if old:
            region.update(decision=old["decision"], **_origin(prior, jid, old))
    confirmed = [r for r in remaining.values() if r["decision"] == "confirm"]
    if confirmed:
        current["needsReview"] = True
    current["blockOnUndo"] = current["needsReview"]
    if current["needsReview"]:
        # Name the earlier human verdict that could not be carried, so the screen can say what it was.
        if decision:
            current["previousDecision"] = dict(_origin(prior, jid), decision=decision)
        elif prior.get("previousDecision"):
            current["previousDecision"] = prior["previousDecision"]
        elif confirmed:
            current["previousDecision"] = dict(_origin(prior, jid, confirmed[0]), decision=None)
    if exact and decision:
        current.update(_origin(prior, jid))
        return decision
    return None


_named = set()   # photos whose evidence could not be read and that the log named: once each, and not without end
NAMED_AT_MOST = 100


def interpreted(text):
    """The stored evidence (``details``) of one photo, and whether all of it could be read. An identity that is not there
    (``pixels``) is not known, as when it is null. When anything else is missing or of another kind, nobody can say what
    it held against the photo: it waits for a person, and nothing of it is copied as a pass or as a dismissed region.
    What can be read of it stays."""
    try:
        stored = json.loads(text) if text else None
    except (ValueError, TypeError):
        stored = None
    facts = dict(stored) if isinstance(stored, dict) else {}
    regions = facts.get("regions")
    known = [region for region in regions if isinstance(region, dict) and isinstance(region.get("evidenceHash"), str)
             and "decision" in region and region["decision"] in (None, "confirm", "dismiss")
             ] if isinstance(regions, list) else []
    wrong = {key for key in ("pixels", "fingerprint", "sourceRun") if not isinstance(facts.get(key), str | None)}
    if not isinstance(facts.get("previousDecision"), dict | None):
        wrong.add("previousDecision")
    whole = (not wrong and isinstance(regions, list) and len(known) == len(regions) and "fingerprint" in facts
             and isinstance(facts.get("needsReview"), bool))   # a number is no answer: 0 is not the "no" of this program
    facts.update({key: None for key in wrong}, regions=known)
    facts.setdefault("pixels", None)
    if not whole:
        facts.update(fingerprint=None, sourceRun=facts.get("sourceRun"), needsReview=True, blockOnUndo=True)
    return facts, whole


def _name(run, pid):
    if (run, pid) not in _named and len(_named) < NAMED_AT_MOST:
        _named.add((run, pid))
        logging.getLogger(__name__).warning(
            "The evidence of photo %s of inspection %s cannot be read: it waits for a person", pid, run)


def history(root, created, *, trial=False, deleted=()):
    """What earlier inspections hold against a new photo, by its picture and by its name. A photo whose evidence cannot be
    read holds its name, and its picture where that is known; it never stops the inspection that asks. Neither does an
    inspection whose file is damaged or does not open (``_by_ledger``)."""
    from . import store, unstarted

    records = {}
    for previous in root.parent.iterdir():
        if previous == root or previous.name in deleted or previous.is_symlink() or previous.name.startswith("."):
            continue
        there = store.run_file(previous)
        closed = None if there else unstarted.does_not_open(previous)
        if not there and closed is None:
            continue   # never made, or gone
        try:
            if closed is not None:
                raise closed
            found = _earlier(previous, created, trial)
        except unstarted.UNREADABLE as exc:
            if unstarted.passing(exc):
                raise
            unstarted.inspection_unreadable(dict(project_dir=str(root.parent.parent.parent)), previous.name, exc)
            found = _by_ledger(root.parent.parent, previous.name, trial)
        for name, entry in found:
            for key in (("pixels", entry[2]["pixels"]), ("name", name)):
                if key[1] is not None and (key not in records or entry[0] > records[key][0]):
                    records[key] = entry
    return records


def _by_ledger(directory, run, trial):
    """The same of an inspection whose file is damaged or does not open, from the project's decision records: every photo of
    it that is no pass now holds its picture and its name. The word that a record keeps does not say that: a pass can be
    held (``decision_records.pass_held``: nobody signed it, its second person is missing), and holds them like every
    re-check (J4-3). Nothing is known of its regions, so none is copied, and no pass is (``carried.source_facts``). What
    people decided on its photos is read from the ledger in any case."""
    from . import decision_records, store
    from .record_recovery import readable

    out, state = [], store.metadata(dict(project_dir=str(directory.parent)))[0]
    with decision_records.reading(directory) as db:
        for (body,) in db.execute("select body from mes.decisions where id>=? and id<?", (run + "-", run + ".")):
            record = readable(body)
            verdict = (record or {}).get("verdict")
            if (record is None or str(verdict).startswith("분류 · ")
                    or verdict == "합격" and decision_records.pass_held(record, state) is None):
                continue
            pixels, name, pid = record.get("pixels"), record.get("name"), record.get("rowId")
            facts = dict(fingerprint=None, pixels=pixels if isinstance(pixels, str) else None, regions=[], sourceRun=None,
                         needsReview=True, trial=trial, photoId=pid)
            out.append((name if isinstance(name, str) else None, (str(record.get("time") or ""), run, facts, None, None, None)))
    return out


def _earlier(previous, created, trial):
    """``[(name, entry)]`` of one earlier inspection."""
    from .inspection import connection, failed, photo_recipe
    from .inspection_counts import ensure, inputs_checked, model_inputs_checked
    from .original_input import stored_issue

    out = []
    with connection(previous) as db:
        spec = stored_values.run_spec(db)
        when = spec.get("createdAt") or ""
        if when >= created:
            return out
        if db.execute("select 1 from sqlite_master where name='evidence'").fetchone():
            # A new run may start before anyone has reopened the previous one.
            if not model_inputs_checked(db):
                try:
                    ensure(previous)
                except (sqlite3.DatabaseError, ValueError, TypeError, AttributeError):
                    # Its inputs stay unchecked: every photo is looked at below.
                    logging.getLogger(__name__).exception("An earlier inspection could not be brought up to date")
            rows = db.execute("""select photos.id,name,decision,reviewer,reviewedAt,details from photos
                                 left join evidence on photos.id=evidence.pid where details is not null or decision='NG'""")
        else:
            # Legacy runs can predate numbered photos. Keep the hold, without a made-up comparison.
            rows = db.execute("select null as id,name,decision,reviewer,reviewedAt,null as details from photos where decision='NG'")
        checked = inputs_checked(db)
        for row in rows:
            facts, whole = interpreted(row["details"]) if row["details"] is not None else (
                dict(fingerprint=None, pixels=None, regions=[], sourceRun=None, needsReview=False), True)
            if not whole:
                _name(previous.name, row["id"])
            facts["trial"] = bool(spec.get("trial"))
            if facts.get("inputIssue") or facts.get("modelInputIssue") or (not checked and row["id"] is not None
                    and (row["decision"] or any(r["decision"] for r in facts["regions"]))
                    and stored_issue(previous / str(row["id"]))):
                # Neither a pass nor a region dismissal may be copied from invalid evidence.
                # Keep earlier holds and confirmed defects available for conservative review.
                facts["fingerprint"] = None
                if row["decision"] or any(r["decision"] == "confirm" for r in facts["regions"]):
                    facts["needsReview"] = True
            if facts["trial"] != trial and not (facts["needsReview"] or row["decision"] == "NG"
                    or any(r["decision"] == "confirm" for r in facts["regions"])):
                continue
            if not facts["fingerprint"] and not facts["needsReview"] and row["decision"] != "NG":
                continue
            facts["photoId"] = row["id"]
            if row["id"] is not None and row["decision"] and not facts.get("sourceRun"):
                sorting = photo_recipe(db, spec, row["id"]).get("mode") == "sorting"
                if sorting and row["decision"] == "NG":
                    # A human closure of an unreadable photo is a reject, not a category called NG.
                    result = db.execute("select result from photos where id=?", (row["id"],)).fetchone()[0]
                    sorting = not failed(stored_values.photo(json.loads(result or "{}")))
                    if sorting and facts.get("inputIssue") and db.execute(
                            "select 1 from sqlite_master where name='decision_notes'").fetchone():
                        sorting = not db.execute("""select 1 from decision_notes where pid=? and revision=(
                                select max(revision) from decisions where pid=?)""", (row["id"], row["id"])).fetchone()
                facts["sorting"] = sorting
            out.append((row["name"], (when, previous.name, facts, row["decision"], row["reviewer"], row["reviewedAt"])))
    return out


def read(db, pid):
    return stored(db, pid)[0]


def stored(db, pid):
    """``interpreted`` for one photo of an open inspection; ``(None, True)`` when it has no evidence."""
    if db.execute("select 1 from sqlite_master where name='evidence'").fetchone():
        row = db.execute("select details from evidence where pid=?", (pid,)).fetchone()
        if row:
            facts, whole = interpreted(row[0])
            if not whole:
                file = next((path for _, name, path in db.execute("pragma database_list") if name == "main"), "")
                _name(Path(file).parent.name, pid)
            return facts, whole
    return None, True


# Where ``interpreted`` finds that not all of the evidence can be read, for a query over ``evidence``.
NOT_WHOLE = """case when not json_valid(details) or json_type(details) is not 'object' then 1 else
    coalesce(json_type(details,'$.needsReview'),'') not in ('true','false')
    or coalesce(json_type(details,'$.fingerprint'),'') not in ('text','null')
    or coalesce(json_type(details,'$.pixels'),'null') not in ('text','null')
    or coalesce(json_type(details,'$.sourceRun'),'null') not in ('text','null')
    or coalesce(json_type(details,'$.previousDecision'),'null') not in ('object','null')
    or json_type(details,'$.regions') is not 'array'
    or exists(select 1 from json_each(details,'$.regions') where case when type='object' then
        json_type(value,'$.evidenceHash') is not 'text' or json_type(value,'$.decision') is null
        or coalesce(json_extract(value,'$.decision'),'confirm') not in ('confirm','dismiss') else 1 end) end"""


REGION_ANSWERS = """create table if not exists region_decisions(
    id integer primary key, pid integer, evidenceHash text, previous text,
    decision text, actor text, at text, place text)"""


def region_schema(db):
    """The history of people's answers to the regions of a photo. ``place`` (JSON) says where an answer stands among
    the actions on the photo: ``after`` (the photo's latest revision when it was given), ``seq`` (its number in the
    project's order) and ``held`` (what stood against a pass that it brought back). An answer of an earlier version
    has none until the first start gives it one (``place_answers``): its time is no order."""
    db.execute(REGION_ANSWERS)
    if "place" not in {row[1] for row in db.execute("pragma main.table_info(region_decisions)")}:
        db.execute("alter table main.region_decisions add column place text")


def region_answers(db, pid, tables=None):
    """Every answer a person gave to a region of this photo, oldest first, as ``opinions.with_regions`` reads it. A
    region decision repeated from an earlier inspection is no answer here and has no row."""
    if tables is None:
        tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
    if "region_decisions" not in tables:
        return []
    found = []
    placed = "place" in {row[1] for row in db.execute("pragma main.table_info(region_decisions)")}
    for identifier, region, decision, actor, at, place in db.execute(
            f"""select id,evidenceHash,decision,actor,at,{'place' if placed else 'null'} from main.region_decisions
                where pid=? order by id""", (pid,)):
        found.append(dict(id=identifier, evidenceHash=region, decision=decision, actor=actor, at=at,
                          **(json.loads(place) if place else {"after": None})))
    return found


def place_answers(db):
    """At the first start of this version: an answer without its place was given after every action the photo has by
    then, as far as anybody can tell. Later actions come after it. Returns how many were placed."""
    tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
    if "region_decisions" not in tables:
        return 0
    region_schema(db)
    # A decision without a row yet (a repeat, or a photo of a version that kept no history) is the first action.
    latest = "coalesce((select decision is not null from main.photos p where p.id=region_decisions.pid),0)"
    if "decisions" in tables:
        latest = f"coalesce((select max(revision) from main.decisions d where d.pid=region_decisions.pid),{latest})"
    return db.execute(f"update main.region_decisions set place=json_object('after',{latest},'unknown',1) "
                      "where place is null").rowcount


def write(db, pid, details, *, seq=None):
    reviewed = [region for region in details["regions"] if region.get("reviewedAt")]
    if reviewed:
        current = read(db, pid) or {}
        previous = {region["evidenceHash"]:region for region in current.get("regions", [])}
        for region in reviewed:
            old = previous.get(region["evidenceHash"], {})
            if old.get("reviewedAt") == region["reviewedAt"]:
                continue
            region_schema(db)
            rows = db.execute("select 1 from main.sqlite_master where name='decisions'").fetchone()
            after = db.execute("select max(revision) from main.decisions where pid=?", (pid,)).fetchone()[0] if rows else None
            db.execute("""insert into region_decisions(pid,evidenceHash,previous,decision,actor,at,place)
                          values(?,?,?,?,?,?,?)""",
                       (pid,region["evidenceHash"],old.get("decision"),region["decision"],region.get("reviewer"),
                        region["reviewedAt"],json.dumps(dict(after=after or 0, seq=seq, **(
                            {"viaAssistant": True} if region.get("viaAssistant") else {})))))
    db.execute("insert or replace into evidence values(?,?)", (pid, json.dumps(details)))

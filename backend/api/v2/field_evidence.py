"""Prospective evidence for one immutable model, normal label and pass cutoff."""
import hashlib
import io
import json
import secrets
from pathlib import Path

from PIL import Image

from .classification_gate import needed, upper95

DEFAULT_GOOD_ONLY_MODE = "pass_while_unverified"
DEFAULT_AUDIT_PERCENT = 5


def schema(db):
    db.execute("create table if not exists mes.field_summary(key text primary key, body text not null)")
    db.execute("create table if not exists mes.field_notices(id integer primary key, key text, body text)")
    for index, paths in (("field_digest", ("$.fieldAssignment.key", "$.photoHash")),
                         ("field_group", ("$.fieldAssignment.key", "$.fieldAssignment.group")),
                         ("field_scope", ("$.fieldAssignment.key", "$.fieldAssignment.scope"))):
        columns = ", ".join(f"json_extract(body,'{path}')" for path in paths)
        db.execute(f"create index if not exists mes.{index} on decisions({columns}) "
                   "where json_extract(body,'$.fieldAssignment.key') is not null")
    db.execute("""create index if not exists mes.field_records on decisions(
        json_extract(body,'$.fieldAssignment.key')) where json_extract(body,'$.fieldAssignment.key') is not null""")


def configuration(model, facts, state):
    if "missRateUpper95" not in facts and not facts.get("onlyGoodCalibration"):
        return None
    cutoff = facts.get("effectiveThreshold", facts.get("threshold"))
    if cutoff is None or facts.get("reason") == "no_training_pass_cutoff":
        return None
    return current_controls(dict(key=json.dumps([model, cutoff, facts.get("normalLabel")], ensure_ascii=False), cutoff=cutoff,
                validationDefects=facts.get("independentDefects", 0), validationMisses=facts.get("independentMisses", 0),
                prospectiveOnly=bool(facts.get("prospectiveOnly")), goodOnly=bool(facts.get("onlyGoodCalibration")), baseReason=facts.get("reason")), state)


def current_controls(config, state):
    return dict(config, target=state.get("missRateTarget", .05), override=None if config.get("prospectiveOnly") and config.get("baseReason") != "scratch_initialization" else state.get("autoOkOverride"),
                mode=state.get("goodOnlyStartingMode", DEFAULT_GOOD_ONLY_MODE),
                percent=max(state.get("fieldAuditPercent", DEFAULT_AUDIT_PERCENT), state.get("secondCheckPercent", 0)))


def empty():
    return dict(caught=0, missed=0, confirmedGood=0, unsampledGood=0, unsampledDefects=0, approximateUnits=False, auditBundles=0,
                auditCaught=0, auditEligibleCaught=0, auditMissed=0, auditGood=0, auditPending=0, auditUpper95=None, unsampledConfirmations=0,
                observedPassMiss=False, lastChange=None)


def read(db, key):
    row = db.execute("select body from mes.field_summary where key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else empty()


def permission(config, field):
    defects = config["validationDefects"] + field["caught"] + field["missed"]
    misses = config["validationMisses"] + field["missed"]
    bound = upper95(misses, defects)
    verified = bound is not None and bound <= config["target"]
    reason = config["baseReason"]
    if reason in (None, "miss_bound_exceeded", "independent_defect_missed"):
        reason = None if verified else "miss_bound_exceeded"
        if (config["goodOnly"] and config["mode"] == DEFAULT_GOOD_ONLY_MODE
                and not field["observedPassMiss"]):
            reason = None
    override = config.get("override") or {}
    signature = dict(modelId=json.loads(config["key"])[0], threshold=config["cutoff"], reason=reason,
                     independentDefects=defects, independentMisses=misses, missRateTarget=config["target"])
    legacy_reason = config["goodOnly"] and reason == "no_independent_defect_check" and not field["observedPassMiss"]
    if legacy_reason and "independentDefects" not in override and not defects:
        signature = {k: signature[k] for k in ("modelId", "reason", "threshold")}
    authorized = (reason in ("miss_bound_exceeded", "scratch_initialization") or legacy_reason) and override.get("enabled") and all(
        override.get(k) == v for k, v in signature.items())
    return dict(independentDefects=defects, independentMisses=misses, missRateUpper95=bound,
                additionalZeroMissDefectsNeeded=None if reason in ("insufficient_localization", "scratch_initialization") else needed(misses, defects, config["target"]),
                reason=reason, reviewAllNormal=bool(reason and not authorized), autoOkOverride=override if authorized else None,
                verified=verified and not reason, closedAgainReason="confirmed_pass_miss" if reason and field["observedPassMiss"] else None)


def fingerprint(data):
    with Image.open(io.BytesIO(data)) as image:
        pixels = list(image.convert("L").resize((9, 8), Image.Resampling.LANCZOS).getdata())
    bits = sum((pixels[y*9+x] > pixels[y*9+x+1]) << (y*8+x) for y in range(8) for x in range(8))
    return f"{bits:016x}"


def assignments(db, key):
    return (json.loads(row[0]) for row in db.execute("""select json_object(
        'fieldAssignment',json_extract(body,'$.fieldAssignment'),
        'overrideHistory',json_extract(body,'$.overrideHistory'),
        'photoHash',json_extract(body,'$.photoHash'),
        'humanVerdict',json_extract(body,'$.humanVerdict'),
        'decisionSourceRun',json_extract(body,'$.decisionSourceRun')) from mes.decisions
        where json_extract(body,'$.fieldAssignment.key') is not null and json_extract(body,'$.fieldAssignment.key')=?
        order by at,id""", (key,)))


def score_valid(result, spec):
    from .anomaly import valid_score
    if spec["task"] in ("detection", "segmentation"):
        regions = result.get("boxes" if spec["task"] == "detection" else "regions")
        return (isinstance(regions, list) and not result.get("processingError")
                and not result.get("truncated") and all(valid_score(r.get("confidence")) for r in regions))
    if spec["task"] == "classification" and result.get("prediction") not in spec["classes"]:
        return False
    score = result.get("score") if result.get("score") is not None else result.get("confidence")
    return valid_score(score) and not result.get("processingError")


def assign(db, config, digest, group, scope, visual, excluded, would_pass):
    key = config["key"]
    previous = None
    gate = permission(config, read(db, key))
    ever_open = not gate["reviewAllNormal"] or bool(db.execute("""select 1 from mes.decisions
        where json_extract(body,'$.fieldAssignment.key')=? and (json_extract(body,'$.fieldAssignment.stream')!='held'
        or json_extract(body,'$.fieldOpenedAt') is not null)
        limit 1""", (key,)).fetchone())
    same = db.execute("""select json_extract(body,'$.fieldAssignment') from mes.decisions
        where json_extract(body,'$.fieldAssignment.key')=? and
        (json_extract(body,'$.photoHash')=? or json_extract(body,'$.fieldAssignment.group')=?)
        order by at,id limit 1""", (key, digest, group)).fetchone()
    if same:
        previous = json.loads(same[0])
    elif not group and visual:
        candidates = db.execute("""select json_extract(body,'$.fieldAssignment.visual'),
            json_extract(body,'$.fieldAssignment') from mes.decisions
            where json_extract(body,'$.fieldAssignment.key')=? and json_extract(body,'$.fieldAssignment.scope')=?
            and json_extract(body,'$.fieldAssignment.group') is null order by at,id""", (key, scope))
        fingerprint_value = int(visual, 16)
        for candidate, assignment in candidates:
            if candidate and (fingerprint_value ^ int(candidate, 16)).bit_count() <= 4:
                previous = json.loads(assignment)
                break
    if previous:
        bundle, seed = previous["bundle"], previous["seed"]
    else:
        bundle = secrets.token_hex(16)
        seed = secrets.token_hex(32)
    draw = hashlib.blake2b(bytes.fromhex(seed), digest_size=8).hexdigest()
    stream = "held" if not ever_open else "audit" if int(draw, 16)*100 < config["percent"]*2**64 else "unsampled"
    percent = config["percent"]
    if previous and previous["stream"] != "held":
        stream, percent = previous["stream"], previous["percent"]
    return dict(key=key, config=config, bundle=bundle, group=group, scope=scope, visual=visual,
                seed=seed, draw=draw, stream=stream, excluded=excluded, wouldPass=would_pass,
                suspended=gate["reviewAllNormal"], automaticPass=bool(would_pass and stream == "unsampled" and not gate["reviewAllNormal"]),
                percent=percent, newBundle=previous is None)


def unified_bundles(rows):
    # An explicit LOT or byte-identical photo can link two previously distinct
    # bundles. Replay these links before counting, including on later reverts.
    parents = {}
    aliases = {}
    def root(unit):
        while parents[unit] != unit:
            parents[unit] = parents[parents[unit]]
            unit = parents[unit]
        return unit
    for row in rows:
        a = row["fieldAssignment"]
        unit = a["bundle"]
        parents.setdefault(unit, unit)
        for tag, value in (("hash", row["photoHash"]), ("group", a["group"])):
            if value:
                other = aliases.setdefault((tag, value), unit)
                parents[root(unit)] = root(other)
    return {unit:root(unit) for unit in parents}


def summarize(rows):
    # A carried decision repeats an earlier person's decision on identical
    # evidence. That evidence unit was counted (or excluded) with the original.
    rows = [row for row in rows if not row.get("decisionSourceRun")]
    canonical = unified_bundles(rows)
    totals = empty()
    bundles = {}
    for row in rows:
        a = row["fieldAssignment"]
        bundle = bundles.setdefault(canonical[a["bundle"]], dict(approximate=False, excluded=False, passMiss=False, streams={}))
        bundle["approximate"] |= not a["group"]
        bundle["excluded"] |= a["excluded"]
        history = row.get("overrideHistory") or []
        if history:
            at = history[-1]["at"]
            totals["lastChange"] = max(totals["lastChange"] or at, at)
        truth = row.get("humanVerdict") if history and not row.get("decisionSourceRun") else None
        miss = truth == "NG" and a["wouldPass"]
        bundle["passMiss"] |= miss and a["stream"] != "held" and (a["stream"] == "audit" or a["automaticPass"])
        b = bundle["streams"].setdefault(a["stream"], dict(good=False, defect=False, missed=False, pending=False))
        b["good"] |= truth == "OK"
        b["defect"] |= truth == "NG"
        b["missed"] |= miss
        b["pending"] |= truth is None

    # Score-ranked review can resolve obvious defects first. Count favorable
    # outcomes only through the completed arrival-order prefix. Misses take
    # effect immediately, including when an earlier review is still pending.
    pending = False
    for bundle in bundles.values():
        totals["observedPassMiss"] |= bundle["passMiss"]
        if bundle["excluded"]:
            continue
        streams = bundle["streams"]
        totals["approximateUnits"] |= bundle["approximate"]
        if "unsampled" in streams:
            b = streams["unsampled"]
            totals["unsampledConfirmations"] += b["good"] or b["defect"]
            totals["unsampledGood"] += b["good"] and not b["defect"]
            totals["unsampledDefects"] += b["defect"]
        eligible = [b for stream,b in streams.items() if stream != "unsampled"]
        pending |= any(b["pending"] for b in eligible)
        if "audit" in streams:
            b = streams["audit"]
            totals["auditBundles"] += 1
            totals["auditMissed"] += b["missed"]
            totals["auditPending"] += b["pending"]
            totals["auditCaught"] += b["defect"] and not b["missed"]
            totals["auditEligibleCaught"] += b["defect"] and not b["missed"] and not pending
            totals["auditGood"] += b["good"] and not b["defect"]
        missed = any(b["missed"] for b in eligible)
        defective = any(b["defect"] for b in eligible)
        totals["missed"] += missed
        totals["caught"] += defective and not missed and not pending
        totals["confirmedGood"] += any(b["good"] for b in streams.values()) and not any(b["defect"] for b in streams.values())
    totals["auditUpper95"] = upper95(totals["auditMissed"], totals["auditEligibleCaught"] + totals["auditMissed"])
    return totals


def refresh(db, item, previous):
    a = item["fieldAssignment"]
    before = read(db, a["key"])
    # An unconfirmed new bundle at the tail cannot change the completed prefix.
    # Most production inputs after opening never receive a human revision.
    append = (not previous and a["newBundle"] and not item.get("overrideHistory") and not item.get("decisionSourceRun")
              and not db.execute("select 1 from mes.decisions where (at,id)>(?,?) limit 1",
                                 (item["time"], item["decisionId"])).fetchone())
    if append:
        totals = dict(before)
        if not a["excluded"]:
            totals["approximateUnits"] |= not a["group"]
            totals["auditBundles"] += a["stream"] == "audit"
            totals["auditPending"] += a["stream"] == "audit"
    else:
        totals = summarize(assignments(db, a["key"]))
    db.execute("insert or replace into mes.field_summary values(?,?)", (a["key"], json.dumps(totals)))
    new_miss = (item.get("humanVerdict") == "NG" and previous.get("humanVerdict") != "NG" and a["wouldPass"]
                and not item.get("decisionSourceRun"))
    config = item.get("fieldReviewPolicy") or a["config"]
    now = permission(config, totals)
    prior = permission(config, before)
    opened = not now["reviewAllNormal"] and prior["reviewAllNormal"]
    if opened and not item.get("fieldOpenedAt"):
        at = totals["lastChange"] or item["time"]
        db.execute("update mes.decisions set body=json_set(body,'$.fieldOpenedAt',?) where id=?",
                   (at, item["decisionId"]))
    closed = now["reviewAllNormal"] and not prior["reviewAllNormal"]
    kinds = ["field_gate_opened"] if opened else []
    if closed or (new_miss and (a["stream"] == "audit" or (a["config"]["goodOnly"] and a["automaticPass"]))):
        kinds.append("field_pass_miss" if new_miss else "field_gate_closed")
    if kinds:
        at = item["overrideHistory"][-1]["at"] if item.get("overrideHistory") else item["time"]
        unverified = (config["goodOnly"] and config["mode"] == DEFAULT_GOOD_ONLY_MODE
                      and not prior["verified"] and not prior["reviewAllNormal"] and not prior["reason"])
        first_miss = ("field_pass_miss" in kinds and unverified and not before["observedPassMiss"]
                      and not db.execute("select 1 from mes.field_notices where key=? "
                                         "and json_extract(body,'$.goodOnlyFirstMiss')=1 limit 1",
                                         (a["key"],)).fetchone())
        row_id = item.get("rowId")
        for kind in kinds:
            event = dict(type=kind, time=at, modelId=item["modelId"], decisionId=item["decisionId"],
                         runId=item.get("runId"), rowId=str(row_id) if row_id is not None else None,
                         lineDecisionId=item["decisionId"] if item.get("source") == "api" else None,
                         goodOnlyUnverified=unverified,
                         goodOnlyFirstMiss=kind == "field_pass_miss" and first_miss,
                         gate=now, previousGate=prior)
            body = json.dumps(event)
            db.execute("insert into mes.field_notices(key,body) values(?,?)", (a["key"], body))
            db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (body,))


def apply(project, model_id, state, facts):
    from . import decision_records, store
    config = configuration(model_id, facts, state)
    if not config or "project_dir" not in project:
        return facts
    directory = store.v2_dir(project)
    field = empty()
    if (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            field = read(db, config["key"])
            notice = db.execute("select body from mes.field_notices where key=? order by id desc limit 1",
                                (config["key"],)).fetchone()
    else:
        notice = None
    gate = permission(config, field)
    if gate["reviewAllNormal"] and notice:
        kind = json.loads(notice[0])["type"]
        if kind != "field_gate_opened":
            gate["closedAgainReason"] = kind
    return dict(facts, fieldConfig=config, fieldEvidence=field, missRateTarget=config["target"]) | gate


def excluded_inputs(project, model_id):
    from . import model_manifests
    photos = model_manifests.model_state(project, model_id)["photos"]
    # All frozen splits are excluded, including independent validation already counted above.
    inputs = list(photos.values())
    if not inputs and project.get("task") == "anomaly":
        recipe = Path(project["models_dir"]) / model_id / "patchcore-input.json"
        if recipe.is_file() and not recipe.is_symlink():
            saved = json.loads(recipe.read_text(encoding="utf-8"))
            rows = saved.get("rows") or []
            inputs = [r for r in rows if isinstance(r, dict)]
            paths = [Path(name) for name in saved.get("paths", [])]
            # Older anomaly recipes reference the content-addressed photos.json
            # frozen before training. Verify the directory digest and train set.
            family = Path(project["project_dir"]).resolve() / "v2" / "family-inputs"
            if not inputs and paths and all(p.is_relative_to(family) for p in paths):
                snapshot = family / paths[0].relative_to(family).parts[0]
                manifest = snapshot / "photos.json"
                if not snapshot.is_symlink() and manifest.is_file() and not manifest.is_symlink():
                    payload = manifest.read_bytes()
                    if snapshot.name == "anomaly-v2-" + hashlib.sha256(payload).hexdigest():
                        frozen = json.loads(payload)
                        train = {snapshot / r["file"] for r in frozen if r["split"] == "train" and r["label"] == "good"}
                        if train == set(paths):
                            inputs = frozen
    groups = {p[k] for p in inputs for k in ("partId", "groupKey") if p.get(k)}
    return {p["sha256"] for p in inputs if p.get("sha256")}, groups, bool(inputs) and all(p.get("sha256") for p in inputs)

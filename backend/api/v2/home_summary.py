"""Home cards from catalog metadata and aggregate inspection results."""
import json
import sqlite3
from itertools import islice
from pathlib import Path
import time
from typing import Literal

from .designation import PassCriterion, needs_pretrained_file
from .paging import Limit, Offset, visible_projects
from .response_models import ProjectTask, TrainingDeviceState
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.api.routes_project import _load_project_unfenced
from backend.assistant.catalogue import policy
from . import access, evaluation_jobs, inspection, listed_files, model_binding, model_description, photo_pages, release_answers, review_counts, routes, store
from .errors import ApiV2Error, NotKnownYet, page_not_in_time
from . import line_keys, operations_status, record_wait, shared_cards, unstarted

router = APIRouter()
# Seconds since the page was asked for, after which it begins no more computation and waits for none that others began. The
# projects that are left are named in ``uncounted``. What was computed until then is there for the next page.
COMPUTE_SECONDS, WAIT_SECONDS = 3., 3.5


class HomeRun(BaseModel):
    id: str
    # Only this inspection. HomeProject.awaitingReviewCount covers every active run.
    reviewCount: int
    trial: bool = False
    displayName: str
    modelId: str
    modelDisplayName: str
    state: str
    createdAt: str | None


class FieldNotice(BaseModel):
    type: Literal["field_gate_opened", "field_gate_closed", "field_pass_miss"]
    time: str
    modelId: str
    decisionId: str
    deletedRun: bool = False
    runId: str | None = None
    rowId: str | None = None
    lineDecisionId: str | None = None
    goodOnlyUnverified: bool | None = None
    goodOnlyFirstMiss: bool | None = None
    missSource: Literal["audit", "automatic", "held"] | None = None
    gate: dict
    previousGate: dict


class WatchBehind(BaseModel):
    """The running watches of a project that are behind (``WatchProgress.behind``), and the one whose oldest photo waits longest."""
    count: int = Field(ge=1)
    inputId: str
    inputName: str | None = None
    waiting: int = Field(ge=1, description="unsecured and unjudged photos of the named watch")
    oldestWaitingAt: str
    receivedPerMinute: float | None = None
    finishedPerMinute: float | None = None


class HomeProject(BaseModel):
    currentEvaluation: model_binding.CurrentEvaluation | None = None
    access: access.EffectiveAccess
    projectId: str
    name: str
    stage: Literal["photos", "labels", "model", "inspection"]
    nextAction: Literal["add_photos", "label_photos", "train_model", "start_inspection", "retrain_model", "review_model", "open_inspection", "review_inspection"]
    latestRun: HomeRun | None
    reviewRunId: str | None
    reviewRun: HomeRun | None
    task: ProjectTask
    coverUrl: str | None
    reviewCount: int
    needsReviewCount: int
    automaticPassHeld: bool | None = None
    automaticPassUnknown: bool = False   # a job makes the evaluation that decides it
    automaticRejectHeld: bool | None = None
    passAuthority: Literal["verified", "manager_release", "unverified_pass"] | None = None
    passReason: str | None = None
    trainingHold: Literal["normal_label_changed", "no_field_gate"] | None = None
    passCriterion: PassCriterion | None = None
    latestFieldNotice: FieldNotice | dict | None = None
    latestInputNotice: operations_status.InputStoppedNotice | None = None
    watchBehind: WatchBehind | None = None
    awaitingReviewCount: int
    trialReviewCount: int = 0
    readAt: str | None = Field(None, description="when all of this was read, if that is not now: an inspection of the project "
                               "stores without a pause and its files are busy")
    waitsToStore: bool | None = Field(None, description="an inspection of it cannot store its results for now and goes on by itself")
    ledgerLoss: operations_status.LedgerLoss | None = None
    copyFolderHold: Literal["unconfirmed", "missing", "other"] | None = Field(
        None, description="for whoever manages the project: copies wait because the output folder they are for is not "
                          "confirmed as the registered one")


class StorageWarning(BaseModel):
    message: str
    freeBytes: int
    minimumFreeBytes: int


class UncountedProject(BaseModel):
    projectId: str
    name: str


class HomeSummary(BaseModel):
    places: int  # projects taken from the list, even when a summary could not be given
    items: list[HomeProject]
    # Projects whose settings changed, whose ledger is still being indexed, or for which this page had no time left
    # (``COMPUTE_SECONDS``). None of their numbers are known.
    uncounted: list[UncountedProject] = []
    trainingDevice: TrainingDeviceState | None = None
    storageWarning: StorageWarning | None = None
    # The projects that are missing in ``items`` because they could not be started or read, and those with an inspection
    # that cannot be read.
    stoppedProjects: list[unstarted.StoppedProject] = []


def should_retrain(project, model_id, *, approval_missing=False, state=None):
    """Whether the result screen tells the user not to inspect with this detection or segmentation model.

    None means the file could not be read. Reads only saved evaluation files, so the home screen never runs a model. The reasons are the result
    screen's: no approved pretrained file (missing or switched off on the server), or too few defects located.
    """
    if project.get("task") not in ("detection", "segmentation") or not project.get("models_dir"):
        return False
    from backend.engine.training_recipes import recorded_pretrained_status
    from . import missed_evidence, stored_results
    from .localization_gate import recorded_refusal

    status = recorded_pretrained_status(missed_evidence.or_unknown(
        project, model_id, lambda: stored_results.described(project, model_id, "model_meta.json"), {})) or {}
    if status.get("used") is not False and approval_missing:
        return True
    if status.get("used") is False and status.get("reason") in ("file_missing", "server_disabled"):
        return True
    refusal = recorded_refusal(project, model_id, state)
    if refusal and refusal["reason"] == "evaluation_unreadable":
        return None
    return refusal is not None


def review_queue(runs):
    """Prefer real inspection work while preserving newest-first order within each group."""
    pending = [run for run in runs if run["reviewCount"]]
    # An inspection with a first decision left goes before one that only waits for second persons.
    first = next(iter(sorted(pending, key=lambda run: (not run.get("firstDecisions", run["reviewCount"]),
                                                       bool(run.get("trial"))))), None)
    return first, sum(run["reviewCount"] for run in pending if run.get("trial"))


def _ready_for_training(task, counts):
    if task == "classification":
        # Match the browser's five-photo minimum per label, including empty labels.
        labels = counts["labels"]
        return len(labels) >= 2 and min(labels.values()) >= 5
    if task in ("anomaly", "detection", "segmentation"):
        return counts.get("ready", False)
    return counts["total"] > counts.get("unlabeled", counts["total"])


class _UnknownInspection(Exception):
    """The fault is already logged with its inspection number."""


def miss_source(db, notice):
    """Older notices did not keep the intake assignment. Do not guess from the current gate."""
    from . import field_evidence, record_recovery
    row = db.execute("select body from mes.decisions where id=?", (notice.get("decisionId"),)).fetchone()
    item = record_recovery.readable(row[0]) if row else None
    if not item:
        return None
    assignment = field_evidence.assigned(item)
    if assignment.get("stream") == "audit":
        return "audit"
    if assignment.get("automaticPass"):
        return "automatic"
    if assignment.get("wouldPass") or assignment.get("passWithheld"):
        return "held"
    return None


def watch_behind(watches):
    """From the watches the page has read already for a stopped input: nothing more is opened for it."""
    behind = [row for row in watches if (row.get("watchProgress") or {}).get("behind")]
    if not behind:
        return None
    first = min(behind, key=lambda row: row["watchProgress"]["oldestWaitingAt"])
    told = first["watchProgress"]
    return dict(count=len(behind), inputId=first["id"], inputName=first.get("displayName"),
                waiting=told["unsecured"] + told["unjudged"],
                **{key: told[key] for key in ("oldestWaitingAt", "receivedPerMinute", "finishedPerMinute")})


def model_action(project, state, model_id, designated, latest, last_inspected=None):
    """An outstanding new result precedes advice about the operating model. Never request an evaluation."""
    from . import designation, listed_use

    reference = designated or last_inspected
    if latest and reference and latest != reference:
        candidate = state["jobs"][latest]
        previous = state["jobs"].get(reference, {}).get("created_at")
        newer = previous is not None and candidate.get("created_at") is not None and candidate["created_at"] > previous
        scores = candidate.get("comparisonScores") or {}
        compared = (latest in (state.get("fieldComparisons") or {}) or
                    isinstance(scores, dict) and any(not key.startswith("selection-") and value
                                                     for key, value in scores.items()))
        if newer and not compared and not any(item.get("modelId") == latest for item in designation.history(state)):
            return "review_model"
    job = state["jobs"][model_id]
    if model_description.unreadable(project, model_id) or job.get("inputFormatBlocked") and not designated:
        return "retrain_model"
    from . import model_binding, model_manifests, stored_results
    latest_test = model_binding.current_evaluation(project, model_id, job, state)
    if ("training" in stored_results.unread(project, model_id, job) or not latest_test and (
            model_binding.other_files(project, model_id, job) or model_manifests.inputs_changed(state, job))):
        return "review_model"
    required = needs_pretrained_file(project, model_id)
    retrain = should_retrain(project, model_id, approval_missing=required, state=state)
    if retrain is None:
        return "review_model"
    if retrain:
        return "retrain_model"
    if project.get("models_dir") and job.get("manifestDigest"):
        try:
            entry = store.job_entry(project, model_id)
            use = listed_use.read(project, Path(project["models_dir"]) / model_id, entry, required, None)
        except (ApiV2Error, OSError, TypeError, ValueError):
            use = None  # An unreadable cache identity says nothing about the evaluation.
        if use and use["code"] == "not_usable":
            return "retrain_model"
    return "start_inspection"


def _held_without_evaluation(facts, state):
    """Whether the passes are held for a reason that no stored evaluation could take away."""
    if not facts.get("automaticPassSuspended"):
        return False
    if facts.get("regionHeld") or state.get("normalLabelRequired"):
        return True
    if facts.get("fieldReason"):
        return facts["fieldReason"] != "stored_evaluation_required"
    # Without a reason of its own the gate is open, and only the criterion holds.
    return not (facts.get("fieldConfig") or facts.get("enhancement"))


def _runs(project, actor, state, archives, required, moment):
    """The inspections that the first page counts, under what holds a pass at this moment (``held_now.Moment``)."""
    runs, names = [], {}
    # The ledger transaction ends before we open the first inspection.
    with record_wait.before_inspections(store.v2_dir(project)):
        passes = moment.held
    if passes.persons:   # whose word holds a pass: which inspection is opened first is not the same for everybody
        shared_cards.personal()
    for root in inspection.home(project).glob("[!.]*"):
        if ((root.name in archives and root.name not in required)
                or root.is_symlink() or not store.run_file(root)):
            continue
        try:
            run = inspection.status(root, project=project, model_entries=state["jobs"], model_names=names,
                                    check_state=state, held_passes=passes, reader=(actor or {}).get("username", "process-token"))
            # ``reviewCount`` is the photos that are a re-check now, for every reader and like every other page. The part
            # of it that only waits for a second person, or for the author of a reject who is somebody else, decides here
            # which inspection is opened first and is not told.
            run["firstDecisions"] = run["reviewCount"] - run.pop("unconfirmedPassCount", 0) - run.pop("othersRejectCount", 0)
            if root.name not in archives or run["reviewCount"]:
                runs.append(run)
            unstarted.summary_read(project, root.name)
        except inspection.UnlinkedInspection:
            continue
        except ApiV2Error:
            raise
        except Exception as exc:
            shared_cards.not_kept()
            if store.run_file(root):
                if unstarted.passing(exc):
                    raise
                if not unstarted.inspection_unreadable(project, root.name, exc):
                    raise _UnknownInspection from exc
    return runs


@listed_files.listing()
@inspection.listed_jobs()
def summarize(project, actor=None):
    from . import field_evidence
    from .model_kind import project_model_kind

    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        state, counts = photo_pages.metadata(db)
        if not access.role(state, actor):
            return None
        cover = db.execute("""SELECT id FROM photos WHERE json_extract(body,'$.inputIssue') IS NULL
                              ORDER BY added,id LIMIT 1""").fetchone()
        state["jobs"] = dict((jid, json.loads(body)) for jid, body in db.execute("select id, body from jobs"))
    archives = state.get("archivedInspections", {})
    required = field_evidence.pending_archives(project, {jid for jid, info in archives.items() if not info.get("deletedAt")})
    from . import held_now

    runs = held_now.at_one_moment(project, state, lambda moment: _runs(project, actor, state, archives, required, moment))
    runs.sort(key=lambda run: (run["createdAt"] or "", run["id"]), reverse=True)
    latest = next(iter(runs), None)
    review_run, trials = review_queue(runs)
    blocked = sum(run["needsReviewCount"] for run in runs)
    awaiting = sum(run["reviewCount"] for run in runs)
    designated = routes.active_model(project, state)
    newest = routes._latest_model(state, kind=project_model_kind(project))
    model_id = designated or newest
    if review_run:
        stage, action = "inspection", "review_inspection"
    elif latest and (not model_id or latest["state"] not in ("completed", "aborted")
                     or "operate" not in access.allowed_actions(access.role(state, actor))):
        stage, action = "inspection", "open_inspection"
    elif model_id:
        stage = "inspection" if latest else "model"
        action = model_action(project, state, model_id, designated, newest, latest and latest["modelId"])
    elif not counts["total"]:
        stage, action = "photos", "add_photos"
    elif not _ready_for_training(project["task"], counts):
        stage, action = "labels", "label_photos"
    else:
        stage, action = "model", "train_model"
    reject_held = held = notice = config = authority = pass_reason = criterion = None
    unknown = awaited = False
    training_hold = None
    if designated and project["task"] in ("anomaly", "classification", "detection", "segmentation"):
        policy_state = store.without_photos(state, counts)
        with evaluation_jobs.only_looking():
            try:
                facts = inspection.run_policy(project, designated, policy_state)
                # A list may trust the date of a training note for display. Certification
                # needs actual digests. Ask for them even if the note is newer than the files.
                # Until then only an allowance is unknown: a stop on record stays as the policy gave it.
                if facts and (facts.get("passCriterion") or {}).get("certification", {}).get("reason") == "no_evaluation":
                    root = model_binding.folder(project, designated)
                    if listed_files.unchanged_since_note(root):
                        listed_files.digests(root)
                        awaited = True
                    awaited = awaited or listed_files.awaited(root)
                    unknown = awaited and not _held_without_evaluation(facts, policy_state)
            except NotKnownYet as pending:
                facts, unknown = None, not pending.failed
        if facts is None or awaited:
            shared_cards.not_kept()
        # Without a policy an inspection leaves every pass to a person, so the page says "held".
        held = None if unknown else True if facts is None else facts.get("automaticPassSuspended")
        facts = facts or {}
        reject_held = facts.get("automaticRejectHeld")
        criterion = {} if awaited else facts.get("passCriterion") or {}
        pass_reason = criterion.get("reason") if held is False else None
        if held:
            training_hold = operations_status.training_hold(project, policy_state, designated)
        config = facts.get("fieldConfig")
        if config and held is False:
            authority = "verified" if facts.get("verified") else (
                "manager_release" if facts.get("autoOkOverride") else "unverified_pass")
        if config:
            from . import decision_records
            with decision_records.connection(store.v2_dir(project)) as db:
                last = db.execute("select body from mes.field_notices where key=? order by id desc limit 1",
                                  (config["key"],)).fetchone()
                notice = field_evidence.notice_now(json.loads(last[0])) if last else None
                if notice and notice.get("history"):   # an opening of an earlier version, beside the hold of this one
                    notice = None
                if facts.get("fieldReason") in field_evidence.MODEL_STOPS:
                    notice = field_evidence.stop_notice(db, designated, config["target"], facts["fieldReason"])
                if notice and notice.get("type") == "field_pass_miss":
                    notice["missSource"] = miss_source(db, notice)
        # Show the operating classifier's current role. A category-only run
        # never issues pass/fail decisions, even if a previous role left a
        # hold in the field evidence. Keep historical notices and run counts.
        if facts.get("normalLabel") is None and inspection.classification_mode(
            project, designated, policy_state
        ) == "sorting":
            held = reject_held = criterion = authority = pass_reason = None
            unknown = False
        if (unknown or held is not None) and model_binding.changed_at(state):
            # every photo waits until it is designated again
            held, unknown, authority, pass_reason, training_hold = True, False, None, None, None
    if notice and not notice.get("lineDecisionId"):
        run_id = notice.get("runId") or (notice.get("decisionId") or "").partition("-")[0]
        if state.get("archivedInspections", {}).get(run_id, {}).get("deletedAt"):
            notice["deletedRun"] = True
    if access.role(state, actor) in ("admin", "manager"):
        if designated and config and facts.get("fieldReason") == "overdue_audit" and notice is None:
            notice = {"type": "overdue_audit", "modelId": designated}
        elif notice is None and project["task"] == "anomaly" and "goodOnlyStartingMode" not in state:
            notice = {"type": "good_only_default_held"}
    now = time.time()
    inputs = operations_status.status(project, now=now, state=state)
    if inputs["watches"] or inputs["lineKeys"]:
        shared_cards.not_kept()   # what an input that is waited for says changes with the time
    stopped = operations_status.stopped_inputs(inputs)
    input_notice = operations_status.notice(project, *stopped[0], now) if stopped else None
    if input_notice and (not notice or notice.get("type") == "good_only_default_held"):
        notice = input_notice
    hold = loss = None
    if access.role(state, actor) in ("admin", "manager"):
        from . import ledger_mark
        loss = ledger_mark.read(store.v2_dir(project)).get("loss")
        hold = _copies_wait(project)
    if listed_files.waits():
        shared_cards.not_kept()
    fresh = model_binding.current_evaluation(project, model_id, state["jobs"][model_id], state) if model_id else None
    return dict(**({"currentEvaluation": fresh} if fresh else {}), ledgerLoss=loss, copyFolderHold=hold, waitsToStore=any(run["state"] == "running" and run.get("waitsForFile") for run in runs) or None,
                trialReviewCount=trials, automaticPassHeld=held, automaticPassUnknown=unknown, automaticRejectHeld=reject_held,
                trainingHold=training_hold, passCriterion=release_answers.public(criterion or None), passAuthority=authority, passReason=pass_reason, latestFieldNotice=notice, latestInputNotice=input_notice, watchBehind=watch_behind(inputs["watches"]), access=access.effective_access(state, actor), projectId=project["id"], name=project["name"], stage=stage, nextAction=action,
                latestRun=latest, reviewRunId=review_run["id"] if review_run else None, reviewRun=review_run,
                task=project["task"], coverUrl=routes._thumbnail_url(project, cover[0]) if cover else None,
                reviewCount=awaiting - blocked, needsReviewCount=blocked, awaitingReviewCount=awaiting)


def _copies_wait(project):
    """The service knows this by heart, so it is asked for every page, also where the rest of the answer was kept."""
    from . import live_copies

    why = {folder["reason"] for folder in (live_copies.open_questions(project) or {"folders": ()})["folders"]}
    return next((reason for reason in ("unconfirmed", "missing", "other") if reason in why), None)


def card(project, actor):
    """What the page says of this project, computed now."""
    return review_counts.at_one_moment(lambda: summarize(project, actor),
                                       lambda: review_counts.check_settings(store.metadata(project)[0]))


def _item(page, project, actor):
    """What the page says of this project (None: the person has no role in it), and what is said new for every page."""
    # The counts of its inspections are read one after the other; all of them under the same two-person settings.
    item, computed, at = page.figures(project, lambda project: card(project, actor))
    if computed or item is None:
        return item
    if project.storage is not None:   # an output folder that cannot be asked about stops this page as well
        operations_status._installation_storage(project, Path(project["project_dir"]).parent.parent, time.time())
    return dict(item, readAt=at, copyFolderHold=_copies_wait(project) if item["access"]["role"] in ("admin", "manager") else None)


@router.get("/home", openapi_extra=policy("read"))
@line_keys.input_page()
def home_summary(request: Request, limit: Limit = 100, offset: Offset = 0) -> HomeSummary:
    return shared_cards.one_answer(request, ("home", limit, offset), WAIT_SECONDS, lambda: _summary(request, limit, offset),
                                   render=lambda value: HomeSummary.model_validate(value).model_dump_json(by_alias=True))


def _summary(request, limit, offset):
    actor = getattr(request.state, "team_actor", None)
    items, uncounted, seen = [], [], []
    busy_projects = set()
    from . import carried
    from .carried import CHECK_RUNNING
    # Cut the page before omitting a stopped project. Its recovery or loss between requests must not move later rows.
    places = 0
    page = shared_cards.Page(request, "home", COMPUTE_SECONDS, WAIT_SECONDS)
    for project in islice(visible_projects(request), offset, offset + limit):
        places += 1
        if unstarted.held(project["project_dir"], include_busy=False) or project in getattr(request.state, "left_out", ()):
            continue
        try:
            # Counts, passes and the next review are not answered from a project whose inspections are still
            # being compared after an upgrade or a restore (as every route of the project): 503 with its progress.
            if not carried.ready(project) and access.role(store.metadata(project)[0], actor):
                carried.require_ready(project, named=True)
            try:
                item = _item(page, project, actor)
            except shared_cards.NotInTime:
                item = None
                if access.role(settings := unstarted.roles(project), actor):
                    shared_cards.named(project, actor, settings)
                    uncounted.append(dict(projectId=project["id"], name=project["name"]))
            except ApiV2Error as error:
                if error.code not in ("settings_changing", "records_preparing"):
                    raise
                # A settings change or a refill affects this project alone. Do not publish a zero.
                item = None
                if access.role(settings := store.metadata(project)[0], actor):
                    shared_cards.named(project, actor, settings)
                    uncounted.append(dict(projectId=project["id"], name=project["name"]))
        except Exception as exc:
            if isinstance(exc, shared_cards.Gone) or getattr(exc, "code", None) in (CHECK_RUNNING, "records_preparing"):
                raise
            if record_wait.busy(exc):
                busy_projects.add(project["id"])
            # The project keeps its place. The log has the cause and the follow-up loop checks it again.
            if not isinstance(exc, _UnknownInspection):
                unstarted.say(store.v2_dir(project), "The first page goes on without a project", exc)
            unstarted.leave_out(request, project)
            continue
        unstarted.works(store.v2_dir(project), "The first page goes on without a project")
        seen.append(project)
        if item is not None:
            items.append(item)
    from . import training_device
    from .lifecycle import DISK_MESSAGE, capacity

    _, free, minimum = capacity(request.app.state.project_dir)
    warning = None
    if free < minimum and (not actor or actor["administrator"] or any(
        item["access"]["role"] == "manager" for item in items
    )):
        from . import upgrade_space
        kept = upgrade_space.notice(Path(request.app.state.project_dir).parent)
        warning = dict(message=DISK_MESSAGE + (" " + kept if kept else ""), freeBytes=free, minimumFreeBytes=minimum)
    stopped = unstarted.listed(request, seen)
    # Keep the other projects available when the notice names the busy one.
    # If its role cannot be confirmed now, neither disclose it nor drop it silently.
    if busy_projects.difference(row.projectId for row in stopped):
        raise page_not_in_time()
    # The device is shown on the home screen only when training cannot start because of it.
    return {"places": places, "items": items, "uncounted": uncounted, "trainingDevice": training_device.problem(request), "storageWarning": warning,
            "stoppedProjects": stopped}

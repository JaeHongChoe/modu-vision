"""Reuse just the small display answer, never the rows of a report or an inspection decision."""
from collections import Counter, OrderedDict
from copy import deepcopy
from threading import Lock
from pathlib import Path
from time import monotonic

from . import model_manifests, stored_results

_kept = OrderedDict()
_guard = Lock()
_changes = Counter()   # models folder -> how often a kept answer of it was stored or dropped (``changes``)


def changes(project):
    """The first page only takes what is kept here. This says whether that is still the same, without a comparison."""
    return _changes[str(project.get("models_dir"))]


def _version(project, folder, entry, required):
    # The catalogue commit covers the good label, both cutoffs, inspection region, recorded
    # misses and the changed-files stop. Match the very commit project_models read under lock.
    marks = stored_results._marks(project, folder.name)
    if not marks or marks[0] != entry.mark or not entry.get("manifestDigest"):
        return None
    try:
        manifest = model_manifests.directory(project, entry["manifestDigest"]) / "manifest.json"
        inputs = [manifest]
        if project["task"] == "detection":
            inputs.append(folder / "getitune-input.json")
        return marks, tuple(stored_results._mark(path) for path in inputs), required
    except OSError:
        return None


def read(project, folder, entry, required, compute):
    """Never hold the cache lock during a read. A concurrent edit also prevents storing the answer."""
    key = str(folder), project["task"]
    version = _version(project, folder, entry, required)
    began = monotonic()
    with _guard:
        saved = _kept.get(key)
        if saved and version == saved[0] and (compute is None or began - saved[1] < stored_results.SECONDS):
            _kept.move_to_end(key)
            return deepcopy(saved[2])
        if compute is None:
            return None  # Home never ages or evicts an answer. The list refreshes on its own schedule.
        if _kept.pop(key, None):
            _changes[str(folder.parent)] += 1
    use = compute()
    if (version and use and all(use.get(field) is not None
                                for field in ("good", "goodPassed", "defects", "missed", "review"))
            and _version(project, folder, entry, required) == version):
        with _guard:
            _kept[key] = version, began, deepcopy(use)
            _changes[str(folder.parent)] += 1
            while len(_kept) > stored_results.KEEP:
                (dropped, _), _ = _kept.popitem(last=False)
                _changes[str(Path(dropped).parent)] += 1
    return use


def _dense(request, project, folder, entry):
    from . import evaluation_jobs, report_tables
    from .training_options import _saved_results

    with evaluation_jobs.only_looking():
        saved = None
        if project["task"] == "detection" and not (folder / "detection_evaluation.json").is_file():
            from . import localization_gate, store
            if not localization_gate._recorded_evaluation(project, folder.name, store.metadata(project)[0]):
                return None
        if project["task"] == "anomaly":
            # Reading the live policy without saved scores would schedule the held-out evaluation.
            if not (folder / "anomaly-results.json").is_file():
                return None
            saved = _saved_results(project, folder, entry)
            if not saved:
                return None
        result = report_tables.model_rows(request, project, folder.name, recorded_result=saved)[0]
        return result.get("modelUse")


def fill(request, project, state, mark, pending):
    """The first list can freeze several results. Read after the last such write, outside the project lock."""
    from . import model_binding, store
    from .errors import ApiV2Error

    if not pending:
        return
    refreshed = mark != store.catalogue_mark(project)
    if refreshed:
        state = store.metadata(project)[0]
    for item, folder, entry in pending:
        try:
            if refreshed:
                entry = stored_results.row(project, folder.name)
            if ((item.get("inspectionRefusal") or {}).get("reason") == "evaluation_unreadable"
                    or entry.damaged or entry.get("inputFormatBlocked") or entry.get("validationOnly") or entry.get("deletedAt")
                    or model_binding.stopped(project, folder.name, state) or (folder / "patch-results.json").is_file()):
                continue
            item["modelUse"] = read(project, folder, entry, item["pretrainedRequired"],
                                    lambda: _dense(request, project, folder, entry))
        except (ApiV2Error, OSError, KeyError, TypeError, ValueError):
            continue  # One missing result must not hide the other models.

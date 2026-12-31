"""Readable defaults for saved models and inspection runs, including old records."""
from datetime import datetime, timezone
import re
from pathlib import Path

from backend.engine.checkpoint_paths import trusted_job_dir
from . import store, stored_results

# A downloaded file or a detached copy must not look like a production disposition.
TRIAL_NOTICE = "비운영 검사 · 현장 판정 아님"
TRIAL_PREFIX = TRIAL_NOTICE + "_"

TASK_NAMES = {
    "classification": "사진 분류",
    "detection": "위치 검출",
    "segmentation": "영역 분할",
    "anomaly": "이상 영역 찾기",
    "text_reading": "문자 읽기",
    "image_enhancement": "화질 개선",
}
"""Short recipe-less model name prefixes (default model names). Documents use ``task_title``."""

# The inspection-type names the screens show (web/src/messages.ts ``tasks``). Reports and model packages use
# these so a document names the type the way the screen does.
TASK_TITLES = {
    "goodbad": "양품/불량 분류",
    "kinds": "종류 분류",
    "detection": "불량 위치 검출",
    "segmentation": "불량 영역 분할",
    "anomaly": "양품 사진으로 이상 영역 찾기",
    "text_reading": "문자 읽기",
    "image_enhancement": "사진 복원",
}


def task_title(project, state=None) -> str:
    """The screen's inspection-type name; classification splits into good/defect and kinds by the project variant."""
    task = project.get("task")
    if task == "classification":
        if state is None:
            try:
                state = store.metadata(project)[0]
            except (KeyError, OSError, TypeError, ValueError):
                state = {}
        task = "goodbad" if (state or {}).get("variant") == "goodbad" else "kinds"
    return TASK_TITLES.get(task, "검사")


def display_zone(request, *, fallback=None):
    # Older clients pass the browser zone in a header or a query parameter.
    return shown_zone()


def timed_name(name, when, zone=None):
    return f"{name} · {local_timestamp(when, zone)}" if when else name


def local_timestamp(value, zone=None, *, seconds=False):
    """Render saved UTC instants in the installation time zone."""
    from backend import site_time

    if not value:
        return None
    try:
        return site_time.text(value, seconds)
    except ValueError:
        if isinstance(value, str):
            return value
        raise


def shown_zone(zone=None):
    """One calendar for reports, downloads and inspection dates."""
    from .operation_time import server_zone

    return server_zone()


def zone_label(zone=None):
    """A time zone name for a column heading or report row (e.g. Asia/Seoul, UTC)."""
    from .operation_time import zone_name

    shown = shown_zone(zone)
    return "UTC" if shown == timezone.utc else zone_name(shown)


def run_name(spec, zone=None):
    """Use the site calendar for both the run name and the reporting period."""
    folder = spec.get("folder")
    source = f"실시간 검사 · {folder}" if spec.get("watch") else f"폴더 검사 · {folder}" if folder else "사진 업로드 검사"
    when = datetime.fromisoformat(spec["createdAt"]) if spec.get("createdAt") else None
    return timed_name(source, when, zone)


def model_name(task, entry, recipe=None, *, zone=None):
    from .training_options import DISPLAY_NAMES

    recipe = recipe or entry.get("recipe") or (entry.get("enhancement") or {}).get("method")
    base = DISPLAY_NAMES.get(recipe) or ("ResNet-18" if recipe == "resnet18" else None)
    base = "복원 모델" if entry.get("enhancementFit") else base or TASK_NAMES.get(task, "학습 모델")
    created = entry.get("created_at")
    return entry.get("displayName") or timed_name(base, datetime.fromtimestamp(created, timezone.utc) if created else None, zone)


def saved_model_name(name, created, zone):
    """Localize an automatically generated name without looking up a renamed or deleted model."""
    if not created or not zone or not name:
        return name
    from .training_options import DISPLAY_NAMES

    base, _, suffix = name.rpartition(" · ")
    if base in (*DISPLAY_NAMES.values(), *TASK_NAMES.values(), "학습 모델", "복원 모델", "ResNet-18") and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", suffix):
        return timed_name(base, created, zone)
    return name


def inspection_model_name(spec, zone, entry=None):
    """Keep the recorded name across renames. Translate only the clock in an automatic name."""
    name = spec.get("modelDisplayName")
    if not name or not zone:
        return name
    created = (spec.get("policy") or {}).get("modelCreatedAt")
    # A newly submitted run can be read before the worker has frozen the model's parameters.
    if not created and entry and entry.get("created_at"):
        created = datetime.fromtimestamp(entry["created_at"], timezone.utc)
    return saved_model_name(name, created, zone)


def model_number(model_id, among=()):
    """The short model number shown next to the name: the first six characters after the job prefix
    (``job_``, ``job_ocr_``, ``job_enhance_``). The web screens use the same rule.

    ``among``: the other models it could be taken for. The number is then as long as it takes to tell them apart."""
    def full(value):
        return re.sub(r"^job_(?:[a-z]+_)*", "", value or "")

    number = full(model_id)
    others = {full(other) for other in among if other and other != model_id} - {number}
    size = 6
    while size < len(number) and any(other[:size] == number[:size] for other in others):
        size += 1
    return number[:size] or None


def trained_models(state):
    """The models of a project that a short number has to tell apart, deleted ones included."""
    return [jid for jid, job in state.get("jobs", {}).items() if job.get("kind") == "training"]


def model_reference(project, model_id, *, entry=None, zone=None):
    if entry is None:
        entry = store.job_entry(project, model_id)
    if entry.get("deletedAt"):
        # A deleted model need not have a metadata file. Recreate its automatic
        # name from the saved recipe so the hour still follows the site zone.
        options = stored_results.summary(entry).get("trainingOptions") or {}
        saved_model = options.get("model") if isinstance(options, dict) else None
        recipe = entry.get("recipe") or (saved_model if isinstance(saved_model, str) else None)
        return model_name(project["task"], entry, recipe, zone=zone)
    recipe = None
    root = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
    if root:
        for filename in ("model_meta.json", "patchcore-input.json"):
            try:
                saved = stored_results.described(project, model_id, filename)
            except stored_results.Unread:
                continue
            recipe = saved.get("recipe") or saved.get("backbone") or saved.get("model")
            if recipe:
                break
    return model_name(project["task"], entry, recipe, zone=zone)


_UNSAFE = str.maketrans({c: "_" for c in '/\\:*?"<>|'})


def file_part(text, limit=80):
    """One readable part of a file or folder name: path separators, characters Windows refuses and control
    characters become ``_``; a leading dot is dropped so the name is never hidden."""
    cleaned = "".join("_" if ord(c) < 32 or ord(c) == 127 else c for c in str(text)).translate(_UNSAFE)
    cleaned = " ".join(cleaned.split()).lstrip(". ")
    return cleaned[:limit].rstrip(" .") or "_"


def _short_part(value, budget):
    if len(value.encode("utf-8")) <= budget:
        return value
    return value.encode("utf-8")[:max(0, budget - 3)].decode("utf-8", errors="ignore") + "…"


def export_scope(unprocessed, missing=0, changed=0, unreadable=0, unproven=0):
    """Keep skipped inputs, unavailable originals and photos whose file is not known to be the judged one visible even after the export leaves the product."""
    return ((f"미처리 {unprocessed:,}장_" if unprocessed else "") +
            (f"원본 없음 {missing:,}장_" if missing else "") +
            (f"판정 후 바뀜 {changed:,}장_" if changed else "") +
            (f"판정한 사진인지 모름 {unproven:,}장_" if unproven else "") +
            (f"기록 읽을 수 없음 {unreadable:,}장_" if unreadable else ""))


def run_export_name(project_name, spec, zone=None, *, byte_limit=235, scope=""):
    """``<project>_<YYYY-MM-DD_HHMM>_<run source>`` for files and folders people open outside the product
    (result CSV, copy-by-verdict folders) instead of the 32-character run id."""
    folder = spec.get("folder")
    source = ("실시간 검사 " + folder) if spec.get("watch") else ("폴더 검사 " + folder) if folder else "사진 업로드 검사"
    stamp = local_timestamp(spec.get("createdAt"), zone) if spec.get("createdAt") else None
    # Leave room for the suffix. Two 80-character Korean names can easily exceed a 255-byte filename.
    middle = "_" + stamp.replace(" ", "_").replace(":", "") + "_" if stamp else "_"
    project, source = file_part(project_name), file_part(source)
    prefix = (TRIAL_PREFIX if spec.get("trial") else "") + scope
    budget = byte_limit - len((prefix + middle).encode("utf-8"))
    project = _short_part(project, max(budget // 2, budget - len(source.encode("utf-8"))))
    source = _short_part(source, budget - len(project.encode("utf-8")))
    return prefix + project + middle + source

"""Provision the bundled classification sample as a normal, private project."""

import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
import time

from fastapi import APIRouter, Request
from PIL import Image
from pydantic import BaseModel

from backend import release_gate
from backend.api.routes_project import _load_project_unfenced, _write_json
from backend.assistant.catalogue import policy
from . import duplicate_labels, import_files, model_manifests, response_models, routes, store
from .errors import ApiV2Error
from .lifecycle import check_space

router = APIRouter()
PHOTOS = Path(__file__).with_name("sample_photos")
LABEL_FOLDERS = {"양품": "OK", "불량": "NG"}
LABELS = tuple(LABEL_FOLDERS)
VARIANT = "goodbad"
NAME = "샘플 · 부품 외관 분류"
_provisioning = Lock()


class SampleDetails(BaseModel):
    photos: int
    labels: dict[str, int]


class Offered(BaseModel):
    """Whether this release opens a part of the product (``backend/release_gate.py``)."""
    offered: bool
    message: str | None = None
    """The sentence of the release for a part that it does not open. Absent where the part is open."""


class SampleCapabilities(BaseModel):
    line: Offered
    """The requests of a line. A page that has no answer to this, or a failed one, takes it as not offered."""
    automaticPass: Offered
    """A pass that rests on the model alone. The same: no answer means not offered."""
    unavailableTasks: dict[str, str] = {}
    sampleProject: bool
    sampleProjectDetails: SampleDetails | None = None


def sample_files():
    return {label: sorted((PHOTOS / folder).glob("part-*.png")) for label, folder in LABEL_FOLDERS.items()}


def available(files):
    python = Path(os.environ.get("MODU_GETITUNE_PYTHON", ""))
    return (
        python.is_absolute() and python.is_file() and os.access(python, os.X_OK)
        and all(len(photos) == 12 for photos in files.values())
    )


@router.get("/capabilities", response_model_exclude_none=True, openapi_extra=policy("read"))
def v2_capabilities() -> SampleCapabilities:
    from .task_availability import unavailable_reason
    unavailable = {task: reason for task in ("text_reading", "image_enhancement", "anomaly")
                   if (reason := unavailable_reason(task))}
    line, passes = release_gate.line(), release_gate.automatic_pass()
    parts = dict(unavailableTasks=unavailable,
                 line=Offered(offered=line, message=None if line else release_gate.LINE_MESSAGE),
                 automaticPass=Offered(offered=passes, message=None if passes else release_gate.AUTOMATIC_PASS_MESSAGE))
    files = sample_files()
    if not available(files):
        return SampleCapabilities(sampleProject=False, **parts)
    labels = {label: len(photos) for label, photos in files.items()}
    return SampleCapabilities(sampleProject=True, **parts, sampleProjectDetails=SampleDetails(
        photos=sum(labels.values()), labels=labels,
    ))


def sample_owner(project):
    # Renaming changes the display name while the original directory stays stable.
    if Path(project["project_dir"]).name.startswith("샘플_부품_외관_분류-"):
        return store.read_legacy(project).get("sampleOwner")
    return None


def existing_sample(root, owner):
    for folder in root.iterdir():
        if not folder.is_symlink() and sample_owner({"project_dir": str(folder)}) == owner:
            return _load_project_unfenced(folder)
    return None


def provision(request, root, files, owner, username):
    with TemporaryDirectory(prefix=".sample-", dir=root) as staging:
        project = routes._create_project(
            request, NAME, "classification", staging_root=Path(staging),
        )
        path = Path(project["project_dir"])
        with store.transaction(project) as state:
            state.update(labels=list(LABELS), created_by=username, accessMode="assigned", variant=VARIANT,
                         projectRoles={owner: "manager"} if owner != "process-token" else {})
            store.set_normal_label(state, "양품")
            batch = import_files.BatchFiles(project, "sample")
            for label, photos in files.items():
                dest = store.photos_dir(project) / label
                dest.mkdir()
                for photo in photos:
                    target = dest / photo.name
                    data = photo.read_bytes()
                    digest = model_manifests.digest_bytes(data)
                    batch.add(target, data)
                    batch.original(digest, data)
                    with Image.open(io.BytesIO(data)) as image:
                        width, height = image.size
                        pixels = duplicate_labels.pixel_digest(image)
                    state["photos"][store.new_photo_id()] = dict(
                        name=photo.name, file=target.name, label=label, split=None,
                        width=width, height=height, sha256=digest, pixelSha256=pixels,
                        added_at=time.time(),
                    )
            batch.publish()
            batch.close()
            routes._assign(project, state)
            kept = list(state["photos"])
            store.add_job(state, "sample", "import", finalized=True, kept=kept,
                          added=len(kept), skipped=[])
        # The marker is sufficient to find a sample without opening other catalogs.
        _write_json(store.state_file(project), {"version": store.STATE_VERSION, "sampleOwner": owner})
        published = root / path.name
        for key in ("dataset_dir", "models_dir", "reports_dir", "annotations_dir"):
            project[key] = str(published / Path(project[key]).relative_to(path))
        project["project_dir"] = str(published)
        _write_json(path / "project.json", project)
        request.app.state.context_registry.register_project(project)
        path.rename(published)
        return project


@router.post("/sample-project", responses=response_models.json_response(
    response_models.ProjectResponse), openapi_extra=policy("direct"))
def create_sample_project(request: Request):
    actor = getattr(request.state, "team_actor", None)
    owner = actor["id"] if actor else "process-token"
    username = actor["username"] if actor else "process-token"
    root = Path(request.app.state.project_dir).resolve()
    with _provisioning:
        project = existing_sample(root, owner)
        if project is not None and store.read_state(project).get("variant") is None:
            # Samples made before the mode was recorded were read as a kinds classification.
            with store.transaction(project) as state:
                state["variant"] = VARIANT
        if project is None:
            files = sample_files()
            if not available(files):
                raise ApiV2Error(503, "sample_unavailable", "샘플 사진과 서버 학습 환경을 확인하십시오.")
            check_space(root)
            project = provision(request, root, files, owner, username)
        return routes._project_view(project, store.read_state(project), actor)

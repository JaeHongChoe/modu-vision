"""In-product defect definition book: a definition, a judgement criterion and reference photos per class.

Reference photos are copied out of the project when they are added, so the book keeps its examples
when the source photo is later relabelled or deleted. Every change raises the book version and is
written to the project's access history.
"""
import io
import re
import secrets
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Request, Response
from .one_press import Receipt
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from . import access, label_names, legacy_inputs, model_manifests, original_input, routes, store
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}/defect-book")
access.ROUTES.update({
    "remove_defect_class_legacy": "manage",
    "add_defect_reference_legacy": "manage",
    "edit_defect_class_legacy": "manage",
    "defect_book": "read", "defect_reference_image": "read", "edit_defect_class": "manage",
    "add_defect_reference": "manage", "remove_defect_reference": "manage", "remove_defect_class": "manage",
})

Kind = Literal["good", "defect", "borderline"]
PER_KIND = 6
EDGE = 1600
REF_ID = re.compile(r"^[0-9a-f]{32}$")


class DefectClassText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: str = Field(default="", max_length=2000)
    criteria: str = Field(default="", max_length=2000)
    expectedVersion: int | None = Field(default=None, ge=0)


class NewDefectReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    photoId: str = Field(max_length=100)
    kind: Kind
    caption: str = Field(default="", max_length=300)


class DefectReferenceView(BaseModel):
    id: str
    kind: Kind
    caption: str
    imageUrl: str
    width: int
    height: int
    sourceName: str | None = None
    # Earlier copies contain a flattened JPEG and a name, not proof of the original format.
    inputVerified: bool = False
    addedBy: str
    addedAt: str


class DefectClassEntry(BaseModel):
    cls: str
    definition: str
    criteria: str
    updatedBy: str | None = None
    updatedAt: str | None = None
    references: list[DefectReferenceView]


class DefectBookView(Receipt):
    version: int
    updatedBy: str | None = None
    updatedAt: str | None = None
    task: str
    classes: list[DefectClassEntry]
    orphans: list[DefectClassEntry]


def version(state):
    return int(state.get("defectBook", {}).get("version", 0))


def folder(project):
    return store.v2_dir(project) / "defect-book"


def book(state):
    return state.setdefault("defectBook", {"version": 0, "classes": {}})


def class_names(project, state):
    from .label_quality import class_names as names
    return names(project, state)


def definitions(project, state):
    """The entries by the present name of their label. A rename leaves the entry under the old name until the next change of
    the book. One whose label no history knows, or whose label has an entry of its own by now, stays where it is."""
    names, entries = class_names(project, state), dict(state.get("defectBook", {}).get("classes", {}))
    for cls in sorted(entries.keys() - {*names}):
        today = label_names.present(state, cls, names)
        if today in names and today not in entries:
            entries[today] = entries.pop(cls)
    return entries


def entry_view(project, cls, entry):
    base = f"/api/v2/projects/{project['id']}/defect-book/references/"
    return dict(cls=cls, definition=entry.get("definition", ""), criteria=entry.get("criteria", ""),
                updatedBy=entry.get("updatedBy"), updatedAt=entry.get("updatedAt"),
                references=[dict({k: v for k, v in r.items() if k not in ("requestDigest", "inputDigest")},
                                 imageUrl=base + r["id"]) for r in entry.get("references", [])])


def book_view(project, state):
    data = state.get("defectBook", {"version": 0, "classes": {}})
    names = class_names(project, state)
    entries = definitions(project, state)
    return dict(version=data.get("version", 0), updatedBy=data.get("updatedBy"), updatedAt=data.get("updatedAt"),
                task=project["task"],
                classes=[entry_view(project, c, entries.get(c, {})) for c in names],
                orphans=[entry_view(project, c, e) for c, e in sorted(entries.items()) if c not in names])


def touch(state, request, event, **details):
    data = book(state)
    who = getattr(request.state, "team_actor", {}).get("username", "process-token")
    at = datetime.now(timezone.utc).isoformat()
    data.update(version=data.get("version", 0) + 1, updatedBy=who, updatedAt=at)
    access.audit(state, request, event, bookVersion=data["version"], **details)
    return who, at


def moved(project, state):
    """The entries for a change of the book: each is kept under the present name of its label from now on."""
    entries = book(state)["classes"] = definitions(project, state)
    return entries


def known_class(project, state, cls):
    if cls not in class_names(project, state):
        raise not_found("결함 종류")


@router.get("", response_model=DefectBookView, response_model_exclude_none=True, summary="불량 정의서 조회",
            openapi_extra=policy("read"))
def defect_book(project_id: str, request: Request) -> dict:
    project = routes._project(request)
    return book_view(project, store.read_state(project))


@router.put("/classes/{cls}", name="edit_defect_class_legacy", response_model=DefectBookView, response_model_exclude_none=True,
            summary="불량 정의 변경", openapi_extra=policy("write", DefectClassText))
@router.put("/classes", response_model=DefectBookView, response_model_exclude_none=True,
            summary="불량 정의 변경", openapi_extra=policy("write", DefectClassText))
def edit_defect_class(project_id: str, cls: str, request: Request, body: DefectClassText) -> dict:
    project = routes._project(request)
    with store.transaction(project) as state:
        known_class(project, state, cls)
        if body.expectedVersion is not None and body.expectedVersion != version(state):
            raise ApiV2Error(409, "defect_book_changed",
                             "다른 담당자가 불량 정의서를 고쳤습니다. 화면을 새로 고친 뒤 다시 입력하십시오.")
        entry = moved(project, state).setdefault(cls, {"references": []})
        who, at = touch(state, request, "defect_book_text", cls=cls)
        entry.update(definition=body.definition.strip(), criteria=body.criteria.strip(), updatedBy=who, updatedAt=at)
        return book_view(project, state)


def _opposite_example(project, refs, kind: Kind, image: bytes) -> bool:
    # Whole-image labels have one answer. Region tasks may illustrate different areas of one photo.
    if project["task"] not in ("classification", "anomaly") or kind == "borderline":
        return False
    opposite = "good" if kind == "defect" else "defect"
    for item in refs:
        if item["kind"] != opposite or not REF_ID.fullmatch(item["id"]):
            continue
        previous = folder(project) / (item["id"] + ".jpg")
        # Compare what a reviewer will actually see, including references whose source was deleted.
        if not previous.is_symlink() and previous.is_file() and previous.stat().st_size == len(image):
            if previous.read_bytes() == image:
                return True
    return False


@router.post("/classes/{cls}/references", name="add_defect_reference_legacy", response_model=DefectBookView, response_model_exclude_none=True,
             summary="불량 정의서 기준 사진 추가", openapi_extra=policy("write", NewDefectReference))
@router.post("/classes/references", response_model=DefectBookView, response_model_exclude_none=True,
             summary="불량 정의서 기준 사진 추가", openapi_extra=policy("write", NewDefectReference))
def add_defect_reference(project_id: str, cls: str, request: Request, body: NewDefectReference) -> dict:
    from PIL import Image, ImageOps
    project = routes._project(request)
    with store.transaction(project) as state:
        from . import one_press
        fields = one_press.stamp(request, "reference", [cls, body.model_dump(mode="json")])
        if fields:   # Of the whole book, and first of all: the class or the photo may be gone since.
            for item in (item for entry in moved(project, state).values() for item in entry.get("references", [])):
                if item.get("requestDigest") == fields["requestDigest"]:
                    one_press.check(item["inputDigest"], fields["inputDigest"])
                    return dict(book_view(project, state), idempotentReplay=True)
            one_press.refuse_used(state, fields["requestDigest"])
        known_class(project, state, cls)
        photo = routes._photo(project, state, body.photoId)
        legacy_inputs.require_readable(photo)
        entry = moved(project, state).setdefault(cls, {"references": []})
        refs = entry.setdefault("references", [])
        if sum(r["kind"] == body.kind for r in refs) >= PER_KIND:
            raise ApiV2Error(409, "too_many_references", f"한 구분에 기준 사진은 {PER_KIND}장까지 둘 수 있습니다.")
        try:
            with Image.open(model_manifests.preserve(project, photo)) as image:
                original_input.require_original(image)
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.thumbnail((EDGE, EDGE))
                out = io.BytesIO()
                image.save(out, format="JPEG", quality=90, subsampling=0)
                # References from earlier releases were stored with chroma subsampling.
                previous = io.BytesIO()
                image.save(previous, format="JPEG", quality=90, subsampling=2)
                size = image.size
        except (OSError, ValueError, Image.DecompressionBombError):
            raise ApiV2Error(422, "unreadable", "사진을 열 수 없습니다.") from None
        if any(_opposite_example(project, refs, body.kind, copy.getvalue()) for copy in (out, previous)):
            raise ApiV2Error(409, "contradictory_reference",
                             "같은 사진이 이 종류의 반대 예로 등록되어 있습니다. 기준 사진을 확인하거나 다른 사진을 선택하십시오.")
        ref = secrets.token_hex(16)
        folder(project).mkdir(parents=True, exist_ok=True)
        (folder(project) / f"{ref}.jpg").write_bytes(out.getvalue())
        who, at = touch(state, request, "defect_book_reference_added", cls=cls, reference=ref, kind=body.kind)
        refs.append(dict(id=ref, kind=body.kind, caption=body.caption.strip(), width=size[0], height=size[1],
                         sourceName=photo.get("file"), inputVerified=True, addedBy=who, addedAt=at, **fields))
        return book_view(project, state)


@router.delete("/references/{ref}", response_model=DefectBookView, response_model_exclude_none=True,
               summary="불량 정의서 기준 사진 삭제", openapi_extra=policy("write"))
def remove_defect_reference(project_id: str, ref: str, request: Request) -> dict:
    project = routes._project(request)
    from . import one_press
    with store.transaction(project) as state:
        for cls, entry in moved(project, state).items():
            refs = entry.get("references", [])
            if gone := next((r for r in refs if r["id"] == ref), None):
                one_press.use_up(state, gone.get("requestDigest"), "기준 사진")
                entry["references"] = [r for r in refs if r["id"] != ref]
                touch(state, request, "defect_book_reference_removed", cls=cls, reference=ref)
                break
        else:
            raise not_found("기준 사진")
    # The file goes only after the book no longer points at it.
    (folder(project) / f"{ref}.jpg").unlink(missing_ok=True)
    return book_view(project, store.read_state(project))


@router.delete("/classes/{cls}", name="remove_defect_class_legacy", response_model=DefectBookView, response_model_exclude_none=True,
               summary="없어진 결함 종류의 정의 삭제", openapi_extra=policy("write"))
@router.delete("/classes", response_model=DefectBookView, response_model_exclude_none=True,
               summary="없어진 결함 종류의 정의 삭제", openapi_extra=policy("write"))
def remove_defect_class(project_id: str, cls: str, request: Request, expectedVersion: int | None = None) -> dict:
    project = routes._project(request)
    with store.transaction(project) as state:
        if expectedVersion is not None and expectedVersion != version(state):
            raise ApiV2Error(409, "defect_book_changed", "불량 정의서가 바뀌었으니 현재 정의를 다시 확인하십시오.",
                             details={"version": version(state)})
        if cls in class_names(project, state):
            raise ApiV2Error(409, "class_in_use", "지금 쓰는 결함 종류의 정의는 삭제할 수 없습니다. 내용을 고치십시오.")
        entry = moved(project, state).pop(cls, None)
        if entry is None:
            raise not_found("결함 종류")
        touch(state, request, "defect_book_class_removed", cls=cls)
        from . import one_press
        for row in entry.get("references", []):
            one_press.use_up(state, row.get("requestDigest"), "기준 사진")
        refs = [r["id"] for r in entry.get("references", [])]
    for ref in refs:
        (folder(project) / f"{ref}.jpg").unlink(missing_ok=True)
    return book_view(project, store.read_state(project))


@router.get("/references/{ref}", response_class=Response, responses={200: {"content": {"image/jpeg": {}}}},
            summary="불량 정의서 기준 사진", openapi_extra=policy("read"))
def defect_reference_image(project_id: str, ref: str, request: Request):
    project = routes._project(request)
    if not REF_ID.match(ref):
        raise not_found("기준 사진")
    path = folder(project) / f"{ref}.jpg"
    if path.is_symlink() or not path.is_file():
        raise not_found("기준 사진")
    return Response(path.read_bytes(), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400", "ETag": f'"{ref}"'})

"""Approved pretrained files for detection and segmentation: status, approval and administrator uploads.

The product never bundles or downloads these files. An administrator brings the reviewed file, either by
uploading it from the browser or by copying it into the install directory on the server, and records the
licence review. Approval always recomputes the full SHA-256 and accepts only the pinned digest of a
supported recipe (owner decision of 2026-12-11).
"""

from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import threading

from backend.engine.training_recipes import (DENSE_WEIGHTS, PINNED_WEIGHTS, SOURCES, _file_hash, dense_cache,
                                             registration_files, rotated_weight_state, weight_state)
from backend.team_upgrade_precheck import readable_review

# Publisher, official download location and licence terms as recorded in docs/rebuild/licence-decisions.md
# ("Pretrained weights"). The product shows them next to the pinned SHA-256; it never downloads the files.
# The administrator still records the licence review.
# The files themselves are PINNED_WEIGHTS, the list that deploy/register-pretrained approves from. DENSE_WEIGHTS are the
# ones an installation needs: without them a detection or segmentation model cannot be used in operation.
ROTATED = "rfdetr_nano_obb"
RECIPES = {
    ROTATED: dict(
        task="detection", model="RF-DETR Nano (회전 박스)", publisher="LibreYOLO",
        notice="회전 박스용 선택 파일입니다. 서버에서 지정한 위치에 설치하십시오.",
        licence="CC BY 4.0. 출처와 변경 내역을 표시하십시오. 기반 가중치의 이용 조건도 검토하십시오.",
        licenceUrl="https://huggingface.co/LibreYOLO/LibreRFDETRn-obb/blob/98f79153b6fe4b17d997af88729c6f4113d0afd7/LICENSE",
        sourcePage="https://huggingface.co/LibreYOLO/LibreRFDETRn-obb"),
    "yolox_tiny": dict(
        task="detection", model="YOLOX-Tiny", publisher="OpenVINO",
        notice="원본 YOLOX Apache-2.0. 이 PyTorch 파일의 직접 재배포 고지는 확인되지 않았습니다.",
        licence="원본 YOLOX 코드 Apache-2.0. 이 파일 자체의 이용 허락은 게시되지 않았고 COCO로 학습한 파일입니다. "
                "상업 현장에 쓰기 전에 법률 검토가 필요합니다.",
        licenceUrl="https://github.com/Megvii-BaseDetection/YOLOX/blob/main/LICENSE",
        sourcePage="https://github.com/open-edge-platform/training_extensions"),
    "yolox_s": dict(
        task="detection", model="YOLOX-S", publisher="OpenMMLab",
        notice="OpenMMLab 코드 Apache-2.0. 이 PyTorch 파일의 직접 재배포 고지는 확인되지 않았습니다.",
        licence="OpenMMLab 코드 Apache-2.0. 이 파일 자체의 이용 허락은 따로 게시되지 않았고 COCO로 학습한 파일입니다. "
                "상업 현장에 쓰기 전에 법률 검토가 필요합니다.",
        licenceUrl="https://github.com/open-mmlab/mmdetection/blob/main/LICENSE",
        sourcePage="https://github.com/open-mmlab/mmdetection/tree/main/configs/yolox"),
    "segnext_t": dict(
        task="segmentation", model="SegNeXt-T (MSCAN-T)", publisher="OpenMMLab",
        notice="SegNeXt 컬렉션 Apache-2.0. 백본 파일의 직접 재배포 고지는 확인되지 않았습니다.",
        licence="SegNeXt 코드와 모델 모음 Apache-2.0. 백본 파일 자체의 이용 허락은 따로 게시되지 않았고 "
                "ImageNet-1K로 학습한 파일입니다. 상업 현장에 쓰기 전에 법률 검토가 필요합니다.",
        licenceUrl="https://github.com/open-mmlab/mmsegmentation/blob/main/LICENSE",
        sourcePage="https://github.com/open-mmlab/mmsegmentation/tree/main/projects/segnext"),
}
NOTE_LIMIT = 1000
CHUNK_BYTES = 8 * 1024**2
MAX_FILE_BYTES = 4 * 1024**3
UPLOADS = ".uploads"
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()


class RegistryError(ValueError):
    def __init__(self, status, code, message, **details):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def _receipt(cache, digest):
    path = cache / f"{digest}.approval.json"
    try:
        if path.is_symlink() or not path.is_file():
            return None
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(receipt, dict) or receipt.get("sha256") != digest:
        return None
    note = receipt.get("licenceNote")
    return receipt if readable_review(note) else None


def file_state(recipe, cache=None):
    """missing, invalid (hash differs), unapproved (hash matches, no review recorded) or approved."""
    cache = cache or dense_cache()
    state = (rotated_weight_state(require_approval=False) if recipe == ROTATED else
             weight_state(recipe, cache, require_approval=False))
    if state != "verified":
        return state
    return "approved" if _receipt(cache, registration_files()[recipe][1]) else "unapproved"


def status(*, cache=None):
    cache = cache or dense_cache()
    enabled = os.environ.get("MODU_GETITUNE_PRETRAINED") != "0"
    items = []
    for recipe, (filename, digest) in registration_files().items():
        receipt = _receipt(cache, digest) or {}
        state = file_state(recipe, cache)
        if state == "approved":
            _discard_uploads(cache, recipe)
        path = Path(os.environ.get("MODU_RFDETR_OBB_WEIGHTS", "")).resolve() if recipe == ROTATED else cache / filename
        try:
            size = path.stat().st_size if path.is_file() and not path.is_symlink() else None
        except OSError:
            size = None
        items.append(dict(
            recipe=recipe, task=RECIPES[recipe]["task"], model=RECIPES[recipe]["model"], fileName=filename,
            sha256=digest, state=state, sizeBytes=size, source=SOURCES.get(recipe),
            publisher=RECIPES[recipe]["publisher"], notice=RECIPES[recipe]["notice"],
            licence=RECIPES[recipe]["licence"], licenceUrl=RECIPES[recipe]["licenceUrl"],
            sourcePage=RECIPES[recipe]["sourcePage"],
            licenceNote=receipt.get("licenceNote"), approvedAt=receipt.get("approvedAt"),
            approvedBy=receipt.get("approvedBy"), approvedVia=receipt.get("approvedVia"),
            pendingUpload=None if state == "approved" else pending_upload(recipe, cache),
            required=recipe in DENSE_WEIGHTS,  # for the server's own counts; the response model leaves it out
        ))
    return dict(enabled=enabled, installDir=str(cache), items=items)


def _note(note):
    note = note.strip() if readable_review(note) else ""
    if not note or len(note) > NOTE_LIMIT:
        raise RegistryError(422, "licence_note_required", "라이선스와 승인 근거를 읽을 수 있는 문자로 1~1,000자 입력하십시오.")
    return note


def _recipe(recipe):
    if recipe not in PINNED_WEIGHTS:
        raise RegistryError(404, "not_found", "지원하는 레시피의 사전 학습 파일이 아닙니다.")
    return PINNED_WEIGHTS[recipe]


def write_receipt(cache, recipe, note, actor, via):
    from backend.engine.runtime_process_control import atomic_private_json

    filename, digest = registration_files()[recipe]
    atomic_private_json(cache / f"{digest}.approval.json", dict(
        sha256=digest, file=filename, licenceNote=note, approvedBy=actor, approvedVia=via,
        approvedAt=datetime.now(timezone.utc).isoformat(),
    ))


@contextmanager
def approval_lock(cache, digest):
    """Serialize the two web approval paths and the installation command for this pinned digest."""
    from backend.engine.runtime_process_control import runtime_state_lock

    with ExitStack() as stack:
        try:
            stack.enter_context(runtime_state_lock(cache, filename=f".{digest}.approval.lock"))
        except FileNotFoundError:
            raise RegistryError(409, "file_missing", "설치 폴더에 파일을 복사한 뒤 다시 확인하십시오.",
                                installDir=str(cache)) from None
        except ValueError:
            raise RegistryError(409, "approval_busy",
                                "같은 파일의 다른 승인 요청이 끝났는지 확인한 뒤 파일 상태를 다시 읽으십시오.") from None
        yield


def _require_unapproved(recipe, cache):
    # An old receipt without the verified file must not prevent restoring a missing or damaged file.
    if file_state(recipe, cache) == "approved":
        raise RegistryError(412, "approval_changed", "먼저 저장된 승인 기록이 있어 이번 요청을 반영하지 않았습니다.")


def approve_installed(recipe, note, actor, *, cache=None, via="server_path", if_unapproved=False):
    """Approve a file the administrator already copied into the install directory, after a full hash."""
    cache = cache or dense_cache()
    filename, digest = registration_files()[recipe] if recipe == ROTATED else _recipe(recipe)
    note = _note(note)
    with approval_lock(cache, digest):
        state = (rotated_weight_state(refresh=True, require_approval=False) if recipe == ROTATED else
                 weight_state(recipe, cache, refresh=True, require_approval=False))
        if state == "missing":
            raise RegistryError(409, "file_missing", f"설치 폴더에 {filename} 파일이 없습니다. 파일을 복사한 뒤 다시 확인하십시오.",
                                installDir=str(cache))
        if state != "verified":
            raise RegistryError(409, "hash_mismatch",
                                f"{filename}의 전체 SHA-256이 승인 대상 파일과 다릅니다. 게시자의 원본 파일로 바꾸십시오.")
        if if_unapproved:
            _require_unapproved(recipe, cache)
        write_receipt(cache, recipe, note, actor, via)
    _discard_uploads(cache, recipe)
    return file_state(recipe, cache)


# ---------- resumable uploads ----------

def _uploads(cache):
    folder = cache / UPLOADS
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


def _lock(upload_id):
    with _guard:
        return _locks.setdefault(upload_id, threading.Lock())


def _session(cache, upload_id):
    if not re.fullmatch(r"[0-9a-f]{32}", upload_id or ""):
        raise RegistryError(404, "not_found", "업로드를 찾을 수 없습니다.")
    folder = cache / UPLOADS / upload_id
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RegistryError(404, "not_found", "업로드를 찾을 수 없습니다. 파일을 다시 선택하십시오.") from None
    part = folder / "data.part"
    meta["receivedBytes"] = part.stat().st_size if part.is_file() else 0
    return folder, meta


def _view(upload_id, meta):
    return dict(uploadId=upload_id, recipe=meta["recipe"], fileName=meta["fileName"], sizeBytes=meta["sizeBytes"],
                receivedBytes=meta["receivedBytes"], chunkBytes=CHUNK_BYTES, startedAt=meta["startedAt"])


def pending_upload(recipe, cache=None):
    """The newest unfinished upload for this recipe, so another browser can resume it with the same file."""
    cache = cache or dense_cache()
    folder = cache / UPLOADS
    newest = None
    if folder.is_dir():
        for child in folder.iterdir():
            try:
                _, meta = _session(cache, child.name)
            except RegistryError:
                continue
            if meta["recipe"] == recipe and (newest is None or meta["startedAt"] > newest[1]["startedAt"]):
                newest = (child.name, meta)
    return _view(*newest) if newest else None


def _discard_uploads(cache, recipe):
    """Drop unfinished uploads of a recipe whose file is approved: they can only confuse the next visit."""
    folder = cache / UPLOADS
    if not folder.is_dir():
        return
    for child in folder.iterdir():
        try:
            _, meta = _session(cache, child.name)
        except RegistryError:
            continue
        if meta["recipe"] == recipe:
            with _lock(child.name):
                shutil.rmtree(child, ignore_errors=True)


def start_upload(recipe, file_name, size, actor, *, cache=None):
    from backend.api.v2.lifecycle import capacity

    cache = cache or dense_cache()
    _recipe(recipe)
    if not isinstance(size, int) or size < 1 or size > MAX_FILE_BYTES:
        raise RegistryError(422, "invalid_size", "파일 크기는 1바이트 이상 4 GiB 이하여야 합니다.")
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    _, free, minimum = capacity(cache)
    if free - size < minimum:
        raise RegistryError(507, "disk_nearly_full", "저장 공간이 부족해 파일을 받을 수 없습니다. 관리 → 저장 공간을 확인하십시오.")
    upload_id = secrets.token_hex(16)
    folder = _uploads(cache) / upload_id
    folder.mkdir(mode=0o700)
    meta = dict(recipe=recipe, fileName=Path(file_name or "").name or "upload", sizeBytes=size,
                startedAt=datetime.now(timezone.utc).isoformat(), actor=actor)
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (folder / "data.part").touch(mode=0o600)
    return _view(upload_id, dict(meta, receivedBytes=0))


def upload_status(upload_id, *, cache=None):
    cache = cache or dense_cache()
    _, meta = _session(cache, upload_id)
    return _view(upload_id, meta)


def append(upload_id, offset, data, *, cache=None):
    cache = cache or dense_cache()
    if len(data) > CHUNK_BYTES:
        raise RegistryError(413, "too_large", "한 번에 보내는 조각은 8 MiB 이하여야 합니다.")
    with _lock(upload_id):
        folder, meta = _session(cache, upload_id)
        if offset != meta["receivedBytes"]:
            # The client resumes from the server's count; a stale or repeated chunk is refused, not duplicated.
            raise RegistryError(409, "offset_mismatch", "서버가 받은 위치와 다릅니다. 받은 위치부터 다시 보냅니다.",
                                receivedBytes=meta["receivedBytes"])
        if offset + len(data) > meta["sizeBytes"]:
            raise RegistryError(422, "invalid_size", "선택한 파일 크기보다 많은 데이터가 왔습니다. 파일을 다시 선택하십시오.")
        with (folder / "data.part").open("ab") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        meta["receivedBytes"] = offset + len(data)
        return _view(upload_id, meta)


def _remove_upload(folder):
    """Unlink the bytes before the index, so a failure leaves a visible transfer the admin can retry."""
    from backend.api.v2.errors import storage_full

    removed = False
    try:
        with ExitStack() as stack:
            if os.name == "posix":
                flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                parent = os.open(folder.parent, flags)
                stack.callback(os.close, parent)
                directory = os.open(folder.name, flags, dir_fd=parent)
                stack.callback(os.close, directory)
                base = Path()
            else:
                if folder.is_symlink() or folder.parent.is_symlink():
                    raise OSError
                directory = parent = None
                base = folder
            try:
                os.unlink(base / "data.part", dir_fd=directory)
            except FileNotFoundError:
                pass  # A previous discard may have reached the metadata before it was interrupted.
            removed = True
            os.unlink(base / "meta.json", dir_fd=directory)
            os.rmdir(folder.name if parent is not None else folder, dir_fd=parent)
    except OSError as exc:
        if storage_full(exc):
            raise
        if removed:
            raise RegistryError(409, "upload_cleanup_failed",
                                "받은 파일은 지웠지만 임시 폴더를 정리하지 못했습니다. "
                                "설치 관리자에게 임시 폴더 확인을 요청하십시오.") from None
        raise RegistryError(409, "upload_delete_failed",
                            "받은 파일을 지우지 못했습니다. 설치 관리자에게 임시 폴더의 쓰기 권한과 "
                            "저장 장치 상태 확인을 요청하십시오.") from None


def cancel(upload_id, *, cache=None):
    cache = cache or dense_cache()
    with _lock(upload_id):
        folder, _ = _session(cache, upload_id)
        _remove_upload(folder)


def complete(upload_id, note, actor, *, cache=None, if_unapproved=False):
    """Verify the whole received file against the pinned digest, install it and record the approval."""
    cache = cache or dense_cache()
    note = _note(note)
    with _lock(upload_id):
        folder, meta = _session(cache, upload_id)
        if meta["receivedBytes"] != meta["sizeBytes"]:
            raise RegistryError(409, "upload_incomplete", "파일을 아직 다 받지 못했습니다. 업로드를 이어서 진행하십시오.",
                                receivedBytes=meta["receivedBytes"])
        filename, digest = _recipe(meta["recipe"])
        part = folder / "data.part"
        actual = _file_hash(part)
        if actual != digest:
            try:
                _remove_upload(folder)
            except RegistryError as exc:
                cleanup = exc.message
            else:
                cleanup = "받은 파일은 지웠습니다."
            raise RegistryError(422, "hash_mismatch",
                                f"받은 파일의 SHA-256({actual[:12]}…)이 승인 대상 파일({digest[:12]}…)과 다릅니다. "
                                f"게시자의 원본 파일인지 확인하십시오. {cleanup}", sha256=actual)
        with approval_lock(cache, digest):
            if if_unapproved:
                _require_unapproved(meta["recipe"], cache)
            os.chmod(part, 0o600)
            os.replace(part, cache / filename)
            shutil.rmtree(folder, ignore_errors=True)
            write_receipt(cache, meta["recipe"], note, actor, "upload")
    _discard_uploads(cache, meta["recipe"])
    return file_state(meta["recipe"], cache)

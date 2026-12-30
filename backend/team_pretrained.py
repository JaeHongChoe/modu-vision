"""Record a server administrator's approval for an installed pretrained weight file."""

import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile

from backend.engine.dense_backbones import BACKBONES, WIDE_RESNET
from backend.engine.runtime_process_control import atomic_private_json
from backend.engine.training_recipes import (registration_files, dense_cache, rotated_weight_state,
                                             weight_state)
from backend.pretrained_registry import RegistryError, approval_lock
from backend.team_upgrade_precheck import readable_review


# Exact byte lengths of the publisher's model.safetensors files. These optional files
# live beside one another outside the detection and segmentation upload cache.
ANOMALY = {digest: (filename, size) for (_, filename, digest), size in (
    (BACKBONES["patch_resnet18"], 46_807_446), (WIDE_RESNET, 275_835_296))}


def install_anomaly(source, target, size, digest):
    if source.is_symlink() or not source.is_file() or source.stat().st_size != size:
        raise ValueError
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if target.is_symlink():
        raise ValueError
    if source == target:
        with source.open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() != digest:
                raise ValueError
        return
    with NamedTemporaryFile(dir=target.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            with source.open("rb") as src:
                shutil.copyfileobj(src, out)
            out.seek(0)
            if temp.stat().st_size != size or hashlib.file_digest(out, "sha256").hexdigest() != digest:
                raise ValueError
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)


def installed(recipe, cache):
    """Whether the file this recipe starts from is installed with exactly the pinned content."""
    if recipe == "rfdetr_nano_obb":
        return rotated_weight_state(refresh=True, require_approval=False) == "verified"
    return weight_state(recipe, cache, refresh=True, require_approval=False) == "verified"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sha256")
    parser.add_argument("--source", type=Path, help="이상 영역 찾기에 사용할 사전 학습 파일")
    parser.add_argument("--licence-note", required=True)
    args = parser.parse_args()
    note = args.licence_note.strip() if readable_review(args.licence_note) else ""
    if not note or len(note) > 1000:
        parser.error("라이선스와 승인 근거를 읽을 수 있는 문자로 1~1,000자 입력하십시오.")
    cache = dense_cache()
    optional = ANOMALY.get(args.sha256)
    if optional:
        filename, size = optional
        if not os.getenv("MODU_ANOMALY_WEIGHTS"):
            parser.error("이상 영역 찾기용 가중치 폴더를 지정하십시오.")
        target = Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(filename)
        source = args.source or (cache / filename if (cache / filename).is_file() else target)
        try:
            cache.mkdir(parents=True, exist_ok=True, mode=0o700)
            with approval_lock(cache, args.sha256):
                install_anomaly(source, target, size, args.sha256)
                atomic_private_json(cache / f"{args.sha256}.approval.json",
                                    dict(sha256=args.sha256, file=filename, licenceNote=note, approvedVia="command",
                                         approvedAt=datetime.now(timezone.utc).isoformat()))
        except RegistryError as exc:
            parser.error(exc.message)
        except (OSError, ValueError):
            parser.error(f"{filename} 파일의 크기({size:,}바이트), 전체 SHA-256과 설치 폴더를 확인하십시오.")
        print(f"승인 기록 저장 · {filename} · 전체 SHA-256 일치")
        return
    if args.source:
        parser.error("이상 영역 찾기용 사전 학습 파일의 전체 SHA-256을 확인하십시오.")
    for recipe, (filename, digest) in registration_files().items():
        if digest != args.sha256:
            continue
        if recipe == "rfdetr_nano_obb":  # A server may use no other approved file, so the folder may not exist yet.
            cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not cache.is_dir():
            continue
        try:
            with approval_lock(cache, digest):
                if not installed(recipe, cache):
                    continue
                atomic_private_json(cache / f"{digest}.approval.json",
                                    {"sha256": digest, "file": filename, "licenceNote": note, "approvedVia": "command",
                                     "approvedAt": datetime.now(timezone.utc).isoformat()})
        except RegistryError as exc:
            parser.error(exc.message)
        print(f"승인 기록 저장 · {filename} · 전체 SHA-256 일치")
        return
    parser.error("지원하는 레시피의 사전 학습 파일과 전체 SHA-256을 확인하십시오.")


if __name__ == "__main__":
    main()

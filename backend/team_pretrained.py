"""Record a server administrator's approval for an installed dense weight file."""

import argparse
from datetime import datetime, timezone

from backend.engine.runtime_process_control import atomic_private_json
from backend.engine.training_recipes import PINNED_WEIGHTS, dense_cache, weight_state
from backend.pretrained_registry import RegistryError, approval_lock
from backend.team_upgrade_precheck import readable_review


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sha256")
    parser.add_argument("--licence-note", required=True)
    args = parser.parse_args()
    note = args.licence_note.strip() if readable_review(args.licence_note) else ""
    if not note or len(note) > 1000:
        parser.error("라이선스와 승인 근거를 읽을 수 있는 문자로 1~1,000자 입력하십시오.")
    cache = dense_cache()
    for recipe, (filename, digest) in PINNED_WEIGHTS.items():
        if digest != args.sha256 or not cache.is_dir():
            continue
        try:
            with approval_lock(cache, digest):
                if weight_state(recipe, cache, refresh=True, require_approval=False) != "verified":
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

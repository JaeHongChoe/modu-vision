"""There is no manager exception to automatic pass, in any model type.

Policy: a defective part must never pass, and extra review is acceptable. A held pass candidate is released only by
evidence: a new evaluation, or verified field evidence, that shows the miss rate within the target. A manager's
written exception, an early release of one evaluation and the unverified starting mode cannot do that for any
model: not for classification, detection, segmentation, anomaly detection or the experimental types, and not for
text reading or image enhancement, which have no automatic pass at all.

What this module does:

- ``refusal`` is the one answer to "may an exception be allowed here": never. The server refuses a direct call
  (``exception_unavailable``, or ``exception_miss_bound_exceeded`` for classification) and the dialog offers none.
- ``RELEASE_KEYS`` names the stored approvals an earlier version may have written. ``inspection_region.approval``
  never returns them, so no rule, gate or verdict consults them. They are bookkeeping only.
- ``withdraw`` turns such stored releases off and counts them for the administrator. It runs when the server
  starts, when a project is opened or restored, and whenever the facts a release was given for change (a new
  evaluation, a changed criterion, a changed model); see ``designation.reconcile_pass_policy``.
"""
from datetime import datetime, timezone

from .errors import ApiV2Error

RELEASE_KEYS = ("autoPassException", "autoOkOverride")
NO_PASS_TASKS = ("text_reading", "image_enhancement")

# 저장 평가와 현장 확인은 서로 대신하지 못하고 다른 보류 사유도 남을 수 있다 (field_evidence.permission).
CONDITIONS = "결과 확인에서 저장 평가와 현장 확인 기준을 모두 충족했는지, 다른 보류 사유가 남았는지 확인하십시오. "
GENERAL = ("자동 합격 예외는 어떤 유형에서도 허용하지 않습니다. " + CONDITIONS
           + "자동 합격을 허용하기 전에는 합격 후보를 모두 사람이 확인합니다.")
NO_PASS = {
    "text_reading": "문자 읽기에는 자동 합격이 없습니다. 읽은 결과는 모두 사람이 확인하며, 예외로 바꿀 수 없습니다.",
    "image_enhancement": "사진 복원에는 자동 합격이 없습니다. 결과는 모두 사람이 확인하며, 예외로 바꿀 수 없습니다.",
}
MISS_BOUND = ("불량을 놓칠 위험이 목표 이내라고 확인되지 않은 합격 후보는 담당자 예외로 합격시킬 수 없습니다. "
              + CONDITIONS + "자동 합격을 허용하기 전에는 합격 후보를 모두 사람이 확인합니다.")
WITHDRAWN = ("자동 합격 예외는 허용하지 않아 이전에 허용한 예외를 해제했습니다. 합격 후보는 사람이 확인합니다.")


def refusal(project, entry=None):
    """(code, message) of the refusal of an exception. Always set: no project type or model has an exception."""
    task = project["task"]
    if task == "classification":
        return "exception_miss_bound_exceeded", MISS_BOUND
    return "exception_unavailable", NO_PASS.get(task, GENERAL)


def describe(project, state, model_id, criterion):
    """Fields added to the pass criterion: the dialog offers no exception and says why."""
    if model_id is None:
        return {}
    return dict(exceptionAvailable=False, exceptionNotice=refusal(project)[1])


def require_available(project, state=None, model_id=None):
    code, message = refusal(project)
    raise ApiV2Error(409, code, message, details={"task": project["task"]})


def stored_releases(meta):
    """How many stored releases of any kind the project still holds (an exception, a release of one evaluation, the
    unverified starting mode, the earlier explicit allowance). Each counts once."""
    count = sum(bool((meta.get(key) or {}).get("enabled")) for key in RELEASE_KEYS)
    count += meta.get("goodOnlyStartingMode") == "pass_while_unverified"
    count += bool(meta.get("legacyUnverifiedPass"))
    return int(count)


def withdraw(project, meta, entry=None):
    """Turn off every stored release. Returns True when something changed.

    Counts the releases turned off in ``exceptionWithdrawal.releases`` (added to the earlier count) for the
    administrator.
    """
    from . import store

    releases = stored_releases(meta)
    if not releases:
        return False
    if meta.get("goodOnlyStartingMode") == "pass_while_unverified":
        meta["goodOnlyStartingMode"] = "hold_until_verified"
    message = MISS_BOUND if project["task"] == "classification" else WITHDRAWN
    previous = (meta.get("exceptionWithdrawal") or {}).get("releases", 0)
    store.invalidate_pass_exceptions(meta, "server", message, origin="upgrade")
    meta["exceptionWithdrawal"] = dict(modelId=meta.get("activeModelId"), at=datetime.now(timezone.utc).isoformat(),
                                       reason=message, releases=releases + previous)
    return True

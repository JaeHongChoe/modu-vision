"""Identify trained models on the operator's card, never in the provider's context."""

from collections import Counter

from backend.api.v2 import designation, display_names, photo_pages, store


def references(args, found):
    body = args.get("body") or {}
    selection = body.get("selection") or body
    ids = [args.get("model_id"), found.get("model_id"), body.get("modelId"), body.get("transcriptModelId"),
           (body.get("recipe") or {}).get("modelId"), (selection.get("filter") or {}).get("leftOut"),
           (found.get("inspection") or {}).get("modelId"), (found.get("review") or {}).get("modelId"),
           *(body.get("models") or []), found.pop("_sourceModel", None)]
    return list(dict.fromkeys(mid for mid in ids if isinstance(mid, str) and mid))


def lines(project, ids):
    # Read the same catalogue snapshot as preview_state without materializing all the photos.
    with store.project_lock(project), photo_pages.arranged_connection(project) as db:
        state, _ = photo_pages.metadata(db)
        state["jobs"] = photo_pages.records(db, "jobs")
        return describe(project, state, ids)


def described(state, mid, name):
    """A trained model as its page names it: name, start of the training and what it is used for."""
    job = state["jobs"][mid]
    when = display_names.local_timestamp(job.get("created_at"), seconds=True) or "시각 미확인"
    if mid == state.get("activeModelId"):
        use = "현재 운영 모델"
    elif designation.would_reenter(state, mid) or any(
            row.get("previousModelId") == mid for row in designation.history(state)):
        use = "이전 운영 모델"
    else:
        use = "운영 모델 지정 이력 없음"
    return f"‘{name}’ · 학습 시작 {when} · {use}"


def named(project, state, ids):
    """Distinguish namesakes across the project, including models outside this card."""
    if not ids:
        return {}
    among = display_names.trained_models(state)
    names = {mid: display_names.model_reference(project, mid, entry=state["jobs"][mid]) for mid in among}
    counts = Counter(names.values())
    texts = {}
    for mid in ids:
        if mid not in names:
            continue
        text = described(state, mid, names[mid])
        if counts[names[mid]] > 1:
            text += f" · 모델 번호 {display_names.model_number(mid, among)}"
        texts[mid] = text
    return texts


def describe(project, state, ids):
    texts = named(project, state, ids)
    return [texts.get(mid, "이름을 확인할 수 없는 모델입니다. 학습 기록이 없습니다.") for mid in ids]

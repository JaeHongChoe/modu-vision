"""Identify trained models on the operator's card, never in the provider's context."""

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


def described(project, state, mid):
    """A trained model as its page names it: name, start of the training and what it is used for."""
    job = state["jobs"][mid]
    name = display_names.model_reference(project, mid, entry=job)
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
    """``{id: text}`` of the models that are still known. The number is added only where nothing else tells two apart."""
    among = display_names.trained_models(state)
    texts = {}
    for mid in ids:
        if mid not in among:
            continue
        text = described(project, state, mid)
        started = int(state["jobs"][mid].get("created_at") or 0)
        twins = [other for other in among if other != mid and int(state["jobs"][other].get("created_at") or 0) == started]
        if any(described(project, state, other) == text for other in twins):
            text += f" · 모델 번호 {display_names.model_number(mid, among)}"
        texts[mid] = text
    return texts


def describe(project, state, ids):
    texts = named(project, state, ids)
    return [texts.get(mid, "이름을 확인할 수 없는 모델입니다. 학습 기록이 없습니다.") for mid in ids]

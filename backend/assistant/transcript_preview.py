"""Keep operator text in the live approval only and bind it to the local transaction."""

from contextlib import contextmanager
from dataclasses import dataclass
import re
import unicodedata

from fastapi import HTTPException
import httpx

UNAVAILABLE = "확정할 전사를 확인할 수 없습니다. 결과 확인에서 전사를 임시 저장한 뒤 다시 요청하십시오."
CHANGED = "승인을 요청한 전사와 달라 확정하지 않았습니다. 결과 확인에서 최신 전사를 확인하십시오."


def _texts(items, count):
    return (isinstance(items, list) and len(items) == count and all(
        isinstance(t, str) and 0 < len(t) <= 256 and t.strip()
        and not any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in t)
        for t in items
    ))


@dataclass(frozen=True)
class Transcript:
    project: str
    model: str
    photo: str
    revision: int
    texts: tuple[str, ...]
    accepted: tuple[str, ...] | None

    def matches(self, target):
        return (
            target.get("project_id") == self.project and target.get("model_id") == self.model
            and target.get("photo_id") == self.photo and target.get("revision") == self.revision
            and target.get("transcriptRegions") == len(self.texts)
            and target.get("replacesTranscript") is (self.accepted is not None)
        )

    def summary(self, request_id):
        return dict(requestId=request_id, projectId=self.project, modelId=self.model, photoId=self.photo,
                    revision=self.revision, texts=list(self.texts), accepted=list(self.accepted) if self.accepted else None)

    def check(self, project, model, photo, record):
        from backend.api.v2.errors import ApiV2Error

        if ((project, model, photo) != (self.project, self.model, self.photo)
                or record.get("revision") != self.revision or record.get("draft") != list(self.texts)
                or record.get("accepted") != (list(self.accepted) if self.accepted else None)):
            raise ApiV2Error(412, "revision_changed", CHANGED)


async def preview(run, base, target):
    model, photo, revision = (target.get(k) for k in ("model_id", "photo_id", "revision"))
    if (target.get("project_id") != run["project"] or type(revision) is not int or revision <= 0
            or not all(isinstance(x, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", x) for x in (model, photo))):
        raise HTTPException(422, UNAVAILABLE)
    failure = HTTPException(412, CHANGED) if "reviewed_transcript" in run else HTTPException(422, UNAVAILABLE)
    path = f"{base}/models/{model}"
    try:
        result = await run["client"].get(path + "/results")
        draft = await run["client"].get(f"{path}/photos/{photo}/transcript")
        if not result.is_success or not draft.is_success:
            raise failure
        reader = result.json()
        record = draft.json()
    except (httpx.RequestError, ValueError):
        raise failure from None
    if (not isinstance(reader, dict) or reader.get("modelId") != model or not isinstance(reader.get("regions"), list)
            or not isinstance(record, dict) or type(record.get("revision")) is not int
            or record["revision"] != revision or "accepted" not in record):
        raise failure
    count = len(reader["regions"])
    texts, previous = record.get("draft"), record["accepted"]
    if not 1 <= count <= 64 or not _texts(texts, count) or (previous is not None and not _texts(previous, count)):
        raise failure
    snapshot = Transcript(run["project"], model, photo, revision, tuple(texts), tuple(previous) if previous else None)
    if run.setdefault("reviewed_transcript", snapshot) != snapshot:
        raise HTTPException(412, CHANGED)
    return {"transcriptRegions": count, "replacesTranscript": previous is not None}


@contextmanager
def guard_save(name, run):
    if name != "accept":
        yield
        return
    from backend.api.v2.ocr_family import check_before_accept

    snapshot = run.pop("approved_transcript", None)
    if (not snapshot or snapshot != run.pop("reviewed_transcript", None)
            or not snapshot.matches(run["pending_event"]["target"])):
        raise HTTPException(412, CHANGED)
    token = check_before_accept.set(snapshot.check)
    try:
        yield
    finally:
        check_before_accept.reset(token)

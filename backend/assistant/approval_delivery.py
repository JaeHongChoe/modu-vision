"""Only a session that received the complete live card may approve that exact request.

File names belong to the uploading window. They travel next to the pending event and never enter the
durable event stream, the provider's context or the next approval. A refusal doesn't grant a write.
"""

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import time

from fastapi import HTTPException
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException
from starlette.requests import Request

from . import decision_preview
from .approval_values import CHANGED, UNAVAILABLE, _encoded
from .transcript_preview import Transcript

ATTACHMENTS = {"import_photos", "inspect_uploaded"}
OTHER_WINDOW = "파일을 첨부한 창에서 승인하십시오. 이 창에서는 거절하거나 작업을 중지할 수 있습니다."
NOT_SHOWN = "이 창에서 승인 내용을 다시 확인한 뒤 승인하십시오."
TOO_FAST = "승인할 사진이 표시된 지 0.4초가 지나기 전의 합격은 받지 않습니다. 사진을 확인한 뒤 다시 승인하십시오."
FILES_CHANGED = "승인한 첨부 파일과 달라 작업하지 않았습니다. 파일을 다시 선택하십시오."


def _fingerprint(mime, content):
    digest = hashlib.sha256(mime.encode("latin-1") + b"\0")
    digest.update(content)
    return digest.digest()


@dataclass(frozen=True)
class Attachment:
    tool: str
    names: tuple[str, ...]
    label: str | None
    fingerprint: bytes

    @classmethod
    async def prepare(cls, tool, mime, content, count):
        """Use Starlette and the destination's actual field order, limits and path handling."""
        from backend.api.v2 import inspection, routes, store
        from backend.api.v2.errors import ApiV2Error

        inspection_upload = tool == "inspect_uploaded"
        limit = inspection.MAX_INSPECTION_FILES if inspection_upload else routes.MAX_FILES
        position = 0

        async def receive():
            nonlocal position
            piece = content[position:position + 1024 * 1024]
            position += len(piece)
            return {"type": "http.request", "body": piece, "more_body": position < len(content)}

        request = Request({"type": "http", "headers": [(b"content-type", mime.encode("latin-1"))]}, receive)
        try:
            async with request.form(max_files=limit, max_fields=0 if inspection_upload else limit + 10) as form:
                files = [f for f in form.getlist("files") if hasattr(f, "read")]
                if not files or len(files) != sum(hasattr(v, "read") for _, v in form.multi_items()):
                    raise HTTPException(422, UNAVAILABLE)
                if inspection_upload:
                    if type(count) is not int or len(files) != count:
                        raise HTTPException(412, FILES_CHANGED)
                    names = tuple(Path(f.filename or "photo").name for f in files)
                    label = None
                else:
                    paths = form.getlist("relativePaths")
                    if paths and len(paths) != len(files):
                        raise HTTPException(422, UNAVAILABLE)
                    names = tuple(str(store.safe_relative_path(paths[i] if paths else f.filename or ""))
                                  for i, f in enumerate(files))
                    label = form.get("label")
                    label = store.clean_label(label) if label not in (None, "") else None
                if any(not name.strip() or re.search(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", name)
                       for name in names):
                    raise HTTPException(422, UNAVAILABLE)
        except HTTPException:
            raise
        except (MultiPartException, StarletteHTTPException, ApiV2Error, ValueError, UnicodeError):
            raise HTTPException(422, UNAVAILABLE) from None
        return cls(tool, names, label, _fingerprint(mime, content))

    def summary(self, request_id):
        return {"requestId": request_id, "tool": self.tool, "count": len(self.names), "names": list(self.names)}

    def check(self, tool, options):
        mime = options.get("headers", {}).get("Content-Type")
        content = options.get("content")
        if (tool != self.tool or not mime or not isinstance(content, bytes)
                or self.fingerprint != _fingerprint(mime, content)):
            raise HTTPException(412, FILES_CHANGED)


@dataclass
class Delivery:
    """Per approval, never per run. A cursor that skips this event cannot qualify a session."""
    seq: int
    digest: bytes
    attachment: Attachment | None
    transcript: Transcript | None
    sessions: dict[str, float] = field(default_factory=dict)  # when each session first received this card

    @classmethod
    def prepare(cls, seq, event, attachment, transcript=None):
        if (event["tool"] in ATTACHMENTS) != bool(attachment):
            raise HTTPException(422, UNAVAILABLE)
        if attachment and event["tool"] != attachment.tool:
            raise HTTPException(422, UNAVAILABLE)
        if (event["tool"] == "accept") != bool(transcript) or (transcript and not transcript.matches(event["target"])):
            raise HTTPException(422, UNAVAILABLE)
        return cls(seq, hashlib.sha256(_encoded(event)).digest(), attachment, transcript)

    def matches(self, event):
        return self.digest == hashlib.sha256(_encoded(event)).digest()

    def show(self, run, session, event):
        if (not self.matches(event) or not self.matches(run["pending_event"])
                or self.transcript != run.get("reviewed_transcript")):
            event["writeValues"] = None
            return None
        if self.attachment and session != run["session_hash"]:
            return None
        self.sessions.setdefault(session, time.monotonic())
        if self.transcript:
            return self.transcript.summary(event["requestId"])
        return self.attachment.summary(event["requestId"]) if self.attachment else None

    def _looked(self, event, session):
        """A pass needs the card to have been with this session for the shortest look at its photo, by the server's
        own clock. That the photo itself was sent to the person is checked by the decision route (``shown``)."""
        from backend.api.v2.shown import MIN_SHOWN

        if (decision_preview.is_pass(event["tool"], event["target"])
                and time.monotonic() - self.sessions[session] < MIN_SHOWN):
            raise HTTPException(422, TOO_FAST)

    def authorize(self, db, run, session):
        """Run under the write lock that inserts the decision, before a grant can be issued."""
        if self.attachment and session != run["session_hash"]:
            raise HTTPException(403, OTHER_WINDOW)
        row = db.execute("SELECT event FROM events WHERE run_id=? AND seq=?", (run["id"], self.seq)).fetchone()
        if (not row or not self.matches(json.loads(row[0])) or not self.matches(run["pending_event"])
                or self.attachment != run.get("reviewed_upload") or self.transcript != run.get("reviewed_transcript")):
            raise HTTPException(412, CHANGED)
        if session not in self.sessions:
            raise HTTPException(409, NOT_SHOWN)
        self._looked(run["pending_event"], session)

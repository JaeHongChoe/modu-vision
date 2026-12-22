"""Client for the complete /api/v2/projects/{project}/models/{model}/infer URL."""
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import hashlib
import json
from pathlib import Path
import re
import ssl
import time
from urllib.parse import quote, urlsplit
from uuid import uuid4


@dataclass(frozen=True)
class Decision:
    verdict: str
    reasons: list[str]
    regions: list[dict]
    decision_id: str | None
    # The part number the server stored for this request. A pass is returned only when it equals the one
    # that was sent (or none was sent and none is stored); otherwise the pass becomes a review.
    part_id: str | None = None
    model_id: str | None = None
    model_version: str | None = None
    policy_version: str | None = None
    time: str | None = None
    echoed_part_id: str | None = None

    @classmethod
    def review(cls, reason: str, decision_id: str | None = None) -> "Decision":
        return cls("재검", [reason], [], decision_id)


class Client:
    """``commissioning`` is the run id of a commissioning run. Its requests carry the id, the server records
    them apart from production, and an answer that does not confirm the id is a review."""

    def __init__(self, url: str, key: str, certificate: str | None = None,
                 timeout: float = 8, retries: int = 1, commissioning: str | None = None):
        self.url = urlsplit(url)
        if (self.url.scheme not in ("http", "https") or not self.url.hostname
                or self.url.username or self.url.fragment or not key
                or not 0 < timeout <= 120 or not 0 <= retries <= 5
                or (commissioning is not None and not re.fullmatch("[0-9a-f]{16}", commissioning))):
            raise ValueError("invalid line client configuration")
        self.context = ssl.create_default_context(cafile=certificate)
        self.key, self.timeout, self.retries = key, timeout, retries
        self.commissioning = commissioning

    def _connection(self, timeout: float | None = None):
        host, timeout = self.url.hostname or "", self.timeout if timeout is None else timeout
        return (HTTPSConnection(host, self.url.port, timeout=timeout, context=self.context)
                if self.url.scheme == "https" else HTTPConnection(host, self.url.port, timeout=timeout))

    def commissioning_window(self, run: str, seconds: int) -> dict:
        """Open or renew (``seconds`` > 0) or close (0) the server's commissioning window for ``run``.
        Returns the server's answer; raises OSError when the server does not confirm it."""
        match = re.fullmatch(r"(/api/v2/projects/[^/]+)/models/[^/]+/infer", self.url.path)
        if not match or not re.fullmatch("[0-9a-f]{16}", run) or type(seconds) is not int:
            raise ValueError("invalid commissioning window request")
        body = json.dumps({"run": run, "seconds": seconds}).encode()
        conn = self._connection()
        try:
            conn.request("POST", match.group(1) + "/line-commissioning", body,
                         {"Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
            response = conn.getresponse()
            payload = response.read(64 * 1024)
            if response.status != 200:
                raise OSError(f"commissioning window refused: HTTP {response.status}")
            answer = json.loads(payload)
            if not isinstance(answer, dict) or answer.get("run") != run or (seconds > 0) != bool(answer.get("open")):
                raise OSError("commissioning window not confirmed")
            return answer
        except (HTTPException, ValueError) as error:
            raise OSError("commissioning window not confirmed") from error
        finally:
            conn.close()

    def inspect_file(self, path: Path, *, request_id: str | None = None, part_id: str | None = None) -> Decision:
        try:
            return self.inspect_bytes(path.read_bytes(), path.name, request_id=request_id, part_id=part_id)
        except OSError:
            return Decision.review("image_unavailable")

    def inspect_bytes(self, data: bytes, name: str = "image.jpg", *,
                      request_id: str | None = None, part_id: str | None = None,
                      deadline: float | None = None) -> Decision:
        """``timeout`` covers the whole call, retries included. ``deadline`` (``time.monotonic()``) ends it
        earlier. A pass that arrives after that is a review. Each request tells the server how much time
        is left at that moment (``remainingMs``, whole milliseconds)."""
        end = time.monotonic() + self.timeout
        if deadline is not None:
            end = min(end, deadline)
        if any(ord(c) < 32 or c in '"\\/' for c in name):
            return Decision.review("invalid_filename")
        boundary = uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode("utf-8") + data + f'\r\n--{boundary}--\r\n'.encode("utf-8")
        headers = {"Idempotency-Key": request_id or uuid4().hex, "Authorization": "Bearer " + self.key,
                   "Content-Type": "multipart/form-data; boundary=" + boundary}
        for attempt in range(self.retries + 1):
            left = end - time.monotonic()
            if left <= 0:
                return Decision.review("deadline")
            conn = self._connection(left)
            try:
                extra = f"remainingMs={max(1, int(left * 1000))}"
                query = extra if not self.url.query else self.url.query + "&" + extra
                if part_id:
                    extra = "partId=" + quote(part_id, safe="")
                    query = extra if not query else query + "&" + extra
                if self.commissioning:
                    extra = "commissioningRun=" + self.commissioning
                    query = extra if not query else query + "&" + extra
                conn.request("POST", self.url.path + ("?" + query if query else ""), body, headers)
                response = conn.getresponse()
                if response.status == 200:
                    payload = response.read(16 * 1024 * 1024 + 1)
                    if len(payload) > 16 * 1024 * 1024:
                        return Decision.review("invalid_response")
                    item = json.loads(payload)
                    if (item["verdict"] in ("합격", "불합격", "재검")
                            and re.fullmatch("[0-9a-f]{32}", item["decisionId"])
                            and item["photoHash"] == hashlib.sha256(data).hexdigest()
                            and isinstance(item["reasons"], list) and all(isinstance(x, str) for x in item["reasons"])
                            and isinstance(item["regions"], list) and all(isinstance(x, dict) for x in item["regions"])):
                        stored = item.get("partId")
                        metadata = {field: item.get(key) if isinstance(item.get(key), str) else None
                                    for field, key in (("model_id", "modelId"), ("model_version", "modelVersion"),
                                                       ("policy_version", "policyVersion"), ("time", "time"),
                                                       ("echoed_part_id", "partId"))}
                        if item["verdict"] == "합격" and time.monotonic() >= end:
                            return Decision("재검", ["deadline"], [], item["decisionId"], **metadata)
                        if self.commissioning and item.get("commissioningRun") != self.commissioning:
                            # The server did not record this as the commissioning run: never acted on as a verdict.
                            return Decision("재검", ["commissioning_unconfirmed"], [], item["decisionId"], **metadata)
                        if item["verdict"] == "합격" and (stored != (part_id or None) or not isinstance(stored, str | None)):
                            # The server did not say this answer is for the part that was sent. A reject or
                            # a review is acted on all the same; a pass is not.
                            return Decision("재검", ["part_unverified"], [], item["decisionId"], **metadata)
                        return Decision(item["verdict"], item["reasons"], item["regions"], item["decisionId"],
                                        metadata["echoed_part_id"], **metadata)
                    return Decision.review("invalid_response")
                if response.status not in (429, 502, 503, 504):
                    return Decision.review(f"http_{response.status}")
            except (OSError, HTTPException, ValueError, TypeError, KeyError):
                pass
            finally:
                conn.close()
            if attempt < self.retries:
                time.sleep(max(0, min(0.1 * (attempt + 1), end - time.monotonic())))
        return Decision.review("server_unavailable")

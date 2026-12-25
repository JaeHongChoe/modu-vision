"""Client for the complete /api/v2/projects/{project}/models/{model}/infer URL."""
from contextlib import contextmanager
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import hashlib
import json
from pathlib import Path
import re
import socket
import ssl
import threading
import time
from urllib.parse import quote, unquote, urlsplit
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
    # The verdict the server stored, also when ``verdict`` is a review because the answer could not be
    # used. A stored pass that never became a pass on the line must be reported (``Client.not_delivered``).
    stored: str | None = None
    # The server's own code for a request it refused (``reasons`` is then ``http_409`` and the like).
    refusal: str | None = None

    @classmethod
    def review(cls, reason: str, decision_id: str | None = None) -> "Decision":
        return cls("재검", [reason], [], decision_id)


NOT_DELIVERED_PATH = "/line-answers/not-delivered"
RECEIVED_DIFFERENT_PATH = "/line-answers/received-different"
NOT_DELIVERED = ("plc_not_accepted", "deadline_passed", "restart", "capture_unproven")
# The first reason of a recheck that stands for a pass of the model: only then would the part have passed.
# The second one is the server's, whose line route gives no pass in this release.
PASS_WITHHELD = ("capture_unproven", "line_pass_not_released")


def _code(payload: bytes) -> str | None:
    try:
        code = json.loads(payload)["code"]
        return code if isinstance(code, str) and re.fullmatch("[a-z0-9_]{1,64}", code) else None
    except (ValueError, KeyError, TypeError):
        return None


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
        # The address names the model that must have judged. "operating" leaves the choice to the server.
        named = re.fullmatch(r"/api/v2/projects/[^/]+/models/([^/]+)/infer", self.url.path)
        self.model = unquote(named.group(1)) if named and named.group(1) != "operating" else None

    @contextmanager
    def _within(self, seconds: float):
        """A connection that is cut after ``seconds``, however slowly the answer trickles in. A socket
        timeout alone starts again with every byte that arrives."""
        conn, end = self._connection(seconds), time.monotonic() + seconds
        opened = None   # http.client lets go of the socket while the answer is still being read

        def cut():
            try:
                opened.shutdown(socket.SHUT_RDWR)
            except (AttributeError, OSError):
                pass
        timer = threading.Timer(seconds, cut)
        timer.daemon = True
        timer.start()
        try:
            opened = conn.sock = self._connected(conn, end)
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError("no connection in time")
            opened.settimeout(left)
            if self.url.scheme == "https":
                opened = conn.sock = self.context.wrap_socket(opened, server_hostname=conn.host,
                                                              do_handshake_on_connect=False)
                opened.do_handshake()
            yield conn
        finally:
            timer.cancel()
            conn.close()

    @staticmethod
    def _connected(conn, end: float) -> socket.socket:
        """A socket to the first address of the name that answers, all of them together until ``end``.
        ``socket.create_connection`` gives each address the whole time: a name whose first address does not
        answer (``localhost`` on Windows, where the server listens on IPv4 only) would double the call."""
        addresses = socket.getaddrinfo(conn.host, conn.port, type=socket.SOCK_STREAM)
        failure = None
        for i, (family, kind, protocol, _, address) in enumerate(addresses):
            left = end - time.monotonic()
            if left <= 0:
                break
            sock = socket.socket(family, kind, protocol)
            try:
                sock.settimeout(left / (len(addresses) - i))
                sock.connect(address)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                return sock
            except OSError as error:
                sock.close()
                failure = error
        raise failure or TimeoutError("no connection in time")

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
        try:
            status, payload = self._post(match.group(1) + "/line-commissioning", {"run": run, "seconds": seconds})
            if status != 200:
                raise OSError(f"commissioning window refused: HTTP {status}")
            answer = json.loads(payload)
            if not isinstance(answer, dict) or answer.get("run") != run or (seconds > 0) != bool(answer.get("open")):
                raise OSError("commissioning window not confirmed")
            return answer
        except (HTTPException, ValueError) as error:
            raise OSError("commissioning window not confirmed") from error

    def _post(self, path: str, body: dict) -> tuple[int, bytes]:
        with self._within(self.timeout) as conn:
            conn.request("POST", path, json.dumps(body).encode(),
                         {"Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
            response = conn.getresponse()
            return response.status, response.read(64 * 1024)

    def not_delivered(self, request_id: str, decision_id: str, reason: str) -> int:
        """Tell the server that a pass it answered was never shown to the PLC, or that the PLC took something else,
        so that its record becomes a review. Not for a pass of which nobody knows whether the PLC took it. Returns the HTTP status; raises OSError when the server did not answer.
        Repeating the call changes nothing, and it can never produce a pass."""
        match = re.fullmatch(r"(/api/v2/projects/[^/]+)/models/[^/]+/infer", self.url.path)
        if not match or reason not in NOT_DELIVERED or not re.fullmatch("[0-9a-f]{32}", decision_id or ""):
            raise ValueError("invalid not-delivered report")
        try:
            return self._post(match.group(1) + NOT_DELIVERED_PATH,
                              {"requestKey": request_id, "decisionId": decision_id, "reason": reason})[0]
        except (HTTPException, ValueError) as error:
            raise OSError("not-delivered report not confirmed") from error

    def received_different(self, report: dict) -> int:
        """Tell the server that the PLC says it took another result than the one it was answered, so that the
        manager is notified. Returns the HTTP status (404: the server does not know this call); raises OSError
        when the server did not answer. Changes no record and no verdict."""
        match = re.fullmatch(r"(/api/v2/projects/[^/]+)/models/[^/]+/infer", self.url.path)
        if not match or not {"requestKey", "part", "session", "occurrence", "written", "received", "kind"} <= report.keys():
            raise ValueError("invalid received-different report")
        try:
            return self._post(match.group(1) + RECEIVED_DIFFERENT_PATH, report)[0]
        except (HTTPException, ValueError) as error:
            raise OSError("received-different report not confirmed") from error

    def inspect_file(self, path: Path, *, request_id: str | None = None, part_id: str | None = None) -> Decision:
        try:
            return self.inspect_bytes(path.read_bytes(), path.name, request_id=request_id, part_id=part_id)
        except OSError:
            return Decision.review("image_unavailable")

    def inspect_bytes(self, data: bytes, name: str = "image.jpg", *,
                      request_id: str | None = None, part_id: str | None = None,
                      deadline: float | None = None, capture: str | None = None,
                      stop: threading.Event | None = None) -> Decision:
        """``timeout`` covers the whole call, retries included. ``deadline`` (``time.monotonic()``) ends it
        earlier. A pass that arrives after that is a review. Each request tells the server how much time
        is left at that moment (``remainingMs``, whole milliseconds).

        ``capture="unproven"`` says that no camera proves this photo to be of this part. The server then stores
        and answers a review (``capture_unproven``) where the model says pass; a reject stays a reject. A server
        of an earlier version ignores it: its pass is a review here all the same, with ``stored`` still a pass.

        Once ``stop`` is set no request is sent any more, neither the first nor a retry."""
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
            if stop is not None and stop.is_set():
                return Decision.review("withdrawn")
            try:
                with self._within(left) as conn:
                    # Told after the connection stands: that may have taken a part of the time.
                    extra = f"remainingMs={max(1, int((end - time.monotonic()) * 1000))}"
                    query = extra if not self.url.query else self.url.query + "&" + extra
                    if part_id:
                        query += "&partId=" + quote(part_id, safe="")
                    if capture:
                        query += "&capture=" + quote(capture, safe="")
                    if self.commissioning:
                        query += "&commissioningRun=" + self.commissioning
                    conn.request("POST", self.url.path + "?" + query, body, headers)
                    response = conn.getresponse()
                    status = response.status
                    payload = response.read(16 * 1024 * 1024 + 1 if status == 200 else 64 * 1024)
                if status == 200:
                    return self._answer(payload, data, part_id, capture, end)
                if status not in (429, 502, 503, 504):
                    return Decision("재검", [f"http_{status}"], [], None, refusal=_code(payload))
            except (OSError, HTTPException, ValueError, TypeError, KeyError):
                pass
            if attempt < self.retries:
                time.sleep(max(0, min(0.1 * (attempt + 1), end - time.monotonic())))
        return Decision.review("server_unavailable")

    def _answer(self, payload: bytes, data: bytes, part_id: str | None, capture: str | None, end: float) -> Decision:
        """The server's answer as a decision. A pass only when it is for this photo, this part and the
        model the address names, and still in time."""
        if len(payload) > 16 * 1024 * 1024:
            return Decision.review("invalid_response")
        item = json.loads(payload)
        if not (item["verdict"] in ("합격", "불합격", "재검")
                and re.fullmatch("[0-9a-f]{32}", item["decisionId"])
                and item["photoHash"] == hashlib.sha256(data).hexdigest()
                and isinstance(item["reasons"], list) and all(isinstance(x, str) for x in item["reasons"])
                and isinstance(item["regions"], list) and all(isinstance(x, dict) for x in item["regions"])):
            return Decision.review("invalid_response")
        echoed = item.get("partId")
        metadata = {field: item.get(key) if isinstance(item.get(key), str) else None
                    for field, key in (("model_id", "modelId"), ("model_version", "modelVersion"),
                                       ("policy_version", "policyVersion"), ("time", "time"),
                                       ("echoed_part_id", "partId"))}
        metadata["stored"] = item["verdict"]
        problem = None
        if self.commissioning and item.get("commissioningRun") != self.commissioning:
            # The server did not record this as the commissioning run: never acted on as a verdict.
            problem = "commissioning_unconfirmed"
        elif item["verdict"] == "합격":
            # A reject or a review is acted on all the same; a pass is not.
            if capture:
                problem = "capture_" + capture
            elif time.monotonic() >= end:
                problem = "deadline"
            elif echoed != (part_id or None) or not isinstance(echoed, str | None):
                problem = "part_unverified"    # the server did not say this answer is for the part that was sent
            elif self.model is not None and metadata["model_id"] != self.model:
                problem = "model_unverified"   # judged by another model than the address names
            elif not metadata["model_id"] or not metadata["policy_version"]:
                problem = "answer_incomplete"  # no model or no criterion: nobody could say later what passed it
        if problem:
            return Decision("재검", [problem], [], item["decisionId"], **metadata)
        return Decision(item["verdict"], item["reasons"], item["regions"], item["decisionId"],
                        metadata["echoed_part_id"], **metadata)

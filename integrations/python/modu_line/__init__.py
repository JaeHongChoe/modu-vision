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

    @classmethod
    def review(cls, reason: str) -> "Decision":
        return cls("재검", [reason], [], None)


class Client:
    def __init__(self, url: str, key: str, certificate: str | None = None,
                 timeout: float = 8, retries: int = 1):
        self.url = urlsplit(url)
        if (self.url.scheme not in ("http", "https") or not self.url.hostname
                or self.url.username or self.url.fragment or not key
                or not 0 < timeout <= 120 or not 0 <= retries <= 5):
            raise ValueError("invalid line client configuration")
        self.context = ssl.create_default_context(cafile=certificate)
        self.key, self.timeout, self.retries = key, timeout, retries

    def inspect_file(self, path: Path, *, request_id: str | None = None, part_id: str | None = None) -> Decision:
        try:
            return self.inspect_bytes(path.read_bytes(), path.name, request_id=request_id, part_id=part_id)
        except OSError:
            return Decision.review("image_unavailable")

    def inspect_bytes(self, data: bytes, name: str = "image.jpg", *,
                      request_id: str | None = None, part_id: str | None = None) -> Decision:
        if any(ord(c) < 32 or c in '"\\/' for c in name):
            return Decision.review("invalid_filename")
        boundary = uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode() + data + f'\r\n--{boundary}--\r\n'.encode()
        headers = {"Idempotency-Key": request_id or uuid4().hex, "Authorization": "Bearer " + self.key,
                   "Content-Type": "multipart/form-data; boundary=" + boundary}
        for attempt in range(self.retries + 1):
            host = self.url.hostname or ""
            conn = (HTTPSConnection(host, self.url.port, timeout=self.timeout, context=self.context)
                    if self.url.scheme == "https" else HTTPConnection(host, self.url.port, timeout=self.timeout))
            try:
                query = self.url.query
                if part_id:
                    extra = "partId=" + quote(part_id, safe="")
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
                        return Decision(item["verdict"], item["reasons"], item["regions"], item["decisionId"])
                    return Decision.review("invalid_response")
                if response.status not in (429, 502, 503, 504):
                    return Decision.review(f"http_{response.status}")
            except (OSError, HTTPException, ValueError, TypeError, KeyError):
                pass
            finally:
                conn.close()
            if attempt < self.retries:
                time.sleep(0.1 * (attempt + 1))
        return Decision.review("server_unavailable")

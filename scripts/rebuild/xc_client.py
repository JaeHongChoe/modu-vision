"""Small API v2 client for the real-data cross-check (stdlib + requests only).

Reads the server address from XC_BASE / XC_TOKEN_FILE; never prints the token.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import requests


class Client:
    def __init__(self, base: str | None = None, token_file: str | None = None):
        self.base = (base or os.environ["XC_BASE"]).rstrip("/")
        token = Path(token_file or os.environ["XC_TOKEN_FILE"]).read_text(encoding="utf-8").strip()
        self.s = requests.Session()
        self.s.headers["X-Vision-Token"] = token
        self.log: list[dict] = []

    def call(self, method, path, *, expect=None, timeout=600, **kw):
        t0 = time.time()
        for attempt in range(3):
            try:
                r = self.s.request(method, self.base + path, timeout=timeout, **kw)
                break
            except requests.exceptions.ConnectionError:
                # the server closes idle keep-alive connections after a few seconds
                if method != "GET" or attempt == 2:
                    raise
                self.s.close()
        dt = time.time() - t0
        self.log.append({"m": method, "p": path, "status": r.status_code, "sec": round(dt, 3)})
        if expect is not None and r.status_code not in (expect if isinstance(expect, (list, tuple, set)) else [expect]):
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:600]}")
        return r

    def json(self, method, path, **kw):
        r = self.call(method, path, **kw)
        try:
            return r.json()
        except Exception:
            return {"_raw": r.text[:500], "_status": r.status_code}

    # -- projects
    def project(self, pid):
        return self.json("GET", f"/api/v2/projects/{pid}")

    def create_project(self, name, task="classification", **body):
        return self.json("POST", "/api/v2/projects", json={"name": name, "task": task, **body}, expect=201)

    def delete_project(self, pid):
        return self.call("DELETE", f"/api/v2/projects/{pid}")

    # -- jobs
    def job(self, pid, jid):
        return self.json("GET", f"/api/v2/projects/{pid}/jobs/{jid}")

    def wait_job(self, pid, jid, timeout=7200, poll=2.0, on_tick=None):
        """Polls until the job ends. ``self.estimates`` collects (seconds since start, state, stage, progress,
        timeEstimate) per poll, so a run record shows whether a running job reports its remaining time."""
        t0 = time.time()
        last = None
        self.estimates = getattr(self, "estimates", [])
        while time.time() - t0 < timeout:
            j = self.job(pid, jid)
            last = j
            self.estimates.append(dict(t=round(time.time() - t0, 1), state=j.get("state"), stage=j.get("stage"),
                                       epoch=j.get("epoch"), epochs=j.get("epochs"), step=j.get("step"),
                                       steps=j.get("steps"), estimate=j.get("timeEstimate")))
            if on_tick:
                on_tick(j)
            if j.get("state") in ("done", "failed", "stopped"):
                return j
            time.sleep(poll)
        raise TimeoutError(f"job {jid} not finished: {last}")

    # -- import
    def import_files(self, pid, files, label=None, batch=None, key=None):
        """files = [(abs_path, relative_path)]; returns list of job ids."""
        jobs = []
        chunks = [files] if not batch else [files[i:i + batch] for i in range(0, len(files), batch)]
        for chunk in chunks:
            parts = [("files", (Path(rel).name, Path(p).read_bytes(), "application/octet-stream")) for p, rel in chunk]
            data = [("relativePaths", rel) for _, rel in chunk]
            if label:
                data.append(("label", label))
            r = self.call("POST", f"/api/v2/projects/{pid}/imports", files=parts, data=data)
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"_raw": r.text[:300]}
            body["_status"] = r.status_code
            jobs.append(body)
        return jobs

    def photos(self, pid, **params):
        out, cursor = [], None
        while True:
            q = dict(params)
            q["limit"] = 200
            if cursor:
                q["cursor"] = cursor
            page = self.json("GET", f"/api/v2/projects/{pid}/photos", params=q, expect=200)
            out.extend(page.get("items", []))
            cursor = page.get("nextCursor")
            if not cursor:
                return out, page

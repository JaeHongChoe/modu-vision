"""Black-box checks for customer_life.sh. Only names of fields, never response bodies, go to stdout."""
import csv
import hashlib
import io
import json
import math
import os
import re
import secrets
import ssl
import sys
import time
import traceback
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo


def listen(root, host):
    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            payload["delivery"] = self.headers.get("X-Modu-Delivery-Id")
            with (root / "received").open("a", encoding="utf-8") as stream:
                print(json.dumps(payload), file=stream)
            self.send_response(204)
            self.end_headers()

    server = HTTPServer((host, 9443), Receiver)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(root / "ca.crt", root / "key")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    (root / "listener.pid").write_text(str(os.getpid()), encoding="utf-8")
    server.serve_forever()


def result(fact):
    print(f"RESULT {step}: {fact}", flush=True)


def fail(fact):
    print(f"FAILED {step}: {fact}", flush=True)
    (root / "failed").touch()


def attempt(name, action):
    try:
        return action()
    except Exception as exc:
        # Smoke exceptions can include the response, with site paths or secrets.
        frames = traceback.extract_tb(exc.__traceback__)
        code = re.search(r'"code"\s*:\s*"([a-z_]+)"', str(exc))
        fail(f"{name} {type(exc).__name__} {code[1] if code else ''} at " +
             " ".join(f"{f.name}:{f.lineno}" for f in frames[-4:]))


def seed(method):
    # The polygon and two photos per class from upgrade_fixture, without requiring pytest in the installation.
    from PIL import Image, ImageDraw
    base = "/projects/" + api.project(method)
    files, paths = [], []
    for i in range(4 if method == "anomaly" else 16):
        if method == "anomaly":
            kind = "good" if i < 2 else "defect"
            name = f"{kind}-{i % 2}.png"
            paths.append(f"data/{kind}/{name}")
            im = Image.new("RGB", (64, 64), (100, 120, 60))
            im.putpixel((i, 0), (0, 0, 0))
        else:
            im = Image.new("RGB", (96, 96), (20 + i, 25, 25))
            x, y = 12 + i % 14 * 2, 15 + i % 10
            points = [(x, y), (x + 34, y), (x + 34, y + 34), (x, y + 34)]
            ImageDraw.Draw(im).polygon(points, (230, 50, 25))
            name = f"{i}.png"
            doc = dict(imageWidth=96, imageHeight=96, imagePath=name,
                       shapes=[dict(label="pit", points=points, shape_type="polygon")])
            files.append((f"{i}.json", json.dumps(doc), "application/json"))
        buf = io.BytesIO()
        im.save(buf, "PNG")
        files.append((name, buf.getvalue(), "image/png"))
    api.import_photos(base, files, paths)
    count = len(get(base + "/photos")["items"])
    result(f"{method} photos={count}")
    assert count == (len(paths) or 16)


def get(path):
    return api.v2("GET", path)


def notices():
    path = root / "received"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def hook(base):
    path = base + "/decision-webhook"

    def revisions():
        headers = api.http.get(api.origin + "/api/v2" + path, timeout=10).headers
        return {k: headers[k] for k in ("X-Modu-Webhook-Revision", "X-Modu-Queue-Revision")}

    start = len(notices())
    api.v2("PUT", path, headers=revisions(), json=dict(url=(root / "url").read_text(encoding="utf-8")))
    api.v2("POST", path + "/test", headers=revisions())
    for _ in range(30):
        if any(event.get("type") == "test" for event in notices()[start:]):
            events = notices()[start:]
            result(f"HTTPS receipts after registration={len(events)} "
                   f"types={dict(Counter(e.get('type', 'decision') for e in events))}")
            if step.startswith("restore") and any(e.get("decisionId") for e in events):
                fail("old decision delivered after registering restored address")
            return
        time.sleep(1)
    fail("no test delivery")


def sheet(base):
    preview = get(base + "/evaluation-sheet-preview")
    saved = api.v2("POST", base + "/evaluation-sheets", json=dict(expected=preview["inputs"]))
    assert get(base + "/evaluation-sheets/" + saved["id"])
    (root / "sheet").write_text(saved["number"] + " · " + saved["createdAt"], encoding="utf-8")
    result("evaluation sheet saved and read back")


def train_and_inspect(base, folder="검사"):
    job = api.v2("POST", base + "/training", json=dict(speed="fast"))
    done = api.wait(base + "/jobs/" + job["id"], ("done",), seconds=2400)
    model = base + "/models/" + (done.get("modelId") or done.get("bestModelId") or done["id"])
    assert get(model + "/results")
    api.v2("PUT", model + "/active", json=dict(reason="설치 확인을 위해 합성 사진으로 학습한 모델입니다."))
    result("trained, evaluated and designated")
    run = base + "/inspections/" + api.v2("POST", model + "/inspections/folder", json=dict(folder=folder))["id"]
    state = api.wait(run, ("completed", "needs_review"), seconds=600)
    rows = get(run + "/photos")["items"]
    return model, run, state, rows


def report(base, target, kind):
    job = api.v2("POST", target + "/reports")
    path = base + "/report-jobs/" + job["id"]
    done = api.wait(path, ("completed",), seconds=600)
    assert b"<html" in get(path + "/html")[:2000].lower()
    assert get(path + "/xlsx").startswith(b"PK")
    links = done["downloadUrls"]
    if links.get("csv"):
        assert get(path + "/csv")
    (root / f"report-{kind}").write_text(json.dumps(["/api/v2" + path, *filter(None, links.values())]), encoding="utf-8")
    result(f"{kind} report opened {','.join(sorted(links))}")


def sorting():
    base = "/projects/" + api.project("kinds")
    api.prepare("kinds", base)
    model, run, state, rows = train_and_inspect(base, "종류")
    assert state["mode"] == "sorting" and len(rows) == 6
    assert all(row.get("prediction") and not row.get("processingError") for row in rows)
    api.v2("POST", run + "/copy", json=dict(folder="종류"))
    files = [p for p in (root / "line/sorted").rglob("*") if p.is_file()]
    assert len(files) == 6 and not any(p.parent.name == "합격" for p in files)
    result("sorting 36 training photos, 6 inspected and copied")
    report(base, model, "sorting")


def work(again=False):
    if again:
        base = (root / "base").read_text(encoding="utf-8")
        set_aside_unlisted_pass(base)
    else:
        project = api.project("goodbad")
        base = "/projects/" + project
        (root / "base").write_text(base, encoding="utf-8")
        api.prepare("goodbad", base)
        attempt("inspector", lambda: api.call("POST", "/api/session/users", json=dict(
            username="checker", password=secrets.token_hex(24), projectRoles={project: "inspector"})))
        attempt("key", lambda: api.v2("POST", base + "/inference-keys", json=dict(name="검사 라인"))["key"])
        if (any(user["role"] == "inspector" for user in get(base + "/access")["users"])
                and len(get(base + "/inference-keys")["items"]) == 1):
            result("inspector role and line key verified")
        else:
            fail("inspector role or line key missing")
        if (root / "url").exists():
            attempt("listener", lambda: hook(base))
        for task in ("detection", "segmentation", "anomaly"):
            attempt(task, lambda: seed(task))
        line = root / "line"
        for i in range(6):
            (line / "in" / f"part-{i}.png").write_bytes(photo(400 + i, "defect" if i % 2 else "good")[0])
        api.v2("POST", "/server/inspection-folders", json=dict(name="검사", input=str(line / "in"), output=str(line / "out")))
    model, run, state, rows = train_and_inspect(base)
    assert len(rows) == 6 and all(r["verdict"] in ("REVIEW", "OK", "NG") and not r.get("processingError") for r in rows)
    for i, verdict in enumerate(["NG"] if again else ["OK", "NG", "NG"]):
        row = rows[i]
        url = run + f"/photos/{row['id']}/decision"
        guard = dict(policyRevision=state["policyRevision"], revision=row["decisionRevision"])
        changed = api.v2("POST", url, json=dict(guard, decision=verdict, override=True))
        assert changed["decision"] == verdict
        if i == 2:
            guard["revision"] = changed["decisionRevision"]
            assert not api.v2("DELETE", url, params=guard)["decision"]
    result(f"inspected={len(rows)} decisions={'reject' if again else 'pass reject undo'}")
    if not again:
        copied = api.v2("POST", run + "/copy", json=dict(folder="검사"))
        (root / "copy").write_text(json.dumps([run, copied["snapshot"]]), encoding="utf-8")
        result("published version has no evaluation sheets route, exercising after upgrade")
    else:
        attempt("sheet", lambda: sheet(base))
        attempt("existing pass copies", verify_passes)
    attempt("inspection report", lambda: report(base, run, "inspection"))
    if not again and os.environ["PART"] == "A":
        attempt("evaluation report", lambda: report(base, model, "evaluation"))
        second = root / "line/sorting"
        second.mkdir()
        (root / "line/sorted").mkdir()
        for i in range(6):
            (second / f"kind-{i}.png").write_bytes(photo(700 + i, ("dent", "scratch", "stain")[i % 3])[0])
        api.v2("POST", "/server/inspection-folders", json=dict(
            name="종류", input=str(second), output=str(root / "line/sorted")))
        attempt("sorting", sorting)


def routes():
    # Use the published web contract, including binary downloads. Only bind resources that exist.
    contract = (Path("web/src/api/generated.ts")).read_text(encoding="utf-8")
    templates = re.findall(r'"GET /api/v2([^"]*)"', contract)
    for url in ("/api/session/me", "/api/session/users", "/api/session/people"):
        yield url
    for path in templates:
        if "{" not in path:
            yield "/api/v2" + path
    for project in get("/projects")["items"]:
        base = "/projects/" + project["id"]
        for template in templates:
            if not template.startswith("/projects/{project_id}"):
                continue
            path = template.replace("/projects/{project_id}", base)
            if "{" not in path:
                if path.endswith("/decision-search"):
                    path += "?q=.png"
                    for fmt in ("csv", "jsonl"):
                        yield "/api/v2" + path + "&format=" + fmt
                if path.endswith("/decision-summary"):
                    day = datetime.now(timezone.utc).date()
                    path += f"?start={day}T00:00:00Z&end={day+timedelta(days=1)}T00:00:00Z"
                yield "/api/v2" + path
        photos = get(base + "/photos")["items"]
        if project["task"] in ("segmentation", "detection"):
            for extension in ("coco", "labelme", "yolo"):
                yield "/api/v2" + base + "/label-exports/" + extension
        for item in photos:
            for suffix in ("thumbnail", "original", "preview", "full.jpg", "label-drafts", "mask", "mask/labelme",
                           "pixels/0/0.png", "region-preview.jpg", "rotated-boxes", "ocr-proposals", "prelabel", "smart-proposal"):
                if suffix.startswith("mask") and project["task"] != "segmentation":
                    continue
                if suffix in ("label-drafts", "smart-proposal") and project["task"] not in ("detection", "segmentation"):
                    continue
                if suffix == "prelabel" and project["task"] != "detection":
                    continue
                if suffix in ("ocr-proposals", "rotated-boxes"):
                    continue  # No text-reading or oriented-box projects.
                yield f"/api/v2{base}/photos/{item['id']}/{suffix}"
        for item in get(base + "/snapshots")["items"]:
            yield f"/api/v2{base}/snapshots/{item['id']}"
            yield f"/api/v2{base}/snapshots/{item['id']}/export"
        for item in get(base + "/models")["items"]:
            mid = item["id"]
            for path in templates:
                if "/models/{model_id}/" in path and path.count("{") == 2:
                    yield "/api/v2" + path.format(project_id=project["id"], model_id=mid)
            for photo_item in photos:
                pid = photo_item["id"]
                for size in ("thumbnail", "preview", "original"):
                    yield f"/api/v2{base}/models/{mid}/evidence/photos/{pid}/{size}"
                yield f"/api/v2{base}/models/{mid}/explanations/photos/{pid}"
            for evaluation in get(base + "/models/" + mid + "/evaluations"):
                yield f"/api/v2{base}/models/{mid}/evaluations/{evaluation['id']}/missed"
            yield f"/api/v2{base}/jobs/{mid}"
            yield f"/api/v2{base}/trainings/{mid}/curves"
        for run in get(base + "/inspections")["items"]:
            path = base + "/inspections/" + run["id"]
            for suffix in ("", "/photos", "/results.csv", "/rows", "/archive"):
                yield "/api/v2" + path + suffix
            for row in get(path + "/photos")["items"]:
                for suffix in ("image", "pixels/0/0.png", "view", "view/base.jpg", "view/0/0/0.jpg"):
                    yield f"/api/v2{path}/photos/{row['id']}/{suffix}"
        for suffix in ("/decisions?format=csv", "/decisions?format=jsonl"):
            yield "/api/v2" + base + suffix
    for saved in root.glob("report-*"):
        yield from json.loads(saved.read_text(encoding="utf-8"))


def changes(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in a.keys() | b.keys():
            if k not in a or k not in b:
                yield path + "." + k + ("+" if k in b else "-")
            else:
                yield from changes(a[k], b[k], path + "." + k)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield path + ".length"
        for left, right in zip(a, b):
            yield from changes(left, right, path + "[]")
    elif a != b or type(a) != type(b):
        yield path or "content"


def csv_fields(before, after):
    def rows(blob):
        return list(csv.reader(io.StringIO(blob.decode("utf-8-sig"))))

    left, right = rows(before), rows(after)
    if not left or not right:
        return {"empty export"}
    old, new = left.pop(0), right.pop(0)
    # Never log a data cell. Compare the common columns even if their order changed.
    fields = {column + "-" for column in set(old) - set(new)}
    fields.update(column + "+" for column in set(new) - set(old))
    if new[:len(old)] != old:
        fields.add("published column order")
    if len(left) != len(right):
        fields.add("row count")
    for column in set(old) & set(new):
        a, b = old.index(column), new.index(column)
        if [r[a:a+1] for r in left] != [r[b:b+1] for r in right]:
            fields.add(column)
    return fields or {"CSV layout"}


# Differences measured on the published installation. A new field can be appended;
# a removed or changed field needs an exact route, a name and a reason below.
PROJECT = "/api/v2/projects/*"
MODEL = PROJECT + "/models/*"
RUN = PROJECT + "/inspections/*"
SERVER = "/api/v2/server"
TO_DATE = {
    # Read at the instant of this request.
    "/api/session/me": ".session.absolute_expires_at .session.expires_at .session.now",
    SERVER + "/clock": ".now",
    PROJECT + "/operation-day": ".now",
    PROJECT + "/line-response": ".end .start .incomplete[].start",
    # The time and the number of the question itself, new for every one.
    PROJECT + "/evaluation-sheet-preview": ".selection.end .countedAt .inputs.previewId",
    PROJECT + "/drift": ".generatedAt",   # the "until" time of the page
    SERVER + "/copy-reports": ".items[].checkedAt .items[].unrecordedAt",
    SERVER + "/copy-retention": ".countedAt",
    SERVER + "/upgrade-readiness": ".freeBytes",
    # Backups taken in the rehearsal, their schedule, restore and storage use.
    SERVER + "/admin-summary": (".storage.freeBytes .backup.history.length .backup.lastSuccessAt .backup.nextRunAt "
                                ".backup.lastRestore .backup.schedule"),
    SERVER + "/backups": ".history.length .lastSuccessAt .nextRunAt .lastRestore .schedule",
    SERVER + "/disk-usage": ".freeBytes .backup.finishedAt .backup.schedule .bytes.caches .bytes.models .bytes.runs",
    PROJECT + "/disk-usage": ".freeBytes .bytes.runs .bytes.models",
    # The runtime probe runs again at startup. Counts in the old process start over on return.
    MODEL + "/acceleration": ".inspection.checkedAt .usage.reference-",
}

# A note made at update cannot certify the files measured in an earlier evaluation.
# The stored misses must still agree on the other four surfaces. Only the release
# gate clears facts. It explains the hold and invalidates the old approval.
POLICY = (".validationPolicy.passCriterion.approvalRevision .validationPolicy.passCriterion.facts "
          ".validationPolicy.passCriterion.reason .validationPolicy.releaseRevision .validationPolicy.reason")
UPDATED = {
    "/api/v2/home": ".items[].passCriterion.facts",
    "/api/v2/projects": " ".join(".items[]" + field for field in POLICY.split()),
    PROJECT: POLICY,
    PROJECT + "/review/settings": POLICY,
    PROJECT + "/operations-status": (".passCriterion.approvalRevision .passCriterion.exceptionEnabled "
                                    ".passCriterion.facts .passCriterion.reason .passCriterionRevision"),
    # Region information belongs to the recorded input. Validation scores are now replayed separately.
    MODEL + "/designation-preview": (".candidateTraining.validationMissed .passCriterion.approvalRevision "
                                    ".passCriterion.facts .passCriterion.reason .passCriterion.regionEvaluation- "
                                    ".passCriterion.regionHold- .passCriterion.regionRevision-"),
    MODEL + "/routing-forecast": ".defectPhotosToAdd .fastest.length .holdReason",  # recommendations after the hold
    # Earlier acceleration approvals do not activate a runtime. The page reports session reuse instead.
    MODEL + "/acceleration": ".applied- .usage- .lastFallback-",
    # The catalogue now includes additional recipes. A restore uses a different data folder.
    SERVER + "/pretrained": ".items.length",
    SERVER + "/inspection-folders": ".orderRevision",  # now includes folder permissions
    PROJECT + "/training/catalogue": ".models[].defaults.epochs .models[].typicalUse",
    PROJECT + "/training/estimate": ".basis .estimatedSeconds .trainingDevice",  # next training, new default recipe
    # An additional alert for a 30-day certificate or for a receiver excluded from the backup.
    SERVER + "/admin-summary": ".alerts.affectedProjects.length .alerts.heldAlerts .alerts.projectsWithIssues",
    # Old grids are opened on demand. Check the map itself below.
    RUN + "/photos": ".items[].heatmapLabel- .items[].heatmapUrl-",
    RUN + "/rows": ".items[].heatmapLabel- .items[].heatmapUrl-",
    MODEL + "/results": (".explanationPhotos[].heatmapUrl- .operatingEvidence.passCriterion.approvalRevision "
                         ".operatingEvidence.passCriterion.facts .operatingEvidence.passCriterion.reason "
                         ".operatingEvidence.reason .validationPolicy.reason"),
    MODEL + "/explanations/photos/*": "HTTP_404->200 bytes",  # JPEG or 404 -> map descriptor with availability
    # Only derived previews use full colour JPEG. The original and lossless tiles must still match.
    **{route: "bytes" for route in (
        PROJECT + "/photos/*/preview", PROJECT + "/photos/*/region-preview.jpg", MODEL + "/evidence/photos/*/preview",
        RUN + "/photos/*/image", RUN + "/photos/*/view/0/0/0.jpg", RUN + "/photos/*/view/base.jpg")},
}


def expected(group):
    allowed = set(TO_DATE.get(group, "").split())
    if step in CLOSED:
        allowed.update(UPDATED.get(group, "").split())
    if step.startswith("restore-"):
        if group == SERVER + "/pretrained":
            allowed.add(".installDir")
        if group == PROJECT + "/decision-webhook":
            # The address and its credentials are never in a backup.
            allowed.update(".configuredBy .enabled .pendingCount .url".split())
    return allowed


def held_without_proof(left, right):
    """Only a release gate can set its old figures aside, with a hold and a reason."""
    if isinstance(left, list) and isinstance(right, list):
        return all(held_without_proof(a, b) for a, b in zip(left, right))
    if not (isinstance(left, dict) and isinstance(right, dict)):
        return True
    old, new = left.get("passCriterion") or {}, right.get("passCriterion") or {}
    if old.get("facts") and new.get("facts") is None:
        certified = new.get("certification") or {}
        if new.get("rule") != "held" or certified.get("met") is not False or not certified.get("notice"):
            return False
    return all(held_without_proof(left[key], right[key]) for key in ("items", "validationPolicy", "operatingEvidence")
               if key in left and key in right)


def sampled_rejects(left, right):
    """The forecast without what the sample of the rejects moved. The published release sent no reject of a held model
    without a pass line to a person. Since 2026-12-29 a share of them goes (reject_samples), so the photos for a person and
    their range move, by that share alone. Any other difference stays in the answer."""
    a, b, x, y = (answer.get(key) or {} for key in ("evaluation", "daily") for answer in (left, right))
    counts = ("photos", "passed", "rejected", "review", "good", "goodRejected")
    moved = ("rejectSample", "toPerson", "personShare", "personShareLow", "personShareHigh")
    loads = ("toPerson", "toPersonLow", "toPersonHigh")
    if (not (a and b and x and y and left["held"] and right["held"]) or a["rejectSample"] or not a["photos"]
            or left["auditPercent"] != right["auditPercent"] or any(a[key] != b[key] for key in counts)
            or x["photos"] != y["photos"] or None in (a["personShareLow"], b["personShareLow"])):
        return right
    total, drawn, low, high = a["photos"], b["rejectSample"], b["personShareLow"], b["personShareHigh"]
    if a["rejected"]:   # drawn photo by photo
        ends = drawn == int(drawn) and low >= a["personShareLow"] and high >= a["personShareHigh"]
    else:   # none to draw from: only the range of what a line would send, at the project's share
        rate = right["auditPercent"] / 100
        ends = all(abs(rate + (1 - rate) * before - after) < 1e-9
                   for before, after in ((a["personShareLow"], low), (a["personShareHigh"], high)))
    if not (ends and 0 <= drawn <= a["rejected"] and abs(b["personShare"] - (a["review"] + drawn) / total) < 1e-9
            and [b["toPerson"], *(y[key] for key in loads)] ==
            [a["review"] + drawn, *(round(y["photos"] * share) for share in (b["personShare"], low, high))]):
        return right
    return dict(right, evaluation=dict(b, **{key: a[key] for key in moved}), daily=dict(y, **{key: x[key] for key in loads}))


# Where a restore may say something else than the update of the same backup said. Everything else has to be equal,
# also where it would agree with the published answer again (customer-life-2026-12-30.md).
AGAIN = {
    # The restored data folder is new: its backups, the folder permissions it was given and the first start of its own.
    SERVER + "/admin-summary": ".backup.files .backup.lastArchive .backup.lastArchiveSha256",
    SERVER + "/backups": ".files .lastArchive .lastArchiveSha256",
    SERVER + "/pretrained": ".installDir",
    SERVER + "/inspection-folders": ".orderRevision",
    PROJECT + "/operations-status": ".legacyHistoryHeld.at .passCopyIssues.items[].at .passesChanged[].at",
    MODEL + "/results": ".evaluationFiles.notedAt",
    MODEL + "/designation-preview": ".candidateEvaluationFiles.notedAt",
    # Measured again after every start.
    MODEL + "/acceleration": ".sessionReuse",
}


def listed(url, blob):
    """The lines of a file as an answer with items."""
    text = blob.decode("utf-8-sig")
    if url.endswith("jsonl"):
        return dict(items=[json.loads(line) for line in text.splitlines()])
    return dict(items=list(csv.DictReader(io.StringIO(text, newline=""))))


def written(url, blob, answer):
    """These lines in the layout of the file ``blob``."""
    out = io.StringIO(newline="")
    if url.endswith("jsonl"):
        out.writelines(json.dumps(item) + "\n" for item in answer["items"])
    else:
        columns = next(csv.reader(io.StringIO(blob.decode("utf-8-sig"), newline="")))
        lines = csv.DictWriter(out, columns)
        lines.writeheader()
        lines.writerows(answer["items"])
    return out.getvalue().encode()


def differences(url, before, after):
    """The places where two answers of one route differ."""
    if before == after:
        return set()
    if before.startswith(b"PK") and after.startswith(b"PK"):
        return set() if entries(before) == entries(after) else {"contents"}
    if url.endswith((".csv", "format=csv")):
        return csv_fields(before, after)
    try:
        return set(changes(json.loads(before), json.loads(after)))
    except (ValueError, UnicodeError):
        return {"bytes"}


def entries(blob):
    """zip timestamps change on every download. Compare all member names and contents."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return sorted((f.filename, hashlib.sha256(z.read(f)).digest()) for f in z.infolist())


def clock():
    return datetime.now(timezone.utc)


def over_midnight(group, left, right):
    """The earlier answer, as it reads on a later day. The day reports show the last 7 and 30 days up to today, so after
    midnight their first days leave and new ones without a photo follow. That is all that a change of the day does: every
    photo stays under its day with its numbers. The later answer has to end today, by its own zone and the clock of this
    machine, and no photo may have been on a day that leaves. Otherwise the answer stays as it was, and differs."""
    if group not in (PROJECT + "/drift", PROJECT + "/operation-trends") or not (left.get("days") and right.get("days")):
        return left
    first, last = (date.fromisoformat(answer["days"][-1]["day"]) for answer in (left, right))
    moved, zone = (last - first).days, ZoneInfo(right.get("timeZone") or "UTC")   # the published /drift counts days in UTC
    gone = left["days"][:moved]
    if (not 0 < moved < len(left["days"]) or any(day.get("total") or day.get("volume") for day in gone)
            or last not in {(clock() - timedelta(minutes=ago)).astimezone(zone).date() for ago in (0, 10)}):
        return left
    out = dict(left, days=left["days"][moved:] + [dict(gone[0], day=str(first + timedelta(days=n + 1))) for n in range(moved)])
    return out | {key: str(date.fromisoformat(left[key]) + timedelta(days=moved)) for key in ("start", "end") if key in left}


def between(url, updated, restored):
    """The answer after the update, as it has to read once two things have happened that are in no backup:
    1. The operator took the one copy out of the pass folder that the update had reported (``set_aside_unlisted_pass``).
    2. The restored server has no address of the receiver any more. It keeps the notices and asks for the address."""
    answer, base = json.loads(updated), (root / "base").read_text(encoding="utf-8")
    project, new = base.rpartition("/")[2], json.loads(restored)
    moved, lost = (root / "operator-move").exists(), (published(base + "/decision-webhook") or {}).get("enabled")
    if url == f"/api/v2{base}/operations-status":
        issues = answer.get("passCopyIssues") or {}
        if moved and issues.get("unlisted") == len(issues["items"]) == 1:
            answer["passCopyIssues"] = None
        if lost and (new.get("receiverReentry") or {}).get("message"):
            answer["receiverReentry"] = new["receiverReentry"]
    elif url == SERVER + "/admin-summary":
        alerts, named = answer["alerts"], answer["alerts"]["projectIdsByAlert"]
        if moved and alerts["copyNotices"] == 1 and named.get("copyNotices") == [project]:
            alerts["copyNotices"] = 0
            del named["copyNotices"]
        if lost and alerts["heldAlerts"] == 0 and (held := new["alerts"]["heldAlerts"]):
            alerts["heldAlerts"], named["heldAlerts"] = held, [project]
        concerned = {one["id"]: one for one in (*alerts["affectedProjects"], *new["alerts"]["affectedProjects"])}
        alerts["affectedProjects"] = [concerned[id] for id in sorted({id for ids in named.values() for id in ids}) if id in concerned]
        alerts["projectsWithIssues"] = len(alerts["affectedProjects"])
        new["alerts"]["affectedProjects"].sort(key=lambda one: one["id"])
    elif url == f"/api/v2{base}/decision-webhook":
        answer["reentryRequired"] = bool(lost)
        for one in (answer, new):   # the notice of the certificate that this server just started with
            one["attempts"] = [item for item in one["attempts"] if item["type"] != "certificate_ending"]
    return json.dumps(answer).encode(), json.dumps(new).encode()


def unlike_the_update(group, url, updated, restored):
    if group in (PROJECT + "/operations-status", PROJECT + "/decision-webhook", SERVER + "/admin-summary"):
        updated, restored = between(url, updated, restored)
    if group in (PROJECT + "/drift", PROJECT + "/operation-trends"):
        updated = json.dumps(over_midnight(group, json.loads(updated), json.loads(restored))).encode()
    allowed = {*TO_DATE.get(group, "").split(), *AGAIN.get(group, "").split()}
    if group == PROJECT + "/decision-webhook":
        allowed |= expected(group)   # its address is in no backup
    return {place for place in differences(url, updated, restored)
            if not any(place.rstrip("+-") == one or place.startswith((one + ".", one + "[")) for one in allowed)}


NOT_SHOWN = "automatic_pass_not_offered"
LINE_MISSING = "no_training_pass_cutoff"   # what the published version said of a model without a pass line
CLOSED = ("compare", "restore-1", "restore-2")
HOME = "/api/v2/home"
RULED = ("/api/v2/projects", PROJECT, PROJECT + "/review/settings", MODEL + "/results", MODEL + "/routing-forecast",
         MODEL + "/evaluation-charts", PROJECT + "/operations-status", HOME, MODEL + "/designation-preview",
         MODEL + "/calibration", PROJECT + "/training/catalogue", PROJECT + "/inspections", RUN, RUN + "/photos", RUN + "/rows",
         RUN + "/results.csv", PROJECT + "/decisions", PROJECT + "/decision-search", PROJECT + "/decision-summary",
         PROJECT + "/drift", PROJECT + "/operation-trends", PROJECT + "/review")
# A pass that the published version gave without a person. It kept no digest of the model file with the photo, so this
# release cannot tell that the operating model judged it (pass_stops.CONDITIONS), and a person decides.
STOP = dict(code="model_files_unconfirmed",
            message="운영 모델의 파일이 이 사진을 판정한 파일과 같은지 확인되지 않아 사람이 판정을 확인합니다.")
# Such a pass that a person had rejected before and then took the reject back: the published history does not say which verdict
# was taken back, so the photo is decided again by a person (verdicts.LEGACY_HELD).
UNDONE = dict(code="legacy_history",
              message="이전 버전의 판정 기록으로는 되돌린 판정을 알 수 없어 합격으로 두지 않습니다. 사람이 다시 판정해야 합니다.")
# What the model said of a photo of the random sample is not told before a person decided it (inspection.hide_samples).
HIDDEN = [("confidence",), ("defectScore",), ("heldModelGood",), ("prediction",), ("sampleOf",),
          *(("fieldAssignment", key) for key in ("photoScore", "rejected", "wouldPass"))]
YIELD_WIDTH = .05   # review_counts.YIELD_WIDTH: no yield while more pass candidates wait
DIGEST = re.compile("[0-9a-f]{64}")


ABSENT = "no such place"


def published(path):
    """An answer of the published version, as it was saved. None: there is none."""
    folder = root / "before"
    urls = json.loads((folder / "urls").read_text(encoding="utf-8"))
    if "/api/v2" + path not in urls:
        return None
    i = urls.index("/api/v2" + path)
    if (folder / f"{i}.status").read_text(encoding="utf-8") != "200":
        return None
    return json.loads((folder / str(i)).read_text(encoding="utf-8"))


class Evaluation:
    """What the published version knew of each validation photo of a model: whether it is a defect, what the model called it
    and how sure it was. The figures that this release gives are counted here again from these photos, not from each other."""

    def __init__(self, project, model):
        chart = (published(f"/projects/{project}/models/{model}/evaluation-charts") or {}).get("preview") or {}
        self.normal, self.photos = chart.get("normalLabels"), chart.get("photos")
        self.ordinary = .6   # the product's own ordinary decision: nobody sets another one on this journey
        self.reject = chart.get("currentDefectThreshold")
        self.points = [point["threshold"] for point in chart.get("sweep") or []]

    def __bool__(self):
        return bool(self.photos and self.normal and self.reject is not None)

    def missed(self, threshold):
        """Defects that the model called good, at least so sure."""
        return sum(p["defective"] and p["predicted"] in self.normal and p["score"] >= threshold for p in self.photos)

    def counts(self, threshold, *, held=False, called=False):
        """verdict.validation_counts. ``held``: no photo passes. ``called``: every defect that was called good is missed."""
        out = dict.fromkeys(("total", "good", "defects", "missed", "rejected", "review", "reviewGood", "reviewDefect"), 0)
        for photo in self.photos:
            bad, passes = photo["defective"], photo["predicted"] in self.normal
            sure = photo["score"] >= (threshold if passes else self.reject)
            out["total"] += 1
            out["defects" if bad else "good"] += 1
            if passes and bad and (called or sure and not held):
                out["missed"] += 1
            elif not passes and sure:
                out["rejected"] += not bad
            elif not (passes and sure and not held):
                out["review"] += 1
                out["reviewDefect" if bad else "reviewGood"] += 1
        return out


class Records:
    """The photos that a project had inspected before the update, and which of them the published version passed without a
    person. Each of these is a re-check now, and every number of the project moves by exactly these photos."""

    def __init__(self, project):
        self.runs = (published(f"/projects/{project}/inspections") or {}).get("items", [])
        self.rows = {run["id"]: (published(f"/projects/{project}/inspections/{run['id']}/photos") or {}).get("items", [])
                     for run in self.runs}
        # A page shows 100 photos. Of an inspection with more nothing can be told, unless each of them is a reject.
        self.complete = all(len(self.rows[run["id"]]) == run["processed"] or run["counts"] == dict(NG=run["processed"])
                            for run in self.runs)
        trends = published(f"/projects/{project}/operation-trends") or {}
        self.zone = ZoneInfo(trends.get("timeZone") or "UTC")
        self.model = trends.get("activeModelId")

    def held(self, run=None, day=None):
        """The passes without a person: (inspection, photo)."""
        return [(one, row) for one, row in self.photos(run, day) if alone(row)]

    def undone(self, run=None):
        return [(one, row) for one, row in self.held(run) if taken_back(row)]

    def candidates(self, day=None):
        """Called good by the model and not decided: the passes above and what the published version held already. A photo
        with a history that cannot be read waits for another reason."""
        return [row for _, row in self.photos(None, day)
                if alone(row) and not taken_back(row) or row.get("heldModelGood") and not row["decision"]]

    def now(self, run):
        """What waits in an inspection since the update, and its state: ``needs_review`` while a history is to be decided."""
        held, undone = len(self.held(run["id"])), len(self.undone(run["id"]))
        return dict(reviewCount=run["reviewCount"] + held, needsReviewCount=run["needsReviewCount"] + undone,
                    state="needs_review" if undone and run["state"] == "completed" else run["state"])

    def photos(self, run=None, day=None):
        return [(one, row) for one in self.runs if run in (None, one["id"]) for row in self.rows[one["id"]]
                if day is None or str(self.time(one, row).astimezone(self.zone).date()) == day]

    @staticmethod
    def time(run, row):
        at = (row.get("fieldAssignment") or {}).get("assignedAt")
        return datetime.fromtimestamp(at, timezone.utc) if at is not None else datetime.fromisoformat(run["createdAt"])


def alone(row):
    return row["verdict"] == "OK" and not row["decision"]


def taken_back(row):
    return bool(row["decisionRevision"])


def counted(counts, held, place, says):
    """``counts`` of an inspection by verdict: a verdict without a photo is not listed."""
    if held:
        says[*place, "OK"] = counts["OK"] - held or ABSENT
        says[*place, "REVIEW"] = counts.get("REVIEW", 0) + held


def interval95(k, n):
    """calibration.interval95 without scipy: the exact two-sided 95% interval of a binomial share."""
    def tail(p, low, high):
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(low, high + 1))

    def solve(grows):
        a, b = 0., 1.
        for _ in range(60):
            a, b = ((a + b) / 2, b) if grows((a + b) / 2) else (a, (a + b) / 2)
        return a
    return (0. if k == 0 else solve(lambda p: tail(p, k, n) < .025),
            1. if k == n else solve(lambda p: tail(p, 0, k) > .025))


def pass_rule_says(old, place=()):
    """The stored evaluation opens no pass in this release (designation: rule ``held``)."""
    criterion = (old.get("passCriterion") or {})
    return {(*place, "passCriterion", "rule"): "held"} if criterion.get("rule") == "stored_evaluation" else {}


def home_says(left):
    says = {}
    for i, item in enumerate(left["items"]):
        place = ("items", i)
        says |= pass_rule_says(item, place)
        if item.get("automaticPassHeld") is False:
            says |= {(*place, "automaticPassHeld"): True, (*place, "passAuthority"): None}
            if (item.get("latestFieldNotice") or {}).get("type") == "field_gate_opened":
                says[*place, "latestFieldNotice"] = None   # an opening of the version before, beside the hold of this one
        records = Records(item["projectId"])
        if not records.complete:
            return None
        if not (held := len(records.held())):
            continue
        now, undone = {run["id"]: records.now(run) for run in records.runs}, len(records.undone())
        says |= {(*place, "awaitingReviewCount"): item["awaitingReviewCount"] + held,
                 (*place, "needsReviewCount"): item["needsReviewCount"] + undone,
                 (*place, "reviewCount"): item["reviewCount"] + held - undone,
                 **{(*place, "latestRun", key): now[item["latestRun"]["id"]][key] for key in ("reviewCount", "state")}}
        # home_summary.review_queue: the newest inspection with something to decide, a trial after the others.
        newest = sorted(records.runs, key=lambda run: (run["createdAt"], run["id"]), reverse=True)
        first = min((run for run in newest if now[run["id"]]["reviewCount"]), key=lambda run: bool(run.get("trial")))
        says |= {(*place, "stage"): "inspection", (*place, "nextAction"): "review_inspection", (*place, "reviewRunId"): first["id"],
                 (*place, "reviewRun"): {key: now[first["id"]][key] if key in ("reviewCount", "state")
                                         else bool(first.get(key)) if key == "trial" else first[key] for key in item["latestRun"]}}
    return says


def photo_says(row, place):
    if alone(row) and taken_back(row):
        return {(*place, "verdict"): "REVIEW", (*place, "reasonCode"): "changed_evidence", (*place, "reasonMessage"): UNDONE["message"],
                (*place, "returnedFor"): UNDONE["code"], (*place, "recordedVerdict"): "OK", (*place, "needsReview"): True}
    if alone(row):
        return {(*place, "verdict"): "REVIEW", (*place, "reasonCode"): STOP["code"], (*place, "reasonMessage"): STOP["message"],
                (*place, "recordedVerdict"): "OK", (*place, "handoutStop"): STOP}
    if row.get("reasonCode") == "audit_sample" and not row["decision"]:
        return {**{(*place, *key): ABSENT for key in HIDDEN if at(row, key) is not ABSENT},
                (*place, "overlayPreviewUrl"): row["previewUrl"]}
    return {}


def decision_says(row, place, undone=()):
    """A line of the decision ledger, as it is told in lists and in files. ``undone``: the photos of this inspection, by
    number, with a reject that was taken back. The published list of all decisions does not say so: there it is refused."""
    if "판정" in row:
        if (row["판정"], row["사유"]) != ("합격", "모델이 합격으로 판정했습니다."):
            return {}
        said = {"판정": "재검", "사유": STOP["message"], "사유 상세": STOP["message"], "당시 판정": "합격",
                "지금 합격으로 내보내지 않는 이유": STOP["message"]}
    elif "현재 판정" in row:
        if row["현재 판정"] != "합격" or row["수정 판정"]:
            return {}
        back = row["번호"] in undone
        said = {"자동 판정": "재검", "현재 판정": "재검", "재검토 사유": (UNDONE if back else STOP)["message"], "당시 판정": "합격",
                "지금 합격으로 내보내지 않는 이유": "" if back else STOP["message"]}
    elif row["verdict"] != "합격" or row["reasons"] != ["OK"]:
        return {}
    else:
        said = dict(verdict="재검", reasons=[STOP["code"]], reasonDetails=[STOP], recordedVerdict="합격", handoutStop=STOP)
    return {(*place, key): value for key, value in said.items()}


def yields(passed, failed, candidates):
    """review_counts.rates"""
    base = passed + failed + candidates
    told = passed + failed > 0 and candidates <= base * YIELD_WIDTH
    return dict(candidates=candidates, yieldRate=passed / base if told else None,
                yieldHigh=(passed + candidates) / base if told else None)


def days_say(group, left, records):
    """The numbers of a day and of a period. What a photo was when it was inspected stays: reviewRate and routed."""
    says = {}
    if group == PROJECT + "/operation-trends":
        for place, row in [(("days", i), day) for i, day in enumerate(left["days"])] + [(("totals",), left["totals"])]:
            held, waiting = len(records.held(day=row.get("day"))), len(records.candidates(row.get("day")))
            says |= {(*place, "passed"): row["passed"] - held, (*place, "pending"): row["pending"] + held}
            says |= {(*place, key): value for key, value in yields(row["passed"] - held, row["failed"], waiting).items()}
        return says
    for i, day in enumerate(left["days"]):
        held = len(records.held(day=day["day"]))
        if held:
            says[("days", i, "verdictMix", "합격")] = day["verdictMix"]["합격"] - held or ABSENT
            says[("days", i, "verdictMix", "재검")] = day["verdictMix"].get("재검", 0) + held
        # A share of re-checks that only the hold of the passes makes says nothing about the model (drift_days.summarize).
        judged = bool(held or not records.candidates(day["day"]))
        says["days", i, "reviewJudged"] = judged
        if not judged:
            alerts = [alert for alert in day["alerts"] if alert["metric"] != "reviewRate"]
            says |= {("days", i, "alerts"): alerts, ("days", i, "status"): "alert" if alerts else "unknown"}
    return says


def queue_says(left, right, records):
    """The work of a person: each held photo is one more entry, and nothing else is."""
    held = {f"{kind}/{run['id']}-{row['id']}": dict(kind=kind, photoId=str(row["id"]), photoName=row["name"], run=run["id"],
                                                    runDisplayName=run["displayName"], **why)
            for run, row in records.held()
            for kind, why in [("blocked", dict(reason=UNDONE["code"])) if taken_back(row) else ("inspection", {})]}
    if not held:
        return {}
    old = {item["id"] for item in left["items"]}
    new = {item["id"]: item for item in right["items"] if item["id"] not in old}
    kinds = Counter(item["kind"] for item in held.values())
    says = {("counts", kind): left["counts"].get(kind, 0) + number for kind, number in kinds.items()}
    if (new.keys() == held.keys() and [item for item in right["items"] if item["id"] in old] == left["items"]
            and len(right["items"]) == len(old) + len(held)
            and all(item.get(key) == value for id, item in new.items() for key, value in held[id].items())):
        return says | {("items",): right["items"]}
    return says | {("items",): "the photos passed before the update"}


def workload_says(left, right, policy, calibration):
    """What the forecast counts when a model that passed photos without a person passes none any more."""
    says, photos = {("held",): True, ("field", "met"): False}, left.get("evaluation")
    if photos:
        passed, missed = photos["passed"], left["stored"]["missed"]
        review, drawn = photos["review"] + passed, at(right, ("evaluation", "rejectSample"))
        if not (isinstance(drawn, (int, float)) and drawn == int(drawn) and 0 <= drawn <= photos["rejected"]):
            return None   # drawn photo by photo: a whole number of the rejects
        low, high = interval95(review + int(drawn), photos["photos"])
        said = dict(passed=0, review=review, reviewGood=photos["reviewGood"] + passed - missed,
                    reviewDefects=photos["reviewDefects"] + missed, rejectSample=drawn, toPerson=review + drawn,
                    personShare=(review + drawn) / photos["photos"], personShareLow=low, personShareHigh=high)
        says |= {("evaluation", key): value for key, value in said.items()}
        if left.get("daily"):
            says |= {("daily", key): round(left["daily"]["photos"] * share)
                     for key, share in dict(toPerson=said["personShare"], toPersonLow=low, toPersonHigh=high).items()}
    if left.get("fieldBatch"):   # the published version told this figure as well, beside the opened one
        before = calibration["before"]["held"]
        says |= {("fieldBatch", key): before[key] for key in left["fieldBatch"]}
    return says


def catalogue_says(left, right):
    """The recipes of this release where weights are installed: the feature classifier is the default for any number of
    names, and a network that can start from an installed file is offered that way first."""
    if not any(model["model"] == "frozen_resnet18" and model["engineAvailable"] for model in left["models"]):
        return {}
    says = {("default",): "frozen_resnet18"}
    for i, model in enumerate(left["models"]):
        if model["defaults"].get("inputSize") == 256:
            says["models", i, "defaults", "inputSize"] = 224
        if model["pretrainedChoices"] == [False] and at(right, ("models", i, "pretrainedChoices")) != [False]:
            says |= {("models", i, "pretrainedChoices"): [False, True], ("models", i, "defaults", "pretrained"): True}
    return says


def policy_says(old, evaluation):
    """{place: value} of a model's policy in this release, from the published policy and the validation photos."""
    a = old["counts"]
    # Counted with the hold of the validation photos themselves, also after people had proved the model in the field.
    held = bool((old.get("fieldConfig") or {}).get("baseReason") or old["reason"])
    if not evaluation or evaluation.counts(old["effectiveThreshold"], held=held) != a:
        return None   # nothing can be told from other photos than these
    says = {("additionalZeroMissDefectsNeeded",): None, ("notShown",): NOT_SHOWN, ("heldCounts",): a}
    if old["reason"] == LINE_MISSING:
        says |= {("noPassLine",): True, ("ordinaryThreshold",): evaluation.ordinary, ("independentMisses",): None,
                 ("missRateUpper95",): None, ("counts",): evaluation.counts(evaluation.ordinary, called=True)}
    else:   # what the model says of the photos before any of them is held
        says["counts",] = evaluation.counts(old["effectiveThreshold"])
    says |= pass_rule_says(old)
    if old.get("reviewAllNormal") is False:   # people had proved the model in the field: no proof opens a pass here
        says |= {("reviewAllNormal",): True, ("verified",): False}
        says |= {("fieldConfig", key): ABSENT for key in ("managerException", "override")
                 if (old.get("fieldConfig") or {}).get(key, 0) is None}
    return says


def release_says(group, url, left, right):
    """{place: value}: what this release has to say in the place of the published answer, whatever it does say. None: it
    cannot be told. Each rule with its reason in customer-life-2026-12-30.md.

    1. A model without a pass line: a defect that it called good is missed, however the photo was routed
       (verdict.called_good_counts), and no miss of independent defects was measured (classification_gate.policy).
    2. No automatic pass: what is still missing for one is not said (routing_forecast.told), nor what one would open
       (evaluation_charts.charts).
    3. No line of a plant: no key waits for a photo (operations_status.line_sources). The keys are compared at /inference-keys.
    4. A photo that the published version passed without a person is a re-check, told as such with its reason and with the
       verdict of its day beside it (held_now, design-release-locks 3.3). Every count moves by these photos and by no other.
    5. A person who had automatic pass sees that it is held, and the work that this makes (routing_forecast, home_summary).
    """
    if group == HOME:
        return home_says(left)
    if group == PROJECT + "/operations-status":
        return {("lineKeys",): [], **pass_rule_says(left)}
    if group == "/api/v2/projects":
        says = {}
        for i, item in enumerate(left["items"]):
            if item.get("validationPolicy"):
                own = policy_says(item["validationPolicy"], evaluated(item["id"]))
                if own is None:
                    return None
                says |= {("items", i, "validationPolicy", *place): value for place, value in own.items()}
        return says
    project, _, rest = url.removeprefix("/api/v2/projects/").partition("/")
    model = rest.split("/")[1] if rest.startswith("models/") else None
    if group in (RUN + "/photos", RUN + "/rows"):
        return {place: value for i, row in enumerate(left["items"]) for place, value in photo_says(row, ("items", i)).items()}
    if group in (PROJECT + "/decisions", PROJECT + "/decision-search", RUN + "/results.csv"):
        run = rest.split("/")[1] if group == RUN + "/results.csv" else None
        undone = {str(row["id"]) for _, row in Records(project).undone(run)} if run else ()
        return {place: value for i, row in enumerate(left["items"])
                for place, value in decision_says(row, ("items", i), undone).items()}
    if group == PROJECT + "/training/catalogue":
        return catalogue_says(left, right)
    if group == MODEL + "/designation-preview":
        return pass_rule_says(left)
    if group == MODEL + "/calibration":
        says = {("after", "held", key): None for key in ("personShareLow", "personShareHigh") if left.get("after")}
        # A range for a rule that was fitted to these same photos would promise too much (calibration.py:788).
        if left.get("held") is not False:
            return says
        return says | {("held",): True, ("notShown",): NOT_SHOWN, ("previewRevision",): DIGEST,
                **{(when, "opened"): None for when in ("before", "after") if left.get(when)}}
    if group in (RUN, *(PROJECT + name for name in ("/inspections", "/review", "/decision-summary", "/drift", "/operation-trends"))):
        records = Records(project)
        if not records.complete:
            return None
        if group == RUN:
            says = {(key,): value for key, value in records.now(left).items()}
            counted(left["counts"], len(records.held(left["id"])), ("counts",), says)
            return says
        if group == PROJECT + "/inspections":
            says = {}
            for i, run in enumerate(left["items"]):
                counted(run["counts"], len(records.held(run["id"])), ("items", i, "counts"), says)
                says |= {("items", i, key): value for key, value in records.now(run).items()}
            return says
        if group == PROJECT + "/review":
            return queue_says(left, right, records)
        if group == PROJECT + "/decision-summary":
            start, end = (datetime.fromisoformat(time) for time in re.findall(r"(?:start|end)=([^&]+)", url))
            held = sum(start <= records.time(*photo) < end for photo in records.held())
            return {("passed",): left["passed"] - held, ("waiting",): left["waiting"] + held}
        return days_say(group, left, records)
    evaluation = evaluated(project, model)
    policy = left.get("validationPolicy")
    if group == MODEL + "/routing-forecast":
        policy = (published(f"/projects/{project}/models/{model}/results") or {}).get("validationPolicy")
        says = {("notShown",): NOT_SHOWN}
        if left.get("stored"):
            says |= {("stored", "minimum"): None, ("stored", "needed"): None}
        if left.get("field"):
            says |= {("field",): None} if (policy or {}).get("reason") == LINE_MISSING else {("field", "needed"): None}
        if left["held"] is False:
            load = workload_says(left, right, policy, published(f"/projects/{project}/models/{model}/calibration"))
            return load and says | load
        return says
    if group == MODEL + "/evaluation-charts":
        if not left.get("preview"):
            return {}
        if not evaluation:
            return None
        policy = (published(f"/projects/{project}/models/{model}/results") or {}).get("validationPolicy") or {}
        without = policy.get("reason") == LINE_MISSING
        says = {("preview", "notShown"): NOT_SHOWN,
                **({("preview", "automaticPassHeld"): True} if left["preview"].get("automaticPassHeld") is False else {}),
                ("preview", "currentThreshold"): evaluation.ordinary if without else left["preview"]["currentThreshold"]}
        for i, threshold in enumerate(evaluation.points):
            at = ("preview", "sweep", i)
            says[*at, "opened"] = None
            says[*at, "passCandidateDefects"] = evaluation.missed(0 if without and threshold == evaluation.ordinary else threshold)
        return says
    if not policy:
        return {}
    own = policy_says(policy, evaluation)
    if own is None:
        return None
    says = {("validationPolicy", *place): value for place, value in own.items()}
    if left.get("operatingEvidence"):
        says |= pass_rule_says(left["operatingEvidence"], ("operatingEvidence",))
        if left["operatingEvidence"]["status"] == "open":
            says |= {("operatingEvidence", "status"): "held", ("operatingEvidence", "verified"): False,
                     ("operatingEvidence", "reason"): re.compile("[a-z_]+")}
        says |= {("operatingEvidence", "additionalZeroMissDefectsNeeded"): None, ("operatingEvidence", "notShown"): NOT_SHOWN}
        if policy["reason"] == LINE_MISSING:
            says |= {("operatingEvidence", key): None for key in ("independentMisses", "validationMisses", "caught")}
    return says


def evaluated(project, model=None):
    return Evaluation(project, model or (published(f"/projects/{project}") or {}).get("activeModelId"))


def closed_release(group, url, left, right):
    """The answer without what this release says differently of the published data, and the places where it does not say it.

    What this release has to say is asked of every answer, also of one that agrees with the published version. Only an answer
    that says all of it is let through, and only in these places."""
    says = release_says(group, url, left, right)
    if says is None:
        return right, {".the photos behind it unknown"}
    wrong = {spelt(place) + rest for place, value in says.items() for rest in unequal(value, at(right, place))}
    if wrong:
        return right, wrong
    if group == PROJECT + "/operations-status" and left["lineKeys"] and (get("/capabilities").get("line") or {}).get("offered") is not False:
        return right, set()   # the keys are missed where the line is offered
    right = json.loads(json.dumps(right))
    for place in says:
        if (old := at(left, place)) is not ABSENT:
            at(right, place[:-1])[place[-1]] = old
    return right, set()


def unequal(value, found):
    if isinstance(value, re.Pattern):
        return () if isinstance(found, str) and value.fullmatch(found) else ("",)
    if isinstance(value, float) and isinstance(found, (int, float)):
        return () if math.isclose(value, found, rel_tol=1e-9, abs_tol=1e-12) else ("",)
    return ("" if rest == "content" else rest for rest in changes(value, found))


def at(answer, place):
    for key in place:
        try:
            answer = answer[key]
        except (KeyError, IndexError, TypeError):
            return ABSENT
    return answer


def spelt(place):
    return "".join("[]" if isinstance(key, int) else "." + key for key in place)


def explained(group, before, after):
    """The published version refused the place of a decision for this kind of model. Now it is told, or why there is none."""
    if group != MODEL + "/explanations/photos/*" or step not in CLOSED:
        return False
    old, new = json.loads(before), json.loads(after)
    return old.get("code") == "explanation_unavailable" and bool(new["mapUrl"] if new.get("available") else new.get("reasonCode"))


def same_labels(before, after):
    """Only extra provenance fields in the two manifests. Never ignore an annotation or a removed photo."""
    with zipfile.ZipFile(io.BytesIO(before)) as a, zipfile.ZipFile(io.BytesIO(after)) as b:
        if sorted(a.namelist()) != sorted(b.namelist()):
            return False
        for name in a.namelist():
            if a.read(name) == b.read(name):
                continue
            if name not in ("photos.json", "annotations.json"):
                return False
            if any(not key.endswith("+") for key in changes(json.loads(a.read(name)), json.loads(b.read(name)))):
                return False
    return True


def snapshot(name, save):
    folder = root / name
    target = folder if save else root / step
    target.mkdir(exist_ok=True)
    manifest = folder / "urls"
    if save:
        manifest.write_text(json.dumps(sorted(set(routes()))), encoding="utf-8")
    urls = json.loads(manifest.read_text(encoding="utf-8"))
    projects = {"/api/v2/projects/" + p["id"]: p["name"].split()[-2] for p in get("/projects")["items"]}
    stats, diffs, closed = Counter(), {}, {}
    differing, changed_status = 0, 0
    for i, url in enumerate(urls):
        method = projects.get(url.rsplit("/", 1)[0], "")
        response = attempt(url, lambda: api.http.get(api.origin + url, timeout=90))
        if response is None:
            continue
        status = response.status_code
        stats[status] += 1
        if status >= 500:
            fail(f"{url} HTTP {status}")
        content = response.content
        dest = target / str(i)
        dest.write_bytes(content)
        (target / f"{i}.status").write_text(str(status), encoding="utf-8")
        if save:
            continue
        if not (folder / str(i)).exists():
            fail(f"{url} missing baseline")
            continue
        before = (folder / str(i)).read_bytes()
        old = int((folder / f"{i}.status").read_text(encoding="utf-8"))
        group = re.sub(r"/projects/[^/]+", "/projects/*", url)
        group = re.sub(r"/photos/[^/?]+", "/photos/*", group)
        group = re.sub(r"/(inspections|models)/[^/?]+/", r"/\1/*/", group)
        group = re.sub(r"/inspections/[^/?]+$", "/inspections/*", group)
        rule = group.partition("?")[0]
        if step in ("restore-1", "restore-2"):
            # The same data and the same version: a restore says what the update said.
            updated = root / "compare" / str(i)
            if not updated.exists() or updated.with_suffix(".status").read_text(encoding="utf-8") != str(status):
                fail(f"{group} HTTP {status} is not the answer after the update")
            elif other := unlike_the_update(group, url, updated.read_bytes(), content):
                fail(f"{group} differs from the answer after the update {','.join(sorted(other))}")
        ruled = status == old == 200 and step in CLOSED and rule in RULED
        if old != status and (old, status) == (422, 200) and explained(group, before, content):
            changed_status += 1
            diffs.setdefault(group, set()).add("place of the decision told+")
        elif old != status:
            changed_status += 1
            diffs.setdefault(group, set()).add(f"HTTP_{old}->{status}")
        elif before != content or ruled:
            if before.startswith(b"PK") and content.startswith(b"PK"):
                if url.endswith("/package"):
                    old_files, new_files = dict(entries(before)), dict(entries(content))
                    if old_files.keys() != new_files.keys() or any(
                            old_files[k] != new_files[k] for k in old_files if k not in ("README.txt", "predict.py")):
                        fail("model package data changed")
                    else:
                        result("model package contents match except instructions and reference program")
                    continue
                if "/label-exports/" in url and same_labels(before, content):
                    result(f"{group} same labels with export provenance")
                    continue
                if entries(before) == entries(content):
                    continue
            differing += before != content
            fields = diffs.setdefault(group, set())
            if status == 200 and url.endswith((".csv", "format=csv", "format=jsonl")):
                if ruled:
                    told = listed(url, content)
                    right, wrong = closed_release(rule, url, listed(url, before), told)
                    if wrong:
                        fail(f"{group} does not say what this release has to say {','.join(sorted(wrong))}")
                    if released := set(changes(right, told)):
                        closed.setdefault(group, set()).update(released)
                    content = written(url, content, right)
                if content != before:
                    fields.update(csv_fields(before, content) if "csv" in url[-4:] else
                                  changes(listed(url, before), listed(url, content)))
                continue
            try:
                left, right = json.loads(before), response.json()
                if status == 200 and (later := over_midnight(group, left, right)) != left:
                    result(f"{group} the day changed since the published answer")
                    left = later
                if status == 200 and not held_without_proof(left, right):
                    fail(f"{group} earlier facts removed without an explained hold")
                if status == 200 and step == "compare" and group == MODEL + "/results":
                    result(f"evaluation files {(right.get('evaluationFiles') or {}).get('status')}, "
                           f"misses {(left.get('evaluationFacts') or {}).get('missed')} -> "
                           f"{(right.get('evaluationFacts') or {}).get('missed')}")
                if url.endswith("/decision-webhook") and status == 200:
                    # A new certificate expiry notification may precede all the old attempts.
                    attempts = right.get("attempts", [])
                    if attempts and attempts[0].get("type") == "certificate_ending" and attempts[1:] == left["attempts"]:
                        result("certificate expiry notification followed by unchanged delivery history")
                        right = dict(right, attempts=attempts[1:])
                if group == MODEL + "/routing-forecast" and status == 200 and step != "return":
                    a, b = left.get("stored") or {}, right.get("stored") or {}
                    if a.get("missed") == 0 and b.get("missed") is None and not a.get("split") and not b.get("split") and (
                            b.get("certification") or {}).get("reason") == "no_evaluation":
                        result("no good class or defect cohort: forecast leaves an unmeasured count unknown")
                        right = dict(right, stored=dict(b, missed=0))
                    kept = sampled_rejects(left, right)
                    if kept != right:
                        result("held model without a pass line: a share of its rejects goes to a person since the update")
                        right = kept
                if ruled:
                    told, (right, wrong) = right, closed_release(rule, url, left, right)
                    if wrong:
                        fail(f"{group} does not say what this release has to say {','.join(sorted(wrong))}")
                    if released := set(changes(left, told)) - set(changes(left, right)):
                        closed.setdefault(group, set()).update(released)
                fields.update(changes(left, right))
                if url.endswith("/photos") and "/inspections/" in url and status == 200 and step == "compare":
                    maps = 0
                    for a, b in zip(left["items"], right["items"]):
                        if a.get("heatmapUrl"):
                            check = api.http.get(api.origin + b["explanationUrl"], timeout=20).json()
                            if not check["available"]:
                                fail(f"stored inspection map: {check['reasonCode']}")
                            else:
                                png = api.http.get(api.origin + check["mapUrl"], timeout=20)
                                assert png.status_code == 200 and png.content.startswith(b"\x89PNG")
                                maps += 1
                    result(f"inspection maps checked={maps}")
                if url.endswith("/photos") and "/inspections/" not in url and status == 200:
                    old_splits = {x["id"]: x.get("split") for x in left["items"]}
                    moved = Counter((old_splits[x["id"]], x.get("split")) for x in right["items"]
                                    if x["id"] in old_splits and old_splits[x["id"]] != x.get("split"))
                    if moved and method == "anomaly" and len(old_splits) == 4 and not get(
                            url.removeprefix("/api/v2").removesuffix("/photos") + "/models")["items"]:
                        result(f"untrained anomaly proposal {dict(moved)}")
                        fields.discard(".items[].split")
                    elif moved:
                        fail(f"{url} {method} split changes {dict(moved)}")
                if url.endswith("/models") and status == 200:
                    for before_model, after_model in zip(left["items"], right["items"]):
                        for side in ("val", "test"):
                            def missed(item):
                                return ((item.get("metrics") or {}).get(side) or {}).get("missed", "absent")
                            if after_model.get("unreadResults") and not before_model.get("unreadResults"):
                                fail(f"{method} unread training results")
                            if missed(before_model) != "absent" and missed(before_model) != missed(after_model):
                                fail(f"{url} {method} {side} missed {missed(before_model)} -> {missed(after_model)}")
            except (ValueError, UnicodeError):
                fields.add("bytes")
    result(f"GET {len(urls)} {dict(stats)} differing bodies={differing} status changes={changed_status}")
    for group, fields in closed.items():
        result(f"{group} as this release says it {','.join(sorted(fields))}")
    for group, fields in diffs.items():
        # Additive schema changes have no old value. Keep these distinct from changed or missing records.
        additions = sorted(f for f in fields if f.endswith("+"))
        if additions:
            result(f"{group} added {','.join(additions)}")
        changed = fields.difference(additions)
        if known := changed & expected(group):
            result(f"{group} expected {','.join(sorted(known))}")
        if unexpected := changed - expected(group):
            fail(f"{group} {','.join(sorted(unexpected))}")
    sorted_root = root / "line/sorted"
    sorted_files = {str(f.relative_to(sorted_root)): hashlib.sha256(f.read_bytes()).hexdigest()
                    for f in sorted_root.rglob("*") if f.is_file()}
    (target / "sorted").write_text(json.dumps(sorted_files), encoding="utf-8")
    if not save and sorted_files != json.loads((folder / "sorted").read_text(encoding="utf-8")):
        fail("sorting copy paths or digests changed")
    if any("합격" in Path(name).parts for name in sorted_files):
        fail("category-only copy in pass")
    output = root / "line/out"
    copies = {str(f.relative_to(output)): hashlib.sha256(f.read_bytes()).hexdigest()
              for f in output.rglob("*") if f.is_file()}
    (target / "copies").write_text(json.dumps(copies), encoding="utf-8")
    if not save and copies != expected_copies():
        fail("copy paths or digests changed")
    received = notices()
    (target / "events").write_text(json.dumps(received), encoding="utf-8")
    result(f"listener={len(received)} types={dict(Counter(e.get('type', 'decision') for e in received))}")
    if not save:
        initial = json.loads((folder / "events").read_text(encoding="utf-8"))
        if received[:len(initial)] != initial:
            fail("listener history changed")
        seen = {e["delivery"] for e in initial}
        if any(e["delivery"] in seen for e in received[len(initial):]):
            fail("previous delivery repeated")
    verify_passes(copies)


def expected_copies():
    # Restoration and return must never put the file the operator took out back in pass.
    original = json.loads((root / "before/copies").read_text(encoding="utf-8"))
    move = root / "operator-move"
    if move.exists():
        old, new = json.loads(move.read_text(encoding="utf-8"))
        original[new] = original.pop(old)
    return original


def set_aside_unlisted_pass(base):
    # Published exports have no receipt linking the file to a decision. The
    # server reports the directory, but only the site can identify the part.
    # Rehearse the operator step BEFORE new work on the same parts.
    _, snapshot_name = json.loads((root / "copy").read_text(encoding="utf-8"))
    issues = get(base + "/operations-status")["passCopyIssues"]
    assert any(item["state"] == "unlisted" and item["folder"] == "검사"
               and item["file"] == f"{snapshot_name}/합격" for item in issues["items"])
    copies = expected_copies()
    old, = [name for name in copies if Path(name).parent == Path(snapshot_name) / "합격"]
    new = str(Path(snapshot_name) / "재검" / Path(old).name)
    output = root / "line/out"
    assert not (output / new).exists() and hashlib.sha256((output / old).read_bytes()).hexdigest() == copies[old]
    (output / old).rename(output / new)
    (root / "operator-move").write_text(json.dumps([old, new]), encoding="utf-8")
    result("unlisted pass folder reported; operator set the published pass aside for review")
    verify_passes()


def verify_passes(copies=None):
    if copies is None:
        output = root / "line/out"
        copies = {str(f.relative_to(output)): hashlib.sha256(f.read_bytes()).hexdigest()
                  for f in output.rglob("*") if f.is_file()}
    run, snapshot_name = json.loads((root / "copy").read_text(encoding="utf-8"))
    rows = get(run + "/photos")["items"]
    result(f"decision revisions={[r['decisionRevision'] for r in rows]} "
           f"effective={dict(Counter(r['decision'] or r['verdict'] for r in rows))}")
    assert len(copies) == len(rows) == 6
    # A pass that the published version gave without a person left a copy that no record names. This release holds the
    # pass; it cannot take the file, and says so of the whole folder (docs/deploy.md, the update).
    before = {row["id"]: row for row in (published(run + "/photos") if (root / "before/urls").exists() else {}).get("items", rows)}
    told = [item for item in (get(run.rpartition("/inspections/")[0] + "/operations-status").get("passCopyIssues") or {}).get("items", [])
            if item["state"] == "unlisted" and item["file"] == f"{snapshot_name}/합격"]
    passes = held = 0
    for path, digest in copies.items():
        file = Path(path)
        row, = [r for r in rows if file.name == f"{r['id']}-{r['name']}"]
        assert file.parts[0] == snapshot_name
        assert hashlib.sha256((root / "line/in" / row["name"]).read_bytes()).hexdigest() == digest
        if file.parent.name == "합격":
            passes += 1
            if not passed(row):
                held += 1
                if row["decision"] or row["verdict"] != "REVIEW" or not passed(before[row["id"]]) or not told:
                    fail(f"copy {row['id']} in pass without a page pass")
    result(f"copies={len(rows)} passes={passes}" + (f" held since the update={held}, folder reported" if held else ""))
    if (root / "operator-move").exists():
        assert not passes and copies == expected_copies()
    else:
        assert passes == sum(map(passed, before.values())) > 0


def passed(row):
    return not row["needsReview"] and (row["decision"] or row["verdict"]) == "OK"


def records(save):
    base = (root / "base").read_text(encoding="utf-8")
    run, _ = json.loads((root / "copy").read_text(encoding="utf-8"))
    rows = get(run + "/photos")["items"]
    evidence = dict(projects=sorted((p["name"], p["id"]) for p in get("/projects")["items"]),
                    model=get(base + "/models")["activeModelId"],
                    verdicts=[{key: r[key] for key in ("name", "id", "decision", "decisionRevision", "verdict",
                                                      "reviewedAt", "needsReview")} for r in rows],
                    reports=hashlib.sha256(get(run + "/results.csv")).hexdigest())
    path = root / "records"
    if save:
        path.write_text(json.dumps(evidence), encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8")) == json.loads(json.dumps(evidence))
    result(f"projects={len(evidence['projects'])} rows={len(rows)} model, decisions and CSV match")


def small():
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        base, model = api.run("goodbad")
    path = base + "/inspections/" + get(base + "/inspections")["items"][0]["id"]
    (root / (step + "-small")).write_text(json.dumps([base, model, path, get(path + "/photos")["items"]]), encoding="utf-8")
    result("training, designation, 8 inspected photos, HTML report")


def check_small():
    base, model, path, rows = json.loads((root / "first-day-small").read_text(encoding="utf-8"))
    assert model == get(base + "/models")["activeModelId"]
    after = get(path + "/photos")["items"]
    assert len(rows) == len(after) == 8
    for old, now in zip(rows, after):
        for key in ("id", "name", "verdict", "decision", "decisionRevision", "reviewedAt"):
            assert old[key] == now[key]
    result("old model and 8 verdicts retained")


def admin():
    result(f"admin version={api.call('GET', '/health')['revision']}")
    for path in ("/server/gpus", "/server/upgrade-readiness", "/server/admin-summary"):
        answer = api.http.get(api.origin + "/api/v2" + path, timeout=20)
        values = {k: v for k, v in answer.json().items() if k in
                  ("revision", "runningRevision", "ready", "state", "canReturn", "version", "localChanges", "rollbackPrevious", "installedRevision", "freeBytes", "minimumFreeBytes") and not isinstance(v, dict)}
        if path == "/server/admin-summary":
            summary = answer.json()
            values["projectsWithIssues"] = summary.get("alerts", {}).get("projectsWithIssues")
            values["lastSuccessAt"] = summary.get("backup", {}).get("lastSuccessAt")
        result(f"{path} HTTP {answer.status_code} {values}")


if __name__ == "__main__":
    if sys.argv[1] == "listen":
        listen(Path(sys.argv[2]), sys.argv[3])
    from scripts.rebuild.installed_smoke import Smoke, photo
    step, action, *args = sys.argv[1:]
    root = Path(os.environ["LIFE"])
    api = attempt("login", lambda: Smoke("https://localhost:8443", root))
    if api:
        attempt(action, lambda: {
            "small": small, "check-small": check_small, "work": work, "again": lambda: work(True), "admin": admin, "login": lambda: result("administrator signed in"),
            "save": lambda: snapshot(args[0], True), "compare": lambda: snapshot(args[0], False),
            "freeze": lambda: records(True), "records": lambda: records(False),
            "hook": lambda: hook((root / "base").read_text(encoding="utf-8")),
        }[action]())

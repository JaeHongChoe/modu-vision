"""Black-box checks for customer_life.sh. Only names of fields, never response bodies, go to stdout."""
import csv
import hashlib
import io
import json
import os
import re
import secrets
import ssl
import sys
import time
import traceback
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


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
    if step in ("compare", "restore-1", "restore-2"):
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


NOT_SHOWN = "automatic_pass_not_offered"


def closed_release(group, left, right, policy_of):
    """The answer without what this release says differently of the published data. Three rules, each with its own proof in
    the two answers; whatever does not follow the rule exactly stays a difference (customer-life-2026-12-30.md).

    1. A model without a pass line: a defect that it called good is missed, however the photo was routed
       (verdict.called_good_counts), and no miss of independent defects was measured (classification_gate.policy).
    2. No automatic pass: what is still missing for one is not said (routing_forecast.told), nor what one would open
       (evaluation_charts.charts). ``policy_of``: the policy that the result page of the same model gives.
    3. No line of a plant: a key waits for no photo (operations_status.line_sources). The keys are compared at /inference-keys.
    """
    if not (isinstance(left, dict) and isinstance(right, dict)):
        return right
    if isinstance(left.get("items"), list) and isinstance(right.get("items"), list):
        pairs = [closed_release(group, a, b, policy_of) for a, b in zip(left["items"], right["items"])]
        return dict(right, items=pairs + right["items"][len(pairs):])
    if isinstance(left.get("validationPolicy"), dict) and isinstance(right.get("validationPolicy"), dict):
        return without_line(left, right)
    if group == MODEL + "/routing-forecast":
        return without_outlook(left, right, policy_of)
    if group == MODEL + "/evaluation-charts":
        return without_opened(left, right, policy_of)
    if group == PROJECT + "/operations-status" and left["lineKeys"] and right["lineKeys"] == []:
        if (get("/capabilities").get("line") or {}).get("offered") is False:
            return dict(right, lineKeys=left["lineKeys"])
    return right


def no_line(old, new):
    """The published version put 1 in the place of the line that the training did not find: nothing passed it."""
    return new.get("noPassLine") is True and old.get("selectedThreshold") == new.get("selectedThreshold") == 1


def without_line(left, right):
    old, new = left["validationPolicy"], right["validationPolicy"]
    if not no_line(old, new):
        return right
    a, b = old["counts"], new["counts"]
    # The figures of the published version are still there, under their own name. A defect that they sent to a person
    # is now either missed or uncertain, and no photo is lost between the two.
    if (new.get("heldCounts") == a and a["missed"] == 0 and b["missed"] + b["reviewDefect"] == a["reviewDefect"]
            and all(a[key] == b[key] for key in ("total", "good", "defects", "rejected"))
            and b["reviewGood"] <= a["reviewGood"] and b["review"] == b["reviewGood"] + b["reviewDefect"]):
        new = dict(new, counts=a)
    if old["independentMisses"] == 0 and new["independentMisses"] is None and new["missRateUpper95"] is None:
        new = dict(new, independentMisses=0)
    right = dict(right, validationPolicy=new)
    x, y = left.get("operatingEvidence") or {}, right.get("operatingEvidence") or {}
    unknown = ("independentMisses", "validationMisses", "caught")
    if (y and x.get("independentMisses") == x.get("validationMisses") == 0 and x["caught"] == x["independentDefects"]
            and y["independentDefects"] == x["independentDefects"] and all(y[key] is None for key in unknown)):
        right["operatingEvidence"] = dict(y, **{key: x[key] for key in unknown})
    return right


def without_outlook(left, right, policy_of):
    if right.get("notShown") != NOT_SHOWN:
        return right
    a, b = left.get("stored") or {}, right.get("stored") or {}
    if a and b and b["minimum"] is None and b["needed"] is None and a["needed"] == max(0, a["minimum"] - a["defects"]):
        right = dict(right, stored=dict(b, minimum=a["minimum"], needed=a["needed"]))
    field = left.get("field")
    if field and right.get("field") is None and field["missed"] == 0 and field["needed"] is None:
        policy = policy_of()
        if policy.get("noPassLine") is True and policy["independentDefects"] == field["confirmed"]:
            right = dict(right, field=field)
    return right


def without_opened(left, right, policy_of):
    a, b = left.get("preview") or {}, right.get("preview") or {}
    if not a or b.get("notShown") != NOT_SHOWN or len(a["sweep"]) != len(b["sweep"]):
        return right
    policy = policy_of()
    missed = {}
    if no_line(a, dict(policy, selectedThreshold=b["selectedThreshold"])) and b["fixedReason"] == "training_cutoff" and (
            a["currentThreshold"] == 1 and b["currentThreshold"] == policy["ordinaryThreshold"]):
        # Shown at the ordinary decision, with the misses of every other page.
        missed = {b["currentThreshold"]: policy["counts"]["missed"]}
        b = dict(b, currentThreshold=a["currentThreshold"])
    points = list(zip(a["sweep"], b["sweep"]))
    if all(new["opened"] is None and new["passCandidateDefects"] == missed.get(new["threshold"], old["opened"]["missed"])
           for old, new in points):   # the defects that a pass would let through are still told at every threshold
        b = dict(b, sweep=[dict(new, opened=old["opened"]) for old, new in points])
    return dict(right, preview=b)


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
        if old != status:
            changed_status += 1
            diffs.setdefault(group, set()).add(f"HTTP_{old}->{status}")
        elif before != content:
            if before.startswith(b"PK") and content.startswith(b"PK"):
                # zip timestamps change on every download. Compare all member names and contents.
                def entries(blob):
                    with zipfile.ZipFile(io.BytesIO(blob)) as z:
                        return sorted((f.filename, hashlib.sha256(z.read(f)).digest()) for f in z.infolist())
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
            differing += 1
            fields = diffs.setdefault(group, set())
            if status == 200 and url.endswith((".csv", "format=csv")):
                fields.update(csv_fields(before, content))
                continue
            try:
                left, right = json.loads(before), response.json()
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
                if status == 200 and step in ("compare", "restore-1", "restore-2"):
                    told, right = right, closed_release(group, left, right, lambda: get(
                        url.removeprefix("/api/v2").rsplit("/", 1)[0] + "/results").get("validationPolicy") or {})
                    released = set(changes(left, told)) - set(changes(left, right))
                    if released:
                        closed.setdefault(group, set()).update(released)
                    if released and step != "compare":
                        # The same data and the same version: a restore must say what the update said.
                        updated = json.loads((root / "compare" / str(i)).read_text(encoding="utf-8"))
                        if other := released.intersection(changes(updated, told)):
                            fail(f"{group} differs from the answer after the update {','.join(sorted(other))}")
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
    passes = 0
    for path, digest in copies.items():
        file = Path(path)
        row, = [r for r in rows if file.name == f"{r['id']}-{r['name']}"]
        assert file.parts[0] == snapshot_name
        assert hashlib.sha256((root / "line/in" / row["name"]).read_bytes()).hexdigest() == digest
        if file.parent.name == "합격":
            passes += 1
            if row["needsReview"] or (row["decision"] or row["verdict"]) != "OK":
                fail(f"copy {row['id']} in pass without a page pass")
    result(f"copies={len(rows)} passes={passes}")
    if (root / "operator-move").exists():
        assert not passes and copies == expected_copies()
    else:
        assert passes == 1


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

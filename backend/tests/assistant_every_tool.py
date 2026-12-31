"""Call every tool of the assistant's own registry once, and refuse each approval card.

A tool added to the product is called without a change here: its arguments come from ``Everything.arguments`` or, when
it is not listed there, from its schema. A test that wants every approval tool to reach its card then names the new tool."""

import asyncio
import copy
import hashlib
from pathlib import Path

from fastapi import HTTPException

from backend.api.v2 import decision_records, inspection, read_form, routes, store
from backend.tests.test_api_v2 import png, wait as wait_job
from backend.tests.test_api_v2_prelabel import submit as prelabel_submit
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_team_assistant import BASE, wait

DIGEST_BELOW = 16 * 1024 * 1024
# The words that a change of access and a question to an expert must repeat before a card is offered.
MESSAGE = ("요청한 작업을 준비하십시오. member를 보기 전용 역할로 바꾸십시오. 팀 전체에 공유하십시오. "
           "전문가에게 물을 내용은 판단이 어렵습니다.")
OWN = "assistant.sqlite"   # the conversation store, the only file that a question may change


# In the index of a write-ahead log (``-shm``): where each reader of the file stands. Every reader sets it; it is no content.
READ_MARKS = slice(100, 120)


def content(path):
    data = path.read_bytes()
    if path.name.endswith("-shm"):
        data = data[:READ_MARKS.start] + bytes(len(data[READ_MARKS])) + data[READ_MARKS.stop:]
    return hashlib.sha256(data).hexdigest()


def listing(*roots):
    """Names, sizes and, below 16 MiB, content of every file under ``roots``, and the names of the folders. Larger files
    by size and time of change."""
    found = {}
    for path in sorted(path for root in roots for path in Path(root).rglob("*")):
        name = path.as_posix()
        if path.name.startswith(OWN):
            continue
        if path.is_symlink() or not path.is_file():
            found[name] = "link" if path.is_symlink() else "folder"
            continue
        info = path.stat()
        found[name] = (info.st_size, content(path) if info.st_size < DIGEST_BELOW
                       else info.st_mtime_ns)
    return found


def changes(before, after):
    return sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))


def example(schema):
    """The smallest value that a schema accepts, for a tool nobody has written arguments for."""
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    if schema.get("anyOf"):
        return example(schema["anyOf"][0])
    kind = schema.get("type")
    if kind == "object":
        return {key: "시험" if key == "name" else example(schema["properties"][key]) for key in schema.get("required", [])}
    if kind == "array":
        return [example(schema.get("items", {})) for _ in range(schema.get("minItems", 0))]
    if kind in ("integer", "number"):
        return schema.get("minimum", 1)
    return kind == "boolean" or "a" * max(1, schema.get("minLength", 1))


class EveryTool:
    """A provider that keeps one run and calls the tools in it one after the other, each as if it were the
    first after a reading of the photo list."""

    subscription = True

    def __init__(self, calls, after):
        self.calls, self.after, self.outcomes = calls, after, {}

    async def run(self, runtime, run):
        # A change of a photo's label is refused unless the run has read the photo.
        known = dict(run, history=[], labels={})
        await runtime.action(known, "list_photos", dict(project_id=run["project"]))
        run["seq"] = known["seq"]
        self.after("start of the run", None)
        for name, args in self.calls:
            one = dict(run, history=list(known["history"]), labels=dict(known["labels"]))
            work = asyncio.create_task(runtime.action(one, name, args))
            card = None
            while not work.done():
                await asyncio.wait([work], timeout=.005)
                if one["state"] == "approval" and card is None:
                    card = one["last"]
                    one["grant"] = None          # as the decline of the approval route
                    one["wait"].set_result(None)
            try:
                outcome = dict(result=work.result())
            except HTTPException as exc:
                outcome = dict(status=exc.status_code, text=exc.detail)
            except Exception as exc:             # what the run would answer as a failure of the tool
                outcome = dict(status=500, text=repr(exc))
            run["seq"] = one["seq"]              # the events of a run are numbered in one row
            label = name
            while label in self.outcomes:
                label += "+"                     # the same tool again, with other arguments
            self.outcomes[label] = dict(outcome, card=card, provider=runtime.provider_context(one))
            self.after(label, self.outcomes[label])
        run["state"] = "done"
        runtime.event(run, "final", "확인했습니다.", usage=0)


def call_every(session, project, calls, after=lambda name, outcome: None, handles=()):
    """Run ``calls`` as the person who is signed in to ``session``. Returns the outcome of each."""
    app, client = session
    provider = app.state.assistant.provider = EveryTool(calls, after)
    reply = client.post(BASE + "/runs", json=dict(message=MESSAGE, project=project, handles=list(handles)))
    reply.raise_for_status()
    end = wait(client, reply.json()["id"], "done", "failed", "budget")
    assert end["state"] == "done", end["events"][-1]
    return provider.outcomes


class Everything:
    """One project that holds something for almost every tool, and the arguments that name it."""

    def __init__(self, session, prelabel_project, monkeypatch, folders=None, decided=False):  # noqa: F811
        self.app, _ = session
        self.client, self.pid, self.base, self.project, self.model, self.photo, *_ = prelabel_project
        client, base = self.client, self.base
        assign(self.app, client, base)
        monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
        monkeypatch.setattr(inspection, "Detector", lambda *args: object())
        monkeypatch.setattr(inspection, "run_policy", lambda *args: {"reviewThreshold": .5})
        monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
        monkeypatch.setattr(routes, "_predict", lambda *args, **kwargs: copy.deepcopy(
            dict(verdict="REVIEW", boxes=[dict(x=1, y=2, w=8, h=3, confidence=.5)])))
        monkeypatch.setattr(routes, "_evaluate", lambda *args: dict(validationScores=[], defaultThreshold=.25))
        photos = client.get(base + "/photos").json()["items"]
        self.photos = [p["id"] for p in photos]
        client.post(base + "/photos/exclude", json=dict(ids=[self.photos[-1]])).raise_for_status()
        self.excluded = self.photos.pop()
        client.post(base + "/labels", json=dict(name="crack")).raise_for_status()
        snapshot = client.post(base + "/snapshots", json=dict(name="기준"))
        snapshot.raise_for_status()
        self.snapshot = snapshot.json()["id"]
        self.calibration = prelabel_submit(client, base, modelId=self.model)
        assert wait_job(client, self.pid, self.calibration)["state"] == "done"
        self.proposals = prelabel_submit(client, base, modelId=self.model, budget=3)
        assert wait_job(client, self.pid, self.proposals)["state"] == "done"
        run = client.post(f"{base}/models/{self.model}/inspections/upload", files={"files": ("점검용.png", png())})
        run.raise_for_status()
        self.run = run.json()["id"]
        self.policy = terminal(client, f"{base}/inspections/{self.run}")["policyRevision"]
        self.region, = client.get(f"{base}/inspections/{self.run}/photos").json()["items"]
        self.line = self.line_record()
        key = client.post(base + "/inference-keys", json=dict(name="라인 1"))
        key.raise_for_status()
        self.key = key.json()["id"]
        # A finished run that is out of the list, and one whose photo a person has decided.
        self.archived, self.decided = [self.another_run(dot) for dot in (61, 62)]
        client.post(f"{base}/inspections/{self.archived}/archive").raise_for_status()
        self.folder = self.shared_folder(folders, monkeypatch) if folders else "등록하지 않은 폴더"
        self.batch, self.batch_revision = next((found["batch"], found["photo"]["revision"]) for found in (
            client.get(f"{base}/photos/{photo}/prelabel").json() for photo in self.photos)
            if found["batch"] and found["batch"]["proposals"])
        self.undo_policy = self.policy_of(self.decided)
        if decided:
            client.post(f"{base}/inspections/{self.decided}/photos/1/decision", json=dict(
                decision="NG", revision=0, policyRevision=self.undo_policy)).raise_for_status()
        with read_form.reading():
            default = routes.default_review_threshold(self.project, store.read_state(self.project))
        with store.transaction(self.project) as state:
            state["review_threshold"] = default   # a reset changes what is stored and not what is in force
            state["jobs"][self.model]["resultSummary"] = dict(split="test", total=3, correct=2, mistakes=[])

    def policy_of(self, run):
        return self.client.get(f"{self.base}/inspections/{run}").json()["policyRevision"]

    def another_run(self, dot):
        run = self.client.post(f"{self.base}/models/{self.model}/inspections/upload",
                               files={"files": ("다른 검사.png", png(dot=dot))})
        run.raise_for_status()
        terminal(self.client, f"{self.base}/inspections/{run.json()['id']}")
        return run.json()["id"]

    def shared_folder(self, root, monkeypatch):
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(root))
        places = [root / name for name in ("incoming", "sorted")]
        for place in places:
            place.mkdir()
        (places[0] / "crack").mkdir()
        (places[0] / "crack" / "원본.png").write_bytes(png(dot=70))
        self.client.post("/api/v2/server/inspection-folders", json=dict(
            name="부품 검사", input=str(places[0]), output=str(places[1]), outputName="보관용 사본")).raise_for_status()
        return "부품 검사"

    def line_record(self, ident="c" * 32, dot=40, kept=True, **more):
        data = png(dot=dot)
        digest = hashlib.sha256(data).hexdigest()
        with decision_records.connection(store.v2_dir(self.project)) as db:
            db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
            if kept:
                db.execute("insert into mes.field_images values(?,?)", (digest, data))
            decision_records.save(db, dict(
                decisionId=ident, source="api", project=self.pid, time="2026-12-10T00:00:00+00:00", modelId=self.model,
                modelVersion=None, policyVersion=None, name="part.png", photoHash=digest, overrideHistory=[], policy={},
                regions=[], reasons=[], verdict="재검", modelVerdict="REVIEW", fieldImageAvailable=kept, **more))
        return ident

    @property
    def run_file(self):
        return inspection.home(self.project) / self.run / "run.sqlite"

    def arguments(self):
        body = {
            "activate_model": dict(reason="평가 확인"),
            "apply_photo_info": dict(selection=dict(ids=self.photos[:1]), addTags=["재확인"]),
            "ask_label_confirmation": dict(photos=[dict(photoId=self.photo["id"], revision=self.photo["revision"])],
                                           proposal=dict(kind="revise"), reason="표시의 위치가 다릅니다"),
            "assign_photos": dict(selection=dict(ids=self.photos[:1]), person="member"),
            "assign_role": dict(userId=self.member, role="viewer"),
            "bulk_move": dict(ids=self.photos[:1], label="crack"),
            "configure": dict(url=None),
            "compare_models": dict(models=[self.model, "job_" + "e" * 32]),
            "confirm_line": dict(revision=0, verdict="NG"),
            "copy_inspection": dict(folder=self.folder),
            "create_label": dict(name="새 불량"),
            "create_snapshot": dict(name="새 보관"),
            "delete_photos": dict(ids=self.photos[:1]),
            "describe_model": dict(name="검사 모델"),
            "drift_thresholds": dict(reviewRate=.1, passToFailRate=.01, inputRelativeChange=.2, revision=0),
            "exclude_photos": dict(ids=self.photos[:1]),
            "field_settings": dict(fieldPendingHours=5, fieldAuditPercent=20, goodOnlyStartingMode="hold_until_verified"),
            "flag_expert": dict(photoId=self.photos[0], reason="판단이 어렵습니다"),
            "freeze_holdout": dict(decisionIds=[self.line], decisionRevisions={self.line: 0}),
            "import_labels_folder": dict(folder=self.folder, format="folders", reviewed=False),
            "inspect_folder": dict(folder=self.folder),
            "start_watch": dict(folder=self.folder, quietSeconds=300),
            "patch_photo": dict(label="crack"),
            "patch_project": dict(reviewThreshold=None),
            "preview_enhancement": dict(photoId=self.photos[0], recipe=dict(name="밝기", method="clahe")),
            "purge_excluded": dict(ids=[self.excluded]),
            "put_annotation": dict(revision=self.photo["revision"], reviewed=True, boxes=[]),
            "rename_label": dict(name="새 이름"),
            "restore_photos": dict(ids=[self.excluded]),
            "review_action": dict(item=f"inspection/{self.run}-1", action="claim"),
            "review_inspection": dict(decision="NG", revision=0, policyRevision=self.policy),
            "review_prelabel": dict(action="shown", operationId="shown", photoVersion=self.batch["photoVersion"],
                                    revision=self.batch_revision),
            "photo_selection_summary": dict(selection=dict(ids=self.photos[:1])),
            "review_region": dict(decision="dismiss",
                                  evidenceHash=self.region["regionDecisions"][0]["evidenceHash"]),
            "review_settings": dict(secondCheckPercent=100),
            "search_models": dict(maxRuns=2),
            "send_candidate": dict(decisionId=self.line, decisionRevision=0),
            "set_access": dict(mode="team"),
            "set_recipe": dict(recipe=dict(name="밝기", method="clahe")),
            "set_retention": dict(keepRecentModels=3),
            "start_prelabel": dict(modelId=self.model, budget=3),
        }
        shared = dict(model_id=self.model, photo_id=self.photos[0], jid=self.run, pid=1, index=0, job_id=self.proposals,
                      decision_id=self.line, snapshot_id=self.snapshot, label="crack", start="2026-12-01",
                      end="2026-12-22", policyRevision=self.policy, key="1", rendition="original", action="pause")
        found = {}
        for name, tool in self.tools.items():
            schema = tool["schema"]
            args = {}
            for field in schema["required"]:
                args[field] = (self.pid if field == "project_id" else body[name] if field == "body" and name in body
                               else self.uploads.get(name, "a" * 32) if field == "handle"
                               else shared.get(field, example(schema["properties"][field])))
            if name in body and "body" in schema["properties"]:
                args["body"] = body[name]
            args.update({
                "decision_summary": dict(start="2026-12-10", end="2026-12-11"),
                "search_decisions": dict(q="part"),
                "excluded_thumbnail": dict(photo_id=self.excluded),
                "delete_inspection": dict(jid=self.archived),
                "revoke_inference_key": dict(kid=self.key),
                "undo_inspection": dict(jid=self.decided, revision=1,
                                        policyRevision=self.undo_policy),
                "review_prelabel": dict(photo_id=self.batch["photoId"], job_id=self.batch["jobId"]),
            }.get(name, {}))
            found[name] = args
        return list(found.items())

    @property
    def member(self):
        return next(u["id"] for u in self.app.state.accounts.users() if u["username"] == "member")

    @property
    def tools(self):
        return self.app.state.assistant.entries

    def upload(self):
        """One attachment for each tool that takes one, by the person who is signed in."""
        self.uploads = {}
        for name in ("import_photos", "predict", "inspect_uploaded", "import_labels", "crop"):
            field = "file" if name in ("predict", "crop") else "files"
            reply = self.client.post(BASE + "/uploads", params=dict(purpose=name, project=self.pid),
                                     files=[(field, ("a.png", png(dot=60), "image/png"))])
            if reply.is_success:
                self.uploads[name] = reply.json()["handle"]

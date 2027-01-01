"""The answers of one healthy life, given to the comparison once more (docs/rebuild/customer-life-2026-12-30.md, section 18).

``fixtures/life_answers.json`` holds what the server, the queue and the listener said at every stage of a life with synthetic photos.
``Life`` lays the folder of the journey for one stage and lets scripts/acceptance/customer_api.py judge it as in the life; ``change``
gives one answer another content first. Pictures and zip files are not in the recording: they say no verdict and no number."""
from copy import deepcopy
import contextlib
from datetime import datetime, timezone
import functools
import json
import os
from pathlib import Path
import re
import shutil
from types import SimpleNamespace

from scripts.acceptance import customer_api as life

RECORDED = Path(__file__).parent / "fixtures/life_answers.json"
JUDGED = ("compare", "continue", "return", "restore-1", "restore-2", "remove", "reinstall", "inspect-last")
FOLDER = {"remove": "retained"}   # where the answers of a stage are kept
EARLIER = {"compare": ("before",), "return": ("before",), "restore-1": ("before", "compare"), "restore-2": ("before", "compare", "restore-1"),
           "remove": ("before", "compare", "restore-1", "restore-2"), "reinstall": ("before", "restore-2", "retained"), "continue": ("before", "compare"),
           "inspect-last": ("before", "restore-2", "retained", "reinstall")}


@functools.cache
def recording():
    return json.loads(RECORDED.read_text(encoding="utf-8"))


@contextlib.contextmanager
def changed(**values):
    kept = {name: getattr(life, name, None) for name in values}
    for name, value in values.items():
        setattr(life, name, value)
    try:
        yield
    finally:
        for name, value in kept.items():
            setattr(life, name, value)


class Answer:
    def __init__(self, status, text, headers):
        self.status_code, self.content, self.headers = status, text.encode(), headers

    def json(self):
        return json.loads(self.content)


class Life:
    def __init__(self, root):
        self.root, self.data = Path(root), recording()
        self.runs = {}
        for run in self.data["runs"]:
            self.runs[run["step"], run["action"]] = run
        self.base = self.text(self.runs["compare", "compare"]["start"]["base"])
        self.answers = {stage: self.gets(self.run_of(stage)) for stage in ("before", *JUDGED)}

    def run_of(self, stage):
        action = {"before": "save", "continue": "again", "remove": "save", "inspect-last": "last"}.get(stage, "compare")
        return next(run for (step, one), run in self.runs.items() if one == action and (step == stage or stage == "before" and run["args"] == ["before"]))

    def text(self, one):
        return self.data["texts"][one]

    def gets(self, run):
        """{address: [the first answer, the last one]}"""
        return {name.removeprefix("GET "): [(one[0], self.text(one[1]), one[2]) for one in (told[0], told[-1])] for name, told in run["gets"].items() if name.startswith("GET ")}

    def urls(self, stage):
        """The addresses that the snapshot of a stage asks for, in its order. The others are asked by the way."""
        listed = self.answers["remove" if stage in ("remove", "reinstall") else "before"]
        return sorted(url for url in listed if url in self.asked(stage))

    def sample(self, stage):
        """The answers of the last sample of a stage that saves no snapshot (``read_whole``). What else is asked there serves the next step
        of the journey, and is part of no sample."""
        own = re.escape("/api/v2" + self.base)
        return [url for url in self.answers[stage] if re.fullmatch(own + "/(decisions|operations-status|inspections/[^/?]+(/photos)?)", url)]

    @functools.cache
    def asked(self, stage):
        """Some addresses name the day on which they are asked for: here the one of the recording, whenever it is played."""
        ended = self.run_of(stage)["ended"]

        class Recorded(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls.fromtimestamp(ended, tz)

        with changed(datetime=Recorded, get=lambda path: json.loads(self.answers["remove" if stage in ("remove", "reinstall") else "before"]["/api/v2" + path][0][1]), root=self.folder("routes", {})):
            return {*life.routes()}

    def folder(self, name, files):
        root = self.root / name
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)
        for place, one in files.items():
            (root / place).parent.mkdir(parents=True, exist_ok=True)
            (root / place).write_text(one if one.startswith("sha:") else self.text(one), encoding="utf-8")
        (root / "url").write_text("https://receiver", encoding="utf-8")
        return root

    def lay(self, stage, urls=None, name=None):
        """The folder of the journey as the stage finds it. ``urls``: the addresses that are asked for. ``name``: of a second folder
        beside the first, which is made anew each time."""
        run = self.run_of(stage)
        final = stage in ("continue",)   # what is judged there comes after everything that the stage does
        root = self.folder(name or stage, run["end" if final else "start"])
        for file in ([*root.glob("inspected*"), *root.glob("sample*")] if stage == "continue" else ()):
            file.unlink()
        (root / "acts").write_text(self.text(run["end"]["acts"]), encoding="utf-8")
        (root / "received").write_text(self.text(run["end"]["received"]), encoding="utf-8")
        for earlier in EARLIER.get(stage, ()):
            kept = root / earlier
            source = {"retained": "remove"}.get(earlier, earlier)
            asked = [url for url in self.urls("reinstall" if earlier in ("retained", "reinstall") else "before") if urls is None or url in urls]
            kept.mkdir(exist_ok=True)
            manifest = root / ("retained" if earlier in ("retained", "reinstall") else "before") / "urls"
            if manifest.parent == kept:
                manifest.write_text(json.dumps(asked), encoding="utf-8")
            for i, url in enumerate(asked):
                status, text, headers = self.answers[source].get(url, [None, (404, "{}", {})])[-1]
                (kept / str(i)).write_bytes(text.encode())
                (kept / f"{i}.status").write_text(str(status), encoding="utf-8")
            of = self.run_of(source)
            at = self.text(of["end"]["received"])
            (kept / "events").write_text(json.dumps([*map(json.loads, at.splitlines())]), encoding="utf-8")
            (kept / "notices").write_text(self.text(of["queues"][0 if earlier in ("before", "retained") else -1]), encoding="utf-8")
            if earlier in ("before", "retained"):
                (kept / "arrived").write_text(str(len(at.splitlines())), encoding="utf-8")
            for name, tree in (("sorted", "line/sorted"), ("copies", "line/out")):
                files = {str(f.relative_to(root / tree)): life.hashlib.sha256(f.read_bytes()).hexdigest() for f in (root / tree).rglob("*") if f.is_file()}
                if name == "copies" and (root / "operator-move").exists():   # it stands in the pass folder in what was saved before
                    old, new = json.loads((root / "operator-move").read_text(encoding="utf-8"))
                    if earlier == "before":
                        files[old] = files.pop(new)
                (kept / name).write_text(json.dumps(files), encoding="utf-8")
        return root

    def judge(self, stage, root, urls=None, answers=None, queues=None, received=None, published=None, heads=None):
        """The objections of a stage. ``answers``: {address: another content}, in every read of it. ``heads``: {address: other headers}."""
        run, told, errors = self.run_of(stage), self.answers[stage], []
        answers, phase = answers or {}, [1 if stage != "inspect-last" else 0]
        listed = urls if urls is not None else self.urls("remove")
        if stage == "inspect-last":   # the photos of the stage are made each time
            for used in ("last", "last-out"):
                shutil.rmtree(root / "line" / used, ignore_errors=True)
        given = [self.text(one) for one in run["queues"]]
        given = queues or [json.loads(one) for one in given]
        events = received if received is not None else [json.loads(line) for line in (root / "received").read_text(encoding="utf-8").splitlines()]
        before = len(json.loads((root / "reinstall/events").read_text(encoding="utf-8"))) if stage == "inspect-last" else 0
        place = [0]

        def read(url):
            if url not in told:   # a picture, that is not in the recording
                return SimpleNamespace(status_code=200, content=b"\x89PNG", headers={})
            status, text, headers = told[url][phase[0]]
            return Answer(status, answers.get(url, text) if status == 200 or url in answers else text, (heads or {}).get(url, headers))

        def call(method, path, expect=None, **_):
            if method != "GET":
                one = run["gets"][f"{method} {path}"][-1]
                return json.loads(self.text(one[1]) or "{}")
            answer = read(path)
            if answer.status_code != 200:
                raise RuntimeError(path)
            return json.loads(answer.content) if answer.content[:1] in (b"{", b"[") else answer.content

        def queue(_):
            if stage == "continue" or stage == "inspect-last":
                return deepcopy(given[-1] if phase[0] else given[0])
            place[0] += 1
            return deepcopy(given[min(place[0], len(given)) - 1])

        def decide(*_):
            phase[0] = 1

        def follow(path, *_, **__):
            return call("GET", "/api/v2" + path)

        ended = datetime.fromtimestamp(run["ended"], timezone.utc)
        api = SimpleNamespace(origin="", http=SimpleNamespace(get=lambda url, timeout=0: read(url)), v2=lambda method, path, **kw: call(method, "/api/v2" + path, **kw), wait=follow, call=call)
        # The photos of the last batch are the recorded ones: two others would be other parts.
        with changed(WHOLE=True, root=root, step=stage, api=api, fail=errors.append, result=lambda line: None, notices_in=queue, service=lambda: None, clock=lambda: ended, decide=decide,
                     notices=lambda: deepcopy(events if phase[0] else events[:before]), mark=lambda *_, **__: None, routes=lambda: listed,
                     photo=lambda *_: (b"x",), time=SimpleNamespace(sleep=lambda _: None, time=lambda: run["ended"]),
                     **({} if published is None else dict(published=published))):
            os.environ.update(MV_DATA=str(root), MV_TIMEZONE=self.data["zone"] or "UTC", PART="A")
            if stage == "continue":
                for name, action in (("copies", life.verify_passes), ("taken back", lambda: life.taken_back_told(self.base)), ("sample", lambda: life.reconcile(self.base)),
                                     ("photos", lambda: life.every_photo("copy", "rejected"))):
                    life.attempt(name, action)
            elif stage == "inspect-last":
                life.attempt("last", life.last)
            else:
                name = "retained" if stage in ("remove", "reinstall") else "before"
                life.attempt("snapshot", lambda: life.snapshot(name, stage == "remove"))
        return errors

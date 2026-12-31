# Not maintained since 2026-12-26: it sends a pass without having fetched the photo, which the server refuses now. Do not quote its numbers.
"""After automatic pass opened: one part the model passes is confirmed as a defect. What happens then, and what opens it again.

The photos hold no defect the model passes, so a good part plays it: the person says "defect" for a part the model called
a pass. For the product that is the same event as a real miss.

passed   A part that already left as a pass is overruled while the next 500 photos are being judged. Then 1,500 photos in
         which every answer is right; then the person takes the word back, which is right only if it was a mistake, and 500
         photos follow; then the same is said of another passed part and a new model is trained and designated.
sampled  The first pass candidate the sample check gives to a person is confirmed as a defect. Then every answer is right.

Everything the screens read is stored next to the per-photo rows, before and after each step.
"""
import csv
import io
import json
import time
from collections import Counter

BEFORE, DURING, CLOSED, CORRECTED, STEP, SMALL = 500, 500, 1500, 500, 100, 25


def bare(row):
    return row["name"].rsplit("/", 1)[-1]


class Play:
    def __init__(self, line, rows, report, trial):
        self.line, self.rows, self.report, self.scale = line, list(rows), report, 5 if trial else 1
        self.steps, self.says = report.setdefault("steps", []), {}
        self.passed = []   # rows that left as a pass, oldest first

    def gate(self):
        now = self.line.forecast()
        return dict(photos=self.line.seen, held=now["held"], reason=now["holdReason"], stored=now["stored"]["met"],
                    confirmed=now["field"]["confirmed"], missed=now["field"]["missed"], needed=now["field"].get("needed"))

    def screens(self, name, part=None):
        """What the product answers the screens and writes into its files at this moment."""
        line, server = self.line, self.line.server
        text = line.server.http.get(f"{server.base}{line.base}/inspections/{line.run}/results.csv", timeout=1800).content.decode("utf-8-sig")
        table = list(csv.DictReader(io.StringIO(text)))
        for _ in range(60):   # the product copies in the background
            folders = {p.name: sum(1 for _ in p.iterdir()) for p in line.copies.iterdir() if p.is_dir()}
            if sum(folders.values()) >= len(table):
                break
            time.sleep(1)
        home = next(i for i in server.call("GET", "/home")["items"] if line.base.endswith(i["projectId"]))
        said = dict(gate=self.gate(), forecast=line.forecast(), home=home, status=line.status(),
                    operations=server.call("GET", f"{line.base}/operations-status"),
                    policy=server.call("GET", f"{line.base}/models/{line.model}/results").get("validationPolicy"),
                    csvVerdicts=dict(Counter(r["현재 판정"] for r in table)), folders=folders)
        if part:
            said["photo"] = next(r for r in server.call("GET", f"{line.base}/inspections/{line.run}/photos",
                                                        params=dict(after=part["id"] - 1, limit=1))["items"])
            said["csvRow"] = next(r for r in table if r["번호"] == str(part["id"]))
            said["inFolder"] = [p.parent.name for p in line.copies.glob(f"*/{line.run}-{part['id']}-*")]
        self.says[name] = said

    def people(self, found, name, skip=()):
        policy = self.line.status()["policyRevision"]
        for row in found:
            self.line.record("unseen", row)
            self.line.log[-1]["step"] = name
            if row["verdict"] == "OK":
                self.passed.append(row)
            elif row["id"] not in skip:
                self.line.confirm(row, policy)

    def feed(self, count, name, until=None, step=STEP):
        """Photos with right answers. ``until`` looks at the gate after each batch and may end the step."""
        photos, start, reached = count // self.scale, self.line.seen, None
        while photos > 0 and self.rows:
            batch, self.rows = self.rows[:min(step, photos)], self.rows[min(step, photos):]
            photos -= len(batch)
            self.people(self.line.arrive(batch), name)
            if until and until(self.gate()):
                reached = True
                break
        self.close(name, start, reached)

    def close(self, name, start, reached=None, **more):
        log = [r for r in self.line.log if r.get("step") == name and r["order"] > start]
        self.steps.append(dict(name=name, photos=len(log), passed=sum(r["verdict"] == "OK" for r in log),
                               goods=sum(r["truth"] == "good" for r in log), defects=sum(r["truth"] == "defect" for r in log),
                               defectsPassed=sum(r["truth"] == "defect" and r["verdict"] == "OK" for r in log),
                               candidatesHeld=sum(bool(r["wouldPass"]) and r["verdict"] != "OK" for r in log),
                               reasons=dict(Counter(str(r["reason"]) for r in log if r["verdict"] != "OK")),
                               ended=reached, gate=self.gate(), **more))

    def overrule(self, row, good):
        line = self.line
        now = line.server.call("GET", f"{line.base}/inspections/{line.run}/photos", params=dict(after=row["id"] - 1, limit=1))["items"][0]
        done = line.server.call("POST", f"{line.base}/inspections/{line.run}/photos/{row['id']}/decision", json=dict(
            decision="OK" if good else "NG", visibleMs=1000, override=True, revision=now["decisionRevision"],
            policyRevision=line.status()["policyRevision"]))
        line.said[bare(row)] = "OK" if good else "NG"
        return done


def passed(play):
    line = play.line
    play.feed(BEFORE, "before the miss")
    while not play.passed and play.rows:   # only where nearly every part is a defect
        play.feed(SMALL * play.scale, "before the miss")
    part = play.passed[-1]
    play.screens("before", part)
    batch, play.rows = play.rows[:DURING // play.scale], play.rows[DURING // play.scale:]
    moment, start = {}, line.seen

    def say():
        moment.update(asked=time.time())
        moment.update(at=play.overrule(part, False)["reviewedAt"], answered=time.time())
    found = line.arrive(batch, say)
    play.people(found, "during the miss")
    # The product stamps each photo when it draws its stream, inside the transaction that stores its verdict.
    stamped = [(r["fieldAssignment"]["assignedAt"], r["verdict"]) for r in found if r.get("fieldAssignment")]
    play.close("during the miss", start, judgedBefore=sum(t < moment["asked"] for t, _ in stamped),
               passedBefore=sum(t < moment["asked"] and v == "OK" for t, v in stamped),
               judgedWhile=sum(moment["asked"] <= t <= moment["answered"] for t, _ in stamped),
               passedWhile=sum(moment["asked"] <= t <= moment["answered"] and v == "OK" for t, v in stamped),
               judgedAfter=sum(t > moment["answered"] for t, _ in stamped),
               passedAfter=sum(t > moment["answered"] and v == "OK" for t, v in stamped))
    play.screens("after", part)
    earlier = [r for r in play.passed if r["id"] != part["id"]]
    play.feed(CLOSED, "closed, right answers")
    play.screens("closed", part)
    now = {r["id"]: r for r in every(line)}
    play.report["earlierPasses"] = dict(parts=len(earlier), verdictNow=dict(Counter(now[r["id"]]["verdict"] for r in earlier)),
                                        needsReview=sum(bool(now[r["id"]].get("needsReview")) for r in earlier))
    play.overrule(part, True)
    play.screens("corrected", part)
    play.feed(CORRECTED, "taken back")
    other = play.passed[-1]
    play.overrule(other, False)
    play.screens("second miss", other)
    model = line.server.wait(line.base, line.server.call("POST", f"{line.base}/training", json={})["id"])["modelId"]
    preview = line.server.call("GET", f"{line.base}/models/{model}/designation-preview")
    line.server.call("PUT", f"{line.base}/models/{model}/active", json=dict(reason="새 모델 지정") if preview.get("reasonRequired") else {})
    line.model = model
    play.report["newModel"] = dict(gate=play.gate())
    play.feed(len(play.rows) * play.scale, "new model", until=lambda g: not g["held"], step=SMALL)
    play.feed(len(play.rows) * play.scale, "new model, open")
    play.screens("end")


def sampled(play):
    """Small batches until the first sampled candidate, so that little is judged between the draw and the answer."""
    line, part, start = play.line, None, play.line.seen
    while part is None and play.rows:
        batch, play.rows = play.rows[:SMALL], play.rows[SMALL:]
        found = line.arrive(batch)
        part = next((r for r in found if r["fieldAssignment"]["stream"] == "audit" and r["fieldAssignment"]["wouldPass"]), None)
        play.people(found, "until the first sampled candidate", skip=(part["id"],) if part else ())
    play.close("until the first sampled candidate", start)
    play.screens("before", part)
    line.confirm(part, line.status()["policyRevision"], good=False)
    play.screens("after", part)
    play.feed(len(play.rows) * play.scale, "closed, right answers", until=lambda g: not g["held"], step=SMALL)
    play.screens("reopened", part)
    play.feed(len(play.rows) * play.scale, "open again")
    play.screens("end")


def every(line):
    last = 0
    while True:
        items = line.server.call("GET", f"{line.base}/inspections/{line.run}/photos", params=dict(after=last, limit=500))["items"]
        if not items:
            return
        yield from items
        last = items[-1]["id"]


def play(kind, line, rows, report, *, says, trial=False):
    game = Play(line, rows, report, trial)
    try:
        dict(passed=passed, sampled=sampled)[kind](game)
    finally:
        says.write_text(json.dumps(game.says, ensure_ascii=False, indent=1), encoding="utf-8")

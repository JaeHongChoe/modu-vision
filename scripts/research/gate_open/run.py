# Not maintained since 2026-12-26: it sends a pass without having fetched the photo, which the server refuses now. Do not quote its numbers.
"""Take one plan through the product as a live folder inspection until automatic pass opens, then feed the unseen photos.

A private server is started in this process with its own data folder. Everything goes through /api/v2 with default
settings: create a good/defect project, import the pool, train, designate, register a folder, start the live folder
inspection, let photos arrive in batches, confirm each one by its label. No rule of the product is changed.
Per-photo rows stay in --out on the server; the summary holds counts only.

  python scripts/research/gate_open/run.py --plan PLAN.json --out DIR [--split .5 .1 .4] [--wrong 0.02] [--miss passed|sampled]

Every photo gets its own sub-folder, because the product takes the sub-folder as the part number. A program that knows
the label confirms with a visible time of 0.8 to 1.5 seconds, so this imitates a person who never errs. With --wrong that
person gives the opposite answer at a fixed rate: a photo's draw depends on its content only, so the photos answered
wrongly at 2% are among those answered wrongly at 5%. --miss: see miss.py.
"""
import argparse
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "recheck_burden"))
from walk import REASON, Server, administrator, create, evidence, model_view, name_of, truth_of  # noqa: E402

FIELD_BATCH, UNSEEN_BATCH, STALLED = 25, 100, 3600
CLOSE = 90   # the field rule needs 97 defects at least, so asking after every defect starts shortly before


def bare(row):
    return row["name"].rsplit("/", 1)[-1]


def keep(server, args, stem, model):
    """Features, model and recipe of this run, for a second fit later. See keep.py. A repeat with the model of an earlier
    kept run needs no second copy of the same features: then only the model and the recipe are kept."""
    recipes = [p for p in server.data.rglob("getitune-input.json") if (p.parent / "classifier.onnx").is_file() and model in str(p)]
    if len(recipes) != 1:
        return dict(failed=f"{len(recipes)} training recipes found")
    target, plain = args.out / "kept" / stem, args.out / "kept" / json.loads(args.plan.read_text(encoding="utf-8"))["unit"]
    shutil.rmtree(target, ignore_errors=True)   # of an earlier, incomplete attempt at the same run
    done = subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-B", str(Path(__file__).with_name("keep.py")), str(recipes[0]),
                           str(args.plan), str(target), *([str(args.limit)] if args.limit else []),
                           *(["--like", str(plain)] if stem != plain.name and plain.is_dir() else [])], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode:
        return dict(failed=done.stderr[-600:])
    return json.loads(done.stdout.strip().splitlines()[-1])


class Memory(threading.Thread):
    """Highest sum of resident memory of this process and everything it started, read every two seconds."""

    def __init__(self):
        super().__init__(daemon=True)
        self.peak = 0
        self.start()

    def run(self):
        import psutil
        me = psutil.Process()
        while True:
            total = 0
            for p in [me, *me.children(recursive=True)]:
                try:
                    total += p.memory_info().rss
                except psutil.Error:   # ended between the listing and the reading
                    pass
            self.peak = max(self.peak, total)
            time.sleep(2)


def same_split(pool, recipe):
    """Give the pool the split of an earlier run, so that a repeat trains the same model and only the person differs.

    The product draws the split of each import batch over its sorted photo numbers (photo_pages.append), and photo numbers
    are random. Nothing but those numbers is set here: within its batch each photo gets one from a place of its earlier
    split. keep.py says whether the model came out the same."""
    from backend.api.v2 import store
    earlier = {Path(r[0]).name: r[2] for r in recipe["rows"]}
    size, bins, numbers = 25 if any(Path(r[0]).stat().st_size > 4e6 for r in pool[:5]) else 100, {}, []   # as walk.create
    for start in range(0, len(pool), size):
        chunk, places = pool[start:start + size], {}
        ratios = dict(val=.15, test=.15, train=.70) if start + len(chunk) >= 30 else dict(val=.25, train=.75)
        for truth in ("defect", "good"):
            order, taken = list(range(sum(r[1] == truth for r in chunk))), bins.setdefault(truth, dict(train=0, val=0, test=0))
            random.Random(f"{store.SPLIT_SEED}:{truth}").shuffle(order)
            for place in order:
                n = sum(taken.values()) + 1
                split = max(ratios, key=lambda k: ratios[k] * n - taken[k])
                taken[split] += 1
                places.setdefault((truth, split), []).append(f"p_{start:08x}{truth[0].encode().hex()}{place:022x}")
        numbers += [places[r[1], earlier[name_of(r)]].pop() for r in chunk]
    later, following = store.new_photo_id, iter(numbers)
    store.new_photo_id = lambda: next(following, None) or later()


def predicted(server, base, model):
    """The product's own count on the test photos at the pass line it uses, before the automatic-pass hold."""
    shown = server.call("GET", f"{base}/models/{model}/evaluation-charts")["preview"]
    now = next(s for s in shown["sweep"] if s["threshold"] == shown["currentThreshold"])["test"]
    return now and dict(now, passLine=shown["currentThreshold"], goodPassCandidates=now["good"] - now["rejected"] - now["reviewGood"])


class Line:
    def __init__(self, server, base, model, truth, *, wrong=0., copies=False):
        self.server, self.base, self.model, self.truth = server, base, model, truth
        self.root, self.last, self.seen, self.log = server.folders / "line", 0, 0, []
        self.confirmed, self.rng, self.wrong, self.said = Counter(), random.Random(0), wrong, {}
        self.root.mkdir()
        server.admin = administrator(server)
        self.copies = server.folders / "sorted" if copies else None
        if copies:
            self.copies.mkdir()
        made = server.admin.post("/api/v2/server/inspection-folders", json=dict(
            name="line", input=str(self.root), **(dict(output=str(self.copies)) if copies else {})))
        if made.status_code != 201:
            raise RuntimeError(f"folder registration: {made.status_code} {made.text[:300]}")
        self.run = server.call("POST", f"{base}/models/{model}/inspections/watch",
                               json=dict(folder="line", **(dict(copyTo="line") if copies else {})))["id"]

    def status(self):
        return self.server.call("GET", f"{self.base}/inspections/{self.run}")

    def arrive(self, rows, meanwhile=None):
        """Drop the photos and return their results, in the order the product took them in.

        ``meanwhile`` is called once, while the product is still working on them."""
        for row in rows:
            target = self.root / f"part-{row[2][:16]}" / name_of(row)
            target.parent.mkdir()
            shutil.copyfile(row[0], target)
        began = time.monotonic()
        while True:
            found = self.server.call("GET", f"{self.base}/inspections/{self.run}/photos",
                                     params=dict(after=self.last, limit=500))["items"]
            if meanwhile and sum(bool(r.get("verdict")) for r in found) >= len(rows) // 5:
                meanwhile = meanwhile()
                continue
            if len(found) == len(rows) and all(r.get("verdict") for r in found):
                break
            state = self.status()
            if state["state"] != "running" or time.monotonic() - began > STALLED:
                raise RuntimeError(f"live inspection {state['state']}: {state.get('stopReason')}; {len(found)} of {len(rows)} arrived")
            time.sleep(1)
        assert {bare(r) for r in found} == {name_of(r) for r in rows}
        self.last = found[-1]["id"]
        return found

    def record(self, part, row):
        self.seen += 1
        a = row.get("fieldAssignment") or {}
        self.log.append(dict(part=part, order=self.seen, name=bare(row), truth=self.truth[bare(row)], verdict=row["verdict"],
                             reason=row.get("reasonCode"), prediction=row.get("prediction"), confidence=row.get("confidence"),
                             wouldPass=a.get("wouldPass"), stream=a.get("stream"), authority=a.get("passAuthority"),
                             gate=a.get("reason"), assignedAt=a.get("assignedAt")))

    def answer(self, name):
        """Whether the person calls this part good."""
        draw = int(hashlib.sha256(f"wrong-person|{name}".encode()).hexdigest()[:12], 16) / 16 ** 12
        return (self.truth[name] == "good") != (draw < self.wrong)

    def confirm(self, row, policy, good=None):
        good = self.answer(bare(row)) if good is None else good
        body = dict(decision="OK" if good else "NG", visibleMs=self.rng.randint(800, 1500))
        if row["verdict"] != "REVIEW":
            body.update(override=True, revision=row.get("decisionRevision", 1), policyRevision=policy)
        done = self.server.call("POST", f"{self.base}/inspections/{self.run}/photos/{row['id']}/decision", json=body)
        self.confirmed["good" if good else "defect"] += 1
        self.said[bare(row)] = "OK" if good else "NG"
        return done

    def forecast(self):
        return self.server.call("GET", f"{self.base}/models/{self.model}/routing-forecast")


def watched(server, base, project):
    """The product's input-change watch: what it measured, whether it holds automatic pass, and since which photo."""
    from walk import ledger
    held = [bool((r.get("fieldAssignment") or {}).get("config", {}).get("driftHeld")) for r in ledger(server, project)]
    return dict(watch=server.call("GET", f"{base}/drift/watch"), photosUnderHold=sum(held), firstPhotoUnderHold=held.index(True) + 1 if any(held) else None)


def field_stream(line, rows, report):
    """Confirm every photo in arrival order. Stop at the first moment the product lets photos pass by themselves."""
    opened = report["opened"] = {}

    def look():
        now, at = line.forecast(), dict(photos=line.seen, confirmedDefects=line.confirmed["defect"], confirmedGood=line.confirmed["good"])
        for gate, met in (("stored", now["stored"]["met"]), ("field", now["field"]["met"]), ("automaticPass", not now["held"])):
            if met:
                opened.setdefault(gate, dict(at, counted=now["field"]))
        report["lastForecast"] = {k: now.get(k) for k in ("stored", "field", "held", "holdReason", "fastest")}
        return "automaticPass" in opened
    look()
    for start in range(0, len(rows), FIELD_BATCH):
        found = line.arrive(rows[start:start + FIELD_BATCH])
        policy = line.status()["policyRevision"]
        for at, row in enumerate(found):
            line.record("field", row)
            line.confirm(row, policy)
            if line.confirmed["defect"] >= CLOSE and line.said[bare(row)] == "NG" and look():
                for rest in found[at + 1:]:   # judged before the opening; left open they would hold back all later evidence
                    line.record("rest of the batch", rest)
                    line.confirm(rest, policy)
                return
        if look():
            return


def unseen_stream(line, rows):
    """People now confirm only what the product still sends to them, or rejected."""
    for start in range(0, len(rows), UNSEEN_BATCH):
        found = line.arrive(rows[start:start + UNSEEN_BATCH])
        policy = line.status()["policyRevision"]
        for row in found:
            line.record("unseen", row)
            if row["verdict"] != "OK":
                line.confirm(row, policy)


def people(log):
    """What the person answered, by the truth, and what the model would have done with the parts answered wrongly."""
    n = Counter((r["truth"], r["said"]) for r in log if r.get("said"))
    return dict({f"{t}|{v}": c for (t, v), c in sorted(n.items())},
                goodCalledDefectAbovePassLine=sum(r["truth"] == "good" and r.get("said") == "NG" and bool(r["wouldPass"]) for r in log),
                defectCalledGoodAbovePassLine=sum(r["truth"] == "defect" and r.get("said") == "OK" and bool(r["wouldPass"]) for r in log))


def tally(log):
    n = Counter((r["truth"], r["verdict"]) for r in log)
    stretches = []   # consecutive photos under one state of the gate
    for r in log:
        if not stretches or stretches[-1]["gate"] != r["gate"]:
            stretches.append(dict(gate=r["gate"], start=r["order"], photos=0))
        stretches[-1]["photos"] += 1
    return dict(photos=len(log), verdicts={f"{t}|{v}": c for (t, v), c in sorted(n.items())},
                people=people(log), goods=sum(c for (t, _), c in n.items() if t == "good"), goodPassed=n["good", "OK"],
                defects=sum(c for (t, _), c in n.items() if t == "defect"), defectPassed=n["defect", "OK"],
                defectsAbovePassLine=sum(r["truth"] == "defect" and bool(r["wouldPass"]) for r in log),
                goodsAbovePassLine=sum(r["truth"] == "good" and bool(r["wouldPass"]) for r in log),
                reasons={f"{t}|{v}|{w}": c for (t, v, w), c in sorted(Counter(
                    (r["truth"], r["verdict"], str(r["reason"])) for r in log if r["verdict"] != "OK").items())},
                stretches=stretches)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", type=float, nargs=3, metavar=("TRAIN", "VAL", "TEST"), help="chosen before the first training")
    parser.add_argument("--wrong", type=float, default=0., help="share of confirmations the person answers wrongly, both ways")
    parser.add_argument("--miss", choices=("passed", "sampled"), help="after opening, one part the model passes is confirmed as a defect (miss.py)")
    parser.add_argument("--limit", type=int, help="trial of the script itself: only this many photos of each stream, both streams in any case")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    parts = {k: [r[:3] for r in (rows if k == "pool" else rows[:args.limit])] for k, rows in plan["parts"].items()}
    truth = {k: v for rows in parts.values() for k, v in truth_of(rows).items()}
    stem = plan["unit"] + ("-test40" if args.split else "") + (
        f"-wrong{args.wrong * 100:g}" if args.wrong else "") + (f"-miss-{args.miss}" if args.miss else "") + ("-trial" if args.limit else "")
    args.out.mkdir(parents=True, exist_ok=True)
    report = dict(unit=plan["unit"], split=args.split or "default", wrong=args.wrong, miss=args.miss, head=os.environ.get("RECHECK_HEAD"), seconds={},
                  threads={k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")},
                  sizes={k: dict(Counter(r[1] for r in rows)) for k, rows in parts.items()})
    work, line = Path(tempfile.mkdtemp(prefix="gate-")), None
    memory, server, clock = Memory(), Server(work), time.monotonic()

    def lap(name):
        nonlocal clock
        report["seconds"][name], clock = round(time.monotonic() - clock), time.monotonic()
        print(stem, name, report["seconds"][name], "s", flush=True)
    try:
        kept = args.out / "kept" / plan["unit"] / "recipe.json"
        if (args.wrong or args.miss) and kept.is_file():
            same_split(parts["pool"], json.loads(kept.read_text(encoding="utf-8")))
        project, base = create(server, "classification", parts["pool"])
        lap("import")
        body = dict(advanced=dict(splitRatios=args.split)) if args.split else {}
        model = server.wait(base, server.call("POST", f"{base}/training", json=body)["id"])["modelId"]
        lap("train")
        report["model"] = model_view(server, base, model)
        report["testPhotos"] = predicted(server, base, model)
        preview = server.call("GET", f"{base}/models/{model}/designation-preview")
        server.call("PUT", f"{base}/models/{model}/active", json=dict(reason=REASON) if preview.get("reasonRequired") else {})
        line = Line(server, base, model, truth, wrong=args.wrong, copies=bool(args.miss))
        field_stream(line, parts["field"], report)
        lap("field")
        report["evidence"] = evidence(server, base, model, project, truth)
        if "automaticPass" in report["opened"] or args.limit:
            if args.miss:
                import miss
                miss.play(args.miss, line, parts["unseen"], report, says=args.out / f"{stem}-says.json", trial=bool(args.limit))
            else:
                unseen_stream(line, parts["unseen"])
            lap("unseen")
            after = line.forecast()
            report["atTheEnd"] = {k: after.get(k) for k in ("stored", "field", "held", "holdReason")}
        report["drift"] = watched(server, base, project)
        report["status"] = {k: v for k, v in line.status().items() if k in ("state", "total", "processed", "counts", "duplicateFrames", "modelSwitches")}
        report["kept"] = keep(server, args, stem, model)
        lap("keep")
        report["complete"] = True
    except Exception as error:
        report["error"] = str(error)[:600]
        raise
    finally:
        report["peakMemoryGB"] = round(memory.peak / 1e9, 1)
        if line:
            for r in line.log:
                r["said"] = line.said.get(r["name"])
            for name in ("field", "rest of the batch", "unseen"):
                report[name] = tally([r for r in line.log if r["part"] == name])
            (args.out / f"{stem}-rows.json").write_text(json.dumps(line.log), encoding="utf-8")
        (args.out / f"{stem}{'' if report.get('complete') else '-incomplete'}.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        server.stop()
        shutil.rmtree(work, ignore_errors=True)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()

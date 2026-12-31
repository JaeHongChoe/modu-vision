"""The folder watch at the pace of the 12-hour run, with its pages and decisions beside it. From the repository root:

  MV_REHEARSAL=watch_rehearsal scripts/acceptance/day_run.sh --out "$PWD/watch-$(date +%s)" --minutes 20

One photo every 3 s into each of two folders; a quarter of them takes a name again that is 60 s old. Then the sender stops and
the watches get --drain minutes for the rest. result.json holds what came in, was secured, judged, failed and lost. It ends with
0 only when every photo that was sent has one verdict on its own bytes, and the record says the same."""
import argparse
from collections import Counter
from contextlib import closing
from email import message_from_bytes, policy
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import statistics
import sys
import threading
import time

import day_run


class Rehearsal(day_run.Plant):
    def __init__(self, root, mail):
        super().__init__(root, mail)
        self.sent, self.secured, self.progress = [{}, {}], [{}, {}], [[], []]
        self.replaced = Counter()
        self.over = threading.Event()

    def train(self, task, round_no=0):
        # The two folders belong to the first two projects. The detector of ``day_run`` learns for one epoch without a
        # pretrained file, and a detector that finds nothing is no model any more (``finished_model``).
        if task != "detection":
            super().train(task, round_no)

    def feed(self, i, n):
        # 20 photos are 60 s. Half of each block of 40 leaves its name to a photo of the next half.
        again = n % 40 > 20 and n % 2 == 1
        data = day_run.photo(n + i * 100000, n % 20 == 0)
        folder = self.root / "plant" / f"in{i}"
        (folder / "incoming.tmp").write_bytes(data)
        self.sent[i][hashlib.sha256(data).hexdigest()] = time.time()
        (folder / "incoming.tmp").replace(folder / f"p{n - 20 if again else n}.png")
        self.replaced[i] += again

    def homes(self):
        found = [next((self.data / "projects").rglob(run.rsplit("/", 1)[1] + "/run.sqlite")).parent for run in self.runs]
        return found

    def observe(self):
        """Twice a second: which contents have a copy of their own. Every 5 s: what the server says."""
        homes, last, ticks = self.homes(), [0, 0], 0
        while not self.over.wait(.5):
            for i, home in enumerate(homes):
                try:
                    with closing(sqlite3.connect(f"file:{home / 'intake.sqlite'}?mode=ro", uri=True)) as db:
                        found = [row[0] for row in db.execute("select digest from watch_superseded")]
                    with closing(sqlite3.connect(f"file:{home / 'run.sqlite'}?mode=ro", uri=True)) as db:
                        rows = db.execute("select pid,digest from snapshots where pid>? order by pid", (last[i],)).fetchall()
                    last[i] = rows[-1][0] if rows else last[i]
                    for digest in [*found, *(row[1] for row in rows)]:
                        self.secured[i].setdefault(digest, time.time())
                    if ticks % 10 == 0:
                        told = self.call("progress", self.runs[i], user=3)["watchProgress"]
                        self.progress[i].append(dict(told, at=time.time()))
                except Exception as exc:
                    self.errors[f"observe {type(exc).__name__} {str(exc)[:80]}"] += 1
            ticks += 1

    def drained(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(5)
            if all(rows and rows[-1]["at"] > self.stopped + 10 and not rows[-1]["unsecured"] + rows[-1]["unjudged"]
                   for rows in self.progress):
                return

    @staticmethod
    def unlike_the_record(home, rows):
        """How many verdicts stand on other bytes than the file of the photo has now or than its decision record names.
        None: there is no record to compare with."""
        ledger = home.parent.parent / "line-decisions.sqlite"
        if not ledger.is_file():
            return None
        with closing(sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)) as db:
            named = {key: digest for key, digest in db.execute(
                "select id,json_extract(body,'$.photoHash') from decisions where id>=? and id<?", (home.name + "-", home.name + "."))}
        wrong = 0
        for pid, digest, error in rows:
            if error:
                continue
            photo = home / str(pid)
            now = hashlib.sha256(photo.read_bytes()).hexdigest() if photo.is_file() else None
            wrong += not digest == now == named.get(f"{home.name}-{pid}")
        return wrong

    def result(self):
        out = []
        for i, home in enumerate(self.homes()):
            with closing(sqlite3.connect(f"file:{home / 'run.sqlite'}?mode=ro", uri=True)) as db:
                rows = db.execute("""select p.id,s.digest,json_extract(p.result,'$.processingError') from photos p
                                     left join snapshots s on p.id=s.pid where p.result is not null""").fetchall()
            judged = Counter(digest for _, digest, error in rows if not error)
            failed = Counter(error for _, _, error in rows if error)
            unlike = Rehearsal.unlike_the_record(home, rows)
            sent, told, status = self.sent[i], self.progress[i], self.call("last", self.runs[i])
            delay = sorted(self.secured[i][digest] - at for digest, at in sent.items() if digest in self.secured[i])
            waits = [row["at"] - day_run.datetime.fromisoformat(row["oldestWaitingAt"]).timestamp()
                     for row in told if row["oldestWaitingAt"]]
            sending = [row for row in told if row["at"] <= self.stopped]
            out.append(dict(
                sent=len(sent), namesReplaced=self.replaced[i], secured=len(delay), judged=len(sent.keys() & judged.keys()),
                judgedTwice=sum(judged[digest] > 1 for digest in sent), lost=status["replacedPhotos"]["count"],
                neither=len(sent.keys() - judged.keys()) - status["replacedPhotos"]["count"],
                failed=dict(failed), judgedUnsent=sum(count for digest, count in judged.items() if digest not in sent),
                unlikeTheRecord=unlike,
                securedAfterSeconds=dict(median=round(statistics.median(delay), 2), p95=round(delay[int(.95 * len(delay))], 2),
                                         longest=round(delay[-1], 2)),
                longestWaitSeconds=round(max(waits, default=0)), mostUnjudged=max(row["unjudged"] for row in told),
                unjudgedWhenSenderStopped=sending[-1]["unjudged"], behind=sum(row["behind"] for row in told),
                finishedPerMinute=[row["finishedPerMinute"] for row in sending[::60]],
                drainedAfterSeconds=next((round(row["at"] - self.stopped) for row in told if row["at"] > self.stopped
                                          and not row["unsecured"] + row["unjudged"]), None), last=told[-1]))
        return out


def verdict(watches):
    return int(any(watch["neither"] or watch["judgedTwice"] or watch["lost"] or watch["failed"] or watch["judgedUnsent"]
                   or watch["unlikeTheRecord"] != 0   # None: nothing was compared, which is no agreement
                   or watch["judged"] != watch["sent"] for watch in watches))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--minutes", type=float, default=20)
    parser.add_argument("--drain", type=float, default=30)
    parser.add_argument("--line", action="store_true", help="also the photos of the line, where the release offers it")
    args = parser.parse_args()
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    (root / "tmp").mkdir()
    (root / "pid").write_text(str(os.getpid()), encoding="utf-8")
    day_run.environment(root / "data")
    for key in list(os.environ):
        if key.startswith(("MODU_SMTP_", "MODU_OIDC_", "MODU_INSPECTION_", "MODU_ASSISTANT_")):
            del os.environ[key]
    os.environ.update(TMPDIR=str(root / "tmp"), MODU_SERVICE_ENV=os.devnull, MODU_PATCH_ORT_DEVICE="cpu",
                      MV_TIMEZONE="Asia/Seoul", MODU_GETITUNE_PRETRAINED="0")
    from backend.tests.mail_listener import MailListener, self_signed
    self_signed(root)
    with MailListener() as mail, (root / "input.jsonl").open("w", buffering=1, encoding="utf-8") as journal:
        os.environ.update(MODU_SMTP_HOST=day_run.HOST, MODU_SMTP_PORT=str(mail.port), MODU_SMTP_SECURITY="none",
                          MODU_SMTP_FROM="notice@" + "local.invalid")
        plant = Rehearsal(root, mail)
        plant.journal, plant.log = journal, logging.getLogger("service")
        plant.log.setLevel(logging.INFO)
        plant.log.propagate = False
        plant.log.addHandler(logging.FileHandler(root / "service.log", encoding="utf-8"))
        plant.minutes, plant.maintenance, plant.levels = [], [], Counter()
        watcher = threading.Thread(target=plant.observe)
        try:
            plant.setup()
            plant.install(args.line)
            watcher.start()
            plant.work(args.minutes * 60)
            plant.stopped = max(at for sent in plant.sent for at in sent.values())
            plant.drained(args.drain * 60)
            subjects = Counter(str(message_from_bytes(item["data"], policy=policy.default)["Subject"]) for item in mail.messages)
            summary = dict(minutes=args.minutes, watches=plant.result(), mails=subjects, load=os.getloadavg(),
                           line=len(plant.lines), decisions=len(plant.verdicts), issues=plant.errors, traces=plant.trace_sites)
            (root / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
            (root / "progress.json").write_text(json.dumps(plant.progress), encoding="utf-8")
            print(json.dumps(summary, ensure_ascii=False, indent=1), flush=True)
        finally:
            plant.over.set()
            if watcher.ident:
                watcher.join()
            plant.stop()
    return verdict(summary["watches"])


if __name__ == "__main__":
    sys.exit(main())

"""The comparison of the customer journey, asked about every value that it reads (docs/rebuild/customer-life-2026-12-30.md, section 18).

The answers of one healthy life (life_replay.py) go through the comparison of each stage. Then one value alone is another one of its
kind, or one field or line is gone, and the stage is judged again. Each change either draws an objection, or its field stands in
``SILENT`` with the reason why the change is no wrong pass, no wrong number and no lost record. There is no third outcome, and an entry
that no change needs is an error too. The cases are made from the answers, so a new field of the product enters by itself.

``LIFE_SWEEP=kinds`` asks each kind of place once for each value of its kind, in each kind of row of its list (about 58,000 changes);
``whole`` asks every place. Without it one change in forty is asked, always the same ones, so that a run of all the tests has it too.
``LIFE_SWEEP_PROCS``: processes for one stage. ``LIFE_SWEEP_OUT``: a folder for the lists."""
from collections import Counter
import csv
import io
import json
import multiprocessing
import os
import re
import zlib

import pytest

from backend.tests import life_replay
from scripts.acceptance import customer_api as life

MODE = os.environ.get("LIFE_SWEEP") or "kinds"
WORDS = (("합격", "불합격", "재검"), ("OK", "NG", "REVIEW"))
VERDICT = {word: words for words in WORDS for word in words}
DIGEST = re.compile(r'"?[0-9a-f]{32,64}"?')
NUMBER = re.compile(r"-?\d+(\.\d+)?")
GONE = "gone"


def others(value):
    """(what kind of value it is, other values of this kind)"""
    if type(value) is bool:
        return "yes or no", [not value]
    if type(value) is int:
        return "number", [value + 1, *([value - 1] if value > 0 else [])]
    if type(value) is float:
        digits = min(len(repr(value).partition(".")[2]), 4)
        return "figure", [round(value + 10 ** -digits, 6)]
    if isinstance(value, str) and value in VERDICT:
        return "verdict", [word for word in VERDICT[value] if word != value]
    if isinstance(value, str) and DIGEST.fullmatch(value):
        at = len(value) - 2
        return "revision", [value[:at] + ("0" if value[at] != "0" else "1") + value[at + 1:]]
    if isinstance(value, str) and NUMBER.fullmatch(value):   # a cell of a file
        kind, made = others(json.loads(value)) if not re.match(r"-?0\d", value) else ("number", [])
        return kind, [str(one) for one in made]
    return None, []


def kinds_of_keys():
    """{the name of a field: a value of its kind}, for a field that says nothing in one answer and something in another."""
    known = {}

    def walk(one):
        for key, value in one.items() if isinstance(one, dict) else ():
            if others(value)[0] and (key not in known or type(value) is not bool):
                known.setdefault(key, value)
            walk(value)
        for value in one if isinstance(one, list) else ():
            walk(value)
    for text in life_replay.recording()["texts"].values():
        if text[:1] in "{[" and text:
            try:
                walk(json.loads(text))
            except ValueError:
                pass
    return known


def says(value, known, key=None):
    """Does this part state a verdict, a number, a figure or a revision, or is it the empty place of one? Taking out a sentence is no such
    change."""
    if isinstance(value, dict):
        return any(says(one, known, name) for name, one in value.items())
    if isinstance(value, list):
        return any(says(one, known) for one in value) or not value and key in known
    return bool(others(value)[0]) or value is None and key in known


def looks(row):
    """What kind of row this is, among the others of its list: which of its fields say something, and its words of a verdict."""
    if not isinstance(row, dict):
        return ""
    return repr(sorted((key, value if isinstance(value, bool) or isinstance(value, str) and value in VERDICT else len(value) if isinstance(value, list) else "")
                       for key, value in row.items() if value is not None))


def changes(body, known, path="", place=(), row=""):
    """(the kind of place, the kind of change, a word for the value, the kind of row it is in, the place, what to put there) of
    everything in an answer that states something."""
    for key, value in body.items() if isinstance(body, dict) else enumerate(body) if isinstance(body, list) else ():
        named = isinstance(body, dict)
        where, to, name = f"{path}.{life.named(key)}" if named else path + "[]", (*place, key), key if named else None
        this = row if named or not isinstance(value, dict) else row + looks(value)
        if not says(value, known, name):
            continue
        yield where, GONE, "", this, to, GONE
        kind, made = others(value)
        if value is None:
            kind, made = "nothing", [known[name]]
        for one in made:
            yield (where, kind, f"{value if kind in ('verdict', 'yes or no') else bool(value)} -> {one if kind in ('verdict', 'yes or no') else ''}"
                   f"{'more' if kind == 'number' and isinstance(one, int) and one > value else ''}", this, to, one)
        yield from changes(value, known, where, to, this)


def with_change(body, place, value):
    """The answer with this one place changed. Only the way to it is copied."""
    if not place:
        return value
    key, *rest = place
    out = dict(body) if isinstance(body, dict) else list(body)
    if value is GONE and not rest:
        del out[key]
    else:
        out[key] = with_change(body[key], rest, value)
    return out


def read(url, text):
    """An answer as fields, and the way back to a text."""
    if url.endswith(("format=csv", ".csv")):
        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"), newline="")))
        head = rows[0] if rows else []

        def write(answer):
            out = io.StringIO(newline="")
            names = [name for name in head if not answer["items"] or name in answer["items"][0]]
            csv.writer(out).writerows([names, *([row.get(name, "") for name in names] for row in answer["items"])])
            return ("\ufeff" if text.startswith("\ufeff") else "") + out.getvalue()
        return dict(items=[dict(zip(head, row)) for row in rows[1:]]), write
    if url.endswith("format=jsonl"):
        return dict(items=[json.loads(line) for line in text.splitlines()]), lambda answer: "".join(json.dumps(one, ensure_ascii=False) + "\n" for one in answer["items"])
    if text[:1] not in ("{", "["):
        return None, None
    return json.loads(text), lambda answer: json.dumps(answer, ensure_ascii=False)


NEEDED = ("", "/models", "/evaluations", "/results", "/routing-forecast", "/evaluation-charts", "/decisions", "/operations-status")
BESIDE = ("objections", "asked of the whole stage")
P = r"/api/v2/projects/\*"
GIVEN = "a revision that the server gives to a new state and that no other answer of the sample names; the next request that names a wrong one is refused"
OWN_MARK = "a mark of the reading itself, not of the server: when the queue was read, when and in which order the listener took a notice"
OPTIONAL = "a field that this release gives to its own inspections and that no earlier one has; without it nothing else is said"
WARNED = "a number of alarms on the pictures, not of photos; an alarm holds a pass back, and every verdict is judged by itself"
# What the two stages that save no snapshot leave open (their sample: the list, the inspections, the page of the operation, queue, receipts).
SAMPLE = {
    (P + "/decisions", r"\.items\[\]\.(firstAnswer|overrideHistory\[\]\.act(\.verdict)?|overrideHistory\[\]\.pid)", ("gone", "number")):
        "a second telling of what the record says elsewhere (the call of the model, the entry of the history, the number of the photo); told in another way it draws an objection",
    (P + "/decisions", r"\.items\[\]\.receivedAt", ("gone",)): OPTIONAL,
    (P + r"/inspections/\*", r"\.(designationRevision|folderId|ownOutputMark|policyRevision)", ("number", "revision", "gone")): GIVEN,
    (P + r"/inspections/\*(/photos)?", r"(\.items\[\])?\.driftSeen(\.held|\.holds)?", None): WARNED,
    (P + r"/inspections/\*(/photos)?", r"(\.items\[\])?\.(receivedAt|recordsPhotoDigests)", ("gone", "yes or no")): OPTIONAL,
    (P + r"/inspections/\*/photos", r"\.items\[\]\.evidenceHash", ("revision",)): GIVEN,
    (P + r"/inspections/\*/photos", r"\.total", ("gone",)): "the number is held against the list; without it the list itself is counted",
    ("the queue", r"(\.others\.\w+)?\.at", None): OWN_MARK,
    ("the queue", r"\.others\.\w+\.address", ("yes or no",)): "a word of the comparison: whether another project, which has no receiver, could send; it sends nothing",
    ("the receipts", r"\[\]\.(answered|arrivedAt|place)", None): OWN_MARK,
    ("the receipts", r"\[\]\.noticeRevision", ("number",)):
        "one between two others of the same photo: the order is judged for every receipt, and the receiver follows the last, whose verdict is the one of the list",
}
SILENT = {
    "continue": SAMPLE | {
        (P + r"/inspections/\*", r"\.(invalidatedReviewCount|modelInputReviewCount)", None): "photos that wait for another reason; the photos that wait are counted by the photos themselves",
        (P + r"/inspections/\*/photos", r"\.items\[\]\.previousDecision\.sourceSorting", None): "whether the earlier inspection sorted by kind; the photo and the decision that it names are looked up",
        (P + "/operations-status", r"\.(passCriterionRevision|passCriterion\.approvalRevision)", ("revision", "gone")): GIVEN,
        (P + "/operations-status", r"\.passCriterion\.facts\.selectionMissed", None): "nothing was chosen by its misses in this journey; the misses of the evaluation are held against the policy of the inspection",
        ("the queue", r"\.others(\.\w+)?", ("gone",)): "the queue of a project without a receiver, which is empty: it reads as one that has none",
    },
    "inspect-last": SAMPLE,
}


@pytest.fixture(scope="module")
def healthy(tmp_path_factory):
    return life_replay.Life(tmp_path_factory.mktemp("life"))


ALWAYS = ("", "/models", "/decisions", "/photos", "/inspections", "/decision-webhook", "/operations-status")


def around(asked, url, base):
    """The addresses that a rule reads beside this one: the project of the model, the pages that name the same evaluation, and the
    record of the journey (``base``), that every stage is held against. The first call for a part says whether it is enough."""
    project = re.match(r"/api/v2/projects/[^/?]+", url)
    beside = {f"/api/v2{base}{one}" for one in ALWAYS}
    return [one for one in asked if one == url or one in beside or project and (
        one in (project[0], project[0] + "/models") or one.startswith(project[0] + "/models/") and one.endswith(NEEDED[2:6]))]


class Sweep:
    def __init__(self, healthy, stage):
        self.life, self.stage, self.known, self.silent, self.count = healthy, stage, kinds_of_keys(), {}, Counter()
        self.seen, self.fields = set(), set()

    def new(self, group, where, kind, word, row):
        one = (group, where, kind, word, hash(row))
        known = one in self.seen
        self.seen.add(one)
        if MODE == "few":
            return not known and zlib.crc32(repr(one[:4]).encode()) % 40 == 0
        return MODE == "whole" or not known

    def ask(self, group, where, kind, judge, whole):
        """``judge``: the objections with the change, of the part that it is in. ``whole``: the same of the whole stage."""
        self.fields.add((group, where))
        self.count[kind] += 1
        if judge() or whole():
            self.count["objections"] += 1
        else:
            self.silent.setdefault((group, where, kind), 0)
            self.silent[group, where, kind] += 1


def group_of(url):
    return re.sub(r"/(snapshots|evaluation-sheets|jobs|trainings|report-jobs)/[^/?]+", r"/\1/*", life.grouped(url))


def shares(healthy, stage, source, number):
    """The addresses of a stage in parts of about the same length, each kind of address in one of them."""
    sizes, parts = Counter(), [[0, set()] for _ in range(number)]
    for url, told in healthy.answers[source or stage].items():
        sizes[group_of(url)] += len(told[-1][1])
    for group, size in sizes.most_common():
        least = min(parts, key=lambda part: part[0])
        least[0] += size
        least[1].add(group)
    return [groups for _, groups in parts]


def quiet(healthy, stage):
    """An answer without a change draws no objection. Otherwise every change would seem to draw one."""
    assert healthy.judge(stage, healthy.lay(stage)) == []


def one_share(root, stage, source, groups, queue):
    sweep = Sweep(life_replay.Life(root), stage)
    quiet(sweep.life, stage)
    sweep_answers(sweep, source, groups)
    if queue:
        sweep_queue(sweep)
    return sweep.silent, sweep.count, sweep.fields


def sweep_answers(sweep, source=None, groups=None):
    """The answers of the stage, or (``source``) the saved ones that it is held against."""
    stage, healthy = sweep.stage, sweep.life
    snapshot = stage not in ("continue", "inspect-last")
    told = healthy.answers[source or stage]
    asked = healthy.urls("remove" if stage in ("remove", "reinstall") else "before") if snapshot else healthy.sample(stage)
    root = healthy.lay(stage)
    published, enough = saved(healthy, root), {}
    for url in asked:
        status, text, _ = told[url][-1]
        group = group_of(url)
        if status != 200 or groups is not None and group not in groups:
            continue
        body, write = read(url, text)
        if body is None:
            continue
        part = around(asked, url, healthy.base) if snapshot else None
        small = healthy.lay(stage, part) if snapshot else root
        if snapshot and tuple(part) not in enough:   # a part that draws an objection by itself would hide a silent change
            enough[tuple(part)] = healthy.judge(stage, small, part, published=published()) == []
            (small / "reported").unlink(missing_ok=True)
        if snapshot and not enough[tuple(part)]:
            small, part = healthy.lay(stage), asked
            sweep.count["asked of the whole stage"] += 1
        i = part.index(url) if snapshot else None
        for where, kind, word, row, place, value in changes(body, sweep.known):
            if place == ("items",) and url.endswith(("format=csv", ".csv", "format=jsonl")):
                continue   # the rows of a file have no name of their own
            if not sweep.new(group, where, kind, word, row):
                continue
            other = write(with_change(body, place, value))
            if source:
                file = small / source / str(i)

                def judge(folder=small, urls=part, number=i):
                    file = folder / source / str(number)
                    kept = file.read_bytes()
                    file.write_bytes(other.encode())
                    try:
                        return healthy.judge(stage, folder, urls, published=published(url, other))
                    finally:
                        file.write_bytes(kept)

                def whole():
                    full = healthy.lay(stage)
                    return judge(full, None, asked.index(url))
            else:
                def judge():
                    return healthy.judge(stage, small, part, {url: other}, published=published())

                def whole():
                    return snapshot and healthy.judge(stage, healthy.lay(stage), None, {url: other}, published=published())
            sweep.ask(group, where, kind, judge, whole)
            (small / "reported").unlink(missing_ok=True)
        head = told[url][-1][2]
        for name, value in head.items() if snapshot and not source else ():   # the number of the settings that the project answers with
            for one in others(value)[1]:
                sweep.ask(group, name, "revision", lambda: healthy.judge(stage, small, part, published=published(), heads={url: head | {name: one}}),
                          lambda: healthy.judge(stage, healthy.lay(stage), None, published=published(), heads={url: head | {name: one}}))
    if not snapshot:
        still_quiet(healthy, stage, root)


def still_quiet(healthy, stage, root):
    """After all these judgements in one folder: nothing that one of them left there objects to the unchanged answers."""
    (root / "reported").unlink(missing_ok=True)
    assert healthy.judge(stage, root) == []


def saved(healthy, root):
    """``published`` over the whole saved record, read once."""
    kept = {}

    def of(changed_=None, other=None):
        def published(path):
            url = "/api/v2" + path
            if url == changed_:
                return json.loads(other)
            if url not in kept:
                one = healthy.answers["before"].get(url)
                kept[url] = json.loads(one[-1][1]) if one and one[-1][0] == 200 and one[-1][1][:1] in ("{", "[") else None
            return kept[url]
        return published
    return of


def sweep_queue(sweep):
    """The queue of the server and what the listener has, the other two parts of a sample."""
    stage, healthy = sweep.stage, sweep.life
    root, run = healthy.lay(stage), healthy.run_of(stage)
    published = saved(healthy, root)
    queues = [json.loads(healthy.text(one)) for one in run["queues"]]
    if queues and queues[-1]:
        for where, kind, word, row, place, value in changes(queues[-1], sweep.known):
            if not sweep.new("the queue", where, kind, word, row):
                continue
            other = with_change(queues[-1], place, value)
            sweep.ask("the queue", where, kind, lambda: healthy.judge(stage, root, None, queues=[other if same(one, queues[-1]) else one for one in queues], published=published()), list)
            (root / "reported").unlink(missing_ok=True)
    events = [json.loads(line) for line in (root / "received").read_text(encoding="utf-8").splitlines()]
    for where, kind, word, row, place, value in changes(events, sweep.known):
        if not sweep.new("the receipts", where, kind, word, row):
            continue
        other = with_change(events, place, value)
        sweep.ask("the receipts", where, kind, lambda: healthy.judge(stage, root, None, received=other, published=published()), list)
        (root / "reported").unlink(missing_ok=True)
    still_quiet(healthy, stage, root)


def same(a, b):
    return life.same(a, b)


@pytest.mark.parametrize("stage", life_replay.JUDGED)
def test_the_healthy_life_draws_no_objection(healthy, stage):
    root = healthy.lay(stage)
    assert healthy.judge(stage, root) == []
    if stage not in ("continue", "inspect-last"):
        url = next(url for url in healthy.urls(stage) if url.endswith("/results"))
        part = around(healthy.urls(stage), url, healthy.base)
        assert healthy.judge(stage, healthy.lay(stage, part), part) == []


def every_change(healthy, capsys, stage, source=None):
    """Each change draws an objection or stands in the table."""
    number, sweep = int(os.environ.get("LIFE_SWEEP_PROCS") or 4), Sweep(healthy, stage)
    parts = [(healthy.root / f"share-{i}", stage, source, groups, source is None and i == 0) for i, groups in enumerate(shares(healthy, stage, source, number))]
    if number == 1:
        done = [one_share(*parts[0])]
    else:
        with multiprocessing.get_context("fork").Pool(number) as pool:
            done = pool.starmap(one_share, parts, chunksize=1)
    for silent, count, fields in done:
        sweep.count.update(count)
        sweep.fields |= fields
        for key, n in silent.items():
            sweep.silent[key] = sweep.silent.get(key, 0) + n
    name = source or stage
    with capsys.disabled():
        print(f"\nSWEEP {name}: fields {len(sweep.fields)}, changes {sum(n for kind, n in sweep.count.items() if kind not in BESIDE)} "
              f"{dict(sorted((kind, n) for kind, n in sweep.count.items() if kind not in BESIDE))}, objections {sweep.count['objections']}, silent {sum(sweep.silent.values())}, "
              f"addresses asked with the whole stage {sweep.count['asked of the whole stage']}")
        assert sweep.count["asked of the whole stage"] <= 20
    if folder := os.environ.get("LIFE_SWEEP_OUT"):
        with open(os.path.join(folder, f"sweep-{name}.json"), "w", encoding="utf-8") as stream:
            json.dump([[*key, n] for key, n in sorted(sweep.silent.items())], stream, ensure_ascii=False, indent=0)
    table = SILENT.get(name, {})
    unexplained = [key for key in sweep.silent if not any(entry_of(entry, key) for entry in table)]
    if unexplained:
        fields = {}
        for group, where, kind in sorted(unexplained):
            fields.setdefault(group, {}).setdefault(where, []).append(kind)
        pytest.fail(f"{len(unexplained)} changes without an objection that the table does not name:\n" + "\n".join(
            f"{group}: " + "; ".join(f"{where} ({', '.join(kinds)})" for where, kinds in places.items()) for group, places in fields.items()))
    unused = [entry for entry in table if not any(entry_of(entry, key) for key in sweep.silent)]
    assert MODE == "few" or not unused, unused


NAMED = re.compile(r'"?([0-9a-f]{8,64}|[a-z]+_[0-9a-f]{16,32})"?|[0-9]{7,}|\d{4}-\d\d-\d\dT.*')


def named_alike(healthy, stage):
    """[the places in different answers of a stage that name the same thing]: a revision, an id, a number of a delivery, a moment. A
    count is not looked for, since small numbers are equal by chance: what counts have to be equal is the matter of the rules."""
    places = {}
    for url in healthy.urls(stage):
        status, text, head = healthy.answers[stage][url][-1]
        body = read(url, text)[0] if status == 200 else None
        group = group_of(url)
        for where, value in (*leaves(body), *((name, value.strip('"')) for name, value in head.items())):
            if type(value) is int and value >= 10 ** 6 or isinstance(value, str) and NAMED.fullmatch(value):
                places.setdefault(value, set()).add((group, where))
    return {frozenset(found) for found in places.values() if len({group for group, _ in found}) > 1}


def leaves(body, path=""):
    for key, value in body.items() if isinstance(body, dict) else enumerate(body) if isinstance(body, list) else ():
        where = path + ("[]" if isinstance(body, list) else "." + life.named(key))
        yield from leaves(value, where) if isinstance(value, (dict, list)) else [(where, value)]


@pytest.mark.parametrize("stage", [one for one in life_replay.JUDGED if one not in ("continue", "inspect-last")])
def test_what_two_answers_name_together(healthy, stage, capsys):
    """Every such place is changed alone by the sweep of its stage. Here they are listed, so that a pair that nobody thought of is seen."""
    alike = named_alike(healthy, stage)
    pairs = {(one, other) for found in alike for one in found for other in found if one < other and one[0] != other[0]}
    with capsys.disabled():
        print(f"\nPAIRS {stage}: {len(alike)} sets of places that name one thing, {len(pairs)} pairs of places in two answers")
    if folder := os.environ.get("LIFE_SWEEP_OUT"):
        with open(os.path.join(folder, f"pairs-{stage}.json"), "w", encoding="utf-8") as stream:
            json.dump(sorted(sorted(map(list, found)) for found in alike), stream, ensure_ascii=False, indent=0)
    forecast = life.MODEL + "/routing-forecast"
    known = [((life.PROJECT, "etag"), (forecast, ".settingsRevision")), ((life.MODEL + "/evaluations", "[].id"), (forecast, ".evaluationId"))]
    for one, other in known:
        assert any({one, other} <= found for found in alike), (one, other)


def entry_of(entry, key):
    group, where, kinds = entry
    return re.fullmatch(group, key[0]) and re.fullmatch(where, key[1]) and (kinds is None or key[2] in kinds)


# One test for each stage: the hosted lane takes names without parameters, and gives each a process of its own.
def test_every_change_at_compare(healthy, capsys):
    every_change(healthy, capsys, "compare")


def test_every_change_at_compare_against_another_before(healthy, capsys):
    every_change(healthy, capsys, "compare", "before")


def test_every_change_at_continue(healthy, capsys):
    every_change(healthy, capsys, "continue")


def test_every_change_at_return(healthy, capsys):
    every_change(healthy, capsys, "return")


def test_every_change_at_restore_1(healthy, capsys):
    every_change(healthy, capsys, "restore-1")


def test_every_change_at_restore_2(healthy, capsys):
    every_change(healthy, capsys, "restore-2")


def test_every_change_at_remove(healthy, capsys):
    every_change(healthy, capsys, "remove")


def test_every_change_at_reinstall(healthy, capsys):
    every_change(healthy, capsys, "reinstall")


def test_every_change_at_inspect_last(healthy, capsys):
    every_change(healthy, capsys, "inspect-last")

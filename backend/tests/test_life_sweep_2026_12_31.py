"""The comparison of the customer journey, asked about every value that it reads (docs/rebuild/customer-life-2026-12-30.md, section 18).

The answers of one healthy life (life_replay.py) go through the comparison of each stage. Then one value alone is another one of its
kind, or one field or line is gone, and the stage is judged again. Each change either draws an objection, or its field stands in
``SILENT`` with the reason why the change is no wrong pass, no wrong number and no lost record. There is no third outcome, and an entry
that no change needs is an error too. The cases are made from the answers, so a new field of the product enters by itself.

``LIFE_SWEEP=whole`` changes every place. Without it, each kind of place is asked once for each value of its kind."""
from collections import Counter
import csv
import io
import json
import os
import re

import pytest

from backend.tests import life_replay
from scripts.acceptance import customer_api as life

WHOLE = os.environ.get("LIFE_SWEEP") == "whole"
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


def changes(body, known, path="", place=()):
    """(the kind of place, the kind of change, a word for the value, the place, what to put there) of everything in an answer."""
    if isinstance(body, dict):
        for key, value in body.items():
            where, to = f"{path}.{life.named(key)}", (*place, key)
            yield where, GONE, "", to, GONE
            kind, made = others(value)
            if value is None and key in known:
                kind, made = "nothing", [known[key]]
            for one in made:
                yield where, kind, f"{value if kind in ('verdict', 'yes or no') else bool(value)} -> {one if kind in ('verdict', 'yes or no') else ''}{'more' if kind == 'number' and isinstance(one, int) and one > value else ''}", to, one
            yield from changes(value, known, where, to)
    elif isinstance(body, list):
        for i, value in enumerate(body):
            where, to = path + "[]", (*place, i)
            yield where, GONE, "", to, GONE
            for one in others(value)[1]:
                yield where, others(value)[0], "", to, one
            yield from changes(value, known, where, to)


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
REASONS = {}
SILENT = {}


@pytest.fixture(scope="module")
def healthy(tmp_path_factory):
    return life_replay.Life(tmp_path_factory.mktemp("life"))


def around(asked, url):
    """The addresses that a rule reads beside this one: the project of the model, and the pages that name the same evaluation."""
    project = re.match(r"/api/v2/projects/[^/?]+", url)
    model = re.match(r"/api/v2/projects/[^/]+/models/[^/]+", url)
    return [one for one in asked if one == url or project and (one in (project[0], project[0] + "/models") or one.startswith(project[0] + "/models/") and one.endswith(NEEDED[2:6]))]


class Sweep:
    def __init__(self, healthy, stage):
        self.life, self.stage, self.known, self.silent, self.count = healthy, stage, kinds_of_keys(), {}, Counter()
        self.seen, self.fields = set(), set()

    def ask(self, group, where, kind, word, judge, whole):
        """``judge``: the objections with the change, of the part that it is in. ``whole``: the same of the whole stage."""
        if not WHOLE and (group, where, kind, word) in self.seen:
            return
        self.seen.add((group, where, kind, word))
        self.fields.add((group, where))
        self.count[kind] += 1
        if judge() or whole():
            self.count["objections"] += 1
        else:
            self.silent.setdefault((group, where, kind), 0)
            self.silent[group, where, kind] += 1


def sweep_answers(sweep, source=None):
    """The answers of the stage, or (``source``) the saved ones that it is held against."""
    stage, healthy = sweep.stage, sweep.life
    snapshot = stage not in ("continue", "inspect-last")
    told = healthy.answers[source or stage]
    asked = healthy.urls("remove" if stage in ("remove", "reinstall") else "before") if snapshot else [url for url in told]
    root = healthy.lay(stage)
    published = saved(healthy, root)
    for url in asked:
        status, text, _ = told[url][-1]
        if status != 200:
            continue
        body, write = read(url, text)
        if body is None:
            continue
        group = life.grouped(url)
        group = re.sub("/report-jobs/[^/]+", "/report-jobs/*", re.sub(r"/(snapshots|evaluation-sheets|jobs|trainings)/[^/?]+", r"/\1/*", group))
        part = around(asked, url) if snapshot else None
        small = healthy.lay(stage, part) if snapshot else root
        i = part.index(url) if snapshot else None
        for where, kind, word, place, value in changes(body, sweep.known):
            if place == ("items",) and url.endswith(("format=csv", ".csv", "format=jsonl")):
                continue   # the rows of a file have no name of their own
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
            sweep.ask(group, where, kind, word, judge, whole)
            (small / "reported").unlink(missing_ok=True)
        head = told[url][-1][2]
        for name, value in head.items() if snapshot and not source else ():   # the number of the settings that the project answers with
            for one in others(value)[1]:
                sweep.ask(group, name, "revision", "", lambda: healthy.judge(stage, small, part, published=published(), heads={url: head | {name: one}}),
                          lambda: healthy.judge(stage, healthy.lay(stage), None, published=published(), heads={url: head | {name: one}}))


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
        for where, kind, word, place, value in changes(queues[-1], sweep.known):
            other = with_change(queues[-1], place, value)
            sweep.ask("the queue", where, kind, word, lambda: healthy.judge(stage, root, None, queues=[other if same(one, queues[-1]) else one for one in queues], published=published()), list)
            (root / "reported").unlink(missing_ok=True)
    events = [json.loads(line) for line in (root / "received").read_text(encoding="utf-8").splitlines()]
    for where, kind, word, place, value in changes(events, sweep.known):
        other = with_change(events, place, value)
        sweep.ask("the receipts", where, kind, word, lambda: healthy.judge(stage, root, None, received=other, published=published()), list)
        (root / "reported").unlink(missing_ok=True)


def same(a, b):
    return life.same(a, b)


@pytest.mark.parametrize("stage", life_replay.JUDGED)
def test_the_healthy_life_draws_no_objection(healthy, stage):
    root = healthy.lay(stage)
    assert healthy.judge(stage, root) == []
    if stage not in ("continue", "inspect-last"):
        url = next(url for url in healthy.urls(stage) if url.endswith("/results"))
        part = around(healthy.urls(stage), url)
        assert healthy.judge(stage, healthy.lay(stage, part), part) == []


def every_change(healthy, capsys, stage, source=None):
    """Each change draws an objection or stands in the table."""
    sweep = Sweep(healthy, stage)
    sweep_answers(sweep, source)
    if source is None:
        sweep_queue(sweep)
    name = source or stage
    with capsys.disabled():
        print(f"\nSWEEP {name}: fields {len(sweep.fields)}, changes {sum(n for kind, n in sweep.count.items() if kind != 'objections')} "
              f"{dict(sorted((kind, n) for kind, n in sweep.count.items() if kind != 'objections'))}, objections {sweep.count['objections']}, silent {sum(sweep.silent.values())}")
    if folder := os.environ.get("LIFE_SWEEP_OUT"):
        with open(os.path.join(folder, f"sweep-{name}.json"), "w", encoding="utf-8") as stream:
            json.dump([[*key, n] for key, n in sorted(sweep.silent.items())], stream, ensure_ascii=False, indent=0)
    table = SILENT.get(name, {})
    unexplained = [key for key in sweep.silent if not any(entry_of(entry, key) for entry in table)]
    if unexplained:
        pytest.fail(f"{len(unexplained)} fields can change without an objection, and the table does not name them:\n" + "\n".join(" ".join(map(str, key)) for key in sorted(unexplained)))
    unused = [entry for entry in table if not any(entry_of(entry, key) for key in sweep.silent)]
    assert not unused, unused


NAMED = re.compile(r'"?([0-9a-f]{8,64}|[a-z]+_[0-9a-f]{16,32})"?|[0-9]{7,}|\d{4}-\d\d-\d\dT.*')


def named_alike(healthy, stage):
    """[the places in different answers of a stage that name the same thing]: a revision, an id, a number of a delivery, a moment. A
    count is not looked for, since small numbers are equal by chance: what counts have to be equal is the matter of the rules."""
    places = {}
    for url in healthy.urls(stage):
        status, text, head = healthy.answers[stage][url][-1]
        body = read(url, text)[0] if status == 200 else None
        group = re.sub(r"/(snapshots|evaluation-sheets|jobs|trainings|report-jobs)/[^/?]+", r"/\1/*", life.grouped(url))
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

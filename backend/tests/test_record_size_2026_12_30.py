"""R696: a record must not grow with the number of photos before it.

A line camera sends the same kind of part all day, so nearly every photo looks like the ones before it. The cases go
through the real path of a watch (a folder, its worker, the ledger); only the answer of the model is fixed.

``MODU_RECORD_SIZE_PHOTOS=100,1000,5000 python -m pytest -s -k grows backend/tests/test_record_size_2026_12_30.py`` prints
the measured law."""
import io
import json
import marshal
import os
import random
import sqlite3
import time
from contextlib import closing
from types import SimpleNamespace

import pytest
from PIL import Image

from backend.api.v2 import decision_records, evaluation_records, evidence_check, field_evidence, field_links, inspection, sheet_changes
from backend.tests.test_answer_of_the_model_2026_12_25 import GOOD, judging, known_inputs, plant, run_id, team  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_field_evidence import config, confirm, inspect
from backend.tests.test_inspection_runs import terminal

COUNTS = tuple(int(n) for n in os.environ.get("MODU_RECORD_SIZE_PHOTOS", "40,120").split(","))
# The first count is one at which a record already names as many bundles as it may (more than 5 full ones).
# What one more photo may add between the first and the last of ``COUNTS``: digits of its number and of its times.
SLACK = 64


def part(number):
    """Another photo of the same kind of part: other bytes, the same look."""
    image = Image.linear_gradient("L").resize((64, 64)).rotate(90).convert("RGB")
    image.putpixel((0, 0), (number % 256, number // 256 % 256, number // 65536))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def camera(plant, monkeypatch, tmp_path_factory):  # noqa: F811
    """A watched folder. ``send(first, last)`` puts photos in and waits until every one of them has its record."""
    place = tmp_path_factory.mktemp("place")
    folder, folders = place / "camera", place / "folders.json"
    folder.mkdir()
    folders.write_text(json.dumps({"input": {"camera": str(folder)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(folders))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setattr(inspection, "load_watch_model", lambda *_: None)
    judging(monkeypatch, plant.project, GOOD["classification"])
    sent = plant.manager.post(plant.base + "/models/model/inspections/watch", json=dict(folder="camera", quietSeconds=.1))
    assert sent.status_code == 202, sent.text
    run = plant.base + "/inspections/" + sent.json()["id"]

    def send(first, last):
        for number in range(first, last):
            temporary = folder / f"{number:06}.tmp"
            temporary.write_bytes(part(number))
            temporary.replace(folder / f"{number:06}.png")
        deadline = time.monotonic() + 60 + 2 * (last - first)
        while (answer := plant.manager.get(run)).status_code != 200 or answer.json()["processed"] < last:
            # 429 and 503 ask the page to come back; anything else is no answer of a running watch.
            assert answer.status_code in (200, 429, 503) and time.monotonic() < deadline, (answer.status_code, answer.text)
            time.sleep(.5)

    send.run, send.plant = run, plant
    yield send
    plant.manager.post(run + "/cancel").raise_for_status()
    terminal(plant.manager, run)


def sizes(camera):
    """Bytes of the newest record's body, of its ``photos.result`` and of its row in the count, and the bytes per record of
    everything the ledger keeps of the units (``units``)."""
    plant, run = camera.plant, run_id(camera.run)  # noqa: F811
    root = inspection.home(plant.project) / run
    with decision_records.connection(plant.directory) as db:
        identifier, body, raw = db.execute("""select id,length(cast(body as blob)),body from mes.decisions
                                              where json_extract(body,'$.fieldAssignment.key') is not null
                                              order by rowid desc limit 1""").fetchone()
        columns = [name for _, name, *_ in db.execute("pragma mes.table_info(field_tally_rows)")]
        tally, = db.execute(f"""select {'+'.join(f"coalesce(length(cast({name} as blob)),0)" for name in columns)}
                                from mes.field_tally_rows where id=?""", (identifier,)).fetchone()
        records, bodies = db.execute("select count(*),sum(length(cast(body as blob))) from mes.decisions").fetchone()
    with closing(sqlite3.connect((root / "run.sqlite").as_uri() + "?mode=ro", uri=True)) as own:
        result, = own.execute("select length(cast(result as blob)) from photos where id=?",
                              (identifier.rpartition("-")[2],)).fetchone()
    return dict(body=body, result=result, tally=tally, links=len(json.loads(raw)["fieldAssignment"].get("linkedBundles", [])),
                meanBody=bodies // records)


def test_the_photos_of_these_cases_look_alike():
    looks = [int(field_evidence.fingerprint(part(number)), 16) for number in (0, 1, 255, 256, 4999, 65536)]
    assert all((looks[0] ^ look).bit_count() <= 4 for look in looks) and len({part(n) for n in range(300)}) == 300


def test_no_record_grows_with_the_photos_before_it(camera):
    law, before = {}, 0
    for count in COUNTS:
        camera(before, count)
        law[count], before = sizes(camera), count
        print(f"RESULT n={count} {json.dumps(law[count])} load={os.getloadavg()[0]:.1f}", flush=True)
    first, last = law[COUNTS[0]], law[COUNTS[-1]]
    for name in ("body", "result", "tally"):
        assert last[name] <= first[name] + SLACK, (name, law)


# ------------------------------------------------------------------ what the links are for

def lots(db, cfg, count):
    """``count`` numbered parts, and a second photo of each with a look of its own: no two are alike (six bits), and a photo
    without any of these bits is like every one (three bits)."""
    first = [inspect(db, cfg, f"p{n:03}", group=f"part-{n}") for n in range(count)]
    return first + [inspect(db, cfg, f"q{n:03}", digest=f"p{n:03}", visual=f"{0b111 << 3 * n:016x}") for n in range(count)]


def parts(rows):
    """Which bundles are one part, as sets: the name that stands for a part does not matter."""
    of = {}
    own = {row["fieldAssignment"]["bundle"] for row in rows}
    for bundle, unit in field_evidence.unified_bundles(rows).items():
        if bundle in own:
            of.setdefault(unit, set()).add(bundle)
    return {frozenset(members) for members in of.values()}


def proven(db, cfg):
    """The kept count, the definition and the comparison of a start say the same, and that one ends."""
    key = cfg["key"]
    assert field_evidence.read(db, key) == field_evidence._recount(db, key, cfg.get("reentryAt"))
    rule, = db.execute("select rule from mes.field_tallies where key=?", (key,)).fetchone()
    assert not [identifier for identifier, different in evidence_check._rows(db, {key: rule}, "", inline=True) if different]
    assert not [unit for unit in list(evidence_check._unit_ids(db, 0)) if evidence_check._unit(db, unit)]


def in_the_earlier_form(monkeypatch):
    """``assign`` as it was until 2026-12-30: the record names every bundle it matched, and nothing is stored beside it."""
    matching, assign, found = field_evidence._matching_bundles, field_evidence.assign, []

    def match(*args):
        found.append(matching(*args))
        return found[-1]

    def written(db, *args, **more):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(field_links, "join", lambda db, bundle, others, *, new: (bundle, []))
            patch.setattr(field_evidence, "_matching_bundles", match)
            item = assign(db, *args, **more)
        matches, full = found.pop()
        item.pop("linkedBundleCount", None)
        return dict(item, linkedBundles=sorted((matches.keys() | full) - {item["bundle"]}))
    monkeypatch.setattr(field_evidence, "assign", written)


@pytest.mark.parametrize("seed", range(4))
def test_the_same_photos_are_one_part_as_when_each_record_named_all_of_them(tmp_path, monkeypatch, seed):
    """After every photo, decision and withdrawal: the parts are those of the earlier form, whose links are kept here beside
    the ledger as the earlier version wrote them into each record."""
    chance, cfg, whole, items = random.Random(seed), config(), {}, []
    matching, seen = field_evidence._matching_bundles, []
    monkeypatch.setattr(field_evidence, "_matching_bundles", lambda *args: seen.append(matching(*args)) or seen[-1])
    looks = ["0000", "00ff", "ff00", "ffff", "000f", "0ff0"]   # the fifth ties the first two; the others are far apart
    with decision_records.connection(tmp_path) as db:
        for step in range(90):
            digest = f"same-{chance.randrange(6)}" if chance.random() < .15 else None
            item = inspect(db, cfg, f"p{step:03}", digest=digest, passed=chance.random() < .6, score=.5,
                           group=f"part-{chance.randrange(12)}" if chance.random() < .4 else None, visual=chance.choices(looks, (4, 4, 1, 1, 4, 1))[0])
            matches, full = seen.pop()
            bundle = item["fieldAssignment"]["bundle"]
            whole[item["decisionId"]] = sorted((matches.keys() | full) - {bundle})
            items.append(item)
            if chance.random() < .5:
                confirm(db, chance.choice(items), chance.choice(["NG", "OK", None]))
            rows = list(field_evidence._records(db, cfg["key"]))
            earlier = [dict(row, bundleGroups=[], fieldAssignment={
                **{k: v for k, v in row["fieldAssignment"].items() if k != "bundleGroup"},
                "linkedBundles": whole[row["decisionId"]]}) for row in rows]
            assert parts(rows) == parts(earlier), step
            assert field_evidence.summarize(rows) == field_evidence.summarize(earlier), step
            assert field_evidence.read(db, cfg["key"]) == field_evidence.summarize(earlier), step
            assert all(len(row["fieldAssignment"]["linkedBundles"]) <= field_links.NAMED for row in rows)
        proven(db, cfg)
        assert max(map(len, whole.values())) > field_links.NAMED


def test_a_photo_that_ties_many_groups_makes_them_one_part_and_names_a_few(tmp_path):
    """Nine confirmed defects are nine catches. One photo that looks like all of them makes them one."""
    cfg = config()
    with decision_records.connection(tmp_path) as db:
        for item in lots(db, cfg, 9):
            confirm(db, item, "NG")
        assert field_evidence.read(db, cfg["key"])["caught"] == 9
        before = db.execute("select id,body from mes.decisions order by id").fetchall()
        item = inspect(db, cfg, "tie", visual="0" * 16)
        confirm(db, item, "NG")
        tie = item["fieldAssignment"]
        names = {tie["bundle"], *tie["linkedBundles"]}
        assert len(tie["linkedBundles"]) == field_links.NAMED and tie["linkedBundleCount"] == 8 and len(names) == 5
        assert field_evidence.read(db, cfg["key"])["caught"] == 1
        proven(db, cfg)
        # Eight joinings, one row each, and not a byte of an earlier record.
        assert db.execute("select count(*) from mes.field_bundle_links").fetchone()[0] == 8
        assert db.execute("select id,body from mes.decisions where id!='tie' order by id").fetchall() == before
        # The photo that tied them can be damaged or taken back: the parts stay one, as when each record named all.
        db.execute("""update mes.decisions set body=json_set(body,'$.fieldAssignment.linkedBundles',json('[]'))
                      where id='tie'""")
        assert field_evidence._recount(db, cfg["key"], None)["caught"] == 1


def test_records_of_both_forms_are_one_part_and_the_earlier_ones_stay_as_they_are(tmp_path, monkeypatch):
    cfg = config()
    with decision_records.connection(tmp_path) as db:
        with monkeypatch.context() as earlier:
            in_the_earlier_form(earlier)
            old = [inspect(db, cfg, f"a{n:03}", visual="0000") for n in range(40)]
        assert len(old[-1]["fieldAssignment"]["linkedBundles"]) == 7 and "bundleGroup" not in old[-1]["fieldAssignment"]
        for item in old:
            confirm(db, item, "NG")
        bodies = db.execute("select id,body from mes.decisions order by id").fetchall()
        assert field_evidence.read(db, cfg["key"])["caught"] == 1
        proven(db, cfg)
        assert not db.execute("select 1 from mes.field_bundle_links").fetchone()   # nothing is converted at a start
    with decision_records.connection(tmp_path) as db:
        for n in range(12):
            confirm(db, inspect(db, cfg, f"b{n:03}", visual="0000"), "NG")
            assert field_evidence.read(db, cfg["key"])["caught"] == 1
            proven(db, cfg)
        rows = list(field_evidence._records(db, cfg["key"]))
        assert len(parts(rows)) == 1 and len(rows) == 52
        # Each earlier bundle got its one row with the first new photo that matched it, and its record is what it was.
        bundles = {row["fieldAssignment"]["bundle"] for row in rows}
        assert db.execute("select count(*) from mes.field_bundle_links").fetchone()[0] == len(bundles) - 1
        assert db.execute("select id,body from mes.decisions where id<'b' order by id").fetchall() == bodies


def test_what_a_record_and_the_ledger_keep_of_a_group_is_bounded(tmp_path):
    cfg = config()
    with decision_records.connection(tmp_path) as db:
        for n in range(200):
            inspect(db, cfg, f"p{n:03}", visual="0000")
        rows = [json.loads(body)["fieldAssignment"] for body, in db.execute("select body from mes.decisions")]
        bundles = {a["bundle"] for a in rows}
        assert len(bundles) == 40 and max(len(a["linkedBundles"]) for a in rows) == field_links.NAMED
        # Its bundle, its group, the named ones, its bytes and its number: 12 bytes each.
        assert db.execute("select max(length(names)) from mes.field_tally_rows").fetchone()[0] <= 12 * (field_links.NAMED + 4)
        assert db.execute("select count(*) from mes.field_bundle_links").fetchone()[0] == len(bundles) - 1
        assert db.execute("select count(distinct parent) from mes.field_bundle_links").fetchone()[0] == 1
        proven(db, cfg)


def test_the_way_to_a_group_stays_short_whatever_the_order_of_joining(tmp_path):
    chance = random.Random(7)
    with decision_records.connection(tmp_path) as db:
        names = [f"{chance.getrandbits(128):032x}" for _ in range(2048)]
        left = names[:]
        while len(left) > 1:
            one, other = left.pop(), chance.choice(left)
            field_links.join(db, one, [other], new=False)
            assert field_links.group(db, one) == field_links.group(db, other)
        assert len({field_links.group(db, name) for name in names}) == 1
        assert max(len(field_links.above(db, field_links.name_of(name))) for name in names) <= 40
        # A damaged table can hold a circle. Whoever reads it comes back.
        root = field_links.group(db, names[0])
        db.execute("insert into mes.field_bundle_links(name,bundle,parent) values(?,?,?)", (field_links.name_of(root), root, names[0]))
        assert field_links.group(db, names[0])


@pytest.mark.parametrize("damage", ["delete from mes.field_tally_names where unit=1 and name in (select name from mes.field_tally_names limit 3)",
                                    "update mes.field_tally_names set unit=77 where name in (select name from mes.field_tally_names limit 2)",
                                    "update mes.field_tally_rows set unit=99 where id>'p030'"])
def test_a_start_puts_a_damaged_count_of_a_group_right(tmp_path, damage):
    cfg = config()
    with decision_records.connection(tmp_path) as db:
        for n in range(60):
            confirm(db, inspect(db, cfg, f"p{n:03}", visual="0000" if n % 2 else "ffff"), "NG")
        db.execute(damage)
        rule, = db.execute("select rule from mes.field_tallies").fetchone()
        evidence_check.verify_here(db, {cfg["key"]: rule})
        assert field_evidence.read(db, cfg["key"])["caught"] == 2
        proven(db, cfg)


def test_an_evaluation_sheet_joins_the_bundles_that_no_record_names(tmp_path):
    cfg = config()
    with decision_records.connection(tmp_path) as db:
        first = lots(db, cfg, 9)[:9]
        inspect(db, cfg, "tie", visual="0" * 16)
        items = [dict(decisionId=i["decisionId"], photoHash=i["photoHash"], partId=None,
                      fieldAssignment=dict(i["fieldAssignment"], group=None)) for i in first]
        picture = lambda item: item["photoHash"]  # noqa: E731
        apart = evaluation_records.units_of(items, picture)
        unit = evaluation_records.unit_lookup(items, picture, joined=field_links.pairs(db))
        assert len(set(apart.values())) == 9 and len({unit(item) for item in items}) == 1
        alone = evaluation_records.unit_lookup(items, picture, looks=False, joined=field_links.pairs(db))
        assert len({alone(item) for item in items}) == 9   # a look only takes evidence away


def test_a_saved_sheet_notices_a_photo_that_joins_its_part_through_another_group(tmp_path):
    """The chosen photo names its own group. A later photo puts that group under another one and names a few."""
    cfg = config()
    with decision_records.connection(tmp_path) as db, closing(sqlite3.connect(":memory:")) as index:
        a = inspect(db, cfg, "a", group="part-a")["fieldAssignment"]
        b = inspect(db, cfg, "b", group="part-b")["fieldAssignment"]
        view = SimpleNamespace(index=index, joined=field_links.last(db))
        index.execute("create table chosen(tag blob primary key) without rowid")
        tags = {a["bundle"]: b["bundle"], b["bundle"]: a["bundle"]}
        root, (under,) = field_links.join(db, a["bundle"], [b["bundle"]], new=False)
        index.execute("insert into chosen values(?)", (marshal.dumps(("bundle", under), 2),))
        sheet_changes.Snapshot._follow(view, db)
        assert root == tags[under] and view.joined == field_links.last(db)
        assert index.execute("select 1 from chosen where tag=?", (marshal.dumps(("bundle", root), 2),)).fetchone()


def test_a_ledger_without_the_table_is_read_as_its_records_say(tmp_path, monkeypatch):
    """A ledger of an earlier version that is only looked at. The first write of this version adds the table, and no record."""
    cfg = config()
    with decision_records.connection(tmp_path) as db:
        in_the_earlier_form(monkeypatch)
        for n in range(12):
            inspect(db, cfg, f"p{n:03}", visual="0000")
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db, db:
        db.execute("drop table field_bundle_links")
        bodies = db.execute("select id,body from decisions order by id").fetchall()
    with decision_records.preview_connection(tmp_path, as_is=True) as db:
        assert not field_links.kept(db) and not list(field_links.pairs(db)) and not field_links.last(db)
        assert len(parts(list(field_evidence._records(db, cfg["key"])))) == 1
    with decision_records.connection(tmp_path) as db:
        assert field_links.kept(db) and not field_links.last(db)
        assert db.execute("select id,body from mes.decisions order by id").fetchall() == bodies
        proven(db, cfg)

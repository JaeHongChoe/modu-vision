"""One part never lies on both sides: the file, the picture and every number a line photo was sent under
(rulings on L-1 and L-5 to L-7 of docs/rebuild/crosscheck-lineorig-round2-2026-12-22.md)."""
from contextlib import contextmanager
from io import BytesIO
import threading
import time

import pytest
from PIL import Image

from backend import kept_line_photos
from backend.api.v2 import anomaly, decision_records, field_learning, line_originals as photos, pass_stops, store, verdicts
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_lineorig_2026_12_22 import candidate, freeze, ledger, member_of
from backend.tests.test_line_originals import fresh, line, sha  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


def other_file(data):
    """The same picture written again: other bytes, the same pixels."""
    with Image.open(BytesIO(data)) as image:
        out = BytesIO()
        image.save(out, "BMP")
    return out.getvalue()


def listed(line, **params):
    return line.api.get(line.base + "/field/line-photos", params=params).json()["items"]


def refused(answer, code, details=True):
    assert answer.status_code == 409 and answer.json()["code"] == code, answer.text
    return answer.json()["message"]


def test_the_same_picture_in_another_file_does_not_enter_the_other_side(line):
    first = png(81)
    a = line.confirmed(first, partId="one")
    b = line.confirmed(other_file(first), name="part.bmp", partId="two")
    assert sha(first) != sha(other_file(first))
    assert freeze(line, a).status_code == 200
    assert "같은 부품" in refused(candidate(line, b), "reserved_holdout")
    assert not store.read_state(line.project)["photos"]


def test_a_picture_in_the_catalogue_is_not_frozen_from_another_file(line):
    first = png(82)
    a = line.confirmed(first, partId="one")
    b = line.confirmed(other_file(first), name="part.bmp", partId="two")
    assert candidate(line, a).status_code == 200
    answer = freeze(line, b)
    assert answer.status_code == 409 and "이미 프로젝트" in answer.json()["message"]
    assert not store.read_state(line.project).get("fieldHoldout")


def two_answers(line):
    """One picture in two files of one part: a person rejected the first and passed the second."""
    first = png(83)
    a = line.confirmed(first, "NG", partId="one")
    b = line.confirmed(other_file(first), "OK", name="part.bmp", partId="one")
    ids = [a["decisionId"], b["decisionId"]]
    return b, lambda: line.field("holdout", decisionIds=ids, decisionRevisions=dict.fromkeys(ids, 1))


def test_two_files_of_one_picture_with_two_answers_are_not_frozen(line):
    """The pass reads as a re-check everywhere while the same picture is rejected (``rejected_elsewhere`` of
    ``pass_stops``), so it is no confirmed photo."""
    passed, freeze_both = two_answers(line)
    refused(freeze_both(), "line_not_confirmed")
    assert not store.read_state(line.project).get("fieldHoldout")
    with decision_records.connection(store.v2_dir(line.project)) as db:
        stops = pass_stops.Stops(line.project, store.metadata(line.project)[0], db)
        assert stops.reason(ledger(line, passed)) == verdicts.CONFLICT
    shown, = (row["decision"] for row in listed(line) if row["decision"]["decisionId"] == passed["decisionId"])
    assert (shown["verdict"], shown["reasons"]) == ("재검", [verdicts.CONFLICT])


def test_two_answers_for_one_picture_are_compared_under_the_lock_as_well(line, monkeypatch):
    """The second line behind the rule above, which normally answers first: without that condition the two answers are
    compared with each other under the project's lock."""
    _, freeze_both = two_answers(line)
    monkeypatch.setattr(pass_stops, "CONDITIONS", tuple(
        one for one in pass_stops.CONDITIONS if one.name != "rejected_elsewhere"))
    refused(freeze_both(), "conflicting_truth")
    assert not store.read_state(line.project).get("fieldHoldout")


def test_a_number_from_a_record_that_was_never_chosen_counts(line):
    """The candidate was sent from a record without a number; the line had sent the same file with one."""
    a = line.confirmed(png(84))
    line.confirmed(png(84), partId="paired")
    c = line.confirmed(png(85), partId="paired")
    assert candidate(line, a).status_code == 200
    answer = freeze(line, c)
    assert answer.status_code == 409 and "같은 부품" in answer.json()["message"]


def test_a_repeat_keeps_the_numbers_known_before(line):
    a, b = line.confirmed(png(86)), line.confirmed(png(86), partId="paired")
    for item in (b, a):
        assert candidate(line, item).status_code == 200
    kept = store.read_state(line.project)["fieldCandidates"][sha(png(86))]
    assert kept["parts"] == ["paired"] and kept["partId"] == "paired"


def test_a_line_photo_without_a_number_stays_on_the_training_side(line):
    item, numbered = line.confirmed(png(87)), line.confirmed(png(88), partId="one")
    reasons = {row["decision"]["decisionId"]: row["holdoutReason"] for row in listed(line)}
    assert reasons[numbered["decisionId"]] is None
    assert reasons[item["decisionId"]] == field_learning.UNNUMBERED
    assert "부품 번호" in refused(freeze(line, item), "part_unnumbered")
    assert not store.read_state(line.project).get("fieldHoldout")
    assert candidate(line, item).status_code == 200


def test_an_evaluation_frozen_before_pictures_were_kept_still_blocks_the_picture(line):
    first = png(89)
    a = line.confirmed(first, partId="one")
    b = line.confirmed(other_file(first), name="part.bmp", partId="two")
    assert freeze(line, a).status_code == 200
    with store.transaction(line.project) as state:
        del state["fieldHoldout"][sha(first)]["pixelSha256"]
    refused(candidate(line, b), "reserved_holdout")


def test_the_split_keeps_one_picture_on_one_side():
    found = {f"{n:03}": dict(label="OK" if n % 2 else "NG", sha256=str(n), split=None, pixelSha256=f"same-{n // 4}")
             for n in range(80)}
    assert store.assign_splits({"photos": found})
    sides = {}
    for photo in found.values():
        sides.setdefault(photo["pixelSha256"], set()).add(photo["split"])
    assert all(len(side) == 1 for side in sides.values()) and len({*map(tuple, sides.values())}) == 3
    assert anomaly.part_groups(found)[0] == ["000", "001", "002", "003"]


def test_a_reference_outside_the_list_is_refused_in_one_way(line, team):  # noqa: F811
    """The answer is the same before and after a first opinion, and for a record that never existed."""
    reader = member_of(line, team, "inspector")
    with store.transaction(line.project) as state:
        state.update(secondCheckPercent=100, secondCheckBlind=True)
    pending, settled = line.send(png(91)), line.confirmed(png(92))

    def ask(did):
        answer = reader.get(line.base + "/field/line-photos", params={"after": did})
        return answer.status_code, answer.json()

    before = ask(pending["decisionId"])
    assert line.decide(pending, "OK").status_code == 200
    assert ask(pending["decisionId"]) == before == ask("no-such-record")
    assert before[0] == 422 and before[1]["code"] == "invalid_cursor"
    assert ask(settled["decisionId"])[0] == 200


def test_photos_of_the_line_are_read_before_the_lock(line, monkeypatch):
    """A folder that stands still while photos are frozen does not hold the lock that every answer takes."""
    item = line.confirmed(png(93), partId="one")
    assert photos.drain()  # until then the photo is read from memory, and nothing waits for the folder
    reached, go = threading.Event(), threading.Event()
    real = kept_line_photos.file_bytes

    def slow(*args, **kwargs):
        reached.set()
        assert go.wait(20)
        return real(*args, **kwargs)

    monkeypatch.setattr(kept_line_photos, "file_bytes", slow)
    answers = []
    work = threading.Thread(target=lambda: answers.append(freeze(line, item)))
    work.start()
    try:
        assert reached.wait(20)
        started = time.monotonic()
        with store.project_lock(line.project):
            assert time.monotonic() - started < 1
    finally:
        go.set()
        work.join(20)
    assert answers[0].status_code == 200, answers[0].text


def test_the_folder_does_not_hold_up_a_question_under_the_lock(line, monkeypatch):
    line.confirmed(png(94))
    assert photos.drain()
    digest = sha(png(94))
    directory = store.v2_dir(line.project)
    with decision_records.connection(directory) as db:
        assert kept_line_photos.is_kept_soon(db, digest)
        go = threading.Event()
        monkeypatch.setattr(kept_line_photos, "file_of", lambda *_: go.wait(20) and None)
        started = time.monotonic()
        try:
            assert kept_line_photos.is_kept_soon(db, digest, .2) is False
            assert time.monotonic() - started < 5
        finally:
            go.set()


@pytest.mark.parametrize("path", ["candidates", "holdout"])
def test_no_file_of_the_photo_folder_is_opened_under_the_lock(line, monkeypatch, path):
    """The index lies beside the photos. Who holds the project's lock must not wait for that folder."""
    item = line.confirmed(png(95), partId="one")
    if path == "candidates":
        assert freeze(line, line.confirmed(png(96), partId="two")).status_code == 200
    assert photos.drain()
    held, taken, under = threading.local(), [], []
    lock, index, read = store.project_lock, photos._index, kept_line_photos.file_bytes

    @contextmanager
    def watched(*args, **kwargs):
        with lock(*args, **kwargs) as value:
            held.depth = getattr(held, "depth", 0) + 1
            taken.append(1)
            try:
                yield value
            finally:
                held.depth -= 1

    def note(name, real):
        def call(*args, **kwargs):
            if getattr(held, "depth", 0):
                under.append(name)
            return real(*args, **kwargs)
        return call

    monkeypatch.setattr(store, "project_lock", watched)
    monkeypatch.setattr(photos, "_index", note("index", index))
    monkeypatch.setattr(kept_line_photos, "file_bytes", note("photo", read))
    assert (candidate if path == "candidates" else freeze)(line, item).status_code == 200
    assert taken and under == []

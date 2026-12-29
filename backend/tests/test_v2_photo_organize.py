"""Photo organisation (docs/manual/data-organize.md): tags, capture information, filtered search and snapshots.

All names and values are synthetic. Capture information only ever comes from EXIF, CSV or an explicit edit: a test
below checks that a date-like file name stays a plain name.
"""
from __future__ import annotations

import io
import json
import time
import unicodedata
from pathlib import Path

import pytest
from PIL import Image

from backend.tests.test_api_v2 import create, imported, photos, png, server, wait  # noqa: F401  (fixture)


def jpeg_with_exif(shade=90, make="TestMaker", model="TestMaker Cam 1", taken="2026:03:04 09:15:00") -> bytes:
    image = Image.new("RGB", (48, 48), (shade, 100, 120))
    exif = Image.Exif()
    exif[271], exif[272] = make, model
    exif.get_ifd(0x8769)[36867] = taken
    out = io.BytesIO()
    image.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def base(project):
    return f"/api/v2/projects/{project}"


def search(api, project, limit=100, with_ids=True, cursor=None, **condition):
    response = api.post(base(project) + "/photo-search",
                        json={"filter": condition, "limit": limit, "withIds": with_ids, "cursor": cursor})
    assert response.status_code == 200, response.text
    return response.json()


def apply(api, project, selection, expect=200, **change):
    response = api.post(base(project) + "/photo-organize/apply", json={"selection": selection, **change})
    assert response.status_code == expect, response.text
    return response.json()


@pytest.fixture
def project(server):
    _, api = server
    pid = create(api, "정리")
    imported(api, pid)  # OK-0..7, NG-0..7
    return pid


def by_name(api, pid):
    return {p["name"]: p for p in photos(api, pid, limit=500)["items"]}


def test_tags_and_info_filter_and_survive_label_moves(server, project):
    _, api = server
    names = by_name(api, project)
    ok = [names[f"OK-{i}.png"]["id"] for i in range(3)]
    assert apply(api, project, {"ids": ok}, addTags=["긁힘 의심", "재촬영"],
                 lot={"mode": "set", "value": "시험로트-07"}) == {"photos": 3}
    apply(api, project, {"ids": ok[:1]}, removeTags=["재촬영"], taken={"mode": "set", "value": "2026-02-03 10:20"})

    found = search(api, project, tags=["긁힘 의심"])
    assert found["matched"] == 3 and found["total"] == 16 and set(found["ids"]) == set(ok)
    assert found["labels"] == ["OK"] * 3 and len(found["items"]) == 3
    assert search(api, project, tags=["긁힘 의심", "재촬영"])["matched"] == 2
    assert search(api, project, tags=["긁힘 의심", "재촬영"], lot="시험로트-07")["matched"] == 2
    assert search(api, project, lot="시험로트-07 ")["matched"] == 3  # spacing and case are not identities
    assert search(api, project, untagged=True)["matched"] == 13
    assert search(api, project, missing="lot")["matched"] == 13
    assert search(api, project, takenFrom="2026-02-03", takenTo="2026-02-03")["ids"] == ok[:1]
    assert search(api, project, takenFrom="2026-02-04")["matched"] == 0
    assert search(api, project, takenTo="9999-12-31")["ids"] == ok[:1]
    assert search(api, project, takenFrom="9999-12-31", takenTo="9999-12-31")["matched"] == 0
    assert search(api, project, q="ng-")["matched"] == 8  # name search ignores case
    assert search(api, project, q="ng-", tags=["긁힘 의심"])["matched"] == 0

    facets = api.get(base(project) + "/photo-facets").json()
    assert facets["tags"][0] == {"value": "긁힘 의심", "count": 3}
    assert {"value": "재촬영", "count": 2} in facets["tags"]
    assert facets["lots"] == [{"value": "시험로트-07", "count": 3}] and facets["untagged"] == 13
    assert facets["missing"] == {"lot": 13, "camera": 16, "taken": 15}
    assert facets["taken"] == {"first": "2026-02-03T10:20:00", "last": "2026-02-03T10:20:00"}
    assert facets["batches"][0]["count"] == 16

    # Moving photos rewrites the catalogue rows; tags and capture information stay with the photo ID.
    revisions = {pid: names[f"OK-{i}.png"]["revision"] for i, pid in enumerate(ok)}
    moved = api.post(base(project) + "/photos/move", json={"ids": ok, "label": "NG", "revisions": revisions})
    assert moved.status_code == 200, moved.text
    again = search(api, project, tags=["긁힘 의심"])
    assert set(again["ids"]) == set(ok) and again["labels"] == ["NG"] * 3

    summary = api.post(base(project) + "/photo-organize/summary", json={"selection": {"filter": {"tags": ["긁힘 의심"]}}})
    assert summary.json()["photos"] == 3 and summary.json()["missing"] == {"lot": 0, "camera": 3, "taken": 2}

    # A filter selection reaches every match, not only one screen page.
    apply(api, project, {"filter": {"q": "ng-"}}, addTags=["야간"])
    assert search(api, project, tags=["야간"])["matched"] == 8
    apply(api, project, {"filter": {"tags": ["야간"]}}, removeTags=["야간"], lot={"mode": "clear"})
    assert search(api, project, tags=["야간"])["matched"] == 0
    assert search(api, project, lot="시험로트-07")["matched"] == 3  # the OK photos carried no 야간 tag


def test_filename_search_and_bulk_selection_use_the_same_korean_spelling(server):
    _, api = server
    pid = create(api)
    decomposed = unicodedata.normalize("NFD", "흠집")
    names = ["a_흠집.png", f"b_{decomposed}.png", "c_정상.png"]
    files = [("files", (name, png(31 + i))) for i, name in enumerate(names)]
    job = api.post(base(pid) + "/imports", files=files).json()
    assert wait(api, pid, job["id"])["state"] == "done"
    for word in ("흠집", decomposed):
        result = search(api, pid, q=word)
        assert result["matched"] == 2
        assert {p["name"] for p in result["items"]} == set(names[:2])
    change = apply(api, pid, {"filter": {"q": decomposed}}, addTags=["다시 확인"])
    assert change["photos"] == 2
    assert set(search(api, pid, tags=["다시 확인"])["ids"]) == set(result["ids"])


def test_search_pages_follow_the_filter(server, project):
    _, api = server
    first = search(api, project, limit=5, q="-")
    assert first["matched"] == 16 and len(first["items"]) == 5 and first["nextCursor"]
    seen = [p["id"] for p in first["items"]]
    cursor = first["nextCursor"]
    while cursor:
        page = search(api, project, limit=5, with_ids=False, cursor=cursor, q="-")
        assert page["ids"] is None and page["matched"] == 16
        seen += [p["id"] for p in page["items"]]
        cursor = page["nextCursor"]
    assert seen == first["ids"]
    narrow = search(api, project, limit=5, q="ok-")
    assert narrow["nextCursor"] is not None and all(p["name"].startswith("OK-") for p in narrow["items"])
    assert search(api, project, limit=0)["items"] == []


def test_refusals_change_nothing(server, project):
    _, api = server
    names = by_name(api, project)
    ids = [names["OK-0.png"]["id"]]
    for bad in ("", "a;b", "x" * 41, "a,b"):
        assert api.post(base(project) + "/photo-organize/apply",
                        json={"selection": {"ids": ids}, "addTags": [bad]}).json()["code"] == "invalid_tag"
    assert apply(api, project, {"ids": ids, "filter": {}}, 422, addTags=["a"])["code"] == "invalid_selection"
    assert apply(api, project, {"ids": ids}, 422)["code"] == "nothing_to_change"
    assert apply(api, project, {"ids": ["p_" + "0" * 32]}, 422, addTags=["a"])["code"] == "no_photos"
    assert apply(api, project, {"ids": ids}, 422, taken={"mode": "set", "value": "어제"})["code"] == "invalid_taken"
    # Over 50 tags on one photo: the whole request is refused, so none of its tags lands.
    apply(api, project, {"ids": ids}, addTags=[f"t{i}" for i in range(20)])
    apply(api, project, {"ids": ids}, addTags=[f"u{i}" for i in range(20)])
    refused = apply(api, project, {"ids": ids}, 422, addTags=[f"v{i}" for i in range(11)])
    assert refused["code"] == "too_many_tags"
    assert search(api, project, tags=["v0"])["matched"] == 0
    assert api.post(base(project) + "/photo-search", json={"filter": {"batch": "nope"}}).status_code == 404
    assert api.post(base(project) + "/photo-search", json={"filter": {"snapshot": "s_" + "1" * 32}}).status_code == 404
    assert api.post(base(project) + "/photo-search", json={"filter": {"colour": "red"}}).status_code == 422


def test_exif_capture_on_import_and_file_names_stay_names(server):
    _, api = server
    pid = create(api, "촬영 정보", "detection")
    files = [("files", ("2026-01-01 LINE.jpg", jpeg_with_exif(), "image/jpeg")),
             ("files", ("plain.png", png(30), "image/png"))]
    job = api.post(base(pid) + "/imports", files=files)
    assert job.status_code == 202, job.text
    assert wait(api, pid, job.json()["id"])["state"] == "done"
    facets = api.get(base(pid) + "/photo-facets").json()
    assert facets["cameras"] == [{"value": "TestMaker Cam 1", "count": 1}]
    assert facets["taken"]["first"] == "2026-03-04T09:15:00" and facets["missing"]["taken"] == 1
    assert facets["missing"]["lot"] == 2  # nothing is read out of the file name
    found = search(api, pid, camera="TestMaker Cam 1")
    assert [p["name"] for p in found["items"]] == ["2026-01-01 LINE.jpg"]
    assert search(api, pid, takenFrom="2026-01-01", takenTo="2026-01-01")["matched"] == 0


def csv_upload(api, pid, text, apply_=False, encoding="utf-8-sig", token=None):
    response = api.post(base(pid) + "/photo-organize/csv", params={"apply": apply_, "previewToken": token or ""},
                        files=[("file", ("info.csv", text.encode(encoding), "text/csv"))])
    return response


def test_csv_preview_then_apply(server, project):
    _, api = server
    text = ("파일 이름,LOT 번호,카메라,촬영 일시,태그\n"
            "OK-1.png,시험로트-01,시험 카메라 A,2026-04-05 08:00,기준;야간\n"
            "data/NG/NG-2.png,시험로트-02,,2026/04/06,\n"
            "missing.png,시험로트-03,,,\n"
            "NG-3.png,,,내일,\n"
            "\n")
    preview = csv_upload(api, project, text)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["applied"] is False and body["rows"] == 4 and body["matched"] == 2
    assert body["columns"] == ["file", "lot", "camera", "taken", "tags"]
    assert {(p["name"], p["reason"]) for p in body["problems"]} == {
        ("missing.png", "not_found"), ("NG-3.png", "invalid_value")}
    assert search(api, project, missing="lot")["matched"] == 16  # a preview writes nothing

    done = csv_upload(api, project, text, apply_=True, token=body["previewToken"]).json()
    assert done["applied"] is True and done["matched"] == 2
    assert search(api, project, lot="시험로트-01", tags=["야간"], camera="시험 카메라 a")["matched"] == 1
    assert search(api, project, lot="시험로트-02", takenFrom="2026-04-06")["matched"] == 1

    excel = "파일;LOT\nOK-4.png;시험로트-04\n"
    token = csv_upload(api, project, excel, encoding="cp949").json()["previewToken"]
    korean_excel = csv_upload(api, project, excel, apply_=True, encoding="cp949", token=token)
    assert korean_excel.json()["matched"] == 1, korean_excel.text
    assert csv_upload(api, project, "LOT\n시험로트-09\n").json()["code"] == "csv_header"
    assert csv_upload(api, project, "파일\nOK-1.png\n").json()["code"] == "csv_header"


def test_snapshots_freeze_compare_filter_and_export(server, project):
    app, api = server
    names = by_name(api, project)
    tagged = names["OK-0.png"]["id"]
    apply(api, project, {"ids": [tagged]}, addTags=["기준"], lot={"mode": "set", "value": "=시험로트"})
    made = api.post(base(project) + "/snapshots", json={"name": " 1차  학습 전 ", "note": "검토용"})
    assert made.status_code == 201, made.text
    snap = made.json()
    assert snap["name"] == "1차 학습 전" and snap["summary"]["total"] == 16
    assert snap["summary"]["labels"] == {"NG": 8, "OK": 8} and snap["summary"]["tagged"] == 1
    assert sum(snap["summary"]["splits"].values()) == 16
    again = api.post(base(project) + "/snapshots", json={"name": "1차 학습 전"})
    assert again.status_code == 409 and again.json()["code"] == "snapshot_name_taken"

    # Change things: move one photo, tag another, delete a third, add new photos.
    moved = names["OK-1.png"]
    api.post(base(project) + "/photos/move",
             json={"ids": [moved["id"]], "label": "NG", "revisions": {moved["id"]: moved["revision"]}})
    info_only = names["OK-2.png"]["id"]
    apply(api, project, {"ids": [moved["id"], info_only]}, addTags=["추가 확인"])
    gone = names["NG-7.png"]["id"]
    deleted = api.delete(base(project) + f"/photos/{gone}")
    assert deleted.status_code == 200, deleted.text
    imported(api, project, labels=("OK",), per_label=2, offset=100)

    detail = api.get(base(project) + f"/snapshots/{snap['id']}").json()
    assert detail["diff"] == {"added": 2, "removed": 1, "changed": 1, "infoChanged": 1, "unchanged": 13}
    assert search(api, project, snapshot=snap["id"], snapshotScope="added")["matched"] == 2
    assert search(api, project, snapshot=snap["id"], snapshotScope="changed")["ids"] == [moved["id"]]
    assert search(api, project, snapshot=snap["id"])["matched"] == 15
    changed_info = {"snapshot": snap["id"], "snapshotScope": "infoChanged"}
    assert search(api, project, **changed_info)["ids"] == [info_only]
    assert search(api, project, **changed_info, tags=["기준"])["matched"] == 0
    assert search(api, project, **changed_info, tags=["추가 확인"])["ids"] == [info_only]

    listed = api.get(base(project) + "/snapshots").json()["items"]
    assert [s["id"] for s in listed] == [snap["id"]] and listed[0]["diff"] is None
    facets = api.get(base(project) + "/photo-facets").json()
    assert facets["snapshots"][0]["name"] == "1차 학습 전"

    exported = api.get(base(project) + f"/snapshots/{snap['id']}/export")
    assert exported.status_code == 200 and exported.content.startswith(b"\xef\xbb\xbf")
    rows = exported.content.decode("utf-8-sig").splitlines()
    assert rows[0].startswith("사진 번호,파일,이름표") and len(rows) == 17
    states = {row.split(",")[1]: row.split(",")[-1] for row in rows[1:]}
    assert states["NG-7.png"] == "삭제됨" and states["OK-1.png"] == "이름표 바뀜"
    assert states["OK-2.png"] == "태그·정보 바뀜" and states["OK-3.png"] == "같음"
    apply(api, project, {"ids": [tagged]}, lot={"mode": "clear"})
    assert set(search(api, project, **changed_info)["ids"]) == {info_only, tagged}
    assert api.get(base(project) + f"/snapshots/{snap['id']}").json()["diff"]["infoChanged"] == 2
    assert "'=시험로트" in exported.text  # a formula-looking value cannot run in a spreadsheet

    assert api.delete(base(project) + f"/snapshots/{snap['id']}").status_code == 204
    assert api.get(base(project) + f"/snapshots/{snap['id']}").status_code == 404
    assert api.get(base(project) + "/snapshots/not-an-id").status_code == 404


def scoped(app, pid):
    folder, = Path(app.state.project_dir).glob(f"*-{pid}")
    task = json.loads((folder / "project.json").read_text(encoding="utf-8"))["task"]
    return {"id": pid, "project_dir": str(folder), "task": task}


def test_organising_never_touches_training_inputs(server, project):
    """Tags, capture information and snapshots are kept out of the photo records that training reads."""
    app, api = server
    from backend.api.v2 import store

    before = store.read_state(scoped(app, project))["photos"]
    listed = photos(api, project, limit=500)["items"]
    apply(api, project, {"filter": {}}, addTags=["전체"], lot={"mode": "set", "value": "시험로트-10"})
    assert api.post(base(project) + "/snapshots", json={"name": "확인"}).status_code == 201
    assert store.read_state(scoped(app, project))["photos"] == before
    assert photos(api, project, limit=500)["items"] == listed


def test_today_reads_pending_work_without_initializing_unused_stores(server):
    from backend.api.v2 import decision_records, photo_pages, store

    app, api = server
    pid = create(api, "첫 조회")
    project = scoped(app, pid)
    records = store.v2_dir(project) / decision_records.FILE
    with photo_pages.connection(project) as db:
        photo_pages.insert_photos(db, {"pending": dict(added_at=time.time(), label=None, file="pending.png")})

    def stores():
        with photo_pages.connection(project) as db:
            return records.exists(), db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'prelabel_%'").fetchall()

    assert stores() == (False, [])
    summary = api.get(base(pid) + "/review?summary=true").json()
    assert summary["counts"] == {"photo": 1}
    assert summary["items"][0]["id"] == "photo/pending"
    # The first request of a project compares its records with its inspections. Where there is nothing to store, the
    # ledger is not made for it; the pre-label tables stay unused.
    assert stores() == (False, [])

    # A later inspection must be visible on the next read, even after an empty first read. Its kept photo is
    # stored with it: a record whose kept photo cannot be read is counted with the records without a photo.
    from hashlib import sha256
    from backend.tests.test_api_v2 import png
    kept = png()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
        db.execute("insert into mes.field_images values(?,?)", (sha256(kept).hexdigest(), kept))
        decision_records.save(db, dict(decisionId="pending", source="api", name="part.png", verdict="재검",
                                       modelVerdict="REVIEW", fieldImageAvailable=True, photoHash=sha256(kept).hexdigest(),
                                       time="2026-01-01T00:00:00Z", reasons=[]))
    summary = api.get(base(pid) + "/review?summary=true").json()
    assert summary["counts"] == {"photo": 1, "line": 1}
    assert [item["id"] for item in summary["items"]] == ["line/pending", "photo/pending"]
    assert stores() == (True, [])


def test_today_never_treats_a_damaged_decision_ledger_as_an_empty_queue(tmp_path):
    import sqlite3
    from types import SimpleNamespace

    from backend.api.v2 import decision_records, review_queue, store

    project = {"id": "p", "project_dir": tmp_path}
    ledger = store.v2_dir(project) / decision_records.FILE
    ledger.parent.mkdir()
    ledger.write_bytes(b"damaged ledger" * 100)
    request = SimpleNamespace(state=SimpleNamespace())
    with pytest.raises(sqlite3.DatabaseError):
        list(review_queue.entries(project, {"photos": {}}, request, only_line=True))


def test_twenty_thousand_photos_stay_fast(server):
    """Synthetic catalogue of 20,000 rows: search, facets, a filter-wide edit and a snapshot stay well under a second
    each on the development server (generous limits here so a busy shared machine does not flake)."""
    app, api = server
    from backend.api.v2 import photo_pages, photo_tags

    pid = create(api, "대량")
    now = time.time()
    with photo_pages.connection(scoped(app, pid)) as db:
        photo_tags.ensure(db)
        rows = {}
        for i in range(20_000):
            pid_ = f"p_{i:032x}"
            rows[pid_] = {"name": f"photo-{i:05d}.png", "label": ("양품", "불량", None)[i % 3], "file": f"photo-{i:05d}.png",
                          "split": None, "width": 64, "height": 64, "sha256": f"{i:064x}", "added_at": now + i}
        photo_pages.insert_photos(db, rows)
        db.executemany("INSERT INTO photo_tags VALUES(?,?,?)",
                       ((f"p_{i:032x}", f"태그{i % 40}", f"태그{i % 40}") for i in range(0, 20_000, 2)))
        db.executemany("INSERT INTO photo_info VALUES(?,?,?,?,?,?,?)",
                       ((f"p_{i:032x}", f"시험로트-{i % 200:03d}", f"시험 카메라 {i % 4}",
                         f"2026-0{1 + i % 9}-1{i % 10}T08:00:00", "edit", None, now) for i in range(20_000)))
    ordinary = api.get(base(pid) + "/review").json()
    assert len(ordinary["items"]) == 100
    summary = api.get(base(pid) + "/review?summary=true").json()
    first, = summary["items"]
    assert first["id"] == ordinary["items"][0]["id"]
    assert summary["counts"] == {"photo": 6666}
    assert first["group"]["total"] == 6666 and first["group"]["mine"] == 0
    assert len(json.dumps(summary)) < 1024
    timings = {}

    def timed(name, call):
        start = time.perf_counter()
        response = call()
        timings[name] = time.perf_counter() - start
        assert response.status_code in (200, 201), response.text
        return response.json()

    found = timed("search_name", lambda: api.post(base(pid) + "/photo-search", json={
        "filter": {"q": "photo-1"}, "limit": 100, "withIds": True}))
    assert found["matched"] == 10_000 and len(found["ids"]) == 10_000 and len(found["items"]) == 100
    combined = timed("search_tag_lot_date", lambda: api.post(base(pid) + "/photo-search", json={
        "filter": {"tags": ["태그4"], "lot": "시험로트-004", "takenFrom": "2026-01-01", "takenTo": "2026-12-31"},
        "limit": 100, "withIds": True}))
    assert combined["matched"] == 100
    timed("search_all_ids", lambda: api.post(base(pid) + "/photo-search", json={
        "filter": {"untagged": True}, "limit": 500, "withIds": True}))
    facets = timed("facets", lambda: api.get(base(pid) + "/photo-facets"))
    assert facets["total"] == 20_000 and len(facets["lots"]) == 200
    timed("apply_filter_wide", lambda: api.post(base(pid) + "/photo-organize/apply", json={
        "selection": {"filter": {"camera": "시험 카메라 1"}}, "addTags": ["대량 확인"]}))
    snapshot = timed("snapshot", lambda: api.post(base(pid) + "/snapshots", json={"name": "대량"}))
    timed("snapshot_compare", lambda: api.get(base(pid) + f"/snapshots/{snapshot['id']}"))
    print("20,000-photo timings (s):", json.dumps({k: round(v, 3) for k, v in timings.items()}))
    assert max(timings.values()) < 5.0, timings


def test_backup_restore_can_rewrite_the_organised_catalogue(server, project):
    """Restore rewrites stored paths in every catalogue table by rowid; the organisation tables must allow that."""
    app, api = server
    from backend.team_restore import rebind_db

    apply(api, project, {"filter": {}}, addTags=["복원 확인"], camera={"mode": "set", "value": "/old-root/cam"})
    assert api.post(base(project) + "/snapshots", json={"name": "복원 전"}).status_code == 201
    catalogue, = Path(scoped(app, project)["project_dir"]).rglob("catalog.sqlite")
    rebind_db(catalogue, "/old-root", "/new-root")
    assert search(api, project, tags=["복원 확인"])["matched"] == 16


def test_today_queue_includes_projects_beyond_the_first_page_and_isolates_errors(server, monkeypatch):
    from backend.api.v2 import review_queue
    from backend.api.v2.errors import ApiV2Error

    _, api = server
    # The module shares a server. Every earlier project visible to this single
    # user must also be present, even when this test runs after the large catalogue.
    existing = set()
    while True:
        page = api.get("/api/v2/projects", params={"offset": len(existing), "limit": 500})
        rows = page.raise_for_status().json()["items"]
        ids = {row["id"] for row in rows}
        assert len(ids) == len(rows) and existing.isdisjoint(ids)
        existing.update(ids)
        if len(rows) < 500:
            break
    first, broken, missing, *empty, latest = [create(api, name=f"확인 {i}") for i in range(103)]
    job = api.post(base(first) + "/imports", files=[
        ("files", (f"part_{i}.png", png(dot=i))) for i in range(5)
    ]).raise_for_status().json()
    assert wait(api, first, job["id"])["state"] == "done"
    individual = api.get(base(first) + "/review?summary=true").json()
    original = review_queue.entries

    def entries(project, *args, **kwargs):
        if project["id"] == broken:
            raise OSError("private storage path")
        if project["id"] == missing:
            raise ApiV2Error(409, "review_origin_missing", "unlinked")
        yield from original(project, *args, **kwargs)

    monkeypatch.setattr(review_queue, "entries", entries)
    today = "/review?summary=true&includeOtherProjects=true"
    for anchor in (latest, broken):
        response = api.get(base(anchor) + today)
        assert response.status_code == 200 and "private storage path" not in response.text
        data = response.json()
        assert data["unavailable"] == {broken: "unavailable", missing: "review_origin_missing"}
        assert data["otherProjects"][first] == individual["items"]
        assert data["otherProjects"][first][0]["group"]["total"] == 5
        assert set(data["otherProjects"]) == {*existing, first, *empty, latest} - {anchor}
        assert all(data["otherProjects"][pid] == [] for pid in empty)


def test_overwrite_checks_values_even_when_the_number_is_unchanged(server, project):
    _, api = server
    ids = search(api, project)["ids"][:2]
    selection = dict(ids=ids)
    def preview():
        return api.post(base(project) + "/photo-organize/summary",
                        json=dict(selection=selection, proposed=dict(camera="new", lot=None))).json()
    def save(view, status):
        apply(api, project, selection, expect=status, expectedInfo=view["infoRevisions"],
              expectedOverwritten=view["overwritten"], addTags=["edited"],
              camera=dict(mode="set", value="new"), lot=dict(mode="clear"))
    apply(api, project, dict(ids=ids[:1]), camera=dict(mode="set", value="one"), lot=dict(mode="set", value="x"))
    seen = preview()
    assert seen["overwritten"] == 1
    apply(api, project, dict(ids=ids[:1]), camera=dict(mode="set", value="two"))
    save(seen, 409)
    assert search(api, project, tags=["edited"])["matched"] == 0
    assert search(api, project, camera="two")["matched"] == 1
    save(preview(), 200)
    assert search(api, project, camera="new")["matched"] == 2


def test_csv_preview_binds_old_values_and_matched_photos(server, project):
    _, api = server
    text = "파일,카메라\nOK-0.png,new\nOK-1.png,new\n"
    def preview():
        return csv_upload(api, project, text).json()["previewToken"]
    def save(token):
        return csv_upload(api, project, text, True, token=token)
    old = preview()
    pid = by_name(api, project)["OK-0.png"]["id"]
    apply(api, project, dict(ids=[pid]), camera=dict(mode="set", value="other"))
    assert save(old).status_code == 409 and search(api, project, camera="new")["matched"] == 0
    fresh = preview()
    api.post(base(project) + "/photos/exclude", json=dict(ids=[pid])).raise_for_status()
    assert save(fresh).status_code == 409 and search(api, project, camera="new")["matched"] == 0
    assert save(preview()).json()["matchedPhotos"] == 1


def test_single_label_conflict_returns_the_current_photo_revision(server, project):
    from backend.assistant.photo_edits import checked_labels
    _, api = server
    original = by_name(api, project)["OK-0.png"]
    path = base(project) + "/photos/" + original["id"]

    def correction(photo):
        return checked_labels([dict(tool="list_photos", result=dict(items=[photo]))],
                              "patch_photo", photo["id"], dict(label=None))

    api.patch(path, json=dict(label="NG", revision=original["revision"])).raise_for_status()
    refused = api.patch(path, json=correction(original))
    current = by_name(api, project)["OK-0.png"]
    assert refused.status_code == 409 and current["label"] == "NG"
    assert refused.json()["details"] == dict(label="NG", revision=current["revision"])
    assert api.patch(path, json=correction(current)).json()["photo"]["label"] is None

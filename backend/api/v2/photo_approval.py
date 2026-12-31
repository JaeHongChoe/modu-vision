"""Compare the approved photo rows again while the write holds the project lock."""

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from . import photo_tags
from .errors import ApiV2Error

TOOLS = {"exclude_photos", "apply_photo_info", "assign_photos", "restore_photos", "purge_excluded", "create_snapshot"}
SELECTION = "선택한 사진"
RESTORE = "되돌릴 사진과 담당자"
COLUMNS = {"lot": "LOT", "camera": "카메라", "taken": "촬영 시각"}
_expected = ContextVar("approved_photo_rows", default=None)


def changed(item):
    return ApiV2Error(412, "photo_review_changed",
                      f"확인한 뒤 다음 항목이 바뀌어 저장하지 않았습니다. {item} 항목을 다시 확인하십시오.")


@dataclass(frozen=True)
class Review:
    ids: tuple
    columns: dict
    restore: bool = False

    def check(self, current):
        if self.ids != current.ids:
            raise changed(RESTORE if self.restore else SELECTION)
        for key, values in self.columns.items():
            if current.columns.get(key) != values:
                raise changed(key)

    def lines(self, names):
        """``names``: the file name of each photo by its number, as the pages show it."""
        return [f"사진 {'‘' + names[pid] + '’' if names.get(pid) else '이름 없음'}" + "".join(
            f" · {key} {'없음' if values[i] is None else values[i]}" for key, values in self.columns.items()
            if key not in {"사진 기록", "사진 원본"}) for i, pid in enumerate(self.ids)]


def selected(db, body):
    """Read exactly the values the requested edit will touch, ordered by stable photo ID."""
    from .photo_work import PhotoAssign
    rows = db.execute("SELECT id,json_set(body,'$.split',split) FROM photos JOIN chosen USING(id) ORDER BY id").fetchall()
    ids = tuple(pid for pid, _ in rows)
    bodies = [json.loads(raw) for _, raw in rows]
    columns = {"사진 원본": tuple(photo.get("sha256") for photo in bodies)}
    if isinstance(body, PhotoAssign):
        columns["현재 담당자"] = tuple(row[0] for row in db.execute(
            "SELECT person FROM chosen LEFT JOIN photo_assign USING(id) ORDER BY id"))
    elif isinstance(body, photo_tags.PhotoInfoChange):
        for column, title in COLUMNS.items():
            if getattr(body, column).mode != "keep":
                columns["현재 " + title] = tuple(row[0] for row in db.execute(
                    f"SELECT {column} FROM chosen LEFT JOIN photo_info USING(id) ORDER BY id"))
        if body.addTags or body.removeTags:
            tags = {pid: [] for pid in ids}
            for pid, tag in db.execute("SELECT id,tag FROM photo_tags JOIN chosen USING(id) ORDER BY id,folded"):
                tags[pid].append(tag)
            columns["현재 태그"] = tuple(", ".join(tags[pid]) or None for pid in ids)
    else:
        columns["사진 기록"] = tuple(bodies)
    return Review(ids, columns), bodies


def excluded(bodies):
    ids = tuple(sorted(bodies))
    return Review(ids, {"사진 원본": tuple(bodies[i].get("sha256") for i in ids),
                        "사진 기록": tuple(bodies[i] for i in ids)})


def snapshot(db):
    # Use the exact input columns frozen by create_snapshot, including the side tables.
    digest = hashlib.sha256()
    for row in db.execute(f"""SELECT {photo_tags.SNAPSHOT_COLUMNS}
                              FROM photos p LEFT JOIN photo_info i ON i.id=p.id ORDER BY p.id"""):
        digest.update(json.dumps(row).encode())
    return Review((), {"저장한 시점에 포함할 사진과 촬영 정보": (digest.hexdigest(),)})


def undo(rows):
    return Review(tuple(row[0] for row in rows), {
        "사진 원본": tuple(row[5] for row in rows),
        "현재 담당자": tuple(row[4] for row in rows),
        "복원할 담당자": tuple(row[2] for row in rows),
    }, restore=True)


@contextmanager
def guard(name, review):
    if name not in TOOLS:
        yield
        return
    if not isinstance(review, Review):
        raise changed(SELECTION)
    token = _expected.set(review)
    try:
        yield
    finally:
        _expected.reset(token)


def verify(read, *args):
    if expected := _expected.get():
        expected.check(read(*args))


def verify_selected(db, body):
    if expected := _expected.get():
        expected.check(selected(db, body)[0])

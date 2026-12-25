"""The stored score map of an evaluation photo, read only when it is still the one the evaluation wrote.

A map that is drawn from other scores would show a clean picture beside a defect. New evaluations keep the digest of each
map with the photo's row, inside the files that the model's identity covers. For an evaluation of an earlier version the
digest is noted when the map is first read, and its highest score has to equal the score of the row.
"""
from contextlib import closing
import hashlib
import io
import math
import sqlite3

from .errors import ApiV2Error

FILE = "anomaly-score-maps.sqlite"
CHANGED = "지도를 표시할 수 없습니다. 저장한 점수가 평가할 때와 다릅니다."


def _noted(project, model_id, photo_id, digest):
    """The digest kept for a map of an earlier version; the one given now when there is none yet."""
    from . import store
    with closing(sqlite3.connect(store.v2_dir(project) / FILE, timeout=30)) as db, db:
        db.execute("create table if not exists score_maps(model text, photo text, digest text not null, primary key(model,photo))")
        db.execute("insert or ignore into score_maps(model,photo,digest) values(?,?,?)", (model_id, photo_id, digest))
        return db.execute("select digest from score_maps where model=? and photo=?", (model_id, photo_id)).fetchone()[0]


def read(project, model_id, root, row):
    """The scores of one evaluation photo. Raises when they are not the evaluated ones or cannot be read."""
    import numpy as np
    refused = ApiV2Error(409, "score_map_changed", CHANGED)
    path = root / (row["photoId"] + ".scores.npy")
    try:
        if path.is_symlink():
            raise refused
        data = path.read_bytes()
        scores = np.load(io.BytesIO(data), allow_pickle=False)
        highest = float(scores.max())
    except (OSError, ValueError, EOFError, TypeError):
        raise refused from None
    digest = hashlib.sha256(data).hexdigest()
    if not math.isclose(highest, row["score"], rel_tol=0, abs_tol=1e-6):
        raise refused
    if digest != (row.get("scoresDigest") or _noted(project, model_id, row["photoId"], digest)):
        raise refused
    return scores

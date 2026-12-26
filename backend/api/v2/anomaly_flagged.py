"""Full-resolution outline of the pixels an anomaly model flags, for the zooming viewer.

The colour heatmap a result row links to is kept at most 2,560 px on its long side and is reduced by
nearest-neighbour sampling, so on a large photo a flagged area of one or two pixels can vanish from it. This
route reads the stored score map (the upright original's own resolution) and returns, at that resolution, a
lossless two-colour PNG whose opaque pixels are the border of every area at or above the model's current
threshold. A flagged area smaller than three pixels across is drawn solid. The viewer lays it over the photo
and the heatmap, so the evidence stays where it is at every zoom. Nothing here changes the model or its results.
"""

from __future__ import annotations

import io

from fastapi import APIRouter, Request
from fastapi.responses import Response

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from .access import ROUTES
from .errors import not_found

router = APIRouter(prefix="/projects/{project_id}")
ROUTES.update(anomaly_flagged_outline="read")
EXCLUSIONS.update(anomaly_flagged_outline="작업자가 크게 보기에서 이상 영역의 원본 해상도 경계를 봅니다.")

# Index 1 of the palette: the border colour. Index 0 is fully transparent.
BORDER = (255, 48, 0)


def outline(scores, threshold):
    """Border pixels (4-neighbourhood) of every area with score >= threshold, as a boolean array."""
    import numpy as np

    flagged = scores >= threshold
    padded = np.pad(flagged, 1, constant_values=False)
    inner = (
        padded[1:-1, 1:-1]
        & padded[:-2, 1:-1]
        & padded[2:, 1:-1]
        & padded[1:-1, :-2]
        & padded[1:-1, 2:]
    )
    return flagged & ~inner, int(flagged.sum())


def outline_png(scores, threshold) -> tuple[bytes, int]:
    import numpy as np
    from PIL import Image

    border, count = outline(scores, threshold)
    image = Image.fromarray(border.astype(np.uint8), "P")
    image.putpalette([0, 0, 0, *BORDER] + [0] * (3 * 254))
    out = io.BytesIO()
    image.save(out, "PNG", transparency=0, compress_level=6)
    return out.getvalue(), count


@router.get(
    "/models/{model_id}/heatmaps/{photo_id}/flagged.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
    openapi_extra=policy("read"),
)
def anomaly_flagged_outline(project_id: str, model_id: str, photo_id: str, request: Request):
    """Border of the flagged pixels of one validation photo, at the original resolution."""
    from . import anomaly_scores, routes, store

    project = routes._project(request)
    routes._model(request, project, model_id, kind="inspection")
    if not store.PHOTO_ID.fullmatch(photo_id):
        raise not_found("이상 영역")
    root, rows, facts = routes._anomaly_data(project, model_id)
    threshold = facts.get("threshold")
    path = root / (photo_id + ".scores.npy")
    row = next((r for r in rows if r["photoId"] == photo_id and r["score"] is not None), None)
    if (
        threshold is None
        or row is None
        or path.is_symlink()
        or not path.is_file()
    ):
        raise not_found("이상 영역")
    stat = path.stat()
    etag = f'"{stat.st_ctime_ns:x}-{stat.st_mtime_ns:x}-{stat.st_size:x}-{float(threshold)!r}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    scores = anomaly_scores.read(project, model_id, root, row)
    data, count = outline_png(scores, float(threshold))
    headers.update({"X-Flagged-Pixels": str(count), "X-Score-Size": f"{scores.shape[1]}x{scores.shape[0]}"})
    return Response(data, media_type="image/png", headers=headers)

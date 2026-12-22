"""Write oriented annotation sidecars with original-pixel geometry."""
import json
from pathlib import PurePosixPath

from backend.engine.oriented_geometry import RotatedBox
from .errors import ApiV2Error


def write(bundle, fmt, path, photo, ids):
    lines, shapes = [], []
    for b in photo.get("boxes",[]):
        if fmt == "labelme" and not b.get("rotated"):
            x, y, w, h = (b[key] for key in ("x", "y", "w", "h"))
            shapes.append(dict(label=b["cls"], shape_type="rectangle", points=[[x, y], [x + w, y + h]]))
            continue
        if not b.get("rotated"):
            raise ApiV2Error(422,"missing_rotated_box","회전 이름표가 없는 박스가 있습니다.")
        r = RotatedBox.model_validate(b["rotated"])
        points = r.corners()
        if fmt == "dota" and any(ch.isspace() for ch in b["cls"]):
            raise ApiV2Error(422,"invalid_class","DOTA 클래스명에는 공백을 사용할 수 없습니다.")
        if fmt == "yolo_obb":
            coords = points / [photo["width"],photo["height"]]
            lines.append(f"{ids[b['cls']]} " + " ".join(f"{v:.12g}" for v in coords.flat))
        elif fmt == "dota":
            lines.append(" ".join(f"{v:.12g}" for v in points.flat) + f" {b['cls']} 0")
        else:
            shapes.append(dict(label=b["cls"],shape_type="polygon",points=points.tolist()))
    filename = PurePosixPath(path)
    if fmt == "labelme":
        bundle.writestr(str(filename.with_suffix(".json")),json.dumps(dict(imagePath=filename.name,
                        imageWidth=photo["width"],imageHeight=photo["height"],shapes=shapes),ensure_ascii=False))
    else:
        folder = "labelTxt" if fmt == "dota" else "labels"
        bundle.writestr(f"{folder}/{filename.stem}.txt","\n".join(lines))

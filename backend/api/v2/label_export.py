"""Download project labels and the filenames needed to match them to photos."""
import base64
import io
import json
from pathlib import PurePosixPath
from typing import Literal
import zipfile

import cv2
from fastapi import APIRouter, Request
from fastapi.responses import Response
import numpy as np
from PIL import Image
import yaml

from backend.assistant.catalogue import policy
from . import label_pairing, routes, store

router = APIRouter(prefix="/projects/{project_id}")


def encode_rle(mask):
    pixels = mask.flatten(order="F")
    changes = np.flatnonzero(pixels[1:] != pixels[:-1]) + 1
    counts = np.diff(np.r_[0, changes, len(pixels)]).tolist()
    if pixels[0]:
        counts.insert(0, 0)
    return {"counts": counts, "size": list(mask.shape)}


def image_label(photo):
    """The class of a photo that an export states. A field candidate proposes what the inspection decided (it
    can be one person's pass that still waits for a second person): until a person approves it, the photo is
    listed as unreviewed and has no class. An imported label a person has not reviewed yet is the label of
    the files it came from, and leaves again marked as unreviewed."""
    if photo.get("label"):
        return photo["label"]
    return None if photo.get("labelSource") == "field" else photo.get("pendingLabel")


def shapes(photo, task):
    if task == "segmentation":
        if photo.get("maskPng"):
            with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as image:
                mask = np.asarray(image)
            for i, cls in enumerate(photo["maskClasses"], 1):
                binary = (mask == i).astype(np.uint8)
                ys, xs = binary.nonzero()
                if len(xs):
                    yield cls, [int(xs.min()), int(ys.min()), int(xs.ptp() if hasattr(xs, "ptp") else np.ptp(xs))+1, int(np.ptp(ys))+1], binary
    elif task == "detection":
        for box in photo.get("boxes", []):
            yield box["cls"], [box[k] for k in ("x","y","w","h")], None
    elif tag := image_label(photo):
        yield tag, None, None


def polygons(mask):
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        points = contour.reshape(-1, 2).tolist()
        if len(points) >= 3 and cv2.contourArea(contour) > 0:
            yield points
        else:
            x,y,w,h = cv2.boundingRect(contour)
            yield [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]


def yolo_line(cls, box, mask, width, height):
    if mask is not None:
        for poly in polygons(mask):
            yield f"{cls} " + " ".join(f"{n:.12g}" for x,y in poly for n in (x/width,y/height))
    elif box is not None:
        x,y,w,h = box
        yield f"{cls} " + " ".join(f"{n:.12g}" for n in ((x+w/2)/width,(y+h/2)/height,w/width,h/height))


def archive(state, task, format):
    labels = store.all_labels(state)
    files = []
    for pid, photo in state["photos"].items():
        labels.extend(c for c in (image_label(photo),) if c and c not in labels)
        if photo.get("width") and photo.get("height"):
            files.append((pid, photo))
    ids = {cls: i for i,cls in enumerate(labels)}
    manifest, annotations = [], []
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for i,(pid,photo) in enumerate(files,1):
            tag = image_label(photo) if task == "classification" else None
            stem = f"{pid}-{PurePosixPath(photo['file']).stem}"
            name = stem + PurePosixPath(photo["file"]).suffix
            path = f"images/{name}"
            record = dict(id=i, photoId=pid, file_name=path, originalName=photo["file"],
                          width=photo["width"], height=photo["height"], reviewed=photo.get("reviewed"),
                          source=photo.get("labelSource"), split=photo.get("split"),
                          **label_pairing.exported(photo, task))
            if task == "detection" and any(b.get("rotated") for b in photo.get("boxes", [])):
                record["boxDirections"] = [b.get("rotated",{}).get("direction") if b.get("rotated") else None
                                           for b in photo["boxes"]]
            if tag:
                record["classId"] = ids[tag]
            manifest.append(record)
            if format == "labelme" and task == "segmentation":
                from .segmentation import labelme_document
                bundle.writestr(str(PurePosixPath(path).with_suffix(".json")),
                                json.dumps(labelme_document(photo, name), ensure_ascii=False))
                continue
            if format in ("dota","yolo_obb","labelme"):
                from .oriented_export import write
                write(bundle,format,path,photo,ids)
                continue
            lines = []
            for index,(cls,box,mask) in enumerate(shapes(photo,task)):
                if format == "coco":
                    row = dict(id=len(annotations)+1,image_id=i,category_id=ids[cls],iscrowd=int(mask is not None))
                    if box is not None:
                        row.update(bbox=box, area=int(mask.sum()) if mask is not None else box[2]*box[3],
                                   segmentation=encode_rle(mask) if mask is not None else [])
                    if task == "detection" and (r := photo["boxes"][index].get("rotated")):
                        from backend.engine.oriented_geometry import RotatedBox
                        row.update(segmentation=[RotatedBox(**r).corners().flatten().tolist()],area=r["width"]*r["height"])
                    annotations.append(row)
                else:
                    lines.extend(yolo_line(ids[cls],box,mask,photo["width"],photo["height"]))
            if format == "yolo" and task != "classification":
                archive_path = str(PurePosixPath(path).with_suffix(".txt")).replace("images/", "labels/", 1)
                bundle.writestr(archive_path, "\n".join(lines))
        if format == "coco":
            bundle.writestr("annotations.json", json.dumps(dict(images=manifest, annotations=annotations,
                            categories=[dict(id=i,name=cls) for cls,i in ids.items()]), ensure_ascii=False))
        elif format in ("yolo","yolo_obb"):
            bundle.writestr("data.yaml", yaml.safe_dump({"names":labels}, allow_unicode=True))
            bundle.writestr("classes.txt", "\n".join(labels))
        bundle.writestr("photos.json", json.dumps(manifest, ensure_ascii=False))
    return output.getvalue()


@router.get("/label-exports/{format}", response_class=Response, openapi_extra=policy("read"),
            responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}})
def export_labels(project_id: str, format: Literal["coco","yolo","yolo_obb","dota","labelme"], request: Request):
    project = routes._project(request)
    # Unconfirmed marks and changed labels of a recorded miss are not handed on as truth.
    from .missed_evidence import overlay
    return Response(archive(overlay(project, store.read_state(project)), project["task"], format), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="labels-{format}.zip"'})

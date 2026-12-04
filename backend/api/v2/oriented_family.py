"""Single-part axis alignment using the same model and policy as line prediction."""
import io
from typing import Literal

from backend.member_allowances import charge
from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageOps
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.engine.oriented_portable import aligned_crop
from . import routes
from .errors import ApiV2Error
from .response_models import PhotoBox, json_response

router = APIRouter(prefix="/projects/{project_id}/models/{model_id}")


@router.post("/aligned-crop", openapi_extra=policy("compute"),
             responses={200: {"content": {"image/png": {}}}}, response_class=Response)
def crop(project_id: str, model_id: str, request: Request, file: UploadFile = File(...),
         mode: Literal["axis","upright"] = "axis"):
    project = routes._project(request)
    routes.require_model_kind(project, model_id, kind="inspection")
    charge(request, [file])
    data = file.file.read(routes.MAX_FILE_BYTES+1)
    if len(data) > routes.MAX_FILE_BYTES:
        raise ApiV2Error(413,"too_large","사진이 너무 큽니다.")
    result = routes._predict(request,project,model_id,data,file.filename or "photo")
    alignment = result.get("alignment" if mode=="axis" else "upright") or {}
    if alignment.get("verdict") != "ALIGNED" or len(result.get("boxes") or ()) != 1:
        raise ApiV2Error(409,"alignment_review","축 정렬 결과를 재검하십시오.",details=alignment)
    with Image.open(io.BytesIO(data)) as source:
        image = aligned_crop(ImageOps.exif_transpose(source).convert("RGB"), result["boxes"][0])
    output = io.BytesIO()
    image.save(output,"PNG")
    return Response(output.getvalue(),media_type="image/png",headers={
        "X-Axis-Angle":str(alignment["angle"]), "X-Axis-Confidence":str(alignment["confidence"])})


conversion_router = APIRouter(prefix="/projects/{project_id}/photos/{photo_id}")


class RotatedBoxesResponse(BaseModel):
    revision: int | None
    boxes: list[PhotoBox]


@conversion_router.get("/rotated-boxes", responses=json_response(RotatedBoxesResponse), openapi_extra=policy("read"))
def converted_labels(project_id: str, photo_id: str, request: Request):
    """Preview original polygon or mask geometry without changing confirmed labels."""
    import base64
    import cv2
    import numpy as np
    from backend.engine.oriented_geometry import minimum_box, mask_box, RotatedBox
    from . import store

    project = routes._project(request)
    photo = routes._photo(project,store.read_state(project),photo_id)
    converted = []

    def append(label, rid, r):
        x,y,w,h = r.envelope()
        converted.append(dict(id=rid,cls=label,rotated=r.model_dump(exclude_none=True),
                              x=x,y=y,w=w,h=h))

    if photo.get("maskPng"):
        with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as source:
            mask = np.asarray(source)
        for i,label in enumerate(photo["maskClasses"],1):
            count, components, stats, _ = cv2.connectedComponentsWithStats((mask==i).astype(np.uint8))
            for component in range(1,count):
                x,y,w,h,_ = map(int,stats[component])
                r = mask_box(components[y:y+h,x:x+w]==component)
                append(label,f"mask-{i}-{component}",r.model_copy(update={"cx":r.cx+x,"cy":r.cy+y}))
    else:
        shapes = photo.get("labelmeShapes",[])
        for box in photo.get("boxes",[]):
            if box.get("rotated"):
                append(box["cls"],box["id"],RotatedBox(**box["rotated"]))
            elif box["id"].startswith("labelme-"):
                index = box["id"][8:]
                if index.isdigit() and int(index)<len(shapes):
                    shape = shapes[int(index)]
                    if shape.get("shape_type")=="polygon" and shape.get("label")==box["cls"]:
                        append(box["cls"],box["id"],minimum_box(shape["points"]))
    return dict(revision=photo.get("revision"),boxes=converted)

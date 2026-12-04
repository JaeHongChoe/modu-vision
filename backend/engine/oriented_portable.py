"""Crop features and decoding shared by the training worker and exported package."""
import math

import numpy as np
from PIL import Image


def features(image, box):
    x, y, w, h = [box[k] for k in ("x", "y", "w", "h")]
    crop = image.transform((32,32), Image.Transform.EXTENT, (x,y,x+w,y+h),
                                         resample=Image.Resampling.BILINEAR)
    pixels = np.asarray(crop, dtype=np.float32)/255
    border = np.r_[pixels[0],pixels[-1],pixels[:,0],pixels[:,-1]]
    weight = abs(pixels - np.median(border))
    weight /= max(weight.sum(), 1e-6)
    xx, yy = np.meshgrid((np.arange(32)+.5)/32, (np.arange(32)+.5)/32)
    xx = (xx - (weight*xx).sum()) * w/max(w,h)
    yy = (yy - (weight*yy).sum()) * h/max(w,h)
    a,b,c = (weight*xx**2).sum(), (weight*yy**2).sum(), (weight*xx*yy).sum()
    trace = max(a+b, 1e-6)
    grid = weight.reshape(4,8,4,8).sum(axis=(1,3)).ravel()
    return np.float32([1.,(a-b)/trace,2*c/trace,w/max(w,h),h/max(w,h),*grid])


def refine(image, boxes, session, *, direction_only=False):
    if not boxes:
        return
    gray = image.convert("L")
    values = session.run(None, {"features": np.stack([features(gray,b) for b in boxes])})[0]
    for box, prediction in zip(boxes, values, strict=True):
        cos2, sin2, ratio = prediction[:3]
        strength = math.hypot(cos2,sin2)
        if not np.isfinite([strength,ratio]).all():
            raise ValueError("invalid orientation output")
        angle = (math.degrees(math.atan2(sin2,cos2))/2+90)%180-90
        c,s = abs(math.cos(math.radians(angle))), abs(math.sin(math.radians(angle)))
        ratio = float(np.clip(ratio, .005, 1))
        w = min(box["w"]/(c+ratio*s), box["h"]/(s+ratio*c))
        cx,cy = box["x"]+box["w"]/2,box["y"]+box["h"]/2
        if len(prediction) == 5:
            dx,dy = prediction[3:]
            a = math.radians(box["rotated"]["angle"] if direction_only else angle)
            box["headScore"] = float(np.clip(dx*math.cos(a)+dy*math.sin(a),-1,1))
        if direction_only:
            continue
        h = w*ratio
        ew,eh = w*c+h*s,w*s+h*c
        box.update(rotated=dict(cx=cx,cy=cy,width=w,height=h,angle=angle),
                   x=max(0.,cx-ew/2),y=max(0.,cy-eh/2),w=ew,h=eh,
                   axisConfidence=min(strength,1.))


def alignment(boxes, threshold, truncated=False, directed=False):
    if truncated or len(boxes)!=1:
        return dict(verdict="REVIEW", reason="one_part_required")
    b = boxes[0]
    r = b["rotated"]
    confidence = min(b["confidence"], b["axisConfidence"])
    if directed or confidence < max(.5,threshold) or r["width"] <= 1.05*r["height"]:
        return dict(verdict="REVIEW", reason="direction_unverified" if directed else "ambiguous_axis",
                    confidence=confidence)
    return dict(verdict="ALIGNED", mode="axis", angle=r["angle"], confidence=confidence)


def aligned_crop(image, box):
    r = box["rotated"]
    w,h = max(1,round(r["width"])), max(1,round(r["height"]))
    a = math.radians(r["angle"])
    c,s = math.cos(a),math.sin(a)
    return image.transform((w,h), Image.Transform.AFFINE,
                           (c,-s,r["cx"]-w*c/2+h*s/2,s,c,r["cy"]-w*s/2-h*c/2),
                           resample=Image.Resampling.BICUBIC)

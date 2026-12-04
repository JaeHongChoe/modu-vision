"""NumPy and Pillow decoders shared with the standalone package."""

import numpy as np
from PIL import Image

MAX_BOXES = 100


def iou(box, others):
    low = np.maximum(box[:2], others[:, :2])
    high = np.minimum(box[2:], others[:, 2:])
    intersection = np.maximum(0, high - low).prod(axis=1)
    union = (
        (box[2:] - box[:2]).prod()
        + (others[:, 2:] - others[:, :2]).prod(axis=1)
        - intersection
    )
    return intersection / np.maximum(union, 1e-12)


def rect(cls, xyxy, confidence=None):
    x, y, r, b = map(float, xyxy)
    return dict(cls=cls, x=x, y=y, w=r - x, h=b - y, confidence=confidence)


def detect(session, meta, image, minimum_score=0):
    if meta.get('engine') == 'rfdetr_obb':
        return rfdetr_boxes(session, meta, image, minimum_score)
    if meta.get("tileSize"):
        return tiled_detect(session, meta, image, minimum_score)
    return detect_window(session, meta, image, minimum_score)


def detect_window(session, meta, image, minimum_score):
    width, height = image.size
    iw, ih = meta["input_size"]
    scale = min(iw / width, ih / height)
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    pixels = np.full((ih, iw, 3), meta["pad"], dtype=np.float32)
    pixels[:h, :w] = image.convert("RGB").resize((w, h), Image.Resampling.BILINEAR)
    pixels = (pixels / 255 - np.float32(meta["mean"])) / np.float32(meta["std"])
    boxes, labels = session.run(
        ["boxes", "labels"],
        {session.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]},
    )
    boxes, labels = boxes[0], labels[0]
    indices = np.flatnonzero(boxes[:, 4] >= max(meta["score_floor"], minimum_score))
    order = indices[np.argsort(-boxes[indices, 4], kind="stable")]
    result = []
    overflow_score = None
    while order.size:
        first, rest = order[0], order[1:]
        xyxy = boxes[first, :4]
        order = rest[
            (labels[rest] != labels[first])
            | (iou(xyxy, boxes[rest, :4]) <= meta["nms_iou"])
        ]
        original = np.clip(
            xyxy * [width / w, height / h, width / w, height / h],
            0,
            [width, height, width, height],
        )
        if original[2] > original[0] and original[3] > original[1]:
            if len(result) == MAX_BOXES:
                overflow_score = float(boxes[first, 4])
                break
            result.append(
                rect(meta["classes"][labels[first]], original, float(boxes[first, 4]))
            )
    return result, overflow_score


def classify(session, meta, image):
    resized = image.convert("RGB").resize(
        tuple(meta["input_size"]), Image.Resampling.BILINEAR
    )
    pixels = np.asarray(resized, dtype=np.float32) / 255
    pixels = (pixels - np.asarray(meta["mean"], dtype=np.float32)) / np.asarray(
        meta["std"], dtype=np.float32
    )
    logits = session.run(
        None, {session.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]}
    )[0][0]
    probs = np.exp(logits - logits.max())
    index = int(probs.argmax())
    return meta["classes"][index], float(probs[index] / probs.sum())


def rfdetr_boxes(session, meta, image, minimum_score):
    """RF-DETR OBB rescales the four vertices before refitting in photo pixels."""
    import cv2

    pixels = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
    pixels = cv2.resize(pixels, tuple(meta["input_size"]), interpolation=cv2.INTER_LINEAR)
    pixels = (pixels - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])
    geometry, logits, radians = session.run(
        ["dets", "labels", "angles"], {session.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]}
    )
    # The last column is the reserved no-object class.
    scores = 1 / (1 + np.exp(-np.clip(logits[0], -80, 80)))
    order = np.argsort(-scores.ravel(), kind="stable")[:meta["numSelect"]]
    result = []
    for flat in order:
        query, label = divmod(int(flat), scores.shape[1])
        score = float(scores[query, label])
        if score < max(meta["score_floor"], minimum_score):
            break
        if label >= len(meta["classes"]):
            continue
        if len(result) == MAX_BOXES:
            return result, score
        cx, cy, w, h = map(float, geometry[0, query])
        angle = float(np.rad2deg(radians[0, query, 0]))
        vertices = cv2.boxPoints(((cx, cy), (w, h), angle)) * np.float32(image.size)
        center, (w, h), angle = cv2.minAreaRect(vertices)
        if min(w, h) <= 0:
            continue
        outline = cv2.boxPoints((center, (w, h), angle))
        lo, hi = outline.min(axis=0), outline.max(axis=0)
        clipped = np.any(lo < 0) or np.any(hi > image.size)
        box = rect(meta["classes"][label], np.concatenate([np.maximum(0, lo), np.minimum(image.size, hi)]), score)
        if w < h:
            w, h, angle = h, w, angle + 90
        box.update(rotated=dict(cx=center[0], cy=center[1], width=w, height=h,
                                angle=(angle + 90) % 180 - 90),
                   axisConfidence=0.0 if clipped else score)
        if box["w"] > 0 and box["h"] > 0:
            result.append(box)
    return result, None

def tiled_detect(session, meta, image, minimum_score):
    if __package__:
        from .inspection_tiles import windows
    else:
        from inspection_tiles import windows
    candidates = []
    overflow = []
    for window in windows(image.size, meta["tileSize"], meta["tileOverlap"]):
        boxes, extra = detect_window(session, meta, image.crop(window), minimum_score)
        if extra is not None:
            overflow.append(extra)
        for box in boxes:
            box["x"] += window[0]
            box["y"] += window[1]
            candidates.append((box, window))
    result = merge_tiles(candidates, meta["nms_iou"])
    if len(result) > MAX_BOXES:
        overflow.append(result[MAX_BOXES]["confidence"])
    return result[:MAX_BOXES], max(overflow, default=None)


def merge_tiles(candidates, threshold):
    kept = []
    for box, window in sorted(candidates, key=lambda row: -row[0]["confidence"]):
        l, t = box["x"], box["y"]
        r, b = l + box["w"], t + box["h"]
        for other, source in kept:
            if other["cls"] != box["cls"] or source == window:
                continue
            x, y = other["x"], other["y"]
            right, bottom = x + other["w"], y + other["h"]
            inter = max(0, min(r, right)-max(l,x))*max(0,min(b,bottom)-max(t,y))
            a, c = box["w"]*box["h"], other["w"]*other["h"]
            seam = any(abs(edge-border) < 2 and low < border < high
                       for edge, border, low, high in (
                           (l,window[0],x,right),(r,window[2],x,right),
                           (t,window[1],y,bottom),(b,window[3],y,bottom),
                           (x,source[0],l,r),(right,source[2],l,r),
                           (y,source[1],t,b),(bottom,source[3],t,b)))
            if seam and inter >= .5*min(a,c):
                other.update(x=min(l,x), y=min(t,y), w=max(r,right)-min(l,x),
                             h=max(b,bottom)-min(t,y))
                break
            if inter > threshold*(a+c-inter):
                break
        else:
            kept.append((box.copy(), window))
    return [box for box, _ in kept]

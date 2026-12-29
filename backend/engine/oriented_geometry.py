"""Original pixel-edge coordinates, clockwise long-axis degrees modulo 180."""
import math

import cv2
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator


class RotatedBox(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    cx: float
    cy: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    angle: float = Field(ge=-90, lt=90)
    direction: bool | None = None  # True means head along positive canonical axis.

    @model_validator(mode="after")
    def long_axis(self):
        if self.width < self.height:
            raise ValueError("width must be the long side")
        if self.direction is not None and self.width <= self.height * 1.05:
            raise ValueError("near-square boxes have no stable head")
        return self

    def corners(self):
        theta = math.radians(self.angle)
        u = np.array([math.cos(theta), math.sin(theta)])
        v = np.array([-u[1], u[0]])
        if self.direction is False:
            u, v = -u, -v
        a, b = self.width * u / 2, self.height * v / 2
        return np.array([a-b, a+b, -a+b, -a-b]) + [self.cx, self.cy]

    def envelope(self):
        points = self.corners()
        return [*points.min(axis=0), *np.ptp(points, axis=0)]


def minimum_box(points, directed=False):
    points = np.asarray(points, dtype=np.float32)
    if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3 or not np.isfinite(points).all():
        raise ValueError("invalid polygon")
    (cx, cy), (w, h), angle = cv2.minAreaRect(points)
    if h > w:
        w, h, angle = h, w, angle + 90
    angle = (angle + 90) % 180 - 90
    direction = None
    if directed and len(points) == 4 and w > h * 1.05:
        theta = math.radians(angle)
        direction = bool((points[0] - [cx, cy]) @ [math.cos(theta), math.sin(theta)] > 0)
    return RotatedBox(cx=cx, cy=cy, width=w, height=h, angle=angle, direction=direction)


def mask_box(mask, left=0):
    """``left``: the column of the photo that the first column of ``mask`` is."""
    # Pixels cover unit squares. Use boundary vertices instead of pixel centres.
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    points = np.concatenate(contours).reshape(-1, 2) + (left, 0)
    return minimum_box(np.concatenate([points + offset for offset in ((0,0),(1,0),(1,1),(0,1))]))


def angle_error(actual, predicted):
    return abs((actual - predicted + 90) % 180 - 90)


def rotated_iou(first, second):
    a, b = [((box.cx,box.cy),(box.width,box.height),box.angle) for box in (first,second)]
    _, points = cv2.rotatedRectangleIntersection(a,b)
    intersection = cv2.contourArea(points) if points is not None else 0.
    union = first.width * first.height + second.width * second.height - intersection
    return min(1., max(0., intersection / union)) if union > 0 else 0.

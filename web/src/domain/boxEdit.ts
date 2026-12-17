import type { Box } from '../api/types';
import { clamp, nudgeBox, resizeFromCorner, type Corner, type Point } from './boxes';
import { toPixels } from './detectionGeometry';
import * as R from './rotated';

/**
 * 박스 편집기가 쓰는 계산. 축에 평행한 박스(퍼센트 x, y, w, h)와 회전 박스(원본 픽셀 rotated)를
 * 한 모양으로 다룬다. 회전 박스는 사진 크기(픽셀)가 있어야 계산할 수 있다.
 */
export type Size = R.PixelSize;

export const isRotatedBox = (b: Box): b is Box & { rotated: R.Rotated } => Boolean(b.rotated);

/** 회전 박스를 담은 박스. x, y, w, h는 외접 사각형(퍼센트)이다. */
export function withRotated(base: Box, r: R.Rotated, size: Size): Box {
  return { ...base, rotated: r, ...R.envelopePercent(r, size) };
}

/** 축에 평행한 박스를 회전 박스(각도 0)로 바꾼다. 위치와 크기는 그대로다. */
export function toRotatedBox(b: Box, size: Size): Box {
  if (b.rotated) return b;
  const px = toPixels(b, size);
  return withRotated(b, R.fromRect(px), size);
}

/** 회전 박스를 축에 평행한 박스로 바꾼다 (외접 사각형이 된다). */
export function toAxisBox(b: Box): Box {
  const { rotated, ...rest } = b;
  void rotated;
  return rest;
}

/** 박스를 화면에 놓는 스타일. 회전 박스는 중심 기준 회전이고, 사진 비율이 그대로이므로 회전이 정확하다. */
export function boxCss(
  b: Pick<Box, 'x' | 'y' | 'w' | 'h' | 'rotated'>,
  size: Size | null,
): Record<string, string> {
  const r = b.rotated;
  if (r && size)
    return {
      left: `${((r.cx - r.width / 2) / size.width) * 100}%`,
      top: `${((r.cy - r.height / 2) / size.height) * 100}%`,
      width: `${(r.width / size.width) * 100}%`,
      height: `${(r.height / size.height) * 100}%`,
      transform: `rotate(${r.angle}deg)`,
    };
  return { left: `${b.x}%`, top: `${b.y}%`, width: `${b.w}%`, height: `${b.h}%` };
}

export const toPixelPoint = (p: Point, size: Size): R.Pt => ({
  x: (p.x / 100) * size.width,
  y: (p.y / 100) * size.height,
});

/** 퍼센트만큼 옮긴다. 회전 박스는 사진 밖으로 나가지 않게 중심을 제한한다. */
export function moveBox(b: Box, dx: number, dy: number, size: Size | null): Box {
  if (b.rotated && size) {
    const moved = R.keepInside(
      {
        ...b.rotated,
        cx: b.rotated.cx + (dx / 100) * size.width,
        cy: b.rotated.cy + (dy / 100) * size.height,
      },
      size,
    );
    return withRotated(b, moved, size);
  }
  return { ...b, x: clamp(b.x + dx, 0, 100 - b.w), y: clamp(b.y + dy, 0, 100 - b.h) };
}

/** 모서리를 끌 때의 시작 상태: 모서리 손잡이와 포인터 사이의 간격(픽셀)을 기억해 두면 손잡이가 튀지 않는다. */
export function grabOffset(b: Box, corner: Corner, pointer: Point, size: Size | null): R.Pt {
  if (!b.rotated || !size) return { x: 0, y: 0 };
  const at = R.cornerPoint(b.rotated, corner);
  const p = toPixelPoint(pointer, size);
  return { x: at.x - p.x, y: at.y - p.y };
}

/**
 * 모서리를 끈다. 축 평행 박스는 시작점에서의 이동량(dx, dy)으로, 회전 박스는 포인터의 현재 위치로 계산한다.
 * 반대편 모서리는 고정이다.
 */
export function resizeBox(
  b: Box,
  corner: Corner,
  drag: { dx: number; dy: number; pointer: Point; grab: R.Pt },
  size: Size | null,
): Box {
  if (b.rotated && size) {
    const p = toPixelPoint(drag.pointer, size);
    const next = R.resizeRotated(
      b.rotated,
      corner,
      { x: p.x + drag.grab.x, y: p.y + drag.grab.y },
      size,
    );
    return withRotated(b, next, size);
  }
  return { ...b, ...resizeFromCorner(b, corner, drag.dx, drag.dy) };
}

/** 위쪽 긴 변의 손잡이가 잘리면 반대쪽 변을 쓴다. 양쪽 모두 잘리면 박스 안에 둔다. */
export function rotationHandleSide(r: R.Rotated, size: Size, stage: StagePx) {
  const radians = (r.angle * Math.PI) / 180;
  // 박스 테두리에서 원 중심까지 17px, 반지름 7px에 여유를 둔다.
  const distance = (r.height * stage.height) / (2 * size.height) + 17;
  const fits = (sign: number) => {
    const x = (r.cx * stage.width) / size.width + sign * distance * Math.sin(radians);
    const y = (r.cy * stage.height) / size.height - sign * distance * Math.cos(radians);
    return x >= 10 && y >= 10 && x <= stage.width - 10 && y <= stage.height - 10;
  };
  return fits(1) ? 'top' : fits(-1) ? 'bottom' : 'inside';
}

/** 반대쪽 손잡이에서는 포인터를 중심에 대칭시킨다. 머리 방향은 뒤집지 않는다. */
export function rotateBoxTo(
  b: Box,
  pointer: Point,
  size: Size,
  snapStep?: number,
  opposite = false,
): Box {
  if (!b.rotated) return b;
  const { cx, cy } = b.rotated;
  const p = toPixelPoint(pointer, size);
  const raw = R.angleFromPointer(
    { x: cx, y: cy },
    opposite ? { x: 2 * cx - p.x, y: 2 * cy - p.y } : p,
  );
  return withRotated(b, R.setAngle(b.rotated, snapStep ? R.snap(raw, snapStep) : raw, size), size);
}

export function rotateBoxBy(b: Box, delta: number, size: Size): Box {
  return b.rotated ? withRotated(b, R.rotateBy(b.rotated, delta, size), size) : b;
}

export function setBoxAngle(b: Box, angle: number, size: Size): Box {
  return b.rotated ? withRotated(b, R.setAngle(b.rotated, angle, size), size) : b;
}

export function flipBoxDirection(b: Box, size: Size): Box {
  return b.rotated ? withRotated(b, R.flipDirection(b.rotated), size) : b;
}

export function clearBoxDirection(b: Box, size: Size): Box {
  return b.rotated ? withRotated(b, R.clearDirection(b.rotated), size) : b;
}

/** 방향 있음 설정이 꺼진 프로젝트는 서버가 방향을 받지 않는다 (422 direction_disabled). 저장할 때 뺀다. */
export function withoutDirection(b: Box): Box {
  if (!b.rotated || b.rotated.direction === undefined) return b;
  return { ...b, rotated: R.clearDirection(b.rotated) };
}

/**
 * 키보드: 화살표 이동, Shift+화살표 크기, , . 로 1° 회전, Shift+, . (< >) 로 15° 회전, H 머리 방향 뒤집기.
 * 알 수 없는 키면 null.
 */
export function nudgeAny(
  b: Box,
  key: string,
  shift: boolean,
  size: Size | null,
  directionEnabled = false,
): Box | null {
  if (b.rotated && size) {
    // ] 는 사전 박스 검수의 '다음 사진' 키이므로 회전 키는 쉼표·마침표(왼쪽·오른쪽)로 둔다
    if (key === ',' || key === '.') {
      const step = shift ? R.LARGE_STEP : R.SMALL_STEP;
      return rotateBoxBy(b, key === '.' ? step : -step, size);
    }
    if (key === '<' || key === '>')
      return rotateBoxBy(b, key === '>' ? R.LARGE_STEP : -R.LARGE_STEP, size);
    if ((key === 'h' || key === 'H') && directionEnabled) return flipBoxDirection(b, size);
    const next = R.nudgeRotated(b.rotated, key, shift, size);
    return next ? withRotated(b, next, size) : null;
  }
  return nudgeBox(b, key, shift);
}

/** 각도 입력 칸의 값을 읽는다. 숫자가 아니면 null. 범위를 벗어나면 [-90, 90)로 접는다. */
export function parseAngle(text: string): number | null {
  const v = Number(text.trim().replace(',', '.'));
  return text.trim() !== '' && Number.isFinite(v) ? v : null;
}

/* ---------- 화면 픽셀 단위 키보드 이동 (편집기 키표 통일) ---------- */

/** 화면에 그려진 사진의 크기(CSS 픽셀) */
export interface StagePx {
  width: number;
  height: number;
}

const ARROW_DIRS: Record<string, [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

export const isArrowKey = (key: string): boolean => key in ARROW_DIRS;

/** 축 정렬 박스의 가장 작은 변(퍼센트). 너무 작으면 손잡이를 잡을 수 없다. */
const MIN_SIDE_PERCENT = 0.5;

/**
 * 화살표로 화면 1 px(Shift는 10 px) 옮긴다. resize이면(Ctrl·Alt+화살표) 오른쪽·아래 경계를 같은 만큼 늘이거나 줄인다.
 * 문자 읽기 영역 편집기(1 / 10 픽셀, Ctrl+화살표 크기)와 같은 규칙이다. 화살표가 아니면 null.
 */
export function nudgeByScreen(
  b: Box,
  key: string,
  mods: { shift: boolean; resize: boolean },
  size: Size | null,
  stage: StagePx,
): Box | null {
  const dir = ARROW_DIRS[key];
  if (!dir || stage.width <= 0 || stage.height <= 0) return null;
  const px = mods.shift ? 10 : 1;
  const dx = (dir[0] * px * 100) / stage.width;
  const dy = (dir[1] * px * 100) / stage.height;
  if (b.rotated && size) {
    if (!mods.resize) return moveBox(b, dx, dy, size);
    const r = b.rotated;
    const next = R.normalize(
      R.keepInside(
        {
          ...r,
          width: Math.max(R.MINIMUM_SIDE, r.width + (dx / 100) * size.width),
          height: Math.max(R.MINIMUM_SIDE, r.height + (dy / 100) * size.height),
        },
        size,
      ),
    );
    return withRotated(b, next, size);
  }
  if (!mods.resize) return moveBox(b, dx, dy, null);
  return {
    ...b,
    w: clamp(b.w + dx, Math.min(b.w, MIN_SIDE_PERCENT), 100 - b.x),
    h: clamp(b.h + dy, Math.min(b.h, MIN_SIDE_PERCENT), 100 - b.y),
  };
}

/** 회전(쉼표·마침표)과 머리 방향(H) 키. 화살표는 nudgeByScreen이 맡는다. 알 수 없는 키면 null. */
export function turnKey(
  b: Box,
  key: string,
  shift: boolean,
  size: Size | null,
  directionEnabled: boolean,
): Box | null {
  if (isArrowKey(key)) return null;
  return nudgeAny(b, key, shift, size, directionEnabled);
}

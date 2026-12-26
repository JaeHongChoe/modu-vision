import type { Box } from '../api/types';

type Annotated = Readonly<Record<string, { reviewed: boolean; boxes: readonly Box[] }>>;

/** 프로젝트의 축 정렬 박스와 회전 박스 수. confirmed이면 확인한 사진만 센다. */
export function countShapes(annotations: Annotated, confirmed = false) {
  let axis = 0;
  let rotated = 0;
  for (const a of Object.values(annotations)) {
    if (confirmed && !a.reviewed) continue;
    for (const b of a.boxes)
      if (b.rotated) rotated++;
      else axis++;
  }
  return { axis, rotated };
}

/** 새 박스의 모양: 확인한 박스의 절반이 넘게 회전 박스인 프로젝트에서만 회전 박스다. */
export function usualShape(annotations: Annotated): 'axis' | 'rotated' {
  const { axis, rotated } = countShapes(annotations, true);
  return rotated > axis ? 'rotated' : 'axis';
}

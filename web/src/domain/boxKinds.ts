import { toPercent, toPixels } from './detectionGeometry';
import { serverEnvelope, type PixelSize } from './rotated';
import type { Annotation, Box } from '../api/types';

/** 박스의 종류가 없어져 저장하지 않은 상태 (서버의 코드가 아니다) */
export const KIND_GONE = 'kind_gone';

/** 종류 목록과 사진마다의 박스 (서버에서 한 번 읽은 값) */
export interface KindsView {
  classes: readonly string[];
  annotations: Readonly<Record<string, { boxes: readonly Box[] } | undefined>>;
}

/**
 * 두 번 읽은 사이에 이름이 바뀐 종류 (옛 이름 → 새 이름). 서버에 저장된 같은 박스의 종류가 없어진 이름에서 새로 생긴
 * 이름으로 바뀌었을 때만 안다고 본다. 한 종류의 박스들이 서로 다른 이름이 되었으면 이름 변경이 아니다.
 */
export function renamedKinds(before: KindsView, after: KindsView): Map<string, string> {
  const found = new Map<string, string | null>();
  const gone = new Set(before.classes.filter((c) => !after.classes.includes(c)));
  if (gone.size === 0) return new Map();
  for (const [photo, old] of Object.entries(before.annotations)) {
    const now = new Map(after.annotations[photo]?.boxes.map((b) => [b.id, b.cls]));
    for (const box of old?.boxes ?? []) {
      const cls = now.get(box.id);
      if (!gone.has(box.cls) || cls === undefined) continue;
      const fresh = !before.classes.includes(cls) && after.classes.includes(cls);
      const known = found.get(box.cls);
      found.set(box.cls, fresh && (known === undefined || known === cls) ? cls : null);
    }
  }
  return new Map([...found].filter((e): e is [string, string] => e[1] !== null));
}

/**
 * 저장된 박스로는 알 수 없지만 이름이 바뀐 것으로 보이는 종류: 목록의 다른 자리는 모두 그대로이고 그 자리에만 새
 * 이름이 있다. 짐작이므로 사람이 고르게 한다.
 */
export function likelyRename(
  before: readonly string[],
  after: readonly string[],
  kind: string,
): string | null {
  const at = before.indexOf(kind);
  const now = after[at];
  if (at < 0 || now === undefined || before.length !== after.length || before.includes(now))
    return null;
  return before.every((c, i) => i === at || after[i] === c) ? now : null;
}

/** 이름이 바뀐 종류를 끝까지 따라간다 (가 → 나 → 다) */
export function followRename(renames: ReadonlyMap<string, string>, kind: string): string {
  let now = kind;
  for (let i = 0; i <= renames.size; i++) {
    const next = renames.get(now);
    if (next === undefined || next === kind) return now;
    now = next;
  }
  return now;
}

/** 두 박스 목록이 종류의 이름 변경만 빼고 같은가 */
export function sameExceptRenames(
  before: readonly Box[],
  after: readonly Box[],
  renames: ReadonlyMap<string, string>,
): boolean {
  return (
    before.length === after.length &&
    before.every((a, i) => {
      const b = after[i] as Box;
      return (
        a.id === b.id &&
        followRename(renames, a.cls) === b.cls &&
        (['x', 'y', 'w', 'h'] as const).every((k) => Math.abs(a[k] - b[k]) < 1e-6) &&
        JSON.stringify(a.rotated ?? null) === JSON.stringify(b.rotated ?? null)
      );
    })
  );
}

/** 종류 목록에 없는 종류와 그 박스 수 */
export function goneKinds(boxes: readonly Box[], classes: readonly string[]) {
  const counts = new Map<string, number>();
  for (const b of boxes)
    if (!classes.includes(b.cls)) counts.set(b.cls, (counts.get(b.cls) ?? 0) + 1);
  return [...counts].map(([cls, count]) => ({ cls, count }));
}

/** Compare the PUT payload after its original-pixel round trip. IDs and stacking order
 * aren't part of the drawing, but coincident boxes still count separately. */
export function sameDrawing(
  sent: Pick<Annotation, 'boxes' | 'reviewed'>,
  saved: Pick<Annotation, 'boxes' | 'reviewed'>,
  size?: PixelSize,
  renames: ReadonlyMap<string, string> = new Map(),
): boolean {
  if (sent.reviewed !== saved.reviewed || sent.boxes.length !== saved.boxes.length) return false;
  const key = (box: Box, sending: boolean) => {
    const r = box.rotated;
    const rect =
      sending && size ? toPercent(r ? serverEnvelope(r, size) : toPixels(box, size), size) : box;
    // Only absorb floating-point noise from percent → pixels → percent.
    return JSON.stringify([
      sending ? followRename(renames, box.cls) : box.cls,
      ...[rect.x, rect.y, rect.w, rect.h].map((v) => v.toFixed(9)),
      r && [r.cx, r.cy, r.width, r.height, r.angle, r.direction ?? null],
    ]);
  };
  const expected = sent.boxes.map((b) => key(b, true)).sort();
  const actual = saved.boxes.map((b) => key(b, false)).sort();
  return expected.every((v, i) => v === actual[i]);
}

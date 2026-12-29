import { assistantLocal as L } from '../messages.assistantLocal';
import type { ApprovalItem } from './timeline';

const C = L.classChange;
const count = (n: unknown): n is number =>
  typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;
const ROLES: Record<string, string> = { good: '양품', defect: '불량' };

/** 사진·박스의 분류를 바꾸는 승인 카드: 사진 수와 기존 분류 → 새 분류. 서버가 확인한 값만 쓴다. */
export function classChangeLines({ tool, target }: ApprovalItem): string[] | null {
  const change = target.classChange;
  if (!change || typeof change !== 'object' || Array.isArray(change)) return null;
  const {
    task,
    unit,
    photoCount,
    changes,
    unchanged,
    boxCount,
    reason,
    reasonRequired,
    moved: movedBoxes,
  } = change as Record<string, unknown>;
  const box = tool === 'put_annotation';
  if (
    unit !== (box ? 'box' : 'photo') ||
    !count(photoCount) ||
    photoCount === 0 ||
    !count(unchanged) ||
    !Array.isArray(changes) ||
    (box && !count(boxCount))
  )
    return null;
  const name = (value: unknown) =>
    value === null
      ? C.none
      : task === 'anomaly'
        ? (ROLES[value as string] ?? String(value))
        : String(value);
  const lines: string[] = [];
  let changed = 0;
  for (const row of changes) {
    if (!row || typeof row !== 'object') return null;
    const { from, to, count: n } = row as Record<string, unknown>;
    if (!count(n) || n === 0) return null;
    for (const value of [from, to])
      if (value !== null && (typeof value !== 'string' || !value.trim())) return null;
    changed += n;
    if (!box) lines.push(C.photoLine(name(from), name(to), n));
    else if (from === null) lines.push(C.added(name(to), n));
    else if (to === null) lines.push(C.removed(name(from), n));
    else lines.push(C.boxLine(name(from), name(to), n));
  }
  if (!box && changed + unchanged !== photoCount && !(changed === 0 && unchanged === 0))
    return null;
  // 분류는 그대로이고 위치나 크기만 바뀌는 박스: 전후를 모두 보인다 (보안 검토 RV-9).
  const moved = box ? movedLines(movedBoxes, name) : [];
  if (moved === null) return null;
  lines.unshift(box ? C.box(photoCount) : changed ? C.photos(photoCount) : C.edit(photoCount));
  if (!box && target.destinationNormal) lines.push('대상 이름표는 양품으로 지정되어 있습니다.');
  if (!changed) lines.push(C.noClassChange);
  if (moved.length) lines.push(C.movedCount(moved.length), ...moved);
  if (unchanged) lines.push(box ? C.unchangedBoxes(unchanged) : C.unchangedPhotos(unchanged));
  if (typeof target.groupKey === 'string' || (tool === 'patch_photo' && target.groupKey === null))
    lines.push(C.groupKey(target.groupKey ?? ''));
  if (box && target.reviewed === true)
    lines.push(C.reviewed, ...(boxCount === 0 ? [C.reviewedEmpty] : []));
  if (reasonRequired) return null;
  if (typeof reason === 'string') lines.push('바꾸는 사유 · ' + reason);
  if (changed) lines.push(C.training);
  if (moved.length) lines.push(C.movedTraining);
  return lines;
}

type BoxRecord = Record<string, unknown>;
const numberValue = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);

/** 저장된 박스 값 전체. 위치·크기만 있고 나머지가 빠지면 카드를 만들지 않는다. */
function boxRecord(value: unknown): BoxRecord | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const record = value as BoxRecord;
  if (!(['x', 'y', 'w', 'h'] as const).every((key) => numberValue(record[key]))) return null;
  if ('rotated' in record && !rotatedRecord(record.rotated)) return null;
  return record;
}

function rotatedRecord(value: unknown): boolean {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const rotated = value as BoxRecord;
  if (
    !(['cx', 'cy', 'width', 'height', 'angle'] as const).every((key) => numberValue(rotated[key]))
  )
    return false;
  return (
    rotated.direction === undefined ||
    typeof rotated.direction === 'boolean' ||
    rotated.direction === null
  );
}

const shown = (record: BoxRecord): string => {
  const parts = [
    C.place(record.x as number, record.y as number, record.w as number, record.h as number),
  ];
  const rotated = record.rotated as BoxRecord | undefined;
  if (rotated) {
    parts.push(
      C.rotated(
        rotated.cx as number,
        rotated.cy as number,
        rotated.width as number,
        rotated.height as number,
      ),
      C.angle(rotated.angle as number),
    );
    if ('direction' in rotated) parts.push(C.head((rotated.direction as boolean | null) ?? null));
    const rotatedExtra = Object.keys(rotated)
      .filter((key) => !['cx', 'cy', 'width', 'height', 'angle', 'direction'].includes(key))
      .sort()
      .map((key) => `${key}=${JSON.stringify(rotated[key])}`);
    if (rotatedExtra.length) parts.push(C.extra(rotatedExtra.join(', ')));
  }
  const extra = Object.keys(record)
    .filter((key) => !['x', 'y', 'w', 'h', 'rotated'].includes(key))
    .sort()
    .map((key) => `${key}=${JSON.stringify(record[key])}`);
  if (extra.length) parts.push(C.extra(extra.join(', ')));
  return parts.join(' · ');
};

/** 분류는 같고 저장된 값이 바뀌는 박스의 전후. 서버가 목록을 빠뜨리거나 형식이 틀리면 null. */
function movedLines(value: unknown, name: (v: unknown) => string): string[] | null {
  if (!Array.isArray(value)) return null;
  const out: string[] = [];
  for (const row of value) {
    if (!row || typeof row !== 'object') return null;
    const { cls, before, after } = row as Record<string, unknown>;
    const previous = boxRecord(before);
    const next = boxRecord(after);
    if (typeof cls !== 'string' || !cls.trim() || !previous || !next) return null;
    out.push(C.movedLine(name(cls), shown(previous), shown(next)));
  }
  return out;
}

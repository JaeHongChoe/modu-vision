import type { WriteValue } from './approvalPreview';
import { numberOf } from './cardNames';

/**
 * 판정을 바꾸거나 지우거나 내보내거나 보내는 값. 기본값과 같아도 카드에 펼쳐 보인다. 이미 저장된 값과 같으면 바뀌는 것이 없다.
 */
const DECIDES = new Set([
  'verdict',
  'decision',
  'closureReason',
  'override',
  'action',
  'enabled',
  'resolveDuplicate',
  'replaceExisting',
  'replaceConfirmed',
  'reviewed',
  'reviewEmpty',
  'leaveOutFaulty',
  'url',
  'copyTo',
  'keepRecentModels',
  'missRateTarget',
  'reviewThreshold',
  'normalLabel',
  'goodOnlyStartingMode',
  'secondCheckPercent',
  'threshold',
  'cleanupOf',
  'duplicatePolicy',
  'label',
]);
/** 카드의 줄이 바뀌기 전과 뒤를 빠짐없이 말하는 설정. 하나라도 모르면 그 줄을 만들지 않고 승인을 막는다. */
const TOLD = new Set([
  'field_settings',
  'review_settings',
  'drift_thresholds',
  'set_retention',
  'patch_project',
  'set_gpu_settings',
]);
/** 사진 위에 그려 보인 박스의 자리와 종류 */
const DRAWN = /^body\.boxes\[\d+\]\.(rotated\.)?(x|y|w|h|cx|cy|width|height|angle|cls)$/;
const TEXT = /^body\.texts\[\d+\]$/;

export type CardValues = { open: WriteValue[]; rest: WriteValue[]; technical: WriteValue[] };

/**
 * 승인하는 사람이 읽을 값을 나눈다. 저장된 값이나 기본값과 다른 값, 비교할 값이 없는 값은 펼쳐 보인다.
 * 접는 것은 기본값과 같은 설정과 카드에 이미 말한 것뿐이다. 번호는 관리자의 기술 정보에만 있다.
 */
export function cardValues(
  tool: string,
  rows: readonly WriteValue[],
  shown: { lines: readonly string[]; ids: ReadonlySet<string>; drawn: boolean; texts: boolean },
): CardValues {
  const out: CardValues = { open: [], rest: [], technical: [] };
  const told = (row: WriteValue) =>
    row.id !== undefined
      ? shown.ids.has(numberOf(row)!) || shown.lines.some((line) => line.includes(row.value))
      : (shown.drawn && DRAWN.test(row.path)) ||
        (shown.texts && TEXT.test(row.path)) ||
        (TOLD.has(tool) && shown.lines.length > 0);
  for (const row of rows) {
    if (row.id !== undefined) out.technical.push({ ...row, value: row.id });
    if (row.technical) {
      out.technical.push(row);
      continue;
    }
    const field = /([^.[\]]+)(\[\d+\])?$/.exec(row.path)?.[1] ?? '';
    const base = row.storedValue ?? row.defaultValue;
    const same = base === row.value && (row.storedValue !== undefined || !DECIDES.has(field));
    (told(row) || same ? out.rest : out.open).push(row);
  }
  return out;
}

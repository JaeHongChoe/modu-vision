import { assistantLocal as L } from '../messages.assistantLocal';
import { change, projectFieldChange } from './settingsApproval';
import type { ApprovalItem } from './timeline';

const copy = L.project;
const percent = new Intl.NumberFormat('ko-KR', {
  style: 'percent',
  maximumSignificantDigits: 17,
});

function value(key: string, v: unknown, next: boolean) {
  switch (key) {
    case 'name':
      return typeof v === 'string' && v.trim() ? copy.quote(v) : null;
    case 'variant':
    case 'normalLabel':
      if (v === null) return next ? copy.clear : copy.empty;
      return typeof v === 'string' ? copy.quote(v) : null;
    case 'directionEnabled':
      return typeof v === 'boolean' ? (v ? copy.enabled : copy.disabled) : null;
    case 'reviewThreshold':
      if (v === null) return copy.default;
      if (typeof v !== 'number' || !Number.isFinite(v) || (next && (v < 0 || v > 1))) return null;
      return String(v);
    case 'missRateTarget':
    case 'targetReviewShare': {
      const miss = key === 'missRateTarget';
      if (v === null && next) return copy.reset(percent.format(miss ? 0.05 : 0.1));
      if (typeof v !== 'number' || !Number.isFinite(v)) return null;
      // 이전 버전이 저장한 느슨한 목표는 저장된 그대로 보인다. 새 값은 출하 기본값까지만 받는다.
      if (v < (miss ? 0.001 : 0) || v > (miss && next ? 0.05 : 1)) return null;
      return percent.format(v);
    }
    default:
      return null;
  }
}

/** null로 되돌린 목표는 기본값이다. */
const stored = (key: string, v: unknown) =>
  v === null && key === 'missRateTarget'
    ? 0.05
    : v === null && key === 'targetReviewShare'
      ? 0.1
      : v;

/** 승인에 쓰인 시점의 값만 대조한다. 설정을 새로 읽어 과거 기록을 바꾸지 않는다. */
export function projectChanges(target: ApprovalItem['target']) {
  const {
    previousProject,
    project_id: id,
    projectName,
    // 기본값으로 되돌리면 실제로 적용될 판정 기준. 서버가 계산해 카드에 함께 보낸다.
    defaultReviewThreshold: base,
    ...changes
  } = target;
  if (!id || !projectName || !previousProject || typeof previousProject !== 'object') return null;
  const rows: string[] = [];
  const changed = new Set<string>();
  for (const [key, proposed] of Object.entries(changes)) {
    if (key === 'fieldSettings') {
      const fields = projectFieldChange(previousProject[key], proposed);
      if (!fields) return null;
      rows.push(...fields);
      continue;
    }
    if (!Object.hasOwn(copy.fields, key) || !Object.hasOwn(previousProject, key)) return null;
    const current = previousProject[key];
    if (key === 'name' && current !== projectName) return null;
    const before = value(key, current, false);
    const after =
      key === 'reviewThreshold' && proposed === null && typeof base === 'number'
        ? copy.reset(String(base))
        : value(key, proposed, true);
    if (before === null || after === null) return null;
    const same = stored(key, proposed) === current;
    if (!same) changed.add(key);
    const label = copy.fields[key as keyof typeof copy.fields];
    rows.push(`${label} · ${change(before, same ? before : after)}`);
  }
  // 바뀌지 않는 값에는 그 값의 효과를 말하지 않는다. 서버도 아무것도 바꾸지 않는다.
  if (changed.has('normalLabel') && changes.normalLabel !== null) rows.push(copy.normalEffect);
  if (changed.has('missRateTarget')) rows.push(copy.missEffect);
  if (changed.has('targetReviewShare')) rows.push(copy.shareEffect);
  // 놓친 불량 비율 목표의 안내에는 이 문장이 이미 있다.
  if (
    !changed.has('missRateTarget') &&
    ['targetReviewShare', 'reviewThreshold', 'normalLabel'].some((key) => changed.has(key))
  )
    rows.push(copy.releaseEffect);
  return rows.length ? rows : null;
}

import { settings } from '../messages.access';
import { assistantLocal } from '../messages.assistantLocal';
import { evidence } from '../messages.evidence';
import { drift } from '../messages.field';
import type { ApprovalItem } from './timeline';

const M = assistantLocal.settingsChange;
const F = evidence.settings;
const percent = new Intl.NumberFormat('ko-KR', { style: 'percent', maximumSignificantDigits: 17 });

/** 두 사람 확인은 꺼짐(0) 또는 켜짐이다. 이전 판이 저장한 1–99도 켜짐으로 읽는다. */
const on = (value: number) => value !== 0;

type Values = Record<string, unknown>;
const record = (value: unknown): value is Values =>
  !!value && typeof value === 'object' && !Array.isArray(value);
/** 지금 두 번째 사람을 기다리는 건수. 두 사람 확인을 끄면 검사 판정은 더 기다리지 않는다. */
export const waitingChecks = (value: unknown): value is { inspections: number; labels: number } =>
  record(value) && int(value.inspections, 0, 1e9) && int(value.labels, 0, 1e9);
/** 원본이 없는 대기, 켜면 새로 기다릴 판정, 라인 기록의 대기. */
const checkChange = (
  value: unknown,
): value is { unreadable: number; added: number; lines: number } =>
  record(value) && ['unreadable', 'added', 'lines'].every((key) => int(value[key], 0, 1e9));
const sameKeys = (value: Values, keys: readonly string[]) =>
  keys.length === Object.keys(value).length && keys.every((k) => Object.hasOwn(value, k));
const int = (value: unknown, min: number, max: number): value is number =>
  typeof value === 'number' && Number.isInteger(value) && min <= value && value <= max;
const mode = (value: unknown): value is keyof typeof F.mode =>
  value === 'pass_while_unverified' || value === 'hold_until_verified';
const retention = (value: unknown): value is number | null => value === null || int(value, 0, 1000);
const amount = (value: number | null) => (value === null ? M.retainAll : M.count(value));
const thresholdKeys = ['reviewRate', 'passToFailRate', 'inputRelativeChange'] as const;
const threshold = (value: unknown, key: string): value is number =>
  typeof value === 'number' &&
  Number.isFinite(value) &&
  value >= 0 &&
  (key === 'inputRelativeChange' || value <= 1);

/** 바꾸기 전과 뒤. 같은 값이면 바뀌는 것이 없다고 말한다. */
export const change = (before: string, after: string) =>
  before === after ? `${before} · ${M.same}` : `${before} → ${after}`;

export function projectFieldChange(previous: unknown, proposed: unknown): string[] | null {
  if (!record(previous) || !record(proposed) || !record(proposed.expected)) return null;
  const { expected, ...changes } = proposed;
  const keys = ['fieldPendingHours', 'fieldAuditPercent', 'goodOnlyStartingMode'];
  if (
    !sameKeys(previous, keys) ||
    !sameKeys(expected, keys) ||
    keys.some((key) => previous[key] !== expected[key]) ||
    Object.keys(changes).some((key) => !keys.includes(key)) ||
    !Object.hasOwn(changes, 'fieldAuditPercent') ||
    !Object.hasOwn(changes, 'goodOnlyStartingMode')
  )
    return null;
  return fieldRows(previous, { ...previous, ...changes })?.lines ?? null;
}

function fieldRows(a: Values, b: Values) {
  const { fieldPendingHours: h1, fieldAuditPercent: p1, goodOnlyStartingMode: m1 } = a;
  const { fieldPendingHours: h2, fieldAuditPercent: p2, goodOnlyStartingMode: m2 } = b;
  if (
    !int(h1, 1, 168) ||
    !int(h2, 1, 168) ||
    !int(p1, 1, 100) ||
    !int(p2, 1, 100) ||
    !mode(m1) ||
    !mode(m2)
  )
    return null;
  const lines = [
    `${F.fieldName.audit} · ${change(`${p1}%`, `${p2}%`)}`,
    `${F.fieldName.hours} · ${change(`${h1}${F.hoursUnit}`, `${h2}${F.hoursUnit}`)}`,
    `${F.fieldName.mode} · ${change(F.mode[m1].label, F.mode[m2].label)}`,
    ...(m1 === m2 ? [] : [assistantLocal.project.releaseEffect]),
  ];
  return { lines, h1, h2, p1, p2, m1, m2 };
}

function fieldChange(
  a: Values,
  b: Values,
  second: unknown,
  scope: ApprovalItem['target']['sampleScope'],
): string[] | null {
  const keys = ['fieldPendingHours', 'fieldAuditPercent', 'goodOnlyStartingMode'];
  const values = fieldRows(a, b);
  if (!values || !int(second, 0, 100) || !sameKeys(a, keys)) return null;
  if (scope !== 'anomaly' && scope !== 'inspection' && scope !== 'sorting' && scope !== 'stored')
    return null;
  const { lines, h1, h2, p1, p2, m1, m2 } = values;
  // 두 사람 확인은 꺼짐(0) 또는 모든 합격(100)이다. 이전 판이 저장한 1–99도 켜짐으로 읽는다.
  const checked = second ? 100 : 0;
  lines.push(
    `${settings.second.summary} ${settings.second.state(second)}. ${M.actual(Math.max(checked, p1), Math.max(checked, p2))}`,
  );
  if (scope === 'stored') return [...lines, F.storedSampling];
  if (scope === 'sorting') lines.push(F.savedSampling);
  if (scope !== 'anomaly') lines.push(F.modelSampling);
  else if (m2 === 'pass_while_unverified') lines.push(F.mode.pass_while_unverified.cost);
  else if (m1 !== m2) lines.push(M.hold);
  if (p2 < p1) lines.push(M.fieldRisk);
  if (h2 > h1) lines.push(M.deadline);
  return lines;
}

/** 도우미에서 방금 저장한 값을 변화 감지의 반올림한 요약과 구별한다. */
export function savedThresholds(result: Values): string[] {
  const lines: string[] = [M.driftSaved];
  for (const key of thresholdKeys) {
    const after = result[key];
    if (!threshold(after, key)) return [M.readFresh];
    lines.push(`${drift.settings.fields[key]} · ${percent.format(after)}`);
  }
  return [...lines, M.readFresh];
}

function driftChange(a: Values, req: Values, b: Values, reset: unknown): string[] | null {
  if (
    !sameKeys(a, [...thresholdKeys, 'revision']) ||
    !Array.isArray(reset) ||
    reset.length !== 0 ||
    !int(a.revision, 0, Number.MAX_SAFE_INTEGER) ||
    req.revision !== a.revision ||
    !thresholdKeys.some((key) => Object.hasOwn(req, key))
  )
    return null;
  const lines = [];
  let wider = false;
  let changed = false;
  for (const key of thresholdKeys) {
    const before = a[key];
    const after = b[key];
    const requested = Object.hasOwn(req, key);
    if (
      !threshold(before, key) ||
      !threshold(after, key) ||
      after !== (requested ? req[key] : before)
    )
      return null;
    if (after > before) wider = true;
    if (after !== before) changed = true;
    const [now, next] = [percent.format(before), percent.format(after)];
    lines.push(
      `${drift.settings.fields[key]} · ${requested ? change(now, next) : `${now} → ${next} (${M.unchanged})`}`,
    );
  }
  if (!Number.isSafeInteger(b.revision) || b.revision !== a.revision + Number(changed)) return null;
  lines.push(drift.settings.lead);
  if (wider) lines.push(M.driftRisk);
  return lines;
}

/** 요청에서 생략한 항목은 현재 값 그대로 남는지까지 확인한다. */
export function settingsChange({ tool, target }: ApprovalItem): string[] | null {
  const {
    previousSettings: a,
    requestedSettings: req,
    nextSettings: b,
    expectedSettings: expected,
    defaultedThresholds: reset,
  } = target;
  if (
    !record(a) ||
    !record(req) ||
    !record(b) ||
    !sameKeys(b, Object.keys(a)) ||
    Object.keys(req).some((k) => !Object.hasOwn(a, k))
  )
    return null;
  if (tool === 'drift_thresholds')
    return expected === undefined ? driftChange(a, req, b, reset) : null;
  if (
    Object.keys(a).some((k) =>
      Object.hasOwn(req, k)
        ? req[k] !== b[k]
        : b[k] !== a[k] ||
          !(
            (tool === 'field_settings' && k === 'fieldPendingHours') ||
            (tool === 'review_settings' && (k === 'secondCheckBlind' || k === 'partCheckAllowed'))
          ),
    ) ||
    (expected !== undefined &&
      ((tool !== 'field_settings' && tool !== 'review_settings') ||
        !record(expected) ||
        (tool === 'field_settings' && !sameKeys(expected, Object.keys(a))) ||
        Object.keys(expected).some((k) => a[k] !== expected[k]))) ||
    reset !== undefined
  )
    return null;
  switch (tool) {
    case 'field_settings':
      return fieldChange(a, b, target.otherSamplePercent, target.sampleScope);
    case 'review_settings': {
      const before = a.secondCheckPercent;
      const after = b.secondCheckPercent;
      const blind = a.secondCheckBlind;
      const next = b.secondCheckBlind;
      const S = settings.second;
      const lines: string[] = [];
      if (!int(before, 0, 100) || !int(after, 0, 100)) return null;
      // 이전 서버의 응답에는 가림이나 부품 직접 확인 설정이 없을 수 있다.
      const extra = Object.keys(a).filter((k) => k !== 'secondCheckPercent');
      if (extra.some((k) => k !== 'secondCheckBlind' && k !== 'partCheckAllowed')) return null;
      if (extra.includes('secondCheckBlind')) {
        if (typeof blind !== 'boolean' || typeof next !== 'boolean') return null;
        lines.push(change(S.blindNow(blind), S.blindNow(next)));
      }
      if (extra.includes('partCheckAllowed')) {
        const part = a.partCheckAllowed;
        const partNext = b.partCheckAllowed;
        if (typeof part !== 'boolean' || typeof partNext !== 'boolean') return null;
        lines.push(change(S.partNow(part), S.partNow(partNext)));
      }
      const audit = target.otherSamplePercent;
      if (!int(audit, 1, 100)) return null;
      const waiting = target.waitingChecks;
      const changed = target.checkChange;
      if (!waitingChecks(waiting) || !checkChange(changed)) return null;
      return [
        `${S.percent} · ${on(before) === on(after) ? S.now(before) + ' · ' + M.same : M.secondChange(before, after)}`,
        on(before) && !on(after)
          ? M.waitingSettled(waiting.inspections)
          : M.waiting(waiting.inspections),
        ...(changed.unreadable ? [M.waitingUnreadable(changed.unreadable)] : []),
        ...(changed.added ? [M.newlyChecked(changed.added)] : []),
        ...(changed.lines ? [M.waitingLines(changed.lines)] : []),
        ...(waiting.labels ? [M.waitingLabels(waiting.labels)] : []),
        ...lines,
        `${F.fieldName.audit} ${audit}%. ${M.actual(Math.max(audit, before ? 100 : 0), Math.max(audit, after ? 100 : 0))}`,
      ];
    }
    case 'set_retention': {
      const before = a.keepRecentModels;
      const after = b.keepRecentModels;
      if (!sameKeys(a, ['keepRecentModels']) || !retention(before) || !retention(after))
        return null;
      const line = `${M.retention} · ${change(amount(before), amount(after))}`;
      if (before === after) return [line];
      return after === null
        ? [line, M.stopCleanup]
        : [line, after === 0 ? M.removeAll : M.removeOlder, M.protected];
    }
    default:
      return null;
  }
}

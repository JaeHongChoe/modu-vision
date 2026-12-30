import type { DriftWatch, WatchMeasure } from '../api/generated';
import { driftWatch as M } from '../messages.drift';
import { drift as DAILY } from '../messages.field';

/** 변화 감지 칸의 다음 할 일 하나 */
export type NextAction =
  'camera' | 'size' | 'collect' | 'retrain' | 'reference' | 'evidence' | 'wait' | 'none';

const INPUTS = new Set(['brightness', 'contrast', 'sharpness', 'pixels']);

/** 무엇이 달라졌는지 말할 항목: 단계가 가장 높은 것, 같으면 보류를 일으킨 항목과 모델 점수를 먼저 */
export function headlineMeasure(w: DriftWatch): WatchMeasure | null {
  const held = new Set(w.hold?.measures ?? []);
  const raised = w.measures.filter((m) => (m.level ?? 0) > 0 || held.has(m.key));
  if (!raised.length) return null;
  const rank = (m: WatchMeasure) =>
    (m.level ?? 0) * 4 + (held.has(m.key) ? 2 : 0) + (m.key === 'score' ? 1 : 0);
  return [...raised].sort((a, b) => rank(b) - rank(a))[0] ?? null;
}

/** 오늘 검사한 사진이 거의 모두 불합격이면 그 문장이 정상·판단 전의 문장을 대신한다 */
export function rejectedDay(w: DriftWatch): string | null {
  return w.state === 'normal' || w.state === 'collecting' ? (w.dailyRejections ?? null) : null;
}

/** 계산은 되었고 견준 항목이 모두 범위 안인데 일부 항목만 견주지 못한 상태 */
export function comparedInRange(w: DriftWatch): boolean {
  return (
    w.state === 'incomplete' &&
    !w.issues?.includes('calculation') &&
    w.measures.some((m) => m.level === 0) &&
    w.measures.every((m) => !m.level)
  );
}

/** out: 변화 감지 화면의 허용 범위를 벗어난 항목이 있음 */
export function nextAction(w: DriftWatch, out = false): NextAction {
  if (rejectedDay(w)) return 'camera';
  if (out && ['normal', 'collecting', 'incomplete'].includes(w.state)) return 'evidence';
  if (w.state === 'no_model') return 'none';
  if (w.state === 'no_reference') return w.reference ? 'none' : 'reference';
  if (w.state === 'incomplete') return 'collect';
  if (w.state === 'collecting') return 'wait';
  if (w.state === 'normal') return 'none';
  const top = headlineMeasure(w);
  if (!top) return w.state === 'held' ? 'collect' : 'none';
  if (top.key === 'pixels') return 'size';
  if (INPUTS.has(top.key)) return 'camera';
  if (top.key === 'score' && w.state === 'held') return 'retrain';
  return 'collect';
}

/** 비교한 입력의 이름: 올린 사진, 등록한 폴더의 지금 이름, 라인 키의 장비 이름. 키의 번호는 화면에 쓰지 않는다 */
export function inputLabel(key: string, name: string | null | undefined): string {
  if (key === 'run') return M.inputs.run;
  if (key === 'watch') return M.inputs.watch;
  if (key === 'unknown') return M.inputs.unknown;
  if (key.startsWith('folder:')) return M.inputs.folder(name ?? null);
  return M.inputs.line(name ?? null);
}

/** 보류가 없는데도 합격 후보를 사람이 확인하는 입력마다 한 문장 (변화를 판단하는 장수와 자동 합격 전에 확인하는 장수를 함께) */
export function earningSentences(w: DriftWatch): string[] {
  if (
    w.passHold === 'drift_no_reference' ||
    w.passHold === 'drift_calculation_failed' ||
    w.passHold === 'stop_unconfirmed'
  )
    return [M.earning[w.passHold]];
  const measured = ['normal', 'caution', 'collecting', 'incomplete'].includes(w.state);
  if (!measured || w.settings.holdAt === 'off' || !w.modelId) return [];
  if (!w.inputs?.length) return w.passHold ? [M.earning.none(w.required, w.window)] : [];
  const open = w.inputs.filter((i) => !i.cleared);
  const few = open.filter((i) => i.photos < w.window);
  const ranges = open
    .filter((i) => i.photos >= w.window)
    .map((i) => M.earning.range(inputLabel(i.key, i.name), w.window));
  if (few.length < 2)
    return [
      ...few.map((i) => M.earning.count(inputLabel(i.key, i.name), i.photos, w.required, w.window)),
      ...ranges,
    ];
  const counted = few.map((i) => M.earning.counted(inputLabel(i.key, i.name), i.photos));
  return [M.earning.counts(counted.join(', '), w.required, w.window), ...ranges];
}

/** 화면의 한 문장: 무엇이 바뀌었는지 (사진 수 포함). 바뀐 것이 없으면 null */
export function changeSentence(
  m: WatchMeasure | null,
  source: 'training' | 'evaluation' | null = 'training',
): string | null {
  if (!m?.level || m.n == null || m.value == null) return null;
  const name = M.measure.names[m.key];
  if (m.key === 'score') return M.measure.score(m.n, m.direction === 'up');
  if (INPUTS.has(m.key))
    return M.measure.input(name, m.n, m.outside ?? 0, m.value, m.direction === 'up', source);
  return M.measure.rate(name, m.n, m.value, m.reference ?? 0);
}

/** 항목별 표의 값 한 줄 */
export function measureDetail(m: WatchMeasure, required: number): string {
  if (m.level == null)
    return m.reason === 'reference_small'
      ? M.details.referenceSmall
      : M.details.windowSmall(m.n ?? 0, required);
  if (m.key === 'score') return M.details.score(m.value ?? 0, m.p ?? 1);
  if (INPUTS.has(m.key)) return M.details.share(m.value ?? 0, m.expected ?? 0);
  return M.details.rate(m.value ?? 0, m.reference ?? 0);
}

export function judgement(m: WatchMeasure): string {
  return m.level == null ? M.details.notMeasured : M.details.levels[Math.min(m.level, 2)]!;
}

/** 서버의 상태를 한 문장으로 */
function headline(w: DriftWatch): string {
  const sentence = changeSentence(headlineMeasure(w), w.reference?.inputSource ?? null);
  switch (w.state) {
    case 'no_model':
      return M.headline.noModel;
    case 'no_reference':
      return w.reference ? M.headline.smallReference : M.headline.noReference;
    case 'collecting':
      return earningSentences(w).length
        ? M.headline.gathering
        : M.headline.collecting(w.photos, w.required);
    case 'normal':
      return M.headline.normal(w.photos);
    case 'held':
      if (w.recovered) return M.headline.recovered;
      return sentence ?? M.headline.unknown;
    case 'incomplete':
      return comparedInRange(w) ? M.headline.partial : M.headline.incomplete;
    default:
      return sentence ?? M.headline.incomplete;
  }
}

/** 날짜별 판정 변화를 읽어야 결론이 정해지는 상태. 그 전에는 정상이라고도 할 일이 없다고도 하지 않는다. */
export const needsDays = (w: DriftWatch) =>
  !rejectedDay(w) && ['normal', 'collecting', 'incomplete'].includes(w.state);

export interface Conclusion {
  /** M.states의 열쇠. out: 날짜별 판정 변화에 허용 범위를 벗어난 항목이 있음 */
  state: string;
  sentence: string;
  /** 결론에 밀렸지만 숨기지 않는 다른 사실 */
  also: string | null;
}

/**
 * 변화 감지의 결론 하나. 운영 현황의 칸과 변화 감지 화면이 함께 쓴다. 결론은 서버의 상태이며, 그 상태가 할 일을 말하지
 * 않을 때만(정상 · 판단 전 · 확인 필요) 날짜별로 허용 범위를 벗어난 항목이 앞선다. 오늘 사진이 거의 모두 불합격이면 그것이
 * 먼저다. out: 벗어난 항목의 이름
 */
export function conclusion(w: DriftWatch, out: readonly string[]): Conclusion {
  const beyond = out.length ? M.headline.out(DAILY.headline.out(out.length), out) : null;
  const rejected = rejectedDay(w);
  if (rejected) return { state: 'incomplete', sentence: rejected, also: beyond };
  const said = headline(w);
  if (beyond && ['normal', 'collecting', 'incomplete'].includes(w.state))
    return { state: 'out', sentence: beyond, also: said };
  return { state: w.state, sentence: said, also: beyond };
}

const TONES: Partial<Record<string, 'ok' | 'warn' | 'bad'>> = {
  normal: 'ok',
  caution: 'warn',
  held: 'bad',
  incomplete: 'warn',
  out: 'warn',
};
export const stateTone = (state: string) => TONES[state];

/** 막대그림의 칸: 기준선(평가 사진 비율)과 최근 사진 비율. 가장 큰 값으로 높이를 맞춘다. */
export function chartBars(chart: NonNullable<DriftWatch['chart']>) {
  const top = Math.max(...chart.reference, ...chart.recent, 0.0001);
  return chart.recent.map((recent, i) => ({
    recent,
    reference: chart.reference[i] ?? 0,
    recentHeight: recent / top,
    referenceHeight: (chart.reference[i] ?? 0) / top,
  }));
}

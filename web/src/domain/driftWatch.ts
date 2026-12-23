import type { DriftWatch, WatchMeasure } from '../api/generated';
import { driftWatch as M } from '../messages.drift';

/** 변화 감지 칸의 다음 할 일 하나 */
export type NextAction = 'camera' | 'collect' | 'retrain' | 'reference' | 'wait' | 'none';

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

export function nextAction(w: DriftWatch): NextAction {
  if (w.state === 'no_model') return 'none';
  if (w.state === 'no_reference') return w.reference ? 'none' : 'reference';
  if (w.state === 'incomplete') return 'collect';
  if (w.state === 'collecting') return 'wait';
  if (w.state === 'normal') return 'none';
  const top = headlineMeasure(w);
  if (!top) return w.state === 'held' ? 'collect' : 'none';
  if (INPUTS.has(top.key)) return 'camera';
  if (top.key === 'score' && w.state === 'held') return 'retrain';
  return 'collect';
}

/** 모델 점수의 중앙값이 움직인 쪽. 한쪽이라도 모르면 null (서버의 direction은 중앙값이 같아도 값이 있다) */
function medianShift(m: WatchMeasure): 'up' | 'down' | 'same' | null {
  if (m.recent == null || m.reference == null) return null;
  return m.recent === m.reference ? 'same' : m.recent > m.reference ? 'up' : 'down';
}

/** 화면의 한 문장: 무엇이 바뀌었는지 (사진 수 포함). 바뀐 것이 없으면 null */
export function changeSentence(
  m: WatchMeasure | null,
  source: 'training' | 'evaluation' | null = 'training',
): string | null {
  if (!m?.level || m.n == null || m.value == null) return null;
  const name = M.measure.names[m.key];
  if (m.key === 'score') return M.measure.score(m.n, medianShift(m));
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

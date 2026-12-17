import { describe, expect, it } from 'vitest';
import { curvesRefetchInterval } from './trainingInsightHooks';
import type { CurveSeries, TrainingCurves } from './trainingInsight';

const series = (state: CurveSeries['state'], candidate: number | null = null): CurveSeries => ({
  jobId: `job_${candidate ?? 0}`,
  candidate,
  selected: false,
  state,
  method: 'epochs',
  totalEpochs: 5,
  keptEpoch: null,
  points: [],
  updatedAt: null,
});

const curves = (kind: TrainingCurves['kind'], list: CurveSeries[]): TrainingCurves => ({
  runId: kind === 'search' ? 'search_1' : 'job_1',
  kind,
  series: list,
});

describe('curvesRefetchInterval', () => {
  it('does not poll a run the screen does not show as in progress', () => {
    expect(curvesRefetchInterval(false, curves('training', [series('running')]))).toBe(false);
    expect(curvesRefetchInterval(false, undefined)).toBe(false);
  });

  it('polls a single training until it ends, then stops', () => {
    expect(curvesRefetchInterval(true, undefined)).toBe(4000);
    expect(curvesRefetchInterval(true, curves('training', [series('running')]))).toBe(4000);
    expect(curvesRefetchInterval(true, curves('training', [series('done')]))).toBe(false);
  });

  it('keeps polling a search between candidates, while the next one is not yet added', () => {
    // 앞 설정이 끝났고 다음 설정은 아직 목록에 없다: 멈추면 다음 설정의 곡선이 보이지 않는다.
    expect(curvesRefetchInterval(true, curves('search', [series('done', 1)]))).toBe(4000);
    // 시작 직전 잠깐 실패로 보인 후보가 있어도 진행 중인 동안은 다시 읽는다.
    expect(curvesRefetchInterval(true, curves('search', [series('failed', 1)]))).toBe(4000);
  });
});

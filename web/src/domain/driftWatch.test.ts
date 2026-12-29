import { describe, expect, it } from 'vitest';
import type { DriftWatch, WatchMeasure } from '../api/generated';
import {
  changeSentence,
  chartBars,
  conclusion,
  earningSentences,
  headlineMeasure,
  inputLabel,
  measureDetail,
  nextAction,
  rejectedDay,
  stateTone,
} from './driftWatch';

function watch(over: Partial<DriftWatch>): DriftWatch {
  return {
    state: 'normal',
    modelId: 'm',
    level: 0,
    photos: 200,
    required: 100,
    window: 200,
    windowFrom: null,
    windowTo: null,
    since: null,
    changedAt: null,
    hold: null,
    recovered: false,
    measures: [],
    chart: null,
    settings: { holdAt: 'severe', revision: 0 },
    canManage: true,
    reference: {
      builtAt: '2026-12-01T00:00:00Z',
      evaluationPhotos: 100,
      scorePhotos: 80,
      inputPhotos: 300,
      inputSource: 'training',
    },
    history: [],
    ...over,
  };
}
const m = (
  key: WatchMeasure['key'],
  level: number | null,
  extra: Partial<WatchMeasure> = {},
): WatchMeasure => ({
  key,
  level,
  m: 100,
  n: 200,
  ...extra,
});

describe('변화 감지의 상태 하나와 다음 할 일 하나', () => {
  it('판단 전·정상·기준 없음은 할 일을 하나만 말한다', () => {
    expect(nextAction(watch({ state: 'collecting' }))).toBe('wait');
    expect(nextAction(watch({ state: 'normal' }))).toBe('none');
    expect(nextAction(watch({ state: 'no_reference', reference: null }))).toBe('reference');
    expect(nextAction(watch({ state: 'no_reference' }))).toBe('none');
    expect(nextAction(watch({ state: 'no_model' }))).toBe('none');
  });

  it('사진의 밝기·선명도가 바뀌면 카메라와 조명, 점수만 바뀌면 이름표, 보류 중 점수면 다시 학습', () => {
    const lighting = [
      m('score', 1),
      m('brightness', 2, { value: 0.4, outside: 80, direction: 'down' }),
    ];
    expect(
      nextAction(
        watch({
          state: 'held',
          measures: lighting,
          hold: { holdId: 'incident', placedAt: 't', level: 2, measures: ['brightness'] },
        }),
      ),
    ).toBe('camera');
    expect(
      nextAction(watch({ state: 'caution', measures: [m('score', 1, { value: 0.12 })] })),
    ).toBe('collect');
    expect(
      nextAction(
        watch({
          state: 'held',
          measures: [m('score', 2)],
          hold: { holdId: 'incident', placedAt: 't', level: 2, measures: ['score'] },
        }),
      ),
    ).toBe('retrain');
    expect(
      nextAction(
        watch({
          state: 'caution',
          measures: [m('rejectRate', 1, { value: 0.2, reference: 0.01 })],
        }),
      ),
    ).toBe('collect');
  });

  it('오늘 사진이 거의 모두 불합격이면 정상이라고 하지 않고 촬영 조건부터 보게 한다', () => {
    const dailyRejections = '오늘 검사한 20장 중 18장이 불합격입니다.';
    for (const state of ['normal', 'collecting'] as const) {
      expect(rejectedDay(watch({ state, dailyRejections }))).toBe(dailyRejections);
      expect(nextAction(watch({ state, dailyRejections }))).toBe('camera');
    }
    // 이미 다른 이유를 말하는 상태는 그 문장과 할 일을 그대로 둔다
    expect(rejectedDay(watch({ state: 'caution', dailyRejections }))).toBeNull();
    expect(nextAction(watch({ state: 'no_reference', reference: null, dailyRejections }))).toBe(
      'reference',
    );
  });

  it('해상도만 바뀌면 되돌리거나 다시 학습하도록 말한다', () => {
    const w = watch({ state: 'held', measures: [m('pixels', 2)] });
    expect(nextAction(w)).toBe('size');
  });

  it('보류가 없어도 합격 후보를 사람이 확인하는 이유를 입력마다 말한다', () => {
    const line = (over: object) => ({
      key: 'line:1',
      name: '서쪽',
      state: 'normal' as const,
      level: 0,
      photos: 150,
      unscored: 0,
      windowFrom: null,
      windowTo: null,
      changedAt: null,
      cleared: false,
      ...over,
    });
    const folder = line({ key: 'run', name: null, photos: 200, cleared: true });
    expect(earningSentences(watch({ inputs: [line({}), folder] }))).toEqual([
      '라인 서쪽: 사진 150장을 비교했습니다. 변화는 100장부터 판단하고, 200장을 확인할 때까지 비교를 계속합니다.',
    ]);
    // 입력이 둘이면 두 조건을 되풀이하지 않는다
    expect(
      earningSentences(watch({ inputs: [line({}), line({ key: 'run', name: null, photos: 9 })] })),
    ).toEqual([
      '입력마다 비교한 사진: 라인 서쪽 150장, 올린 사진 9장. 변화는 100장부터 판단하고, 200장을 확인할 때까지 비교를 계속합니다.',
    ]);
    expect(earningSentences(watch({ inputs: [line({ photos: 200 })] }))[0]).toContain(
      '평가 사진의 범위를 벗어난 사진이 있어',
    );
    expect(earningSentences(watch({ passHold: 'drift_collecting' }))).toHaveLength(1);
    expect(earningSentences(watch({ passHold: 'stop_unconfirmed' }))[0]).toContain('저장하는 중');
    expect(
      earningSentences(watch({ passHold: 'drift_no_reference', reference: null }))[0],
    ).toContain('비교 기준이 없어');
    expect(
      earningSentences(watch({ inputs: [line({})], settings: { holdAt: 'off', revision: 1 } })),
    ).toEqual([]);
    expect(earningSentences(watch({ state: 'held', inputs: [line({})] }))).toEqual([]);
  });

  it('가장 높은 단계의 항목을 말하고, 같으면 보류를 일으킨 항목과 모델 점수를 먼저 말한다', () => {
    const w = watch({ measures: [m('pixels', 1), m('score', 1), m('sharpness', 2)] });
    expect(headlineMeasure(w)?.key).toBe('sharpness');
    expect(headlineMeasure(watch({ measures: [m('pixels', 1), m('score', 1)] }))?.key).toBe(
      'score',
    );
    // 측정값이 돌아와도 보류를 일으킨 항목을 말한다
    const recovered = watch({
      state: 'held',
      recovered: true,
      measures: [m('score', 0), m('brightness', 0)],
      hold: { holdId: 'incident', placedAt: 't', level: 2, measures: ['brightness'] },
    });
    expect(headlineMeasure(recovered)?.key).toBe('brightness');
    expect(headlineMeasure(watch({ measures: [m('score', 0)] }))).toBeNull();
  });

  it('바뀐 것을 사진 수와 함께 한 문장으로 말한다', () => {
    expect(
      changeSentence(m('brightness', 2, { value: 0.31, outside: 62, direction: 'down' })),
    ).toBe(
      '최근 사진 200장 중 62장(31%)의 밝기가 학습 사진의 범위를 벗어났습니다. 대부분 낮아졌습니다.',
    );
    expect(changeSentence(m('score', 2, { value: 0.4, direction: 'up' }))).toContain('불량 쪽으로');
    expect(changeSentence(m('reviewRate', 1, { value: 0.12, reference: 0.03 }))).toBe(
      '최근 사진 200장의 재검 후보 비율이 12%로, 평가 때의 3%보다 높습니다.',
    );
    expect(changeSentence(m('score', null))).toBeNull();
  });

  it('판단하지 않은 항목은 그 이유를, 판단한 항목은 수치를 보인다', () => {
    expect(measureDetail(m('score', null, { reason: 'window_small', n: 37 }), 100)).toBe(
      '사진 37/100장',
    );
    expect(measureDetail(m('score', null, { reason: 'reference_small' }), 100)).toContain(
      '평가 사진이 적어',
    );
    expect(measureDetail(m('score', 1, { value: 0.123, p: 0.00002 }), 100)).toBe(
      '분포 차이 PSI 0.12 · 우연일 확률 0.01% 미만',
    );
    expect(measureDetail(m('contrast', 0, { value: 0.02, expected: 0.02 }), 100)).toBe(
      '범위 밖 2% (변화가 없을 때 약 2%)',
    );
  });

  it('막대 높이는 가장 큰 비율에 맞춘다', () => {
    const bars = chartBars({
      key: 'score',
      edges: [0.5],
      reference: [0.5, 0.5],
      recent: [0.2, 0.8],
    });
    expect(bars.map((b) => b.recentHeight)).toEqual([0.25, 1]);
    expect(bars.map((b) => b.referenceHeight)).toEqual([0.625, 0.625]);
  });
});

describe('비교한 입력의 이름', () => {
  it('폴더는 지금 이름으로 부르고 등록 번호는 보이지 않는다', () => {
    const id = 'folder:0123456789abcdef0123456789abcdef';
    expect(inputLabel(id, '2라인 입고')).toBe('폴더 2라인 입고');
    expect(inputLabel(id, null)).toBe('등록을 해제한 폴더');
    expect(inputLabel('unknown', null)).toBe('출처를 확인할 수 없는 사진');
    expect(inputLabel('line:3', '검사대 1')).toBe('라인 검사대 1');
  });
});

describe('변화 감지의 결론은 상태마다 다르고, 벗어난 항목은 어느 상태에서도 숨기지 않는다', () => {
  const out = ['재검률', '밝기 변화'];
  const beyond = '허용 범위를 벗어난 항목이 2개 있습니다 (재검률, 밝기 변화).';

  it('벗어난 항목이 없으면 서버의 상태를 그대로 말한다', () => {
    expect(conclusion(watch({}), [])).toEqual({
      state: 'normal',
      sentence: '최근 사진 200장이 평가 사진과 같은 범위에 있습니다.',
      also: null,
    });
  });

  it('할 일이 없는 상태에서만 벗어난 항목이 앞선다', () => {
    for (const state of ['normal', 'collecting', 'incomplete'] as const) {
      const said = conclusion(watch({ state, photos: 40 }), out);
      expect([said.state, said.sentence]).toEqual(['out', beyond]);
      expect(said.also).toBe(conclusion(watch({ state, photos: 40 }), []).sentence);
    }
  });

  it('보류, 주의, 비교 기준 없음과 불합격이 몰린 날은 제 문장을 먼저 말한다', () => {
    const brightness = m('brightness', 2, { n: 200, outside: 124, value: 0.62, direction: 'down' });
    const scenes = [
      watch({ state: 'held', measures: [brightness] }),
      watch({ state: 'caution', measures: [{ ...brightness, level: 1 }] }),
      watch({ state: 'no_reference', reference: null }),
      watch({ dailyRejections: '오늘 검사한 20장 중 18장이 불합격입니다.' }),
    ].map((w) => conclusion(w, out));
    expect(scenes.map((c) => c.state)).toEqual(['held', 'caution', 'no_reference', 'incomplete']);
    expect(scenes[3]!.sentence).toBe('오늘 검사한 20장 중 18장이 불합격입니다.');
    for (const c of scenes) {
      expect(c.sentence).not.toContain('허용 범위를 벗어난 항목');
      expect(c.also).toBe(beyond);
    }
    expect(scenes.map((c) => stateTone(c.state))).toEqual(['bad', 'warn', undefined, 'warn']);
  });
});

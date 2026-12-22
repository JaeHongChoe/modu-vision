import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { fakeRoutingForecast } from '../api/fake/routingForecast';
import { HELD_GATE, fakeEvidence } from '../api/fake/evidence';
import type { RoutingForecast } from '../api/routingForecast';
import { ForecastView } from '../screens/result/RoutingForecast';
import { PassProgressDetails, PassProgressLine } from '../screens/result/PassProgress';
import { conditionCells, conditionNote, withinYear, type PassCondition } from './passProgress';

const row = (r: Partial<PassCondition> & Pick<PassCondition, 'key' | 'state'>) =>
  r as PassCondition;
const FIELD = { key: 'field_defects', state: 'unmet', unit: 'part' } as const;
const conditions: PassCondition[] = [
  row({ key: 'designated', state: 'met' }),
  row({ key: 'stored_defects', state: 'met', unit: 'photo', required: 30, has: 40, remaining: 0 }),
  row({ key: 'stored_missed', state: 'met', unit: 'photo', required: 0, has: 0 }),
  row({ ...FIELD, required: 97, has: 20, remaining: 77 }),
];
const base = fakeRoutingForecast('m1', fakeEvidence(HELD_GATE, 0.05), 5);
type Progress = NonNullable<RoutingForecast['progress']>;
const forecast = (extra: Partial<Progress> = {}): RoutingForecast => ({
  ...base,
  progress: { conditions, target: 0.05, fieldBase: 97, fieldMissed: 0, ...extra },
});
const text = (html: string) =>
  html
    .replace(/<!-- -->/g, '')
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ');
const details = (f: RoutingForecast) =>
  text(renderToStaticMarkup(createElement(PassProgressDetails, { forecast: f })));
const line = (f: RoutingForecast) =>
  text(renderToStaticMarkup(createElement(PassProgressLine, { forecast: f })));

describe('자동 합격까지 남은 조건', () => {
  it('필요·현재·남은 양을 단위와 함께 보인다', () => {
    expect(conditionCells(conditions[3]!)).toEqual({
      required: '97개 이상',
      has: '20개',
      remaining: '77개',
    });
    expect(line(forecast())).toContain('자동 합격 조건 4개 중 3개 충족');
    expect(details(forecast())).toContain('현장에서 확정한 불량 부품 97개 이상 20개 77개');
  });

  it('재지 않은 값을 0으로 쓰지 않고, 채울 수 없는 조건을 남은 수로 쓰지 않는다', () => {
    const unknown = conditionCells(
      row({ key: 'stored_missed', state: 'unmeasured', unit: 'photo', required: 0 }),
    );
    expect(unknown).toEqual({ required: '0장', has: '미측정', remaining: '미측정' });
    const missed = row({
      key: 'stored_missed',
      state: 'blocked',
      unit: 'photo',
      required: 0,
      has: 2,
    });
    expect(conditionCells(missed)).toMatchObject({ has: '2장', remaining: '이 모델로 충족 불가' });
    expect(conditionNote(missed)).toContain('다시 학습');
  });

  it('앞선 사진 때문에 셀 수 없는 수를 0개로 쓰지 않는다', () => {
    const field = { ...FIELD, required: 97, has: 0, remaining: 97 };
    const deleted = row({ ...field, state: 'blocked', reason: 'deleted_review' });
    expect(conditionCells(deleted)).toMatchObject({
      has: '집계 보류',
      remaining: '추가 확인만으로 충족 불가',
    });
    const waiting = row({ ...field, state: 'waiting', reason: 'earlier_review' });
    expect(conditionCells(waiting).has).toBe('집계 대기');
    expect(conditionCells({ ...waiting, has: 3 }).has).toBe('3개');
  });

  it('모르는 보류 사유도 충족으로 보이지 않는다', () => {
    const other = row({ key: 'other', state: 'unmet', reason: 'something_new' });
    expect(conditionCells(other)).toMatchObject({ has: '있음', remaining: '확인 필요' });
    expect(conditionNote(other)).toContain('보류 사유를 확인하지 못했습니다');
  });

  it('놓친 불량이 필요한 수를 늘렸고 확인한 수는 유지된다고 알린다', () => {
    const raised = [
      ...conditions.slice(0, 3),
      row({ ...FIELD, required: 127, has: 21, remaining: 106 }),
    ];
    expect(details(forecast({ conditions: raised, fieldMissed: 1 }))).toContain(
      '97개에서 127개로 늘었습니다. 이미 확인한 수는 유지됩니다.',
    );
    expect(details(forecast())).not.toContain('늘었습니다');
    expect(details(forecast())).toContain('0개부터 다시 셉니다');
  });

  it('예상 시점은 근거·범위와 함께 예상으로만 쓰고, 자료가 모자라면 날짜를 쓰지 않는다', () => {
    const pace = { status: 'estimate', windowDays: 14, parts: 14, remaining: 77 } as const;
    const known = forecast({ pace: { ...pace, days: 77, daysLow: 46, daysHigh: 141 } });
    expect(details(known)).toContain('약 77일이 걸립니다');
    expect(details(known)).toContain('46일 ~ 141일');
    expect(details(known)).toContain('자동 합격을 허용한다는 뜻이 아닙니다');
    const late = details(forecast({ pace: { ...pace, days: 400, daysLow: 200, daysHigh: null } }));
    expect(late).toContain('1년 이상 걸립니다');
    expect(late).not.toContain('400');
    const short = {
      ...pace,
      status: 'not_enough',
      parts: 2,
      minimumDays: 3,
      minimumParts: 5,
    } as const;
    expect(details(forecast({ pace: short }))).toContain('자료 부족');
    expect(line(forecast({ pace: short }))).toContain('예상 시점: 자료 부족');
    for (const status of ['other_conditions', 'waiting'] as const) {
      const html = details(forecast({ pace: { ...pace, status } }));
      expect(html).toContain('계산하지 않음');
      expect(html).not.toMatch(/약 \d+일/);
    }
    expect([withinYear(365), withinYear(366), withinYear(null)]).toEqual([365, null, null]);
  });

  it('허용 뒤의 양은 예상과 근거를 함께 보이고, 놓친 불량이 있으면 숫자를 보이지 않는다', () => {
    const opened = {
      split: 'test',
      photos: 106,
      passed: 90,
      rejected: 9,
      review: 7,
      sample: 5,
      personShare: 0.113,
      personShareLow: 0.08,
      personShareHigh: 0.17,
    };
    const html = details(forecast({ opened }));
    expect(html).toContain('허용 후 약 113장(예상, 95% 범위 80~170장)');
    expect(html).toContain('시험 사진 106장');
    expect(html).toContain('자동 합격 허용 가정');
    expect(html).toContain('보장하지 않습니다');
    expect(html).not.toContain('줄지 않을 것으로');
    const same = details(forecast({ opened: { ...opened, personShare: 0.9 } }));
    expect(same).toContain('사람이 확인할 양이 줄지 않을 것으로 예상합니다');
    const refused = details(forecast({ openedUnavailable: 'evaluation_missed' }));
    expect(refused).toContain('불량을 놓치거나 잘못 판정해 계산하지 않습니다');
    expect(refused).not.toContain('허용 후 약');
  });

  it('허용 중이거나 서버가 조건을 주지 않으면 아무것도 보이지 않는다', () => {
    expect(details({ ...forecast(), held: false })).toBe('');
    expect(line(base)).toBe('');
  });

  it('조건 표가 있으면 같은 근거를 문장으로 두 번 적지 않고, 평가 사진의 재검에 범위를 붙인다', () => {
    const view = (f: RoutingForecast) =>
      text(
        renderToStaticMarkup(
          createElement(ForecastView, { forecast: f, variant: 'full', titleId: 't' }),
        ),
      );
    expect(view(base)).toContain('자동 합격에 아직 필요한 근거');
    expect(view(forecast())).not.toContain('자동 합격에 아직 필요한 근거');
    expect(view(forecast())).toContain('자동 합격 보류 적용');
  });
});

import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { calibration as M, calibrationReasons, cutoff, pct } from './messages.calibration';
import { routingReasons } from './messages.routing';
import { inspection, result } from './messages';
import { reviewLoad } from './domain/resultDecision';
import { region } from './messages.region';
import { ForecastView, ReviewFigure } from './screens/result/RoutingForecast';
import { ForecastBasis } from './screens/operation/ForecastBasis';
import { Compare } from './screens/operation/CalibrationPanel';
import { createFakeCalibration } from './api/fake/calibration';
import type { RoutingForecast } from './api/routingForecast';
import { opened } from './api/release.fixture';

const text = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

describe('첫날 기준 맞춤 문구', () => {
  it('검사자와 보기 전용 사용자의 권한에 맞춰 확인 수와 요청할 사람을 안내합니다', () => {
    for (const [needed, flagged, count] of [
      [100, 10, 100],
      [0, 7, 7],
    ] as const) {
      const inspector = M.pendingChecks(needed, flagged, true);
      const viewer = M.pendingChecks(needed, flagged, false);
      expect(inspector).toContain(count + '장 더');
      expect(viewer).toContain(count + '장 더');
      expect(inspector).toContain('검사 기록에서 해당 검사를 열어 재검을 마치십시오');
      expect(viewer).toContain('검사자나 담당자에게 판정 확인을 요청하십시오');
      expect(viewer).not.toMatch(/마치십시오|확정하십시오|다시 학습하십시오/);
    }
    expect(M.rejectProgress(2, 10)).toContain('확신도 50% 이상');
    expect(M.rejectProgress(2, 10)).toContain('2장 / 불합격 기준 맞춤에 최소 10장');
  });
  it('비율과 기준값을 정해진 자리수로 씁니다', () => {
    expect(pct(0.834)).toBe('83.4%');
    expect(pct(0)).toBe('0%');
    expect(pct(null)).toBe('—');
    expect(cutoff(0.9976)).toBe('99.76%');
    expect(cutoff(0.6)).toBe('60%');
    expect(cutoff(0.8739)).toBe('87.39%');
    expect(M.passCutoff).toBe('판정 기준(양품 확신도)');
    expect(M.trainingCutoff(cutoff(0.93))).toBe('학습 때 정한 판정 기준 93%');
    expect(cutoff(0.99996)).toBe('99.996%');
    expect(cutoff(1)).toBe('100%');
    expect(pct(0.99996)).toBe('99.996%');
    expect(pct(1 / 5000)).toBe('0.1% 미만');
  });

  it('맞춘 기준의 수치에는 95% 범위를 두지 않고 같은 사진으로 맞춘 값임을 적습니다', async () => {
    const c = await createFakeCalibration(() => 'm').calibration('p', 'm');
    const html = renderToStaticMarkup(
      createElement(Compare, {
        before: c.before!.held,
        after: c.after!.held,
        beforeOpen: c.before!.opened,
        afterOpen: c.after!.opened,
        percent: 5,
        limit: 0.05,
      }),
    );
    const shares = [...html.matchAll(/<tr>(.*?)<\/tr>/gs)]
      .map((row) => [...row[1]!.matchAll(/<td[^>]*>(.*?)<\/td>/gs)].map((cell) => text(cell[1]!)))
      .filter((cells) => cells[0]?.includes('95% 범위'));
    expect(shares).toHaveLength(2);
    for (const [, fitted] of shares) expect(fitted).not.toContain('95%');
    expect(text(html)).toContain(
      '같은 사진으로 맞춘 값입니다. 실제 운영에서는 이보다 나쁠 수 있습니다.',
    );
  });

  it('사람이 확인하는 비율은 95% 범위가 있을 때만 범위를 붙입니다', () => {
    expect(M.share(0.5, 0.45, 0.55)).toBe('50% (95% 범위 45%~55%)');
    expect(M.share(0.5, null, null)).toBe('50%');
  });

  it('자동 불합격 중지 이유는 재검 이유 목록과 검사 화면에 함께 있습니다', () => {
    for (const [code, line] of Object.entries(calibrationReasons)) {
      expect(routingReasons[code]).toBe(line);
      expect(inspection.reasons[code]).toBe(line);
    }
  });

  it('마지막 판정이 불확실할 때 반올림으로 같아 보이는 서로 다른 예측을 구별합니다', () => {
    const scores = [0.859991, 0.859992];
    expect(M.conflictPrediction('정상', 0.859991, scores)).toBe(
      '모델 예측 ‘정상’ · 확신도 86.00% (원점수 0.859991)',
    );
    expect(M.conflictPrediction('정상', 0.859992, scores)).toContain('원점수 0.859992');
    expect(M.conflictPrediction('정상', 0.86, [0.86, 0.86])).toBe(
      '모델 예측 ‘정상’ · 확신도 86.00%',
    );
    expect(M.conflictCount(21, 20)).toContain('21장 중 20장');
    expect(M.conflictReview(false, '142')).toBe('검사 보기 · 142번');
    expect(M.conflictBody(false)).toContain('담당자에게 확인을 요청');
    expect(M.conflictBody(true)).toContain('다시 판정');
    for (const inspect of [true, false])
      expect(M.conflictBody(inspect)).toContain('검사 영역 기록을 읽을 수 없어');
    expect(M.conflictBody(true)).toContain('다시 검사해 확정');
    expect(M.conflictVerdict('NG', null)).toBe('불합격 확정 · 시각 확인 불가');
  });

  it('기준 맞춤 이력도 자동 불합격 중지로 표시합니다', () => {
    expect(M.settingText(0.98, 0.88, true)).toBe('판정 기준 98% · 불합격 기준 88%');
    expect(M.settingText(0.98, 0.88, false)).toBe('판정 기준 98% · 자동 불합격 중지');
  });

  it('두 사람 확인을 기다리지 않고 중지한 당시 표본을 현재 확인 수와 구분합니다', () => {
    const now = {
      samples: 0,
      overturned: 0,
      pendingAtStop: 2,
      samplesAtStop: 3,
      overturnedAtStop: 2,
    };
    expect(M.noticeSafety(now)).toContain('중지 당시 불합격 표본 3장 중 2장');
    expect(M.noticeSafety(now)).toContain('두 사람 확인을 마치지 않은 2장');
    expect(M.noticeSafety({ ...now, pendingAtStop: 0 })).not.toContain('두 사람 확인');
    expect(M.noticeSafety({})).not.toContain('0장');
  });

  it('불합격 표본 줄은 표본이 없으면 그렇다고 말합니다', () => {
    const first = { since: 0, samples: 3, overturned: 2, overturnLower95: 0.094, limit: 0.05 };
    expect(M.safetyLead(0.05)).toContain('100%이면 모두 확인');
    expect(M.safetyLead(0.05)).toContain('한쪽 95% 하한이 5%를 넘으면');
    expect(M.safetyLine({ ...first, samples: 5, overturned: 1, overturnLower95: null })).toContain(
      '하한 계산 불가',
    );
    expect(M.safetyLine({ ...first, samples: 0, overturned: 0, overturnLower95: null })).toBe(
      '확인한 불합격 표본이 아직 없습니다.',
    );
    expect(M.safetyLine(first)).toBe('확인한 불합격 표본 3장 중 양품 2장 (하한 9.4%)');
    expect(M.safetyLine({ ...first, since: 1760000000 })).toMatch(
      /2025-10-\d\d \d\d:\d\d:\d\d 이후 접수분 · 확인한 불합격 표본 3장 중 양품 2장 \(하한 9\.4%\)/,
    );
    expect(M.safetyLine({ ...first, overturnLower95: 0.05001 })).toContain('하한 5% 초과');
    expect(M.safetyLine({ ...first, overturnLower95: 0.05 })).not.toContain('초과');
  });

  it('표본 확인 전 두 비율은 분모가 다르고 전수 확인 시 자동 불합격은 없습니다', () => {
    expect(M.rate(8, 303, M.noCandidates)).toBe('8장 / 303장 (2.6%)');
    expect(M.rate(8, 127, M.notMeasured)).toBe('8장 / 127장 (6.3%)');
    expect(M.rate(0, 0, M.notMeasured)).toBe('미측정');
    expect(M.goodRejected(8, 100)).toBe('후보 8장 중 0장');
    expect(M.goodRejected(8, 5)).toBe('후보 8장 중 약 7.6장');
    expect(M.remaining(1, 99)).toBe('0.1장 미만');
  });

  it('맞추는 규칙은 기준 숫자를 그대로 말합니다', () => {
    const rules = M.rules(0.05, 100, 10).join(' ');
    expect(rules).toContain('양품이 5% 이하');
    expect(rules).toContain('10장 이상');
    expect(rules).toContain('100장 이상');
    expect(rules).toContain('낮추지 않습니다');
  });
});

describe('결과 화면 예측의 단서', () => {
  const base: RoutingForecast = {
    modelId: 'active',
    held: false,
    auditPercent: 0,
    basis: 'random_within_training',
    evaluation: {
      split: 'test',
      photos: 100,
      passed: 30,
      rejected: 36,
      review: 34,
      reviewGood: 15,
      reviewDefects: 19,
      rejectSample: 0,
      toPerson: 34,
      personShare: 0.34,
      good: 45,
      goodRejected: 0,
      goodRejectUpper95: 0.0787,
    },
    daily: {
      photos: 1000,
      source: 'example',
      days: 0,
      toPerson: 340,
      toPersonLow: 250,
      toPersonHigh: 450,
    },
    fieldBatch: null,
  };
  const render = (f: RoutingForecast) =>
    text(
      renderToStaticMarkup(
        createElement(
          MemoryRouter,
          null,
          createElement(ForecastBasis, { forecast: f, projectId: 'p' }),
        ),
      ),
    );

  it('사람이 확인할 양과 함께 불합격 후보로 간 양품 수도 결과와 지정 창에 보입니다', () => {
    const counts = {
      ...base.evaluation!,
      split: 'val',
      photos: 32,
      good: 16,
      goodRejected: 16,
      passed: 0,
      rejected: 32,
      review: 0,
      reviewGood: 0,
      reviewDefects: 0,
      rejectSample: 1,
      toPerson: 1,
      personShare: 1 / 32,
      goodRejectUpper95: 1,
    };
    const renderFigure = (change: Partial<typeof counts>, dialog: boolean, regionHold = false) => {
      const query = {
        data: {
          ...base,
          held: true,
          auditPercent: 5,
          evaluation: { ...counts, ...change },
          ...(regionHold ? { regionHold: 'inspection_region_missed' as const } : {}),
        },
        isFetching: false,
        isError: false,
        refetch: async () => {
          throw new Error();
        },
      };
      return text(
        renderToStaticMarkup(createElement(ReviewFigure, { query, trial: true, dialog })),
      );
    };
    for (const dialog of [false, true]) {
      expect(renderFigure({}, dialog)).toContain('약 31장');
      expect(renderFigure({}, dialog)).toContain('검증 양품 16장 모두 불합격 후보');
      expect(renderFigure({ split: 'test', goodRejected: 3 }, dialog)).toContain(
        '시험 양품 16장 중 3장이 불합격 후보',
      );
      expect(renderFigure({ goodRejected: 0 }, dialog)).not.toContain('검증 양품 16장');
      expect(renderFigure({}, dialog, true)).not.toContain('양품 16장');
    }
  });

  it('양품 기준을 되돌린 뒤에도 다시 평가하기 전까지는 이전 결과를 운영 예상으로 쓰지 않습니다', () => {
    const f: RoutingForecast = {
      ...base,
      held: true,
      regionHold: 'inspection_region_normal_changed',
    };
    const query = {
      data: f,
      isError: false,
      isFetching: false,
      refetch: async () => {
        throw new Error();
      },
    };
    const html = text(renderToStaticMarkup(createElement(ReviewFigure, { query, trial: false })));
    expect(html).toContain('예측 보류');
    expect(html).toContain('재검량을 예측할 수 없습니다');
    expect(html).not.toContain(region.status.hold.inspection_region_normal_changed);
    expect(result.noWrongOriginal(region.status.originalScope(f))).toContain(
      '학습 당시 이름표 기준',
    );
    expect(
      result.noWrongOriginal(region.status.originalScope({ ...f, regionMismatch: 'held' })),
    ).toContain('학습 당시 검사 영역 기준');
  });

  it('영역은 그대로이고 정답을 바로잡은 경우 재검량은 학습 당시 이름표로 예측하지 않습니다', () => {
    const f: RoutingForecast = {
      ...base,
      held: true,
      regionHold: 'inspection_region_missed',
      regionEvaluation: { originalTotal: 44, evaluated: 44, missed: 1 },
    };
    const query = {
      data: f,
      isError: false,
      isFetching: false,
      refetch: async () => {
        throw new Error();
      },
    };
    const html = text(renderToStaticMarkup(createElement(ReviewFigure, { query, trial: false })));
    expect(region.status.originalScope(f)).toBe('학습 당시 이름표');
    expect(region.status.originalScope({ ...f, regionMismatch: 'evaluated' })).toBe(
      '학습 당시 검사 영역',
    );
    expect(html).toContain('예측 보류');
    expect(html).toContain('학습 당시 이름표');
    expect(html).not.toContain(region.status.hold.inspection_region_missed);
  });

  it('하루 장수를 반올림하기 전의 비율로 천 장당 확인량을 셉니다', () => {
    for (const photos of [1, 434]) {
      const f = {
        ...base,
        auditPercent: 5,
        evaluation: { ...base.evaluation!, photos: 158, personShare: 0.05 },
        daily: { ...base.daily!, photos, toPerson: Math.round(0.05 * photos) },
      };
      expect(reviewLoad(f)).toEqual({ per: 50, all: false });
    }
  });

  it.each([
    [0, 'good', '양품'],
    [7, 'defect', '불량'],
  ] as const)('양품 %i/7장만으로 현장 재검량이나 구간을 예측하지 않습니다', (good, gap, label) => {
    const f: RoutingForecast = {
      ...base,
      held: true,
      auditPercent: 5,
      evaluation: {
        ...base.evaluation!,
        photos: 7,
        good,
        split: 'val',
        personShare: 0,
        passed: 0,
        rejected: 7,
        review: 0,
        rejectSample: 0,
      },
      daily: { ...base.daily!, photos: 1000, toPerson: 0, toPersonLow: 0, toPersonHigh: 410 },
      stored: { defects: 0, missed: 0, minimum: 30, needed: 30, met: false },
      fastest: ['confirm_defects'],
    };
    expect(reviewLoad(f)).toEqual({ per: null, all: false, gap });
    for (const variant of ['summary', 'dialog', 'full'] as const) {
      const html = text(
        renderToStaticMarkup(
          opened(createElement(ForecastView, { forecast: f, variant, titleId: 'empty' })),
        ),
      );
      expect(html).toContain(`검증 사진에 ${label}이 없어 현장 재검량을 예측할 수 없습니다.`);
      expect(html).not.toMatch(/하루 1,000장|95% 범위|놓친 불량 0장|설정이면|비율은 평가/);
      if (variant !== 'summary') {
        expect(html).toContain('비운영 검사는 제외합니다');
        expect(html).toContain('저장 평가가 없습니다');
        expect(html).toContain('불량 사진 30장 이상');
      }
      if (variant === 'full') {
        expect(html).toContain('검증 사진 7장의 판정');
        expect(html).toContain('불합격 7장');
      }
    }
    const forced = { ...f.evaluation!, personShare: 1, personShareLow: 1, personShareHigh: 1 };
    expect(reviewLoad({ ...f, auditPercent: 100, evaluation: forced })).toEqual({
      per: 1000,
      all: true,
    });
    expect(reviewLoad({ ...f, evaluation: { ...forced, review: 7, rejected: 0 } })).toEqual({
      per: 1000,
      all: true,
    });
  });

  it.each([
    ['normal_label_changed', '양품 이름표를 확인'],
    ['unmeasured_pass_miss', '다른 모델을 지정'],
    ['confirmed_pass_miss', '해당 검사 조건'],
    ['overdue_audit', '대기 중인 표본을 확인'],
    ['redesignation_confirmation_required', '다시 지정한 뒤 확인한 새 부품만으로는'],
    ['rotated_pass_not_offered', '회전 박스 모델에는 자동 합격을 제공하지 않으므로'],
  ] as const)('보류 사유 %s 대신 이전 평가의 충족·추가량을 내세우지 않습니다', (reason, action) => {
    const f: RoutingForecast = {
      ...base,
      held: true,
      holdReason: reason,
      fastest: ['confirm_defects'],
    };
    for (const variant of ['dialog', 'full'] as const) {
      const html = text(
        renderToStaticMarkup(
          opened(createElement(ForecastView, { forecast: f, variant, titleId: 'stop' })),
        ),
      );
      expect(html).toContain(action);
      expect(html).not.toMatch(/가장 빠른 방법|자동 합격에 필요한 근거를 갖추었습니다/);
      if (reason === 'rotated_pass_not_offered')
        expect(html).not.toContain('자동 합격에 아직 필요한 근거');
      if (reason === 'normal_label_changed')
        expect(html).not.toMatch(/340장|95% 범위|자동 합격 0장/);
    }
  });

  it('앞선 검사를 기다리는 불량을 아직 확정하지 않았다고 안내하지 않습니다', () => {
    const f: RoutingForecast = {
      modelId: 'current',
      held: true,
      auditPercent: 5,
      field: { confirmed: 0, missed: 0, needed: null, target: 0.05, waiting: true, met: false },
      fastest: [],
    };
    const html = text(
      renderToStaticMarkup(
        opened(createElement(ForecastView, { forecast: f, variant: 'full', titleId: 'waiting' })),
      ),
    );
    expect(html).toContain('이후에 확정한 불량을 현장 근거에 반영');
    expect(html).not.toContain('불량 부품이 아직 없습니다');
    expect(html).not.toContain('현장 근거로 집계된 부품이 없습니다');
  });

  it('위치를 놓쳐 근거를 충족하지 못하면 놓친 사진과 구분해 표시합니다', () => {
    const f: RoutingForecast = {
      ...base,
      held: true,
      field: { confirmed: 0, missed: 0, needed: null, target: 0.05, waiting: false, met: false },
      stored: { defects: 40, missed: 0, missedLocations: 3, minimum: 30, needed: 0, met: false },
      fastest: ['retrain_without_misses'],
    };
    const html = text(
      renderToStaticMarkup(
        opened(
          createElement(ForecastView, { forecast: f, variant: 'dialog', titleId: 'location' }),
        ),
      ),
    );
    expect(html).not.toContain('NaN');
    expect(html).toContain('놓친 불량 0장 · 위치를 찾지 못한 불량 사진 3장');
    expect(html).toContain('위치를 찾지 못한 불량이 있어');
    expect(html).toContain('불량 부품이 아직 없습니다.');
    expect(html).not.toMatch(/0장이 더 필요|놓친 불량 0개|평가에서 놓친 불량이 있어/);
  });

  it('검사한 날짜만 센 평균과 예시를 접힌 상태에서도 구별합니다', () => {
    const f: RoutingForecast = {
      ...base,
      daily: { ...base.daily!, source: 'recent', days: 2, photos: 8, toPerson: 4 },
    };
    const display = (forecast: RoutingForecast, variant: 'full' | 'summary') =>
      text(
        renderToStaticMarkup(
          opened(createElement(ForecastView, { forecast, variant, titleId: 'active-days' })),
        ),
      );
    expect(display(f, 'summary')).toContain('최근 14일 중 운영 검사 2일 평균');
    expect(display(f, 'full')).toContain('최근 14일 중 운영 검사를 한 2일의 하루 평균 검사량');
    expect(display(f, 'full')).not.toContain('예로 들었습니다');
    expect(display(base, 'summary')).toContain('검사량 예시');
    expect(display({ ...base, regionMismatch: 'held' }, 'summary')).not.toContain('검사량 예시');
  });

  it('표본 100%로 전부 사람이 확인하면 후보를 최종 판정처럼 더하지 않습니다', () => {
    const f = {
      ...base,
      auditPercent: 100,
      held: false,
      evaluation: {
        ...base.evaluation!,
        photos: 158,
        passed: 79,
        rejected: 79,
        review: 0,
        rejectSample: 158,
        personShare: 1,
        personShareLow: 1,
        personShareHigh: 1,
      },
      daily: { ...base.daily!, photos: 434, toPerson: 434, toPersonLow: 434, toPersonHigh: 434 },
    };
    const html = text(
      renderToStaticMarkup(
        opened(createElement(ForecastView, { forecast: f, variant: 'full', titleId: 'check' })),
      ),
    );
    expect(html).toContain(
      '최근 14일간 집계할 운영 검사 기록이 없어 하루 434장을 예로 들었습니다.',
    );
    expect(html).not.toContain('1,000장');
    expect(html).toContain('표본 확인에 적용하는 비율이 100%');
    expect(html.match(/표본 확인에 적용하는 비율/g)).toHaveLength(1);
    expect(html).toContain('한 번 확인 대상이 된 사진은 다시 검사해도 사람이 확인합니다.');
    expect(html).not.toContain('표본 설정');
    expect(html).toContain('‘표본 확인 비율’과 ‘두 사람 확인’ 중 높은 비율을 씁니다.');
    expect(html).toContain('모두 사람이 확인합니다');
    expect(html).toContain('합격 후보 79장');
    expect(html).toContain('불합격 후보 79장');
    expect(html).toContain('표본 확인 전 불합격 후보 0장');
    expect(html).not.toMatch(/434~434|자동 합격 79장|무작위 확인 표본 약 158장|확인 없이 불합격/);
    expect(M.share(1, 1, 1)).toBe('100%');
    expect(M.dailyRange(4, 4)).toContain('반올림');
    expect(reviewLoad({ ...f, evaluation: { ...f.evaluation, personShareLow: 0.997 } }).all).toBe(
      false,
    );
  });

  it('자동 합격 보류에 자동 불합격 기준도 없으면 표본 비율과 무관하게 전부 확인합니다', () => {
    const f = {
      ...base,
      held: true,
      auditPercent: 5,
      evaluation: {
        ...base.evaluation!,
        photos: 7,
        review: 7,
        rejected: 0,
        passed: 0,
        personShare: 1,
        personShareLow: 1,
        personShareHigh: 1,
      },
      daily: { ...base.daily!, photos: 12, toPerson: 12, toPersonLow: 12, toPersonHigh: 12 },
    };
    expect(reviewLoad(f)).toEqual({ per: 1000, all: true });
    const html = text(
      renderToStaticMarkup(
        opened(createElement(ForecastView, { forecast: f, variant: 'full', titleId: 'held' })),
      ),
    );
    expect(html).toContain('자동 불합격 기준이 없어');
    expect(html).toContain('모두 사람이 확인합니다');
    expect(html).not.toMatch(/반올림|표본 설정이 100%|적용하는 비율이 100%|약 12장/);
    expect(reviewLoad({ ...f, evaluation: { ...f.evaluation, personShareLow: 0.97 } }).all).toBe(
      false,
    );
  });

  it('시험 사진이 무작위로 고른 같은 기간 사진임을 밝히고 범위와 상한을 보입니다', () => {
    const html = render(base);
    expect(html).toContain('학습한 기간 안에서 무작위로 고른 사진');
    expect(html).toContain('95% 범위 약 250~450장');
    expect(html).toContain('시험 양품 45장 중 확인 없이 불합격 0장');
    expect(html).toContain('최대 7.9%');
    expect(html).not.toContain('현장 기준:');
  });

  it('검증에 쓴 양품과 별도 시험에 쓴 양품을 구별하고 상한을 모르면 수치를 쓰지 않습니다', () => {
    const html = render({
      ...base,
      evaluation: { ...base.evaluation!, split: 'val', goodRejectUpper95: null },
    });
    expect(html).toContain('검증 양품 45장 중 확인 없이 불합격 0장');
    expect(html).toContain('검증 사진은 모델을 고르는 데도 쓰였습니다');
    expect(html).toContain('95% 상한 계산 불가');
    expect(html).not.toContain('시험');
    expect(html).not.toContain('최대');
  });

  it('사진 구분과 선정 방법을 모르면 짐작하지 않습니다', () => {
    const html = render({
      ...base,
      basis: undefined,
      evaluation: { ...base.evaluation!, split: null },
    });
    expect(html).toContain('평가 양품 45장');
    expect(html).not.toMatch(/시험|검증|무작위/);
    expect(render({ ...base, evaluation: null })).not.toMatch(/시험|검증|무작위/);
  });

  it('사람이 확인한 현장 사진이 있으면 현장 기준 숫자와 맞춤 화면 링크를 보입니다', () => {
    const html = render({
      ...base,
      fieldBatch: { photos: 335, personShare: 0.83, goodRejected: 29, goodRejectShare: 0.097 },
    } as unknown as RoutingForecast);
    expect(html).toContain(
      '현장 기준: 사람이 확인한 현장 사진 335장에 지금 설정을 적용하면 재검과 표본 확인을 합한 비율 83%',
    );
    expect(html).toContain('확인 없이 불합격되는 양품 29장(양품의 9.7%)');
    expect(html).toContain(M.fieldBatchLink);
  });
});

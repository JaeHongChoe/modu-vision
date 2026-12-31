import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ForecastView } from '../../screens/result/RoutingForecast';
import { fakeRoutingForecast } from './routingForecast';
import { HELD_GATE, OPEN_GATE, fakeEvidence } from './evidence';
import { routingErrors, routingReasons } from '../../messages.routing';
import { inspection } from '../../messages';
import { friendlyMessage } from '../errors';
import { opened } from '../release.fixture';

const view = (f: ReturnType<typeof fakeRoutingForecast>, compact: boolean) =>
  opened(
    createElement(ForecastView, {
      forecast: f,
      variant: compact ? 'dialog' : 'full',
      titleId: 't',
    }),
  );
const text = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

describe('사람이 확인할 양', () => {
  it('삭제 전 확인을 마치지 못한 검사는 재검이나 추가 불량 확인을 해결책으로 제안하지 않습니다', () => {
    const e = fakeEvidence(HELD_GATE, 0.05);
    const f = fakeRoutingForecast(
      'm1',
      {
        ...e,
        field: {
          ...e.field!,
          deletedReview: true,
          waitingForReview: { runId: 'earlier', rowId: '1', decisionId: 'earlier-1' },
        },
      },
      5,
    );
    expect(f.field?.deletedReview).toBe(true);
    expect(f.fastest).not.toContain('finish_pass_candidates');
    expect(f.fastest).not.toContain('confirm_defects');
    const html = text(renderToStaticMarkup(view(f, true)));
    expect(html).toContain('관리자와 삭제 전 백업');
    expect(html).not.toContain('앞선 검사');
    expect(friendlyMessage('inspection_evidence_pending', '')).toContain('재검을 마치십시오');
  });
  it('검증에서 놓친 수가 없으면 현장 근거만으로 평가를 통과시키지 않는다', () => {
    const e = { ...fakeEvidence(OPEN_GATE, 0.05), validation: { defects: 40, misses: null } };
    const f = fakeRoutingForecast('m1', e, 5);
    expect(f.held).toBe(true);
    expect(f.stored).toBeNull();
    expect(f.evaluation?.passed).toBe(0);
  });

  it('검증 사진으로 잰 평가는 불량 수와 관계없이 근거로 인정하지 않는 까닭을 적는다', () => {
    const e = { ...fakeEvidence(HELD_GATE, 0.05), validation: { defects: 90, misses: 0 } };
    const f = fakeRoutingForecast('m1', e, 5, {
      split: 'val',
      total: 120,
      defects: 90,
      missed: 0,
      missedLocations: 0,
      overcalls: null,
    });
    expect(f.stored).toMatchObject({ met: false, needed: 30 });
    expect(text(renderToStaticMarkup(view(f, false)))).toContain(
      '모델 선택에 쓴 검증 사진으로 측정한 결과는 자동 합격 근거로 인정하지 않습니다. 독립 시험 불량은 0장이며 최소 30장이 필요합니다. 시험 사진은 앞으로 추가해 이름표를 확인한 사진으로 채웁니다. 시험 불량이 30장 이상 모인 뒤 새로 학습해 주십시오.',
    );
    const again = {
      ...f,
      stored: {
        ...f.stored!,
        certification: {
          met: false,
          reason: 'reevaluated' as const,
          notice: '다시 평가한 결과입니다.',
        },
      },
    };
    expect(text(renderToStaticMarkup(view(again, true)))).toContain('다시 평가한 결과입니다.');
  });

  it('보류 중: 하루 양, 남은 평가 근거와 가장 빠른 방법을 문장으로 보입니다', () => {
    const f = fakeRoutingForecast('m1', fakeEvidence(HELD_GATE, 0.05), 5);
    expect(f.held).toBe(true);
    // 양품 후보 31 + 애매 3 = 34장 재검, 확신 불량 6장 중 5% 표본
    expect(f.evaluation?.review).toBe(34);
    expect(f.evaluation?.passed).toBe(0);
    expect(f.daily?.toPerson).toBe(Math.round((1000 * (34 + 0.3)) / 40));
    const html = text(renderToStaticMarkup(view(f, false)));
    expect(html).toContain(
      `하루 1,000장을 검사할 때 약 ${f.daily?.toPerson.toLocaleString('ko-KR')}장을 사람이 확인합니다`,
    );
    expect(html).toContain('자동 합격 0장');
    expect(html).toContain('불합격 6장');
    expect(html).toContain('불합격 중 확인 표본 약 0.3장');
    expect(html).toContain('표본 확인에 적용하는 비율은 5%입니다.');
    expect(html).not.toContain('표본 설정은');
    expect(html).toContain('‘표본 확인 비율’과 ‘두 사람 확인’ 중 높은 비율');
    expect(html).toContain('비교한 불량 사진 7장 / 필요 30장 · 놓친 불량 1장');
    expect(html).toContain('평가에서 놓친 불량이 있어');
    expect(html).toContain('불량 사진 약 23장에 이름표를 붙여 추가하고 다시 학습하십시오');
    expect(html).toContain('현재 평가 비율로 추산한 양');
    expect(html).toContain('평가에 쓰는 불량 사진이 30장 이상인지 확인하십시오');
    expect(html).toContain('합격 후보를 자동으로 합격시키지 않습니다');
  });

  it('평가 사진에서 뽑힌 수를 설정 비율의 단순 곱으로 보이지 않습니다', () => {
    const f = fakeRoutingForecast('m1', fakeEvidence(HELD_GATE, 0.05), 5);
    for (const count of [0, 7]) {
      const run = { ...f, evaluation: { ...f.evaluation!, rejected: 79, rejectSample: count } };
      const html = text(renderToStaticMarkup(view(run, false)));
      expect(html).toContain(
        `불합격 79장 사람이 확인할 사진 34장(재검 3 + 보류한 합격 후보 31) 불합격 중 확인 표본 약 ${count}장`,
      );
      expect(html).toContain('표본 확인에 적용하는 비율은 5%입니다.');
      expect(html).not.toContain('표본 설정은');
      expect(html).toContain('실제 비율은 다를 수 있습니다');
      expect(html).not.toContain('표본 5%(');
    }
  });

  it('접힌 카드는 하루 양 한 줄만 보입니다', () => {
    const f = fakeRoutingForecast('m1', fakeEvidence(HELD_GATE, 0.05), 5);
    const html = text(
      renderToStaticMarkup(
        createElement(ForecastView, { forecast: f, variant: 'summary', titleId: 't' }),
      ),
    );
    expect(html).toContain('사람이 확인합니다');
    expect(html).not.toContain('자동 합격에 아직 필요한 근거');
    expect(html).not.toContain('가장 빠른 방법');
  });

  it('대화상자는 평가 사진 내역을 빼고 하루 양과 남은 근거만 보입니다', () => {
    const f = fakeRoutingForecast('m1', fakeEvidence(HELD_GATE, 0.05), 5);
    const html = text(renderToStaticMarkup(view(f, true)));
    expect(html).not.toContain('시험 사진 40장의 판정');
    expect(html).toContain('자동 합격에 아직 필요한 근거');
  });

  it('필요한 묶음 수를 알 수 없으면 현장 근거를 갖추었다고 말하지 않습니다', () => {
    const f = fakeRoutingForecast('m1', fakeEvidence(HELD_GATE, 0.05), 5);
    const unknown = { ...f, field: { ...f.field!, met: false, needed: null } };
    const html = text(renderToStaticMarkup(view(unknown, true)));
    expect(html).toContain('현장 근거: 사람이 확정한 불량');
    expect(html).not.toContain('현장 근거는 갖추었습니다');
  });

  it('열려 있으면 재검과 무작위 확인 표본을 사람이 보고 남은 근거를 말하지 않습니다', () => {
    const f = fakeRoutingForecast('m1', fakeEvidence(OPEN_GATE, 0.05), 5, undefined, true);
    expect(f.held).toBe(false);
    expect(f.fastest).toEqual([]);
    const html = text(renderToStaticMarkup(view(f, false)));
    expect(f.evaluation?.review).toBe(4);
    expect(html).toContain('재검 4장');
    expect(html).toContain('무작위 확인 표본 약 7.8장');
    expect(html).toContain('표본 확인에 적용하는 비율은 5%입니다.');
    expect(html).not.toContain('표본 설정은');
    expect(html).toContain('재검 사진은 모두 사람이 확인합니다');
    expect(html).toContain('무작위 확인 표본만 사람이 확인합니다');
    expect(html).not.toContain('자동 합격에 아직 필요한 근거');
  });

  it('재검 이유는 사진마다 구체적이고 일반 문장을 쓰지 않습니다', () => {
    for (const code of Object.keys(routingReasons)) {
      expect(inspection.reasons[code]).toBe(routingReasons[code]);
      expect(inspection.reasons[code]).not.toContain('현장 확인을 위해');
    }
  });

  it('학습 기준보다 느슨한 기준을 거절한 이유를 숫자와 함께 말합니다', () => {
    expect(routingErrors.looser_than_training('', { trainingThreshold: 0.998 })).toContain(
      '학습 때 정한 판정 기준(99.8%)보다',
    );
    expect(friendlyMessage('looser_than_training', 'x', { trainingThreshold: 0.998 })).toContain(
      '더 엄격한 기준만 저장합니다',
    );
  });
});

import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { RoutingForecast } from '../../api/routingForecast';
import { goodUnknown, reviewLoad } from '../../domain/resultDecision';
import { ForecastView } from './RoutingForecast';

const ask = '양품이 포함되었는지 확인할 수 없습니다.';
const none = '시험 사진에 양품이 없어';

/** 자동 합격을 닫은 버전에서 다시 평가한 시험 사진 10장: 합격 후보 5장은 사람이 확인할 사진에 들어 있다 */
const forecast = (evaluation: object, more: object = {}) =>
  ({
    modelId: 'm',
    held: true,
    auditPercent: 10,
    evaluation: {
      split: 'test',
      photos: 10,
      good: 5,
      passed: 0,
      rejected: 5,
      review: 5,
      rejectSample: 0.5,
      toPerson: 5.5,
      personShare: 0.55,
      ...evaluation,
    },
    daily: { photos: 1000, source: 'example', days: 0, toPerson: 550 },
    ...more,
  }) as unknown as RoutingForecast;

const view = (f: RoutingForecast) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <ForecastView forecast={f} variant="full" titleId="t" />
    </MemoryRouter>,
  );

it('합격 후보를 넣은 서버의 장수와 하루 양을 그대로 보인다', () => {
  const html = view(forecast({}));
  // 나눈 장수가 없는 답이면 전체만 그 이름으로 말한다 (V37)
  expect(html).toContain('사람이 확인할 사진 5장');
  expect(html).not.toContain('재검 5장');
  expect(html).toContain('약 550장을 사람이 확인합니다');
  expect(html).not.toContain(ask);
});

it('양품이 있는지 모르면 모른다고 하고, 없다고 하지 않으며, 서버의 예상량은 남긴다', () => {
  const html = view(forecast({ good: null }));
  expect(html).toContain(ask);
  expect(html).not.toContain(none);
  expect(html).toContain('약 550장을 사람이 확인합니다');
});

it('양품이 없다고 서버가 말하면 없다고 한다', () => {
  const html = view(forecast({ good: 0 }));
  expect(html).toContain(none);
  expect(html).not.toContain(ask);
});

it('0장이라는 이전 기록은 같은 평가의 판단이 양품을 세었을 때만 모르는 것으로 본다', () => {
  const use = (split: string) => forecast({ good: 0 }, { modelUse: { good: 5, split } });
  expect(goodUnknown(use('test'))).toBe(true);
  expect(reviewLoad(use('test'))).toEqual({ per: 550, all: false });
  // 판단이 검증 사진에서 나왔으면 시험 사진에 양품이 없다는 말은 그대로 참이다
  expect(goodUnknown(use('val'))).toBe(false);
  expect(reviewLoad(use('val'))).toMatchObject({ gap: 'good' });
});

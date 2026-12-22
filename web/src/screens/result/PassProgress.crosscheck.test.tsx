import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { fakeRoutingForecast } from '../../api/fake/routingForecast';
import { fakeEvidence, HELD_GATE } from '../../api/fake/evidence';
import { PassProgressDetails } from './PassProgress';

it('C7 첫날 불량 확정 0개만으로 검사 기록이 없다고 단정하지 않는다', () => {
  const forecast = fakeRoutingForecast('m', fakeEvidence(HELD_GATE, 0.05), 5);
  const html = renderToStaticMarkup(
    <PassProgressDetails
      forecast={{
        ...forecast,
        held: true,
        progress: {
          conditions: [],
          target: 0.05,
          fieldBase: 97,
          fieldMissed: 0,
          pace: { status: 'not_enough', parts: 0, windowDays: 0, remaining: 97 },
        },
      }}
    />,
  );
  expect(html).not.toContain('현재 기준으로 검사한 기록이 없습니다');
});

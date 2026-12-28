import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { RoutingForecast } from '../../api/routingForecast';
import { ForecastView, ReviewFigure } from './RoutingForecast';

/** 바로 세워 읽었다는 근거가 없는 평가: 수치 대신 다시 평가하라는 말과 이유만 보인다 (R10) */
const forecast = {
  modelId: 'm',
  held: true,
  auditPercent: 0,
  evaluationOrientation: {
    status: 'affected',
    photos: 2,
    unread: 0,
    canReevaluate: true,
    evaluatedAt: '2026-12-01T00:00:00+00:00',
    reevaluatedAt: null,
  },
  evaluation: null,
  daily: null,
} as RoutingForecast;

const show = (node: ReactElement) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );

const WHY =
  '저장된 평가가 방향 정보가 있는 사진 2장을 검사와 다른 방향으로 읽어 수치를 표시하지 않습니다.';

describe('다시 평가가 필요한 모델의 예상량', () => {
  it.each(['summary', 'full'] as const)('%s: 이유를 보이고 장수는 보이지 않는다', (variant) => {
    const html = show(<ForecastView forecast={forecast} variant={variant} titleId="t" />);
    expect(html).toContain('다시 평가 필요');
    expect(html).toContain(WHY);
    expect(html).not.toMatch(/1,000장|하루/);
  });

  it('판정 요약의 예상량도 같은 말을 한다', () => {
    const query = { data: forecast, isFetching: false, isError: false, refetch: () => undefined };
    const html = show(<ReviewFigure query={query as never} trial={false} fallback="50장" />);
    expect(html).toContain('다시 평가 필요');
    expect(html).toContain(WHY);
    expect(html).not.toContain('50장');
  });

  it('다시 평가한 뒤에는 새 수치가 있는 곳을 알린다', () => {
    const again = {
      ...forecast,
      evaluationOrientation: {
        ...forecast.evaluationOrientation!,
        reevaluatedAt: '2026-12-23T00:00:00+00:00',
      },
    };
    const html = show(<ForecastView forecast={again} variant="summary" titleId="t" />);
    expect(html).toContain('다시 평가한 수치는 결과 확인의 평가 기록에 있습니다.');
  });
});

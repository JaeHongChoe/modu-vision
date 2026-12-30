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
  '저장된 평가가 방향 정보가 있는 사진 2장을 검사와 다른 방향으로 읽어 현재 검사 성능을 알 수 없습니다.';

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

describe('학습 사진만 다른 방향으로 읽은 모델', () => {
  const learned = {
    modelId: 'm',
    held: true,
    auditPercent: 0,
    trainingOrientation: { status: 'affected', photos: 12, unread: 0 },
    stored: null,
    field: { confirmed: 0, missed: 0, needed: 58, target: 0.05, waiting: false, met: false },
    fastest: [],
  } as unknown as RoutingForecast;

  it('불량 사진이나 현장 확인을 더 요구하지 않고 이유를 보인다', () => {
    const html = show(<ForecastView forecast={learned} variant="full" titleId="t" />);
    expect(html).toContain('학습 사진 12장을 검사와 다른 방향으로 학습한 모델입니다.');
    expect(html).toContain('이 모델의 자동 합격은 보류되며');
    expect(html).not.toMatch(/58|불량 사진을 더|가장 빠른/);
  });

  it('확인이 끝나지 않았으면 그렇게 말하고 다시 평가하라고 하지 않는다', () => {
    const facts = {
      ...forecast.evaluationOrientation!,
      status: 'unknown',
      photos: 0,
      checking: true,
    };
    const html = show(
      <ForecastView
        forecast={{ ...forecast, evaluationOrientation: facts } as RoutingForecast}
        variant="summary"
        titleId="t"
      />,
    );
    expect(html).toContain('방향 확인 중');
    expect(html).toContain('확인은 자동으로 진행');
    expect(html).not.toContain('다시 평가');
  });
});

it('자동 합격을 열지 않는 버전의 지정 창은 그 길을 권하지 않는다 (R671)', () => {
  const held = {
    ...forecast,
    evaluationOrientation: null,
    holdReason: 'trained_from_nothing',
  } as RoutingForecast;
  const html = show(<ForecastView forecast={held} variant="dialog" titleId="t" />);
  expect(html).toContain('합격 기준');
  expect(html).not.toContain('빠른 분류');
});

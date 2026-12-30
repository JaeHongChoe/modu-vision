import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type Project } from '../../api';
import type { DriftWatch } from '../../api/generated';
import { DriftWatchCard } from './DriftWatch';

const time = '2026-12-19T10:00:00Z';
function card(measures: DriftWatch['measures'], holdAt: 'severe' | 'caution' = 'severe') {
  const status: DriftWatch = {
    modelId: 'a',
    state: 'held',
    level: measures[0]?.level ?? null,
    recovered: false,
    hold: { holdId: 'incident', placedAt: time, measures: ['brightness'], level: 2, photos: 100 },
    measures,
    photos: 100,
    window: 200,
    required: 100,
    windowFrom: time,
    windowTo: time,
    changedAt: time,
    since: time,
    settings: { holdAt },
    history: [],
    canManage: true,
    chart: null,
    reference: {
      builtAt: time,
      evaluationPhotos: 100,
      scorePhotos: 0,
      inputPhotos: 100,
      inputSource: 'evaluation',
    },
  };
  const client = new QueryClient();
  client.setQueryData(['driftWatch', 'p'], status);
  return renderToStaticMarkup(
    <StaticRouter location="/p/p/operate">
      <ApiProvider api={{ field: {} } as Api}>
        <QueryClientProvider client={client}>
          <DriftWatchCard project={{ id: 'p' } as Project} />
        </QueryClientProvider>
      </ApiProvider>
    </StaticRouter>,
  );
}

const unknown = card([{ key: 'brightness', level: null, n: 0, m: 100, reason: 'window_small' }]);
const measured = card([
  { key: 'brightness', level: 2, n: 100, m: 100, outside: 100, value: 1, direction: 'up' },
]);

it('실제 보류 상태와 측정 자료를 표시한다', () => {
  expect(unknown).toContain('자동 합격 보류');
  expect(unknown).toContain('확인하고 보류 해제');
  expect(measured).toContain('100장(100%)');
});

it('D16 측정 불가이고 recovered=false이면 복귀와 해제를 안내하지 않는다', () => {
  expect(unknown).toContain('복귀 여부를 판단할 수 없습니다');
  expect(unknown).not.toContain('측정값은 평가 사진의 범위로 돌아왔습니다');
});

it('D17 평가 사진으로 만든 밝기 기준을 학습 사진으로 소개하지 않는다', () => {
  expect(measured).toContain('밝기가 평가 사진의 범위를 벗어났습니다');
  expect(measured).not.toContain('밝기가 학습 사진의 범위를 벗어났습니다');
});

const caution = card(
  [{ key: 'brightness', level: 1, n: 100, m: 100, outside: 20, value: 0.2, direction: 'up' }],
  'caution',
);

it('D21 주의부터 보류하는 설정에서 주의는 알림만 보낸다고 안내하지 않는다', () => {
  expect(caution).not.toContain('주의 단계는 알리기만 합니다');
});

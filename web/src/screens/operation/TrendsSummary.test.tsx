import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { Api, Project } from '../../api';
import { ApiProvider } from '../../api/context';
import type { OperationTrends } from '../../api/generated';
import { TrendsSummary } from './TrendsSummary';

const data = {
  timeZone: 'Asia/Seoul',
  start: '2026-12-11',
  end: '2026-12-24',
  uncertainRecords: 0,
  hold: null,
  totals: {
    total: 20,
    passed: 12,
    failed: 8,
    pending: 0,
    routed: 20,
    yieldRate: 0.6,
    reviewRate: 1,
  },
} as unknown as OperationTrends;

const card = (more: Partial<OperationTrends>) =>
  renderToStaticMarkup(
    <ApiProvider api={{ trends: () => undefined } as unknown as Api}>
      <MemoryRouter>
        <TrendsSummary
          project={{ id: 'p' } as Project}
          query={
            { data: { ...data, ...more } } as unknown as Parameters<
              typeof TrendsSummary
            >[0]['query']
          }
        />
      </MemoryRouter>
    </ApiProvider>,
  );

it('운영 현황의 운영 추이 칸은 삭제한 검사의 사진이 수에 들어 있으면 장수를 말한다', () => {
  expect(card({ deletedPhotos: 6 })).toContain('· 삭제한 검사 6장 포함');
  expect(card({ deletedPhotos: 0 })).not.toContain('삭제한 검사');
  expect(card({})).not.toContain('삭제한 검사');
});

it('이전 운영 모델이 놓쳤을 불량은 지금 모델의 기록이 없어도 보인다', () => {
  const hold = {
    held: 0,
    confirmedPass: 0,
    confirmedFail: 0,
    open: 0,
    basisUnknown: 0,
    earlier: { models: 1, held: 5, confirmedFail: 1 },
  } as unknown as OperationTrends['hold'];
  expect(card({ hold })).toContain('사진 5장 중 1장을 사람이 불합격으로 확정했습니다.');
});

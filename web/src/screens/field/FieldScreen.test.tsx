import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { Api } from '../../api';
import { ApiProvider } from '../../api/context';
import type { FieldHoldout, FieldSummary } from '../../api/generated';
import { FieldScreen } from './FieldScreen';

/** 조회가 끝난 화면을 그린다. 요청은 보내지 않는다. */
function shown(holdout: Partial<FieldHoldout>) {
  const summary: FieldSummary = {
    activeModelId: null,
    since: null,
    byDecision: {},
    byAgreement: {},
    byDecisionAgreement: {},
    confirmed: 0,
    suggestRetraining: false,
    reasons: [],
    holdout: { count: 3, frozenAt: 1, trial: 0, unverified: 0, byDecision: {}, ...holdout },
  };
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(['field', 'sample'], summary);
  return renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <ApiProvider api={{ field: {} } as unknown as Api}>
        <MemoryRouter>
          <FieldScreen id="sample" />
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
}

it('고정한 뒤 불합격으로 바뀐 사진이 있을 때만 그 수와 비교 방법을 알립니다', () => {
  const changed = shown({ byDecision: { OK: 1, NG: 2 }, changedSinceFreeze: 2 });
  expect(changed).toContain('고정한 뒤 불합격으로 바뀐 사진 2장은 불합격으로 비교합니다.');
  for (const none of [{ changedSinceFreeze: 0 }, {}])
    expect(shown({ byDecision: { OK: 3 }, ...none })).not.toContain('고정한 뒤 불합격으로 바뀐');
});

it('결정을 기다리는 평가 사진의 수와 이유, 확정하는 곳을 알립니다', () => {
  const run = 'a'.repeat(32);
  const waiting = [
    {
      decisionId: `${run}-7`,
      name: 'part.png',
      run,
      photoId: '7',
      inspection: '폴더 검사',
      reason: 'conflicting_decisions',
      message: '사람의 판정이 서로 다릅니다.',
      openable: true,
    },
    {
      decisionId: 'line-1',
      name: 'line.png',
      run: null,
      photoId: null,
      inspection: null,
      reason: 'waits',
      message: '현재 판정이 재검입니다.',
      openable: true,
    },
    {
      decisionId: `${run}-8`,
      name: 'gone.png',
      run,
      photoId: '8',
      inspection: null,
      reason: 'inspection_deleted',
      message: '원래 검사를 삭제했습니다.',
      openable: false,
    },
  ];
  const html = shown({ unverified: 3, waiting });
  expect(html).toContain('재검이거나 확인을 기다리는 평가 사진 3장');
  expect(html).toContain(`href="/p/sample/operate/inspect/${run}"`);
  expect(html).toContain('href="/p/sample/operate/inspect/line/line-1"');
  expect(html).toContain('part.png 확인');
  expect(html).not.toContain('gone.png 확인');
  for (const photo of waiting) expect(html).toContain(photo.message);
  const unknown = '출처나 종류를 확인할 수 없는 사진';
  expect(html).not.toContain(unknown);
  expect(shown({ unverified: 4, waiting })).toContain(unknown);
  expect(shown({ unverified: 1 })).toContain(unknown);
  expect(shown({ byDecision: { OK: 3 } })).not.toContain('확인을 기다리는 평가 사진');
});

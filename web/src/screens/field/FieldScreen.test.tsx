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

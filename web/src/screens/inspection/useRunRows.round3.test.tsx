import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ApiProvider, keys, type Api, type InspectionRun } from '../../api';
import { useRunRows } from './useRunRows';

function list(machine: boolean) {
  const client = new QueryClient();
  const run = { id: 'r', mode: 'inspection', processed: 2, reviewCount: 1 } as InspectionRun;
  const pending = { id: 2, verdict: 'REVIEW', decision: null };
  const closed = { ...pending, id: 1, handled: { note: '별도 보관' } };
  // 처리 완료는 원래 재검과 전체에 남지만 현재 재검 대기에는 포함되지 않는다.
  for (const current of [false, true]) {
    for (const verdict of ['REVIEW', 'OK', 'NG', 'all']) {
      const rows = current && verdict === 'REVIEW' ? [pending] : [closed, pending];
      const items = verdict === 'REVIEW' || verdict === 'all' ? rows : [];
      client.setQueryData([...keys.inspectionRows('p', 'r', verdict), 'id', current], {
        pages: [{ items, nextCursor: null, total: items.length }],
        pageParams: [0],
      });
    }
  }
  function Rows() {
    const { rows } = useRunRows('p', run, 'all', undefined, 'id', machine);
    return (
      <b>
        {rows
          .map((row) => row.id)
          .sort()
          .join(',')}
      </b>
    );
  }
  return renderToStaticMarkup(
    <ApiProvider api={{} as Api}>
      <QueryClientProvider client={client}>
        <Rows />
      </QueryClientProvider>
    </ApiProvider>,
  );
}

it('처음 판정 전체에서 두 기록을 모두 읽고 현재 목록에 대기 기록이 남는다', () => {
  expect(list(true)).toBe('<b>1,2</b>');
  expect(list(false)).toContain('2');
});

it('D21 전체를 다시 열어도 사진이 없어 처리 완료한 기록을 표시한다', () => {
  expect(list(false)).toBe('<b>1,2</b>');
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ApiProvider, keys, type Api, type InspectionRun } from '../../api';
import type { RowFilter } from '../../domain/inspection';
import { useRunRows } from './useRunRows';

const pending = { id: 2, verdict: 'REVIEW', decision: null };
const closed = { ...pending, id: 1, handled: { note: '별도 보관' } };

/** 서버의 현재 목록 그대로: 닫은 기록은 재검 목록에 없고 처리 완료(HANDLED) 목록에만 있다. */
function list(filter: RowFilter, handledCount: number) {
  const client = new QueryClient();
  const run = {
    id: 'r',
    mode: 'inspection',
    processed: 2,
    reviewCount: 1,
    handledCount,
  } as InspectionRun;
  const lists = { REVIEW: [pending], OK: [], NG: [], HANDLED: [closed] };
  for (const [verdict, items] of Object.entries(lists))
    client.setQueryData([...keys.inspectionRows('p', 'r', verdict), 'id', true], {
      pages: [{ items, nextCursor: null, total: items.length }],
      pageParams: [0],
    });
  function Rows() {
    const { rows, total } = useRunRows('p', run, filter);
    return <b>{`${rows.map((row) => row.id).sort()} / ${total}`}</b>;
  }
  return renderToStaticMarkup(
    <ApiProvider api={{} as Api}>
      <QueryClientProvider client={client}>
        <Rows />
      </QueryClientProvider>
    </ApiProvider>,
  );
}

it('처리 완료로 닫은 기록은 전체에 남고 장수에 들어간다', () => {
  expect(list('all', 1)).toBe('<b>1,2 / 2</b>');
});

it('닫은 기록이 없다고 알면 목록을 더 읽지 않는다', () => {
  expect(list('all', 0)).toBe('<b>2 / 1</b>');
});

it('재검 목록에는 닫은 기록이 나타나지 않는다', () => {
  expect(list('REVIEW', 1)).toBe('<b>2 / 1</b>');
});

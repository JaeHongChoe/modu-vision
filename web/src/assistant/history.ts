import type { AssistantApi, RunSummary } from './types';

const pageSize = 8;
const headerOnly = 2 ** 31 - 1;

export interface HistoryPage {
  rows: RunSummary[];
  more: boolean;
  offset: number;
}

/** 한 쪽과 그 다음 요청 한 건만 읽는다. 권한이 바뀌면 일부 행을 이전 자료로 채우지 않는다. */
export async function readHistory(
  api: Pick<AssistantApi, 'listRuns' | 'events'>,
  project: string | undefined,
  page: number,
): Promise<HistoryPage> {
  const offset = page * pageSize;
  const list = await api.listRuns(project, { offset, limit: pageSize + 1 });
  if (
    !Array.isArray(list) ||
    list.length > pageSize + 1 ||
    new Set(list.map((row) => row.id)).size !== list.length
  )
    throw new Error('history_page');
  const rows = await Promise.all(
    list.slice(0, pageSize).map(async (row) => {
      if (!row.id || (project && row.project !== project)) throw new Error('history_scope');
      if (row.preview !== undefined) return row;
      // 요청 내용 요약이 없는 이전 서버만 사건 없이 머리글을 조회한다.
      const head = await api.events(row.id, headerOnly);
      if (head.project !== row.project) throw new Error('history_scope');
      return { ...row, state: head.state, preview: head.message };
    }),
  );
  return { rows, more: list.length > pageSize, offset };
}

export function clipRequest(text: string | null | undefined) {
  if (typeof text !== 'string') return '';
  const trimmed = text.trim();
  const points = [...trimmed];
  return points.length > 48 ? points.slice(0, 48).join('') + '…' : trimmed;
}

/** 승인 뒤 같은 자리에 올라온 펼침 단추와 지난 요청은 누르지 않는다. */
export function guardHistoryClick(
  event: Pick<Event, 'preventDefault' | 'stopPropagation'>,
  takes: (act: string) => boolean,
) {
  if (takes('assistant-history')) return;
  event.preventDefault();
  event.stopPropagation();
}

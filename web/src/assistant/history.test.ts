import { describe, expect, it, vi } from 'vitest';
import { LastAct } from '../screens/inspection/confirmGate';
import { readHistory, clipRequest, guardHistoryClick } from './history';
import type { RunSummary, AssistantApi } from './types';

function makeRows(n: number): RunSummary[] {
  return Array.from({ length: n }, (_, i) => ({
    id: 'r' + i,
    state: 'done',
    project: 'first',
    preview: '요청 ' + i,
    startedAt: 1 + i,
  }));
}

describe('지난 요청의 범위', () => {
  it('다음 쪽이 있는지 한 건 더 조회하고 기록 103 건을 중복 없이 읽는다', async () => {
    const rows = makeRows(103);
    const events = vi.fn<AssistantApi['events']>();
    const listRuns = vi.fn<AssistantApi['listRuns']>(async (project, page) => {
      expect(project).toBe('first');
      expect(page?.limit).toBe(9);
      return rows.slice(page!.offset, page!.offset + page!.limit);
    });
    const read: RunSummary[] = [];
    for (let page = 0; page < 13; page++) {
      const result = await readHistory({ listRuns, events }, 'first', page);
      expect(result.offset).toBe(page * 8);
      expect(result.more).toBe(page < 12);
      read.push(...result.rows);
    }
    expect(events).not.toHaveBeenCalled();
    expect(read).toEqual(rows);
  });

  it('예전 서버의 머리글을 읽지 못하면 불투명한 식별자로 대체하지 않는다', async () => {
    const row = { id: 'old', project: null, state: 'files' } as const;
    const listRuns = async () => [row];
    const events = vi
      .fn<AssistantApi['events']>()
      .mockRejectedValueOnce(new Error('interrupted'))
      .mockResolvedValueOnce({
        message: '자료를 첨부하십시오.',
        project: null,
        state: 'files',
        cursor: 0,
        events: [],
        labelChoices: {},
      });
    await expect(readHistory({ listRuns, events }, undefined, 0)).rejects.toThrow('interrupted');
    const next = await readHistory({ listRuns, events }, undefined, 0);
    expect(next.rows).toEqual([{ ...row, preview: '자료를 첨부하십시오.' }]);
    expect(events).toHaveBeenLastCalledWith('old', 2 ** 31 - 1);
  });

  it('범위가 바뀌거나 서버가 잘못된 묶음을 돌려주면 전체로 간주하지 않는다', async () => {
    const events = vi.fn<AssistantApi['events']>();
    const row = makeRows(1)[0]!;
    for (const rows of [[row, row], makeRows(10), [{ ...row, project: 'second' }]]) {
      await expect(
        readHistory({ listRuns: async () => rows, events }, 'first', 0),
      ).rejects.toThrow();
    }
    expect(events).not.toHaveBeenCalled();
  });

  it('48번째 글자가 보조 평면 문자여도 잘리지 않는다', () => {
    const text = '가'.repeat(47) + '🔎';
    expect(clipRequest(text)).toBe(text);
    expect(clipRequest(text + ' 확인')).toBe(text + '…');
    expect(clipRequest(null)).toBe('');
  });
});

it('승인 자리의 지난 요청은 마우스를 옮긴 뒤에만 열고 키는 바로 받는다', () => {
  const last = new LastAct();
  const event = { preventDefault: vi.fn(), stopPropagation: vi.fn() };
  const press = () => guardHistoryClick(event, (act) => last.refuses(act) === null);
  last.down('mouse', 100, 200);
  last.acted('approval');
  last.down('mouse', 100, 200);
  press();
  last.key();
  press();
  last.down('mouse', 100, 200);
  press();
  last.move('mouse', 160, 200);
  last.down('mouse', 100, 200);
  press();
  expect(event.preventDefault).toHaveBeenCalledTimes(2);
  expect(event.stopPropagation).toHaveBeenCalledTimes(2);
});

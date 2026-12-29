import { describe, expect, it } from 'vitest';
import { ledgerFileName } from './ledgerFile';
import { operationBound } from './operationTime';

const zone = 'Asia/Seoul';
const at = new Date('2026-12-24T07:01:00+09:00');
const chosen = (from?: string, to?: string) => ({
  timeZone: zone,
  ...(from ? { start: operationBound(from, false, zone) } : {}),
  ...(to ? { end: operationBound(to, true, zone) } : {}),
});

describe('결정 기록 파일의 이름', () => {
  it.each([
    ['2026-12-01', '2026-12-05', '2026-12-01~2026-12-05'],
    ['2026-12-01', '2026-12-01', '2026-12-01'],
    ['2026-12-01', undefined, '2026-12-01부터'],
    [undefined, '2026-12-05', '2026-12-05까지'],
    [undefined, undefined, '전체 기간'],
  ])('화면에서 고른 %s ~ %s를 적는다', (from, to, span) => {
    expect(ledgerFileName('나사 검사', chosen(from, to), 'csv', at)).toBe(
      `나사 검사_결정 기록 ${span}_2026-12-24_0701.csv`,
    );
  });

  it('검색 결과를 기간 전체의 기록으로 적지 않는다', () => {
    const query = { ...chosen('2026-12-01', '2026-12-05'), search: { q: 'cam1' } };
    expect(ledgerFileName('나사', query, 'jsonl', at)).toBe(
      '나사_결정 기록 검색 2026-12-01~2026-12-05_2026-12-24_0701.jsonl',
    );
  });
});

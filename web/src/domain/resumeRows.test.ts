import { describe, expect, it } from 'vitest';
import { matchingProjects, operatingFirst, resumeRows, shownAbove } from './resumeRows';

const projects = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `p${i + 1}` }));
const ids = (rows: readonly { id: string }[]) => rows.map((r) => r.id);

describe('operatingFirst', () => {
  it('운영 중인 프로젝트를 먼저, 그다음은 최근에 검사한 순서로 두고 검사가 없으면 받은 순서를 지킨다', () => {
    const rows = [
      { id: 'empty' },
      { id: 'stopped', activeModelId: 'm', modelFilesChangedAt: '2026-01-01' },
      { id: 'tried', activeModelId: null },
      { id: 'older', activeModelId: 'm' },
      { id: 'newer', activeModelId: 'm' },
      { id: 'empty2' },
    ];
    const at: Record<string, string> = {
      tried: '2026-01-04T00:00:00Z',
      older: '2026-01-02T00:00:00Z',
      newer: '2026-01-03T00:00:00Z',
    };
    expect(ids(operatingFirst(rows, (row) => at[row.id]))).toEqual([
      'newer',
      'older',
      'tried',
      'empty',
      'stopped',
      'empty2',
    ]);
  });
});

describe('resumeRows', () => {
  it('보기 전용 계정에는 확인 목록이 없으므로 재검이 남은 운영 프로젝트도 먼저 보인다', () => {
    const all = projects(8);
    const waiting = [{ project: { id: 'p1' } }, { project: { id: 'p2' } }];
    const first = (above: ReadonlySet<string>) => ids(resumeRows(all, above, false, 5))[0];
    expect(first(shownAbove(true, [], waiting))).toBe('p1');
    // 목록에 이름이 나온 사람에게는 되풀이하지 않는다
    expect(first(shownAbove(true, waiting, waiting))).toBe('p3');
    expect(first(shownAbove(false, [], waiting))).toBe('p3');
  });

  it('프로젝트가 한도 이하이면 위 목록에 나온 프로젝트도 접지 않는다', () => {
    expect(ids(resumeRows(projects(5), new Set(['p1', 'p2']), false, 5))).toEqual([
      'p1',
      'p2',
      'p3',
      'p4',
      'p5',
    ]);
    expect(ids(resumeRows(projects(1), new Set(['p1']), false, 5))).toEqual(['p1']);
  });

  it('한도를 넘으면 위 목록에 없는 프로젝트부터 한도만큼만 보인다', () => {
    expect(ids(resumeRows(projects(8), new Set(['p1', 'p3']), false, 5))).toEqual([
      'p2',
      'p4',
      'p5',
      'p6',
      'p7',
    ]);
  });

  it('모두 보기를 누르면 전부 보인다', () => {
    expect(resumeRows(projects(8), new Set(['p1']), true, 5)).toHaveLength(8);
  });
  it('이름 검색은 위 확인 목록과 펼치기 안의 모든 프로젝트에서 찾는다', () => {
    const all = projects(9).map((p, i) => ({ ...p, name: i % 4 === 0 ? '가공 Line A' : '연마' }));
    const listed = new Set(['p1', 'p9']);
    expect(ids(resumeRows(all, listed, false, 5))).toEqual(['p2', 'p3', 'p4', 'p5', 'p6']);
    expect(ids(matchingProjects(all, '  가공 line '.normalize('NFD')))).toEqual(['p1', 'p5', 'p9']);
    expect(ids(matchingProjects(all, '연마'))).toEqual(['p2', 'p3', 'p4', 'p6', 'p7', 'p8']);
    expect(matchingProjects(all, 'line b')).toEqual([]);
  });
});

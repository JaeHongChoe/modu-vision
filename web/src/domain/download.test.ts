import { describe, expect, it } from 'vitest';
import { exportFileName, reportNumber } from './download';

describe('exportFileName', () => {
  it('같은 분에 발급해도 서버 문서 번호로 구별하고 긴 프로젝트 이름 뒤에 번호와 형식을 유지한다', () => {
    const at = new Date('2026-12-12T01:48:00+09:00');
    const kind = '비운영 검사 보고서 · 현장 판정 아님';
    const ids = ['0a1b2c3d4e', '0a1b2c3d4f'].map((id) => reportNumber(id.padEnd(32, '0')));
    expect(ids).toEqual(['RPT-0A1B2C3D4E', 'RPT-0A1B2C3D4F']);
    const files = ids.map((number) =>
      exportFileName('고온 외관 검사 '.repeat(9), `${number}_${kind}`, 'xlsx', at),
    );
    expect(files[0]).not.toEqual(files[1]);
    for (const [i, file] of files.entries()) {
      expect(file).toContain(`_${ids[i]}_${kind}_2026-12-12_0148.xlsx`);
      expect(new TextEncoder().encode(file).length).toBeLessThanOrEqual(255);
    }
    expect(reportNumber('알 수 없는 작업')).toBeNull();
  });
  it('프로젝트 이름, 종류, 시각으로 이름을 만든다', () => {
    const at = new Date('2026-12-12T01:48:00+09:00');
    expect(exportFileName('캔들 외관 검사', '검사 결과', 'csv', at)).toBe(
      '캔들 외관 검사_검사 결과_2026-12-12_0148.csv',
    );
  });
  it('운영체제가 막는 글자를 밑줄로 바꾸고 점으로 시작하는 확장자를 받는다', () => {
    const at = new Date('2026-01-02T03:04:00+09:00');
    expect(exportFileName('A/B:C*?', '보고서', '.html', at)).toBe(
      'A_B_C___보고서_2026-01-02_0304.html',
    );
  });
  it('시각이 없거나 읽을 수 없으면 시각을 빼고, 빈 이름은 project로 둔다', () => {
    expect(exportFileName('  ', '검사 결과', 'csv', null)).toBe('project_검사 결과.csv');
    expect(exportFileName('라인', '검사 결과', 'csv', 'not-a-date')).toBe('라인_검사 결과.csv');
  });
});

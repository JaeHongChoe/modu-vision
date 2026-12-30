import { describe, expect, it } from 'vitest';
import {
  changedFilesBesideWarning,
  designationRows,
  designationWarning,
  differentNormalRole,
} from './designation';
import { operation as M } from '../messages.operation';

describe('운영 모델 지정 경고 (서버와 같은 규칙)', () => {
  const facts = (defects: number, missed: number, overcalls: number | null = 0) => ({
    split: 'val',
    total: 10,
    defects,
    missed,
    overcalls,
  });

  it('기록이 없거나 양품 이름표의 순서만 바뀌었다면 기준 변경으로 추측하지 않는다', () => {
    expect(differentNormalRole()).toBe(false);
    expect(differentNormalRole({ normal: ['가'] })).toBe(false);
    expect(differentNormalRole({ normal: ['나', '가'], designationNormal: ['가', '나'] })).toBe(
      false,
    );
    expect(differentNormalRole({ normal: ['가'], designationNormal: ['나'] })).toBe(true);
    expect(differentNormalRole({ normal: [], designationNormal: ['나'] })).toBe(true);
    expect(differentNormalRole({ normal: ['가'], designationNormal: [] })).toBe(true);
  });

  it('양품만 있으면 과검출을 표시하되 위치를 놓친 수를 0장으로 채우지 않는다', () => {
    const photos = [{ split: 'val' as const, total: 3, defects: 0, overcalls: 3 }];
    expect(designationRows('overcalls', null, null, photos)).toEqual([{ split: 'val', value: 3 }]);
    expect(designationRows('defects', null, null, photos)).toEqual([{ split: 'val', value: 0 }]);
    expect(designationRows('missedLocations', null, null, photos)).toEqual([]);
  });

  it('같은 시험은 한 번만 표시하고 검증·시험을 더하거나 서로 다른 분모를 섞지 않는다', () => {
    const val = facts(2, 1, null);
    const test = { ...facts(3, 0, 2), split: 'test' };
    const counts = [{ split: 'val' as const, total: 10, defects: 2, overcalls: 0 }];
    expect(designationRows('overcalls', val, test, counts)).toEqual([
      { split: 'test', value: 2 },
      { split: 'val', value: 0 },
    ]);
    expect(designationRows('overcalls', test, test)).toEqual([{ split: 'test', value: 2 }]);
    expect(designationRows('overcalls', { ...val, total: 11 }, null, counts)).toEqual([
      { split: 'val', value: null },
    ]);
    expect(designationRows('overcalls', { ...val, defects: 1 }, null, counts)).toEqual([
      { split: 'val', value: null },
    ]);
  });

  it('놓친 불량을 먼저 경고해도 운영 모델의 파일이 바뀐 사실을 함께 알린다', () => {
    const preview = {
      modelId: 'a',
      currentModelId: 'a',
      alreadyDesignated: false,
      warning: 'missed_defects' as const,
    };
    expect(changedFilesBesideWarning(preview)).toBe(true);
    expect(changedFilesBesideWarning({ ...preview, warning: 'model_files_changed' })).toBe(false);
    expect(changedFilesBesideWarning({ ...preview, alreadyDesignated: true })).toBe(false);
    expect(changedFilesBesideWarning({ ...preview, currentModelId: 'b' })).toBe(false);
  });

  it('검증 불량을 하나라도 놓치면 경고하고 사유를 받는다', () => {
    expect(designationWarning(facts(4, 1))).toBe('missed_defects');
  });

  it('비교할 검증 불량이 없거나 기록을 모르면 경고한다', () => {
    expect(designationWarning(facts(0, 0))).toBe('no_defect_comparison');
    expect(designationWarning(null)).toBe('no_defect_comparison');
  });

  it('불량을 놓치지 않았으면 과검출이 있어도 경고하지 않는다', () => {
    expect(designationWarning(facts(4, 0, 3))).toBeNull();
    expect(designationWarning(facts(4, 0, null))).toBeNull();
  });
});

it('바뀌기 전 파일의 평가라는 말은 서버가 그렇다고 한 때만 한다', () => {
  const earlier = '표시한 평가는 바뀌기 전 파일의 결과입니다.';
  expect(M.dialog.filesChanged(true)).toContain(earlier);
  expect(M.dialog.filesChanged(false)).not.toContain('바뀌기 전');
});

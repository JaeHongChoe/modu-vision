import { describe, expect, it } from 'vitest';
import { outputFolderLabel } from './folderNames';

describe('판정별 복사 폴더의 화면 이름', () => {
  it('관리자가 정한 표시 이름을 쓴다', () => {
    const folders = { input: [], output: ['out'], outputNames: { out: '출하 분류' } };
    expect(outputFolderLabel(folders, 'out')).toBe('출하 분류');
  });

  it('표시 이름이 없으면 등록 이름 뒤에 판정별 복사 폴더를 붙인다', () => {
    expect(outputFolderLabel({ input: [], output: ['out'] }, 'out')).toBe('out · 판정별 복사 폴더');
    expect(outputFolderLabel(undefined, 'out')).toBe('out · 판정별 복사 폴더');
  });
});

import { describe, expect, it } from 'vitest';
import { watchSettings } from './watchSettings';

const line = (change: Partial<Parameters<typeof watchSettings>[0]> = {}) =>
  watchSettings({ mode: 'settled', seconds: 5, pattern: '*.tmp*', copyTo: '', ...change });

describe('실시간 검사의 시작 막대에 쓰는 설정', () => {
  it('들어오는 방식마다 서버가 판정하는 조건을 지금 값으로 말한다', () => {
    expect(line()).toBe(
      '사진이 들어오는 방식: 기본, 5초 동안 바뀌지 않으면 판정 · 판정한 사진을 복사할 폴더: 복사하지 않음',
    );
    expect(line({ mode: 'rename', seconds: 0.5, pattern: '~*' })).toBe(
      '사진이 들어오는 방식: 이름 바꾸기, 임시 이름 패턴(~*)과 맞지 않는 파일이 0.5초 동안 바뀌지 않으면 판정 · 판정한 사진을 복사할 폴더: 복사하지 않음',
    );
    // 서버는 완료 표시를 찾은 뒤에 대기 시간을 재기 시작한다
    expect(line({ mode: 'marker', seconds: 3600 })).toBe(
      '사진이 들어오는 방식: 완료 표시, 완료 표시 파일을 확인한 뒤 3600초 동안 바뀌지 않으면 판정 · 판정한 사진을 복사할 폴더: 복사하지 않음',
    );
  });

  it('이름 패턴은 이름 바꾸기에서만 말하고, 복사할 폴더는 화면 이름으로 말한다', () => {
    for (const mode of ['settled', 'marker'] as const)
      expect(line({ mode, pattern: '~*' })).not.toContain('패턴');
    expect(line({ copyTo: '출하 분류' })).toMatch(/ · 판정한 사진을 복사할 폴더: 출하 분류$/);
  });
});

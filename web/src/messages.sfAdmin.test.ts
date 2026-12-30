import { describe, expect, it } from 'vitest';
import { records } from './messages.sfAdmin';

describe('결정 기록 내려받기', () => {
  it('브라우저가 받기를 마쳤다고 하지 않고, 시작한 파일의 이름과 건수를 말합니다', () => {
    expect(records.exportToast('decisions.csv', 1234)).toBe(
      '내려받기를 시작했습니다. decisions.csv (1,234건)',
    );
    // 서버가 건수를 알리지 않으면 세지 않은 수를 적지 않는다.
    expect(records.exportToast('decisions.jsonl', null)).toBe(
      '내려받기를 시작했습니다. decisions.jsonl',
    );
    expect(records.exportStarted).toBe('내려받기를 시작했습니다.');
  });
});

import { describe, expect, it } from 'vitest';
import { certificate as M } from './messages.certificate';

describe('서버 인증서 안내', () => {
  it.each([
    [{ state: 'none' }, null],
    [{ state: 'valid', daysLeft: 31, endsOn: '2027-01-31' }, null],
    [
      { state: 'ending', daysLeft: 30, endsOn: '2027-01-30' },
      '서버 인증서가 30일 뒤 만료됩니다(2027-01-30).',
    ],
    [
      { state: 'ending', daysLeft: 1, endsOn: '2027-01-01' },
      '서버 인증서가 1일 뒤 만료됩니다(2027-01-01).',
    ],
    [
      { state: 'ending', daysLeft: 0, endsOn: '2026-12-31' },
      '서버 인증서가 오늘 만료됩니다(2026-12-31).',
    ],
    [
      { state: 'ended', daysLeft: 0, endsOn: '2026-12-31' },
      '서버 인증서가 만료되었습니다(2026-12-31).',
    ],
    [{ state: 'unreadable' }, '서버 인증서의 만료일을 읽을 수 없습니다.'],
  ] as const)('%j', (found, title) => {
    expect(M.title(found)).toBe(title);
  });
});

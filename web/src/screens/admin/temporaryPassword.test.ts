import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { describe, expect, it, vi } from 'vitest';
import { temporaryPassword } from './temporaryPassword';

const python = process.env.MV_E2E_PYTHON || process.env.VISION_AI_PYTHON || 'python3';
const repository = fileURLToPath(new URL('../../../../', import.meta.url));

/** 서버가 비밀번호를 정할 때 부르는 규칙(backend/password_policy.problem)의 답. null이면 받는다. */
function serverAnswers(pairs: [string, string][]): (string | null)[] {
  const program =
    'import json, sys\n' +
    'from backend.password_policy import problem\n' +
    'print(json.dumps([problem(p, u) for p, u in json.load(sys.stdin)]))\n';
  return JSON.parse(
    execFileSync(python, ['-c', program], {
      cwd: repository,
      input: JSON.stringify(pairs),
      encoding: 'utf8',
    }),
  ) as (string | null)[];
}

describe('임시 비밀번호 만들기', () => {
  it('만든 비밀번호 1,000개를 서버의 비밀번호 규칙이 모두 받는다', () => {
    const names = ['inspector-kim', 'abc', 'k7m', '2-2', 'A.B', ''];
    const pairs = Array.from({ length: 1000 }, (_, i): [string, string] => {
      const name = names[i % names.length]!;
      return [temporaryPassword(name), name];
    });
    expect(serverAnswers(pairs).filter((answer) => answer !== null)).toEqual([]);
    expect(new Set(pairs.map(([value]) => value)).size).toBe(1000);
    for (const [value] of pairs)
      expect(value).toMatch(/^[a-hjkmnp-z2-9]{4}(-[a-hjkmnp-z2-9]{4}){3}$/);
  }, 60_000);

  it('이 시험이 부르는 서버 규칙은 받지 않을 비밀번호를 거절한다', () => {
    expect(
      serverAnswers([
        ['short', ''],
        ['aaaaaaaaaaaa', ''],
        ['abcdefghijkl', ''],
        ['k7mq-kim1-w9cd-t4vn', 'kim1'],
      ]),
    ).toEqual(['too_short', 'repeated', 'sequential', 'contains_username']);
  });

  it('로그인 아이디가 우연히 들어가거나 묶음이 되풀이되면 다시 만든다', () => {
    // 앞의 두 번은 버려야 할 값(같은 묶음, 아이디가 든 값)이 나오게 한다.
    const groups = [
      ...['aaaa', 'aaaa', 'aaaa', 'aaaa'],
      ...['kmnp', 'qrst', 'uvwx', 'yz23'],
      ...['4567', '89ab', 'cdef', 'ghjk'],
    ].join('');
    const letters = 'abcdefghjkmnpqrstuvwxyz23456789';
    let at = 0;
    // 255는 고르게 나눌 수 없는 범위이므로 버리고 다시 뽑는다.
    const bytes = [255, ...Array.from(groups, (c) => letters.indexOf(c))];
    const spy = vi.spyOn(crypto, 'getRandomValues').mockImplementation((array) => {
      (array as Uint8Array)[0] = bytes[at++]!;
      return array;
    });
    try {
      expect(temporaryPassword('KMNP')).toBe('4567-89ab-cdef-ghjk');
    } finally {
      spy.mockRestore();
    }
  });
});

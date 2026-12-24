import { afterEach, expect, it, vi } from 'vitest';
import { forgetOthers, readStored, waitingCards, writeStored } from './remembered';

function browser() {
  const kept: Record<string, string> = {};
  const storage = Object.create({
    getItem: (key: string) => (Object.hasOwn(kept, key) ? kept[key] : null),
    setItem(key: string, value: string) {
      kept[key] = value;
      storage[key] = value;
    },
    removeItem(key: string) {
      delete kept[key];
      delete storage[key];
    },
  }) as Storage;
  vi.stubGlobal('localStorage', storage);
}
afterEach(() => vi.unstubAllGlobals());

it('다른 사람이 로그인하면 앞사람의 요청을 잊고, 같은 사람이면 그대로 기억한다', () => {
  browser();
  expect(forgetOthers('first')).toBe(true);
  writeStored('p1', 'run-1');
  writeStored('start', 'run-2');
  localStorage.setItem('mv-theme', 'dark');
  expect(forgetOthers('first')).toBe(false);
  expect(readStored('p1')).toBe('run-1');
  expect(forgetOthers('second')).toBe(true);
  expect([readStored('p1'), readStored('start')]).toEqual([null, null]);
  expect(localStorage.getItem('mv-theme')).toBe('dark');
});

it('사람을 기록하기 전의 기억은 누구의 것인지 알 수 없으므로 잊는다', () => {
  browser();
  writeStored('p1', 'run-1');
  expect(forgetOthers('')).toBe(true);
  expect(readStored('p1')).toBeNull();
});

it('기다리는 승인을 화면마다 최근 것 하나씩 고른다', () => {
  expect([
    ...waitingCards([
      { id: 'c', project: 'p1', state: 'approval' },
      { id: 'b', project: 'p1', state: 'approval' },
      { id: 'a', project: 'p2', state: 'done' },
      { id: '9', project: null, state: 'approval' },
    ]),
  ]).toEqual([
    ['p1', 'c'],
    ['start', '9'],
  ]);
});

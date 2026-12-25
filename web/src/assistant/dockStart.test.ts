import { afterEach, describe, expect, it, vi } from 'vitest';
import { DOCK_KEY, dockStartsOpen } from './dockStart';

function browser(innerWidth: number, saved: string | null) {
  vi.stubGlobal('window', { innerWidth });
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => (key === DOCK_KEY ? saved : null),
  });
}

describe('도우미 패널의 처음 상태', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('정한 적이 없는 사람에게는 어느 너비에서도 닫힌 채 시작한다', () => {
    for (const width of [820, 1280, 1366, 1600, 1920, 2560]) {
      browser(width, null);
      expect(dockStartsOpen(), String(width)).toBe(false);
    }
  });

  it('사람이 정한 열림과 닫힘을 따른다', () => {
    for (const width of [1180, 1366, 1920]) {
      browser(width, '1');
      expect(dockStartsOpen(), String(width)).toBe(true);
      browser(width, '0');
      expect(dockStartsOpen(), String(width)).toBe(false);
    }
  });

  it('패널이 본문 위에 겹치는 좁은 창에서는 연 채로 두었어도 닫힌 채 시작한다', () => {
    browser(1179, '1');
    expect(dockStartsOpen()).toBe(false);
  });

  it('저장소를 읽을 수 없으면 닫힌 채 시작한다', () => {
    vi.stubGlobal('window', { innerWidth: 1920 });
    vi.stubGlobal('localStorage', {
      getItem: () => {
        throw new Error('blocked');
      },
    });
    expect(dockStartsOpen()).toBe(false);
  });
});

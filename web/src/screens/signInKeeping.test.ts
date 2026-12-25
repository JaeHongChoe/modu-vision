import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

class Store {
  [key: string]: unknown;
  getItem(key: string) {
    return Object.hasOwn(this, key) ? String(this[key]) : null;
  }
  setItem(key: string, value: string) {
    this[key] = value;
  }
  removeItem(key: string) {
    delete this[key];
  }
}

const entry = { state: null as Record<string, unknown> | null };
/** 새 문서: 모듈의 메모리는 비고 저장소와 방문 기록만 남는다 */
const load = async () => {
  vi.resetModules();
  return import('./signInKeeping');
};

beforeEach(() => {
  entry.state = null;
  vi.stubGlobal('sessionStorage', new Store());
  vi.stubGlobal('localStorage', new Store());
  vi.stubGlobal('window', {
    history: {
      get state() {
        return entry.state;
      },
      replaceState: (state: Record<string, unknown>) => {
        entry.state = state;
      },
    },
  });
});
afterEach(() => vi.unstubAllGlobals());

describe('같은 PC의 다음 로그인', () => {
  it('처음 로그인한 탭에서는 직접 연 주소를 그대로 두고, 다른 사람이면 오늘을 연다', async () => {
    expect((await load()).enter('one').home).toBe(false);
    expect((await load()).enter('one').home).toBe(false);
    const next = await load();
    expect(next.enter('two').home).toBe(true);
    expect(next.enter('two').home).toBe(true);
    next.arrived();
    expect(next.enter('two').home).toBe(false);
  });

  it('로그아웃한 뒤에는 같은 사람도 오늘에서 시작한다', async () => {
    const first = await load();
    const mark = first.enter('one').mark;
    first.leave();
    const again = (await load()).enter('one');
    expect(again.home).toBe(true);
    expect(again.mark).not.toBe(mark);
  });

  it('로그인이 만료된 뒤 같은 사람이면 열었던 기록을 그대로 쓰고, 다른 사람에게는 남의 기록이다', async () => {
    const first = await load();
    entry.state = { key: 'a', idx: 3, usr: null };
    first.markEntry('a', first.enter('one').mark);
    expect(entry.state).toMatchObject({ key: 'a', idx: 3, usr: null });
    const same = await load();
    expect(same.foreignEntry('a', same.enter('one').mark)).toBe(false);
    const other = await load();
    expect(other.foreignEntry('a', other.enter('two').mark)).toBe(true);
  });

  it('표시가 없는 기록과 화면에 보이지 않는 기록은 남의 것으로 보지 않는다', async () => {
    const keep = await load();
    const { mark } = keep.enter('one');
    expect(keep.foreignEntry('default', mark)).toBe(false);
    // 저장하지 않은 편집 때문에 뒤로 가기를 막는 동안: 주소창의 기록은 b이고 화면은 아직 a다
    entry.state = { key: 'b', signIn: 'other' };
    expect(keep.foreignEntry('a', mark)).toBe(false);
    keep.markEntry('a', mark);
    expect(entry.state.signIn).toBe('other');
    expect(keep.foreignEntry('b', mark)).toBe(true);
  });

  it('사람 구분 없이 남던 보기 기록만 지우고 화면 설정과 계정별 초안은 남긴다', async () => {
    (await load()).enter('one');
    const kept = [
      'mv-theme',
      'mv.thumbSize',
      'mv-editor-panels',
      'mv-first-guide:v1:one',
      'mv-reading-draft:team/one/p',
      'mv-reading-draft:p',
      'mv-enh-pairs-p',
    ];
    const dropped = ['mv-assistant-run:start', 'mv-assistant-run:p', 'mv-field-notice-dismissed'];
    for (const key of [...kept, ...dropped]) localStorage.setItem(key, '1');
    (await load()).enter('one');
    for (const key of dropped) expect(localStorage.getItem(key), key).toBe('1');
    (await load()).enter('two');
    for (const key of dropped) expect(localStorage.getItem(key), key).toBeNull();
    for (const key of kept) expect(localStorage.getItem(key), key).toBe('1');
  });

  it('이 브라우저에서 사람이 바뀐 것을 처음 안 화면이 다른 탭에 알린다', async () => {
    const told: unknown[] = [];
    vi.stubGlobal(
      'BroadcastChannel',
      class {
        postMessage(value: unknown) {
          told.push(value);
        }
      },
    );
    // 사내 계정으로 돌아온 화면은 문서가 새로 열리므로 로그인 양식을 거치지 않고 여기로 온다
    (await load()).enter('one');
    expect(told).toHaveLength(1);
    (await load()).enter('one');
    expect(told).toHaveLength(1);
    (await load()).enter('two');
    expect(told).toHaveLength(2);
  });

  it('저장소를 쓸 수 없어도 한 문서 안에서는 사람을 구분한다', async () => {
    vi.stubGlobal('sessionStorage', undefined);
    vi.stubGlobal('localStorage', undefined);
    const keep = await load();
    expect(keep.enter('one').home).toBe(false);
    expect(keep.enter('two').home).toBe(true);
  });
});

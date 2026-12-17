import { describe, expect, it, vi } from 'vitest';
import { forgetGuideSeen, guideRole, guideScreen, guideSeen, markGuideSeen } from './guideState';

const project = (role: 'manager' | 'team' | 'labeller' | 'inspector' | 'viewer' | 'admin') => ({
  access: { role, actions: [] },
});

describe('처음 사용자 안내의 역할', () => {
  it('관리자 계정은 관리자 안내를 본다', () => {
    expect(guideRole(true, [])).toBe('admin');
    expect(guideRole(false, [project('admin')])).toBe('admin');
  });

  it('여러 프로젝트의 역할 중 할 수 있는 일이 가장 넓은 것을 고른다', () => {
    expect(guideRole(false, [project('viewer'), project('inspector')])).toBe('inspector');
    expect(guideRole(false, [project('labeller'), project('team')])).toBe('team');
    expect(guideRole(false, [project('viewer'), project('manager')])).toBe('manager');
  });

  it('개인 샘플의 담당자 역할로 현장 역할을 덮어쓰지 않는다', () => {
    const sample = { ...project('manager'), sample: true };
    expect(guideRole(true, [sample])).toBe('admin');
    expect(guideRole(false, [sample])).toBe('sample');
    for (const role of ['viewer', 'inspector', 'labeller', 'team', 'manager'] as const) {
      expect(guideRole(false, [sample, project(role)])).toBe(role);
    }
  });

  it('열 수 있는 프로젝트가 없으면 요청 방법을 안내한다', () => {
    expect(guideRole(false, [])).toBe('none');
    expect(guideRole(false, undefined)).toBe('none');
  });
});

describe('처음 사용자 안내가 보이는 화면', () => {
  it('오늘 화면에만 보이고 다른 작업 화면 위에는 얹지 않는다', () => {
    expect(guideScreen('/')).toBe(true);
    for (const path of ['/p/x/data', '/p/x/operate', '/admin/users', '/help/quick-start'])
      expect(guideScreen(path)).toBe(false);
  });

  it('도움말의 다시 보기는 닫은 기록을 지운다', () => {
    const store = new Map<string, string>();
    vi.stubGlobal('window', {
      localStorage: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => void store.set(k, v),
        removeItem: (k: string) => void store.delete(k),
      },
    });
    markGuideSeen('u1');
    expect(guideSeen('u1')).toBe(true);
    forgetGuideSeen('u1');
    expect(guideSeen('u1')).toBe(false);
    vi.unstubAllGlobals();
  });
});

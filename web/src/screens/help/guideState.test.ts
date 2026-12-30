import { describe, expect, it, vi } from 'vitest';
import { queue } from '../../messages.access';
import { firstGuide } from '../../messages.help';
import { home } from '../../messages.home';
import {
  firstModelGuide,
  forgetGuideSeen,
  guideRole,
  guideScreen,
  guideSeen,
  markGuideSeen,
} from './guideState';

const project = (role: 'manager' | 'team' | 'labeller' | 'inspector' | 'viewer' | 'admin') => ({
  access: { role, actions: [] },
});

describe('처음 사용자 안내의 역할', () => {
  it('관리자 계정은 관리자 안내를 본다', () => {
    expect(guideRole(true, [project('admin')])).toBe('admin');
    expect(guideRole(false, [project('admin')])).toBe('admin');
  });

  it('업무용 프로젝트가 없는 관리자는 첫 모델부터 안내하고, 목록을 읽지 못했으면 단정하지 않는다', () => {
    const sample = { ...project('admin'), sample: true };
    expect(guideRole(true, [])).toBe('adminFirst');
    expect(guideRole(true, [sample])).toBe('adminFirst');
    expect(guideRole(true, [sample, project('admin')])).toBe('admin');
    expect(guideRole(true, undefined)).toBe('admin');
    const { lines } = firstGuide.roles.adminFirst;
    expect(lines[0]).toContain('첫 모델');
    expect(lines[0]).toContain('아래에서 검사 유형');
    for (const task of ['사용자 관리', '서버 폴더', '예약 백업']) expect(lines[2]).toContain(task);
    // 프로젝트가 생긴 뒤의 안내에서 백업을 빼지 않는다
    expect(firstGuide.roles.admin.lines.join(' ')).toContain('예약 백업');
  });

  it('여러 프로젝트의 역할 중 할 수 있는 일이 가장 넓은 것을 고른다', () => {
    expect(guideRole(false, [project('viewer'), project('inspector')])).toBe('inspector');
    expect(guideRole(false, [project('labeller'), project('team')])).toBe('team');
    expect(guideRole(false, [project('viewer'), project('manager')])).toBe('manager');
  });

  it('개인 샘플의 담당자 역할로 현장 역할을 덮어쓰지 않는다', () => {
    const sample = { ...project('manager'), sample: true };
    expect(guideRole(false, [sample])).toBe('sample');
    for (const role of ['viewer', 'inspector', 'labeller', 'team', 'manager'] as const) {
      expect(guideRole(false, [sample, project(role)])).toBe(role);
    }
  });

  it('열 수 있는 프로젝트가 없으면 요청 방법을 안내한다', () => {
    expect(guideRole(false, [])).toBe('none');
    expect(guideRole(false, undefined)).toBe('none');
  });

  it('확인할 일이 없어 목록이 숨겨져도 라벨러와 검사자에게 갈 곳을 안내한다', () => {
    const { labeller, inspector, viewer } = firstGuide.roles;
    expect(labeller.lines[0]).toContain(`‘${queue.titleLabels}’이 보이면`);
    expect(labeller.lines[0]).toContain(queue.claim);
    expect(labeller.lines[0]).toContain(home.resume.title);
    expect(inspector.lines[0]).toContain(`‘${queue.titleReview}’이 보이면`);
    expect(inspector.lines[0]).toContain(queue.claim);
    expect(inspector.lines[0]).toContain(queue.resume);
    expect(inspector.lines[0]).toContain('검사 기록이 생기면');
    expect(inspector.lines[0]).toContain('운영');
    expect(viewer.lines[0]).toContain(home.resume.title);
    expect(viewer.lines[0]).toContain('사진과 이름표');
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
    // 첫 모델 안내를 닫아도 프로젝트가 생긴 뒤의 관리자 안내는 한 번 보인다
    markGuideSeen(firstModelGuide('u1'));
    expect(guideSeen('u1')).toBe(false);
    markGuideSeen('u1');
    expect(guideSeen('u1')).toBe(true);
    forgetGuideSeen('u1');
    expect(guideSeen('u1')).toBe(false);
    expect(guideSeen(firstModelGuide('u1'))).toBe(false);
    vi.unstubAllGlobals();
  });
});

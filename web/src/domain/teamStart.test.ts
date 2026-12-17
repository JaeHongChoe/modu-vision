import { describe, expect, it } from 'vitest';
import { showsCreateBlock } from './teamStart';

const project = (actions: string[] | null, sample = false) => ({
  sample,
  access: actions
    ? ({ role: 'inspector', actions } as unknown as NonNullable<
        Parameters<typeof showsCreateBlock>[0][number]['access']
      >)
    : undefined,
});
const member = { administrator: 0 };

describe('오늘 화면의 새 검사', () => {
  it('검사자·라벨러·보기 전용 역할만 받은 팀원에게는 감춘다', () => {
    const inspector = project(['read', 'export', 'inspect', 'review']);
    const viewer = project(['read']);
    expect(showsCreateBlock([inspector, viewer], member, true)).toBe(false);
  });
  it('작업 권한이 있는 프로젝트가 하나라도 있으면 보인다', () => {
    const inspector = project(['read', 'inspect']);
    const team = project(['read', 'label', 'inspect', 'operate']);
    expect(showsCreateBlock([inspector, team], member, true)).toBe(true);
  });
  it('관리자, 로그인 없는 설치, 역할을 주지 않는 이전 서버에는 그대로 보인다', () => {
    const inspector = project(['read', 'inspect']);
    expect(showsCreateBlock([inspector], { administrator: 1 }, true)).toBe(true);
    expect(showsCreateBlock([inspector], null, true)).toBe(true);
    expect(showsCreateBlock([inspector], member, false)).toBe(true);
    expect(showsCreateBlock([project(null)], member, true)).toBe(true);
  });
  it('보이는 프로젝트가 없거나 연습용 샘플만 있으면 보인다 (샘플의 담당자 권한은 세지 않는다)', () => {
    expect(showsCreateBlock([], member, true)).toBe(true);
    const ownSample = project(['read', 'operate', 'manage'], true);
    expect(showsCreateBlock([ownSample], member, true)).toBe(true);
    expect(showsCreateBlock([ownSample, project(['read', 'inspect'])], member, true)).toBe(false);
  });
});

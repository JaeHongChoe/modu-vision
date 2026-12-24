import { describe, expect, it } from 'vitest';
import { seesNoProject } from './startJoin';

const member = { administrator: 0 };

describe('역할을 요청하는 길', () => {
  it('팀 서버에서 보이는 프로젝트가 없는 팀원에게만 알린다', () => {
    expect(seesNoProject([], member, true)).toBe(true);
    expect(seesNoProject([{ id: 'p' }], member, true)).toBe(false);
    expect(seesNoProject([], { administrator: 1 }, true)).toBe(false);
  });
  it('로그인 없는 설치와 목록을 아직 읽지 못한 때에는 알리지 않는다', () => {
    expect(seesNoProject([], null, true)).toBe(false);
    expect(seesNoProject([], member, false)).toBe(false);
    expect(seesNoProject(undefined, member, true)).toBe(false);
  });
});

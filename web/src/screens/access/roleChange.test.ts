import { describe, expect, it } from 'vitest';
import type { Snapshot } from '../../api/projectAccess';
import { canUndo, changeResult, type RoleChange } from './roleChange';

const user = { userId: 2, username: 'minsu', role: 'inspector', usesDefault: false };
const list = (over: object = {}) =>
  ({
    mode: 'team',
    defaultRole: 'viewer',
    owner: 'jiwoo',
    users: [],
    ...over,
  }) as unknown as Snapshot;
const change = (over: object) => ({ user, role: 'viewer', ...over }) as unknown as RoleChange;
const said = (v: RoleChange, s = list()) => changeResult(v, s, '민수', '09:10');

describe('역할을 바꾼 결과', () => {
  it('저장한 역할과 되돌린 역할을 구분해 말합니다', () => {
    expect(said(change({}))).toBe('민수의 역할을 보기 전용으로 바꿨습니다 · 09:10');
    expect(said(change({ role: 'inspector', undo: true }))).toBe(
      '민수의 역할을 검사자로 되돌렸습니다 · 09:10',
    );
  });

  it('개별 역할을 지우면 적용되는 기본 역할을, 지정한 사람만 여는 프로젝트에서는 역할 없음을 말합니다', () => {
    expect(said(change({ role: null }))).toContain('팀 전체 기본 역할(보기 전용)을 적용합니다');
    expect(said(change({ role: null, undo: true }))).toContain(
      '팀 전체 기본 역할(보기 전용)로 되돌렸습니다',
    );
    expect(said(change({ role: null }), list({ mode: 'assigned' }))).toContain('역할 없음');
  });

  it('앞의 역할을 아는 변경만 한 번 되돌립니다', () => {
    expect(canUndo(change({ before: 'inspector' }), list())).toBe(true);
    // 앞의 역할이 기본 역할이어도 되돌린다.
    expect(canUndo(change({ before: null }), list())).toBe(true);
    expect(canUndo(change({}), list())).toBe(false);
    expect(canUndo(change({ before: 'viewer', undo: true }), list())).toBe(false);
    expect(canUndo(change({ before: null }), list({ owner: 'minsu' }))).toBe(false);
    expect(canUndo(undefined, list())).toBe(false);
  });
});

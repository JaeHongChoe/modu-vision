import { describe, expect, it } from 'vitest';
import { SessionError } from '../../api/session';
import { addedUser, changeProblem, confirmedChange } from './accountUpdates';

const user = {
  id: 'a'.repeat(32),
  username: 'sample-' + 'a'.repeat(6),
  display_name: '신청 계정',
  administrator: 0,
  disabled: 0,
  password_change_required: true,
};

describe('계정 변경 응답 대조', () => {
  it('신청한 팀원과 표시 이름, 임시 상태를 모두 확인한다', () => {
    expect(addedUser(user, user.username, '  신청 계정  ')).toBe(true);
    expect(addedUser({ ...user, display_name: user.username }, user.username, '')).toBe(true);
    for (const bad of [
      null,
      undefined,
      {},
      [],
      { id: '' },
      { id: 'b'.repeat(31) },
      { username: 'other' },
      { display_name: '다른 이름' },
      { administrator: 1 },
      { disabled: 1 },
      { password_change_required: false },
      { password_change_required: undefined },
    ]) {
      const value = bad && Object.keys(bad).length ? { ...user, ...bad } : bad;
      expect(addedUser(value, user.username, user.display_name)).toBe(false);
    }
  });
  it('표시 이름과 사용 중지는 요청과 대조한다', () => {
    const rename = { kind: 'rename', display_name: ' 품질 담당자 ' } as const;
    const changed = { ...user, display_name: rename.display_name.trim() };
    expect(confirmedChange(changed, user, rename)).toBe(true);
    for (const bad of [
      null,
      undefined,
      {},
      user,
      { ...changed, id: 'b'.repeat(32) },
      { ...changed, username: 'wrong' },
      { ...changed, administrator: 1 },
    ]) {
      expect(confirmedChange(bad, user, rename)).toBe(false);
    }
    const stop = { kind: 'access', disabled: true } as const;
    expect(confirmedChange({ ...user, disabled: 1 }, user, stop)).toBe(true);
    for (const disabled of [0, true, '1', undefined])
      expect(confirmedChange({ ...user, disabled }, user, stop)).toBe(false);
  });
  it('사내 계정을 승인한 경우 사용 허용만으로는 완료가 아니다', () => {
    const request = { ...user, sso_pending: true, sso_linked: true, disabled: 1 };
    const change = { kind: 'access', disabled: false } as const;
    expect(confirmedChange({ ...request, disabled: 0, sso_pending: false }, request, change)).toBe(
      true,
    );
    for (const result of [
      request,
      user,
      { ...request, disabled: 0 },
      { ...user, sso_pending: false, sso_linked: false },
    ])
      expect(confirmedChange(result, request, change)).toBe(false);
  });
  it('비밀번호와 연결 해제는 해당 사용자의 변경 완료를 대조한다', () => {
    const id = user.id;
    const reset = { kind: 'reset', password: '' } as const;
    const unlink = { kind: 'unlink' } as const;
    expect(confirmedChange({ user_id: id, updated: true }, user, reset)).toBe(true);
    expect(confirmedChange({ user_id: id, unlinked: true }, user, unlink)).toBe(true);
    for (const bad of [
      null,
      {},
      { user_id: id, updated: false, unlinked: false },
      { user_id: 'b'.repeat(32), updated: true, unlinked: true },
      { updated: true, unlinked: true },
    ]) {
      expect(confirmedChange(bad, user, reset)).toBe(false);
      expect(confirmedChange(bad, user, unlink)).toBe(false);
    }
  });
  it('거절과 응답 미확인, 저장 공간 부족을 구분한다', () => {
    const problem = (error: unknown) => changeProblem('reset', user.username, error);
    expect(problem(new SessionError(403, '', 'forbidden')).review).toBeUndefined();
    expect(problem(new SessionError(422, '', 'weak_password')).review).toBeUndefined();
    for (const reason of [
      undefined,
      new Error(),
      new SessionError(502, ''),
      new SessionError(408, ''),
    ])
      expect(problem(reason)).toMatchObject({
        review: { action: 'reset', username: user.username },
        ok: false,
        storage: false,
      });
    for (const reason of [new SessionError(507, ''), new SessionError(503, '', 'disk_nearly_full')])
      expect(problem(reason)).toMatchObject({
        review: { action: 'reset', username: user.username },
        ok: false,
        storage: true,
      });
  });
});

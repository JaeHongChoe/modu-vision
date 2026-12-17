import { describe, expect, it } from 'vitest';
import { mail, sso } from './messages.notify';
import { signInMethod } from './screens/SignIn';

describe('메일 알림·사내 계정 문구', () => {
  it('제공자 이름에 맞는 조사를 붙인다', () => {
    expect(sso.signIn('사내 계정')).toBe('사내 계정으로 로그인');
    expect(sso.signIn('그룹웨어')).toBe('그룹웨어로 로그인');
    expect(sso.renew('통합 인증')).toBe('통합 인증으로 다시 로그인');
  });

  it('알 수 없는 오류도 문장으로 보인다', () => {
    expect(mail.result('sent')).toBe('전송함');
    expect(mail.result('failed', 'auth_failed', 535)).toBe(
      '실패: 중계 서버 인증에 실패했습니다 (응답 535)',
    );
    expect(mail.result('failed', 'something_new')).toBe('실패: 보내지 못했습니다');
  });

  it('사용자 관리의 로그인 방식', () => {
    const base = { id: 'u', username: 'u', administrator: 0, disabled: 0 };
    expect(signInMethod(base, '사내 계정')).toBe('비밀번호');
    expect(signInMethod({ ...base, sso_linked: false, password_login: false }, '사내 계정')).toBe(
      '로그인 방법 없음',
    );
    expect(signInMethod({ ...base, sso_linked: true, password_login: true }, '사내 계정')).toBe(
      '비밀번호, 사내 계정',
    );
    expect(signInMethod({ ...base, sso_linked: true, password_login: false }, '사내 계정')).toBe(
      '사내 계정',
    );
  });
});

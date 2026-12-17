import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SessionWarning, endedMessage, remaining } from './AccountSecurity';
import { accounts as M } from '../messages';
import type { SessionInfo } from '../api/session';

const HOUR = 3600;
const base = 1_800_000_000;

function info(expiresIn: number, absoluteIn: number): SessionInfo {
  return {
    now: base,
    expires_at: base + expiresIn,
    absolute_expires_at: base + absoluteIn,
    idle_seconds: 8 * HOUR,
    absolute_seconds: 12 * HOUR,
  };
}

describe('만료 알림', () => {
  afterEach(() => vi.useRealTimers());

  it('서버 시각과 브라우저 시각의 차이를 빼고 남은 시간을 셉니다', () => {
    const skew = 30; // 서버가 30초 앞섭니다
    const left = remaining(info(600, 4 * HOUR), skew, base * 1000);
    expect(left.seconds).toBe(570);
    expect(left.absolute).toBe(false);
    expect(remaining(info(600, 600), 0, base * 1000).absolute).toBe(true);
  });

  it('10분 전에는 알리지 않고, 10분 안이면 로그인 유지 단추를 보입니다', () => {
    vi.useFakeTimers();
    vi.setSystemTime(base * 1000);
    const quiet = renderToStaticMarkup(
      createElement(SessionWarning, { initial: info(11 * 60, 4 * HOUR), onExpired: () => {} }),
    );
    expect(quiet).toBe('');
    const idle = renderToStaticMarkup(
      createElement(SessionWarning, { initial: info(9 * 60, 4 * HOUR), onExpired: () => {} }),
    );
    expect(idle).toContain(M.warnIdle(9));
    expect(idle).toContain(M.stay);
  });

  it('최대 시간에 닿으면 비밀번호를 다시 입력해 연장합니다', () => {
    vi.useFakeTimers();
    vi.setSystemTime(base * 1000);
    const html = renderToStaticMarkup(
      createElement(SessionWarning, { initial: info(5 * 60, 5 * 60), onExpired: () => {} }),
    );
    expect(html).toContain(M.warnAbsolute(5, 12));
    expect(html).toContain('type="password"');
    expect(html).toContain(M.renew);
  });

  it('비밀번호가 없는 계정은 비밀번호 입력을 안내하지 않습니다', () => {
    vi.useFakeTimers();
    vi.setSystemTime(base * 1000);
    const initial = info(5 * 60, 5 * 60);
    const props = { initial, onExpired: () => {} };
    const linked = renderToStaticMarkup(
      createElement(SessionWarning, {
        ...props,
        reauthenticate: { label: '다시 로그인', onClick: () => {}, note: '사내 계정' },
      }),
    );
    const unlinked = renderToStaticMarkup(
      createElement(SessionWarning, { ...props, reauthenticate: { note: '임시 비밀번호 요청' } }),
    );
    for (const html of [linked, unlinked]) {
      expect(html).toContain('로그인 최대 시간(12시간)이 5분 뒤 끝납니다.');
      expect(html).not.toContain('비밀번호를 다시 입력');
      expect(html).not.toContain('type="password"');
    }
    expect(linked).toContain('다시 로그인');
    expect(unlinked).toContain('임시 비밀번호 요청');
    expect(unlinked).not.toContain('<button');
  });

  it('로그인이 끝난 까닭을 사람이 읽는 문장으로 보입니다', () => {
    expect(endedMessage('idle', undefined)).toBe(M.ended.idle);
    expect(endedMessage('absolute', 10 * HOUR)).toBe(M.ended.absolute(10));
    expect(endedMessage('ended', undefined)).toBe(M.ended.ended);
  });
});

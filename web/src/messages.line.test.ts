import { describe, expect, it } from 'vitest';
import { friendlyMessage } from './api/errors';
import { line, webhookRefusal } from './messages.line';

describe('통보 주소 거절 code', () => {
  it('code마다 다른 할 일을 말한다', () => {
    expect(friendlyMessage('destination_not_allowed', 'x')).toBe(webhookRefusal.allowlist);
    expect(friendlyMessage('destination_forbidden', 'x')).toBe(webhookRefusal.forbidden);
    expect(friendlyMessage('destination_unresolved', 'x')).toBe(webhookRefusal.unresolved);
    // 형식 오류는 invalid_url. 이전 서버의 문장도 그대로 알아듣는다.
    expect(friendlyMessage('invalid_url', 'HTTPS 주소만 허용됩니다.')).toBe(webhookRefusal.format);
    expect(friendlyMessage('invalid_url', '허용 목록에 없는 주소입니다.')).toBe(
      webhookRefusal.allowlist,
    );
  });
  it('사내망 주소는 설치 허용 목록이 필요하다고 말한다', () => {
    expect(webhookRefusal.allowlist).toContain('허용 목록');
    expect(webhookRefusal.forbidden).toContain('다른 컴퓨터');
  });
  it('최근 전송 시도의 사유 code도 문장으로 바꾼다', () => {
    const t = line.webhook.attemptText;
    expect(t(null, 'destination_not_allowed')).toContain('허용 목록');
    expect(t(null, 'destination_forbidden')).toContain('주소 대역');
    expect(t(null, 'destination_unresolved')).toContain('DNS');
    expect(t(null, 'invalid_url')).toContain('형식');
    expect(t(204, null)).toContain('성공');
  });
});

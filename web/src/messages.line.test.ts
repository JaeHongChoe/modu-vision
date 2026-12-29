import { describe, expect, it } from 'vitest';
import { friendlyMessage } from './api/errors';
import { line, webhookRefusal } from './messages.line';
import { mail, lineMail } from './messages.notify';

it('시험 전송 번호는 수신 기록과 목록의 일련번호를 그대로 쓴다', () => {
  for (const channel of [line.webhook, mail]) {
    expect(channel.testNumber(12345)).toMatch(/전송 번호 12345$/);
    expect(channel.attemptLabel(12345, 1)).toMatch(/^#12345 ·/);
  }
});

it('웹훅 시도의 종류를 메일과 같은 이름으로 표시하고 시험과 결정을 구분한다', () => {
  const kind = line.webhook.attemptName;
  expect(kind('test')).toBe('시험 통보');
  expect(kind('decision')).toBe('결정·수정');
  for (const [type, name] of Object.entries(mail.types))
    if (type !== 'test') expect(kind(type)).toBe(name);
  for (const type of [null, undefined, '', 'unknown', 'constructor', '__proto__'])
    expect(kind(type)).toBe('종류 미확인');
});
it('통보 설정을 다시 켜면 보류했던 운영 알림과 이전 실패 건수를 대조한다', () => {
  const url = 'https://localhost/notify';
  const resume = line.webhook.confirmNote('라인', 1, 3, null, url);
  expect(resume).toContain('전송 대기 1건');
  expect(resume).toContain('운영 알림 전송 실패 3건');
  expect(resume).toContain('새 서명 암호');
  expect(resume).toContain(url);
  const replacement = line.webhook.confirmNote(
    '라인',
    0,
    0,
    url,
    'https://private@localhost/notify',
  );
  expect(replacement).not.toContain('private');
  expect(webhookRefusal.head('https://private@localhost/notify')).not.toContain('private');
  expect(replacement).toContain('대기 중인 결정과 시험 통보');
  expect(replacement).toContain('다음 수신 주소');
  const change = mail.confirmRecipients('라인', 2, 1, ['교대조']);
  expect(change).toContain('전송 대기 2건');
  expect(change).toContain('운영 알림 전송 실패 1건');
  expect(change).toContain('교대조');
  expect(mail.confirmNote('라인', 2, 1)).toContain('전송 실패 목록은 남습니다');
});

it('사진 보내기와 평가 고정에서 재검을 요청하면 복사나 문자 읽기로 안내하지 않는다', () => {
  const details = { staleDecisionId: 'd3' };
  expect(friendlyMessage('needs_review', '', details)).toContain('원래 검사');
  expect(friendlyMessage('needs_review', '')).toContain('복사');
  const conflict = '평가 목록 3번 사진은 같은 사진의 다른 판정과 일치하지 않습니다.';
  expect(friendlyMessage('conflicting_truth', conflict, details)).toBe(conflict);
  expect(friendlyMessage('conflicting_truth', '')).toContain('전사');
});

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
    // 보내지 않고 내린 통보는 실패로 읽히지 않는다.
    for (const code of [
      'superseded',
      'record_missing',
      'notice_rewritten',
      'notice_unreadable',
      'restored_pass_held',
    ]) {
      expect(t(null, code)).toContain('보내지 않음');
      expect(t(null, code)).not.toContain('실패');
    }
    expect(t(204, null)).toContain('성공');
    expect(t(204, 'request_failed')).toContain('실패');
    expect(t(199, null)).not.toContain('성공');
    expect(t(300, null)).not.toContain('성공');
  });
});

it('메일 종류는 운영 알림 전부를 안내하고 라인 합격 변경은 라인 안내에만 둔다', () => {
  for (const [type, name] of Object.entries(mail.types)) {
    if (type === 'test') continue;
    if (type === 'line_pass_withdrawn') {
      expect(lineMail).toContain(name);
      expect(mail.kinds).not.toContain(name);
    } else expect(mail.kinds).toContain(name);
  }
});

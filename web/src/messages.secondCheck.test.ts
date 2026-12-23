import { expect, it } from 'vitest';
import { inspection } from './messages';
import { evidence } from './messages.evidence';

/** 두 사람 확인은 끄거나 모두에 적용한다. 비율도 추첨도 없다 (판정 규칙 C3). */
it('두 사람 확인을 비율이나 추첨으로 설명하지 않는다', () => {
  const sentences = [
    inspection.runLead.secondCheck,
    inspection.runLead.attentionWithSecond(2),
    evidence.settings.auditSecond,
  ];
  for (const text of sentences) {
    expect(text).not.toMatch(/비율(로|에 따라)|뽑|추첨|\d+%/);
    expect(text).toMatch(/다른 사람이 한 번 더 확인합니다|모두 확인합니다/);
  }
  // 넣는 값은 확인 대기 장수뿐이다
  expect(inspection.runLead.attentionWithSecond(2)).toContain('확인 대기 2장');
});

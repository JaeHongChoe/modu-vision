import { describe, expect, it } from 'vitest';
import {
  canOverride,
  decisionStatus,
  isPending,
  isProcessingFailed,
  isWithoutPhoto,
} from '../../domain/inspection';
import { inspection } from '../../messages';
import { line } from '../../messages.line';
import type { InspectionRow } from '../../api/inspection';

describe('검사하기 전에 바뀐 사진', () => {
  const reason = 'replaced_before_inspection';

  it('처리하지 못한 사진으로 보고 합격으로 고칠 수 없다', () => {
    const row = { id: 1, verdict: 'REVIEW', reason, decision: null } as unknown as InspectionRow;
    expect(isProcessingFailed(row)).toBe(true);
    expect(canOverride(row)).toBe(false);
    expect(inspection.reasons[reason]).toContain('검사하지 못했습니다');
  });

  it('보관한 사진을 검사에 쓰지 못한 기록도 판정하지 않고 닫기만 한다', () => {
    const code = 'kept_photo_unused';
    const row = {
      id: 1,
      verdict: 'REVIEW',
      reason: code,
      decision: null,
    } as unknown as InspectionRow;
    expect(isWithoutPhoto(row)).toBe(true);
    expect(isProcessingFailed(row)).toBe(true);
    expect(canOverride(row)).toBe(false);
    expect(inspection.reasons[code]).toContain('보관한 파일은 삭제하지 않았습니다');
  });

  it('장수와 두 시각, 카메라가 부품마다 다른 이름을 써야 한다는 안내를 보인다', () => {
    expect(line.live.replaced(1200)).toContain('1,200장');
    expect(line.live.replacedNote).toContain('부품마다 다른 이름');
    const text = line.live.replacedLine('part.png', '2026-12-22 09:00:01', '2026-12-22 09:00:03');
    expect(text).toContain('09:00:01');
    expect(text).toContain('09:00:03');
    expect(line.live.replacedLine('part.png', null, '2026-12-22 09:00:03')).toContain(
      '시각 미확인',
    );
  });

  it('없어진 사진과 사본을 만들지 못한 이유를 함께 보인다', () => {
    const text = line.live.replacedLine(
      'part.png',
      '2026-12-22 09:00:01',
      '2026-12-22 09:00:03',
      true,
      line.live.replacedCause.no_space,
    );
    expect(text).toContain('없어짐 2026-12-22 09:00:03');
    expect(text).toContain('저장 공간이 부족해');
    expect(inspection.reasons['removed_before_inspection']).toContain('검사하지 못했습니다');
  });

  it('부품 처리 내용을 적어 닫은 기록은 재검 대기가 아니며 판정으로 보이지 않는다', () => {
    for (const code of [reason, 'removed_before_inspection']) {
      const row = {
        id: 1,
        verdict: 'REVIEW',
        reason: code,
        decision: null,
      } as unknown as InspectionRow;
      expect(isWithoutPhoto(row)).toBe(true);
      expect(isPending(row)).toBe(true);
      const closed = { ...row, handled: { note: '다시 촬영함', by: 'a', at: '2026-12-22' } };
      expect(isPending(closed)).toBe(false);
      expect(decisionStatus(closed, 'a')).toBe('처리 완료 · 검사하지 못함');
    }
    const broken = { id: 2, verdict: 'REVIEW', reason: 'unreadable' } as unknown as InspectionRow;
    expect(isWithoutPhoto(broken)).toBe(false);
  });
});

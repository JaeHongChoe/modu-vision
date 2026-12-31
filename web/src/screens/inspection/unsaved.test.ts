import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, type InspectionRow } from '../../api';
import { ASK_AGAIN_MS, storedAfterLoss, storedAsSent } from './unsaved';

const row = (over: Partial<InspectionRow> = {}): InspectionRow => ({
  id: 7,
  name: 'a.png',
  verdict: 'REVIEW',
  decision: null,
  reviewer: null,
  reviewedAt: null,
  decisionRevision: 0,
  ...over,
});
const sent = { revision: 0, choice: 'NG' };
const lost = new ApiError('unreachable', '서버에 연결하지 못했습니다.');
const stored = row({ decision: 'NG', decisionRevision: 1, undoRecords: 'undo' });

afterEach(() => vi.useRealTimers());

describe('확정의 답을 잃으면 실패라고 말하기 전에 서버에 한 번 묻는다', () => {
  it('보낸 그대로 저장되어 있으면 저장된 행을 돌려준다', async () => {
    const read = vi.fn(async () => stored);
    expect(await storedAfterLoss(lost, sent, read)).toEqual({ is: 'stored', row: stored, sent });
    expect(read).toHaveBeenCalledTimes(1);
  });

  it('저장되지 않았으면 실패로 남고 다시 묻지 않는다', async () => {
    const read = vi.fn(async () => row());
    expect(await storedAfterLoss(lost, sent, read)).toEqual({ is: 'absent' });
    expect(read).toHaveBeenCalledTimes(1);
  });

  it('사진이 없거나 읽지 못하면 저장되지 않았다고 하지 않고 모른다고 한다', async () => {
    const unknown = { is: 'unknown' };
    expect(await storedAfterLoss(lost, sent, async () => undefined)).toEqual(unknown);
    expect(await storedAfterLoss(lost, sent, () => Promise.reject(lost))).toEqual(unknown);
  });

  it('서버가 거절한 확정은 묻지 않는다', async () => {
    const read = vi.fn(async () => stored);
    const refused = new ApiError('revision_conflict', '');
    expect(await storedAfterLoss(refused, sent, read)).toEqual({ is: 'absent' });
    expect(read).not.toHaveBeenCalled();
  });

  it('나중 확정이 거절되어도, 앞서 답을 잃은 확정은 다시 읽어 안다', async () => {
    const refused = new ApiError('disk_nearly_full', '');
    const later = { revision: 0, choice: 'OK' };
    const ask = (read: () => Promise<InspectionRow | undefined>) =>
      storedAfterLoss(refused, later, read, [sent]);
    expect(await ask(async () => stored)).toEqual({ is: 'stored', row: stored, sent });
    expect(await ask(async () => row())).toEqual({ is: 'absent' });
    expect(await ask(() => Promise.reject(lost))).toEqual({ is: 'unknown' });
  });

  it('물음에도 답이 없으면 정한 시간 뒤에 모르는 것으로 남는다', async () => {
    vi.useFakeTimers();
    const asked = storedAfterLoss(lost, sent, () => new Promise(() => undefined));
    await vi.advanceTimersByTimeAsync(ASK_AGAIN_MS);
    expect(await asked).toEqual({ is: 'unknown' });
  });
});

describe('보낸 그대로 저장되었는가', () => {
  it('기록 번호가 그대로이거나 다른 판정이면 아니다', () => {
    expect(storedAsSent(row({ decision: 'NG' }), sent)).toBe(false);
    expect(storedAsSent(row({ decision: 'OK', decisionRevision: 1 }), sent)).toBe(false);
  });

  it('다른 사람이 남긴 같은 판정은 이 화면이 보낸 것이 아니다', () => {
    expect(storedAsSent({ ...stored, undoRecords: 'disagreement' }, sent)).toBe(false);
  });

  it('두 번째 확인을 기다리는 합격과 다른 의견으로 남은 판정은 저장된 것이다', () => {
    const pass = { revision: 0, choice: 'OK' };
    const waits = row({ decision: 'REVIEW', recordedVerdict: 'OK', decisionRevision: 1 });
    expect(storedAsSent(waits, pass)).toBe(true);
    const opinion = row({ needsReview: true, disputedOpinion: 'OK', decisionRevision: 1 });
    expect(storedAsSent(opinion, pass)).toBe(true);
    expect(storedAsSent({ ...opinion, disputedOpinion: 'NG' }, pass)).toBe(false);
  });

  it('사유를 적어 마감한 불합격과 그냥 불합격을 구별한다', () => {
    const closing = { ...sent, closureReason: '촬영 불가' };
    expect(storedAsSent(stored, closing)).toBe(false);
    expect(storedAsSent({ ...stored, closureReason: '촬영 불가' }, closing)).toBe(true);
    expect(storedAsSent({ ...stored, closureReason: '촬영 불가' }, sent)).toBe(false);
  });

  it('SV20 사진 없이 남은 기록도 처리 내용이 같을 때만 이 창이 닫은 것으로 안다', () => {
    const close = { revision: 0, choice: null, closureReason: '  별도 보관\n' };
    expect(storedAsSent(row(), close)).toBe(false);
    const handled = { note: '별도 보관', by: '검사자', at: '2026-01-01T00:00:00Z' };
    expect(storedAsSent(row({ handled }), close)).toBe(true);
    expect(storedAsSent(row({ handled }), { ...close, closureReason: '다시 확인' })).toBe(false);
    expect(
      storedAsSent({ ...stored, closureReason: '가  나' }, { ...sent, closureReason: ' 가  나 ' }),
    ).toBe(true);
    expect(
      storedAsSent({ ...stored, closureReason: '가 나' }, { ...sent, closureReason: '가  나' }),
    ).toBe(false);
  });
});

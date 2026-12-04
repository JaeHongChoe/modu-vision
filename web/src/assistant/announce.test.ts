import { describe, expect, it } from 'vitest';
import { announcements } from './announce';
import { emptyTimeline, foldEvents } from './timeline';
import { call, ok, plan } from './testEvents';

describe('announcements: 스크린리더에는 달라진 것만 알린다', () => {
  it('처음 받은 기록은 읽지 않는다', () => {
    const t = foldEvents(emptyTimeline(), [
      plan,
      call('import_photos'),
      ok('import_photos', { state: 'queued' }),
    ]);
    expect(announcements(null, t).messages).toEqual([]);
  });

  it('새 단계 시작과 완료, 질문과 승인, 최종 답변을 한 번씩 알린다', () => {
    const t0 = foldEvents(emptyTimeline(), [plan]);
    const first = announcements(null, t0);
    const t1 = foldEvents(t0, [call('list_photos')]);
    const a = announcements(first.next, t1);
    expect(a.messages).toEqual(['사진과 이름표 확인을(를) 시작합니다.']);
    const t2 = foldEvents(t1, [ok('list_photos', { counts: { total: 51, unlabeled: 0 } })]);
    const b = announcements(a.next, t2);
    expect(b.messages).toEqual([
      '사진과 이름표 확인을(를) 마쳤습니다. 사진 51장 · 이름표 없는 사진 0장',
    ]);
    expect(announcements(b.next, t2).messages).toEqual([]);
    const t3 = foldEvents(t2, [
      { type: 'question', text: '정상 이름표는 무엇입니까?', requestId: 'q' },
    ]);
    expect(announcements(b.next, t3).messages).toEqual([
      '도우미가 묻습니다. 정상 이름표는 무엇입니까?',
    ]);
    const t4 = foldEvents(t3, [
      {
        type: 'approval',
        text: '프로젝트 삭제 작업을 승인하시겠습니까?',
        requestId: 'a',
        target: { project_id: 'p' },
      },
    ]);
    expect(announcements(announcements(b.next, t3).next, t4).messages[0]).toMatch(
      /^승인이 필요합니다\./,
    );
  });

  it('1초마다 반복되는 진행 확인은 알리지 않는다', () => {
    const t0 = foldEvents(emptyTimeline(), [
      call('start_training'),
      ok('start_training', { id: 'j', state: 'queued' }),
    ]);
    const base = announcements(null, t0).next;
    const t1 = foldEvents(t0, [call('get_job')]);
    expect(announcements(base, t1).messages).toEqual([]);
  });
});

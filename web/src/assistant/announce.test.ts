import { describe, expect, it } from 'vitest';
import { announcements } from './announce';
import { emptyTimeline, foldEvents } from './timeline';
import { call, failed, ok, plan } from './testEvents';

describe('announcements: 스크린리더에는 달라진 것만 알린다', () => {
  it('중지할 작업의 종류·상태·번호를 읽고 확인되지 않은 작업은 승인하라고 하지 않는다', () => {
    const target = {
      project_id: 'demo',
      projectName: '검사',
      job_id: 'task_1',
      job: { id: 'task_1', kind: 'import', state: 'queued' },
    };
    const item = {
      type: 'approval' as const,
      text: '이 작업을 중지하시겠습니까?',
      tool: 'cancel_job',
      requestId: 'q',
      target,
    };
    const say = (event: typeof item, project = 'demo') =>
      announcements({}, foldEvents(emptyTimeline(), [event]), project).messages;
    const heard = say(item).join(' ');
    expect(heard).toContain('이 작업을 중지하시겠습니까?');
    expect(heard).toContain('사진 가져오기 · 대기 중');
    expect(heard).toContain('작업 번호 task_1');
    expect(heard).toContain('중지');
    expect(say(item, 'elsewhere')).toEqual([]);
    expect(say({ ...item, target: { ...target, job_id: 'task_2' } })).toEqual([]);
  });

  it('중지 요청을 거절하면 실패 단계와 권한 안내를 한 번씩 읽는다', () => {
    const denied = foldEvents(emptyTimeline(), [
      call('cancel_job'),
      failed('cancel_job', 403),
      { type: 'error', status: 403, text: '권한이 필요합니다.' },
    ]);
    const voice = announcements({}, denied);
    expect(voice.messages).toHaveLength(2);
    expect(voice.messages[0]).toContain('작업 중지');
    expect(voice.messages[0]).not.toContain('허용되지 않아');
    expect(voice.messages[1]).toBe('권한이 필요합니다.');
  });

  it('중지 응답이 불분명할 때 요청 실패를 단정하는 안내를 읽지 않는다', () => {
    const reason = 'assistant_job_unknown';
    const timeline = foldEvents(emptyTimeline(), [
      call('cancel_job'),
      { ...failed('cancel_job', 422), reason },
    ]);
    const first = announcements({}, timeline);
    expect(first.messages).toEqual(['작업 중지 상태 확인 불가.']);
    const text = '다시 요청하기 전에 작업 기록을 확인하십시오.';
    const last = foldEvents(timeline, [{ type: 'error', text, reason, status: 422 }]);
    const spoken = announcements(first.next, last);
    expect(spoken.messages).toEqual([text]);
    expect(announcements(spoken.next, last).messages).toEqual([]);
  });

  it('검사 중지를 승인하기 전에 도우미를 멈추면 마지막 글 대신 중지 방법을 읽는다', () => {
    const prior = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        requestId: 'q',
        tool: 'cancel_inspection',
        text: '검사를 중지하시겠습니까?',
        target: { project_id: 'demo', inspection: { watch: true } },
      },
    ]);
    const stopped = foldEvents(prior, [
      {
        type: 'final',
        text: '도우미 실행을 중단했습니다. 이미 접수한 작업은 작업 화면에서 확인하십시오.',
      },
    ]);
    const initial = announcements(null, prior, 'demo');
    const spoken = announcements(initial.next, stopped, 'demo', 'cancelled');
    expect(spoken.messages).toHaveLength(1);
    expect(spoken.messages[0]).toContain('도우미를 멈췄습니다');
    expect(spoken.messages[0]).toContain('검사 중지 요청을 승인한 기록이 없습니다.');
    expect(spoken.messages[0]).toContain('감시 중지');
    expect(spoken.messages[0]).not.toContain('도우미의 답변');
    expect(announcements(spoken.next, stopped, 'demo', 'cancelled').messages).toEqual([]);
  });

  it('학습 접수·중지 요청·중지 확인을 구분하고 진행 조회마다 완료를 읽지 않는다', () => {
    const sent = foldEvents(emptyTimeline(), [call('start_training')]);
    const first = announcements({}, sent);
    expect(first.messages).toEqual(['모델 학습 시작 요청을 보내고 있습니다.']);
    const receipt = foldEvents(sent, [ok('start_training', { id: 'j', state: 'queued' })]);
    const next = announcements(first.next, receipt);
    expect(next.messages.join(' ')).toContain('접수했습니다');
    expect(next.messages.join(' ')).not.toContain('마쳤습니다');
    const event = (state: string, epoch: number) => ({
      ...ok('get_job', { id: 'j', state, kind: 'training', epoch, epochs: 10 }),
      type: 'progress' as const,
      progressId: 'j',
    });
    const running = foldEvents(receipt, [event('running', 1)]);
    const again = foldEvents(running, [event('running', 2)]);
    const current = announcements(next.next, running);
    const repeat = announcements(current.next, again);
    expect(current.messages).toEqual([]);
    expect(repeat.messages).toEqual([]);
    const stop = foldEvents(again, [event('stopping', 2)]);
    const pending = announcements(repeat.next, stop);
    expect(pending.messages.join(' ')).toContain('중지하는 중');
    expect(pending.messages.join(' ')).not.toContain('마쳤습니다');
    const final = foldEvents(stop, [
      event('stopped', 2),
      { type: 'final', text: '학습이 끝났거나 중지되었습니다.' },
    ]);
    const resolved = announcements(pending.next, final);
    expect(resolved.messages.join(' ')).toContain('학습을 중지했습니다.');
    expect(resolved.messages.join(' ')).not.toMatch(/끝났거나|마쳤습니다/);
    expect(announcements(resolved.next, final).messages).toEqual([]);
  });

  it('검사 요청 접수와 실제 진행 확인을 구별해 한 번씩 읽는다', () => {
    for (const tool of ['start_watch', 'inspect_folder', 'inspect_uploaded']) {
      const item = foldEvents(emptyTimeline(), [call(tool)]);
      const before = announcements({}, item);
      expect(before.messages.join(' ')).toContain('요청을 보내고 있습니다.');
      expect(before.messages.join(' ')).not.toContain('시작을 시작');
      const received = foldEvents(item, [
        ok(tool, { id: 'a'.repeat(32), trial: tool !== 'start_watch' }),
      ]);
      const status = announcements(before.next, received);
      expect(status.messages.join(' ')).toContain('시작 요청을 접수했습니다.');
      expect(status.messages.join(' ')).not.toMatch(/마쳤습니다|완료|검사를 시작했습니다/);
      if (tool !== 'start_watch') expect(status.messages.join(' ')).toContain('비운영 검사');
      const final = foldEvents(received, [
        { type: 'final', text: '추가 확인은 필요하지 않습니다.', replyKind: 'requested' },
      ]);
      const spoken = announcements(status.next, final);
      expect(spoken.messages.join(' ')).toContain(
        tool === 'start_watch' ? '실시간 검사 상태' : '처리한 장수',
      );
      expect(spoken.messages.join(' ')).not.toContain('추가 확인은 필요하지 않습니다.');
      expect(announcements(spoken.next, final).messages).toEqual([]);
    }
  });

  it('파일을 준비해도 브라우저에서 받았다고 말하지 않습니다', () => {
    const t = foldEvents(emptyTimeline(), [
      call('decisions'),
      ok('decisions', { downloadUrl: '/api/v2/projects/demo/decisions?format=jsonl' }),
    ]);
    const spoken = announcements({}, t, 'demo').messages.join(' ');
    expect(spoken).toContain('결정 기록 JSONL 내려받기 준비됨.');
    expect(spoken).not.toMatch(/완료|받았습니다/);
    const other = announcements({}, t, 'other').messages.join(' ');
    expect(other).toContain('이 프로젝트에서 내려받을 파일을 확인하지 못했습니다.');
    expect(other).not.toContain('준비됨');
  });

  it('프로젝트 삭제 전에 결정 기록 수를 읽고 파일이 남은 경우 정리 안내를 한다', () => {
    const t = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        tool: 'delete_project',
        text: '프로젝트 삭제',
        requestId: 'ask',
        projectPhotoCount: 4,
        projectModelCount: 1,
        recoverable: false,
        target: {
          project_id: 'demo',
          projectName: '정기 점검',
          removal: {
            photos: 4,
            excluded: 1,
            models: 1,
            snapshots: 0,
            trainingOriginals: 0,
            inspections: 1,
            decisions: 2,
            failed: 0,
            pending: 0,
            secondChecks: 0,
            undecided: 0,
          },
        },
      },
    ]);
    const spoken = announcements({}, t, 'demo');
    expect(spoken.messages.join(' ')).toContain('결정 기록 2건');
    expect(spoken.messages.join(' ')).toContain('삭제한 뒤에는 복구할 수 없습니다.');
    const result = foldEvents(t, [
      call('delete_project'),
      ok('delete_project', { deleted: 'demo', complete: false, recoverable: false }),
    ]);
    const after = announcements(spoken.next, result, 'demo').messages.join(' ');
    expect(after).toContain('파일이 남았습니다');
    expect(after).not.toContain('마쳤습니다');
    const saved = foldEvents(result, [{ type: 'final', text: '프로젝트를 삭제했습니다.' }]);
    const old = announcements(
      announcements(spoken.next, result, 'demo').next,
      saved,
      'demo',
    ).messages.join(' ');
    expect(old).toContain('파일이 남았습니다');
    expect(old).not.toContain('프로젝트를 삭제했습니다.');
  });

  it('확인한 수량 뒤에 더 읽어야 할 기록이 남았다고 알립니다', () => {
    for (const tool of ['inspection_results', 'decisions', 'search_decisions']) {
      const timeline = foldEvents(emptyTimeline(), [
        call(tool),
        ok(tool, { items: [{ id: 1 }], nextCursor: 1 }),
      ]);
      const spoken = announcements({}, timeline, 'demo').messages.join(' ');
      expect(spoken).toMatch(/1[장건]/);
      expect(spoken).toContain('다음 쪽에 기록이 더 있습니다.');
    }
  });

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
    expect(a.messages).toEqual(['사진과 이름표 확인을 시작합니다.']);
    const t2 = foldEvents(t1, [ok('list_photos', { counts: { total: 51, unlabeled: 0 } })]);
    const b = announcements(a.next, t2);
    expect(b.messages).toEqual([
      '사진과 이름표 확인을 마쳤습니다. 사진 51장 · 이름표 없는 사진 0장',
    ]);
    expect(announcements(b.next, t2).messages).toEqual([]);
    const t3 = foldEvents(t2, [
      { type: 'question', text: '양품 이름표는 무엇입니까?', requestId: 'q' },
    ]);
    expect(announcements(b.next, t3).messages).toEqual([
      '도우미가 묻습니다. 양품 이름표는 무엇입니까?',
    ]);
    const t4 = foldEvents(t3, [
      {
        type: 'approval',
        text: '프로젝트 삭제 작업을 승인하시겠습니까?',
        requestId: 'a',
        projectPhotoCount: 51,
        projectModelCount: 1,
        recoverable: false,
        target: {
          project_id: 'p',
          projectName: '정기 점검',
          removal: {
            photos: 51,
            excluded: 0,
            models: 1,
            snapshots: 0,
            trainingOriginals: 0,
            inspections: 1,
            decisions: 4,
            pending: 1,
            failed: 0,
            secondChecks: 0,
            undecided: 0,
          },
        },
      },
    ]);
    expect(announcements(announcements(b.next, t3).next, t4, 'p').messages[0]).toMatch(
      /^승인이 필요합니다\./,
    );
  });

  it('삭제 수량이 없는 예전 요청을 승인하도록 안내하지 않는다', () => {
    const t = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        text: '프로젝트 삭제 작업을 승인하시겠습니까?',
        requestId: 'a',
        target: { project_id: 'p' },
      },
    ]);
    expect(announcements({}, t, 'p').messages).toEqual([]);
  });

  it('판정별 복사 수량이 다르면 완료 대신 누락 수량을 읽습니다', () => {
    const start = foldEvents(emptyTimeline(), [call('copy_inspection')]);
    const finish = foldEvents(start, [ok('copy_inspection', { processed: 6, copiedCount: 5 })]);
    const notice = announcements(announcements(null, start).next, finish);
    expect(notice.messages).toHaveLength(1);
    expect(notice.messages[0]).toContain('수량 확인');
    expect(notice.messages[0]).toContain('6장 중 5장');
    expect(notice.messages[0]).toContain('1장의 사본이 없습니다.');
    expect(notice.messages[0]).not.toMatch(/마쳤습니다|완료/);
    const old = foldEvents(finish, [{ type: 'final', text: '작업을 완료했습니다.' }]);
    const final = announcements(notice.next, old).messages[0];
    expect(final).toContain('모든 사진을 복사했다고 확인할 수 없습니다.');
    expect(final).not.toContain('작업을 완료했습니다.');
  });

  it('대상이 다르거나 변경 전 값을 모르면 경고 외의 승인 안내를 읽지 않는다', () => {
    const approval = {
      type: 'approval',
      requestId: 'a',
      text: '다른 프로젝트의 담당자 변경을 승인하시겠습니까?',
      tool: 'patch_project',
    } as const;
    for (const target of [
      { project_id: 'other', name: '다른 이름', previousProject: { name: '이름' } },
      { project_id: 'p', name: '새 이름' },
    ]) {
      const timeline = foldEvents(emptyTimeline(), [{ ...approval, target }]);
      expect(announcements({}, timeline, 'p').messages).toEqual([]);
    }
  });

  it.each([
    ['revision_conflict', 409],
    ['setting_changed', 412],
    ['revision_required', 409],
    ['disk_nearly_full', 507],
  ] as const)(
    '%s인 경우 작업의 실패는 알리고 원인과 조치는 하단 경고가 한 번만 알린다',
    (reason, status) => {
      const start = foldEvents(emptyTimeline(), [call('patch_photo')]);
      const result = foldEvents(start, [failed('patch_photo', status)]);
      const finish = foldEvents(result, [{ type: 'error', text: '별도 원인', reason, status }]);
      const initial = announcements(null, start).next;
      const first = announcements(initial, result);
      expect(first.messages).toEqual(['사진 이름표 변경을 마치지 못했습니다.']);
      expect(announcements(first.next, finish).messages).toEqual([]);
      expect(announcements(initial, finish).messages).toEqual(first.messages);
    },
  );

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

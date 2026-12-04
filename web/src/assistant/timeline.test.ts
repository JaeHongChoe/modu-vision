import { describe, expect, it } from 'vitest';
import { describeApproval, describeStep } from './describe';
import {
  emptyTimeline,
  foldEvents,
  labelName,
  openApproval,
  openQuestion,
  runningTrainingJob,
  toolOf,
  withLabels,
  type ApprovalItem,
  type StepItem,
} from './timeline';
import { A, call, failed, ok, plan } from './testEvents';
import type { ServerEvent } from './types';

const steps = (t: ReturnType<typeof foldEvents>) =>
  t.items.filter((i): i is StepItem => i.kind === 'step');

describe('toolOf', () => {
  it('operationId의 앞부분이 도구 이름이다', () => {
    expect(toolOf('import_photos_api_v2_projects__project_id__imports_post')).toBe('import_photos');
    expect(toolOf('list_projects_api_v2_projects_get')).toBe('list_projects');
    expect(toolOf(undefined)).toBe('');
  });
});

describe('foldEvents: 단계', () => {
  it('계획 → 호출 → 결과가 한 단계로 닫힌다', () => {
    const t = foldEvents(emptyTimeline(), [
      plan,
      call('create_project'),
      ok('create_project', { id: 'a1b2c3d4' }),
    ]);
    expect(t.items.map((i) => i.kind)).toEqual(['plan', 'step']);
    const [step] = steps(t);
    expect(step).toMatchObject({ tool: 'create_project', status: 'done', link: 'data' });
    expect(t.usage).toBe(20);
  });

  it('호출만 있으면 진행 중이고, 실패한 결과는 상태 코드를 가진다', () => {
    const running = foldEvents(emptyTimeline(), [call('import_photos')]);
    expect(steps(running)[0]?.status).toBe('running');
    const bad = foldEvents(running, [failed('import_photos', 409)]);
    expect(steps(bad)[0]).toMatchObject({ status: 'failed', httpStatus: 409 });
  });

  it('입력을 바꾸지 않고 쪽을 나누어 받아도 같은 결과가 나온다', () => {
    const events = [plan, call('list_photos'), ok('list_photos', { counts: { total: 3 } })];
    const first = emptyTimeline();
    const a = foldEvents(foldEvents(first, events.slice(0, 2)), events.slice(2));
    const b = foldEvents(emptyTimeline(), events);
    expect(a.items).toEqual(b.items);
    expect(first.items).toHaveLength(0);
  });

  it('학습을 기다리며 1초마다 부르는 get_job은 한 단계로 합쳐 진행만 갱신한다', () => {
    const polls: ServerEvent[] = [
      call('start_training'),
      ok('start_training', { id: 'j1', state: 'queued' }),
    ];
    for (let epoch = 0; epoch < 4; epoch++)
      polls.push(
        call('get_job'),
        ok('get_job', { id: 'j1', state: 'running', stage: 'training', epoch, epochs: 4 }),
      );
    const t = foldEvents(emptyTimeline(), polls);
    const list = steps(t);
    expect(list.map((s) => s.tool)).toEqual(['start_training', 'get_job']);
    expect(list[1]?.job).toBe('training');
    expect(list[1]?.progress).toMatchObject({ epoch: 3, epochs: 4, value: 0.75, jobId: 'j1' });
    expect(runningTrainingJob(t)).toBe('j1');
  });

  it('끝난 학습은 결과 화면 링크가 달리고 중지 대상이 아니다', () => {
    const t = foldEvents(emptyTimeline(), [
      call('start_training'),
      ok('start_training', { id: 'j1', state: 'queued' }),
      call('get_job'),
      ok('get_job', { id: 'j1', state: 'done', stage: 'finishing', epoch: 5, epochs: 5 }),
    ]);
    const poll = steps(t)[1];
    expect(poll).toMatchObject({ link: 'result' });
    expect(poll?.progress?.value).toBe(1);
    expect(runningTrainingJob(t)).toBeNull();
  });

  it('가져오기를 기다리는 get_job은 사진 화면으로 안내한다', () => {
    const t = foldEvents(emptyTimeline(), [
      call('import_photos'),
      ok('import_photos', { id: 'j0', state: 'queued' }),
      call('get_job'),
      ok('get_job', { id: 'j0', state: 'done' }),
    ]);
    expect(steps(t)[1]).toMatchObject({ job: 'import', link: 'data' });
    expect(runningTrainingJob(t)).toBeNull();
  });
});

describe('foldEvents: 질문·승인·끝맺음', () => {
  const question: ServerEvent = {
    type: 'question',
    text: '어떤 이름표가 정상입니까?',
    requestId: 'q1',
  };

  it('질문은 답변 사건이 오기 전까지 열려 있다', () => {
    const open = foldEvents(emptyTimeline(), [plan, question]);
    expect(openQuestion(open)?.requestId).toBe('q1');
    const closed = foldEvents(open, [
      { type: 'answer', text: '사용자가 답변했습니다.', answer: '양품' },
    ]);
    expect(openQuestion(closed)).toBeUndefined();
    expect(closed.items.at(-1)).toMatchObject({ kind: 'question', answer: '양품' });
  });

  it('승인 사건은 대상 필드로 파괴적 작업을 알아보고 결정을 기록한다', () => {
    const approval = (target: NonNullable<ServerEvent['target']>): ServerEvent => ({
      type: 'approval',
      text: '작업을 승인하시겠습니까?',
      requestId: 'a1',
      target,
      projectPhotoCount: 51,
      projectModelCount: 2,
      recoverable: false,
    });
    const tools: [NonNullable<ServerEvent['target']>, string][] = [
      [{ project_id: 'p' }, 'delete_project'],
      [{ project_id: 'p', ids: ['p_' + 'a'.repeat(32)] }, 'delete_photos'],
      [{ project_id: 'p', photo_id: 'x' }, 'delete_photo'],
      [{ project_id: 'p', label: A.bad }, 'delete_label'],
      [{ project_id: 'p', job_id: 'j' }, 'cancel_job'],
    ];
    for (const [target, tool] of tools) {
      const t = foldEvents(emptyTimeline(), [approval(target)]);
      expect(openApproval(t)?.tool).toBe(tool);
    }
    const t = foldEvents(emptyTimeline(), [approval({ project_id: 'p' })]);
    const rejected = foldEvents(t, [
      { type: 'decision', text: '작업을 거절했습니다.', requestId: 'a1' },
    ]);
    expect(openApproval(rejected)).toBeUndefined();
    expect(rejected.items[0]).toMatchObject({ decision: 'rejected' });
    const approved = foldEvents(t, [
      { type: 'decision', text: '작업을 승인했습니다.', requestId: 'a1' },
    ]);
    expect(approved.items[0]).toMatchObject({ decision: 'approved' });
  });

  it('서버가 알려 준 승인 작업과 결정 값을 사용한다', () => {
    const pending = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        requestId: 'a1',
        tool: 'patch_project',
        text: '프로젝트 설정 변경 작업을 승인하시겠습니까?',
        target: { project_id: 'p', normalLabel: '정상' },
      },
    ]);
    const approval = openApproval(pending)!;
    expect(approval.tool).toBe('patch_project');
    expect(describeApproval(approval, pending)).toEqual([
      '프로젝트 설정 변경 작업을 실행합니다.',
      '정상 이름표: 정상',
    ]);
    const complete = foldEvents(pending, [
      { type: 'decision', requestId: 'a1', approved: false, text: '결정을 받았습니다.' },
    ]);
    expect(complete.items[0]).toMatchObject({ decision: 'rejected' });
  });

  it('거절 뒤의 403은 거절로, 그 밖의 오류는 상태 코드로 이유를 나눈다', () => {
    const base = foldEvents(emptyTimeline(), [
      { type: 'approval', text: 'x', requestId: 'a', target: { project_id: 'p' } },
      { type: 'decision', text: '작업을 거절했습니다.', requestId: 'a' },
    ]);
    const reason = (t: ReturnType<typeof foldEvents>) => t.items.at(-1) as { reason: string };
    expect(reason(foldEvents(base, [{ type: 'error', text: 'e', status: 403 }])).reason).toBe(
      'rejected',
    );
    const reasons: [number | null, string][] = [
      [401, 'session'],
      [403, 'forbidden'],
      [412, 'stale'],
      [409, 'conflict'],
      [422, 'invalid'],
      [null, 'provider'],
      [500, 'other'],
    ];
    for (const [status, expected] of reasons)
      expect(
        reason(foldEvents(emptyTimeline(), [{ type: 'error', text: 'e', status }])).reason,
      ).toBe(expected);
  });

  it('최종 답변과 사용 토큰을 보존한다', () => {
    const t = foldEvents(emptyTimeline(), [{ type: 'final', text: '끝났습니다.', usage: 321 }]);
    expect(t.items[0]).toMatchObject({ kind: 'final', usage: 321 });
    expect(t.usage).toBe(321);
  });
});

describe('이름표 별칭', () => {
  it('서버가 알려 준 별칭은 실제 이름으로, 모르는 별칭은 순서대로 번호로 보인다', () => {
    const known = foldEvents(emptyTimeline(), [], { 양품: A.good, 불량: A.bad });
    expect(labelName(known, A.good)).toBe('양품');
    const unknown = foldEvents(emptyTimeline(), [
      call('list_photos'),
      ok('list_photos', { counts: { total: 5, labels: { [A.bad]: 2, [A.good]: 3 } } }),
    ]);
    expect(labelName(unknown, A.bad)).toBe('이름표 1');
    expect(labelName(unknown, A.good)).toBe('이름표 2');
    expect(withLabels(known, `정상은 ${A.good}입니다`)).toBe('정상은 양품입니다');
    expect(labelName(known, '이미 실제 이름')).toBe('이미 실제 이름');
  });

  it('질문 중 알게 된 이름은 이후 쪽에서도 유지된다', () => {
    const t1 = foldEvents(emptyTimeline(), [], { 양품: A.good });
    const t2 = foldEvents(t1, [
      call('get_project'),
      ok('get_project', { normalLabel: A.good, photoCount: 3 }),
    ]);
    expect(labelName(t2, A.good)).toBe('양품');
  });
});

describe('평이한 문장', () => {
  const stepOf = (events: ServerEvent[], index = 0) =>
    steps(foldEvents(emptyTimeline(), events))[index] as StepItem;
  const labels = foldEvents(emptyTimeline(), [], { 양품: A.good, 불량: A.bad });

  it('사진과 이름표 현황을 숫자로 말한다', () => {
    const s = stepOf([
      call('list_photos'),
      ok('list_photos', {
        counts: {
          total: 51,
          unlabeled: 4,
          train: 36,
          val: 9,
          test: 2,
          labels: { [A.good]: 30, [A.bad]: 17 },
        },
      }),
    ]);
    expect(describeStep(s, labels)).toEqual({
      title: '사진과 이름표 확인',
      lines: [
        '사진 51장 · 이름표 없는 사진 4장',
        '학습 36장 · 검증 9장 · 시험 2장',
        '양품 30장',
        '불량 17장',
      ],
    });
  });

  it('검증 결과와 판정을 합격/불합격/재검 용어로 말한다', () => {
    const results = stepOf([
      call('model_results'),
      ok('model_results', { total: 9, correct: 8, usedForSelection: 1, mistakes: [{}] }),
    ]);
    expect(describeStep(results, labels).lines).toEqual([
      '검증 사진 9장 중 8장을 맞혔습니다 (89%).',
      '틀린 사진 1장',
      '모델 선정에 쓴 검증 사진이므로 실제보다 좋게 보일 수 있습니다.',
    ]);
    const judged = stepOf([
      call('predict'),
      ok('predict', { verdict: 'NG', prediction: A.bad, confidence: 0.934 }),
    ]);
    expect(describeStep(judged, labels).lines).toEqual(["판정 불합격 · '불량' · 확신도 93%"]);
  });

  it('학습 진행은 회차와 단계를, 실패는 이유를 사람의 말로 쓴다', () => {
    const polls = foldEvents(emptyTimeline(), [
      call('start_training'),
      ok('start_training', { id: 'j', state: 'queued' }),
      call('get_job'),
      ok('get_job', { id: 'j', state: 'running', stage: 'training', epoch: 2, epochs: 5 }),
    ]);
    expect(describeStep(steps(polls)[1] as StepItem, polls)).toEqual({
      title: '모델 학습 진행',
      lines: ['진행 중 · 학습 중 · 2 / 5회차'],
    });
    const bad = stepOf([call('start_training'), failed('start_training', 412)]);
    expect(describeStep(bad, labels).lines).toEqual([
      '확인한 뒤 대상이 바뀌어 실행하지 않았습니다.',
    ]);
  });

  it('승인 카드는 무엇이 영향을 받는지 서버가 알려 준 값으로 말한다', () => {
    const t = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        text: '선택 사진 삭제 작업을 승인하시겠습니까?',
        requestId: 'a',
        target: { project_id: 'p', ids: ['p_' + 'a'.repeat(32), 'p_' + 'b'.repeat(32)] },
        projectPhotoCount: 51,
        projectModelCount: 1,
        recoverable: false,
      },
    ]);
    expect(describeApproval(t.items[0] as ApprovalItem, t)).toEqual([
      '선택한 사진 2장을 삭제합니다 (프로젝트 사진 51장 중).',
      '삭제한 뒤에는 복구할 수 없습니다.',
    ]);
    const project = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        text: 'x',
        requestId: 'a',
        target: { project_id: 'p' },
        projectPhotoCount: 51,
        projectModelCount: 2,
        recoverable: false,
      },
    ]);
    expect(describeApproval(project.items[0] as ApprovalItem, project)[0]).toBe(
      '프로젝트 전체를 삭제합니다. 사진 51장과 모델 2개가 함께 사라집니다.',
    );
  });
});

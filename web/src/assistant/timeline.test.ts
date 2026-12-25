import { describe, expect, it } from 'vitest';
import { describeApproval, describeStep } from './describe';
import {
  answerFor,
  asksForLabel,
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
  it('승인한 설정을 저장한 뒤에는 해당 항목을 연다', () => {
    for (const [tool, target, screen] of [
      ['assign_role', { userId: 'u', role: 'viewer' }, 'settings#project-members'],
      ['set_access', { mode: 'assigned' }, 'settings#project-access'],
      ['patch_project', { name: '검사 준비', targetReviewShare: 0 }, 'settings#pass-targets'],
      ['patch_project', { missRateTarget: null }, 'settings#pass-targets'],
      ['patch_project', { fieldSettings: { fieldAuditPercent: 25 } }, 'settings#pass-targets'],
      ['patch_project', { normalLabel: '양품' }, 'data'],
    ] as const) {
      const pending = foldEvents(emptyTimeline(), [
        {
          type: 'approval',
          tool,
          requestId: 'a',
          text: '작업을 승인하시겠습니까?',
          target: { project_id: 'p', ...target },
        },
        { type: 'decision', text: '승인했습니다.', approved: true, requestId: 'a' },
        call(tool),
      ]);
      const complete = foldEvents(pending, [
        ok(tool, { normalLabel: A.good, missRateTarget: 0.05 }),
      ]);
      expect(steps(complete).at(-1)?.link).toBe(screen);
      const rechecked = foldEvents(emptyTimeline(), [
        {
          type: 'approval',
          tool,
          requestId: 'a',
          text: '승인하시겠습니까?',
          target: { project_id: 'p', ...target },
        },
        { type: 'decision', text: '승인했습니다.', approved: true, requestId: 'a' },
        call('get_project'),
        ok('get_project', { id: 'p' }),
        call(tool),
        ok(tool, { id: 'p' }),
      ]);
      expect(steps(rechecked).at(-1)?.link).toBe(screen);
      const refused = foldEvents(pending, [failed(tool, 412)]);
      expect(steps(refused).at(-1)?.link).toBeNull();
    }
  });

  it('이전 승인에서 변경한 목표를 뒤에 저장한 이름표에 연결하지 않는다', () => {
    const tool = 'patch_project';
    const t = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        tool,
        requestId: 'a',
        text: '승인',
        target: { project_id: 'p', missRateTarget: 0.05 },
      },
      { type: 'decision', text: '승인했습니다.', requestId: 'a', approved: true },
      call(tool),
      ok(tool, { id: 'p' }),
      call('get_project'),
      ok('get_project', { id: 'p' }),
      call(tool),
      ok(tool, { id: 'p', normalLabel: A.good }),
    ]);
    expect(steps(t).map((s) => s.link)).toEqual(['settings#pass-targets', null, 'data']);
  });

  it('저장 공간 부족으로 현재 진행을 읽지 못하면 마지막 진척도를 감추고 조회 복구 때 갱신한다', () => {
    const progress = (result: Record<string, unknown>): ServerEvent => ({
      type: 'progress',
      progressId: 'work',
      text: '상태 조회',
      result: { id: 'work', ...result },
    });
    const running = foldEvents(emptyTimeline(), [
      progress({ state: 'running', epoch: 2, epochs: 5 }),
    ]);
    const paused = foldEvents(running, [progress({ readProblem: 'disk_nearly_full' })]);
    const problem = steps(paused)[0]!;
    expect(problem.progress?.value).toBeNull();
    expect(describeStep(problem, paused).lines.join(' ')).toContain(
      '관리자에게 공간 확보를 요청하십시오.',
    );
    const finished = foldEvents(paused, [progress({ state: 'done', epoch: 5, epochs: 5 })]);
    expect(steps(finished)).toHaveLength(1);
    expect(steps(finished)[0]!.progress?.value).toBe(1);
    expect(describeStep(steps(finished)[0]!, finished).lines.join(' ')).not.toContain('저장 공간');
  });

  it('선택한 사진의 이름표를 함께 바꾼 뒤 사진 목록으로 연결한다', () => {
    const t = foldEvents(emptyTimeline(), [
      call('bulk_move'),
      ok('bulk_move', { items: [{ revision: 2 }] }),
    ]);
    const [step] = steps(t);
    expect(step).toMatchObject({ tool: 'bulk_move', status: 'done', link: 'data' });
    expect(describeStep(step!, t).title).toBe('선택한 사진 이름표 변경');
  });

  it.each(['import_photos', 'get_job'])(
    '%s의 수신 건수와 서버에서 제외한 형식 수를 구별한다',
    (tool) => {
      const receipt = {
        kind: 'import',
        state: 'done',
        added: 2,
        skippedCount: 3,
        unsupportedFormatCount: 1,
      };
      const t = foldEvents(
        emptyTimeline(),
        tool === 'get_job'
          ? [{ type: 'progress', text: '상태 조회', progressId: 'job', result: receipt }]
          : [call(tool), ok(tool, receipt)],
      );
      const described = describeStep(steps(t)[0]!, t);
      expect(described.lines).toContain('가져온 사진 2장 · 가져오지 않은 파일 3개');
      const index = described.lines.findIndex(
        (line) =>
          line.includes('1개') && line.includes('PNG, JPEG, BMP, TIFF, WebP 형식이 아닙니다'),
      );
      expect(index).toBeGreaterThanOrEqual(0);
      expect(described.warningLines).toContain(index);
      expect(described.lines.join(' ')).not.toContain('접수했습니다');
    },
  );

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

  it.each([
    ['search_models', 'search', 'train', '후보 학습 상태'],
    ['start_prelabel', 'prelabel', 'data', '사전 박스 작업 상태'],
  ])('앞선 학습의 화면과 이름을 다른 작업에 붙이지 않는다 (%s)', (tool, kind, link, title) => {
    const start = foldEvents(emptyTimeline(), [
      call('start_training'),
      ok('start_training', { id: 'first', state: 'done' }),
      call(tool),
      ok(tool, { id: 'next', state: 'queued' }),
    ]);
    for (const extra of [{}, { kind }]) {
      const t = foldEvents(start, [
        {
          ...ok('get_job', { id: 'next', state: 'done', ...extra }),
          type: 'progress',
          progressId: 'next',
        },
      ]);
      const step = steps(t).at(-1)!;
      expect(step).toMatchObject({ job: kind, link });
      expect(describeStep(step, t).title).toBe(title);
      expect(runningTrainingJob(t)).toBeNull();
    }
  });

  it.each([
    [-1, 1],
    [0, 0],
    [3, 2],
    [3.5, 4],
    [2, 4.5],
    [null, 5],
  ])('잘못된 회차(%s, %s)에서는 진행률을 표시하지 않는다', (epoch, epochs) => {
    const t = foldEvents(emptyTimeline(), [
      {
        ...ok('get_job', {
          id: 'j',
          kind: 'training',
          state: 'running',
          stage: 'constructor',
          epoch,
          epochs,
        }),
        type: 'progress',
        progressId: 'j',
      },
    ]);
    const step = steps(t)[0]!;
    expect(step.progress?.value).toBeNull();
    expect(describeStep(step, t).lines).toEqual(['진행 중']);
  });

  it('학습 중지는 이 요청으로 접수한 작업과 마지막 진행 기록의 번호가 일치해야 한다', () => {
    const start = { id: 'j1', projectId: 'p', kind: 'training', state: 'queued' };
    const tracking = { ...start, state: 'running' };
    const target = (result: Record<string, unknown>, progressId = 'j1', receipt = start) => {
      const timeline = foldEvents(emptyTimeline(), [
        call('start_training'),
        ok('start_training', receipt),
        { ...ok('get_job', result), type: 'progress', progressId },
      ]);
      return runningTrainingJob(timeline, 'p');
    };
    expect(target(tracking)).toBe('j1');
    expect(target({ ...tracking, id: 'j2' }, 'j2')).toBeNull();
    expect(target(tracking, 'j2')).toBeNull();
    expect(target({ ...tracking, id: 'j2' })).toBeNull();
    expect(target({ ...tracking, projectId: 'other' })).toBeNull();
    expect(target(tracking, 'j1', { ...start, projectId: 'other' })).toBeNull();
    expect(target({ ...tracking, kind: 'search' })).toBeNull();
    expect(target({ ...tracking, kind: 'prelabel' })).toBeNull();
    expect(target({ ...tracking, kind: 'import' })).toBeNull();
    expect(target({ ...tracking, state: 'stopping' })).toBeNull();
    expect(target({ ...tracking, state: undefined })).toBeNull();
    expect(target({ id: 'j1', readProblem: 'disk_nearly_full' })).toBeNull();
    expect(target(tracking, 'j1', { ...start, state: 'done' })).toBeNull();
    const other = 'q~j';
    expect(target({ ...tracking, id: other }, other, { ...start, id: other })).toBeNull();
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

  it('일반 질문에는 이름표 선택지를 접고 이름표를 묻는 경우 바로 보인다', () => {
    expect(asksForLabel('계속 진행하시겠습니까?')).toBe(false);
    expect(asksForLabel(question.text)).toBe(true);
    expect(asksForLabel('어떤 불량 종류입니까?')).toBe(true);
    expect(asksForLabel(A.bad + '에 해당합니까?')).toBe(true);
  });

  it('일반 답변을 객체 속성과 혼동하지 않고 실제 이름표만 별칭으로 보낸다', () => {
    for (const answer of ['constructor', 'toString', '__proto__', '계속']) {
      expect(answerFor({}, answer)).toBe(answer);
      expect(labelName(emptyTimeline(), answer)).toBe(answer);
      expect(answerFor({ [answer]: A.bad }, ' ' + answer + ' ')).toBe(A.bad);
    }
    expect(answerFor({ '점/모서리': A.good, [A.good]: A.bad }, '점/모서리')).toBe(A.good);
  });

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
      '양품 이름표: 정상',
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

  it('토큰 수가 오지 않았거나 0의 출처가 없으면 사용량을 단정하지 않는다', () => {
    const final = { type: 'final', text: '결과를 확인했습니다.' } as const;
    const data = foldEvents(emptyTimeline(), [
      final,
      { ...final, usage: 0 },
      { ...final, usage: 0, usageSource: 'reported' },
      { ...final, usage: 41, usageSource: 'estimated' },
      { ...final, usage: 41 },
      { ...final, usage: -1, usageSource: 'reported' },
      { ...final, usage: Number.NaN },
      { ...final, usage: 55, usageSource: 'missing' },
    ]);
    const missing = { usage: null, usageSource: 'missing' };
    expect(data.items).toMatchObject([
      missing,
      missing,
      { usage: 0, usageSource: 'reported' },
      { usage: 41, usageSource: 'estimated' },
      { usage: 41, usageSource: 'legacy' },
      missing,
      missing,
      missing,
    ]);
  });
  it('최종 답변과 사용 토큰을 보존한다', () => {
    const t = foldEvents(emptyTimeline(), [{ type: 'final', text: '끝났습니다.', usage: 321 }]);
    expect(t.items[0]).toMatchObject({ kind: 'final', usage: 321 });
    expect(t.items[0]).not.toHaveProperty('toolless');
    expect(t.usage).toBe(321);
  });

  it('도구 없이 만든 답과 사내 설치 모델의 실패 코드를 보존한다', () => {
    const t = foldEvents(emptyTimeline(), [
      { type: 'final', text: '설명만 드립니다.', usage: 40, toolless: true },
      {
        type: 'error',
        text: '사내 모델 서버에 연결하지 못했습니다.',
        status: null,
        reason: 'assistant_local_unreachable',
      },
    ]);
    expect(t.items[0]).toMatchObject({ kind: 'final', toolless: true });
    expect(t.items[1]).toMatchObject({
      kind: 'error',
      reason: 'provider',
      code: 'assistant_local_unreachable',
    });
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

  it('양품 이름표 설정과 실제로 등록된 이름표를 구분한다', () => {
    const project = { photoCount: 0, modelCount: 0, normalLabel: A.good };
    for (const registered of [[], [A.bad]]) {
      const step = stepOf([
        call('get_project'),
        ok('get_project', { ...project, labels: registered }),
      ]);
      expect(describeStep(step, labels)).toMatchObject({
        lines: [
          `사진 0장 · 모델 0개 · 이름표 ${registered.length}개`,
          '양품 이름표 설정: 양품 · 등록된 이름표 목록에 없습니다.',
        ],
        warningLines: [1],
      });
    }
    const current = stepOf([
      call('get_project'),
      ok('get_project', { ...project, labels: [A.good] }),
    ]);
    expect(describeStep(current, labels)).toMatchObject({
      lines: ['사진 0장 · 모델 0개 · 이름표 1개', '양품 이름표: 양품'],
      warningLines: [],
    });
  });

  it('이전 요청에서 확인하지 못한 수를 0으로, 모르는 이름표를 미등록으로 표시하지 않는다', () => {
    for (const partial of [
      {},
      { modelCount: -1, labels: [null] },
      { modelCount: 0.5, labels: {} },
    ]) {
      const step = stepOf([
        call('get_project'),
        ok('get_project', { ...partial, photoCount: 5, normalLabel: A.good }),
      ]);
      expect(describeStep(step, labels)).toMatchObject({
        lines: [
          '사진 5장 · 모델 수 미확인 · 이름표 수 미확인',
          '양품 이름표 설정: 양품 · 등록 여부를 확인할 수 없습니다.',
        ],
        warningLines: [0, 1],
      });
    }
  });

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
    expect(describeStep(judged, labels).lines).toEqual(["판정 불합격 · '불량' · 확신도 93.4%"]);
  });

  it.each([
    [0.93, '93%'],
    [0.9986, '99.86%'],
    [1, '100%'],
  ] as const)('확신도 %f를 저장된 정밀도로 알린다', (confidence, display) => {
    const judged = stepOf([
      call('predict'),
      ok('predict', { verdict: 'NG', prediction: A.bad, confidence }),
    ]);
    expect(describeStep(judged, labels).lines).toEqual([
      `판정 불합격 · '불량' · 확신도 ${display}`,
    ]);
  });

  it('학습 진행은 회차와 단계를, 실패는 이유를 사람의 말로 쓴다', () => {
    const polls = foldEvents(emptyTimeline(), [
      call('start_training'),
      ok('start_training', { id: 'j', state: 'queued' }),
      call('get_job'),
      ok('get_job', { id: 'j', state: 'running', stage: 'training', epoch: 2, epochs: 5 }),
    ]);
    expect(describeStep(steps(polls)[1] as StepItem, polls)).toEqual({
      title: '모델 학습 상태',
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

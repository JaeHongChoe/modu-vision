import { describe, expect, it } from 'vitest';
import { announcements } from './announce';
import { describeApproval, describeStep } from './describe';
import { invalidationsFor, screenPath } from './sync';
import { emptyTimeline, foldEvents, toolTitle, type StepItem, type ApprovalItem } from './timeline';
import { inspectionChanges, missingInspection } from './inspectionApproval';
import { call, ok } from './testEvents';
import type { ServerEvent } from './types';

const P = 'a1b2c3d4';
const stepOf = (events: ServerEvent[]) =>
  foldEvents(emptyTimeline(), events).items.find(
    (i): i is StepItem => i.kind === 'step',
  ) as StepItem;
const labels = foldEvents(emptyTimeline(), []);

describe('새 경로의 표시 이름과 진행', () => {
  it.each([
    ['inspect_folder', 'operate/inspect'],
    ['download_model_package', 'result/package'],
    ['describe_model', 'operate/model'],
    ['activate_model', 'operate/model'],
    ['model_results', 'result'],
  ])('%s 작업이 끝나면 %s 화면으로 연결한다', (tool, path) => {
    expect(stepOf([call(tool), ok(tool, {})]).link).toBe(path);
  });

  it('영역 분할·폴더 검사·모델 패키지 도구의 이름이 있다', () => {
    for (const tool of [
      'put_mask',
      'inspect_folder',
      'inspect_uploaded',
      'inspection_status',
      'inspection_results',
      'review_inspection',
      'cancel_inspection',
      'copy_inspection',
      'inspection_csv',
      'download_model_package',
    ])
      expect(toolTitle(tool), tool).not.toBe('서버 작업');
  });

  it('검사 진행은 상태와 처리한 장수, 판정별 수, 확정을 기다리는 재검 수로 말한다', () => {
    const s = stepOf([
      call('inspection_status'),
      ok('inspection_status', {
        id: 'r1',
        state: 'running',
        mode: 'inspection',
        total: 40,
        processed: 12,
        counts: { OK: 9, NG: 1, REVIEW: 2 },
        reviewCount: 2,
      }),
    ]);
    expect(describeStep(s, labels)).toEqual({
      title: '검사 진행 확인',
      lines: ['검사 중 · 40장 중 12장 처리', '합격 9장', '불합격 1장', '확인 대기 2장'],
      warningLines: [3],
    });
    const { lines } = describeStep(s, labels);
    expect(lines.filter((line) => line.startsWith('확인 대기'))).toEqual(['확인 대기 2장']);
    expect(
      lines.slice(1).reduce((total, line) => total + Number(line.match(/(\d+)장$/)?.[1]), 0),
    ).toBe(12);
  });

  it('검사 시작·재검 확정·내려받기·마스크 저장은 한 줄로 말한다', () => {
    expect(
      describeStep(stepOf([call('inspect_folder'), ok('inspect_folder', { id: runId })]), labels)
        .lines,
    ).toEqual([
      '검사 시작 요청을 접수했습니다. 검사 화면에서 처리한 장수와 확인 대기를 확인하십시오.',
    ]);
    expect(
      describeStep(stepOf([call('review_inspection'), ok('review_inspection', {})]), labels).lines,
    ).toEqual(['사진에 대한 의견을 기록했습니다.']);
    expect(
      describeStep(
        stepOf([
          call('review_inspection'),
          ok('review_inspection', { standing: 'REVIEW', secondCheck: 'pending' }),
        ]),
        labels,
      ).lines,
    ).toEqual([
      '합격 판정을 기록했습니다. 두 사람 확인이 끝날 때까지 이 사진은 재검입니다.',
      '지금 판정 · 재검',
    ]);
    expect(
      describeStep(
        stepOf([
          call('download_model_package'),
          ok('download_model_package', { downloadUrl: '/x' }),
        ]),
        labels,
      ).lines[0],
    ).toContain('도우미는 내용을 보지 않습니다');
    expect(describeStep(stepOf([call('put_mask'), ok('put_mask', {})]), labels).lines).toEqual([
      '불량 마스크를 저장했습니다.',
    ]);
  });

  it('검사 중지와 복사는 승인 카드가 무엇이 바뀌는지 말한다', () => {
    const approval = (tool: string) =>
      describeApproval(
        {
          kind: 'approval',
          id: 'a',
          requestId: 'r',
          text: '',
          tool,
          target: {},
          photoCount: null,
          modelCount: null,
          recoverable: null,
          decision: null,
        },
        labels,
      );
    expect(approval('cancel_inspection')[0]).toContain('검사를 중지합니다');
    expect(approval('copy_inspection')[0]).toContain('판정별 폴더로 복사합니다');
  });
});

const runId = '1234567890abcdef'.repeat(2);
it.each([
  'start_watch',
  'watch_control',
  'cancel_inspection',
  'copy_inspection',
  'archive_inspection',
  'delete_inspection',
])('처리한 검사와 보관 상태를 다시 읽고 존재하는 화면으로 연결합니다 (%s)', (tool) => {
  const result = ok(tool, tool === 'copy_inspection' ? { runId } : { id: runId });
  const step = stepOf([call(tool), result]);
  expect(step.link).toBe('operate/inspect');
  expect(screenPath(P, step.link!, step)).toBe(
    '/p/' + P + '/operate/inspect' + (tool === 'delete_inspection' ? '' : '/' + runId),
  );
  for (const event of [
    result,
    {
      type: 'error',
      status: 412,
      reason: 'assistant_operation_changed',
      text: '변경',
      tool,
    } as ServerEvent,
  ]) {
    const keys = invalidationsFor([event], P);
    for (const key of [
      'operations-status',
      'inspection',
      'inspections',
      'inspectionRows',
      'archive',
      'disk',
      'inspectionFolders',
      'decisions',
    ])
      expect(keys).toContainEqual([key, P]);
    expect(keys).toContainEqual(['home']);
  }
});

describe('도우미의 검사 결과와 결정 기록 조회', () => {
  const read = (name: string, result: Record<string, unknown>) => {
    const step = stepOf([call(name), ok(name, result)]);
    return { ...describeStep(step, labels), path: step.link && screenPath(P, step.link, step) };
  };
  const items = Array.from({ length: 100 }, (_, i) => ({ id: i + 1 }));

  it('조건에 맞는 사진 수, 이번에 확인한 장수와 다음 쪽을 구분하고 해당 검사로 연결합니다', () => {
    expect(read('inspection_results', { items, total: 151, nextCursor: 26, runId })).toEqual({
      title: '사진별 검사 결과 확인',
      lines: [
        '조건에 맞는 사진 151장 중 이번에 100장을 확인했습니다.',
        '다음 쪽에 기록이 더 있습니다.',
      ],
      path: '/p/' + P + '/operate/inspect/' + runId,
    });
    const last = read('inspection_results', { items: items.slice(0, 51), runId: '../wrong' });
    expect(last.lines).toEqual(['이번에 검사 결과 51장을 확인했습니다.']);
    expect(last.path).toBe('/p/' + P + '/operate/inspect');
    expect(read('inspection_results', { items, total: 0 }).warningLines).toEqual([0]);
  });

  it.each([
    ['decisions', '결정 기록'],
    ['search_decisions', '검색 결과'],
  ])('%s 조회 건수를 전체로 오인하지 않도록 하고 검색어는 링크에 남기지 않습니다', (tool, name) => {
    const first = read(tool, { items, nextCursor: 'd_11', q: '검사-' });
    expect(first.lines).toEqual([
      `이번에 ${name} 100건을 확인했습니다.`,
      '다음 쪽에 기록이 더 있습니다.',
    ]);
    expect(first.path).toBe('/p/' + P + '/operate/records');
    expect(read(tool, { items: [] }).lines).toEqual([`이번에 ${name} 0건을 확인했습니다.`]);
  });

  it('다음 쪽 유무를 모르면 확인을 안내하고, 조회 수량이 없는 과거 요청은 0으로 읽지 않습니다', () => {
    expect(read('list_inspections', { items, nextOffset: 100 }).lines).toEqual([
      '이번에 검사 기록 100건을 확인했습니다.',
      '다음 쪽에 기록이 더 있는지 확인하십시오.',
    ]);
    for (const tool of [
      'inspection_folders',
      'list_inspections',
      'inspection_results',
      'decisions',
      'search_decisions',
    ]) {
      for (const incomplete of [{}, { items: [null] }])
        expect(read(tool, incomplete)).toMatchObject({
          lines: ['이번에 조회한 수량을 확인할 수 없습니다.'],
          warningLines: [0],
        });
    }
    expect(read('decisions', { downloadUrl: '/x' }).lines[0]).toContain(
      '도우미는 내용을 보지 않습니다',
    );
  });
});

it('처리한 사진 수와 실제 복사한 수가 다르거나 불분명하면 성공으로 안내하지 않습니다', () => {
  const copy = (result: Record<string, unknown>) =>
    describeStep(stepOf([call('copy_inspection'), ok('copy_inspection', result)]), labels);
  expect(copy({ processed: 3, copiedCount: 3 }).lines).toEqual([
    '처리한 사진 3장 중 3장을 판정별 폴더로 복사했습니다.',
  ]);
  expect(copy({ processed: 3, copiedCount: 3, restoredHeld: 2 }).lines[1]).toContain(
    '사진 2장은 합격이나 분류 결과 대신 재검 폴더',
  );
  const partial = copy({ processed: 7, copiedCount: 5 });
  expect(partial.lines[1]).toContain('2장의 사본이 없습니다');
  expect(partial.warningLines).toEqual([1]);
  expect(copy({ processed: 0, copiedCount: 0 }).lines[0]).toContain('처리한 사진이 없어');
  for (const result of [
    {},
    { processed: 4, copiedCount: 4.5 },
    { processed: 3, copiedCount: 4 },
    { copiedCount: 0 },
  ]) {
    expect(copy(result).lines[0]).toContain('복사한 사진 수를 확인할 수 없습니다');
    expect(copy(result).warningLines).toEqual([0]);
  }
});

const tick = (
  state: string,
  processed: number,
  extra: Record<string, unknown> = {},
): ServerEvent => ({
  ...ok('inspection_status', { id: runId, state, total: 5, processed, ...extra }),
  type: 'progress',
  progressId: runId,
});

describe('실제 묶음 검사 진행 사건', () => {
  it('접수·진행·완료까지 한 건으로 묶고 검사 결과로 안내한다', () => {
    const opening = foldEvents(emptyTimeline(), [tick('accepted', 0), tick('running', 2)]);
    const processing = opening.items[0] as StepItem;
    expect(opening.items).toHaveLength(1);
    expect(processing.tool).toBe('inspection_status');
    expect(processing.progress?.value).toBe(0.4);
    expect(describeStep(processing, opening).lines[0]).toBe('검사 중 · 5장 중 2장 처리');
    const t = foldEvents(opening, [
      tick('completed', 5, { counts: { NG: 2, REVIEW: 3 }, reviewCount: 3, trial: true }),
    ]);
    expect(t.items).toHaveLength(1);
    const step = t.items[0] as StepItem;
    expect(step.link).toBe('operate/inspect');
    expect(step.job).toBeNull();
    expect(step.progress?.value).toBe(1);
    expect(step.status).toBe('done');
    const shown = describeStep(step, t);
    expect(shown.title).toBe('검사 진행 확인');
    expect(shown.lines).toEqual(
      expect.arrayContaining(['사진 처리 완료 · 5장 중 5장 처리', '불합격 2장', '확인 대기 3장']),
    );
    expect(shown.lines.join(' ')).toContain('비운영 검사');
    expect(shown.lines.filter((_, i) => shown.warningLines?.includes(i))).toEqual(
      expect.arrayContaining([
        '확인 대기 3장',
        '사람이 판정을 확정하기 전에는 검사가 끝난 것으로 보지 않습니다.',
      ]),
    );
    expect(screenPath(P, 'operate/inspect', step)).toBe('/p/' + P + '/operate/inspect/' + runId);
    expect(screenPath(P, 'operate/inspect', { ...step, result: { id: '../../settings' } })).toBe(
      '/p/' + P + '/operate/inspect',
    );
  });
  it('학습과 검사 번호가 같아도 구분하고 검사 진행 소식으로 검사·현황만 갱신한다', () => {
    const events: ServerEvent[] = [
      call('start_training'),
      ok('start_training', { id: runId, state: 'running' }),
      { ...ok('get_job', { id: runId, state: 'running' }), type: 'progress', progressId: runId },
      tick('running', 1),
      tick('needs_review', 3, { needsReviewCount: 1, reviewCount: 2 }),
    ];
    const t = foldEvents(emptyTimeline(), events);
    expect(t.items).toHaveLength(3);
    const training = t.items[1] as StepItem;
    const inspection = t.items[2] as StepItem;
    expect(training.link).toBe('train');
    expect(inspection.link).toBe('operate/inspect');
    expect(describeStep(inspection, t).lines).toEqual(
      expect.arrayContaining(['재검토 필요 · 5장 중 3장 처리', '재검토 필요 1장', '확인 대기 2장']),
    );
    const keys = invalidationsFor(events.slice(3), P);
    for (const key of ['inspection', 'inspections', 'inspectionRows', 'operations-status'])
      expect(keys).toContainEqual([key, P]);
    expect(keys).not.toContainEqual(['job']);
  });
  it.each([
    ['paused', '일시 정지'],
    ['aborted', '중지됨'],
    ['failed', '실패'],
    ['stopping', '중지하는 중'],
    ['other', '상태 확인 필요'],
  ])('%s 상태도 한국어로 안내한다', (state, label) => {
    const step = stepOf([tick(state, 2)]);
    expect(describeStep(step, labels).lines[0]).toBe(label + ' · 5장 중 2장 처리');
    expect(step.progress?.value).not.toBe(1);
  });
});

describe('사진 처리와 판정 확정', () => {
  const status = (pending: number, extra: Record<string, unknown> = {}) =>
    tick('completed', 5, {
      mode: 'inspection',
      trial: false,
      counts: { NG: 5 - pending, REVIEW: pending },
      reviewCount: pending,
      needsReviewCount: 0,
      ...extra,
    });

  it('같은 검사라도 확정할 수량이 달라질 때만 읽고 검사 기록과 맞지 않는 답변을 그대로 읽지 않는다', () => {
    const waiting = foldEvents(emptyTimeline(), [status(2)]);
    const start = announcements({}, waiting);
    expect(start.messages.join(' ')).toContain('사진 처리 완료 · 5장 중 5장 처리');
    expect(start.messages.join(' ')).toContain('확인 대기 2장');
    expect(start.messages.join(' ')).toContain('사람이 판정을 확정');
    const same = foldEvents(waiting, [status(2)]);
    expect(announcements(start.next, same).messages).toEqual([]);
    const one = foldEvents(same, [status(1)]);
    const changed = announcements(start.next, one);
    expect(changed.messages.join(' ')).toContain('확인 대기 1장');
    const response: ServerEvent = {
      type: 'final',
      text: '추가 확인은 필요하지 않습니다.',
      replyKind: 'read_only',
    };
    const spoken = announcements(changed.next, foldEvents(one, [response])).messages.join(' ');
    expect(spoken).not.toContain(response.text);
    expect(spoken).toContain('확인 대기 1장');
    const done = foldEvents(one, [status(0)]);
    const last = announcements(changed.next, done).messages.join(' ');
    expect(last).toContain('5장 중 5장 처리');
    expect(last).toContain('재검으로 남은 사진이 없습니다.');
    expect(last).not.toContain('확인 대기');
    expect(announcements(announcements(changed.next, done).next, done).messages).toEqual([]);
  });

  it.each([
    ['watch_control', 'running'],
    ['cancel_inspection', 'stopping'],
  ])(
    '제어 응답을 읽을 때 확인 대기도 함께 알리고 검사 완료라고 읽지 않는다 (%s)',
    (tool, state) => {
      const t = foldEvents(emptyTimeline(), [
        call(tool),
        ok(tool, {
          id: runId,
          state,
          mode: 'inspection',
          total: 3,
          processed: 3,
          reviewCount: 2,
          needsReviewCount: 0,
          counts: { REVIEW: 2, NG: 1 },
        }),
      ]);
      const spoken = announcements({}, t).messages.join(' ');
      expect(spoken).toContain('조회 당시');
      expect(spoken).toContain('3장 중 3장 처리');
      expect(spoken).toContain('확인 대기 2장');
      expect(spoken).not.toMatch(/마쳤습니다|완료|재검 2장/);
    },
  );

  it('종류 분류의 사진 수에는 확인 대기를 따로 더해 대조하고 내부 이름표 번호를 노출하지 않는다', () => {
    const sorting = status(1, {
      mode: 'sorting',
      counts: { label_0123456789ab: 3, label_b9876543210a: 1 },
    });
    const t = foldEvents(emptyTimeline(), [sorting]);
    const step = t.items[0] as StepItem;
    const output = describeStep(step, t).lines.join(' ');
    expect(output).toContain('이름표 1 3장');
    expect(output).toContain('이름표 2 1장');
    expect(output).toContain('확인 대기 1장');
    expect(output).not.toMatch(/label_|수량을 확인할 수 없습니다|합격/);
    const named = foldEvents(t, [sorting], {
      가형: 'label_0123456789ab',
      나형: 'label_b9876543210a',
    });
    expect(describeStep(named.items[0] as StepItem, named).lines).toEqual(
      expect.arrayContaining(['가형 3장', '나형 1장']),
    );
  });

  it('사진 처리를 마치지 못한 경우에는 판정을 모두 확정해도 완료로 읽지 않는다', () => {
    const t = foldEvents(emptyTimeline(), [status(0, { processed: 3, counts: { NG: 3 } })]);
    const spoken = announcements({}, t).messages.join(' ');
    expect(spoken).toContain('5장 중 3장 처리');
    expect(spoken).toContain('처리하지 못한 사진 2장');
    expect(spoken).not.toContain('완료');
  });

  it('판정을 다시 검토해야 하는 사진도 확인 대기에 포함한다', () => {
    const t = foldEvents(emptyTimeline(), [
      status(3, { state: 'needs_review', needsReviewCount: 2 }),
    ]);
    const step = t.items[0] as StepItem;
    const lines = describeStep(step, t).lines;
    expect(lines).toContain('확인 대기 3장');
    expect(lines).toContain('재검토 필요 2장');
    expect(lines.join(' ')).toContain('확인 대기에 포함');
    expect(lines.join(' ')).not.toMatch(/완료|확인 대기 5장/);
  });

  it('입력 사진이 없는 검사와 수량을 읽지 못한 검사를 구분한다', () => {
    const empty = foldEvents(emptyTimeline(), [status(0, { total: 0, processed: 0, counts: {} })]);
    const t = announcements({}, empty).messages.join(' ');
    expect(t).toContain('처리한 사진이 없습니다.');
    expect(t).not.toMatch(/0장 중 0장|완료|수량을 확인할 수 없습니다/);
    const missing = foldEvents(emptyTimeline(), [
      status(0, { total: null, processed: null, counts: {} }),
    ]);
    const msg = announcements({}, missing).messages.join(' ');
    expect(msg).toContain('수량을 확인할 수 없습니다.');
    expect(msg).not.toMatch(/처리한 사진이 없습니다|완료/);
  });
  it.each(['paused', 'aborted'])(
    '파일 대기 수가 바뀌면 한 번 더 읽고 미처리 사진과 중복해서 더하지 않는다 (%s)',
    (state) => {
      const read = (queueLength: number) =>
        status(1, { state, processed: 4, counts: { NG: 3, REVIEW: 1 }, queueLength });
      const t = foldEvents(emptyTimeline(), [read(2)]);
      const old = announcements({}, t);
      expect(old.messages.join(' ')).toContain('파일 2개');
      expect(announcements(old.next, foldEvents(t, [read(2)])).messages).toEqual([]);
      const changed = announcements(old.next, foldEvents(t, [read(3)])).messages.join(' ');
      expect(changed).toContain('파일 3개');
      expect(changed).toContain('미처리 사진 1장');
      expect(changed).toContain('더하지 마십시오.');
      expect(changed).toContain('확인 대기 1장');
      expect(changed).not.toMatch(/파일 4개|처리하지 못한 사진 4장|완료/);
    },
  );

  it('대기 파일 수가 불분명하면 확인 대기 수를 보존하고 진행률과 완료 안내를 보류한다', () => {
    for (const queueLength of [null, -1, 1.5, '1', false, 1e20, 0]) {
      const t = foldEvents(emptyTimeline(), [
        status(1, { state: 'running', processed: 4, counts: { NG: 3, REVIEW: 1 }, queueLength }),
      ]);
      const msg = announcements({}, t).messages.join(' ');
      expect(msg, JSON.stringify(queueLength)).toContain('대기 중인 파일 수를 확인할 수 없습니다.');
      expect(msg).toContain('확인 대기 1장');
      expect(msg).not.toContain('파일 0개');
      expect((t.items[0] as StepItem).progress?.value).toBeNull();
    }
    for (const state of ['running', 'completed']) {
      const t = foldEvents(emptyTimeline(), [status(0, { state, queueLength: 3 })]);
      const msg = announcements({}, t).messages.join(' ');
      expect(msg).toContain('파일 3개');
      expect(msg).not.toMatch(/재검으로 남은 사진이 없습니다|처리 완료/);
      expect((t.items[0] as StepItem).progress?.value).toBeNull();
    }
  });

  it('진행 중 여러 검사를 조회하면 다른 검사에 재검 장수를 붙이지 않고 각각의 기록으로 안내한다', () => {
    const second = { ...status(1), progressId: 'd'.repeat(32) };
    second.result = { ...second.result, id: second.progressId };
    const t = foldEvents(emptyTimeline(), [status(2), second]);
    const reply = foldEvents(t, [{ type: 'final', text: '추가 확인은 필요하지 않습니다.' }]);
    const spoken = announcements(announcements({}, t).next, reply).messages.join(' ');
    expect(spoken).toContain('검사별');
    expect(spoken).not.toMatch(/추가 확인은 필요하지 않습니다|[123]장/);
  });
  it('완료 응답의 처리 수량·검토 상태·판정별 수에 근거가 없으면 완료와 100%를 보류한다', () => {
    for (const change of [
      { total: 0, processed: 0, counts: {} },
      { total: null },
      { processed: -1 },
      { total: 0.5, processed: 0.5 },
      { processed: 6 },
      { total: 1e20, processed: 1e20 },
      { reviewCount: undefined },
      { reviewCount: -1 },
      { reviewCount: 6 },
      { reviewCount: 1.2 },
      { reviewCount: '0' },
      { needsReviewCount: -1 },
      { needsReviewCount: 1 },
      { needsReviewCount: '0' },
      { needsReviewCount: undefined },
      { counts: { OK: 5, NG: -1, REVIEW: 1 } },
      { counts: { NG: 3.5, OK: 1.5 } },
      { counts: { NG: 2 } },
      { counts: { OK: 3, REVIEW: 2 } },
      { counts: { constructor: 5 } },
      { counts: null },
      { counts: undefined },
      { mode: 'sorting', counts: { label_0123456789ab: 5 }, reviewCount: 1 },
      { mode: 'missing' },
      { state: 'constructor' },
    ]) {
      const t = foldEvents(emptyTimeline(), [status(0, change)]);
      const text = describeStep(t.items[0] as StepItem, t);
      const shown = text.lines.join(' ');
      expect(shown, JSON.stringify(change)).not.toMatch(
        /완료|재검으로 남은 사진이 없습니다|constructor|-[0-9]장|[0-9]\.[0-9]장/,
      );
      expect(text.warningLines?.length, JSON.stringify(change)).toBeGreaterThan(0);
      expect((t.items[0] as StepItem).progress?.value, JSON.stringify(change)).not.toBe(1);
      expect(announcements({}, t).messages.join(' ')).toContain('검사 기록');
    }
  });
});

describe('검사 승인 전에 확인할 범위', () => {
  const approval: ApprovalItem = {
    kind: 'approval',
    tool: 'inspect_uploaded',
    id: 'a',
    requestId: 'r',
    text: '',
    decision: null,
    photoCount: 160,
    modelCount: 2,
    recoverable: null,
    target: { model_id: 'job_abcdef0001', trial: false, inspectionPhotoCount: 2 },
  };
  it('프로젝트 사진 수와 이번 첨부 장수, 모델과 시험 여부를 번호 없이 구별한다', () => {
    expect(describeApproval(approval, labels)).toEqual([
      '검사할 사진 2장',
      '이름을 확인할 수 없는 모델',
      '현재 운영 모델로 검사합니다.',
    ]);
    const byFolder = {
      ...approval,
      tool: 'inspect_folder',
      target: { model_id: 'job_ocr_1234560001', trial: true, folder: '입력' },
    };
    expect(describeApproval(byFolder, labels)).toEqual([
      '입력 폴더 · 입력',
      '이름을 확인할 수 없는 모델',
      '비운영 검사입니다. 결과는 자동 합격 근거가 되지 않습니다.',
    ]);
  });
  it('사진 수나 모델을 확인할 수 없는 기록은 승인하지 않도록 안내한다', () => {
    for (const target of [
      {},
      { model_id: 'job_12', trial: true },
      { model_id: 'job_12', trial: false, inspectionPhotoCount: -1 },
      { inspectionPhotoCount: 3, trial: true },
      { model_id: 'job_12', inspectionPhotoCount: 2 },
    ]) {
      const item = { ...approval, target };
      expect(inspectionChanges(item)).toBeNull();
      expect(describeApproval(item, labels)).toEqual([missingInspection]);
    }
  });
});

it.each(['review_inspection', 'undo_inspection', 'review_region', 'confirm_line'])(
  '판정 직후와 선행 변경 뒤에 운영의 집계를 새로 읽습니다 (%s)',
  (tool) => {
    const result = ok(tool, { runId, undone: tool === 'confirm_line' });
    const stale: ServerEvent = {
      type: 'error',
      tool,
      reason: 'assistant_decision_changed',
      text: '선행 변경',
      status: 412,
    };
    for (const event of [result, stale]) {
      const keys = invalidationsFor([event], P);
      expect(keys).toContainEqual(['home']);
      for (const name of [
        'decisions',
        'operations-status',
        'review-queue',
        'field',
        'fieldPending',
        'webhook',
        'drift',
        'inspections',
        'inspection',
        'inspectionRows',
        'project',
      ])
        expect(keys).toContainEqual([name, P]);
      expect(keys.some((k) => k[1] === 'other')).toBe(false);
    }
    const step = stepOf([call(tool), result]);
    const line = tool === 'confirm_line';
    expect(step.link).toBe(line ? 'operate/records' : 'operate/inspect');
    expect(screenPath(P, step.link!, step)).toBe(
      '/p/' + P + '/operate/' + (line ? 'records' : 'inspect/' + runId),
    );
    if (line) expect(describeStep(step, labels).lines[0]).toContain('되돌렸습니다');
    if (tool === 'review_region') {
      const saved = describeStep(step, labels).lines.join(' ');
      expect(saved).toContain('사진 전체에 대한 불량 의견');
      expect(saved).toContain('재검');
      expect(saved).toContain('합격 사본');
      expect(saved).toContain('해제해도 합격으로 돌아가지 않습니다');
    }
  },
);

it.each([
  [{ verdict: 'NG', needsReview: false }, '자동 판정(불합격)'],
  [{ verdict: 'OK', needsReview: false }, '자동 판정(합격)'],
  [{ verdict: 'REVIEW', needsReview: false }, '재검 대기'],
  [{ verdict: 'OK', needsReview: true }, '재검토가 필요합니다'],
  [{ verdict: 'NG', needsReview: true }, '재검토가 필요합니다'],
  [{ verdict: 'NG' }, '검사 기록에서 현재 판정을 확인'],
  [{}, '검사 기록에서 현재 판정을 확인'],
  [
    { verdict: 'REVIEW', needsReview: true, recordedAs: 'disagreement' },
    '다른 의견으로 기록했습니다',
  ],
  [
    { verdict: 'REVIEW', needsReview: true, tookBack: 'agreement' },
    '본인이 기록한 동의를 되돌렸습니다',
  ],
  [{ verdict: 'NG', needsReview: false, tookBack: 'opinion' }, '본인이 기록한 의견을 되돌렸습니다'],
] as const)('확정을 되돌린 뒤 응답에 따라 현재 판정을 알립니다 (%j)', (response, expected) => {
  const step = stepOf([call('undo_inspection'), ok('undo_inspection', response)]);
  const text = describeStep(step, labels).lines.join(' ');
  expect(text).toContain(expected);
  if (expected !== '재검 대기') expect(text).not.toContain('재검 대기');
  if (!expected.startsWith('자동')) expect(text).not.toContain('자동 판정');
  if (/^(다른 의견|본인이)/.test(expected)) expect(text).not.toContain('확정을 되돌렸습니다');
});

it.each([
  [
    { needsReview: true, passEnded: true },
    '합격이 끝나 재검으로 바뀌었습니다',
    '이 영역의 판정을 기록했습니다',
  ],
  [{ needsReview: true }, '이 영역의 판정을 기록했습니다', '합격이 끝나'],
  [{ verdict: 'NG' }, '이 영역의 판정을 기록했습니다', '합격이 끝나'],
] as const)('영역을 기록한 뒤 사진의 합격이 끝났는지 구분합니다 (%j)', (result, said, not) => {
  const step = stepOf([call('review_region'), ok('review_region', result)]);
  const text = describeStep(step, labels).lines.join(' ');
  expect(text).toContain(said);
  expect(text).not.toContain(not);
});

it('다른 사람의 라인 판정에 남긴 다른 의견은 되돌렸다고 알리지 않습니다', () => {
  const step = stepOf([
    call('confirm_line'),
    ok('confirm_line', { undone: true, recordedAs: 'disagreement' }),
  ]);
  const text = describeStep(step, labels).lines.join(' ');
  expect(text).toContain('다른 의견으로 기록했습니다');
  expect(text).not.toContain('되돌렸습니다.');
});

it('대기 중인 판정 안내는 확인한 것으로 읽지 않고 다음 행동을 알립니다', () => {
  const approval: ServerEvent = {
    type: 'approval',
    text: '판정을 확인하십시오.',
    requestId: 'd',
    tool: 'confirm_line',
    target: {
      project_id: P,
      decision_id: 'a'.repeat(32),
      recordDigest: 'b'.repeat(64),
      revision: 0,
      verdict: 'NG',
      review: {
        mode: 'line',
        modelId: 'job_abcd',
        recordedAt: '2026-03-01T05:31:02Z',
        photoName: '검사.png',
        revision: 0,
        previous: null,
        initial: 'REVIEW',
        standing: 'REVIEW',
        outcome: { verdict: 'NG', secondCheck: null },
        imageAvailable: true,
        partId: null,
        lineAnswer: 'REVIEW',
      },
    },
  };
  const spoken = announcements({}, foldEvents(emptyTimeline(), [approval]), P).messages.join(' ');
  expect(spoken).toContain('재검 → 불합격');
  expect(spoken).toContain('확인란을 선택하십시오.');
  expect(spoken).not.toContain('확인했습니다.');
  expect(announcements({}, foldEvents(emptyTimeline(), [approval]), 'other').messages).toEqual([]);
});

describe('도우미가 검사를 바꾸면 검사 화면이 다시 읽는다', () => {
  const keys = (events: ServerEvent[]) => invalidationsFor(events, P).map((k) => JSON.stringify(k));
  it('검사 시작·진행·재검 확정·중지는 검사 목록과 행을 다시 읽는다', () => {
    for (const tool of [
      'inspect_folder',
      'inspection_status',
      'review_inspection',
      'cancel_inspection',
    ])
      expect(keys([ok(tool, {})]), tool).toEqual(
        expect.arrayContaining([
          '["inspections","a1b2c3d4"]',
          '["inspection","a1b2c3d4"]',
          '["inspectionRows","a1b2c3d4"]',
        ]),
      );
  });
  it('마스크를 저장하면 사진 목록과 결과를 다시 읽는다', () => {
    expect(keys([ok('put_mask', {})])).toEqual(
      expect.arrayContaining(['["dataset","a1b2c3d4"]', '["results","a1b2c3d4"]']),
    );
  });
});

import { createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { approvalAct, RunTimeline } from './RunTimeline';
import { emptyTimeline, foldEvents, openApproval } from './timeline';
import { approvalPreview } from './approvalPreview';
import { call, failed, ok } from './testEvents';
import { copyResult } from '../messages.inspect';
import { release } from '../messages.release';
import { LastAct, QUESTION_READ_MS } from '../screens/inspection/confirmGate';
import type { RunState, ServerEvent } from './types';

it('승인은 작업과 판정이 모두 같을 때만 같은 일이다', () => {
  const act = (tool: string, target = {}) => approvalAct({ tool, target }, true);
  expect(act('start_training')).not.toBe(act('undo_inspection'));
  expect(act('confirm_line', { verdict: 'NG' })).not.toBe(act('confirm_line', { verdict: 'OK' }));
  expect(act('review_inspection', { decision: 'NG', pid: 1 })).toBe(
    act('review_inspection', { decision: 'NG', pid: 2 }),
  );
  // 같은 되돌리기라도 다른 의견으로 기록되면 다른 일이고, 값의 순서는 상관없다
  expect(act('undo_inspection', { pid: 1, review: { recordedAs: 'undo' } })).not.toBe(
    act('undo_inspection', { pid: 2, review: { recordedAs: 'disagreement' } }),
  );
  expect(act('새 작업', { a: 1, b: { c: 1, d: 2 } })).toBe(
    act('새 작업', { b: { d: 2, c: 1 }, a: 1 }),
  );
  expect(act('새 작업', { a: 1 })).not.toBe(act('새 작업', { a: 2 }));
});

const classTo = (to: string) => ({
  photo_id: 'p_1',
  classChange: { unit: 'photo', photoCount: 1, changes: [{ from: null, to, count: 1 }] },
});
it.each<[string, object, object]>([
  ['watch_control', { jid: 'a', action: 'pause' }, { jid: 'a', action: 'resume' }],
  ['anomaly_auto_ok', { model_id: 'm', enabled: false }, { model_id: 'm', enabled: true }],
  [
    'review_prelabel',
    { photo_id: 'p_1', job_id: 'j', action: 'reject' },
    { photo_id: 'p_1', job_id: 'j', action: 'accept' },
  ],
  ['patch_photo', classTo('불량'), classTo('양품')],
])('%s: 반대되는 두 승인은 같은 자리에서 이어서 받지 않는다', (tool, first, second) => {
  for (const [one, other] of [
    [first, second],
    [second, first],
  ]) {
    let now = 0;
    const last = new LastAct(() => now);
    last.down('touch', 100, 100);
    last.click(1);
    last.acted(approvalAct({ tool, target: one! }, true));
    const next = approvalAct({ tool, target: other! }, true);
    last.down('touch', 100, 100);
    expect(last.refuses(next)).toBe('touch');
    last.shown(true);
    now = QUESTION_READ_MS - 1;
    expect(last.refuses(next)).toBe('touch');
    now = QUESTION_READ_MS;
    expect(last.refuses(next)).toBeNull();
  }
});

it('대상이 같아도 요청한 값이 다르면 다른 승인이다', () => {
  const act = (value: string) =>
    approvalAct(
      { tool: 'start_training', target: {}, writeValues: [{ path: 'body.epochs', value }] },
      true,
    );
  expect(act('10')).not.toBe(act('20'));
  expect(act('10')).toBe(act('10'));
});

it('답변 아래에는 토큰 수를 적지 않는다. 사용량은 관리자가 도우미 설정에서 본다', () => {
  for (const isAdmin of [false, true])
    for (const [usage, usageSource] of [
      [0, 'reported'],
      [0, 'missing'],
      [1280, 'estimated'],
      [1280, 'legacy'],
    ] as const) {
      const events = [{ type: 'final' as const, text: '확인했습니다.', usage, usageSource }];
      const html = render(events, 'done', false, isAdmin);
      expect(html).toContain('확인했습니다.');
      expect(html).not.toMatch(/토큰|1,280/);
    }
});
it('관리자 전용 작업이 거절되면 프로젝트 담당자에게 권한을 요청하라고 하지 않습니다', () => {
  const failed: ServerEvent = { type: 'error', text: '거절했습니다.', status: 403 };
  const html = render([{ ...failed, reason: 'assistant_admin_required' }], 'failed');
  expect(html).toContain('허용되지 않는 작업입니다');
  expect(html).toContain('서버 관리자에게 요청하십시오.');
  expect(html).not.toContain('프로젝트 담당자에게 요청');
  expect(render([failed], 'failed')).toContain('프로젝트 담당자에게 요청');
});

it('이번 버전이 제공하지 않는 라인 기록의 확정은 권한 문제가 아니라 제공하지 않는다고 알린다', () => {
  const html = render(
    [{ type: 'error', text: release.line, status: 403, reason: 'line_not_offered' }],
    'failed',
  );
  expect(html).toContain(release.line);
  expect(html).not.toContain('프로젝트 담당자에게 요청');
});

it('조회 요청에서 변경을 거절하면 권한 문제가 아니라 조회 요청이라고 알린다', () => {
  const failed: ServerEvent = {
    type: 'error',
    text: '거절했습니다.',
    status: 403,
    reason: 'assistant_read_only_request',
  };
  const html = render([failed], 'failed');
  expect(html).toContain('조회 요청이라 바꾸지 않았습니다');
  expect(html).toContain('무엇을 어떻게 바꿀지 새 요청으로 직접 요청하십시오.');
  expect(html).not.toContain('프로젝트 담당자에게 요청');
});

it('읽지 않은 평가가 있어 양품 이름표를 해제하지 못하면 서버가 알린 까닭을 그대로 보인다', () => {
  const text = '모델 ‘분류’(3f9a1c)의 저장된 평가를 읽지 못해 놓친 불량을 확인하지 못했습니다.';
  const html = render(
    [{ type: 'error', text, status: 409, reason: 'assistant_good_label_unread' }],
    'failed',
  );
  expect(html).toContain('양품 이름표 지정을 해제하지 않았습니다');
  expect(html).toContain(text);
  expect(html).toContain('href="/p/demo/data"');
});

it('검사 유형이나 설치 환경이 맞지 않으면 승인 대신 작업할 수 있는 곳을 안내한다', () => {
  for (const [code, line, projects] of [
    ['reading_task', '문자 읽기 프로젝트를 여십시오', true],
    ['reading_engine', '선택한 문자 읽기 모델이 설치되지 않았습니다', false],
    ['reading_training', '문자 읽기 추가 학습 환경이 설치되지 않았습니다', false],
    ['restoration_engine', '사진 복원 학습 환경이 설치되지 않았습니다', false],
    ['restoration_task', '사진 복원 프로젝트', true],
    ['recipe_task', '분류, 불량 위치 검출 또는 불량 영역 분할 프로젝트', true],
    ['recipe_size', '원본 크기를 유지', false],
  ] as const) {
    const html = render(
      [{ type: 'error', text: '작업하지 않았습니다.', status: 422, reason: 'assistant_' + code }],
      'failed',
    );
    expect(html).toContain(line);
    expect(html.includes('href="/"')).toBe(projects);
    expect(html).not.toContain('승인하고 실행');
  }
});

it('프로젝트 삭제 범위나 영구 삭제 여부가 불명확하면 승인하지 못한다', () => {
  const stored = { photos: 100, excluded: 6, models: 2, snapshots: 1, trainingOriginals: 4 };
  const counts = {
    ...stored,
    inspections: 4,
    decisions: 63,
    pending: 1,
    failed: 3,
    secondChecks: 2,
    undecided: 7,
  };
  const view = (removal: unknown, changes: Partial<ServerEvent> = {}, projectName = '정기 점검') =>
    render(
      [
        {
          type: 'approval',
          requestId: 'proposal',
          tool: 'delete_project',
          text: '삭제하시겠습니까?',
          recoverable: false,
          projectPhotoCount: 100,
          projectModelCount: 2,
          target: {
            project_id: 'demo',
            projectName,
            projectCreatedAt: '2026-11-16T05:20:07Z',
            removal,
          },
          ...changes,
        },
      ],
      'approval',
    );
  const warning = '수신처에 전달되지 않는 판정 정정 통보가 1건 있습니다. 판정 번호 inspection-1.';
  const lost = view({ ...counts, correctionMessage: warning });
  expect(lost).toContain(warning);
  const ids = Array.from({ length: 200 }, (_, i) => `inspection-${i + 1}`);
  const many = view({ ...counts, correctionMessage: warning, allCorrectionIds: ids });
  expect(many).toContain('확인된 정정 통보의 판정 번호 전체');
  for (const id of ids) expect(many).toContain(`>${id}<`);
  expect(lost).toContain('data-keeps-panel');
  const unknown = view({
    ...counts,
    secondChecks: null,
    undecided: null,
    correctionMessage: '건수를 확인할 수 없습니다.',
  });
  expect(unknown).toContain('건수를 확인할 수 없습니다.');
  expect(unknown).toContain('data-keeps-panel');
  expect(view({ ...counts, correctionMessage: '' })).not.toContain('data-keeps-panel');
  expect(unknown).not.toContain('이 요청은 승인할 수 없습니다');
  const shown = view(counts);
  for (const line of [
    '프로젝트를 만든 시각 · 2026-11-16 14:20:07',
    '사진 100장과 모델 2개',
    '제외한 사진 6장',
    '원본 파일',
    '저장한 시점 1개',
    '모델 학습 기록에 보관한 원본 4장',
    '검사 4건',
    '시험·보관 포함',
    '결정 기록 63건',
    '전송 대기 1건',
    '실패 3건',
    '두 번째 확인 대기 2건',
    '확정하지 않은 재검 7건',
    '백업',
    '이미 보낸',
    '삭제한 뒤에는 복구할 수 없습니다.',
  ])
    expect(shown).toContain(line);
  expect(shown).not.toContain('이 요청은 승인할 수 없습니다');
  for (const blocked of [
    view(undefined),
    view({}),
    view(null),
    view({ ...counts, excluded: undefined }),
    view({ ...counts, trainingOriginals: undefined }),
    view({ ...counts, failed: 2.1 }),
    view({ ...counts, secondChecks: undefined }),
    view({ ...counts, undecided: undefined }),
    view({ ...counts, pending: -1 }),
    view({ ...counts, decisions: '63' }),
    view(counts, { projectModelCount: null }),
    view(counts, { projectPhotoCount: -1 }),
    view(counts, { recoverable: null }),
    view(counts, {}, ' '),
    view(counts, {}, '부품\u202e12'),
  ]) {
    expect(blocked).toContain('삭제 범위를 확인할 수 없습니다.');
    expect(blocked).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  }
});

it('삭제 전 기록이 바뀌면 운영 현황으로, 삭제 결과가 불분명하면 프로젝트 목록으로 안내한다', () => {
  const view = (reason: string, status: number) =>
    render([{ type: 'error', text: '거절', reason, status, tool: 'delete_project' }], 'failed');
  const changed = view('assistant_removal_changed', 412);
  expect(changed).toContain('프로젝트를 삭제하지 않았습니다');
  expect(changed).toContain('검사·결정 기록');
  expect(changed).toContain('href="/p/demo/operate"');
  expect(view('assistant_removal_unavailable', 422)).toContain('삭제 범위를 확인할 수 없습니다');
  const expired = view('assistant_removal_session_expired', 401);
  expect(expired).toContain('프로젝트를 삭제하지 않았습니다');
  expect(expired).toContain('요청을 시작한 기기의 로그인이 끝나 승인만 기록했습니다');
  expect(expired).toContain('href="/p/demo/operate"');
  expect(view('other', 401)).not.toContain('프로젝트를 삭제하지 않았습니다');
  expect(view('assistant_removal_session_expired', 503)).not.toContain(
    '프로젝트를 삭제하지 않았습니다',
  );
  const lost = view('assistant_removal_unknown', 422);
  expect(lost).toContain('삭제 결과를 확인하지 못했습니다');
  expect(lost).toContain('href="/"');
});

it('삭제한 서버 폴더가 남았거나 정리 결과를 모르면 과거 요청에도 완료 표시를 하지 않는다', () => {
  const view = (more: Record<string, unknown>) =>
    render(
      [
        call('get_project'),
        ok('get_project', { id: 'demo' }),
        call('delete_project'),
        ok('delete_project', { deleted: 'demo', recoverable: false, ...more }),
      ],
      'done',
    );
  expect(view({ complete: true })).toContain('프로젝트를 삭제했습니다.');
  const correctionMessage = '판정 번호 inspection-1 외 2건을 직접 알려 주십시오.';
  for (const complete of [true, false])
    expect(view({ complete, correctionMessage })).toContain(correctionMessage);
  for (const html of [view({ complete: false }), view({ complete: 'true' }), view({})]) {
    expect(html).toContain('tl-status attention');
    expect(html).toContain('정리 확인');
    expect(html).not.toContain('프로젝트를 삭제했습니다.');
    expect(html).not.toContain('href="/p/demo/');
  }
  expect(view({ complete: false })).toContain('파일이 남았습니다');
  expect(view({})).toContain('삭제 결과를 확인하지 못했습니다.');
});

it('사진 재색인 승인에 등록 수와 변경 내역이 모두 맞아야 합니다', () => {
  const counts = {
    registered: 1200,
    unchanged: 1197,
    changed: 1,
    missing: 2,
    added: 3,
    indexed: 1201,
  };
  const view = (reindex: unknown, projectPhotoCount = 1200, projectName = '저장') =>
    render(
      [
        {
          type: 'approval',
          tool: 'reindex_photos',
          text: '재색인하시겠습니까?',
          requestId: 'check',
          projectPhotoCount,
          target: { project_id: 'demo', projectName, reindex },
        },
      ],
      'approval',
      false,
      true,
    );
  const same = {
    registered: 1200,
    unchanged: 1200,
    added: 0,
    changed: 0,
    missing: 0,
    indexed: 1200,
  };
  const unchanged = view(same);
  expect(unchanged).toContain('보관한 원본이 빠졌다면 현재 사진으로 다시 보관합니다.');
  expect(unchanged).not.toContain('이름표와 표시를 다시 확인하십시오.');
  expect(view({ ...same, missing: 1, unchanged: 1199, indexed: 1199 })).toContain(
    '폴더에 없는 사진은 목록에서 빠집니다.',
  );
  expect(view({ ...same, missing: 1200, unchanged: 0, indexed: 0 })).toContain(
    '모든 사진이 목록에서 빠집니다.',
  );
  const html = view(counts);
  for (const text of [
    '현재 1,200장 → 재색인 후 1,201장',
    '유지 1,197장 · 변경 1장 · 추가 3장 · 목록에서 제외 2장',
    '이름표와 표시',
    '백업을 확인하십시오.',
    '이동하거나 이름을 바꾼 파일',
  ])
    expect(html).toContain(text);
  const blocked = /<button[^>]* disabled[^>]*>승인하고 실행/;
  expect(html).not.toMatch(blocked);
  for (const bad of [
    view(undefined),
    view(counts, 0),
    view(counts, 1200, ''),
    view({ ...counts, indexed: 1200 }),
    view({ ...counts, changed: true }),
    view({ ...counts, missing: -1, unchanged: 1200, indexed: 1204 }),
    view({ ...counts, added: 3.5, indexed: 1201.5 }),
  ]) {
    expect(bad).toContain('재색인할 프로젝트와 사진 수를 확인할 수 없습니다.');
    expect(bad).toMatch(blocked);
  }
});

it('원본 대조와 재색인의 실제 수량을 보고 관리자만 사진 원본으로 이동합니다', () => {
  const href = '/admin/storage?project=demo#originals-title';
  const events = [
    call('verify_photos'),
    ok('verify_photos', { verified: 0 }),
    call('reindex_photos'),
    ok('reindex_photos', { indexed: 2010 }),
  ];
  const html = render(events, 'done', false, true);
  expect(html).toContain('사진 0장이 색인과 같습니다.');
  expect(html).toContain('사진 2,010장으로 색인을 다시 만들었습니다.');
  expect(html).toContain(href);
  expect(html).toContain('/p/demo/data');
  expect(render(events, 'done')).not.toContain(href);
  expect(render([call('reindex_photos'), ok('reindex_photos', {})], 'done')).toContain(
    '사진 수가 기록되지 않았습니다.',
  );
  for (const [reason, title] of [
    ['assistant_reindex_changed', '확인한 뒤 사진 폴더나 프로젝트가 바뀌었습니다'],
    ['assistant_reindex_busy', '사진을 사용하는 작업이 진행 중입니다'],
    ['assistant_photo_check_failed', '보관한 원본을 확인할 수 없습니다'],
  ] as const) {
    const error: ServerEvent = {
      type: 'error',
      text: '',
      reason,
      status: reason === 'assistant_reindex_changed' ? 412 : 409,
    };
    expect(render([error], 'failed', false, true)).toContain(title);
    expect(render([error], 'failed', false, true)).toContain(href);
    expect(render([error], 'failed')).not.toContain(href);
  }
});

it('공급자 교체로 중단한 요청을 프로젝트 충돌과 구분합니다', () => {
  const html = render(
    [
      {
        type: 'error',
        text: '연결이 바뀌었습니다.',
        reason: 'assistant_destination_changed',
        status: 412,
      },
    ],
    'failed',
  );
  expect(html).toContain('도우미 연결이 바뀌어 멈췄습니다');
  expect(html).not.toContain('프로젝트가 바뀌었습니다.');
  expect(html).toContain('이미 처리한 단계');
});

it.each(['start_training', 'import_photos', 'search_models', 'start_prelabel'])(
  '작업 접수만으로 완료를 표시하지 않는다 (%s)',
  (tool) => {
    const html = render([call(tool), ok(tool, { id: 'j', state: 'queued' })], 'running');
    expect(html).toContain('class="tl-status accepted">접수됨');
    expect(html).not.toContain('tl-mark done');
    expect(html).toContain('서버가 요청을 접수했습니다.');
  },
);

const stopTarget = (job: unknown, options: Partial<ServerEvent['target']> = {}): ServerEvent => ({
  type: 'approval',
  requestId: 'check',
  tool: 'cancel_job',
  text: '이 작업을 중지하시겠습니까?',
  target: { project_id: 'demo', projectName: '검사', job_id: 'task_1', job, ...options },
});

it.each([
  ['training', '모델 학습', '학습'],
  ['search', '후보 학습', '학습'],
  ['import', '사진 가져오기', '사진과 이름표'],
  ['prelabel', '사전 박스 만들기', '사진과 이름표'],
])(
  '작업 중지 승인에 서버가 확인한 작업 종류와 대기 상태를 번호 없이 표시한다 (%s)',
  (kind, label, screen) => {
    const job = { id: 'task_1', kind, state: 'queued' };
    const html = render([stopTarget(job)], 'approval');
    expect(html).toContain('이 작업을 중지하시겠습니까?');
    expect(html).toContain(label + ' · 대기 중');
    expect(html).not.toContain('task_1');
    expect(html).toContain(
      '승인하면 중지를 요청합니다. ‘' + screen + '’에서 중지 전에 처리한 내용을 확인하십시오.',
    );
    expect(html).not.toContain('‘사진과 이름표’에서 중지 여부를 확인하십시오.');
    expect(html).not.toContain('진행 중인 학습 작업');
    expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    const running = render(
      [stopTarget({ ...job, state: 'running', createdAt: '2026-01-01T12:00:05.000Z' })],
      'approval',
    );
    expect(running).toContain(label + ' · 진행 중');
    expect(running).toContain('접수 시각');
    expect(running).toContain(':00:05');
  },
);

it('서버가 대조하지 않은 작업이나 이미 끝난 작업은 승인할 수 없다', () => {
  const job = { id: 'task_1', kind: 'training', state: 'running' };
  for (const event of [
    stopTarget(undefined),
    stopTarget(null),
    stopTarget({ ...job, id: 'task_2' }),
    stopTarget({ ...job, id: '../a' }, { job_id: '../a' }),
    stopTarget({ ...job, kind: 'comparison' }),
    stopTarget({ ...job, kind: 'constructor' }),
    stopTarget({ ...job, state: 'stopping' }),
    stopTarget({ ...job, state: 'stopped' }),
    stopTarget({ ...job, state: 'done' }),
    stopTarget({ ...job, state: 'failed' }),
    stopTarget({ ...job, createdAt: 'x' }),
    stopTarget(job, { projectName: ' ' }),
    stopTarget(job, { project_id: 'other' }),
    { ...stopTarget(job), requestId: '' },
  ]) {
    const blocked = render([event], 'approval');
    expect(blocked).toContain('이 요청은 승인할 수 없습니다');
    expect(blocked).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(blocked).not.toContain('이 작업을 중지하시겠습니까?');
    expect(blocked).not.toContain('진행 중인 학습 작업');
  }
});

it('작업 중지를 승인하기 전 도우미를 멈춰도 작업이 중지됐다고 말하지 않는다', () => {
  const approval = stopTarget({ id: 'task_1', kind: 'training', state: 'running' });
  const cancelled = render(
    [approval, { type: 'final', text: '도우미 실행을 중단했습니다.' }],
    'cancelled',
  );
  expect(cancelled).toContain('작업 중지 요청을 승인한 기록이 없습니다.');
  expect(cancelled).not.toContain('학습을 중지했습니다.');
});

it('작업 상태 변경과 중지 결과 미확인을 구분하고 대상에 맞는 기록으로 안내한다', () => {
  const error = (reason: string, status = 422): ServerEvent => ({
    type: 'error',
    tool: 'cancel_job',
    status,
    reason,
    text: '확인하십시오.',
  });
  const unverified = render([error('assistant_job_unavailable')], 'failed');
  expect(unverified).toContain('중지할 작업을 확인할 수 없습니다');
  expect(unverified).not.toContain('승인하고 실행');
  const reviewed: ServerEvent[] = [
    stopTarget({ id: 'task_1', kind: 'import', state: 'queued' }),
    { type: 'decision', requestId: 'check', approved: true, text: '승인했습니다.' },
  ];
  const changed = render([...reviewed, error('assistant_job_changed', 412)], 'failed');
  expect(changed).toContain('프로젝트나 작업 상태가 바뀌었습니다');
  expect(changed).toContain('href="/p/demo/data"');
  expect(changed).not.toContain('href="/p/demo/train"');
  const unknown = render([...reviewed, error('assistant_job_unknown')], 'failed');
  expect(unknown).toContain('첫 응답만으로는 중지 요청의 처리 결과를 확인할 수 없습니다');
  expect(unknown).not.toContain('처리하지 않았습니다');
  expect(unknown).toContain('href="/p/demo/data"');
});

it('중지 응답을 받지 못하거나 중지하는 동안에는 승인한 같은 작업의 상태만 다시 확인한다', () => {
  const job = { id: 'task_1', kind: 'import', state: 'queued' };
  const approved: ServerEvent = {
    type: 'decision',
    text: '승인했습니다.',
    requestId: 'check',
    approved: true,
  };
  const events = [stopTarget(job), approved, call('cancel_job')];
  const unknown: ServerEvent = {
    type: 'error',
    status: 422,
    reason: 'assistant_job_unknown',
    text: '확인하십시오.',
    tool: 'cancel_job',
  };
  const action = '작업 상태 다시 확인';
  const check = render([...events, failed('cancel_job', 422), unknown], 'failed');
  expect(check).toContain(action);
  expect(check).toContain('중지 요청은 다시 보내지 않습니다.');
  expect(check).toContain('href="/p/demo/data"');
  expect(
    render(
      [
        ...events,
        failed('cancel_job', 412),
        { ...unknown, status: 412, reason: 'assistant_job_changed' },
      ],
      'failed',
    ),
  ).toContain(action);
  for (const change of [
    [stopTarget(job, { project_id: 'elsewhere' }), approved],
    [stopTarget(job), { ...approved, approved: false }],
    [stopTarget(job)],
    [stopTarget({ ...job, id: 'another' }), approved],
    [stopTarget(job), approved, call('list_photos'), ok('list_photos', {})],
    [],
  ]) {
    expect(render([...change, unknown], 'failed')).not.toContain(action);
  }
  const result = (id: string, state: string) =>
    render(
      [
        ...events,
        ok('cancel_job', { ...job, id, state }),
        { type: 'final', text: '요청했습니다.' },
      ],
      'done',
    );
  expect(result('task_1', 'stopping')).toContain(action);
  expect(result('task_1', 'stopped')).not.toContain(action);
  expect(result('task_2', 'stopping')).not.toContain(action);
});

it('중지 요청을 거절하면 해당 단계와 끝맺음에서 같은 권한 안내를 반복하지 않는다', () => {
  const sent = [call('cancel_job'), failed('cancel_job', 403)];
  expect(render(sent, 'running')).toContain('이 작업은 허용되지 않아 실행하지 않았습니다.');
  const denied = render(
    [...sent, { type: 'error', status: 403, text: '권한이 필요합니다.' }],
    'failed',
  );
  expect(denied).toContain('작업 중지');
  expect(denied).toContain('실패');
  expect(denied).toContain('허용되지 않는 작업입니다');
  expect(denied).toContain('프로젝트 담당자에게 요청하십시오.');
  expect(denied).not.toContain('이 작업은 허용되지 않아 실행하지 않았습니다.');
});

it('중지 응답이 불분명할 때 상태 확인 불가와 요청 실패를 구분한다', () => {
  const reason = 'assistant_job_unknown';
  const sent = [call('cancel_job'), { ...failed('cancel_job', 422), reason }];
  const pending = render(sent, 'running');
  const ending = render(
    [...sent, { type: 'error', text: '확인하십시오.', status: 422, tool: 'cancel_job', reason }],
    'failed',
  );
  for (const html of [pending, ending]) {
    expect(html).toContain('상태 확인 불가');
    expect(html).not.toContain('실패');
    expect(html).not.toContain('요청 내용이 올바르지 않아');
  }
  expect(ending).toContain('중지 요청의 처리 결과를 확인할 수 없습니다');
  const invalid = render([call('cancel_job'), failed('cancel_job', 422)], 'failed');
  expect(invalid).toContain('실패');
  expect(invalid).toContain('요청 내용이 올바르지 않아');
});

const training = (state: string, epoch = 2, epochs = 100): ServerEvent[] => [
  call('start_training'),
  ok('start_training', { id: 'j', kind: 'training', state: 'queued' }),
  {
    ...ok('get_job', { id: 'j', kind: 'training', state, epoch, epochs }),
    type: 'progress',
    progressId: 'j',
  },
];

it.each([
  ['stopping', '중지하는 중'],
  ['stopped', '중지됨'],
  ['failed', '실패'],
])('학습 진행과 답변에 서버가 기록한 상태를 표시한다 (%s)', (state, label) => {
  const html = render(
    [...training(state), { type: 'final', text: '학습을 마쳤습니다.', replyKind: 'requested' }],
    'done',
  );
  expect(html).toContain('>' + label + '<');
  expect(html).not.toContain('tl-mark done');
  expect(html).not.toContain('role="progressbar"');
  expect(html).not.toContain('서버에서 계속 진행됩니다');
  expect(html).toContain('학습 진행 보기');
  expect(html).toContain('<blockquote>학습을 마쳤습니다.</blockquote>');
  expect(html).toContain('작업 기록을 우선');
  expect(html).not.toContain('<p class="tl-reply">학습을 마쳤습니다.');
});

it('대기 중인 학습을 진행 중으로 표시하지 않고 같은 상태를 반복하지 않는다', () => {
  const queued = render(training('queued'), 'running');
  expect(queued).toContain('class="tl-status running">대기 중');
  expect(queued).not.toContain('>진행 중<');
  expect(queued.match(/대기 중/g)).toHaveLength(1);
  const running = render(training('running'), 'running');
  expect(running.match(/진행 중/g)).toHaveLength(1);
  expect(running).toContain('모델 학습 상태');
  expect(running).not.toContain('모델 학습 진행');
  expect(running).toContain('2 / 100회차');
});

it('중지 접수 뒤 단계 조회가 늦어져도 다시 중지를 권하지 않는다', () => {
  const before = render(training('running'), 'running', false, false, 'j');
  expect(before).toContain('학습 중지');
  const html = render(training('running'), 'running', false, false, 'j', true);
  expect(html).toContain('중지하는 중');
  expect(html).toContain('중지 요청을 접수했습니다.');
  expect(html).not.toContain('학습 중지');
  expect(html).not.toContain('서버에서 계속 진행됩니다');
  expect(html).not.toContain('중지됨');
  expect(html).not.toContain('role="progressbar"');
});

it('회차 상한과 마지막 기록을 구분하고 빈 회차를 0회로 해석하지 않는다', () => {
  const html = render(training('done', 9), 'done');
  expect(html).toContain('tl-mark done');
  expect(html).toContain('마지막 진행 보고 9회차 · 최대 100회차');
  expect(html).toContain('결과 보기');
  const stopped = render(training('stopped', 0, 0), 'done');
  expect(stopped).not.toContain('0 / 0');
  expect(stopped).not.toContain('0회차');
  const bad = render(training('constructor', 1, 0), 'done');
  expect(bad).toContain('상태 확인');
  expect(bad).not.toContain('constructor');
  expect(bad).not.toContain('tl-mark done');
});

it('마지막으로 보고한 회차가 학습 곡선에 저장됐다고 단정하지 않는다', () => {
  for (const state of ['stopped', 'failed']) {
    const stopped = render(training(state, 2), 'done');
    expect(stopped).toContain('마지막 진행 보고 2회차 · 최대 100회차');
    expect(stopped).toContain('진행 중에 멈춘 회차는 학습 곡선에 남지 않을 수 있습니다.');
    expect(stopped).not.toContain('마지막 기록');
  }
  const empty = render(training('stopped', 0), 'done');
  expect(empty).toContain('보고된 회차 없음 · 최대 100회차');
  expect(empty).not.toContain('진행 중에 멈춘 회차');
});

function render(
  events: ServerEvent[],
  state: RunState,
  unavailable = false,
  isAdmin = false,
  trainingJob: string | null = null,
  trainingStopRequested = false,
) {
  return renderToStaticMarkup(
    h(
      StaticRouter,
      { location: '/' },
      h(RunTimeline, {
        timeline: foldEvents(emptyTimeline(), events),
        state,
        unavailable,
        project: 'demo',
        projectName: '검사',
        choices: { 양품: 'label_000000000000' },
        isAdmin,
        onAnswer: async () => null,
        onDecide: async () => null,
        onAttach: async () => true,
        onStopTraining: async () => null,
        settingsHref: '/admin/assistant',
        trainingJob,
        trainingStopRequested,
      }),
    ),
  );
}

it('같은 검사의 링크만 합치고 삭제된 검사로 가는 링크는 남기지 않는다', () => {
  const a = 'a'.repeat(32),
    b = 'b'.repeat(32);
  const events = [
    call('inspect_folder'),
    ok('inspect_folder', { id: a }),
    ...[a, b].flatMap((id) => [
      call('inspection_status'),
      ok('inspection_status', {
        id,
        mode: 'inspection',
        state: 'completed',
        total: 1,
        processed: 1,
        reviewCount: 1,
        needsReviewCount: 0,
        counts: { REVIEW: 1 },
      }),
    ]),
  ];
  const html = render(events, 'done');
  const href = (id: string) => 'href="/p/demo/operate/inspect/' + id + '"';
  for (const id of [a, b]) {
    expect(html.split(href(id))).toHaveLength(2);
    expect(html).not.toContain('검사 번호');
  }
  const deleted = (id: unknown) =>
    render([...events, call('delete_inspection'), ok('delete_inspection', { id })], 'done');
  expect(deleted(a)).not.toContain(href(a));
  expect(deleted(a)).toContain(href(b));
  expect(deleted(a)).toContain('href="/p/demo/operate/inspect"');
  expect(deleted(undefined)).not.toContain('href="/p/demo/operate/inspect/');
  expect(deleted('../settings')).not.toContain('href="/p/demo/operate/inspect/');
});

it('최근 7일과 30일을 비교할 때 조회한 기간마다 운영 추이로 가는 링크를 한 개씩 남긴다', () => {
  const events = [7, 30, 30].flatMap((periodDays) => [
    call('operation_trends'),
    ok('operation_trends', {
      periodDays,
      start: periodDays === 7 ? '2026-06-24' : '2026-06-01',
      end: '2026-06-30',
      timeZone: 'UTC',
      preparing: true,
    }),
  ]);
  const html = render(events, 'done');
  for (const period of [7, 30])
    expect(html.split('href="/p/demo/operate/trends?days=' + period + '"')).toHaveLength(2);
});

const snapshotResult = {
  id: '3'.repeat(32),
  mode: 'inspection',
  state: 'completed',
  total: 2,
  processed: 2,
  reviewCount: 0,
  needsReviewCount: 0,
  counts: { NG: 2 },
};
const unsafeReply: ServerEvent = {
  type: 'final',
  text: '추가 확인은 필요하지 않습니다.',
  replyKind: 'read_only',
};

it.each(['start_embeddings', 'cancel_embeddings'])(
  '스마트 라벨 %s의 접수와 완료를 구분한다',
  (tool) => {
    const job = { id: 'f'.repeat(32), state: 'running', total: 280, completed: 0 };
    const view = render(
      [call(tool), ok(tool, job), { ...unsafeReply, replyKind: 'requested' }],
      'done',
    );
    const [steps, answer] = view.split('tl-card final warn');
    expect(steps).toContain('tl-status accepted">접수됨');
    expect(steps).not.toContain('tl-mark done');
    expect(view).not.toContain(job.id);
    expect(steps).toContain('280장 중 0장');
    expect(answer).toContain(
      tool === 'start_embeddings' ? '계산 요청을 접수했습니다' : '중지 요청을 접수했습니다',
    );
    expect(answer).toContain('도우미에게 다시 물어 확인하십시오');
  },
);

it('스마트 라벨의 실패와 중지, 진행 중, 장수 누락을 완료라고 표시하지 않는다', () => {
  const tool = 'embedding_status';
  const job = { id: 'e'.repeat(32), total: 280, completed: 0 };
  for (const [state, text] of [
    ['failed', '실패'],
    ['stopped', '중지됨'],
    ['running', '진행 중'],
    ['done', '상태 확인'],
  ]) {
    const html = render([call(tool), ok(tool, { ...job, state }), unsafeReply], 'done');
    expect(html).toContain('tl-mark attention');
    expect(html).toContain(text);
    expect(html).not.toContain('tl-mark done');
    if (state !== 'done') expect(html).toContain('280장 중 0장');
  }
  const stale = render(
    [call(tool), ok(tool, { ...job, state: 'running', completed: undefined })],
    'done',
  );
  expect(stale).not.toContain('280장 중 0장');
  expect(stale).toContain('tl-mark attention');
  const done = render([call(tool), ok(tool, { ...job, state: 'done', completed: 280 })], 'done');
  expect(done).toContain('tl-mark done');
  expect(done).toContain('280장 중 280장');
});

it.each(['start_watch', 'inspect_folder', 'inspect_uploaded'])(
  '검사 접수로 실행 상태를 단정하지 않는다 (%s)',
  (tool) => {
    const result = { id: snapshotResult.id, trial: tool !== 'start_watch' };
    const events = [call(tool), ok(tool, result)];
    const final: ServerEvent = {
      ...unsafeReply,
      replyKind: 'requested',
      text: '검사가 정상적으로 실행 중입니다. 추가 확인은 필요하지 않습니다.',
    };
    const view = render([...events, final], 'done');
    const [step, answer] = view.split('tl-card final warn');
    expect(step).toContain('tl-status accepted">접수됨');
    expect(step).toContain('tl-mark accepted');
    expect(step).not.toContain('tl-mark done');
    expect(step).toContain('시작 요청을 접수했습니다.');
    expect(step).not.toContain('검사를 시작했습니다.');
    expect(step).toContain('href="/p/demo/operate/inspect/' + result.id + '"');
    if (result.trial) expect(step).toContain('비운영 검사입니다.');
    expect(answer).toContain(tool === 'start_watch' ? '실시간 검사 상태' : '처리한 장수');
    expect(answer).toContain('검사 기록을 우선');
    expect(answer).toContain('<blockquote>' + final.text + '</blockquote>');
    expect(answer).not.toContain('tl-reply">검사가 정상적으로');
    expect(answer).toContain('작업의 접수 여부와 처리 상태');
    expect(render([call(tool)], 'running')).not.toContain('접수됨');
    expect(render([call(tool), failed(tool, 409)], 'failed')).not.toContain('접수됨');
  },
);

it('접수 번호가 없거나 다른 검사만 조회했다면 새 검사의 처리 결과를 단정하지 않는다', () => {
  for (const id of [null, undefined, '', '../wrong']) {
    const missing = render([call('start_watch'), ok('start_watch', { id }), unsafeReply], 'done');
    expect(missing).toContain('접수한 검사를 확인할 수 없습니다.');
    expect(missing).not.toContain('접수됨');
    expect(missing).not.toContain('tl-reply">추가 확인');
    expect(missing).not.toContain('/operate/inspect/');
  }
  const start = [call('start_watch'), ok('start_watch', { id: snapshotResult.id })];
  const other = render(
    [
      ...start,
      call('inspection_status'),
      ok('inspection_status', { ...snapshotResult, id: 'd'.repeat(32) }),
      unsafeReply,
    ],
    'done',
  );
  expect(other).toContain('검사별');
  expect(other).not.toContain('조회할 때는 확인 대기가 없었습니다.');
  const saved = render([...start, call('get_project'), ok('get_project', {}), unsafeReply], 'done');
  expect(saved).not.toContain('tl-reply">추가 확인');
  const checked = render(
    [...start, call('inspection_status'), ok('inspection_status', snapshotResult), unsafeReply],
    'done',
  );
  expect(checked).toContain('조회할 때는 확인 대기가 없었습니다.');
  expect(checked).not.toContain('tl-card final warn');
});

it('조회 당시 재검이 없었던 검사도 나중에 바뀔 수 있음을 알리고 모델 원문보다 검사 기록을 우선한다', () => {
  const view = render(
    [call('inspection_status'), ok('inspection_status', snapshotResult), unsafeReply],
    'done',
  );
  expect(view).toContain('조회 당시');
  expect(view).toContain('재검으로 남은 사진이 없습니다.');
  expect(view).toContain('조회 당시 재검으로 남은 사진이 없습니다.');
  expect(view).toContain('조회할 때는 확인 대기가 없었습니다.');
  expect(view).toContain('검사 기록에서 최신');
  expect(view).toContain('검사 기록을 우선');
  expect(view).toContain('<blockquote>추가 확인은 필요하지 않습니다.</blockquote>');
  expect(view).not.toContain('tl-reply">추가 확인');
  expect(view).not.toContain('tl-card final warn');
});

it.each([
  ['inspection_status', 'running', '대기 중인 파일'],
  ['watch_control', 'paused', '대기 중인 파일'],
  ['cancel_inspection', 'stopping', '대기 중인 파일'],
  ['cancel_inspection', 'aborted', '판정하지 않은 파일'],
  ['inspection_status', 'failed', '판정하지 않은 파일'],
])(
  '재검과 별개로 아직 판정하지 않은 파일을 단계와 답변에 표시한다 (%s, %s)',
  (tool, state, label) => {
    const result = {
      ...snapshotResult,
      state,
      total: 4,
      processed: 4,
      counts: { NG: 2, REVIEW: 2 },
      reviewCount: 2,
      queueLength: 2,
    };
    const view = render([call(tool), ok(tool, result), unsafeReply], 'done');
    const [step, answer] = view.split('tl-card final warn');
    for (const card of [step, answer]) {
      expect(card).toContain(label + ' 2개');
      expect(card).toContain('확인 대기 2장');
    }
    expect(step).toContain('4장 중 4장 처리');
    expect(step).toContain('접수한 사진 4장 중 4장 처리');
    expect(step).not.toContain('6장');
    expect(answer).not.toContain('tl-reply">추가 확인');
    if (state === 'aborted' || state === 'failed') expect(answer).toContain('다시 검사하십시오.');
    else expect(answer).toContain('검사 기록');
  },
);

it('검사 중지 승인 전에 도우미만 멈추면 별도로 확인하도록 안내한다', () => {
  const approval: ServerEvent = {
    type: 'approval',
    requestId: 'q',
    tool: 'cancel_inspection',
    text: '검사를 중지하시겠습니까?',
    target: { project_id: 'demo', inspection: { watch: true } },
  };
  const before = render([approval], 'cancelled');
  const recorded = render(
    [
      approval,
      {
        type: 'final',
        text: '도우미 실행을 중단했습니다. 이미 접수한 작업은 작업 화면에서 확인하십시오.',
      },
    ],
    'cancelled',
  );
  expect(recorded).toBe(before);
  expect(before).toContain('승인 요청이 끝났습니다.');
  expect(before).toContain('검사 중지 요청을 승인한 기록이 없습니다.');
  expect(before).toContain('감시 중지');
  expect(before).not.toContain('검사를 중지했습니다.');
  const approved = render(
    [
      approval,
      { type: 'decision', requestId: 'q', approved: true, text: '승인했습니다.' },
      call('cancel_inspection'),
    ],
    'cancelled',
  );
  expect(approved).not.toContain('검사 중지 요청을 승인한 기록이 없습니다.');
  expect(approved).not.toContain('검사를 중지했습니다.');
  const folder = render(
    [{ ...approval, target: { project_id: 'demo', inspection: { watch: false } } }],
    'cancelled',
  );
  expect(folder).toContain('검사 중지 요청을 승인한 기록이 없습니다.');
  expect(folder).not.toContain('감시 중지');
  expect(render([{ ...approval, tool: 'start_watch' }], 'cancelled')).not.toContain(
    '검사 중지 요청을 승인한 기록이 없습니다.',
  );
});

it('접수 전 파일만 있는 실시간 검사를 빈 검사나 처리 완료로 안내하지 않는다', () => {
  const result = {
    ...snapshotResult,
    state: 'aborted',
    total: 0,
    processed: 0,
    counts: {},
    queueLength: 2,
  };
  const view = render(
    [call('inspection_status'), ok('inspection_status', result), unsafeReply],
    'done',
  );
  expect(view).toContain('판정한 사진 0장');
  expect(view).not.toMatch(/접수한 사진이 없습니다|대상 사진이 없습니다/);
  expect(view).toContain('판정하지 않은 파일 2개');
  expect(view).toContain('다시 검사하십시오.');
  expect(view).not.toMatch(/0장 중 0장|확인 대기 0장|처리 완료|100%/);
});

it.each(['completed', 'aborted', 'failed', 'needs_review'])(
  '미처리와 재검이 함께 남은 경우 두 수량 모두 답변에 남긴다 (%s)',
  (state) => {
    const result = {
      ...snapshotResult,
      state,
      total: 4,
      processed: 3,
      counts: { NG: 2, REVIEW: 1 },
      reviewCount: 1,
    };
    const view = render(
      [call('inspection_status'), ok('inspection_status', result), unsafeReply],
      'done',
    );
    const answer = view.split('tl-card final warn')[1];
    expect(answer).toContain('처리하지 못한 사진 1장');
    expect(answer).toContain('확인 대기 1장');
    expect(answer).toContain('검사 기록');
    expect(answer).not.toContain('tl-reply">추가 확인');
  },
);

it('수량이 없을 때 같은 확인 문구를 반복하지 않는다', () => {
  const view = render(
    [
      call('inspection_status'),
      ok('inspection_status', { ...snapshotResult, total: null, processed: null }),
      unsafeReply,
    ],
    'done',
  );
  expect(view).not.toContain('상태 확인 필요 · 처리한 사진 수 확인 필요');
  expect(view).toContain('검사 수량을 확인할 수 없습니다.');
  expect(view).toContain('검사 기록');
  expect(view).not.toContain('0장');
  expect(view.split('검사 수량을 확인할 수 없습니다.')).toHaveLength(2);
  expect(view).toContain('입력한 사진과 검사 기록을 대조');
  const empty = render(
    [
      call('inspection_status'),
      ok('inspection_status', { ...snapshotResult, total: 0, processed: 0, counts: {} }),
      unsafeReply,
    ],
    'done',
  );
  expect(empty.split('처리한 사진이 없습니다.')).toHaveLength(2);
  expect(empty).toContain('입력 폴더나 첨부 목록');
});

it.each([
  ['inspection_status', 'running', '검사 중'],
  ['inspection_status', 'paused', '일시 정지'],
  ['watch_control', 'running', '검사 중'],
  ['watch_control', 'paused', '일시 정지'],
  ['cancel_inspection', 'stopping', '중지하는 중'],
  ['cancel_inspection', 'aborted', '중지됨'],
])(
  '실시간 검사에 재검이 남으면 조회한 수량과 상태를 보존하고 완료로 안내하지 않는다 (%s, %s)',
  (tool, state, status) => {
    const id = snapshotResult.id;
    const result = ok(tool, { ...snapshotResult, state, counts: { REVIEW: 2 }, reviewCount: 2 });
    const events =
      tool === 'inspection_status'
        ? [{ ...result, type: 'progress' as const, progressId: id }]
        : [call(tool), result];
    const view = render([...events, unsafeReply], 'done');
    expect(view).not.toContain('상태 확인 불가');
    expect(view).not.toContain('tl-status done">완료');
    expect(view).not.toContain('실시간 검사 일시 정지·다시 시작');
    if (state === 'stopping') {
      expect(view).toContain('tl-status attention">중지하는 중');
      expect(view).not.toContain('tl-mark done');
    }
    expect(view).toContain('조회 당시');
    expect(view).toContain(status + ' · 2장 중 2장 처리');
    expect(view).toContain('이름을 확인할 수 없는 검사');
    expect(view).toContain('href="/p/demo/operate/inspect/' + id + '"');
    expect(view).toContain('class="as-warn">확인 대기 2장');
    expect(view).not.toContain('재검 2장');
    expect(view).toContain('조회할 때 확인 대기 2장이 있었습니다.');
    expect(view).toContain('검사 기록을 우선');
    expect(view).toContain('<blockquote>추가 확인은 필요하지 않습니다.</blockquote>');
    expect(view).not.toContain('tl-reply">추가 확인');
    if (state === 'running' || state === 'paused') expect(view).not.toContain('role="progressbar"');
  },
);
it('도우미가 응답을 마치기 전에 연결이 끊기면 진행 중인 검사의 상태를 보장하지 않는다', () => {
  const progress: ServerEvent = {
    ...ok('inspection_status', { ...snapshotResult, state: 'running' }),
    type: 'progress',
    progressId: snapshotResult.id,
  };
  const live = render([progress], 'running');
  expect(live).toContain('role="progressbar"');
  expect(live).toContain('tl-status running');
  for (const status of [
    'cancelled',
    'interrupted',
    'failed',
    'budget',
    'running',
    'done',
  ] as const) {
    const view = render([progress], status, status === 'running' || status === 'done');
    expect(view).toContain('상태 확인 불가');
    expect(view).not.toContain('role="progressbar"');
    expect(view).not.toContain('조회됨');
  }
});
it('조회한 뒤 다른 작업을 마치면 이전 재검 수량이 마지막 작업 안내를 가리지 않는다', () => {
  const view = render(
    [
      call('inspection_status'),
      ok('inspection_status', { ...snapshotResult, reviewCount: 2, counts: { REVIEW: 2 } }),
      call('review_inspection'),
      ok('review_inspection', { runId: snapshotResult.id }),
      { type: 'final', replyKind: 'requested', text: '판정을 기록했습니다.' },
    ],
    'done',
  );
  expect(view).toContain('tl-reply">판정을 기록했습니다.');
  expect(view).not.toContain('조회할 때 확인 대기 2장이 있었습니다.');
});

it('사진 처리가 끝나도 확인 대기나 확인할 수 없는 수량이 있으면 검사 보기를 남기고 완료 표시를 하지 않는다', () => {
  const id = '3'.repeat(32);
  const result = {
    id,
    mode: 'inspection',
    state: 'completed',
    total: 2,
    processed: 2,
    reviewCount: 2,
    needsReviewCount: 0,
    counts: { REVIEW: 2 },
  };
  const view = (change: Record<string, unknown>, live: boolean) => {
    const receipt = ok('inspection_status', { ...result, ...change });
    return render(
      [
        ...(live
          ? [{ ...receipt, type: 'progress' as const, progressId: id }]
          : [call('inspection_status'), receipt]),
        { type: 'final', text: '추가 확인은 필요하지 않습니다.', replyKind: 'read_only' },
      ],
      'done',
    );
  };
  for (const live of [true, false]) {
    const html = view({}, live);
    expect(html).toContain('tl-mark attention');
    expect(html).toContain('tl-status attention">확인 대기');
    expect(html).toContain('사진 처리 완료 · 2장 중 2장 처리');
    expect(html).toContain('class="as-warn">확인 대기 2장');
    expect(html).toContain('href="/p/demo/operate/inspect/' + id + '"');
    expect(html).toContain('tl-card final warn');
    expect(html).toContain('모델 응답 원문');
    expect(html).toContain('<blockquote>추가 확인은 필요하지 않습니다.</blockquote>');
    expect(html).not.toContain('tl-reply">추가 확인');
    if (live) expect(html).toContain('aria-label="사진 처리 진행률"');
    const incomplete = view({ reviewCount: undefined }, live);
    expect(incomplete).toContain('tl-status attention">수량 확인');
    expect(incomplete).not.toMatch(/완료|role="progressbar"|조회됨/);
    const done = view({ counts: { NG: 2 }, reviewCount: 0 }, live);
    expect(done).toContain('tl-mark done');
    expect(done).toContain('재검으로 남은 사진이 없습니다.');
    expect(done).not.toContain('tl-card final warn');
  }
});

it('지난 요청에서 프로젝트가 맞을 때만 파일 단추를 제공합니다', () => {
  const url = '/api/v2/projects/demo/decisions?format=csv&limit=700';
  const events = (downloadUrl: unknown) => [call('decisions'), ok('decisions', { downloadUrl })];
  const ready = render(events(url), 'done');
  expect(ready).toContain('결정 기록 CSV 내려받기');
  expect(ready).toContain('준비됨');
  expect(ready).not.toContain('완료');
  const model = render(
    [
      call('download_model_package'),
      ok('download_model_package', {
        downloadUrl: '/api/v2/projects/demo/models/ab123456/package',
      }),
    ],
    'done',
  );
  expect(model).toContain('이름을 확인할 수 없는 모델');
  expect(model).not.toContain('ab1234');
  expect(model).toContain('패키지 만들기 화면 보기');
  expect(model).toContain('모델 패키지 ZIP 내려받기');
  expect(model).toContain('독립 실행 시 합격 후보는 재검으로 보냅니다.');
  expect(model).not.toContain('완료');
  const incomplete = render([call('inspection_csv'), ok('inspection_csv', {})], 'done');
  expect(incomplete).toContain('파일 확인 불가');
  expect(incomplete).not.toContain('단추를 누르면');
  expect(incomplete).not.toContain('완료');
  expect(ready).toContain('한 쪽에 최대 700건');
  expect(ready).not.toContain(url);
  for (const path of [null, {}, url.replace('demo', 'other'), url + '#x', url + '%0a']) {
    const html = render(events(path), 'done');
    expect(html).toContain('이 프로젝트에서 내려받을 파일을 확인하지 못했습니다.');
    expect(html).not.toContain('결정 기록 CSV 내려받기');
    expect(html).toContain('파일 확인 불가');
    expect(html).not.toContain('준비됨');
    expect(html).not.toContain('완료');
  }
  expect(
    render(
      [
        ...events(url),
        call('delete_project'),
        ok('delete_project', { deleted: 'demo', recoverable: false, complete: true }),
      ],
      'done',
    ),
  ).not.toContain('결정 기록 CSV 내려받기');
});

it('호출 후 결과를 읽지 못하거나 실행이 중단되면 진행 중으로 표시하지 않는다', () => {
  const events = [call('get_project')];
  const active = render(events, 'running');
  expect(active).toContain('tl-mark running');
  expect(active).toContain('진행 중');
  for (const html of [render(events, 'running', true), render(events, 'interrupted')]) {
    expect(html).toContain('상태 확인 불가');
    expect(html).not.toContain('tl-mark running');
    expect(html).not.toContain('tl-status running');
    expect(html).not.toContain('tl-status done');
  }
  const complete = render([call('get_project'), ok('get_project', { photoCount: 5 })], 'done');
  expect(complete).toContain('tl-status done');
  expect(complete).not.toContain('상태 확인 불가');
});

it('질문을 다시 확인하는 동안 답변을 편집할 수 있고 전송은 조회 복구 뒤에만 허용한다', () => {
  const question: ServerEvent[] = [
    { type: 'question', text: '계속 진행하시겠습니까?', requestId: 'answer' },
  ];
  const paused = render(question, 'question', true);
  expect(paused).toContain('답변 보내기');
  expect(paused).toMatch(/<button[^>]*disabled[^>]*>양품/);
  expect(paused).not.toMatch(/<input[^>]*disabled/);
  expect(render(question, 'question')).not.toMatch(/<button[^>]*disabled[^>]*>양품/);
});

it.each(['revision_conflict', 'revision_required'])(
  '%s에 해당하는 안내와 사진 연결을 실패한 단계 아래에 한 번만 표시한다',
  (reason) => {
    const html = render(
      [
        call('list_photos'),
        ok('list_photos', {}),
        call('patch_photo'),
        failed('patch_photo', 409),
        { type: 'error', text: '거절', reason, status: 409 },
      ],
      'failed',
    );
    expect(html).toContain('tl-status failed');
    expect(html).toContain('role="alert"');
    expect(html).toContain('사진 이름표를 변경하지 못했습니다');
    expect(html).not.toContain('현재 상태에서는 이 작업을 실행할 수 없습니다.');
    expect(html.split('href="/p/demo/data"')).toHaveLength(2);
    expect(html.indexOf('href="/p/demo/data"')).toBeGreaterThan(html.indexOf('tl-card ending'));
  },
);

it('공간이 부족한 쓰기 실패는 오류 번호 대신 한 번의 경고로 설명한다', () => {
  const html = render(
    [
      call('patch_photo'),
      failed('patch_photo', 507),
      { type: 'error', text: '실패', reason: 'disk_nearly_full', status: 507 },
    ],
    'failed',
  );
  expect(html).toContain('tl-status failed');
  expect(html.split('role="alert"')).toHaveLength(2);
  expect(html).toContain('공간');
  expect(html).not.toContain('오류 507');
  expect(html).not.toContain('/admin/storage');
  const admin = render(
    [
      call('patch_photo'),
      failed('patch_photo', 507),
      { type: 'error', text: '거절', reason: 'disk_nearly_full', status: 507 },
    ],
    'failed',
    false,
    true,
  );
  expect(admin.split('role="alert"')).toHaveLength(2);
  expect(admin.split('href="/admin/storage?project=demo"')).toHaveLength(2);
  expect(admin).toContain('target="_blank"');
});

it('표본 확인 비율을 줄여도 두 사람 확인이 더 크면 그 비율을 적용한다고 알린다', () => {
  const current = {
    fieldPendingHours: 48,
    fieldAuditPercent: 60,
    goodOnlyStartingMode: 'hold_until_verified',
  };
  const requested = { fieldAuditPercent: 15, goodOnlyStartingMode: 'pass_while_unverified' };
  const target = {
    project_id: 'demo',
    previousSettings: current,
    requestedSettings: requested,
    nextSettings: { ...current, ...requested },
    otherSamplePercent: 37,
    sampleScope: 'anomaly' as const,
  };
  const result = roleChange('field_settings', target);
  expect(result).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const item of [
    '표본 확인 비율 · 60% → 15%',
    '표본 확인 기한 · 48시간 · 현재 설정과 같습니다.',
    '합격 후보를 사람이 확인 (기본) → 불량 검증 없음 · 합격 허용',
    '불량이 합격으로 나갈 수 있습니다',
    // 두 사람 확인은 꺼짐 또는 모든 합격이다. 이전 판이 저장한 37%는 켜짐(100%)으로 읽는다.
    '두 사람 확인 켜짐',
    '100% → 100%',
  ])
    expect(result).toContain(item);
  for (const [sampleScope, description] of [
    ['stored', '저장한 값으로 자동 합격을 결정하지 않습니다.'],
    ['inspection', '이상 영역 검사에서만 씁니다.'],
    ['sorting', '모델과 양품 이름표 설정에 따라 다릅니다.'],
  ] as const) {
    const html = roleChange('field_settings', { ...target, sampleScope });
    expect(html).toContain(description);
    expect(html).not.toContain('불량이 합격으로 나갈 수 있습니다.');
  }
  for (const change of [
    { sampleScope: undefined },
    { sampleScope: 'unknown' as unknown as NonNullable<ServerEvent['target']>['sampleScope'] },
    { previousSettings: {} },
    { requestedSettings: {} },
    { nextSettings: { ...target.nextSettings, fieldPendingHours: 24 } },
    { expectedSettings: { ...current, fieldAuditPercent: 1 } },
    { otherSamplePercent: -1 },
    { otherSamplePercent: undefined },
    { project_id: 'other' },
  ]) {
    const html = roleChange('field_settings', { ...target, ...change });
    expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(html).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
  }
});
it('두 사람 확인 중지와 불합격 표본이 줄어드는 범위를 구분한다', () => {
  const requested = { secondCheckPercent: 0 };
  const target = {
    project_id: 'demo',
    previousSettings: { secondCheckPercent: 81 },
    requestedSettings: requested,
    nextSettings: requested,
    otherSamplePercent: 10,
    waitingChecks: { inspections: 3, labels: 2 },
    checkChange: { unreadable: 1, added: 4, lines: 5 },
  };
  const html = roleChange('review_settings', target);
  for (const item of [
    // 저장된 81%는 켜짐으로 읽는다 (이 판의 두 사람 확인은 꺼짐 또는 모든 합격)
    '두 사람 확인 · 켜짐 → 꺼짐',
    '두 사람 확인을 기다리는 검사 판정 3건은 더 기다리지 않습니다.',
    '사진 이름표 2건은 새 설정에 따라 다시 정합니다.',
    '원본이 없어 화면에서 확인할 수 없는 1건을 포함합니다.',
    '이미 확정한 검사 판정 4건이 새로 두 사람 확인 대상이 됩니다.',
    '라인 기록 5건은 따로 있으며',
    '두 번째 확인을 중지합니다.',
    '표본 확인 비율 10%',
    '100% → 10%',
  ])
    expect(html).toContain(item);
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const waitingChecks of [undefined, {}, { inspections: -1, labels: 0 }]) {
    const unknown = roleChange('review_settings', { ...target, waitingChecks });
    expect(unknown).toContain('기존 판정의 건수를 확인할 수 없습니다.');
    expect(unknown).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  }
  const masked = {
    ...target,
    previousSettings: { ...target.previousSettings, secondCheckBlind: true },
    nextSettings: { ...requested, secondCheckBlind: true },
  };
  expect(roleChange('review_settings', masked)).toContain(
    '첫 확인자의 이름과 의견 표시 안 함 · 현재 설정과 같습니다.',
  );
  const reveal = { ...masked, nextSettings: { ...requested, secondCheckBlind: false } };
  expect(roleChange('review_settings', reveal)).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  const explicit = roleChange('review_settings', {
    ...reveal,
    requestedSettings: reveal.nextSettings,
  });
  expect(explicit).toContain('첫 확인자의 이름과 의견 표시 안 함 → 첫 확인자의 이름과 의견 표시');
  expect(explicit).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  const unchangedRate = roleChange('review_settings', { ...target, otherSamplePercent: 99 });
  expect(unchangedRate).toContain('두 번째 확인을 중지합니다.');
  // 저장된 81%는 켜짐(100%)으로 읽으므로 실제 불합격 표본은 100%에서 99%가 된다.
  expect(unchangedRate).toContain('100% → 99%');
  expect(unchangedRate).not.toContain('낮아질 수 있습니다.');
  expect(roleChange('review_settings', { ...target, otherSamplePercent: 0 })).toMatch(
    /<button[^>]* disabled[^>]*>승인하고 실행/,
  );
  const unchanged = roleChange('review_settings', { ...target, previousSettings: requested });
  expect(unchanged).toContain('현재 설정과 같습니다.');
  expect(unchanged).not.toContain('두 번째 확인이 늘고');
});
it('변화 감지 확인에서 소수와 생략한 항목의 유지, 명시한 완화를 구분한다', () => {
  const previous = {
    reviewRate: 0.22,
    passToFailRate: 0.00001,
    inputRelativeChange: 1.2,
    revision: 7,
  };
  const requested = { reviewRate: 0.001, revision: 7 };
  const next = { ...previous, reviewRate: requested.reviewRate, revision: 8 };
  const target = {
    project_id: 'demo',
    previousSettings: previous,
    requestedSettings: requested,
    nextSettings: next,
    defaultedThresholds: [],
  };
  const html = roleChange('drift_thresholds', target);
  for (const item of [
    '재검률 · 22% → 0.1%',
    '합격 → 불합격 변경률 · 0.001% → 0.001% (현재 값 유지)',
    '사진 특성 변화 · 120% → 120% (현재 값 유지)',
  ])
    expect(html).toContain(item);
  expect(html).not.toContain('기본값 적용');
  expect(html).not.toContain('이전에 경보가 나온 값');
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  const all = { ...requested, passToFailRate: 0.02, inputRelativeChange: 0.25 };
  const wider = roleChange('drift_thresholds', {
    ...target,
    requestedSettings: all,
    nextSettings: { ...all, revision: 8 },
  });
  expect(wider).toContain('합격 → 불합격 변경률 · 0.001% → 2%');
  expect(wider).toContain('사진 특성 변화 · 120% → 25%');
  expect(wider).toContain('이전에 경보가 나온 값');
  expect(wider).not.toContain('현재 값 유지');
  const same = roleChange('drift_thresholds', {
    ...target,
    requestedSettings: { reviewRate: 0.22, revision: 7 },
    nextSettings: previous,
  });
  expect(same).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const change of [
    { defaultedThresholds: ['reviewRate'] },
    { defaultedThresholds: ['passToFailRate', 'passToFailRate'] },
    { defaultedThresholds: undefined },
    { defaultedThresholds: ['invalid'] },
    { previousSettings: { ...previous, reviewRate: NaN } },
    { previousSettings: { ...previous, passToFailRate: 2 } },
    { requestedSettings: { revision: 7 } },
    { requestedSettings: { ...requested, revision: 6 } },
    { requestedSettings: { reviewRate: 0.001 } },
    { requestedSettings: { ...requested, reviewRate: 0.1 } },
    { nextSettings: { ...next, revision: 7 } },
    { nextSettings: { ...next, passToFailRate: 0.02 } },
    { nextSettings: { ...next, inputRelativeChange: 0.25 } },
  ]) {
    expect(roleChange('drift_thresholds', { ...target, ...change })).toMatch(
      /<button[^>]* disabled[^>]*>승인하고 실행/,
    );
  }
});
it('모델을 0개 남기는 것과 자동 정리 끄기를 따로 설명한다', () => {
  const approval = (keepRecentModels?: number | null) => {
    const body = { keepRecentModels };
    return roleChange('set_retention', {
      project_id: 'demo',
      previousSettings: { keepRecentModels: 5 },
      requestedSettings: body,
      nextSettings: body,
    });
  };
  const zero = approval(0);
  expect(zero).toContain('5개 → 0개');
  expect(zero).toContain('다음 학습을 접수하면 보호 대상 외의 완료된 모델을 모두 지웁니다.');
  expect(zero).toContain('보관 전 검사에 쓰인 모델');
  expect(zero).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  expect(approval(null)).toContain('5개 → 자동으로 지우지 않음');
  expect(approval(2)).toContain('정한 수를 넘은 오래된 모델');
  for (const value of [undefined, NaN, -1, 0.5, 1001])
    expect(approval(value)).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
});
it('변화 감지에 저장한 수치를 반올림하지 않고 새 탭에서 열도록 안내한다', () => {
  const html = render(
    [
      call('drift_thresholds'),
      ok('drift_thresholds', {
        reviewRate: 0.001,
        passToFailRate: 0.00001,
        inputRelativeChange: 1.2,
      }),
    ],
    'done',
  );
  for (const line of [
    '저장한 허용 범위',
    '재검률 · 0.1%',
    '합격 → 불합격 변경률 · 0.001%',
    '사진 특성 변화 · 120%',
    '이전 값이 남을 수 있습니다.',
    '새 탭에서 허용 범위를 확인하십시오.',
    'target="_blank"',
    'rel="noopener"',
  ])
    expect(html).toContain(line);
});
it.each([
  ['field_settings', '/p/demo/settings#pass-targets'],
  ['review_settings', '/p/demo/settings#second-check'],
  ['drift_thresholds', '/p/demo/operate/drift'],
  ['set_retention', '/admin/storage?project=demo#retention-title'],
])('%s 적용이나 거절 뒤 현재 프로젝트의 해당 설정으로 돌아간다', (tool, href) => {
  const success = [call(tool), ok(tool, {})];
  expect(render(success, 'done', false, true)).toContain(href);
  if (tool === 'set_retention') expect(render(success, 'done')).not.toContain(href);
  for (const [reason, status, title] of [
    ['assistant_settings_changed', 412, '확인한 프로젝트나 설정이 바뀌었습니다'],
    ['assistant_settings_incomplete', 422, '적용할 설정을 확인할 수 없습니다'],
  ] as const) {
    const event: ServerEvent = {
      type: 'error',
      text: '저장하지 않았습니다.',
      tool,
      reason,
      status,
    };
    const html = render([event], 'failed', false, true);
    expect(html).toContain(title);
    expect(html).toContain(href);
    if (tool === 'set_retention') expect(render([event], 'failed')).not.toContain(href);
  }
});

it('통보 교체와 중지에 주소, 대기 수, 서명 암호와 전송 내역의 처리 방식을 표시한다', () => {
  const previousUrl = 'https://localhost/first';
  const url = 'https://localhost/second';
  const target = { project_id: 'demo', previousUrl, url, pendingCount: 1234, failedCount: 2 };
  const change = (body: ServerEvent['target'], state: RunState = 'approval') =>
    render(
      [
        {
          type: 'approval',
          requestId: 'change',
          text: '통보 주소 변경',
          tool: 'configure',
          target: body,
        },
      ],
      state,
    );
  const active = change(target);
  for (const text of [
    previousUrl,
    url,
    '기존 서명 암호를 유지',
    '전송 대기 1,234건',
    '운영 알림 전송 실패 2건',
    '대기 중인 결정과 시험 통보',
    '최근 전송 시도',
    '운영 알림',
  ])
    expect(active).toContain(text);
  expect(active).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  expect(change(target, 'done')).toContain('기존 서명 암호를 유지');
  const stop = change({ ...target, url: null, pendingCount: 0 });
  expect(stop).toContain('결정 통보 중지');
  expect(stop).toContain('서명 암호를 삭제');
  expect(stop).toContain('전송 대기 0건');
  for (const patch of [
    { project_id: 'other' },
    { pendingCount: undefined },
    { failedCount: -1 },
    { pendingCount: -1 },
    { pendingCount: 1.5 },
    { previousUrl: null },
    { url: undefined },
    { url: 'http://localhost/' },
    { url: 'https://private@localhost/path' },
  ]) {
    const invalid = change({ ...target, ...patch });
    expect(invalid).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(invalid).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
    expect(invalid).not.toContain('localhost');
    expect(invalid).not.toContain('private');
    expect(change({ ...target, ...patch }, 'done')).not.toContain('localhost');
  }
});

it('이전 기록을 먼저 정리해야 하면 프로젝트를 열라고 안내한다', () => {
  const shown = render(
    [{ type: 'error', text: '기록', reason: 'project_open_required', status: 409 }],
    'failed',
  );
  expect(shown).toContain('이전 버전의 기록을 먼저 정리해야 합니다');
  expect(shown).toContain('운영 현황');
});

it.each([
  ['webhook_changed', 412, '전송 대기 내역'],
  ['webhook_missing', 409, '서명 암호'],
  ['webhook_disabled', 409, '이미 꺼져'],
  ['webhook_invalid', 422, 'HTTPS'],
] as const)('%s일 때 역할에 맞는 통보 설정에서 다시 확인한다', (reason, status, description) => {
  const events: ServerEvent[] = [
    { type: 'error', text: '통보 설정을 확인하십시오.', reason, status },
  ];
  const manager = render(events, 'failed');
  expect(manager).toContain('/p/demo/settings#webhook-title');
  expect(manager).toContain(description);
  expect(manager).not.toContain('/admin/line-keys');
  expect(render(events, 'failed', false, true)).toContain(
    '/admin/line-keys?project=demo#webhook-title',
  );
});

const access: ServerEvent['target'] = {
  project_id: 'demo',
  projectName: '검사',
  mode: 'team',
  previousMode: 'team',
  previousDefaultRole: 'viewer',
  defaultRole: 'inspector',
  nextDefaultRole: 'inspector',
  losingAccess: [],
  losingUsers: [],
  gainingUsers: [],
  affectedDefaultUsers: ['가', '나'],
};

const storedPhoto = {
  photoName: '사진-1.png',
  modelId: 'job_abcdef0123',
  revision: 1,
  policyRevision: 'a'.repeat(64),
  mode: 'inspection',
  trial: false,
  watch: false,
  processingFailed: false,
  imageAvailable: true,
  previous: 'NG',
  outcome: { verdict: 'OK', secondCheck: null },
  initial: 'REVIEW',
  initialClass: false,
  needsReview: false,
  inherited: false,
  reviewAfterUndo: false,
};
/** 두 사람 확인을 켠 프로젝트에서 합격을 내는 카드. 서버는 기록한 뒤의 판정을 보내지 않는다. */
const forTwo = { needsTwoPeople: true, outcome: undefined };
const TWO_PEOPLE = '두 사람이 합격으로 확인한 사진만 합격이 됩니다.';
const PASS_MAY_WAIT =
  '다른 사람의 합격이 두 번째 확인을 기다리는 사진이면 불합격 대신 재검이 됩니다.';
/** 카드가 앞으로의 판정을 말하는 표현 */
const forecast = /기록한 뒤|→|확인 대기|때까지/;
const proposal = {
  project_id: 'demo',
  jid: 'd'.repeat(32),
  pid: 2,
  recordDigest: 'b'.repeat(64),
  override: true,
  revision: 1,
  policyRevision: storedPhoto.policyRevision,
  decision: 'OK',
  closureReason: null,
  review: storedPhoto,
};
it('사진과 변경할 판정, 되돌린 결과와 현장 확인 여부를 함께 표시합니다', () => {
  const first = roleChange('review_inspection', proposal);
  for (const text of [
    '합격 의견을 기록합니다.',
    '기록한 뒤 판정 · 불합격 → 합격',
    '사진-1.png',
    '이름을 확인할 수 없는 검사 · 사진 2',
    '이름을 확인할 수 없는 모델',
    '사진과 변경할 판정을 확인했습니다.',
    '사진 전체를 확인한 뒤 합격',
    '/photos/2/image?size=2048',
  ])
    expect(first).toContain(text);
  expect(first).toMatch(/<input[^>]*type="checkbox"[^>]*disabled/);
  expect(first).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  const undo = {
    project_id: proposal.project_id,
    jid: proposal.jid,
    pid: proposal.pid,
    recordDigest: proposal.recordDigest,
    revision: 1,
    policyRevision: proposal.policyRevision,
    review: storedPhoto,
  };
  expect(roleChange('undo_inspection', undo)).toContain('되돌리기 · 불합격 → 재검');
  expect(
    roleChange('undo_inspection', {
      ...undo,
      review: { ...storedPhoto, initial: 'OK', reviewAfterUndo: true },
    }),
  ).toContain('불합격 → 재검토 필요');
  // 다른 사람의 확정: 되돌리기가 아니라 다른 의견으로 기록된다는 것을 승인 전에 보여 준다.
  const disputed = roleChange('undo_inspection', {
    ...undo,
    review: { ...storedPhoto, recordedAs: 'disagreement' },
  });
  expect(disputed).toContain('다른 의견으로 기록 · 불합격 → 재검토 필요');
  expect(disputed).toContain('되돌리기가 아닙니다.');
  expect(disputed).not.toContain('사람의 판정 되돌리기');
  expect(
    roleChange('undo_inspection', { ...undo, review: { ...storedPhoto, recordedAs: 'undo' } }),
  ).toContain('되돌리기 · 불합격 → 재검');
  expect(
    roleChange('undo_inspection', { ...undo, review: { ...storedPhoto, recordedAs: 'other' } }),
  ).toContain('사진과 판정 내용을 대조할 수 없습니다');
  // 두 번째 사람이 본인의 답을 되돌린다: 다른 의견이 아니며, 다른 사람의 판정은 그대로 남는다.
  const own = (review: object) =>
    roleChange('undo_inspection', {
      ...undo,
      review: { ...storedPhoto, recordedAs: 'undo', ...review },
    });
  const agreed = { takesBack: 'agreement', previous: 'OK', initial: 'OK', reviewAfterUndo: true };
  const waitsAgain = own(agreed);
  expect(waitsAgain).toContain('본인의 동의 되돌리기 · 합격 → 재검(두 사람 확인 대기)');
  expect(waitsAgain).toContain('이 사진은 두 번째 확인을 다시 기다립니다.');
  expect(waitsAgain).not.toContain('다른 의견');
  expect(waitsAgain).not.toContain('최초 판정');
  expect(own({ ...agreed, previous: 'NG', initial: 'NG', reviewAfterUndo: false })).toContain(
    '본인의 동의 되돌리기 · 불합격 상태가 유지됩니다.',
  );
  const opinion = { takesBack: 'opinion', previous: null, needsReview: true };
  const settled = own({ ...opinion, initial: 'NG', reviewAfterUndo: false });
  expect(settled).toContain('본인의 의견 되돌리기 · 재검 → 불합격');
  expect(settled).not.toContain('재검으로 남습니다');
  const recheck = own({ ...opinion, initial: 'OK', reviewAfterUndo: true });
  expect(recheck).toContain('본인의 의견 되돌리기 · 재검 상태가 유지됩니다.');
  expect(recheck).toContain('되돌려도 합격으로 돌아가지 않고 재검으로 남습니다.');
  // 카드의 말과 기록될 말이 맞지 않으면 승인할 수 없다.
  for (const wrong of [
    { recordedAs: 'disagreement' },
    { recordedAs: undefined },
    { previous: null },
    { takesBack: 'other' },
    { takesBack: 'opinion' },
    { waitsForSecond: true },
  ])
    expect(own({ ...agreed, ...wrong })).toContain('사진과 판정 내용을 대조할 수 없습니다');
  // 되돌리면 되살아나는 합격이 두 번째 사람을 기다린다: 합격으로 돌아간다고 하지 않는다.
  const waiting = roleChange('undo_inspection', {
    ...undo,
    review: { ...storedPhoto, reviewAfterUndo: true, waitsForSecond: true },
  });
  expect(waiting).toContain('되돌리기 · 불합격 → 재검(두 사람 확인 대기)');
  expect(waiting).toContain('다른 사람이 동의할 때까지 이 사진은 재검입니다.');
  expect(waiting).not.toContain('합격으로 돌아갑니다');
  // 두 사람 확인을 켠 동안의 합격: 문장 하나로 말하고 기록한 뒤의 판정은 말하지 않는다.
  const drawn = roleChange('review_inspection', {
    ...proposal,
    review: { ...storedPhoto, ...forTwo },
  });
  expect(drawn).toContain('합격 의견을 기록합니다.');
  expect(drawn).toContain('지금 판정 · 불합격');
  expect(drawn).toContain(TWO_PEOPLE);
  expect(drawn).toContain('사진 전체를 확인한 뒤 합격');
  expect(drawn).not.toMatch(forecast);
  const against = roleChange('review_inspection', {
    ...proposal,
    review: { ...storedPhoto, ...forTwo, recordedAs: 'disagreement' },
  });
  expect(against).toContain('그 판정에 대한 다른 의견으로 기록합니다.');
  expect(against).toContain(TWO_PEOPLE);
  expect(against).not.toMatch(forecast);
  expect(first).not.toContain(TWO_PEOPLE);
  // 앞선 의견을 볼 수 없는 사람의 불합격: 기록한 뒤의 판정은 그대로 두고 안내 한 줄을 더한다.
  const reject = {
    ...proposal,
    decision: 'NG',
    review: {
      ...storedPhoto,
      previous: null,
      needsReview: true,
      outcome: { verdict: 'NG', secondCheck: null },
      reviewIfPassWaits: true,
    },
  };
  const rejected = roleChange('review_inspection', reject);
  expect(rejected).toContain('기록한 뒤 판정 · 재검토 필요 → 불합격');
  expect(rejected).toContain(PASS_MAY_WAIT);
  expect(
    roleChange('review_inspection', {
      ...reject,
      review: { ...reject.review, reviewIfPassWaits: undefined },
    }),
  ).not.toContain(PASS_MAY_WAIT);
  expect(first).not.toContain(PASS_MAY_WAIT);
  const opposed = roleChange('review_inspection', {
    ...proposal,
    review: { ...storedPhoto, recordedAs: 'disagreement' },
  });
  expect(opposed).toContain('다른 의견으로 기록 · 불합격 → 재검토 필요');
  expect(opposed).toContain('합격으로 확정되지 않습니다.');
  for (const bad of [
    { review: { ...storedPhoto, waitsForSecond: 'yes' } },
    { review: { ...storedPhoto, reviewIfPassWaits: true } },
    { ...reject, review: { ...reject.review, reviewIfPassWaits: false } },
    { review: { ...storedPhoto, ...forTwo }, decision: 'NG' },
    { review: { ...storedPhoto, ...forTwo, needsTwoPeople: 'yes' } },
    { review: { ...storedPhoto, ...forTwo, mode: 'sorting' } },
    // 두 사람이 필요하다는 값과 기록한 뒤의 판정이 함께 오면 어느 쪽도 믿지 않는다.
    { review: { ...storedPhoto, needsTwoPeople: true } },
    { review: { ...storedPhoto, ...forTwo, waitsForSecond: true } },
    { review: { ...storedPhoto, waitsForSecond: true } },
    { review: { ...storedPhoto, outcome: undefined } },
    { review: { ...storedPhoto, outcome: { verdict: 'REVIEW', secondCheck: 'pending' } } },
    {
      review: {
        ...storedPhoto,
        waitsForSecond: true,
        outcome: { verdict: 'OK', secondCheck: 'pending' },
      },
    },
    { review: { ...storedPhoto, recordedAs: 'undo' } },
  ])
    expect(roleChange('review_inspection', { ...proposal, ...bad })).toContain(
      '사진과 판정 내용을 대조할 수 없습니다',
    );
  const sort = roleChange('review_inspection', {
    ...proposal,
    review: { ...storedPhoto, mode: 'sorting', initial: 'OK', initialClass: true },
  });
  expect(sort).toContain('이름표 ‘NG’ → 이름표 ‘OK’');
  expect(sort).not.toContain('불합격 → 합격');
  const failed = {
    ...proposal,
    override: false,
    decision: 'NG',
    closureReason: '기록 오류',
    review: {
      ...storedPhoto,
      processingFailed: true,
      imageAvailable: false,
      previous: null,
      outcome: { verdict: 'NG', secondCheck: null },
    },
  };
  const close = roleChange('review_inspection', failed);
  expect(close).toContain('마감 사유 · 기록 오류');
  expect(close).toContain('현장에서 원본과 변경 내용을 확인했습니다.');
  expect(close).not.toContain('<img');
  for (const invalid of [
    { review: undefined },
    { pid: 2.1 },
    { pid: 0 },
    { jid: '../' },
    { revision: 2 },
    { project_id: 'other' },
    { policyRevision: null },
    { recordDigest: undefined },
    { decision: '양품' },
    { override: false },
    { ...failed, decision: 'OK' },
    { ...failed, closureReason: null },
    { ...failed, override: true },
    { review: { ...storedPhoto, photoName: '\n' } },
    { review: { ...storedPhoto, outcome: undefined } },
    { review: { ...storedPhoto, outcome: { verdict: 'OK', secondCheck: 'later' } } },
  ]) {
    const html = roleChange('review_inspection', { ...proposal, ...invalid });
    expect(html).toContain(
      invalid.project_id === 'other'
        ? '대상 프로젝트를 확인할 수 없습니다'
        : '사진과 판정 내용을 대조할 수 없습니다',
    );
    expect(html).not.toContain('<img');
    expect(html).not.toContain('type="checkbox"');
    expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  }
});

it('판정할 영역의 위치와 현재 확인 상태가 없으면 실행할 수 없습니다', () => {
  const region = {
    count: 9,
    previous: 'confirm',
    inherited: false,
    endsPass: false,
    evidenceHash: 'c'.repeat(64),
    imageSize: [90, 60],
    points: [
      [2, 4],
      [20, 3],
      [21, 8],
      [3, 9],
    ],
  };
  const target = {
    project_id: 'demo',
    pid: 8,
    jid: proposal.jid,
    recordDigest: proposal.recordDigest,
    index: 1,
    evidenceHash: region.evidenceHash,
    decision: 'dismiss',
    review: { ...storedPhoto, region },
  };
  const html = roleChange('review_region', target);
  expect(html).toContain('영역 2 / 9 · 불량으로 확인함 → 해제함');
  expect(html).toContain('해제해도 합격으로 돌아가지 않습니다');
  // 합격인 사진의 영역을 불량으로 확인하면 합격이 끝난다. 불합격이나 재검인 사진은 일반 안내를 보인다.
  const confirmed = (endsPass: unknown) =>
    roleChange('review_region', {
      ...target,
      decision: 'confirm',
      review: { ...storedPhoto, region: { ...region, previous: 'dismiss', endsPass } },
    });
  for (const confirm of [confirmed(true), confirmed(false)]) {
    expect(confirm).toContain('사진 전체에 대한 불량 의견');
    expect(confirm).toContain('재검');
    expect(confirm).toContain('합격 사본');
    expect(confirm).toContain('해제해도 합격으로 돌아가지 않습니다');
  }
  expect(confirmed(true)).toContain('이 사진의 합격이 끝나 재검으로 바뀌고');
  expect(confirmed(false)).not.toContain('합격이 끝나');
  expect(confirmed(undefined)).toContain('사진과 판정 내용을 대조할 수 없습니다');
  expect(html).toContain('사진과 표시된 영역');
  const timeline = foldEvents(emptyTimeline(), [
    { type: 'approval', requestId: 'check', text: '영역', tool: 'review_region', target },
  ]);
  expect(approvalPreview(openApproval(timeline)!, 'demo').verification?.mark).toMatchObject({
    width: 90,
    height: 60,
    points: '2,4 20,3 21,8 3,9',
    title: '영역 2 / 9',
  });
  for (const bad of [
    { count: 1 },
    { evidenceHash: 'd'.repeat(64) },
    { imageSize: [80, 0] },
    { imageSize: [1, 1] },
    {
      points: [
        [1, 1],
        [1, 2],
      ],
    },
    {
      points: [
        [0, 0],
        [1, 1],
        [2, 2],
        [3, 3],
      ],
    },
    { previous: 'dismiss' },
    { endsPass: true },
  ]) {
    expect(
      roleChange('review_region', {
        ...target,
        review: { ...storedPhoto, region: { ...region, ...bad } },
      }),
    ).not.toContain('<img');
  }
});

it('두 사람의 의견이 다른 사진의 카드는 검토 화면의 문장을 함께 적는다', () => {
  const card = (more: Record<string, unknown>) =>
    roleChange('review_inspection', {
      ...proposal,
      decision: 'NG',
      review: {
        ...storedPhoto,
        previous: null,
        needsReview: true,
        outcome: { verdict: 'NG', secondCheck: null },
        ...more,
      },
    });
  const returned = '사람들의 의견이 갈린 사진입니다. 사진을 다시 확인하십시오.';
  const both = '먼저 기록한 의견은 합격, 다른 사람의 의견은 불합격입니다.';
  expect(card({})).not.toContain(returned);
  const inspector = card({ returnedForDisagreement: true });
  expect(inspector).toContain(returned);
  expect(inspector).not.toContain('다른 사람의 의견은');
  const manager = card({
    returnedForDisagreement: true,
    opinions: { standing: 'OK', opinion: 'NG' },
  });
  expect(manager).toContain(returned);
  expect(manager).toContain(both);
  expect(card({ opinions: { standing: 'NG', opinion: null } })).toContain(
    '먼저 기록한 의견은 불합격이며, 다른 의견이 기록되어 있습니다.',
  );
  for (const bad of [
    { returnedForDisagreement: 'yes' },
    { opinions: null },
    { opinions: { standing: 'REVIEW', opinion: 'NG' } },
    { opinions: { standing: 'OK', opinion: '모름' } },
  ])
    expect(card(bad)).toContain('사진과 판정 내용을 대조할 수 없습니다');
});

it('라인 검사 확정과 되돌리기를 구분하고 미보관 사진은 현장 대조를 요구합니다', () => {
  const review = {
    photoName: '재검.png',
    modelId: 'job_abcdef0123',
    revision: 2,
    mode: 'line',
    imageAvailable: true,
    initial: 'REVIEW',
    previous: 'NG',
    standing: 'NG',
    recordedAt: '2026-01-01T00:00:00Z',
    partId: '부품-7',
    lineAnswer: 'REVIEW',
  };
  const id = 'a'.repeat(32);
  const target = {
    review,
    decision_id: id,
    project_id: 'demo',
    recordDigest: proposal.recordDigest,
    revision: 2,
    verdict: null,
  };
  const html = roleChange('confirm_line', target);
  expect(html).toContain('사람의 판정 되돌리기 · 불합격 → 재검');
  expect(html).toContain('/line-decisions/' + id + '/photo');
  // 라인 재검 화면이 말하는 세 가지: 어느 부품인가, 라인에 무엇이라고 답했는가, 그 답은 바뀌지 않는다.
  for (const text of [
    '부품 번호 부품-7',
    '라인에 자동으로 답한 판정 · 재검',
    '장비에 이미 보낸 응답은 바뀌지 않습니다.',
  ])
    expect(html).toContain(text);
  const unknown = roleChange('confirm_line', {
    ...target,
    review: { ...review, partId: null, lineAnswer: null },
  });
  expect(unknown).toContain('부품 번호 기록 없음');
  expect(unknown).toContain('라인에 자동으로 답한 판정 · 기록 없음');
  const disputed = roleChange('confirm_line', {
    ...target,
    review: { ...review, initial: 'OK', recordedAs: 'disagreement' },
  });
  expect(disputed).toContain('다른 의견으로 기록 · 불합격 → 재검');
  expect(disputed).toContain('되돌리기가 아닙니다.');
  expect(disputed).not.toContain('되돌리면 이 사진은 합격으로 돌아갑니다.');
  expect(
    roleChange('confirm_line', {
      ...target,
      verdict: 'NG',
      review: { ...review, previous: null, recordedAs: 'disagreement' },
    }),
  ).toContain('사진과 판정 내용을 대조할 수 없습니다');
  // 다른 사람의 불합격에 합격을 내면 합격이 아니라 다른 의견으로 남는다.
  const opposed = roleChange('confirm_line', {
    ...target,
    verdict: 'OK',
    review: {
      ...review,
      recordedAs: 'disagreement',
      outcome: { verdict: 'REVIEW', secondCheck: null },
    },
  });
  expect(opposed).toContain('다른 의견으로 기록 · 불합격 → 재검');
  expect(opposed).toContain('합격으로 확정되지 않습니다.');
  expect(opposed).not.toContain('불합격 → 합격');
  // 두 번째 사람을 기다리는 합격은 되돌려도, 새로 내도 재검이다.
  const undoneWaiting = roleChange('confirm_line', {
    ...target,
    review: { ...review, initial: 'OK', waitsForSecond: true },
  });
  expect(undoneWaiting).toContain('되돌리기 · 불합격 → 재검(두 사람 확인 대기)');
  expect(undoneWaiting).not.toContain('되돌리면 이 사진은 합격으로 돌아갑니다.');
  const madeWaiting = roleChange('confirm_line', {
    ...target,
    verdict: 'OK',
    review: { ...review, ...forTwo },
  });
  expect(madeWaiting).toContain('합격 의견을 기록합니다.');
  expect(madeWaiting).toContain('지금 판정 · 불합격');
  expect(madeWaiting).toContain(TWO_PEOPLE);
  expect(madeWaiting).not.toMatch(forecast);
  const againstLine = roleChange('confirm_line', {
    ...target,
    verdict: 'OK',
    review: { ...review, ...forTwo, recordedAs: 'disagreement' },
  });
  expect(againstLine).toContain('그 판정에 대한 다른 의견으로 기록합니다.');
  expect(againstLine).toContain(TWO_PEOPLE);
  expect(againstLine).not.toMatch(forecast);
  // 장비가 스스로 합격으로 답한 기록만 예외다. 한 사람이 확인해도 합격 그대로이므로 그렇게 말한다.
  const confirmed = roleChange('confirm_line', {
    ...target,
    verdict: 'OK',
    revision: 0,
    review: {
      ...review,
      revision: 0,
      initial: 'OK',
      standing: 'OK',
      previous: null,
      outcome: { verdict: 'OK', secondCheck: null },
    },
  });
  expect(confirmed).toContain('기록한 뒤에도 합격 상태입니다.');
  expect(confirmed).not.toContain(TWO_PEOPLE);
  const same = roleChange('confirm_line', {
    ...target,
    verdict: 'NG',
    review: {
      ...review,
      initial: 'NG',
      previous: null,
      outcome: { verdict: 'NG', secondCheck: null },
    },
  });
  expect(same).toContain('불합격 의견을 기록합니다.');
  expect(same).toContain('기록한 뒤에도 불합격 상태입니다.');
  expect(same).not.toContain('불합격 → 불합격');
  expect(roleChange('confirm_line', { ...target, review: { ...review, initial: 'NG' } })).toContain(
    '최초 판정인 불합격 상태가 유지됩니다.',
  );
  expect(roleChange('confirm_line', { ...target, review: { ...review, initial: 'OK' } })).toContain(
    '되돌리면 이 사진은 합격으로 돌아갑니다.',
  );
  const next = roleChange('confirm_line', {
    ...target,
    verdict: 'OK',
    review: {
      ...review,
      imageAvailable: false,
      outcome: { verdict: 'OK', secondCheck: null },
    },
  });
  expect(next).toContain('불합격 → 합격');
  // 두 사람 확인은 꺼짐 또는 모든 합격이다(C3). 뽑힐 수도 있다는 상태는 없으므로 승인하지 않는다.
  expect(
    roleChange('confirm_line', {
      ...target,
      verdict: 'OK',
      review: { ...review, outcome: { verdict: 'REVIEW', secondCheck: 'drawn' } },
    }),
  ).toContain('사진과 판정 내용을 대조할 수 없습니다');
  // 처음 불합격으로 답한 기록에 다른 사람이 합격 의견을 내도 부품의 판정은 불합격으로 남습니다.
  const against = roleChange('confirm_line', {
    ...target,
    verdict: 'OK',
    review: {
      ...review,
      photoName: '사진-1.png',
      initial: 'NG',
      lineAnswer: 'NG',
      outcome: { verdict: 'NG', secondCheck: null },
    },
  });
  expect(against).toContain('합격 의견을 기록합니다.');
  expect(against).toContain('기록한 뒤에도 불합격 상태입니다.');
  expect(against).not.toContain('재검');
  // 앞선 의견이 합격이어도 지금 판정은 서버가 보낸 기록의 판정입니다.
  const opinions = roleChange('confirm_line', {
    ...target,
    verdict: 'NG',
    review: {
      ...review,
      previous: 'OK',
      standing: 'REVIEW',
      outcome: { verdict: 'NG', secondCheck: null },
    },
  });
  expect(opinions).toContain('기록한 뒤 판정 · 재검 → 불합격');
  expect(next).toContain('현장에서 같은 부품과 원본을 대조하십시오.');
  expect(next).not.toContain('<img');
  for (const bad of [
    { decision_id: '../a' },
    { verdict: undefined },
    { verdict: 'NG' },
    { revision: 1 },
    { review: { ...review, recordedAt: '금일' } },
    { review: { ...review, standing: undefined } },
    { review: { ...review, partId: undefined } },
    { review: { ...review, lineAnswer: undefined } },
  ])
    expect(roleChange('confirm_line', { ...target, ...bad })).toContain(
      '사진과 판정 내용을 대조할 수 없습니다',
    );
});

it.each(['review_inspection', 'undo_inspection', 'review_region', 'confirm_line'])(
  '%s 의 선행 변경은 최신 판정으로 안내합니다',
  (tool) => {
    const html = render(
      [
        call(tool),
        failed(tool, 412),
        { type: 'error', text: '바뀜', reason: 'assistant_decision_changed', status: 412, tool },
      ],
      'failed',
    );
    expect(html).toContain('최신 기록을 확인한 뒤 다시 요청하십시오.');
    expect(html).toContain(
      'href="/p/demo/operate/' + (tool === 'confirm_line' ? 'records' : 'inspect') + '"',
    );
    expect(html).not.toContain('이름표');
    expect(html).not.toContain('프로젝트가 바뀌었습니다');
  },
);

const watchApproval = {
  project_id: 'demo',
  folder: '새 입력',
  model_id: 'job_1234567890',
  publication: 'marker' as const,
  inputRevision: 'c'.repeat(64),
  quietSeconds: 1.25,
  maxAttempts: 4,
  expectedIntervalSeconds: 300,
  temporaryPattern: '*.tmp*',
  copyTo: '분류',
  outputName: '출하 확인',
  outputRevision: 'd'.repeat(64),
};

it('실시간 검사 시작 전에 등록 폴더 두 곳과 도착 방식, 대기·재시도 설정을 확인합니다', () => {
  const html = roleChange('start_watch', watchApproval);
  for (const text of [
    '입력 폴더 · 새 입력',
    '이름을 확인할 수 없는 모델',
    '판정별 복사 폴더 · 출하 확인 (등록 이름 분류)',
    '완료 표시',
    '1.25초',
    '4회 시도',
    '*.tmp*',
    '예상 사진 간격 · 300초',
    '하위 폴더',
  ])
    expect(html).toContain(text);
  expect(html).not.toContain(watchApproval.inputRevision);
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const change of [
    { inputRevision: '' },
    { outputRevision: undefined },
    { copyTo: undefined },
    { folder: ' ' },
    { maxAttempts: 4.5 },
    { quietSeconds: Number.NaN },
    { temporaryPattern: '' },
    { expectedIntervalSeconds: 0 },
    { expectedIntervalSeconds: undefined },
    { defaultIntervalSeconds: 75 },
    { expectedIntervalSeconds: undefined, defaultIntervalSeconds: 0 },
    { model_id: '' },
    { publication: undefined },
  ]) {
    const blocked = roleChange('start_watch', { ...watchApproval, ...change });
    expect(blocked).toContain('검사 대상과 작업 내용을 대조할 수 없습니다');
    expect(blocked).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(blocked).not.toContain('출하 확인');
  }
  const fallback = roleChange('start_watch', { ...watchApproval, outputName: undefined });
  expect(fallback).toContain('복사 대상 · 분류 · 판정별 복사 폴더');
  expect(fallback).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  const bare = roleChange('start_watch', {
    ...watchApproval,
    publication: 'settled',
    copyTo: undefined,
    outputRevision: undefined,
    outputName: undefined,
    expectedIntervalSeconds: undefined,
    defaultIntervalSeconds: 375,
  });
  expect(bare).toContain('결과를 복사하지 않음');
  expect(bare).toContain('예상 사진 간격 · 서버 기본값');
  expect(bare).toContain('서버 기본값 375초');
  expect(bare).toContain('‘이름 바꾸기’ 또는 ‘완료 표시’');
  expect(bare).not.toContain('아래 두 방식');
  const folder = {
    project_id: 'demo',
    folder: '한 번',
    model_id: watchApproval.model_id,
    trial: true,
    bundleId: '부품 모음',
  };
  expect(roleChange('inspect_folder', folder)).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  const once = roleChange('inspect_folder', {
    ...folder,
    inputRevision: watchApproval.inputRevision,
  });
  expect(once).toContain('묶음 번호 · 부품 모음');
  expect(once).toContain('비운영 검사');
});

const watched = {
  project_id: 'demo',
  jid: 'a'.repeat(32),
  inspection: {
    modelId: 'job_7654321',
    policyRevision: 'e'.repeat(64),
    displayName: '실시간 검사 · 새 입력 · 2026-11-16 05:20',
    folder: '새 입력',
    createdAt: '2026-11-16T05:20:00Z',
    state: 'running',
    archived: false,
    trial: false,
    watch: true,
    copyTo: '분류',
  },
};
it('일시 정지와 다시 시작, 중지할 검사와 변경 결과가 다릅니다', () => {
  const pause = roleChange('watch_control', { ...watched, action: 'pause' });
  expect(pause).toContain('실시간 검사 · 새 입력');
  expect(pause).toContain('시작 시각 · 2026-11-16 14:20:00');
  expect(pause).not.toContain('05:20');
  const older = roleChange('watch_control', {
    ...watched,
    action: 'pause',
    inspection: { ...watched.inspection, createdAt: null },
  });
  expect(older).toContain('시작 시각 미확인');
  expect(older).not.toContain('aaaaaa');
  expect(pause).toContain('실시간 검사를 일시 정지합니다.');
  expect(pause).not.toContain('765432');
  const paused = { ...watched, inspection: { ...watched.inspection, state: 'paused' } };
  const resume = roleChange('watch_control', { ...paused, action: 'resume' });
  const failed = roleChange('watch_control', {
    ...watched,
    action: 'resume',
    inspection: {
      ...watched.inspection,
      state: 'failed',
      stopReason: '입력 폴더를 열 수 없습니다.',
    },
  });
  expect(failed).toContain('중지 사유 · 입력 폴더를 열 수 없습니다.');
  expect(resume).toContain('실시간 검사를 다시 시작합니다.');
  expect(resume).not.toContain('실시간 검사를 일시 정지합니다.');
  expect(roleChange('cancel_inspection', paused)).toContain('같은 검사를 다시 시작할 수 없습니다');
  for (const target of [
    { ...watched, action: 'resume' },
    { ...paused, action: 'pause' },
    { ...watched, action: 'stop' },
    { ...watched, action: 'pause', inspection: { ...watched.inspection, createdAt: '잘못된 값' } },
    { ...watched, action: 'pause', inspection: { ...watched.inspection, folder: null } },
    { ...watched, action: 'pause', inspection: { ...watched.inspection, watch: false } },
  ])
    expect(roleChange('watch_control', target)).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
});

it('복사·보관·삭제할 검사 수량과 영향을 확인하며 대상이나 수량이 불분명하면 중단합니다', () => {
  const inspection = {
    ...watched.inspection,
    state: 'aborted',
    total: 17,
    processed: 12,
    reviewCount: 2,
    needsReviewCount: 0,
    decisions: 6,
    regionDecisions: 9,
  };
  const target = { ...watched, inspection };
  const destination = {
    ...target,
    folder: '등록',
    outputName: '사본',
    outputRevision: 'a'.repeat(64),
  };
  const deletion = (count: number) =>
    render(
      [
        {
          type: 'approval',
          requestId: 'remove',
          text: '삭제',
          tool: 'delete_inspection',
          recoverable: false,
          target: { ...target, inspection: { ...inspection, archived: true, total: count } },
        },
      ],
      'approval',
    );
  for (const html of [
    roleChange('archive_inspection', target),
    roleChange('copy_inspection', destination),
    deletion(17),
  ]) {
    expect(html).not.toMatch(/aaaaaa|검사 번호/);
    expect(html).toContain('전체 17장 중 12장 처리 · 미처리 5장');
    expect(html).toContain('확인 대기 2장');
    expect(html).toContain('판정 이력 · 사진 6건 · 영역 9건');
    expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  }
  expect(roleChange('copy_inspection', destination)).toContain(
    '판정별 복사 폴더 · 사본 (등록 이름 등록)',
  );
  const left = roleChange('copy_inspection', {
    ...destination,
    inspection: { ...inspection, needsReviewCount: 1, undecidableReviewCount: 1 },
  });
  expect(left).toContain(copyResult.leavesOut(1));
  expect(left).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  expect(roleChange('archive_inspection', target)).toContain('보관한 검사는 계속 볼 수 있습니다');
  expect(roleChange('archive_inspection', target)).toContain('운영 모델은 계속 보호합니다');
  expect(deletion(17)).toContain('검사 요약과 변경 이력은 남습니다');
  expect(deletion(17)).toContain('결정 기록과 판정별 사본도 남습니다.');
  expect(deletion(17)).toContain('사진을 열거나 재검할 수 없습니다.');
  expect(deletion(17)).toContain('삭제한 뒤에는 복구할 수 없습니다.');
  for (const invalid of [
    deletion(10),
    roleChange('delete_inspection', target),
    roleChange('archive_inspection', watched),
    roleChange('copy_inspection', target),
    roleChange('copy_inspection', {
      ...destination,
      inspection: { ...inspection, needsReviewCount: 1 },
    }),
    roleChange('copy_inspection', {
      ...destination,
      inspection: { ...inspection, regionDecisions: undefined },
    }),
  ])
    expect(invalid).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
});

it('일부 사진만 복사했으면 수량과 해당 검사로 안내하고 이전 답변도 구별합니다', () => {
  const runId = 'a'.repeat(32);
  const events = [
    call('copy_inspection'),
    ok('copy_inspection', { runId, processed: 6, copiedCount: 5 }),
  ];
  const html = render(
    [
      ...events,
      { type: 'error', text: '수량 확인', reason: 'assistant_copy_incomplete', status: 409 },
    ],
    'failed',
  );
  expect(html).toContain('tl-mark attention');
  expect(html).toContain('tl-status attention">수량 확인');
  expect(html).not.toContain('tl-status done');
  expect(html).not.toContain('tl-mark done');
  expect(html).toContain('처리한 사진 6장 중 5장을 판정별 폴더로 복사했습니다.');
  expect(html).toContain('1장의 사본이 없습니다.');
  expect(html).toContain('처리한 사진 수와 복사한 사진 수가 다릅니다');
  expect(html).toContain('/p/demo/operate/inspect/' + runId);
  expect(html.match(/검사 보기/g)).toHaveLength(1);
  const older = render(
    [...events, { type: 'final', text: '실행을 마쳤습니다.', replyKind: 'requested' }],
    'done',
  );
  expect(older).toContain('모든 사진을 복사했다고 확인할 수 없습니다.');
  expect(older).toContain('<blockquote>실행을 마쳤습니다.</blockquote>');
  expect(older).not.toContain('tl-status done');
  for (const data of [{}, { processed: 0, copiedCount: 0 }, { processed: 1, copiedCount: 2 }]) {
    expect(render([call('copy_inspection'), ok('copy_inspection', data)], 'done')).toContain(
      'tl-status attention',
    );
  }
  const complete = render(
    [call('copy_inspection'), ok('copy_inspection', { processed: 6, copiedCount: 6 })],
    'done',
  );
  expect(complete).toContain('tl-status done');
  expect(complete).not.toContain('수량 확인');
});

it.each([
  ['assistant_folder_unavailable', '검사에 사용할 서버 폴더를 확인할 수 없습니다'],
  ['assistant_archive_first', '검사 기록을 먼저 보관하십시오'],
  ['assistant_inspection_deleted', '이미 삭제한 검사입니다'],
  ['assistant_operation_unavailable', '검사 목록에서 검사 이름과 진행 상태를 확인하십시오.'],
  ['assistant_operation_changed', '서버 폴더나 검사 상태가 바뀌었습니다'],
  ['assistant_watch_busy', '이미 실시간 검사에 사용 중입니다'],
  ['assistant_watch_model', '모델 탭에서 운영 모델을 확인하십시오.'],
  ['assistant_copy_review', '재검토할 사진이 있어 복사하지 않았습니다'],
])('검사나 폴더를 확인할 수 없으면 권한에 맞는 다음 화면을 안내합니다 (%s)', (reason, message) => {
  const events: ServerEvent[] = [
    {
      type: 'error',
      tool: 'copy_inspection',
      text: '중지',
      reason,
      status: reason === 'assistant_operation_changed' ? 412 : 422,
    },
  ];
  const member = render(events, 'failed');
  expect(member).toContain(message);
  expect(member).not.toContain('/admin/folders');
  expect(member).not.toContain('사진 이름표를 변경');
  expect(member).toContain(
    'href="/p/demo/operate/' + (reason === 'assistant_watch_model' ? 'model' : 'inspect') + '"',
  );
  if (reason === 'assistant_folder_unavailable' || reason === 'assistant_operation_changed')
    expect(render(events, 'failed', false, true)).toContain('href="/admin/folders"');
});

it('이름표 폴더가 달라지면 다시 미리 보도록 안내하고 관리자에게만 등록 목록을 엽니다', () => {
  const events: ServerEvent[] = [
    {
      type: 'error',
      tool: 'import_labels_folder',
      status: 409,
      text: '대상 확인',
      reason: 'label_folder_unavailable',
    },
  ];
  const member = render(events, 'failed');
  expect(member).toContain('이름표를 가져오지 않았습니다.');
  expect(member).toContain('등록이 해제됐거나 폴더가 바뀌었는지');
  expect(member).toContain('다시 미리 보십시오.');
  expect(member).not.toContain('/admin/folders');
  const admin = render(events, 'failed', false, true);
  expect(admin).toContain('등록 이름과 입력 경로를 확인하십시오.');
  expect(admin).toContain('다시 등록한 뒤 미리 보십시오.');
  expect(admin).not.toContain('관리자에게');
  expect(admin).toContain('href="/admin/folders"');
});

it.each(['inspect_folder', 'copy_inspection', 'start_watch', 'import_labels_folder'])(
  '구별할 수 없는 폴더로 작업을 시작하거나 검사 화면으로 넘기지 않는다 (%s)',
  (tool) => {
    const errors: ServerEvent[] = [
      { type: 'error', tool, status: 422, text: '대상 확인', reason: 'assistant_folder_ambiguous' },
    ];
    const member = render(errors, 'failed'),
      admin = render(errors, 'failed', false, true);
    for (const html of [member, admin]) {
      expect(html).toContain('서버 폴더를 이름으로 구별할 수 없습니다');
      expect(html).toContain('작업을 시작하지 않았습니다.');
      expect(html).not.toContain('승인하고 실행');
      expect(html).not.toContain('/operate/inspect');
    }
    expect(member).toContain('관리자에게');
    expect(member).not.toContain('/admin/folders');
    expect(admin).toContain('이름 변경');
    expect(admin).toContain('href="/admin/folders"');
  },
);

function roleChange(tool: string, target: ServerEvent['target']) {
  return render(
    [{ type: 'approval', requestId: 'access', text: '접근 변경', tool, target }],
    'approval',
  );
}

it('바꿀 값이 없는 요청은 카드 없이 현재 설정과 같다고 끝난다', () => {
  const html = render(
    [
      {
        type: 'error',
        text: '현재 설정과 같습니다. 바꿀 값이 없어 저장하지 않았습니다.',
        reason: 'assistant_same_settings',
        tool: 'patch_project',
        status: 409,
      },
    ],
    'failed',
  );
  expect(html).toContain('현재 설정과 같습니다');
  expect(html).toContain('바꿀 값이 없어 저장하지 않았습니다.');
  expect(html).not.toContain('tl-card ending warn');
});

it('아무것도 바뀌지 않는 카드는 되돌리기 어렵다고 말하지 않는다', () => {
  const card = (missRateTarget: number) =>
    roleChange('patch_project', {
      projectName: '검사',
      project_id: 'demo',
      missRateTarget,
      previousProject: { missRateTarget: 0.05 },
    });
  expect(card(0.05)).toContain('놓친 불량 비율 목표 · 5% · 현재 설정과 같습니다.');
  expect(card(0.05)).not.toContain('되돌리기 어려울 수 있습니다');
  expect(card(0.04)).not.toContain('되돌리기 어려울 수 있습니다');
});

it('평가 결과가 카드에 없으면 운영 모델 지정을 승인할 수 없다', () => {
  const lines = [
    '지금 운영 모델 · 없음',
    '바뀐 뒤 운영 모델 · 표면 검사 2차',
    '검증 결과 · 불량 20장 · 놓친 불량 7장',
  ];
  const target = { project_id: 'demo', model_id: 'job_b', writeChange: { lines } };
  const card = roleChange('activate_model', target);
  for (const line of lines) expect(card).toContain(line);
  expect(card).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const writeChange of [undefined, { lines: lines.slice(0, 2) }]) {
    const html = roleChange('activate_model', { ...target, writeChange });
    expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(html).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
  }
});

it('비교할 사진과 시험 사진 사용의 영향이 카드에 없으면 모델 비교를 승인할 수 없다', () => {
  const lines = [
    '비교할 모델 2개',
    '따로 둔 시험 사진 8장으로 비교합니다.',
    '이 결과로 모델을 고르면 독립적인 최종 성능 근거로 다시 쓸 수 없습니다.',
  ];
  const target = { project_id: 'demo', comparisonSplit: 'test' as const, writeChange: { lines } };
  const card = roleChange('compare_models', target);
  for (const line of lines) expect(card).toContain(line);
  expect(card).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const change of [
    { comparisonSplit: undefined },
    { writeChange: undefined },
    { writeChange: { lines: lines.slice(0, 2) } },
  ]) {
    const html = roleChange('compare_models', { ...target, ...change });
    expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(html).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
  }
});

it.each([
  ['assistant_validation_only', '검증 성적만 보려면'],
  ['assistant_not_comparable', '사진 구성 기호가 같은 모델'],
])('비교하지 않은 이유 %s와 모델 목록으로 가는 링크를 안내한다', (reason, message) => {
  const html = render(
    [{ type: 'error', reason, tool: 'compare_models', status: 422, text: '비교하지 않았습니다.' }],
    'failed',
  );
  expect(html).toContain(message);
  expect(html).toContain('href="/p/demo/operate/model"');
  expect(html).not.toContain('승인하고 실행');
});

it('현재 기본 역할과 바뀌는 권한을 안내하고 긴 명단의 첫 사용자와 마지막 사용자를 모두 남긴다', () => {
  const target = {
    ...access,
    affectedDefaultUsers: Array.from({ length: 501 }, (_, i) => '검사 담당 ' + (i + 1)),
  };
  const html = roleChange('set_access', target);
  expect(html).toContain('팀 전체 기본 역할 · 보기 전용 → 검사자');
  expect(html).toContain('검사 결과를 확인하고 판정을 확정합니다.');
  expect(html).toContain('기본 역할이 바뀌는 사용자 501명');
  expect(html).toMatch(/<details[^>]*>.*전체 명단 보기.*검사 담당 1<.*검사 담당 501<.*<\/details>/);
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const change of [
    { nextDefaultRole: 'manager' },
    { nextDefaultRole: 'viewer' },
    { previousMode: undefined },
    { previousDefaultRole: undefined },
    { affectedDefaultUsers: undefined },
    { affectedDefaultUsers: ['중복', '중복'] },
    { gainingUsers: undefined },
    { losingUsers: ['누락'] },
  ]) {
    const invalid = roleChange('set_access', { ...target, ...change });
    expect(invalid).toContain('적용할 역할 또는 대상자를 확인할 수 없습니다.');
    expect(invalid).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(invalid).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
  }
});

it('개별 지정을 바꿔도 관리자는 관리자이며 소유자의 지정 해제는 담당자 복귀다', () => {
  const owner = {
    projectName: '검사',
    project_id: 'demo',
    userId: 'a',
    username: '시험',
    role: null,
    ownerAssignment: true,
    previousRole: 'inspector',
    nextRole: 'manager',
  };
  const html = roleChange('assign_role', owner);
  expect(html).toContain('시험 · 검사자 → 담당자');
  expect(html).toContain('소유자의 개별 역할을 해제하면 담당자 권한이 적용됩니다.');
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  const admin = roleChange('assign_role', {
    ...owner,
    role: 'viewer',
    previousRole: 'admin',
    nextRole: 'admin',
  });
  expect(admin).toContain('개별 역할 지정 · 보기 전용');
  expect(admin).toContain('관리자 → 관리자');
  expect(admin).toContain('관리자 권한을 유지합니다.');
  for (const change of [
    { nextRole: 'viewer' },
    { nextRole: undefined },
    { nextRole: '__proto__' },
    { username: undefined },
    { userId: undefined },
    { role: undefined },
    { ownerAssignment: undefined },
  ]) {
    const invalid = roleChange('assign_role', { ...owner, ...change });
    expect(invalid).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  }
});

it('확인하지 못한 변경은 거절만 안내하며 다른 프로젝트의 사람을 나열하지 않는다', () => {
  for (const [tool, target] of [
    ['set_access', { ...access, project_id: 'unknown', affectedDefaultUsers: ['다른 사람'] }],
    ['assign_role', { project_id: 'demo' }],
    ['patch_project', { project_id: 'demo', name: '새 이름' }],
    ['set_gpu_settings', {}],
    ['inspect_uploaded', { project_id: 'demo' }],
    ['import_labels_folder', { project_id: 'demo' }],
  ] satisfies [string, ServerEvent['target']][]) {
    const html = roleChange(tool, target);
    expect(html).toContain('이 요청은 승인할 수 없습니다');
    expect(html).not.toContain('승인이 필요합니다');
    expect(html).not.toContain('확인한 뒤 승인하십시오.');
    expect(html).not.toContain('다른 사람');
    expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(html).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
  }
  expect(roleChange('set_access', access)).toContain('승인이 필요합니다');
});

it('종료한 요청 기록에서는 다시 승인하거나 거절하라고 하지 않는다', () => {
  const html = render(
    [
      {
        type: 'approval',
        requestId: 'draft',
        text: '변경을 승인하시겠습니까?',
        tool: 'patch_project',
        target: { project_id: 'demo', name: '이름' },
      },
    ],
    'cancelled',
  );
  expect(html).toContain('당시 요청의 대상이나 변경 내용을 확인할 수 없습니다.');
  expect(html).not.toContain('거절한 뒤');
  expect(html).not.toContain('승인하시겠습니까?');
  expect(html).not.toContain('승인하고 실행');
});

it('프로젝트 설정 승인은 현재 프로젝트와 확인한 변경 내역이 모두 일치해야 한다', () => {
  const proposal = {
    projectName: '검사',
    project_id: 'demo',
    previousProject: { name: '검사' },
    name: '검사 변경',
  };
  expect(roleChange('patch_project', proposal)).not.toMatch(
    /<button[^>]* disabled[^>]*>승인하고 실행/,
  );
  for (const invalid of [
    { project_id: 'other' },
    { previousProject: undefined },
    { previousProject: {} },
    { name: '' },
  ]) {
    const html = roleChange('patch_project', { ...proposal, ...invalid });
    expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(html).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
    expect(html.split('변경 전후의 설정을 확인할 수 없습니다.')).toHaveLength(2);
    expect(html).toContain('role="alert"');
    expect(html).not.toContain('확인한 뒤 승인하십시오.');
  }
});

it('요청하지 않은 역할 확대는 승인할 수 없고 해당 설정으로 안내한다', () => {
  for (const [tool, anchor] of [
    ['set_access', 'project-access'],
    ['assign_role', 'project-members'],
  ]) {
    const blocked = render(
      [
        {
          type: 'error',
          tool,
          reason: 'assistant_option_not_requested',
          status: 422,
          text: '변경하지 않았습니다.',
        },
      ],
      'failed',
    );
    expect(blocked).toContain('요청에 없는 권한은 바꾸지 않았습니다');
    expect(blocked).not.toContain('방향 표시');
    expect(blocked).toContain('href="/p/demo/settings#' + anchor + '"');
    expect(blocked).not.toContain('승인하고 실행');
  }
  const direction = render(
    [
      {
        type: 'error',
        tool: 'patch_project',
        reason: 'assistant_option_not_requested',
        status: 422,
        text: '변경하지 않았습니다.',
      },
    ],
    'failed',
  );
  expect(direction).toContain('방향 표시를 켜지 않았습니다');
  expect(direction).not.toContain('기본 역할');
});

it('이름표 변경과 삭제에는 실제 사용 수량이 필요하고 사용 중이면 사진 목록으로 안내한다', () => {
  for (const [tool, line] of [
    ['rename_label', '이름표 이름 · ‘자국’ → ‘찍힘’'],
    ['delete_label', '빈 이름표 ‘자국’을 삭제합니다.'],
  ] as const) {
    const target = { project_id: 'demo', label: '자국' };
    const incomplete = roleChange(tool, target);
    expect(incomplete).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    const noCount = roleChange(tool, { ...target, writeChange: { lines: [line] } });
    expect(noCount).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    const html = roleChange(tool, {
      ...target,
      writeChange: { lines: [line, '사용 중인 사진 0장'] },
    });
    expect(html).toContain(line);
    expect(html).toContain('사용 중인 사진 0장');
    expect(html).not.toContain('영향을 줄 수 있습니다');
    expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  }
  const blocked = render(
    [
      {
        type: 'error',
        reason: 'assistant_label_in_use',
        status: 409,
        text: '변경하지 않았습니다.',
      },
    ],
    'failed',
  );
  expect(blocked).toContain('사용 중인 이름표는 삭제할 수 없습니다');
  expect(blocked).toContain('href="/p/demo/data"');
});

it('등록되지 않은 양품 이름표는 승인 없이 정확한 사진 목록으로 안내한다', () => {
  const html = render(
    [
      call('list_photos'),
      ok('list_photos', {}),
      {
        type: 'error',
        reason: 'assistant_normal_label_missing',
        status: 422,
        text: '저장하지 않았습니다.',
      },
    ],
    'failed',
  );
  expect(html).toContain('양품 이름표를 찾을 수 없습니다');
  expect(html).toContain('등록된 이름표');
  expect(html.split('href="/p/demo/data"')).toHaveLength(2);
  expect(html.indexOf('href="/p/demo/data"')).toBeGreaterThan(html.indexOf('tl-card ending'));
  expect(html).not.toContain('승인하고 실행');
});

it('합성·검토·제안 승인은 실행할 사진의 번호로만 미리 보기를 연다', () => {
  for (const [tool, path] of [
    ['flag_expert', 'body.photoId'],
    ['generate_synthetic_preview', 'body.photoId'],
    ['create_smart_proposal', 'photo_id'],
    ['propagate_smart_prompt', 'body.target'],
  ] as const) {
    const proposal = (value: string, id?: string) => {
      const timeline = foldEvents(emptyTimeline(), [
        {
          type: 'approval',
          tool,
          requestId: 'a',
          text: '대상을 확인하십시오.',
          target: { project_id: 'demo', writeChange: { lines: ['사진 한 장을 확인합니다.'] } },
          writeValues: { tool, count: 1, rows: [{ path, label: '사진', value, id }] },
        },
      ]);
      return approvalPreview(openApproval(timeline)!, 'demo');
    };
    expect(proposal('p_1').photos).toEqual([{ id: 'p_1', name: '' }]);
    expect(proposal('../other').warning).toBeTruthy();
    expect(proposal('표면.png', 'p_1').photos).toEqual([{ id: 'p_1', name: '표면.png' }]);
  }
});

it('기본값과 다른 값은 펼쳐 보이고 같은 값만 접으며 잘못된 목록으로는 승인할 수 없다', () => {
  const rows = [
    { path: 'body.speed', label: '학습 방식', value: '빠르게', defaultValue: '빠르게' },
    { path: 'body.candidateBudget', label: '학습 후보 수', value: '2', defaultValue: '1' },
    { path: 'body.advanced.epochs', label: '학습 횟수', value: '7' },
    { path: 'body.advanced.pretrained', label: '사전 학습 사용', value: '사용 안 함' },
  ];
  const writeValues = { tool: 'start_training', count: rows.length, rows };
  const card: ServerEvent = {
    type: 'approval',
    tool: 'start_training',
    requestId: 'a',
    target: { project_id: 'demo' },
    writeValues,
    text: '학습을 시작하시겠습니까?',
  };
  const html = render([card], 'approval');
  const at = html.indexOf('data-approval-rest');
  expect(at).toBeGreaterThan(html.indexOf('data-approval-values'));
  // 기본값과 다른 값은 펼쳐 있고, 기본값과 같은 것만 접는다
  expect(html.slice(0, at)).toContain('기본값 1 → 2');
  expect(html.slice(0, at)).toContain('사용 안 함');
  expect(html.slice(0, at)).not.toContain('학습 방식');
  expect(html.slice(at)).toContain('나머지 설정 보기');
  expect(html).not.toContain('모델 학습 시작 작업을 실행합니다.');
  for (const row of rows) expect(html).toContain(`<dt>${row.label}</dt>`);
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const invalid of [
    null,
    { ...writeValues, tool: 'create_project' },
    { ...writeValues, rows: rows.slice(1) },
    { ...writeValues, rows: [...rows.slice(1), rows[1]] },
    { ...writeValues, rows: [{ ...rows[0], label: '' }, ...rows.slice(1)] },
    { ...writeValues, rows: [{ ...rows[0], value: 0 }, ...rows.slice(1)] },
    { ...writeValues, rows: [{ ...rows[0], defaultValue: '' }, ...rows.slice(1)] },
    { ...writeValues, rows: [{ ...rows[0], storedValue: 1 }, ...rows.slice(1)] },
    { ...writeValues, rows: [{ ...rows[0], id: '' }, ...rows.slice(1)] },
    { ...writeValues, rows: [{ ...rows[0], technical: 'yes' }, ...rows.slice(1)] },
  ]) {
    const blocked = render([{ ...card, writeValues: invalid }], 'approval');
    expect(blocked).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(blocked).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
    expect(blocked).not.toContain('data-approval-values');
  }
  const other = render([{ ...card, target: { project_id: 'other' } }], 'approval');
  expect(other).not.toContain('data-approval-values');
  expect(other).not.toContain('학습 후보 수');
});

it.each(['import_photos', 'inspect_uploaded'] as const)(
  '%s 승인 대기에만 요청한 파일이 모두 보이고 다른 창에서도 거절할 수 있다',
  (tool) => {
    const files = { requestId: 'r', tool, count: 2, names: ['사진 가.png', '사진 나.png'] };
    const card: ServerEvent = {
      type: 'approval',
      text: '승인하시겠습니까?',
      requestId: 'r',
      tool,
      target: {
        project_id: 'demo',
        ...(tool === 'inspect_uploaded'
          ? { model_id: 'job_abc123456789', trial: false, inspectionPhotoCount: 2 }
          : { writeChange: { lines: ['사진 두 장을 가져옵니다.'] } }),
      },
      writeValues: {
        tool,
        count: 1,
        rows: [{ path: 'project_id', label: '프로젝트 번호', value: 'demo' }],
      },
      pendingFiles: files,
    };
    const shown = render([card], 'approval');
    expect(shown).toContain('첨부 파일 2개');
    for (const name of files.names) expect(shown).toContain(name);
    expect(shown).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    for (const bad of [
      null,
      { ...files, names: files.names.slice(1) },
      { ...files, requestId: 'other' },
      { ...files, names: ['  ', '사진 나.png'] },
    ]) {
      const hidden = render([{ ...card, pendingFiles: bad }], 'approval');
      expect(hidden).toContain(
        bad ? '첨부 파일을 모두 확인할 수 없습니다' : '파일을 첨부한 창에서 승인하십시오',
      );
      expect(hidden).not.toContain('사진 나.png');
      expect(hidden).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
      expect(hidden).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
    }
    for (const ending of [
      { type: 'decision', requestId: 'r', approved: true, text: '승인했습니다.' },
      { type: 'decision', requestId: 'r', approved: false, text: '거절했습니다.' },
      { type: 'error', reason: 'assistant_files_changed', status: 412, text: '첨부 변경' },
    ] as const) {
      const before = foldEvents(emptyTimeline(), [card]);
      const after = foldEvents(before, [ending]);
      expect(JSON.stringify(after)).not.toContain('사진 가.png');
      expect(openApproval(before)?.pendingFiles).toEqual(files);
      if (ending.type === 'error')
        expect(render([card, ending], 'failed')).toContain(
          '승인한 첨부 파일과 달라 작업하지 않았습니다',
        );
    }
  },
);

it('등록된 사진이 없어도 제외한 사진에서 영구 삭제할 파일과 수량을 확인한다', () => {
  const target = {
    project_id: 'demo',
    ids: ['p_1'],
    photoNames: { p_1: '대상.png' },
    writeChange: {
      lines: [
        '제외한 사진 1장의 파일과 기록을 영구 삭제합니다.',
        '삭제한 뒤에는 복구할 수 없습니다.',
      ],
    },
  };
  const card: ServerEvent = {
    type: 'approval',
    tool: 'purge_excluded',
    requestId: 'a',
    target,
    projectPhotoCount: 0,
    recoverable: false,
    text: '영구 삭제하시겠습니까?',
  };
  const html = render([card], 'approval');
  expect(html).toContain('src="/api/v2/projects/demo/photos/excluded/p_1/thumbnail"');
  expect(html).toContain('대상.png');
  expect(html).toContain('제외한 사진 1장의 파일과 기록을 영구 삭제합니다.');
  expect(html).toContain('삭제한 뒤에는 복구할 수 없습니다.');
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const incomplete of [
    { ...card, recoverable: true },
    { ...card, target: { ...target, photoNames: {} } },
    { ...card, target: { ...target, writeChange: undefined } },
    { ...card, target: { ...target, ids: ['p_1', 'p_1'] } },
  ]) {
    const blocked = render([incomplete], 'approval');
    expect(blocked).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(blocked).not.toContain('data-approval-targets');
  }
});

it('저장한 시점 삭제는 서버가 확인한 기록을 보여 주며 내용이 빠졌을 때는 거절만 할 수 있다', () => {
  const line = '저장한 시점 ‘교대 전’을 지웁니다. 기록한 사진은 2장입니다.';
  const target = { project_id: 'demo', writeChange: { lines: [line] } };
  expect(roleChange('delete_snapshot', target)).toContain(line);
  for (const proposal of [{ project_id: 'demo' }, { ...target, project_id: 'other' }]) {
    const html = roleChange('delete_snapshot', proposal);
    expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(html).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
    expect(html).not.toContain(line);
  }
});

it('영역마다 임시 전사와 교체할 기존 전사를 모두 확인해야 확정할 수 있다', () => {
  const draft = {
    requestId: 'r',
    projectId: 'demo',
    modelId: 'm',
    photoId: 'p',
    revision: 2,
    texts: ['가 나', ' 001 '],
    accepted: ['기존 가', '000'],
  };
  const rows = [
    ['project_id', 'demo'],
    ['model_id', 'm'],
    ['photo_id', 'p'],
  ].map(([path, value]) => ({ path, label: path, value }));
  const card: ServerEvent = {
    type: 'approval',
    requestId: 'r',
    tool: 'accept',
    text: '전사를 확정하시겠습니까?',
    target: {
      project_id: 'demo',
      model_id: 'm',
      photo_id: 'p',
      revision: 2,
      transcriptRegions: 2,
      replacesTranscript: true,
    },
    writeValues: { tool: 'accept', count: 3, rows },
    pendingTranscript: draft,
  };
  const html = render([card], 'approval');
  expect(html).toContain('확정할 전사');
  expect(html).not.toContain('수정 번호');
  expect(html).toContain('이름을 확인할 수 없는 사진');
  expect(html).toContain('ap-transcript-photo');
  expect(html).toContain('원본 사진과 전사 확인');
  for (const text of [...draft.texts, ...draft.accepted]) expect(html).toContain(text);
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  for (const invalid of [
    null,
    undefined,
    { ...draft, requestId: 'a' },
    { ...draft, projectId: 'b' },
    { ...draft, photoId: 'other' },
    { ...draft, modelId: 'other' },
    { ...draft, revision: 3 },
    { ...draft, accepted: null },
    { ...draft, texts: ['가'] },
    { ...draft, accepted: ['가'] },
    { ...draft, texts: ['가', '\u202E다'] },
    { ...draft, texts: [' ', '나'] },
  ]) {
    const blocked = render([{ ...card, pendingTranscript: invalid }], 'approval');
    expect(blocked).toContain('확정할 전사를 모두 확인할 수 없습니다');
    expect(blocked).not.toContain('기존 가');
    expect(blocked).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(blocked).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
  }
  for (const ending of [
    { type: 'decision', requestId: 'r', approved: true, text: '승인했습니다.' },
    { type: 'decision', requestId: 'r', approved: false, text: '거절했습니다.' },
    { type: 'error', reason: 'assistant_transcript_changed', status: 412, text: '전사 변경' },
  ] as const) {
    const before = foldEvents(emptyTimeline(), [card]);
    const after = foldEvents(before, [ending]);
    expect(JSON.stringify(after)).not.toContain('기존 가');
    expect(openApproval(before)?.pendingTranscript).toEqual(draft);
    if (ending.type === 'error')
      expect(render([card, ending], 'failed')).toContain(
        '승인을 요청한 전사와 달라 확정하지 않았습니다',
      );
  }
});

it.each([
  ['create_reader', ['영역 1개로 리더를 만듭니다.', '운영 리더의 지정은 유지됩니다.']],
  ['delete_region_draft', ['이 계정의 기존 초안 · 영역 2개 · 정답 사진 3장', '초안을 삭제합니다.']],
  [
    'put_region_draft',
    [
      '이 계정의 기존 초안 · 영역 2개 · 정답 사진 3장',
      '저장할 초안 · 영역 1개 · 정답 사진 0장',
      '새 초안에 포함하지 않은 기존 정답은 사라집니다.',
    ],
  ],
] as const)('%s 승인에는 현재 초안이나 운영 리더에 미치는 영향이 필요하다', (tool, lines) => {
  const target = { project_id: 'demo', writeChange: { lines } };
  const html = roleChange(tool, target);
  for (const line of lines) expect(html).toContain(line);
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  const incomplete = roleChange(tool, { ...target, writeChange: { lines: lines.slice(0, -1) } });
  expect(incomplete).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  expect(incomplete).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
});

it('사전 박스 검수는 현재 제안의 위치와 작업 내용을 모두 확인해야 승인할 수 있다', () => {
  const outline = {
    width: 160,
    height: 96,
    points: [
      [30, 35],
      [80, 35],
      [80, 55],
      [30, 55],
    ],
  };
  const lines = [
    '제안 2 · 긁힘 · 점수 95% · 채택',
    '저장한 박스 0개 → 1개 · 사진은 확인 전입니다.',
  ];
  const preview = (writeChange: unknown, action = 'accept') => {
    const timeline = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        tool: 'review_prelabel',
        target: {
          project_id: 'demo',
          photo_id: 'p_example',
          job_id: 'prelabel_example',
          action,
          writeChange,
        },
        requestId: 'a',
        text: '사전 박스를 확인하십시오.',
      },
    ]);
    return approvalPreview(openApproval(timeline)!, 'demo');
  };
  expect(preview({ lines, outline })).toMatchObject({
    lines,
    outline,
    photos: [{ id: 'p_example', name: '' }],
  });
  for (const change of [
    undefined,
    { lines },
    { lines: ['요청'], outline },
    { lines, outline: { ...outline, points: outline.points.slice(1) } },
    { lines, outline: { ...outline, width: 75 } },
    { lines, outline: { ...outline, height: Infinity } },
  ]) {
    expect(preview(change).warning).toContain('사전 박스');
  }
  expect(
    preview({ lines: ['사진 확인 완료', '저장한 박스 1개로 사진 확인을 완료합니다.'] }, 'confirm')
      .warning,
  ).toContain('박스');
  expect(preview({ lines, outline }, 'unknown').warning).toContain('사전 박스');
});

it.each(['review_prelabel', 'accept'])(
  '사진 한 장을 가리키는 %s 승인에서는 미리 보기를 유지한다',
  (tool) => {
    const timeline = foldEvents(emptyTimeline(), [
      {
        type: 'approval',
        tool,
        target: { project_id: 'demo', photo_id: 'p_example' },
        requestId: 'a',
        text: '사진을 확인하십시오.',
      },
    ]);
    expect(approvalPreview(openApproval(timeline)!, 'demo').photos).toEqual([
      { id: 'p_example', name: '' },
    ]);
    expect(approvalPreview(openApproval(timeline)!, 'other').photos).toBeUndefined();
  },
);

it('삭제 목록의 수량과 파일 이름을 확인할 수 없으면 실행을 막고 다시 요청할 방법을 알린다', () => {
  const ids = ['a', 'b'];
  const names = { a: '사진 가', b: '사진 나' };
  const invalid: NonNullable<ServerEvent['target']>[] = [
    { ids },
    { ids, photoNames: { a: '사진 가' } },
    { ids, photoNames: { a: '사진 가', b: '' } },
    { ids: ['a', 'a'], photoNames: names },
    { ids: 'a' as unknown as string[], photoNames: names },
    { ids, photo_id: 'b', photoNames: names },
  ];
  for (const target of invalid) {
    const html = render(
      [
        {
          type: 'approval',
          tool: 'delete_photos',
          target: { project_id: 'demo', ...target },
          requestId: 'a',
          projectPhotoCount: 3,
          recoverable: false,
          text: '사진을 삭제하시겠습니까?',
        },
      ],
      'approval',
    );
    expect(html).toContain('삭제할 사진과 수량을 확인할 수 없습니다.');
    expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
    expect(html).not.toContain('data-approval-targets');
    expect(html).not.toContain('사진 가');
    expect(html).not.toContain('사진을 삭제하시겠습니까?');
  }
});

it('첫 쪽에서 사진을 찾지 못했다는 이유로 삭제됐다고 단정하지 않는다', () => {
  const html = render(
    [
      call('list_photos'),
      ok('list_photos', {}),
      { type: 'error', text: '중단', status: 422, reason: 'assistant_deletion_unavailable' },
    ],
    'failed',
  );
  expect(html).toContain('삭제할 사진 목록을 확인할 수 없습니다');
  expect(html).toContain('중복 없이 다시 요청하십시오.');
  expect(html.split('href="/p/demo/data"')).toHaveLength(2);
  expect(html).not.toContain('이미 없는 사진');
});

it('설정값을 읽을 수 없는 프로젝트에는 변경을 요청하지 않았다고 알린다', () => {
  const html = render(
    [{ type: 'error', text: '거절', reason: 'assistant_setting_unavailable', status: 422 }],
    'failed',
  );
  expect(html).toContain('현재 프로젝트에서 확인할 수 없는 설정입니다');
  expect(html).toContain('프로젝트 설정을 변경하지 않았습니다');
  expect(html).not.toContain('승인하고 실행');
});

it('실행 직전에 대상이 바뀌어도 승인 대기 중에만 바뀐 것으로 단정하지 않는다', () => {
  const result = [call('patch_project'), failed('patch_project', 412)];
  expect(render(result, 'running')).toContain('확인한 뒤 대상이 바뀌어 실행하지 않았습니다.');
  const html = render(
    [...result, { type: 'error', text: '변경하지 않았습니다.', status: 412 }],
    'failed',
  );
  expect(html).not.toContain('승인을 기다리는 동안');
  expect(html).not.toContain('확인한 뒤 대상이 바뀌어 실행하지 않았습니다.');
  expect(html).toContain('확인한 뒤 프로젝트가 바뀌었습니다.');
  expect(html.split('role="alert"')).toHaveLength(2);
});

it('두 번째 불합격 판정은 승인받지 않고 검토 화면으로 안내한다', () => {
  const html = roleChange('review_action', {
    project_id: 'demo',
    item: 'second/inspection/abc-1/1',
    action: 'decide',
    verdict: 'NG',
  });
  expect(html).toContain('두 번째 확인은 검토 화면에서 사진을 직접 보고 하십시오.');
  expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  expect(html).not.toContain('decide');
});

it('두 사람 확인을 끌 때 이미 대기 중인 판정에 미치는 영향을 알린다', () => {
  const html = roleChange('review_settings', {
    project_id: 'demo',
    previousSettings: { secondCheckPercent: 100, secondCheckBlind: true },
    requestedSettings: { secondCheckPercent: 0 },
    nextSettings: { secondCheckPercent: 0, secondCheckBlind: true },
    otherSamplePercent: 5,
  });
  expect(html).toMatch(/대기 중|이미 맡|기존 판정/);
});

it('프로젝트 삭제 요약에서 보관 중인 제외 사진의 삭제 여부도 확인한다', () => {
  const html = render(
    [
      {
        type: 'approval',
        requestId: 'remove',
        text: '삭제하시겠습니까?',
        tool: 'delete_project',
        projectPhotoCount: 0,
        projectModelCount: 0,
        recoverable: false,
        target: {
          project_id: 'demo',
          projectName: '검사',
          removal: { inspections: 0, decisions: 0, pending: 0, failed: 0 },
        },
      },
    ],
    'approval',
  );
  expect(html).toMatch(/제외한 사진|제외 사진|<button[^>]* disabled[^>]*>승인하고 실행/);
});

it('같은 이름의 운영 모델을 바꾸는 지정은 두 모델을 구별할 수 없어 막는다', () => {
  const lines = [
    '지금 운영 모델 · 표면 검사',
    '바뀐 뒤 운영 모델 · 표면 검사',
    '검증 결과 · 불량 20장 · 놓친 불량 0장',
  ];
  const html = roleChange('activate_model', {
    project_id: 'demo',
    model_id: 'job_abc123456789',
    writeChange: { lines },
  });
  expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  expect(html).not.toContain('abc123');
});

it('사진 없는 두 번째 불합격 카드에서 동의가 될 수 있는 실행을 막는다', () => {
  const html = roleChange('review_action', {
    project_id: 'demo',
    item: 'second/inspection/abc-1/1',
    action: 'decide',
    verdict: 'NG',
  });
  expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
});

it('다른 사람이 맡은 검토를 넘겨받을 때 사진과 목록, 지금 맡은 사람을 보인다', () => {
  const target = {
    project_id: 'demo',
    item: 'second/inspection/abc-1/1',
    action: 'takeover',
    reviewItem: {
      kind: 'second',
      listed: true,
      holder: { who: 'kim', at: '2026-12-29T01:00:00+00:00', mine: false },
      photoName: 'a.png',
      inspection: '오전 검사',
    },
  };
  const html = roleChange('review_action', target);
  for (const text of [
    '사진 · a.png',
    '목록 · 두 사람 확인',
    '검사 · 오전 검사',
    '지금 맡은 사람 · kim님',
  ])
    expect(html).toContain(text);
  for (const hidden of ['takeover', 'second/inspection', 'abc-1'])
    expect(html).not.toContain(hidden);
  // 누가 맡았는지 모르면 승인할 수 없다
  const unknown = { ...target, reviewItem: { ...target.reviewItem, holder: { who: 'kim' } } };
  expect(roleChange('review_action', unknown)).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
});

it('같은 이름과 같은 단축 번호만으로는 운영 모델 변경을 승인하지 않는다', () => {
  const html = roleChange('activate_model', {
    project_id: 'demo',
    model_id: 'job_' + 'a'.repeat(32),
    writeChange: {
      lines: [
        '지금 운영 모델 · 검사 (모델 번호 aaaaaa)',
        '바뀐 뒤 운영 모델 · 검사 (모델 번호 aaaaaa)',
        '시험 결과 · 불량 3장 · 놓친 불량 1장',
      ],
    },
  });
  expect(html).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
});

it('라인 합격이 두 번째 확인을 기다리는지 알 수 없으면 합격 확정으로 안내하지 않는다', () => {
  const html = roleChange('confirm_line', {
    decision_id: 'c'.repeat(32),
    project_id: 'demo',
    recordDigest: proposal.recordDigest,
    revision: 0,
    verdict: 'OK',
    review: {
      photoName: 'part.png',
      modelId: 'model',
      revision: 0,
      mode: 'line',
      imageAvailable: true,
      initial: 'REVIEW',
      previous: null,
      recordedAt: '2026-12-10T00:00:00+00:00',
    },
  });
  expect(html).not.toContain('판정 확정 · 재검 → 합격');
});

it('검토 동작의 이름은 서버의 승인 상세와 같다', async () => {
  const { readFileSync } = await import('node:fs');
  const { REVIEW_ACTIONS } = await import('./describe');
  const table = readFileSync('../backend/assistant/approval_labels.py', 'utf8');
  for (const [action, name] of Object.entries(REVIEW_ACTIONS))
    expect(table).toContain(`"${action}": "${name}"`);
});

it('운영 검사를 거절한 까닭과 다음 할 일을 알린다', () => {
  const text = '이 모델로 검사하지 마십시오. 불량을 찾는 비율이 낮습니다.';
  const html = render(
    [{ type: 'error', text, status: 409, reason: 'model_may_not_inspect' }],
    'failed',
  );
  expect(html).toContain('검사를 시작하지 않았습니다');
  expect(html).toContain(text);
  expect(html).toContain('다시 학습하십시오');
});

it('판정 사진과 모델 판단을 함께 보이고 가린 점수를 추정하지 않는다', () => {
  const modelOpinion = {
    task: 'classification',
    prediction: '찍힘',
    normal: '양품',
    confidence: 0.89,
  };
  const card = roleChange('review_inspection', {
    ...proposal,
    review: { ...storedPhoto, modelOpinion },
  });
  expect(card).toContain('불량 · 확신도 89%');
  expect(roleChange('review_inspection', proposal)).not.toContain('확신도');
});

it('5천 장을 제외해도 승인한 목록의 첫 8장만 요청하고 판정 번호가 다르면 사진을 열지 않는다', () => {
  const tool = 'exclude_photos';
  const cardPhotos = Array.from({ length: 5000 }, (_, i) => ({
    id: 'p' + i,
    name: i + '.png',
    label: '긁힘',
  }));
  const rows = cardPhotos.map(({ id }, i) => ({
    path: `body.ids[${i}]`,
    label: '사진 번호',
    value: id,
  }));
  const event = {
    type: 'approval' as const,
    requestId: 'selection',
    text: '사진 제외',
    tool,
    target: { project_id: 'demo', cardPhotos, writeChange: { lines: ['사진 제외'] } },
    writeValues: { tool, count: rows.length, rows },
  };
  const html = render([event], 'approval');
  expect(html).toContain('전체 5,000장');
  expect(html).toContain('긁힘');
  expect(html).toContain('다음 항목');
  expect(html).toContain('/photos/p7/thumbnail?ask=');
  expect(html).not.toContain('/photos/p8/thumbnail');
  cardPhotos[0]!.id = 'other';
  expect(render([event], 'approval')).not.toContain('/thumbnail');
});

it('모델을 삭제할 때 같은 이름을 구별할 기록과 사라지는 파일을 보인다', () => {
  const model = '‘표면’ · 학습 시작 2026-12-10 09:02:40 · 이전 운영 모델';
  const loss = '학습한 모델 파일을 삭제합니다. 이 모델로 다시 검사할 수 없습니다.';
  const card = render(
    [
      {
        type: 'approval',
        requestId: 'remove',
        text: '모델 삭제',
        tool: 'delete_model',
        target: { project_id: 'demo', model_id: 'job_abcd123', modelLines: [model] },
        loss,
      },
    ],
    'approval',
  );
  expect(card).toContain(model);
  expect(card).toContain(loss);
});

it('사전 박스 확인은 사진 위에 표시한 박스가 빠지거나 사진이 열리기 전에는 승인할 수 없다', () => {
  const tool = 'review_prelabel';
  const marks = [
    {
      cls: '찍힘',
      points: [
        [1, 2],
        [2, 1],
        [4, 3],
        [3, 4],
      ],
    },
  ];
  const card = (count: number) =>
    render(
      [
        {
          type: 'approval',
          requestId: 'confirm',
          text: '사전 박스 확인',
          tool,
          target: {
            project_id: 'demo',
            photo_id: 'p1',
            job_id: 'job_prelabel',
            action: 'confirm',
            drawing: { width: 5, height: 5, count, removed: 0, marks, name: '표면.png' },
            writeChange: { lines: ['사진 확인 완료', '저장한 박스 1개로 사진 확인을 완료합니다.'] },
          },
          writeValues: {
            tool,
            count: 1,
            rows: [{ path: 'photo_id', label: '사진 번호', value: 'p1' }],
          },
        },
      ],
      'approval',
    );
  expect(card(1)).toContain('표면.png');
  expect(card(1)).toContain('1 · 찍힘');
  expect(card(1)).toContain('points="1,2 2,1 4,3 3,4"');
  expect(card(1)).toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  expect(card(2)).toContain('저장할 박스를 모두 표시할 수 없습니다.');
});

it('이전 로그인에서 실행하지 못한 카드에는 승인 문구와 승인 단추가 없다', () => {
  const card: ServerEvent = {
    type: 'approval',
    tool: 'patch_project',
    requestId: 'a',
    text: '변경',
  };
  const accepted: ServerEvent = { type: 'decision', requestId: 'a', approved: true, text: '' };
  const ended: ServerEvent = { type: 'error', status: 401, text: '' };
  const recheck = [call('get_project'), failed('get_project', 401)];
  for (const events of [
    [card, ended],
    [card, accepted, ended],
    [card, accepted, ...recheck, ended],
  ]) {
    const html = render(events, 'failed');
    expect(html).toContain('로그인이 끝나 작업을 실행하지 않았습니다.');
    expect(html).not.toContain('승인했습니다.');
    expect(html).not.toContain('승인하고 실행');
  }
  const done = [call('patch_project'), ok('patch_project', {})];
  expect(render([card, accepted, ...done, ...recheck, ended], 'failed')).toContain('승인했습니다.');
  expect(render([card, { type: 'decision', text: '알 수 없음' }], 'failed')).not.toContain(
    '승인했습니다.',
  );
});

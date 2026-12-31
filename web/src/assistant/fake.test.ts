import { reviewText } from '../domain/reviewCount';
import { describe, expect, it } from 'vitest';
import { createFakeApi } from '../api/fake';
import { ApiError } from '../api/types';
import { testConnection } from './connectionTest';
import { createFakeAssistant, parseFakeAssistantOptions } from './fake';
import { usageTable } from './usage';
import { foldEvents, emptyTimeline, openApproval, openFiles, openQuestion } from './timeline';
import { isActive, type AssistantApi } from './types';

async function until(api: AssistantApi, id: string, ok: (state: string) => boolean) {
  let after = 0;
  let timeline = emptyTimeline();
  for (let i = 0; i < 400; i++) {
    const page = await api.events(id, after);
    timeline = foldEvents(timeline, page.events, page.labelChoices);
    after = page.cursor;
    if (ok(page.state)) return { page, timeline };
    await new Promise((r) => setTimeout(r, 5));
  }
  throw new Error('시간 초과');
}

describe('가짜 도우미 (화면 시험용)', () => {
  it.each([false, true])(
    '결과·검증·모델 기록·재검 예상과 도우미 요약은 같은 사진을 센다 (자동 합격 %s)',
    async (open) => {
      const data = createFakeApi({
        speedUp: 100,
        opened: true,
        record: open ? ['auto-pass-open'] : [],
      });
      const project = await data.getProject('recent-screw');
      const result = await data.getResults(project.id);
      const charts = await data.evaluationCharts!(project.id);
      const forecast = await data.routingForecast!(project.id, project.latestModelId!);
      const model = (await data.listModels(project.id)).items[0]!;
      const preview = await data.getDesignationPreview(project.id, model.id);
      const cells = result.confusion!.cells;
      const total = cells.flat().reduce((n, value) => n + value, 0);
      const correct = cells[0]![0]! + cells[1]![1]!;
      const missed = cells[1]![0]!;
      const evaluation = forecast.evaluation!;
      const threshold = charts.preview!.currentThreshold;
      const point = charts.preview!.sweep.find((p) => p.threshold === threshold)!;
      const counts = forecast.held ? point.held : point.opened!;
      expect(total).toBe(open ? 160 : 40);
      expect(charts.confusion!.cells.map((row) => row.map((c) => c.count))).toEqual(cells);
      expect(charts.preview!.photos).toHaveLength(total);
      expect(result.wrong).toHaveLength(total - correct);
      expect(result.tally).toEqual({ correct, total });
      const defects = cells[1]![0]! + cells[1]![1]!;
      expect(result.headline.before).toBe(
        `시험 불량 ${defects}장 중 ${missed}장 놓침 · 양품 ${total - defects}장 중 ${cells[0]![1]}장 과검출`,
      );
      expect(evaluation).toMatchObject({
        photos: total,
        review: counts.review,
        reviewDefects: counts.reviewDefect,
        reviewGood: counts.reviewGood,
      });
      expect(evaluation.passed + evaluation.rejected + evaluation.review).toBe(total);
      expect(result.passEvidence!.reviewRanking[0]).toMatchObject({
        total: evaluation.review,
        totalDefects: evaluation.reviewDefects,
      });
      expect(model.splitCounts).toMatchObject({ val: total, test: total });
      expect(model.metrics.val).toMatchObject({ total, missed, review: point.opened!.review });
      expect(model.metrics.test).toMatchObject({ total, missed });
      expect(preview.candidateTest).toMatchObject({ total, missed, overcalls: cells[0]![1] });
      expect(preview.candidate).toMatchObject({ total, missed });
      const api = createFakeAssistant({ fast: true }, data);
      const { id } = await api.startRun({
        message: '이 프로젝트를 요약해 주십시오.',
        project: project.id,
        handles: [],
      });
      const { timeline } = await until(api, id, (state) => state !== 'running');
      const final = timeline.items.at(-1);
      expect(final).toMatchObject({ kind: 'final' });
      if (final?.kind !== 'final') return;
      expect(final.text).toContain(project.name);
      expect(final.text).toContain(result.headline.before);
      expect(final.text).toContain(`시험 사진 ${total}장 중 ${reviewText(evaluation)}`);
    },
  );

  it('아직 학습하지 않은 프로젝트의 현재 이름과 사진 수를 요약한다', async () => {
    const data = createFakeApi();
    const p = await data.createSampleProject();
    await data.renameProject(p.id, '첫 검사');
    const api = createFakeAssistant({ fast: true }, data);
    const { id } = await api.startRun({ message: '요약해 주세요', project: p.id, handles: [] });
    const { timeline } = await until(api, id, (state) => state !== 'running');
    expect(timeline.items.at(-1)).toMatchObject({
      kind: 'final',
      text: expect.stringContaining('‘첫 검사’에 등록한 사진은 24장'),
    });
  });

  it('주소의 장면 이름을 읽는다', () => {
    expect(parseFakeAssistantOptions('?assistant=budget&fake=fast')).toMatchObject({
      scenario: 'budget',
      fast: true,
    });
    expect(parseFakeAssistantOptions('?assistant=없는장면').scenario).toBe('journey');
    expect(parseFakeAssistantOptions('?role=member').member).toBe(true);
  });

  it('질문에 답하면 이어서 진행해 끝난다', async () => {
    const api = createFakeAssistant({ scenario: 'question', fast: true });
    const { id } = await api.startRun({
      message: '만들어 주십시오',
      project: 'a1b2c3d4',
      handles: [],
    });
    const asked = await until(api, id, (s) => s === 'question');
    expect(openQuestion(asked.timeline)).toBeDefined();
    expect(asked.page.labelChoices).toHaveProperty('양품');
    await api.answer(id, openQuestion(asked.timeline)!.requestId, '양품');
    const done = await until(api, id, (s) => s === 'done');
    expect(done.timeline.items.at(-1)).toMatchObject({ kind: 'final' });
  });

  it('승인을 거절하면 삭제하지 않고 멈춘다', async () => {
    const api = createFakeAssistant({ scenario: 'approval', fast: true });
    const { id } = await api.startRun({ message: '삭제', project: 'a1b2c3d4', handles: [] });
    const waiting = await until(api, id, (s) => s === 'approval');
    await api.approve(id, openApproval(waiting.timeline)!.requestId, false);
    const end = await until(api, id, (s) => s === 'failed');
    expect(end.timeline.items.at(-1)).toMatchObject({ kind: 'error', reason: 'rejected' });
    expect(
      end.timeline.items.filter((i) => i.kind === 'step' && i.tool === 'delete_photos'),
    ).toHaveLength(0);
  });

  it('멈추면 cancelled이고 키가 없으면 503', async () => {
    const api = createFakeAssistant({ scenario: 'training', fast: true });
    const { id } = await api.startRun({ message: '학습', project: 'a1b2c3d4', handles: [] });
    await until(api, id, (s) => isActive(s as never));
    await api.cancel(id);
    expect((await api.events(id, 0)).state).toBe('cancelled');
    const none = createFakeAssistant({ scenario: 'unconfigured' });
    await expect(none.startRun({ message: 'x', handles: [] })).rejects.toBeInstanceOf(ApiError);
  });
});

describe('연결 시험', () => {
  it('공급자가 답한 문장과 모델을 그대로 보고한다', async () => {
    const r = await testConnection(createFakeAssistant({ scenario: 'idle', fast: true }));
    expect(r).toMatchObject({ kind: 'ok', model: 'gpt-4.1-mini', answer: '확인' });
  });
  it('키가 없으면 no-key, 공급자 오류면 fail', async () => {
    expect(await testConnection(createFakeAssistant({ scenario: 'unconfigured' }))).toEqual({
      kind: 'no-key',
    });
    const failing: AssistantApi = {
      ...createFakeAssistant(),
      testConnection: () => Promise.reject(new ApiError('http-502', '')),
    };
    expect(await testConnection(failing)).toEqual({ kind: 'fail', code: null });
    expect(
      await testConnection({
        ...failing,
        testConnection: () => Promise.reject(new ApiError('disk_nearly_full', '')),
      }),
    ).toEqual({ kind: 'fail', code: 'disk_nearly_full' });
    const local: AssistantApi = {
      ...createFakeAssistant(),
      testConnection: () =>
        Promise.reject(new ApiError('assistant_local_unreachable', '연결하지 못했습니다.')),
    };
    expect(await testConnection(local)).toEqual({
      kind: 'fail',
      code: 'assistant_local_unreachable',
    });
  });
  it('사내 설치 모델은 도구 호출 지원 여부와 서버의 모델 목록을 보고한다', async () => {
    const api = createFakeAssistant({ scenario: 'idle', provider: 'local', localTools: false });
    expect(await testConnection(api)).toMatchObject({
      kind: 'ok',
      provider: 'local',
      model: 'qwen2.5-14b-instruct',
      toolCalling: false,
      models: ['llama3.1-8b-instruct', 'qwen2.5-14b-instruct'],
    });
    expect(await api.status()).toEqual({
      configured: true,
      provider: 'local',
      model: 'qwen2.5-14b-instruct',
      toolCalling: false,
    });
  });
});

describe('공급자 설정', () => {
  it('사내 설치 모델로 바꾸면 상태가 바뀌고 주소나 모델이 바뀌면 도구 호출 결과를 잊는다', async () => {
    const api = createFakeAssistant({ scenario: 'idle' });
    const before = await api.getSettings();
    expect(before.provider).toBe('openai');
    await api.saveSettings({
      ...before,
      provider: 'local',
      local_url: 'http://model-server:8000/v1',
      local_model: 'llama3.1-8b-instruct',
      local_key: 'site-key',
    });
    const after = await api.getSettings();
    expect(after).toMatchObject({ provider: 'local', local_tools: null, local_key_set: true });
    expect(await api.status()).toMatchObject({ provider: 'local', model: 'llama3.1-8b-instruct' });
    await api.removeLocalKey();
    expect((await api.getSettings()).local_key_set).toBe(false);
  });
  it('도구 호출이 없는 사내 설치 모델은 도구 없이 만든 답이라고 표시한다', async () => {
    const api = createFakeAssistant({
      scenario: 'idle',
      fast: true,
      provider: 'local',
      localTools: false,
    });
    const { id } = await api.startRun({ message: '사진을 지워 주십시오', handles: [] });
    await new Promise((r) => setTimeout(r, 60));
    const page = await api.events(id, 0);
    expect(page.state).toBe('done');
    expect(page.events.at(-1)).toMatchObject({ type: 'final', toolless: true });
  });
});

describe('사진 요청', () => {
  it('도우미가 실행 중에 사진을 요청하면 첨부한 뒤 이어서 진행한다', async () => {
    const api = createFakeAssistant({ scenario: 'files', fast: true });
    const { id } = await api.startRun({ message: '모델을 만들어 주십시오', handles: [] });
    const waiting = await until(api, id, (s) => s === 'files');
    const request = openFiles(waiting.timeline);
    expect(request).toMatchObject({ kind: 'files', purpose: 'import_photos', attached: null });
    const handle = await api.upload({ purpose: 'import_photos', files: [] });
    await api.attachFiles(id, request!.requestId, [handle]);
    const done = await until(api, id, (s) => s === 'done');
    expect(done.timeline.items.find((i) => i.kind === 'files')).toMatchObject({ attached: 1 });
    // 진행 사건은 같은 작업마다 한 줄로 합쳐진다
    expect(
      done.timeline.items.filter((i) => i.kind === 'step' && i.tool === 'get_job'),
    ).toHaveLength(1);
    // 서버가 알려 준 이름으로 별칭을 바꾼다
    expect(done.timeline.aliases).toMatchObject({ label_3f9a1c20be71: '양품' });
  });
});

describe('사용량 집계', () => {
  it('사용량 응답을 받지 못한 사내 모델은 시험 화면에서도 미확인으로 집계한다', async () => {
    const api = createFakeAssistant({ scenario: 'local-error', provider: 'local', fast: true });
    const { id } = await api.startRun({ message: '현황', handles: [] });
    await until(api, id, (s) => s === 'failed');
    const data = await api.usage();
    for (const rows of [data.items, data.byUser, data.byProject])
      expect(rows).toMatchObject([{ runs: 1, missingRuns: 1, tokens: 0 }]);
  });
  it('서버 집계를 사용자·프로젝트 이름으로 바꿔 토큰이 많은 순서로 놓는다', async () => {
    const api = createFakeAssistant({ scenario: 'idle', fast: true });
    const { id } = await api.startRun({ message: '현황', project: 'a1b2c3d4', handles: [] });
    const result = await until(api, id, (s) => s === 'done');
    expect(result.timeline.items.at(-1)).toMatchObject({ kind: 'final', usageSource: 'reported' });
    const table = usageTable(await api.usage(), {
      user: (u) => (u === 'u-admin' ? '관리자' : u),
      project: (p) => (p === 'a1b2c3d4' ? '나사 검사' : '삭제된 프로젝트'),
    });
    expect(table.runs).toBe(1);
    expect(table.tokens).toBeGreaterThan(0);
    expect(table.users[0]?.name).toBe('관리자');
    expect(table.projects[0]?.name).toBe('나사 검사');
  });
});

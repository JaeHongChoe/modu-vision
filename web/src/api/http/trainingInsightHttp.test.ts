import { describe, expect, it } from 'vitest';
import { createHttpApi } from './index';
import { composeJobId } from './mapping';

function server(routes: Record<string, unknown>) {
  const calls: { method: string; url: string }[] = [];
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({ method, url });
    const hit = routes[`${method} ${url}`];
    return new Response(JSON.stringify(hit ?? {}), { status: hit === undefined ? 404 : 200 });
  }) as typeof fetch;
  return { calls, fetchImpl };
}

const status = {
  modelId: 'job_1',
  timing: null,
  measuring: true,
  measurable: true,
  reason: null,
};

describe('학습 곡선·처리 시간 HTTP 어댑터', () => {
  it('화면의 묶은 작업 번호를 풀어 서버에는 작업 번호만 보낸다', async () => {
    const s = server({
      'GET /projects/p1/trainings/job_1/curves': { runId: 'job_1', kind: 'training', series: [] },
      'GET /projects/p1/trainings/search_p1_1/curves': {
        runId: 'search_p1_1',
        kind: 'search',
        series: [],
      },
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const insight = api.trainingInsight;
    expect(insight).toBeDefined();
    const curves = await insight!.getTrainingCurves('p1', composeJobId('p1', 'job_1'));
    expect(curves.runId).toBe('job_1');
    // 후보 시험 번호와 다른 프로젝트의 묶은 번호는 그대로 보낸다
    await insight!.getTrainingCurves('p1', 'search_p1_1');
    expect(s.calls.map((c) => c.url)).toEqual([
      '/projects/p1/trainings/job_1/curves',
      '/projects/p1/trainings/search_p1_1/curves',
    ]);
  });

  it('처리 시간은 GET으로 읽고 POST로 다시 잰다', async () => {
    const s = server({
      'GET /projects/p%201/models/job_1/timing': status,
      'POST /projects/p%201/models/job_1/timing': { ...status, measuring: false },
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.trainingInsight!.getModelTiming('p 1', 'job_1')).measuring).toBe(true);
    expect((await api.trainingInsight!.measureModelTiming('p 1', 'job_1')).measuring).toBe(false);
    expect(s.calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'GET /projects/p%201/models/job_1/timing',
      'POST /projects/p%201/models/job_1/timing',
    ]);
  });
});

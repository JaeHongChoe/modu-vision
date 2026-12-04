import { describe, expect, it } from 'vitest';
import { ApiError } from '../types';
import { createHttpApi } from './index';
import { localReadiness } from './anomalyMapping';
import { isPatchPrediction, isPatchResults, patchResults } from './patchMapping';
import type { ServerProject } from './serverTypes';

type Handler = (url: string, init: RequestInit) => unknown | Response;

function fakeServer(handler: Handler) {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({
      method,
      url,
      ...(typeof init.body === 'string' ? { body: JSON.parse(init.body) as unknown } : {}),
    });
    const out = handler(`${method} ${url}`, init);
    if (out instanceof Response) return out;
    return new Response(JSON.stringify(out), { status: 200 });
  }) as typeof fetch;
  return { calls, fetchImpl };
}

const project = (over: Partial<ServerProject> = {}): ServerProject => ({
  id: 'p1',
  name: 'n',
  task: 'anomaly',
  createdAt: null,
  variant: null,
  resume: 'photos',
  photoCount: 300,
  labels: [],
  latestJob: null,
  latestModelId: null,
  coverUrl: null,
  ...over,
});

const ph = (id: string, label: string | null) => ({
  id,
  name: `${id}.png`,
  thumbnailUrl: `/t/${id}`,
  label,
  split: null,
});

describe('양품 참조 사진 칸: 서버의 역할별 수로 쪽을 나눠 받는다', () => {
  it('칸마다 앞쪽 60장만 받고, 전체 수는 서버의 집계를 쓴다', async () => {
    const counts = {
      total: 300,
      train: 0,
      calibrationGood: 0,
      defects: 12,
      ready: false,
      reason: null,
      warnings: [],
      roleCounts: { good: 280, defect: 12, unlabeled: 8 },
    };
    const s = fakeServer((route) => {
      if (route === 'GET /projects/p1/photos/counts') return { counts, duplicateCount: 0 };
      if (route.includes('role=good'))
        return {
          items: Array.from({ length: 60 }, (_, i) => ph(`g${i}`, 'good')),
          nextCursor: 'c',
          counts,
          duplicateCount: 0,
        };
      if (route.includes('role=defect'))
        return {
          items: [ph('d1', 'defect')],
          nextCursor: null,
          counts,
          duplicateCount: 0,
        };
      if (route.includes('role=unlabeled'))
        return { items: [ph('u1', null)], nextCursor: null, counts, duplicateCount: 0 };
      throw new Error(`예상하지 못한 호출 ${route}`);
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const ds = await api.getDataset('p1');
    if (ds.kind !== 'classification') throw new Error('분류 모양이어야 한다');
    expect(ds.labels.map((l) => [l.id, l.photoIds.length, l.count])).toEqual([
      ['good', 60, 280],
      ['defect', 1, 12],
    ]);
    expect(ds.unlabeledCount).toBe(8);
    // 모든 쪽을 받지 않는다: 양품 칸은 첫 쪽(60장)에서 멈춘다.
    const goodCalls = s.calls.filter((c) => c.url.includes('role=good'));
    expect(goodCalls).toHaveLength(1);
    expect(goodCalls[0]?.url).toContain('limit=60');
  });

  it('칸을 모두 보기로 펼치면 그 칸만 이어 받는다', async () => {
    const counts = {
      total: 70,
      train: 0,
      calibrationGood: 0,
      defects: 0,
      ready: false,
      reason: null,
      warnings: [],
      roleCounts: { good: 70, defect: 0, unlabeled: 0 },
    };
    const s = fakeServer((route) => {
      if (route === 'GET /projects/p1/photos/counts') return { counts, duplicateCount: 0 };
      if (route.includes('cursor=c'))
        return {
          items: Array.from({ length: 10 }, (_, i) => ph(`h${i}`, 'good')),
          nextCursor: null,
          counts,
          duplicateCount: 0,
        };
      return {
        items: Array.from({ length: 60 }, (_, i) => ph(`g${i}`, 'good')),
        nextCursor: 'c',
        counts,
        duplicateCount: 0,
      };
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const ds = await api.loadBin?.('p1', 'good', 'all');
    if (ds?.kind !== 'classification') throw new Error('분류 모양이어야 한다');
    expect(ds.labels[0]?.photoIds).toHaveLength(70);
    expect(s.calls.some((c) => c.url.includes('role=defect'))).toBe(false);
  });
});

describe('후보 시험이 만든 모델은 지정하지 않으면 쓰지 않는다', () => {
  it('프로젝트의 latestModelId가 검증 전용 후보이면 직접 학습한 가장 최근 모델로 결과를 읽는다', async () => {
    const s = fakeServer((route) => {
      if (route === 'GET /projects/p1')
        return project({
          task: 'classification',
          variant: 'goodbad',
          latestJob: {
            id: 'job_candidate',
            kind: 'training',
            state: 'done',
            searchId: 's1',
            validationOnly: true,
          },
          latestModelId: 'job_candidate',
        });
      if (route === 'GET /projects/p1/models')
        return {
          items: [
            { id: 'job_candidate', validationOnly: true },
            { id: 'job_mine', validationOnly: false },
          ],
          activeModelId: null,
        };
      if (route.includes('/models/job_mine/results'))
        return {
          modelId: 'job_mine',
          split: 'val',
          usedForSelection: false,
          correct: 5,
          total: 5,
          mistakes: [],
          confusion: null,
        };
      throw new Error(`예상하지 못한 호출 ${route}`);
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.getResults('p1');
    expect(s.calls.some((c) => c.url.includes('/models/job_mine/results'))).toBe(true);
    expect(s.calls.some((c) => c.url.includes('/models/job_candidate/results'))).toBe(false);
  });
});

describe('실험용 패치 모델', () => {
  const raw = {
    family: 'patch',
    modelId: 'job_patch',
    task: 'detection',
    split: 'val',
    usedForSelection: true,
    stale: false,
    threshold: 0.5,
    total: 2,
    missed: 0,
    falseRejects: 0,
    review: 1,
    photos: [
      { name: 'a.png', split: 'val', defective: true, score: 0.8, verdict: 'NG', photoId: 'p_1' },
      {
        name: 'b.png',
        split: 'val',
        defective: false,
        score: 0.2,
        verdict: 'REVIEW',
        photoId: null,
      },
    ],
  };

  it('결과 응답의 family로 알아보고 사진 id로 섬네일 주소를 만든다', () => {
    expect(isPatchResults(raw)).toBe(true);
    expect(isPatchResults({ perClass: {} })).toBe(false);
    const r = patchResults(raw as never, (id) => `/t/${id}`);
    expect(r.photos[0]).toMatchObject({ photoId: 'p_1', thumbnailUrl: '/t/p_1' });
    expect(r.photos[1]?.thumbnailUrl).toBeUndefined();
    expect(r.usedForSelection).toBe(true);
  });

  it('새 사진 판정은 candidates로 알아보고 합성 JPEG를 투명 마스크로 쓰지 않는다', async () => {
    expect(isPatchPrediction({ candidates: [] })).toBe(true);
    expect(isPatchPrediction({ regions: [] })).toBe(false);
    const s = fakeServer((route) => {
      if (route === 'GET /projects/p1')
        return project({
          task: 'segmentation',
          latestJob: { id: 'job_patch', kind: 'training', state: 'done' },
          latestModelId: 'job_patch',
        });
      if (route.includes('/predict'))
        return {
          modelId: 'job_patch',
          name: 'x.png',
          score: 0.81,
          threshold: 0.5,
          verdict: 'NG',
          width: 400,
          height: 300,
          candidates: [{ x: 10, y: 20, width: 30, height: 40, area: 900, peakScore: 0.9 }],
          regions: [{ cls: 'defect', x: 10, y: 20, w: 30, h: 40, area: 900, confidence: 0.9 }],
          overlayUrl: 'data:image/jpeg;base64,AAAA',
          heatmapOverlay: 'data:image/jpeg;base64,AAAA',
          processingMs: 1234,
        };
      throw new Error(`예상하지 못한 호출 ${route}`);
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    URL.createObjectURL = () => 'blob:x';
    const j = await api.judgePhoto('p1', { file: new File(['x'], 'x.png') });
    expect(j.segmentation).toBeUndefined();
    expect(j.patch?.candidates).toHaveLength(1);
    expect(j.patch?.heatmapOverlay).toBe('data:image/jpeg;base64,AAAA');
    // 서버가 잰 처리 시간을 쓴다 (1234ms → 1.2초)
    expect(j.seconds).toBe(1.2);
  });
});

describe('학습 시작 전 점검·후보 시간 어림·모델 이름', () => {
  it('점검은 학습 경로가 아니라 preflight로 보내고 속도·고급 설정을 그대로 싣는다', async () => {
    const s = fakeServer(() => ({ device: 'cuda:0', status: 'fits', memory: null }));
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.preflightTraining('p1', '빠르게', { batchSize: 4, inputSize: 128 });
    expect(s.calls[0]).toMatchObject({
      method: 'POST',
      url: '/projects/p1/training/preflight',
      body: { speed: 'fast', advanced: { batchSize: 4, inputSize: 128 } },
    });
  });

  it('후보 시간 어림은 검증 전용 쿼리로, 모델 이름은 PATCH로 보낸다', async () => {
    const s = fakeServer((route) =>
      route.startsWith('PATCH')
        ? { id: 'job_1', name: 'x', note: null }
        : { estimatedSeconds: null, basis: null },
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.estimateCandidate('p1', { model: 'efficientnet_b3' });
    await api.describeModel('p1', 'job_1', { name: 'x', note: null });
    expect(s.calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /projects/p1/training/estimate?validationOnly=true',
      'PATCH /projects/p1/models/job_1',
    ]);
    expect(s.calls[1]?.body).toEqual({ name: 'x', note: null });
  });
});

describe('판정 기준 저장은 읽은 상태(ETag)와 함께 보낸다', () => {
  it('프로젝트를 읽을 때 받은 ETag를 If-Match로 보내고, 저장한 뒤에는 새 ETag를 받아 둔다', async () => {
    let etag = '"e1"';
    const sent: (string | undefined)[] = [];
    const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const url = String(input).replace('/api/v2', '');
      if (init.method === 'PATCH') {
        sent.push((init.headers as Record<string, string>)['If-Match']);
        etag = '"e2"';
        return new Response(JSON.stringify(project()), { status: 200 });
      }
      if (url === '/projects/p1')
        return new Response(JSON.stringify(project()), { status: 200, headers: { etag } });
      return new Response('{}', { status: 200 });
    }) as typeof fetch;
    const api = createHttpApi({ fetch: fetchImpl });
    await api.getProject('p1');
    await api.setAnomalyThreshold?.('p1', 0.7);
    await api.setAnomalyThreshold?.('p1', 0.8);
    expect(sent).toEqual(['"e1"', '"e2"']);
  });

  it('다른 곳에서 먼저 바뀌었으면 409 policy_changed를 다시 확인하라고 알린다', async () => {
    const fetchImpl = (async (_i: RequestInfo | URL, init: RequestInit = {}) =>
      init.method === 'PATCH'
        ? new Response(JSON.stringify({ code: 'policy_changed', message: 'x' }), { status: 409 })
        : new Response(JSON.stringify(project()), {
            status: 200,
            headers: { etag: '"e1"' },
          })) as typeof fetch;
    const api = createHttpApi({ fetch: fetchImpl });
    await api.getProject('p1');
    const err = await api.setAnomalyThreshold?.('p1', 0.7).catch((e: unknown) => e);
    expect((err as ApiError).code).toBe('policy_changed');
    expect((err as ApiError).message).toContain('다른 곳에서 바뀌었습니다');
  });
});

describe('라벨 내보내기와 서버 오류', () => {
  it('PNG와 LabelMe는 각각 마스크 경로로 받는다', async () => {
    const s = fakeServer(() => ({}));
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.exportMask('p1', 'p_a', 'png');
    await api.exportMask('p1', 'p_a', 'labelme');
    expect(s.calls.map((c) => c.url)).toEqual([
      '/projects/p1/photos/p_a/mask',
      '/projects/p1/photos/p_a/mask/labelme',
    ]);
  });

  it('확인하지 않은 사진의 LabelMe는 409 mask_unreviewed를 formal 문장으로 알린다', async () => {
    const s = fakeServer(
      () =>
        new Response(JSON.stringify({ code: 'mask_unreviewed', message: 'x' }), { status: 409 }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const err = await api.exportMask('p1', 'p_a', 'labelme').catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('mask_unreviewed');
    expect((err as ApiError).message).toContain('확인하지 않은 사진');
  });

  it('LabelMe 묶음 거절은 서버가 지적한 파일 경로를 문장에 넣는다', async () => {
    const s = fakeServer(
      () =>
        new Response(
          JSON.stringify({
            code: 'invalid_labelme',
            message: '잘못된 파일',
            details: { relativePath: 'a/2.json' },
          }),
          { status: 422 },
        ),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const err = await api.getDataset('p1').catch((e: unknown) => e);
    expect((err as ApiError).message).toContain('a/2.json');
    expect((err as ApiError).message).toContain('묶음 전체를 받지 않았습니다');
  });

  it('검사 기준이 바뀐 뒤의 확정은 policy_changed를 다시 확인하라고 알린다', async () => {
    const s = fakeServer(
      () => new Response(JSON.stringify({ code: 'policy_changed', message: 'x' }), { status: 409 }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const err = await api
      .decideInspection('p1', 'r1', 7, 'NG', { revision: 0, policyRevision: 'a'.repeat(64) })
      .catch((e: unknown) => e);
    expect((err as ApiError).code).toBe('policy_changed');
    expect((err as ApiError).message).toContain('다시');
  });
});

describe('이상 영역 준비 경고는 서버의 code로 화면 문장을 고른다', () => {
  it('warningCodes가 있으면 서버 문장을 읽지 않고, 없으면 이전의 문장 대응표를 쓴다', () => {
    const base = { total: 4, train: 0, calibrationGood: 0, defects: 0, ready: true, reason: null };
    expect(
      localReadiness({
        ...base,
        warnings: ['서버가 바꾼 문장'],
        warningCodes: ['no_defect_validation'],
      }).warnings[0],
    ).toContain('불량 사진이 없어 판정 기준을 실제 불량으로 확인할 수 없습니다');
    expect(
      localReadiness({ ...base, warnings: ['실제 불량으로 검증하지 못했습니다.'] }).warnings[0],
    ).toContain('불량 사진이 없어');
    expect(localReadiness({ ...base, warnings: ['모르는 경고를 확인하세요.'] }).warnings[0]).toBe(
      '모르는 경고를 확인하십시오.',
    );
  });
});

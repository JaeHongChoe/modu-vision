import { describe, expect, it } from 'vitest';
import { ApiError } from '../types';
import { result as R } from '../../messages';
import { createHttpApi } from './index';
import { Http } from './client';
import { createHttpReading } from './readingHttp';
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
      if (route.includes('photoId=g270&limit=1'))
        return { items: [ph('g270', 'good')], nextCursor: null, counts, duplicateCount: 0 };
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
    const linked = await api.getDataset('p1', 'g270');
    if (linked.kind !== 'classification') throw new Error('kind');
    expect(linked.labels[0]?.photoIds).toEqual(['g270', ...ds.labels[0]!.photoIds]);
    expect(linked.labels[0]?.count).toBe(280);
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
  it('마친 학습만 남고 모델이 없는 프로젝트에서 삭제한 모델로 검사하지 않는다', async () => {
    const s = fakeServer(() =>
      project({
        resume: 'train',
        latestJob: { id: 'job_past', kind: 'training', state: 'done' },
        latestModelId: null,
        activeModelId: null,
      }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect(await api.getProject('p1')).toMatchObject({
      status: 'draft',
      latestModelId: null,
      jobId: 'p1~job_past',
    });
    await expect(api.getResults('p1')).rejects.toMatchObject({ code: 'model-not-ready' });
    await expect(
      api.startInspection('p1', { kind: 'folder', folder: '시험' }),
    ).rejects.toMatchObject({ code: 'model-not-ready' });
    await expect(
      api.startInspection(
        'p1',
        { kind: 'upload', files: [] },
        { modelId: 'job_past', trial: true },
      ),
    ).rejects.toMatchObject({ code: 'inspection_policy_changed' });
    expect(s.calls.map((c) => c.url)).toEqual(Array(4).fill('/projects/p1'));
  });

  it('주소의 모델과 다른 평가를 보내면 사진과 수를 모두 거부한다', async () => {
    const s = fakeServer((route) => {
      if (route === 'GET /projects/p1') return project({ activeModelId: 'job_old' });
      if (route === 'GET /projects/p1/models/job_new/results') return { modelId: 'job_old' };
      throw Error(route);
    });
    await expect(
      createHttpApi({ fetch: s.fetchImpl }).getResults('p1', undefined, 'job_new'),
    ).rejects.toMatchObject({ message: R.modelChanged });
  });

  it('목록보다 평가가 먼저 도착해도 평가를 읽는 사이에 바뀐 운영 모델과 섞지 않는다', async () => {
    for (const active of ['job_new', 'job_old']) {
      let fetched = false;
      const s = fakeServer((route) => {
        if (route === 'GET /projects/p1')
          return project({ latestModelId: 'job_old', activeModelId: fetched ? active : null });
        if (route !== 'GET /projects/p1/models/job_old/results') throw Error(route);
        fetched = true;
        return { inputFormatBlocked: true };
      });
      await expect(createHttpApi({ fetch: s.fetchImpl }).getResults('p1')).rejects.toMatchObject({
        code: 'inspection_policy_changed',
        message: R.modelChanged,
      });
      expect(s.calls.map((c) => c.url)).toEqual([
        '/projects/p1',
        '/projects/p1/models/job_old/results',
        '/projects/p1',
      ]);
    }
  });

  it('선택을 읽은 직후 지운 모델은 별도 평가 요약으로만 열며 다시 판정할 자료는 넘기지 않는다', async () => {
    const saved = {
      modelId: 'job_old',
      deletedAt: '2026-12-10T10:00:00Z',
      total: 18,
      correct: 17,
      split: 'test',
    };
    const s = fakeServer((route) =>
      route === 'GET /projects/p1'
        ? project({ latestModelId: 'job_old' })
        : { ...saved, operatingEvidence: {}, photos: [{}] },
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(api.getResults('p1')).rejects.toMatchObject({ code: 'model_deleted' });
    await expect(api.getDeletedModelSummary!('p1', 'job_old')).resolves.toEqual(saved);
    await expect(api.getDeletedModelSummary!('p1', 'job_other')).rejects.toMatchObject({
      code: 'model_changed',
    });
    expect(s.calls.map((c) => c.url)).toEqual([
      '/projects/p1',
      '/projects/p1/models/job_old/results',
      '/projects/p1/models/job_old/results',
      '/projects/p1/models/job_other/results',
    ]);
  });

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
    expect((await api.getProject('p1')).latestModelId).toBe('job_mine');
    expect((await api.getResults('p1')).selection).toEqual({ modelId: 'job_mine', trial: true });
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

  it('검증 사진의 위치 후보는 고정된 당시 사진 좌표로 열고 원본 권한이 없으면 미리 보기만 사용한다', () => {
    const candidate = { x: 32, y: 10, width: 16, height: 16, area: 230, peakScore: 0.7 };
    const row = {
      ...raw.photos[0],
      width: 4096,
      height: 800,
      candidates: [candidate],
      heatmapUrl: '/heatmaps/' + 'a'.repeat(64),
    };
    const file = (id: string, kind: string) => `/${id}/${kind}`;
    const get = (manifestDigest: string | null, canExport = false) =>
      patchResults(
        { ...raw, photos: [row], manifestDigest, stale: true } as never,
        file,
        canExport,
        (key) => '/heat/' + key,
      ).photos[0]!;
    const readonly = get('digest');
    expect(readonly.evidence?.original).toEqual({ width: 4096, height: 800, url: '/p_1/preview' });
    expect(readonly.heatmapUrl).toBe('/heat/' + 'a'.repeat(64));
    expect(readonly.candidates).toEqual([candidate]);
    expect(get('digest', true).evidence?.original?.url).toBe('/p_1/original');
    expect(get(null).evidence).toBeUndefined();
    expect(get(null).thumbnailUrl).toBeUndefined();
  });
  it('위치 후보의 점수가 높고 사진 점수가 낮을 때 위치 후보가 없다고 하지 않는다', async () => {
    const service = fakeServer((route) => {
      if (route === 'GET /projects/p1')
        return project({ task: 'segmentation', latestModelId: 'm' });
      if (route === 'POST /projects/p1/models/m/predict')
        return {
          score: 0.639,
          threshold: 0.64236,
          verdict: 'REVIEW',
          reason: 'automatic_pass_suspended',
          candidates: [{ x: 112, y: 64, width: 16, height: 16, area: 256, peakScore: 0.698 }],
          originalUrl: '/api/v2/projects/p1/models/m/explanations/uploads/image',
          width: 224,
          height: 224,
        };
      throw new Error(route);
    });
    const judged = await createHttpApi({ fetch: service.fetchImpl }).judgePhoto('p1', {
      file: new File(['a'], '단면.png'),
    });
    expect(judged.patch?.candidates[0]?.peakScore).toBe(0.698);
    expect(judged.reason).toContain('사진 점수가 불합격 기준보다 낮습니다.');
    expect(judged.reason).not.toContain('후보가 없');
  });

  it('결과 응답의 family로 알아보고 사진 id로 섬네일 주소를 만든다', () => {
    expect(isPatchResults(raw)).toBe(true);
    expect(isPatchResults({ perClass: {} })).toBe(false);
    const r = patchResults(raw as never, (id) => `/t/${id}`);
    expect(r.photos[0]).toMatchObject({ photoId: 'p_1', thumbnailUrl: '/t/p_1' });
    expect(r.photos[1]?.thumbnailUrl).toBeUndefined();
    expect(r.usedForSelection).toBe(true);
  });

  it.each([
    ['단면.tif', [73, 73, 42, 0], 512],
    ['단면.png', [77, 77, 0, 42], 4096],
    ['단면.tiff', [73, 73, 43, 0], 512],
  ] as const)(
    '브라우저가 직접 열 수 없는 TIFF %s를 판정한 모델의 그림으로 보여 준다',
    async (name, header, width) => {
      const originalUrl = '/api/v2/projects/p1/models/model/explanations/uploads/image';
      const s = fakeServer((route) => {
        if (route === 'GET /projects/p1')
          return project({ task: 'classification', latestModelId: 'model' });
        if (route === 'POST /projects/p1/models/model/predict?explain=true')
          return {
            originalUrl,
            width,
            height: 128,
            prediction: '흠집',
            confidence: 0.81,
            verdict: 'NG',
          };
        throw new Error(`예상하지 못한 호출 ${route}`);
      });
      const file = new File([new Uint8Array(header)], name);
      const api = createHttpApi({ fetch: s.fetchImpl });
      const { photo } = await api.judgePhoto('p1', { file });
      expect(photo.url).toBe(originalUrl);
      expect(photo.original).toEqual({ url: originalUrl, width, height: 128 });
      expect(photo.preview).toBe(width > 2048 ? originalUrl : undefined);
      const reading = createHttpReading(new Http({ fetch: s.fetchImpl }));
      expect((await reading.readPhoto('p1', 'model', file)).originalUrl).toBe(originalUrl);
    },
  );

  it('TIFF 판정과 문자 읽기는 사진을 서버에 남기지 않는 미리 보기를 요청한다', async () => {
    const originalUrl = 'data:image/png;base64,iVBORw0KGgo=';
    const requested: FormDataEntryValue[] = [];
    const s = fakeServer((route, { body }) => {
      if (route === 'GET /projects/p1')
        return project({ task: 'classification', latestModelId: 'model' });
      if (
        route === 'POST /projects/p1/models/model/predict?explain=true' &&
        body instanceof FormData
      ) {
        requested.push(...body.getAll('preview'));
        return {
          originalUrl,
          width: 384,
          height: 256,
          prediction: '흠집',
          confidence: 0.81,
          verdict: 'NG',
        };
      }
      throw new Error(`예상하지 못한 호출 ${route}`);
    });
    const file = new File([new Uint8Array([73, 73, 42, 0])], '단면.tif');
    const { photo } = await createHttpApi({ fetch: s.fetchImpl }).judgePhoto('p1', { file });
    expect(photo.url).toBe(originalUrl);
    const reading = createHttpReading(new Http({ fetch: s.fetchImpl }));
    expect((await reading.readPhoto('p1', 'model', file)).originalUrl).toBe(originalUrl);
    expect(requested).toEqual(['inline', 'inline']);
  });

  it('시험 순간의 운영 모델과 처리 시간 출처, 박스가 없어도 재검인 이유를 보존한다', async () => {
    let activeModelId: string | null = null;
    let processingMs: number | undefined = 39;
    const s = fakeServer((route) => {
      if (route === 'GET /projects/p1')
        return project({ task: 'detection', latestModelId: 'det', activeModelId });
      if (route === 'POST /projects/p1/models/det/predict')
        return {
          modelId: 'det',
          verdict: 'REVIEW',
          reason: 'unverified_empty_detection',
          name: 'x.png',
          width: 200,
          height: 200,
          boxes: [],
          processingMs,
        };
      throw new Error(`예상하지 못한 호출 ${route}`);
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const input = { file: new File(['x'], 'x.png') };
    URL.createObjectURL = () => 'blob:x';
    const first = await api.judgePhoto('p1', input);
    activeModelId = 'det';
    processingMs = undefined;
    const second = await api.judgePhoto('p1', input);
    expect(first.trial).toBe(true);
    expect(second.trial).toBe(false);
    expect(first.reason).toContain('불량이 없다고 판단할 근거가 부족합니다');
    expect(first.reason).not.toContain('0곳을 찾았습니다');
    expect(first.seconds).toBe(0.039);
    expect(R.seconds(first.seconds!, first.roundTrip)).toBe('판정 시간 0.1초 미만');
    expect(R.seconds(second.seconds!, second.roundTrip)).toContain('전송 포함 응답 시간');
    expect(R.seconds(0.1)).toBe('판정 시간 0.1초');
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
    await api.estimateAutomatic('p1', 2);
    await api.describeModel('p1', 'job_1', { name: 'x', note: null });
    expect(s.calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /projects/p1/training/estimate?validationOnly=true',
      'POST /projects/p1/training/estimate?automaticRuns=2',
      'PATCH /projects/p1/models/job_1',
    ]);
    expect(s.calls[2]?.body).toEqual({ name: 'x', note: null });
  });
});

describe('판정 기준 저장은 읽은 상태(ETag)와 함께 보낸다', () => {
  it('저장 응답의 설정 번호를 바로 사용하고 관련 없는 재조회를 기다리지 않는다', async () => {
    const calls: [string, string | null][] = [];
    const fetchImpl = (async (_i: RequestInfo | URL, init: RequestInit = {}) => {
      const method = init.method ?? 'GET';
      calls.push([method, new Headers(init.headers).get('If-Match')]);
      const saved = method === 'PATCH';
      return new Response(
        JSON.stringify(project({ task: 'classification', normalLabel: saved ? '양품' : null })),
        {
          headers: { etag: saved ? '"after"' : '"before"' },
        },
      );
    }) as typeof fetch;
    const api = createHttpApi({ fetch: fetchImpl });
    const opened = await api.getProject('p1');
    const saved = await api.setNormalLabel('p1', '양품', opened.settingsRevision ?? null);
    expect(saved.normalLabel).toBe('양품');
    await api.setNormalLabel('p1', null, saved.settingsRevision ?? null);
    expect(calls).toEqual([
      ['GET', null],
      ['PATCH', '"before"'],
      ['PATCH', '"after"'],
    ]);
  });
  it('양품 이름표는 이름표와 사진 수를 센 때의 번호로만 저장하고 나중에 읽은 번호로 대신하지 않는다', async () => {
    const sent: (string | null)[] = [];
    const counts = {
      total: 0,
      train: 0,
      val: 0,
      test: 0,
      unlabeled: 0,
      labels: { 원형: 0, 찍힘: 0 },
    };
    const fetchImpl = (async (i: RequestInfo | URL, init: RequestInit = {}) => {
      if (String(i).endsWith('/photos/counts'))
        return Response.json(
          { counts, duplicateCount: 0 },
          { headers: { 'x-mv-settings-revision': '"counted"' } },
        );
      if (init.method === 'PATCH') sent.push(new Headers(init.headers).get('If-Match'));
      return Response.json(project({ task: 'classification' }), {
        headers: { etag: '"read-later"' },
      });
    }) as typeof fetch;
    const api = createHttpApi({ fetch: fetchImpl });
    const shown = await api.getDataset('p1');
    await api.getProject('p1');
    if (shown.kind !== 'classification') throw new Error(shown.kind);
    await api.setNormalLabel('p1', '원형', shown.settingsRevision);
    await api.setNormalLabel('p1', '원형', null);
    expect(sent).toEqual(['"counted"', null]);
  });
  it('목표와 표본을 한 번에 저장할 때 다른 조회가 와도 편집 시점의 수정 번호를 보낸다', async () => {
    let etag = '"opened"';
    const writes: Array<[string | null, unknown]> = [];
    const fetchImpl = (async (_: RequestInfo | URL, init: RequestInit = {}) => {
      if (init.method === 'PATCH') {
        writes.push([new Headers(init.headers).get('If-Match'), JSON.parse(String(init.body))]);
        etag = '"saved"';
      }
      return new Response(JSON.stringify(project({ task: 'classification' })), {
        headers: { etag },
      });
    }) as typeof fetch;
    const api = createHttpApi({ fetch: fetchImpl });
    const opened = await api.getProject('p1');
    etag = '"other"';
    await api.getProject('p1');
    const initial = {
      fieldAuditPercent: 5,
      fieldPendingHours: 24,
      goodOnlyStartingMode: 'hold_until_verified' as const,
    };
    const fieldSettings = { ...initial, expected: initial, fieldPendingHours: 12 };
    const saved = await api.setPassTargets!(
      'p1',
      {
        missRateTarget: 0.001,
        expectedRevision: opened.settingsRevision,
        fieldSettings,
      },
      opened.policyRevision,
    );
    expect(writes).toEqual([['"opened"', { missRateTarget: 0.001, fieldSettings }]]);
    expect(saved.settingsRevision).toBe('"saved"');
  });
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
    // 다른 탭의 더 최근 설정이 있어도, 먼저 연 확인 창에서 읽은 기준을 대조한다.
    await api.setAnomalyThreshold?.('p1', 0.75, '"e1"');
    expect(sent.at(-1)).toBe('"e1"');
  });

  it('검출 평가 실패를 개별 사진 오류와 구분해 변경이 저장되지 않았음을 알린다', async () => {
    const failure = { code: 'threshold_evaluation_failed', message: '내부 평가 파일 이름' };
    const api = createHttpApi({
      fetch: async () => new Response(JSON.stringify(failure), { status: 502 }),
    });
    const error = await api.setAnomalyThreshold?.('p1', 0.59, '"e1"').catch((e: unknown) => e);
    expect(error).toMatchObject({ code: failure.code });
    expect((error as ApiError).message).toContain('변경 사항을 저장하지 않았습니다.');
    expect((error as ApiError).message).toContain('쓰기 권한');
    expect((error as ApiError).message).not.toContain(failure.message);
  });

  it('자동 합격 목표는 중간에 한 번 더 조회해도 편집을 시작한 시점의 버전으로 저장한다', async () => {
    let etag = '"first"';
    const sent: (string | null)[] = [];
    const s = fakeServer((_, init) => {
      if (init.method === 'PATCH') {
        sent.push(new Headers(init.headers).get('if-match'));
        return new Response(JSON.stringify({ code: 'policy_changed', message: 'x' }), {
          status: 409,
        });
      }
      return Response.json(project(), { headers: { etag } });
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const original = await api.getProject('p1');
    etag = '"later"';
    await api.getProject('p1');
    const targets = { missRateTarget: 0.1 };
    await expect(api.setPassTargets!('p1', targets, original.policyRevision)).rejects.toMatchObject(
      {
        code: 'policy_changed',
      },
    );
    expect(sent).toEqual(['"first"']);
    await expect(api.setPassTargets!('p1', targets, undefined)).rejects.toMatchObject({
      code: 'policy_version_missing',
    });
    expect(sent).toHaveLength(1);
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

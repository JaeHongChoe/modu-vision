import { describe, expect, it } from 'vitest';
import { createHttpApi } from './index';

function server(routes: Record<string, unknown>) {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({
      method,
      url,
      ...(typeof init.body === 'string' ? { body: JSON.parse(init.body) as unknown } : {}),
    });
    const hit = routes[`${method} ${url}`];
    return new Response(JSON.stringify(hit ?? {}), { status: hit === undefined ? 404 : 200 });
  }) as typeof fetch;
  return { calls, fetchImpl };
}

describe('화질 개선 HTTP 어댑터', () => {
  it('프로젝트 유형 image_enhancement를 사진 복원으로 만들고 읽는다', async () => {
    const s = server({
      'POST /projects': {
        id: 'p1',
        name: '복원',
        task: 'image_enhancement',
        createdAt: null,
        variant: null,
        resume: 'photos',
        photoCount: 0,
        labels: [],
        latestJob: null,
        latestModelId: null,
        coverUrl: null,
      },
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const p = await api.createProject({ task: 'enhancement', name: '복원' });
    expect(p.task).toBe('enhancement');
    expect(s.calls[0]?.body).toEqual({ name: '복원', task: 'image_enhancement' });
  });

  it('레시피는 PUT {recipe}로 설정하고 null로 끈다', async () => {
    const s = server({
      'PUT /projects/p1/enhancement/recipe': {
        recipe: { name: 'a', method: 'illumination', gamma: 0.7, scale: 1, version: 1 },
      },
      'GET /projects/p1/enhancement/recipe': { recipe: null },
    });
    const site = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!site) throw new Error('site');
    const r = await site.setEnhancementRecipe('p1', {
      name: 'a',
      method: 'illumination',
      gamma: 0.7,
    });
    expect(r?.gamma).toBe(0.7);
    expect(s.calls[0]).toMatchObject({
      method: 'PUT',
      body: { recipe: { method: 'illumination' } },
    });
    expect(await site.getEnhancementRecipe('p1')).toBeNull();
  });

  it('전처리를 설정하거나 끌 때 다른 값이 오면 저장했다고 알리지 않는다', async () => {
    const requested = { name: 'a', method: 'illumination', gamma: 0.7 } as const;
    const s = server({
      'PUT /projects/p1/enhancement/recipe': { recipe: { ...requested, gamma: 1.4 } },
      'PUT /projects/p2/enhancement/recipe': { recipe: null },
      'GET /projects/p1/enhancement/recipe': {},
      'GET /projects/p2/enhancement/recipe': { recipe: { method: 'unknown' } },
    });
    const site = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!site) throw new Error('site');
    await expect(site.setEnhancementRecipe('p1', requested)).rejects.toMatchObject({
      code: 'enhancement_setting_mismatch',
    });
    await expect(site.setEnhancementRecipe('p1', null)).rejects.toMatchObject({
      code: 'enhancement_setting_mismatch',
    });
    await expect(site.setEnhancementRecipe('p2', requested)).rejects.toMatchObject({
      code: 'enhancement_setting_mismatch',
    });
    expect(await site.setEnhancementRecipe('p2', null)).toBeNull();
    for (const project of ['p1', 'p2'])
      await expect(site.getEnhancementRecipe(project)).rejects.toMatchObject({
        code: 'enhancement_setting_invalid',
      });
  });

  it('미리보기의 원본 주소는 서버 경로로, 파생 사진은 데이터 주소 그대로 돌려준다', async () => {
    const s = server({
      'POST /projects/p1/enhancement/preview': {
        sourcePhotoId: 'ph1',
        originalUrl: '/api/v2/projects/p1/photos/ph1/original',
        enhancedUrl: 'data:image/png;base64,AAAA',
        derived: true,
        label: '화질 개선 · 파생 사진',
        recipe: { name: 'a', method: 'denoise', strength: 4, scale: 1, version: 1 },
      },
    });
    const site = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!site) throw new Error('site');
    const p = await site.previewEnhancement('p1', 'ph1', { name: 'a', method: 'denoise' });
    expect(p.originalUrl).toBe('/api/v2/projects/p1/photos/ph1/original');
    expect(p.enhancedUrl).toMatch(/^data:image\/png/);
    expect(p.label).toBe('화질 개선 · 파생 사진');
  });

  it('복원 모델 목록은 family가 image_enhancement인 것만, 결과는 검증·시험 수치로 읽는다', async () => {
    const scores = { psnrDb: 15, ssim: 0.6, laplacianVariance: 200 };
    const after = { psnrDb: 26, ssim: 0.7, laplacianVariance: 230 };
    const s = server({
      'GET /projects/p1/models?kind=restoration&limit=100&offset=0': {
        items: [
          {
            id: 'job_enhance_a',
            family: 'image_enhancement',
            createdAt: 100,
            splitCounts: { train: 4, val: 1, test: 1 },
          },
          { id: 'job_class', family: 'classification', createdAt: 90 },
        ],
      },
      'GET /projects/p1/models/job_enhance_a/results': {
        modelId: 'job_enhance_a',
        trainingOptions: {
          epochs: 8,
          degradation: { blurSigma: 1.2, noiseSigma: 5, light: 0.65, downscale: 2 },
        },
        restorationMetrics: {
          val: { total: 1, before: scores, after },
          test: { total: 1, before: scores, after },
        },
        restorationPhotos: [
          { split: 'val', highPhotoId: 'h', lowPhotoId: null, before: scores, after },
        ],
      },
    });
    const site = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!site) throw new Error('site');
    expect((await site.listRestorationModels('p1')).map((m) => m.id)).toEqual(['job_enhance_a']);
    const r = await site.getRestorationResults('p1', 'job_enhance_a');
    expect(r.test?.after.psnrDb).toBe(26);
    expect(r.degradation?.light).toBe(0.65);
    expect(r.photos).toHaveLength(1);
  });

  it('검사 프로젝트에서도 이전 복원 모델까지 종류를 지정해 읽는다', async () => {
    const models = Array.from({ length: 101 }, (_, i) => ({
      id: `restore-${i}`,
      family: 'image_enhancement',
      createdAt: 200 - i,
    }));
    const s = server({
      'GET /projects/p1/models?kind=restoration&limit=100&offset=0': {
        items: models.slice(0, 100),
      },
      'GET /projects/p1/models?kind=restoration&limit=100&offset=100': { items: models.slice(100) },
    });
    const site = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!site) throw new Error('site');
    expect((await site.listRestorationModels('p1')).map((m) => m.id)).toEqual(
      models.map((m) => m.id),
    );
  });

  it('다른 모델·사진이나 보정 설정이 돌아오면 선택한 대상의 결과로 쓰지 않는다', async () => {
    const requested = { name: '감마 보정', method: 'illumination' as const, gamma: 0.7 };
    const recipe = { ...requested, scale: 1, version: 1 };
    const c = { total: 4, defects: 2, missed: 0, falseRejects: 0, review: 0 };
    const cmp = { before: c, after: c, newMisses: 0, recoveredMisses: 0, changed: 0, changes: [] };
    const result = {
      modelId: 'm1',
      recipe,
      validation: cmp,
      test: cmp,
      recommended: false,
      reason: 'no_consistent_benefit',
    };
    for (const wrong of [
      { modelId: 'm2' },
      { recipe: { ...recipe, gamma: 1.9 } },
      { recipe: { ...recipe, method: 'clahe' } },
    ]) {
      const s = server({
        'POST /projects/p1/models/m1/enhancement/audit': { ...result, ...wrong },
      });
      const site = createHttpApi({ fetch: s.fetchImpl }).site!;
      await expect(site.auditEnhancement('p1', 'm1', requested)).rejects.toThrow(
        '요청한 모델 또는 보정 설정과 다릅니다',
      );
    }
    const preview = {
      sourcePhotoId: 'ph1',
      recipe,
      originalUrl: '/api/v2/projects/p1/photos/ph1/original',
      enhancedUrl: 'data:image/png;base64,AAAA',
    };
    for (const wrong of [{ sourcePhotoId: 'ph2' }, { recipe: { ...recipe, gamma: 1.9 } }]) {
      const s = server({ 'POST /projects/p1/enhancement/preview': { ...preview, ...wrong } });
      const site = createHttpApi({ fetch: s.fetchImpl }).site!;
      await expect(site.previewEnhancement('p1', 'ph1', requested)).rejects.toThrow(
        '요청한 사진 또는 보정 설정과 다릅니다',
      );
    }
  });

  it('감사는 레시피를 본문으로 보내고 분할별 비교를 돌려준다', async () => {
    const counts = { total: 17, defects: 5, missed: 0, falseRejects: 12, review: 1, meanMs: 7 };
    const cmp = {
      before: counts,
      after: { ...counts, missed: 1 },
      changes: [
        { photoId: 'p3', before: 'NG', after: 'OK', defective: true },
        { photoId: 'p8', before: 'NG', after: 'REVIEW', defective: false },
      ],
      changed: 2,
      newMisses: 1,
      recoveredMisses: 0,
    };
    const s = server({
      'POST /projects/p1/models/m1/enhancement/audit': {
        modelId: 'm1',
        splitDigest: 'd',
        warmupPerMethod: 1,
        device: { kind: 'cpu', provider: 'CPUExecutionProvider' },
        photoSize: { width: 640, height: 480 },
        photoSizesVary: false,
        recipe: { name: 'c', method: 'clahe' },
        validation: cmp,
        test: cmp,
        recommended: false,
        reason: 'missed_defects_increased',
      },
    });
    const site = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!site) throw new Error('site');
    const a = await site.auditEnhancement('p1', 'm1', { name: 'c', method: 'clahe' });
    expect(a.reason).toBe('missed_defects_increased');
    expect(a.warmupPerMethod).toBe(1);
    expect(a.device?.kind).toBe('cpu');
    expect(a.photoSize).toEqual({ width: 640, height: 480 });
    expect(a.photoSizesVary).toBe(false);
    expect(a.validation.newMisses).toBe(1);
    expect(a.validation.changes).toEqual(cmp.changes);
    expect(a.test.changes).toEqual(cmp.changes);
    expect(s.calls[0]?.body).toEqual({ name: 'c', method: 'clahe' });
  });

  it('복원 학습은 /enhancement/training에 쌍과 설정을 보낸다', async () => {
    const s = server({
      'POST /projects/p1/enhancement/training': {
        id: 'job_enhance_a',
        kind: 'training',
        state: 'queued',
        stage: 'queued',
      },
      'GET /projects/p1/jobs/job_enhance_a': {
        id: 'job_enhance_a',
        kind: 'training',
        state: 'running',
        stage: 'running',
      },
    });
    const site = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!site) throw new Error('site');
    const job = await site.startRestoration('p1', {
      pairs: [{ highPhotoId: 'h', scene: 's' }],
      epochs: 8,
      seed: 42,
      learningRate: 0.001,
    });
    expect(job).toEqual({ id: 'job_enhance_a', state: 'queued', error: null });
    expect((await site.getRestorationJob('p1', 'job_enhance_a')).state).toBe('running');
  });
});

describe('모델 목록과 복원 모델', () => {
  it('검사 프로젝트의 모델 목록에는 사진 쌍 복원 모델이 들어가지 않는다', async () => {
    const s = server({
      'GET /projects/p1/models': {
        activeModelId: null,
        items: [
          { id: 'job_enhance_a', family: 'image_enhancement', createdAt: 100 },
          { id: 'job_class', family: 'classification', createdAt: 90 },
        ],
      },
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.listModels('p1')).items.map((m) => m.id)).toEqual(['job_class']);
  });
});

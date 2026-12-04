import { describe, expect, it } from 'vitest';
import { ApiError } from '../types';
import { createFakeApi } from './index';

async function setup(task: 'goodbad' | 'location' | 'enhancement', options = {}) {
  const api = createFakeApi({ speedUp: 100, ...options });
  const site = api.site;
  if (!site) throw new Error('site');
  const p =
    task === 'enhancement'
      ? await api.createProject({ task, name: '복원' })
      : await api.createSampleProject();
  if (task === 'enhancement') await api.importPhotos(p.id, {});
  if (task === 'location') {
    const q = await api.createProject({ task, name: '검출' });
    await api.importPhotos(q.id, {});
    return { api, site, id: q.id };
  }
  return { api, site, id: p.id };
}

describe('가짜 화질 개선', () => {
  it('사진 복원 프로젝트는 올린 사진을 목록으로 돌려준다', async () => {
    const { site, id } = await setup('enhancement');
    const photos = await site.listEnhancementPhotos(id);
    expect(photos).toHaveLength(12);
    expect(photos[0]?.thumbnailUrl).toMatch(/^data:image/);
  });

  it('카탈로그는 RealESRNet을 설치하지 않은 서버로 시작하고 사진 쌍 복원은 학습할 수 있다', async () => {
    const { site, id } = await setup('goodbad');
    const c = await site.getEnhancementCatalogue(id);
    expect(c.models).toHaveLength(10);
    expect(c.models.find((m) => m.model === 'realesrnet')?.engineAvailable).toBe(false);
    expect(c.models.find((m) => m.model === 'restoration')?.trainable).toBe(true);
  });

  it('검사 전처리: 기본은 꺼짐, 설정하면 읽히고 null로 끈다', async () => {
    const { site, id } = await setup('goodbad');
    expect(await site.getEnhancementRecipe(id)).toBeNull();
    const r = await site.setEnhancementRecipe(id, {
      name: '어둡게',
      method: 'illumination',
      gamma: 0.7,
    });
    expect(r?.method).toBe('illumination');
    expect((await site.getEnhancementRecipe(id))?.name).toBe('어둡게');
    expect(await site.setEnhancementRecipe(id, null)).toBeNull();
    expect(await site.getEnhancementRecipe(id)).toBeNull();
  });

  it('검출은 크기를 바꾸는 방법과 설치하지 않은 학습형을 거절한다', async () => {
    const { site, id } = await setup('location');
    await expect(
      site.setEnhancementRecipe(id, { name: 'x', method: 'bicubic', scale: 2 }),
    ).rejects.toMatchObject({ code: 'enhancement_geometry' });
    const g = await setup('goodbad');
    await expect(
      g.site.setEnhancementRecipe(g.id, { name: 'x', method: 'realesrnet' }),
    ).rejects.toMatchObject({ code: 'enhancement_graph_unavailable' });
  });

  it('미리보기는 원본과 파생 사진을 주고 파생 표시 문구를 붙인다', async () => {
    const { site, id } = await setup('enhancement');
    const [photo] = await site.listEnhancementPhotos(id);
    const p = await site.previewEnhancement(id, photo?.id ?? '', { name: 'x', method: 'denoise' });
    expect(p.originalUrl).toBe(photo?.thumbnailUrl);
    expect(decodeURIComponent(p.enhancedUrl)).toContain('ENHANCED / DERIVED');
    expect(p.label).toBe('화질 개선 · 파생 사진');
  });

  it('복원 학습: 장면이 6개 미만이면 거절하고, 6개면 끝나서 전후 수치가 나온다', async () => {
    const { site, id } = await setup('enhancement');
    const photos = await site.listEnhancementPhotos(id);
    const pairs = (n: number) =>
      photos.slice(0, n).map((p, i) => ({ highPhotoId: p.id, scene: `s${i}` }));
    const base = { epochs: 8, seed: 42, learningRate: 0.001 };
    await expect(
      site.startRestoration(id, {
        ...base,
        pairs: pairs(5),
        degradation: { blurSigma: 1.2, noiseSigma: 5, light: 0.65, downscale: 2 },
      }),
    ).rejects.toBeInstanceOf(ApiError);
    const job = await site.startRestoration(id, {
      ...base,
      pairs: pairs(6),
      degradation: { blurSigma: 1.2, noiseSigma: 5, light: 0.65, downscale: 2 },
    });
    expect(['queued', 'running']).toContain((await site.getRestorationJob(id, job.id)).state);
    await new Promise((r) => setTimeout(r, 60));
    expect((await site.getRestorationJob(id, job.id)).state).toBe('done');
    const models = await site.listRestorationModels(id);
    expect(models).toHaveLength(1);
    const res = await site.getRestorationResults(id, models[0]?.id ?? '');
    expect(res.test?.after.psnrDb).toBeGreaterThan(res.test?.before.psnrDb ?? 99);
    expect(res.degradation).not.toBeNull();
  });

  it('검사 영향: 미검이 늘어나는 방법은 서버도 추천하지 않는다', async () => {
    const { site, id } = await setup('goodbad');
    const bad = await site.auditEnhancement(id, 'm', { name: 'c', method: 'clahe' });
    expect(bad.recommended).toBe(false);
    expect(bad.validation.after.missed).toBeGreaterThan(bad.validation.before.missed ?? 0);
    const good = await site.auditEnhancement(id, 'm', { name: 'g', method: 'illumination' });
    expect(good.recommended).toBe(true);
  });
});

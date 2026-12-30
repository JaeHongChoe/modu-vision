import { describe, expect, it } from 'vitest';
import { createFakeTrends } from './trends';

const make = (scene = '') =>
  createFakeTrends({
    scene,
    speedUp: 1000,
    activeModel: () => 'model1',
    photoUrls: () => ['a.png'],
  });

describe('가짜 운영 추이', () => {
  it('하루 합계가 기간 합계와 맞고, 기간 길이만큼 날이 있습니다', async () => {
    const api = make();
    const r = await api.trends('p1', 30);
    expect(r.days).toHaveLength(30);
    const sum = (k: 'total' | 'passed' | 'failed' | 'pending' | 'routed') =>
      r.days.reduce((a, d) => a + d[k], 0);
    expect(sum('total')).toBe(r.totals.total);
    expect(sum('failed')).toBe(r.failedPhotos);
    expect(sum('passed') + sum('failed') + sum('pending')).toBe(r.totals.total);
    expect(r.pareto.reduce((a, p) => a + p.count, 0)).toBe(r.failedPhotos);
    expect(r.hold!.confirmedFail).toBe(1);
    expect(r.hold!.misses).toHaveLength(1);
    expect(r.days.at(-1)!.day).toBe(r.end);
  });

  it('1년은 366일을 주고, 기록이 없는 장면은 0장입니다', async () => {
    expect((await make().trends('p1', 365)).days).toHaveLength(365);
    const empty = await make('empty').trends('p1', 30);
    expect(empty.totals.total).toBe(0);
    expect(empty.hold!.held).toBe(0);
    expect((await make('none').trends('p1', 7)).hold).toBeNull();
  });

  it('이번 버전의 장면에서는 합격한 사진을 모두 사람이 보았습니다', async () => {
    const { days } = await make('closed-release').trends('p1', 30);
    // 사람이 보지 않은 사진은 모델이 불합격으로 답한 것뿐이다
    for (const d of days) expect(d.total - d.routed).toBeLessThanOrEqual(d.failed);
  });

  it('검색은 부품 번호 앞부분, 사진 이름 어디든, 불량 종류와 보류 판단으로 거릅니다', async () => {
    const api = make();
    const all = await api.search('p1', { q: 'cam', limit: 200 });
    expect(all.items.length).toBeGreaterThan(50);
    const part = all.items.find((d) => d.partId)!.partId!;
    const byPart = await api.search('p1', { q: part.slice(0, 8), field: 'part' });
    expect(byPart.items.every((d) => d.partId?.startsWith(part.slice(0, 8)))).toBe(true);
    const byName = await api.search('p1', { q: '_0001', field: 'name' });
    expect(byName.items.every((d) => d.name.includes('_0001'))).toBe(true);
    const typed = await api.search('p1', { defectType: '긁힘', limit: 200 });
    expect(typed.items.length).toBeGreaterThan(0);
    expect(typed.items.every((d) => d.verdict === '불합격')).toBe(true);
    const missed = await api.search('p1', { held: true, verdict: '불합격' });
    expect(missed.items).toHaveLength(1);
    const firstMiss = (await api.trends('p1', 30)).hold!.misses[0]!;
    expect(missed.items[0]).toMatchObject({
      decisionId: firstMiss.decisionId,
      name: firstMiss.name,
      time: firstMiss.time,
      modelId: 'model1',
    });
    expect((await api.search('p1', { held: true, modelId: 'other' })).items).toHaveLength(0);
    const first = await api.search('p1', { q: 'cam', limit: 10 });
    const next = await api.search('p1', { q: 'cam', limit: 10, after: first.nextCursor! });
    expect(next.items[0]!.decisionId).not.toBe(first.items[0]!.decisionId);
  });
});

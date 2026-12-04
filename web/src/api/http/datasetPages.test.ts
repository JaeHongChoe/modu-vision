import { describe, expect, it } from 'vitest';
import { appendPage } from '../../domain/datasetPages';
import type { DetectionDataset } from '../types';
import { createHttpApi } from './index';

/** 검출 사진 쪽을 주는 가짜 서버. 쪽마다 사진 3장, 앞의 reviewedUntil장은 확인함. */
function detectionServer(total: number, reviewedUntil: number) {
  const calls: string[] = [];
  const counts = {
    total,
    reviewed: reviewedUntil,
    boxesPerClass: { 긁힘: 1 },
    train: total,
    val: 0,
    ready: false,
    code: null,
    reason: null,
    warnings: [],
  };
  const fetchImpl = (async (input: RequestInfo | URL) => {
    const url = String(input).replace('/api/v2', '');
    calls.push(url);
    if (url.includes('/photos/counts')) return Response.json({ counts, duplicateCount: 0 });
    const cursor = Number(new URL(url, 'http://x').searchParams.get('cursor') ?? 0);
    const items = Array.from({ length: Math.min(3, total - cursor) }, (_, i) => {
      const n = cursor + i;
      return {
        id: `p${n}`,
        name: `p${n}.png`,
        thumbnailUrl: `/t/${n}`,
        originalUrl: `/o/${n}`,
        label: null,
        split: 'train',
        width: 100,
        height: 100,
        reviewed: n < reviewedUntil,
        revision: 1,
        boxes: [],
      };
    });
    const next = cursor + 3 < total ? String(cursor + 3) : null;
    return Response.json({ items, nextCursor: next, counts, duplicateCount: 0 });
  }) as typeof fetch;
  return { calls, api: createHttpApi({ fetch: fetchImpl }) };
}

describe('검출 편집기의 사진 쪽 받기', () => {
  it('첫 쪽에 미확인 사진이 있으면 첫 쪽만 받고 나머지를 more로 남긴다', async () => {
    const s = detectionServer(10, 0);
    const d = (await s.api.getDataset('p1')) as DetectionDataset;
    expect(d.photos.map((p) => p.id)).toEqual(['p0', 'p1', 'p2']);
    expect(d.more).toEqual({ cursor: '3', total: 10, fresh: 3 });
    expect(s.calls.filter((c) => c.includes('/photos?'))).toHaveLength(1);
  });

  it('첫 미확인 사진이 든 쪽까지 받는다 (편집기가 그 사진에서 열린다)', async () => {
    const s = detectionServer(10, 7);
    const d = (await s.api.getDataset('p1')) as DetectionDataset;
    expect(d.photos).toHaveLength(9);
    expect(d.annotations.p7?.reviewed).toBe(false);
    expect(d.more?.cursor).toBe('9');
  });

  it('이어 받은 쪽을 붙이면 모든 사진이 차례대로 있고 more가 없어진다', async () => {
    const s = detectionServer(7, 0);
    let d = (await s.api.getDataset('p1')) as DetectionDataset;
    while (d.more) {
      const cursor = d.more.cursor;
      d = appendPage(d, cursor, await s.api.getDatasetMore!('p1', cursor));
    }
    expect(d.photos.map((p) => p.id)).toEqual(['p0', 'p1', 'p2', 'p3', 'p4', 'p5', 'p6']);
    expect(Object.keys(d.annotations)).toHaveLength(7);
  });
});

import { describe, expect, it } from 'vitest';
import { editorDuplicateWarning } from '../../domain/checks';
import { appendPage, insertWindow } from '../../domain/datasetPages';
import type { DetectionDataset } from '../types';
import { createHttpApi } from './index';

/** 검출 사진 쪽을 주는 가짜 서버. 쪽마다 사진 3장, 앞의 reviewedUntil장은 확인함. */
function detectionServer(total: number, reviewedUntil: number, segmentation = false) {
  const calls: string[] = [];
  const counts = {
    total,
    reviewed: reviewedUntil,
    ...(segmentation ? { photosPerClass: { 긁힘: 1 } } : { boxesPerClass: { 긁힘: 1 } }),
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
        ...(n === 4 ? { duplicateOf: 'p0' } : {}),
        ...(segmentation ? { maskClasses: [], maskUrl: `/m/${n}` } : { boxes: [] }),
      };
    });
    const next = cursor + 3 < total ? String(cursor + 3) : null;
    return Response.json({ items, nextCursor: next, counts, duplicateCount: cursor ? 1 : 2 });
  }) as typeof fetch;
  return { calls, api: createHttpApi({ fetch: fetchImpl }) };
}

for (const kind of ['detection', 'segmentation'] as const) {
  it(`${kind}: 첫 쪽과 다음 쪽의 전체 중복 수를 쓰고 사본의 원본 번호를 보존한다`, async () => {
    const { api } = detectionServer(6, 0, kind === 'segmentation');
    const head = await api.getDataset('p1');
    expect(head.kind).toBe(kind);
    expect(head.duplicateCount).toBe(2);
    expect(editorDuplicateWarning(head)?.title).toBe('중복 사진 2쌍');
    const next = await api.getDatasetMore!('p1', '3');
    expect(next.dataset.duplicateCount).toBe(1);
    expect(insertWindow(head, 3, next).duplicateCount).toBe(1);
    const full = appendPage(head, '3', next);
    if (full.kind === 'classification') throw Error();
    expect(full.photos[4]?.duplicateOf).toBe('p0');
    expect(full.duplicateCount).toBe(1);
    expect(editorDuplicateWarning(full)?.title).toBe('중복 사진 1쌍');
    expect(editorDuplicateWarning({ ...full, duplicateCount: 0 })).toBeUndefined();
  });
}

it('중복 확인은 모든 사본 쪽을 읽고 원본은 번호로 찾는다', async () => {
  const calls: string[] = [];
  const fetchImpl = (async (input: RequestInfo | URL) => {
    const url = new URL(String(input), 'http://x');
    calls.push(url.search);
    const single = url.searchParams.get('photoId');
    const next = url.searchParams.get('cursor');
    const id = single ?? (next ? 'copy2' : 'copy1');
    return Response.json({
      nextCursor: single || next ? null : 'name:copy1',
      items: [
        {
          id,
          name: id + '.png',
          revision: 3,
          reviewed: true,
          canDelete: !!single,
          ...(single ? { boxes: [{}] } : { duplicateOf: 'first', boxes: [] }),
        },
      ],
    });
  }) as typeof fetch;
  const api = createHttpApi({ fetch: fetchImpl });
  const copies = await api.editorDuplicates!('p1');
  expect(copies.map((p) => p.id)).toEqual(['copy1', 'copy2']);
  expect(copies[1]?.canExclude).toBe(false);
  expect(calls[0]).toContain('duplicate=true');
  expect(calls[1]).toContain('cursor=name%3Acopy1');
  expect(await api.editorDuplicates!('p1', copies[1]!.duplicateOf)).toMatchObject([
    { id: 'first', revision: 3, canExclude: true, annotation: { boxes: 1 } },
  ]);
  expect(calls[2]).toContain('photoId=first');
});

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

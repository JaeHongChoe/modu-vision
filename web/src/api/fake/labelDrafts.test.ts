import { describe, expect, it } from 'vitest';
import { createFakeApi } from './index';

const waitJob = async (
  api: ReturnType<typeof createFakeApi>,
  p: string,
  id: string,
): Promise<string> => {
  for (let i = 0; i < 100; i++) {
    const job = await api.drafts!.job(p, id);
    if (job.state !== 'running') return job.state;
    await new Promise((r) => setTimeout(r, 5));
  }
  throw new Error('작업이 끝나지 않았습니다');
};

describe('가짜 어댑터: 라벨 초안', () => {
  it('검출: 고른 박스와 비슷한 곳을 초안으로 만들고, 채택하면 박스가 늘지만 확인은 하지 않은 상태로 남는다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'location', name: 'x' });
    await api.importPhotos(p.id, {});
    const ds = await api.getDataset(p.id);
    if (ds.kind !== 'detection') throw new Error('검출');
    const source = ds.photos.find((x) => (ds.annotations[x.id]?.boxes.length ?? 0) > 0)!;
    const box = ds.annotations[source.id]!.boxes[0]!;
    const before = ds.annotations[source.id]!.boxes.length;

    const run = await api.drafts!.similar(p.id, {
      photoId: source.id,
      boxId: box.id,
      photoIds: [source.id],
    });
    expect(run.job).toBeNull();
    const drafts = run.photos[0]!.drafts;
    expect(drafts.length).toBeGreaterThan(0);
    expect(drafts.every((d) => d.cls === box.cls && d.source === 'similar')).toBe(true);

    const [first, ...rest] = drafts;
    const result = await api.drafts!.decide(p.id, {
      items: [
        {
          photoId: source.id,
          revision: run.photos[0]!.revision,
          accept: [first!.id],
          reject: rest.map((d) => d.id),
        },
      ],
    });
    expect(result.conflicts).toEqual([]);
    const after = await api.getDataset(p.id);
    if (after.kind !== 'detection') throw new Error('검출');
    const a = after.annotations[source.id]!;
    expect(a.boxes).toHaveLength(before + 1);
    expect(a.reviewed).toBe(false);
    expect((await api.drafts!.photo(p.id, source.id)).drafts).toEqual([]);

    // 같은 리비전으로 다시 보내면 충돌, 이미 처리한 초안은 draft_missing
    const stale = await api.drafts!.decide(p.id, {
      items: [{ photoId: source.id, revision: run.photos[0]!.revision, accept: [first!.id] }],
    });
    expect(stale.conflicts.map((c) => c.code)).toEqual(['revision_conflict']);
    const gone = await api.drafts!.decide(p.id, {
      items: [{ photoId: source.id, revision: a.revision ?? 0, accept: [first!.id] }],
    });
    expect(gone.conflicts.map((c) => c.code)).toEqual(['draft_missing']);
  });

  it('여러 사진에서 찾으면 작업으로 돌고, 목록에 초안이 있는 사진이 모인다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'location', name: 'x' });
    await api.importPhotos(p.id, {});
    const ds = await api.getDataset(p.id);
    if (ds.kind !== 'detection') throw new Error('검출');
    const source = ds.photos.find((x) => (ds.annotations[x.id]?.boxes.length ?? 0) > 0)!;
    const ids = ds.photos.slice(0, 5).map((x) => x.id);
    const run = await api.drafts!.similar(p.id, {
      photoId: source.id,
      boxId: ds.annotations[source.id]!.boxes[0]!.id,
      photoIds: ids,
    });
    expect(run.job).not.toBeNull();
    expect(await waitJob(api, p.id, run.job!.id)).toBe('done');
    const list = await api.drafts!.list(p.id);
    expect(list.photoCount).toBeGreaterThan(0);
    expect(list.draftCount).toBe(list.photos.reduce((n, x) => n + x.drafts.length, 0));
  });

  it('영역 분할: 박스를 영역 초안으로 바꾸고 채택하면 마스크 리비전이 오르며 확인은 풀린다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'segmentation', name: 'x' });
    await api.importPhotos(p.id, {});
    const ds = await api.getDataset(p.id);
    if (ds.kind !== 'segmentation') throw new Error('분할');
    const id = ds.photos[12]!.id;
    const view = await api.drafts!.convert(p.id, {
      photoId: id,
      label: '균열',
      boxes: [[20, 20, 80, 40]],
    });
    expect(view.drafts).toHaveLength(1);
    expect(view.drafts[0]!.polygons?.[0]?.length).toBeGreaterThanOrEqual(3);
    const result = await api.drafts!.decide(p.id, {
      items: [{ photoId: id, revision: view.revision, accept: [view.drafts[0]!.id] }],
    });
    expect(result.conflicts).toEqual([]);
    const after = await api.getDataset(p.id);
    if (after.kind !== 'segmentation') throw new Error('분할');
    expect(after.masks[id]).toMatchObject({ revision: view.revision + 1, reviewed: false });
    expect(after.masks[id]?.classes).toContain('균열');
  });

  it('확인한 사진이 3장 미만이면 확인한 사진 초안은 쓸 수 없고, 분류 프로젝트는 거절한다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const empty = await api.createProject({ task: 'location', name: 'x' });
    expect(await api.drafts!.examples(empty.id)).toMatchObject({ state: 'too_few' });
    const cls = await api.createProject({ task: 'goodbad', name: 'y' });
    await expect(api.drafts!.examples(cls.id)).rejects.toMatchObject({ code: 'invalid_task' });
  });
});

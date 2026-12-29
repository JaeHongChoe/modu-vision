import { describe, expect, it } from 'vitest';
import type { ClassificationDataset, SegmentationDataset } from '../types';
import { createFakeOrganize } from './organize';

const dataset = (): ClassificationDataset => ({
  kind: 'classification',
  settingsRevision: null,
  photos: Object.fromEntries(
    ['a', 'b', 'c', 'd'].map((id) => [id, { id, file: `${id}-part.png`, url: `u/${id}` }]),
  ),
  labels: [
    { id: 'l:양품', name: '양품', photoIds: ['a', 'b'] },
    { id: 'l:불량', name: '불량', photoIds: ['c'] },
  ],
  unlabeled: ['d'],
});

describe('가짜 자료 정리', () => {
  it('붙여 넣은 한글과 저장한 한글의 조합이 달라도 같은 사진을 찾는다', async () => {
    const ds = dataset();
    ds.photos.a!.file = '표면-1.png';
    ds.photos.b!.file = '표면-2.png'.normalize('NFD');
    const api = createFakeOrganize(() => ds, { speedUp: 1000 });
    for (const q of ['표면', '표면'.normalize('NFD')]) {
      const found = await api.search('p', { q }, { withPhotos: true });
      expect(found.ids).toEqual(['a', 'b']);
      expect(found.photos.b!.file).toBe(ds.photos.b!.file);
    }
  });

  it('태그·LOT 지정, 조건 검색, 요약과 저장한 시점 비교가 서버 규칙을 따른다', async () => {
    const ds = dataset();
    const api = createFakeOrganize(() => ds, { speedUp: 1000 });
    const facets = await api.facets('p');
    expect(facets.total).toBe(4);
    expect(facets.missing).toEqual({ lot: 4, camera: 0, taken: 0 });
    await api.applyInfo('p', {
      selection: { ids: ['a', 'c'] },
      addTags: ['긁힘 의심'],
      lot: { mode: 'set', value: '시험로트-1' },
    });
    const found = await api.search('p', { tags: ['긁힘 의심'] }, { withPhotos: true });
    expect(found.ids).toEqual(['a', 'c']);
    expect(found.labelOf).toEqual({ a: 'l:양품', c: 'l:불량' });
    expect(Object.keys(found.photos)).toEqual(['a', 'c']);
    expect((await api.search('p', { untagged: true }, { withPhotos: false })).matched).toBe(2);
    expect((await api.search('p', { lot: '시험로트-1 ' }, { withPhotos: false })).matched).toBe(2);
    const summary = await api.summary('p', { filter: { q: 'A-PART' } });
    expect(summary.tags).toEqual([{ value: '긁힘 의심', count: 1 }]);

    const snap = await api.createSnapshot('p', { name: '1차' });
    await expect(api.createSnapshot('p', { name: ' 1차 ' })).rejects.toMatchObject({
      code: 'snapshot_name_taken',
    });
    // 사진 하나를 옮기고, 하나에 태그를 더하고, 하나를 지우고, 하나를 더한다.
    ds.labels[0]!.photoIds = ['a'];
    ds.labels[1]!.photoIds = ['c', 'b'];
    await api.applyInfo('p', { selection: { ids: ['b', 'd'] }, addTags: ['기준'] });
    delete ds.photos.a;
    ds.labels[0]!.photoIds = [];
    ds.photos.e = { id: 'e', file: 'e.png', url: 'u/e' };
    ds.unlabeled = ['d', 'e'];
    const diff = (await api.snapshot('p', snap.id)).diff;
    expect(diff).toEqual({ added: 1, removed: 1, changed: 1, infoChanged: 1, unchanged: 1 });
    const changed = await api.search(
      'p',
      { snapshot: snap.id, snapshotScope: 'changed' },
      { withPhotos: false },
    );
    expect(changed.ids).toEqual(['b']);
    const info = await api.search(
      'p',
      { snapshot: snap.id, snapshotScope: 'infoChanged' },
      { withPhotos: false },
    );
    expect(info.ids).toEqual(['d']);
    const csv = await (await api.exportSnapshot('p', snap.id)).blob.text();
    expect(csv).toContain('삭제됨');
    await api.deleteSnapshot('p', snap.id);
    expect(await api.listSnapshots('p')).toEqual([]);
  });

  it('분할에서 영역을 다시 칠한 사진은 태그도 바뀌어도 이름표 수정에만 센다', async () => {
    const ds: SegmentationDataset = {
      kind: 'segmentation',
      photos: [dataset().photos.a!],
      classes: ['긁힘'],
      masks: {
        a: {
          revision: 1,
          reviewed: true,
          classes: ['긁힘'],
          width: 16,
          height: 16,
          maskUrl: 'a.png',
        },
      },
      readiness: {
        ready: false,
        code: null,
        reason: null,
        warnings: [],
        reviewed: 1,
        total: 1,
        photosPerClass: { 긁힘: 1 },
        train: 1,
        val: 0,
        test: 0,
      },
    };
    const api = createFakeOrganize(() => ds, { speedUp: 1000 });
    const snap = await api.createSnapshot('p', { name: '영역 확인 전' });
    expect(snap.summary).toMatchObject({ reviewed: 1, labels: { 긁힘: 1 } });
    await api.applyInfo('p', { selection: { ids: ['a'] }, addTags: ['기준'] });
    ds.masks.a!.revision += 1;
    expect((await api.snapshot('p', snap.id)).diff).toMatchObject({ changed: 1, infoChanged: 0 });
    expect(
      (
        await api.search(
          'p',
          { snapshot: snap.id, snapshotScope: 'infoChanged' },
          { withPhotos: false },
        )
      ).ids,
    ).toEqual([]);
  });

  it('잘못된 태그·빈 변경·넘치는 태그는 아무것도 바꾸지 않는다', async () => {
    const api = createFakeOrganize(() => dataset(), { speedUp: 1000 });
    await expect(
      api.applyInfo('p', { selection: { ids: ['a'] }, addTags: ['a;b'] }),
    ).rejects.toMatchObject({ code: 'invalid_tag' });
    await expect(api.applyInfo('p', { selection: { ids: ['a'] } })).rejects.toMatchObject({
      code: 'nothing_to_change',
    });
    await api.applyInfo('p', {
      selection: { ids: ['a'] },
      addTags: Array.from({ length: 20 }, (_, i) => `t${i}`),
    });
    await api.applyInfo('p', {
      selection: { ids: ['a'] },
      addTags: Array.from({ length: 20 }, (_, i) => `u${i}`),
    });
    await expect(
      api.applyInfo('p', {
        selection: { ids: ['a', 'b'] },
        addTags: Array.from({ length: 11 }, (_, i) => `v${i}`),
      }),
    ).rejects.toMatchObject({ code: 'too_many_tags' });
    expect((await api.search('p', { tags: ['v0'] }, { withPhotos: false })).matched).toBe(0);
  });

  it('CSV는 미리 보기 뒤에만 쓰고 맞지 않는 줄은 사유와 함께 남긴다', async () => {
    const api = createFakeOrganize(() => dataset(), { speedUp: 1000 });
    const file = new File(
      [
        '﻿파일,LOT,촬영일,태그\na-part.png,시험로트-9,2026-11-02 10:00,야간;기준\nnone.png,x,,\nb-part.png,,내일,\n',
      ],
      'info.csv',
    );
    const preview = await api.importInfoCsv('p', file, false);
    expect(preview).toMatchObject({ applied: false, rows: 3, matched: 1, problemCount: 2 });
    expect(preview.problems.map((p) => p.reason)).toEqual(['not_found', 'invalid_value']);
    expect((await api.search('p', { lot: '시험로트-9' }, { withPhotos: false })).matched).toBe(0);
    await api.importInfoCsv('p', file, true, preview.previewToken);
    const found = await api.search(
      'p',
      { lot: '시험로트-9', tags: ['야간'], takenFrom: '2026-11-02', takenTo: '2026-11-02' },
      { withPhotos: false },
    );
    expect(found.ids).toEqual(['a']);
  });
});

describe('가짜 사진 화면 일괄 작업', () => {
  it('칸마다 수를 세고 칸 하나를 앞에서부터 받는다', async () => {
    const api = createFakeOrganize(() => dataset(), { speedUp: 1000 });
    const counts = await api.countBins('p', { q: 'part' });
    expect(counts).toEqual({
      total: 4,
      matched: 4,
      selectionRevision: '["a","b","c","d"]',
      bins: { 'l:양품': 2, 'l:불량': 1, '': 1 },
    });
    expect((await api.binPhotos('p', { q: 'part' }, 'l:양품', 1)).map((p) => p.id)).toEqual(['a']);
    expect(await api.binIds('p', { q: 'part' }, 'unlabeled')).toEqual(['d']);
    expect((await api.search('p', { labelState: 'unlabeled' }, { withPhotos: false })).ids).toEqual(
      ['d'],
    );
  });

  it('제외한 사진은 목록에서 빠지고 되돌리면 같은 이름표로 돌아온다', async () => {
    let ds = dataset();
    const api = createFakeOrganize(() => ds, {
      speedUp: 1000,
      setDataset: (_id, next) => {
        ds = next as ClassificationDataset;
      },
    });
    ds.photos.c!.revision = 8;
    expect(await api.exclude('p', { ids: ['c'] })).toEqual({
      excluded: ['c'],
      revisions: { c: 8 },
    });
    expect(ds.photos.c).toBeUndefined();
    expect(ds.labels[1]?.photoIds).toEqual([]);
    const page = await api.listExcluded('p', null);
    expect(page.items.map((i) => [i.id, i.label])).toEqual([['c', '불량']]);
    expect(page.items[0]?.revision).toBe(8);
    await api.restore('p', ['c'], { c: 8 });
    expect(ds.labels[1]?.photoIds).toEqual(['c']);
    expect((await api.listExcluded('p', null)).total).toBe(0);
    await api.exclude('p', { ids: ['d'] });
    expect(await api.purgeExcluded('p', ['d'])).toEqual({ deleted: ['d'] });
    await expect(api.restore('p', ['d'])).rejects.toMatchObject({ code: 'not_found' });
  });

  it('맡기기는 팀에서만, 라벨러에게만 하고 이전 맡김을 돌려준다', async () => {
    const solo = createFakeOrganize(() => dataset(), { speedUp: 1000 });
    expect(await solo.people('p')).toBeNull();
    await expect(solo.assign('p', { ids: ['a'] }, 'x')).rejects.toMatchObject({
      code: 'team_required',
    });
    const people = [{ value: 'u1', name: '라벨러 가', role: 'labeller' }];
    const api = createFakeOrganize(() => dataset(), { speedUp: 1000, people });
    await expect(api.assign('p', { ids: ['a'] }, 'x')).rejects.toMatchObject({
      code: 'invalid_person',
    });
    expect(await api.assign('p', { ids: ['a', 'b'] }, 'u1')).toEqual({
      photos: 2,
      previous: [{ person: null, ids: ['a', 'b'] }],
    });
    expect((await api.search('p', { assignee: 'u1' }, { withPhotos: false })).ids).toEqual([
      'a',
      'b',
    ]);
    expect((await api.search('p', { unassigned: true }, { withPhotos: false })).matched).toBe(2);
    const undo = await api.assign('p', { ids: ['a'] }, null);
    expect(undo.previous).toEqual([{ person: 'u1', ids: ['a'] }]);
    const facets = await api.facets('p');
    expect(facets.assignees).toEqual([{ value: 'u1', name: '라벨러 가', count: 1 }]);
    expect(facets.unassigned).toBe(3);
    const batch = await api.assign('p', { ids: ['a', 'c'] }, 'u1', true);
    await api.assign('p', { ids: ['a'] }, null);
    await expect(api.undoAssignment('p', batch.undoRevision!)).rejects.toMatchObject({
      code: 'assignment_changed',
    });
    expect((await api.search('p', { assignee: 'u1' }, { withPhotos: false })).ids).toEqual([
      'b',
      'c',
    ]);
    const clearing = await api.assign('p', { ids: ['b', 'c'] }, null, true);
    expect(await api.undoAssignment('p', clearing.undoRevision!)).toEqual({
      photos: 2,
      previous: [{ person: null, ids: ['b', 'c'] }],
    });
    await expect(api.undoAssignment('p', clearing.undoRevision!)).rejects.toMatchObject({
      code: 'assignment_changed',
    });
    expect((await api.search('p', { assignee: 'u1' }, { withPhotos: false })).ids).toEqual([
      'b',
      'c',
    ]);
  });
});

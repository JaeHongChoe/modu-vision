import { describe, expect, it } from 'vitest';
import {
  labelTone,
  recognisedNormalLabel,
  UNLABELED,
  addLabel,
  boxCountsByClass,
  reviewedPhotosByClass,
  duplicatePairCount,
  duplicatePairs,
  duplicateSelection,
  reviewDuplicates,
  isEmptyDataset,
  labelOf,
  movePhotos,
  removeDuplicates,
  removePhotos,
  reviewedCount,
  usablePhotoCount,
  validateNewLabel,
} from './dataset';
import { detectionDataset, photo, smallDataset } from './testData';

describe('movePhotos', () => {
  it('사진을 다른 이름표 칸의 맨 끝으로 옮기고 원래 칸에서는 뺀다', () => {
    const out = movePhotos(smallDataset(), ['a1', 'a2'], 'L2');
    expect(out.labels[0]?.photoIds).toEqual(['a3']);
    expect(out.labels[1]?.photoIds).toEqual(['b1', 'b2', 'a1', 'a2']);
  });

  it('이름표 없는 칸의 사진을 이름표 칸으로 옮길 수 있다', () => {
    const out = movePhotos(smallDataset(), ['u1'], 'L1');
    expect(out.unlabeled).toEqual([]);
    expect(labelOf(out, 'u1')?.name).toBe('양품');
  });

  it('이름표 칸의 사진을 이름표 없는 칸으로 돌려보낼 수 있다', () => {
    const out = movePhotos(smallDataset(), ['b1'], UNLABELED);
    expect(out.unlabeled).toEqual(['u1', 'b1']);
    expect(out.labels[1]?.photoIds).toEqual(['b2']);
  });

  it('같은 사진을 두 번 적어도, 같은 칸으로 옮겨도 한 번만 들어간다', () => {
    const out = movePhotos(smallDataset(), ['a1', 'a1'], 'L1');
    expect(out.labels[0]?.photoIds).toEqual(['a2', 'a3', 'a1']);
    expect(usablePhotoCount(out)).toBe(5);
  });

  it('모르는 사진이나 모르는 칸이면 데이터를 그대로 돌려준다', () => {
    const ds = smallDataset();
    expect(movePhotos(ds, ['없는사진'], 'L1')).toBe(ds);
    expect(movePhotos(ds, ['a1'], '없는칸')).toBe(ds);
    expect(movePhotos(ds, [], 'L1')).toBe(ds);
  });

  it('원래 데이터를 바꾸지 않는다', () => {
    const ds = smallDataset();
    movePhotos(ds, ['a1'], 'L2');
    expect(ds.labels[0]?.photoIds).toEqual(['a1', 'a2', 'a3']);
  });
});

describe('removePhotos / removeDuplicates', () => {
  it('사진을 모든 칸과 사진 목록에서 뺀다', () => {
    const out = removePhotos(smallDataset(), ['a1', 'u1']);
    expect(Object.keys(out.photos)).not.toContain('a1');
    expect(out.labels[0]?.photoIds).toEqual(['a2', 'a3']);
    expect(out.unlabeled).toEqual([]);
  });

  it('중복 표시가 된 사진만 뺀다', () => {
    const ds = smallDataset();
    ds.photos['a3'] = photo('a3', { duplicateOf: 'a1' });
    expect(duplicatePairCount(ds)).toBe(1);
    const out = removeDuplicates(ds);
    expect(out.removed).toBe(1);
    expect(out.dataset.labels[0]?.photoIds).toEqual(['a1', 'a2']);
    expect(duplicatePairCount(out.dataset)).toBe(0);
  });
});

describe('duplicatePairs', () => {
  it('이름표 없는 사본을 세되 자동으로 지우지 않고, 직접 정한 한 쌍만 정리한다', () => {
    const ds = smallDataset();
    ds.photos['u1'] = photo('u1', { duplicateOf: 'b1' });
    ds.photos['b2'] = photo('b2', { duplicateOf: 'b1' });
    expect(duplicatePairCount(ds)).toBe(2);
    const result = removeDuplicates(ds);
    expect(result.removed).toBe(1);
    expect(result.dataset.unlabeled).toEqual(['u1']);
    const pairs = reviewDuplicates(result.dataset);
    expect(duplicateSelection({ pairs })).toBeNull();
    expect(duplicateSelection({ pairs, keepId: 'u1' })).toBeNull();
    expect(duplicateSelection({ pairs, keepId: 'a1' })).toBeNull();
    expect(
      duplicateSelection({ pairs: [{ ...pairs[0]!, protected: true }], keepId: 'b1' }),
    ).toBeNull();
    expect(removeDuplicates(result.dataset, { pairs, keepId: 'b1' }).dataset.unlabeled).toEqual([]);
  });

  it('먼저 들어온 사진을 지우면 같은 내용의 다른 사본은 남긴 사진에 연결한다', () => {
    const ds = smallDataset();
    ds.photos['a2'] = photo('a2', { duplicateOf: 'a1' });
    ds.photos['b2'] = photo('b2', { duplicateOf: 'a1' });
    const pairs = reviewDuplicates(ds).slice(0, 1);
    const after = removeDuplicates(ds, { pairs, keepId: 'b2' }).dataset;
    expect(after.photos.b2?.duplicateOf).toBeUndefined();
    expect(duplicatePairs(after)).toMatchObject([
      { first: { id: 'b2' }, copy: { id: 'a2' }, conflict: true },
    ]);
    expect(removeDuplicates(after, { pairs, keepId: 'b2' }).removed).toBe(0);
  });

  it('서로 다른 이름표에 있는 중복 쌍을 앞에 두고 두 이름표를 모두 알려 준다', () => {
    const ds = smallDataset();
    ds.photos['a3'] = photo('a3', { duplicateOf: 'a1' });
    ds.photos['b2'] = photo('b2', { duplicateOf: 'a2' });
    const pairs = duplicatePairs(ds);
    expect(pairs).toHaveLength(2);
    expect(pairs[0]).toMatchObject({ conflict: true, copy: { id: 'b2' }, first: { id: 'a2' } });
    expect(pairs[0]?.copy.label).not.toBe(pairs[0]?.first.label);
    expect(pairs[1]?.conflict).toBe(false);
  });
});

describe('이름표 추가', () => {
  it('빈 이름과 이미 있는 이름은 거절한다', () => {
    const ds = smallDataset();
    expect(validateNewLabel(ds, '   ')).toBe('empty');
    expect(validateNewLabel(ds, '양품')).toBe('duplicate');
    expect(validateNewLabel(ds, '양품'.normalize('NFD'))).toBe('duplicate');
    expect(validateNewLabel(ds, ' 재검 ')).toBeNull();
  });

  it('앞뒤 공백을 지우고 빈 칸으로 추가한다', () => {
    const out = addLabel(smallDataset(), ' 재검 ', 'L9');
    expect(out.labels.at(-1)).toEqual({ id: 'L9', name: '재검', photoIds: [] });
  });

  it('거절되는 이름이면 그대로 돌려준다', () => {
    const ds = smallDataset();
    expect(addLabel(ds, '양품', 'L9')).toBe(ds);
  });
});

describe('개수와 빈 상태', () => {
  it('이름표 없는 사진은 쓸 수 있는 사진 수에 넣지 않는다', () => {
    expect(usablePhotoCount(smallDataset())).toBe(5);
  });

  it('사진이 하나도 없으면 비어 있다', () => {
    expect(
      isEmptyDataset({
        kind: 'classification',
        photos: {},
        labels: [],
        unlabeled: [],
        settingsRevision: null,
      }),
    ).toBe(true);
    expect(isEmptyDataset(smallDataset())).toBe(false);
    expect(isEmptyDataset(detectionDataset(0, 0))).toBe(true);
  });

  it('위치 찾기: 확인한 사진 수와 종류별 박스 수', () => {
    const ds = detectionDataset(4, 10, 2);
    expect(reviewedCount(ds)).toBe(4);
    expect(boxCountsByClass(ds)).toEqual({ 찍힘: 4, 긁힘: 4 });
  });
  it('검출 권장량은 같은 사진의 박스를 한 번만 세고 이어 받는 중에는 장수를 확정하지 않는다', () => {
    const ds = detectionDataset(4, 10, 3);
    ds.classes.push('깨짐');
    ds.annotations.d1!.reviewed = false;
    expect(reviewedPhotosByClass(ds)).toEqual([
      { label: '긁힘', count: 1 },
      { label: '찍힘', count: 2 },
      { label: '깨짐', count: 0 },
    ]);
    ds.more = { cursor: 'next', fresh: 10, total: 250 };
    expect(reviewedPhotosByClass(ds)).toBeUndefined();
  });
});

describe('양품 이름표', () => {
  it('이름으로 정상을 알아볼 수 있는 이름표가 하나일 때만 알아본다', () => {
    expect(recognisedNormalLabel(['양품', '불량'])).toBe('양품');
    expect(recognisedNormalLabel(['NG', 'OK'])).toBe('OK');
    expect(recognisedNormalLabel(['Good', 'Bad'])).toBe('Good');
    expect(recognisedNormalLabel(['나사', '너트'])).toBeNull();
    expect(recognisedNormalLabel(['양품', '정상'])).toBeNull();
  });
  it('양품 이름표가 있는 프로젝트에서만 이름표에 색을 준다', () => {
    expect(labelTone(null, '양품')).toBeUndefined();
    expect(labelTone(null, '정상', ['양품', '정상'])).toBe('ok');
    expect(labelTone(null, '정상-불량', ['정상'])).toBe('bad');
    expect(labelTone(null, '양품', [])).toBeUndefined();
    expect(labelTone('양품', '양품')).toBe('ok');
    expect(labelTone('OK', 'ok')).toBe('ok');
    expect(labelTone('양품'.normalize('NFD'), '양품')).toBe('ok');
    expect(labelTone('양품', '불량')).toBe('bad');
  });
});

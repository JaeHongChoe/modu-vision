import { describe, expect, it } from 'vitest';
import type { ClassificationDataset, DetectionDataset, Photo } from '../api/types';
import type { PhotoMatch } from '../api/organize';
import {
  EMPTY_FILTER,
  binsDataset,
  cleanFilter,
  dayIssue,
  localDayStart,
  cleanTag,
  filterClassification,
  filterFromParams,
  filterPhotoList,
  formatTaken,
  isActive,
  loadedMatches,
  takenInput,
  writeParams,
} from './organize';
import { UNLABELED } from './dataset';

const photo = (id: string): Photo => ({ id, file: `${id}.png`, url: `u/${id}` });

describe('자료 정리 조건', () => {
  it('입력 중인 날짜와 잘못된 공유 조건을 빈 날짜로 보지 않고 실제 달력으로 검사한다', () => {
    expect(dayIssue(EMPTY_FILTER)).toBeNull();
    expect(
      dayIssue({ ...EMPTY_FILTER, takenFrom: '2000-02-29', takenTo: '2000-02-29' }),
    ).toBeNull();
    for (const value of ['01/02/2026', '2026-01-0', '2026-11-31', '1900-02-29', '2026-02-01 ']) {
      const params = new URLSearchParams({ 'added-to': value, 'added-from': '2000-01-01' });
      const input = filterFromParams(params, { keepDayInputs: true });
      expect(dayIssue(input)).toEqual({ range: 'added', fields: ['addedTo'] });
      expect(cleanFilter(input)).not.toHaveProperty('addedTo');
    }
    expect(dayIssue({ ...EMPTY_FILTER, takenFrom: '2000-03-01', takenTo: '2000-02-29' })).toEqual({
      range: 'taken',
      fields: ['takenFrom', 'takenTo'],
    });
  });

  it('빈 칸과 잘못된 날짜는 조건이 아니며 서버에 보내지 않는다', () => {
    expect(isActive(EMPTY_FILTER)).toBe(false);
    expect(isActive({ ...EMPTY_FILTER, q: '  ' })).toBe(false);
    expect(isActive({ ...EMPTY_FILTER, scope: 'added' })).toBe(false);
    expect(isActive({ ...EMPTY_FILTER, takenFrom: '2026-13' })).toBe(false);
    expect(cleanFilter({ ...EMPTY_FILTER, q: ' a ', takenFrom: 'x', tag: '긁힘' })).toEqual({
      q: 'a',
      tags: ['긁힘'],
    });
    expect(cleanFilter({ ...EMPTY_FILTER, snapshot: 's_1', scope: 'changed' })).toEqual({
      snapshot: 's_1',
      snapshotScope: 'changed',
    });
  });

  it('저장한 시점의 태그와 촬영 정보 변경 조건을 다시 연 뒤에도 지킨다', () => {
    const next = { ...EMPTY_FILTER, snapshot: 's_1', scope: 'infoChanged' as const };
    const params = writeParams(new URLSearchParams(), next);
    expect(filterFromParams(params)).toEqual(next);
    expect(cleanFilter(filterFromParams(params))).toEqual({
      snapshot: 's_1',
      snapshotScope: 'infoChanged',
    });
  });

  it('주소와 조건은 서로 오가며 다른 매개변수(show 등)는 건드리지 않는다', () => {
    const f = {
      ...EMPTY_FILTER,
      q: '면',
      tag: '야간',
      lot: 'L-1',
      takenFrom: '2026-11-01',
      takenTo: '2026-11-30',
      missing: 'camera' as const,
      snapshot: 's_1',
      scope: 'added' as const,
    };
    const params = writeParams(new URLSearchParams('show=a,b&q=old'), f);
    expect(params.get('show')).toBe('a,b');
    expect(filterFromParams(params)).toEqual(f);
    const cleared = writeParams(params, EMPTY_FILTER);
    expect([...cleared.keys()]).toEqual(['show']);
    expect(filterFromParams(new URLSearchParams('missing=x&scope=y&from=yesterday'))).toEqual(
      EMPTY_FILTER,
    );
    expect(
      writeParams(new URLSearchParams(), { ...EMPTY_FILTER, untagged: true }).get('untagged'),
    ).toBe('1');
  });

  it('태그 규칙과 촬영 일시 형식은 서버와 같다', () => {
    expect(cleanTag('  긁힘   의심 ')).toBe('긁힘 의심');
    for (const bad of ['', 'a,b', 'a;b', 'a|b', 'x'.repeat(41), 'a\tb\u0007'])
      expect(cleanTag(bad)).toBeNull();
    expect(formatTaken('2026-03-04T09:15:00')).toBe('2026-03-04 09:15');
    expect(formatTaken(null)).toBeNull();
    expect(takenInput('2026-03-04T09:15')).toBe('2026-03-04 09:15');
    expect(takenInput('2026-03-04')).toBe('2026-03-04');
    expect(takenInput('어제')).toBeNull();
  });
});

describe('이름표 상태·가져온 날짜·사람 조건', () => {
  it('주소와 오가고, 가져온 날짜는 현장 시간대의 하루(끝일 다음 날 0시 전까지)로 보낸다', () => {
    const f = {
      ...EMPTY_FILTER,
      labelState: 'reviewed' as const,
      addedFrom: '2026-12-01',
      addedTo: '2026-12-03',
      reviewer: 'user-1',
      checker: 'user-2',
      assignee: 'user-3',
      leftOut: 'job_1',
    };
    const params = writeParams(new URLSearchParams(), f);
    expect(filterFromParams(params)).toEqual(f);
    expect(isActive({ ...EMPTY_FILTER, unassigned: true })).toBe(true);
    expect(filterFromParams(writeParams(params, { ...f, assignee: '', unassigned: true }))).toEqual(
      { ...f, assignee: '', unassigned: true },
    );
    const sent = cleanFilter(f);
    const midnight = (day: string) => Date.parse(day + 'T00:00:00+09:00') / 1000;
    expect(sent.addedFrom).toBe(midnight('2026-12-01'));
    expect(sent.addedTo).toBe(midnight('2026-12-04'));
    expect(localDayStart('2026-12-31', 1)).toBe(midnight('2027-01-01'));
    expect(localDayStart('1969-01-01')).toBe(0);
    // 현장의 이날 0시는 기준 시각보다 9시간 이르므로 경계에 맞춘다
    expect(localDayStart('1970-01-01')).toBe(0);
    expect(localDayStart('9999-12-31', 1)).toBe(1e11);
    expect(sent).toMatchObject({ labelState: 'reviewed', reviewer: 'user-1', checker: 'user-2' });
    expect(filterFromParams(new URLSearchParams('state=nope&added-from=어제'))).toEqual(
      EMPTY_FILTER,
    );
  });
});

describe('조건에 맞는 사진만 남긴 데이터', () => {
  const ds: ClassificationDataset = {
    kind: 'classification',
    settingsRevision: null,
    photos: { a: photo('a'), b: { ...photo('b'), duplicateOf: 'a' } },
    labels: [
      { id: 'l:양품', name: '양품', photoIds: ['a'], count: 500 },
      { id: 'l:불량', name: '불량', photoIds: ['b'], count: 400 },
    ],
    unlabeled: [],
    unlabeledCount: 100,
  };

  it('칸마다 맞는 사진과 그 수만 남기고, 받아 두지 않은 사진은 결과의 사진으로 채운다', () => {
    const match: PhotoMatch = {
      total: 1000,
      matched: 3,
      ids: ['b', 'c', 'd'],
      labelOf: { b: '불량', c: '양품', d: null },
      photos: { c: photo('c'), d: photo('d') },
    };
    const out = filterClassification(ds, match);
    expect(out.labels.map((l) => [l.id, l.photoIds, l.count])).toEqual([
      ['l:양품', ['c'], 1],
      ['l:불량', ['b'], 1],
    ]);
    expect(out.unlabeled).toEqual(['d']);
    expect(out.unlabeledCount).toBe(1);
    expect(Object.keys(out.photos)).toEqual(['b', 'c', 'd']);
    expect(out.duplicateCount).toBe(1);
  });

  it('칸 방식: 칸 수는 서버가 센 수이고 사진은 받은 쪽만 담는다', () => {
    const out = binsDataset(
      ds,
      { total: 1000, matched: 350, bins: { 양품: 300, 불량: 40, '': 10 } },
      { 'l:양품': [photo('a'), photo('x')], unlabeled: [photo('u')] },
    );
    expect(out.labels.map((l) => [l.id, l.photoIds, l.count])).toEqual([
      ['l:양품', ['a', 'x'], 300],
      ['l:불량', [], 40],
    ]);
    expect(out.unlabeled).toEqual(['u']);
    expect(out.unlabeledCount).toBe(10);
    // 받아 둔 사진은 원래 데이터의 모양을 쓴다
    expect(out.photos.a).toBe(ds.photos.a);
    const recent = { ...photo('a'), revision: 8 };
    const refreshed = binsDataset(
      { ...ds, photos: { a: { ...photo('a'), revision: 7 } } },
      { total: 1, matched: 1, bins: { 양품: 1 } },
      { 'l:양품': [recent] },
    );
    expect(refreshed.photos.a).toBe(recent);
  });

  it('양품 기준(역할 id)도 같은 칸으로 간다', () => {
    const anomaly: ClassificationDataset = {
      ...ds,
      labels: [
        { id: 'good', name: '양품', photoIds: [], count: 3 },
        { id: 'defect', name: '불량', photoIds: [], count: 1 },
      ],
    };
    const out = filterClassification(anomaly, {
      total: 4,
      matched: 2,
      ids: ['a', 'b'],
      labelOf: { a: 'good', b: 'unknown' },
      photos: {},
    });
    expect(out.labels[0]?.photoIds).toEqual(['a']);
    expect(out.unlabeled).toEqual(['b']);
    expect(UNLABELED).toBe('unlabeled');
  });

  it('검출 목록은 순서를 지키고 배경 받기 표시는 막대가 대신 알린다', () => {
    const det: DetectionDataset = {
      kind: 'detection',
      photos: [photo('a'), photo('b'), photo('c')],
      classes: ['scratch'],
      annotations: {},
      more: { cursor: 'x', total: 10, fresh: 3 },
    };
    const match: PhotoMatch = {
      total: 10,
      matched: 3,
      ids: ['c', 'a', 'z'],
      labelOf: {},
      photos: {},
    };
    const out = filterPhotoList(det, match);
    expect(out.photos.map((p) => p.id)).toEqual(['a', 'c']);
    expect(out.more).toBeUndefined();
    expect(det.more).toBeDefined();
    expect(loadedMatches(det, match)).toBe(2);
  });
});

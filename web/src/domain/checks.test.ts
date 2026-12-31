import type { SegmentationDataset } from '../api';
import { describe, expect, it } from 'vitest';
import {
  classificationReadiness,
  asksNormalLabel,
  fewestPhotos,
  synthesisEntry,
  classificationWarnings,
  labelImbalance,
  detectionReadiness,
  detectionWarnings,
} from './checks';
import { datasetWithCounts, detectionDataset, photo, smallDataset } from './testData';

describe('classificationReadiness', () => {
  it('같게 보이는 이름표가 있으면 이름 변경을 먼저 안내하고 학습을 막는다', () => {
    const ds = datasetWithCounts({ 양품: 11, ['양품'.normalize('NFD')]: 7, 불량: 23 });
    expect(classificationReadiness(ds)).toMatchObject({
      ready: false,
      reason: expect.stringContaining('‘양품’'),
    });
    expect(classificationWarnings(ds)).toEqual([
      expect.objectContaining({ id: 'ambiguous', body: expect.stringContaining('이름 변경') }),
    ]);
  });
  it('이름표가 하나뿐이면 만들 수 없다', () => {
    const r = classificationReadiness(datasetWithCounts({ 양품: 30 }));
    expect(r).toEqual({ ready: false, reason: '이름표가 2개 이상 필요합니다.' });
  });

  it('5장보다 적은 이름표가 있으면 그 이름을 알려 준다', () => {
    const r = classificationReadiness(datasetWithCounts({ 양품: 30, 불량: 4 }));
    expect(r).toEqual({
      ready: false,
      reason: "'불량' 사진이 4장입니다. 최소 5장이 필요하므로 1장 이상 추가하십시오.",
    });
  });

  it('5장이면 만들 수 있고, 쓰는 사진 수를 말해 준다', () => {
    const r = classificationReadiness(datasetWithCounts({ 양품: 5, 불량: 5 }));
    expect(r).toEqual({ ready: true, reason: '사진 10장 · 이름표 2개로 학습할 수 있습니다.' });
  });

  it('이름표가 없는 사진은 세지 않는다', () => {
    const ds = smallDataset();
    expect(classificationReadiness(ds).ready).toBe(false); // 불량 2장, 양품 3장
  });
});

describe('fewestPhotos', () => {
  it('기준보다 적은 이름표 가운데 가장 적은 것을 찾고, 빈 이름표와 충분한 이름표는 넘긴다', () => {
    const least = (counts: Record<string, number>) =>
      fewestPhotos(datasetWithCounts(counts), 40)?.name ?? null;
    expect(least({ 양품: 80, 긁힘: 39, 찍힘: 24 })).toBe('찍힘');
    expect(least({ 양품: 40, 불량: 40 })).toBeNull();
    expect(least({ 양품: 80, 불량: 0 })).toBeNull();
  });
});

describe('classificationWarnings', () => {
  it('문제가 없으면 "준비 완료" 하나만 낸다', () => {
    const w = classificationWarnings(datasetWithCounts({ 양품: 40, 불량: 45 }));
    expect(w.map((x) => x.id)).toEqual(['ok']);
    expect(w[0]?.tone).toBe('ok');
  });

  it('40장 미만이면 경고, 5장 미만이면 만들 수 없다는 말을 덧붙인다', () => {
    const w = classificationWarnings(datasetWithCounts({ 양품: 8, 불량: 3 }));
    expect(w).toHaveLength(2);
    expect(w[0]?.title).toBe("'양품' 사진 8장");
    expect(w[0]?.body).not.toContain('학습할 수 없습니다');
    expect(w[1]?.body).toContain('5장 미만에서는 학습할 수 없습니다.');
    expect(w[1]?.action).toEqual({ kind: 'addMore', label: "'불량' 사진 추가", labelId: 'L1' });
  });

  it('사진 수가 3배 이상 차이 나면 숫자와 함께 불균형을 먼저 알리고, 적은 쪽 추가를 권한다', () => {
    const ds = datasetWithCounts({ 양품: 406, 불량: 32 });
    const w = classificationWarnings(ds, '양품');
    expect(w[0]?.id).toBe('imbalance');
    expect(w[0]?.body).toContain("'양품' 406장, '불량' 32장으로 약 13배 차이입니다.");
    expect(w[0]?.body).toContain('불량을 양품으로 판정하기 쉬운 모델이 됩니다');
    expect(w[0]?.action).toEqual({ kind: 'addMore', label: "'불량' 사진 추가", labelId: 'L1' });
    // 양품 이름표를 모르면 불량이라고 단정하지 않는다
    expect(classificationWarnings(ds)[0]?.body).toContain("'불량'을 놓치기 쉬운 모델");
    // 적은 이름표의 "40장 미만" 경고는 같은 단추를 겹쳐 달지 않는다
    expect(classificationWarnings(datasetWithCounts({ 양품: 60, 불량: 10 }))[1]?.action).toBe(
      undefined,
    );
  });

  it('차이가 3배 미만이면 불균형을 알리지 않는다', () => {
    expect(labelImbalance(datasetWithCounts({ 양품: 50, 불량: 20 }))).toBeNull();
    expect(labelImbalance(datasetWithCounts({ 양품: 60, 불량: 20 }))?.ratio).toBe(3);
  });

  it('중복 쌍과 이름표 없는 사진을 알린다', () => {
    const ds = datasetWithCounts({ 양품: 45, 불량: 45 });
    ds.photos['0-1'] = photo('0-1', { duplicateOf: '0-0' });
    ds.photos['u'] = photo('u');
    ds.unlabeled = ['u'];
    const w = classificationWarnings(ds);
    expect(w.map((x) => x.id)).toEqual(['dups', 'unlabeled']);
    expect(w[0]?.title).toBe('중복 사진 1쌍');
    expect(w[1]).toMatchObject({ tone: 'info', title: '이름표 없는 사진 1장' });
  });
});

describe('위치 찾기 점검', () => {
  it('불량 없음만 확인했거나 박스가 있는 사진을 확인하지 않았으면 만들 수 없다', () => {
    const data = detectionDataset(11);
    const [first, ...rest] = Object.values(data.annotations);
    first!.reviewed = false;
    for (const a of rest) a.boxes = [];
    expect(detectionReadiness(data)).toEqual({
      ready: false,
      reason: '학습하려면 확인한 사진 중 불량 박스가 있는 사진이 한 장 이상 필요합니다.',
    });
  });

  it('확인한 사진이 10장이 되면 만들 수 있다', () => {
    expect(detectionReadiness(detectionDataset(9))).toEqual({
      ready: false,
      reason: '사진을 10장 이상 확인하십시오 (현재 9장).',
    });
    expect(detectionReadiness(detectionDataset(10))).toEqual({
      ready: true,
      reason: '박스를 확인한 사진 10장으로 학습할 수 있습니다.',
    });
  });

  it('종류마다 박스 15개 미만이면 경고하고, 안 본 사진 수를 알린다', () => {
    const w = detectionWarnings(detectionDataset(10, 12, 1));
    expect(w.map((x) => x.id)).toEqual(['boxes-긁힘', 'boxes-찍힘', 'unseen']);
    expect(w[0]?.title).toBe("'긁힘' 박스 5개");
    expect(w[2]?.title).toBe('미확인 사진 2장');
  });

  it('박스가 충분하고 모두 봤다면 경고가 없다', () => {
    const ds = detectionDataset(12, 12, 3);
    expect(detectionWarnings(ds)).toEqual([]);
    expect(detectionWarnings({ ...ds, duplicateCount: 2 })).toMatchObject([
      { title: '중복 사진 2쌍' },
    ]);
  });
});

describe('양품만 있는 경우의 합성 학습 안내', () => {
  it('이름으로 양품을 추측하지 않고, 권한과 사진 수를 확인합니다', () => {
    const project = { task: 'goodbad', normalLabel: '양품' } as const;
    const data = datasetWithCounts({ 양품: 5 });
    expect(synthesisEntry({ ...project, normalLabel: null }, data)).toBe('needNormal');
    expect(synthesisEntry(project, data)).toBe('available');
    expect(classificationReadiness(data).ready).toBe(false);
    expect(synthesisEntry({ ...project, task: 'kinds' }, data)).toBeNull();
    expect(
      synthesisEntry({ ...project, access: { role: 'viewer', actions: ['read'] } }, data),
    ).toBeNull();
    expect(
      synthesisEntry(
        { ...project, normalLabel: null, access: { role: 'team', actions: ['read', 'operate'] } },
        data,
      ),
    ).toBeNull();
    expect(synthesisEntry(project, datasetWithCounts({ 양품: 4 }))).toBeNull();
    expect(synthesisEntry(project, datasetWithCounts({ 양품: 5, 불량: 1 }))).toBeNull();
    expect(
      synthesisEntry(project, datasetWithCounts({ 양품: 5, ['양품'.normalize('NFD')]: 0 })),
    ).toBeNull();
  });

  it('영역 분할에서는 확인한 양품 열 장과 불량 종류가 필요합니다', () => {
    const project = { task: 'segmentation', normalLabel: null } as const;
    const ds: SegmentationDataset = {
      kind: 'segmentation',
      classes: ['얼룩'],
      photos: [],
      masks: {},
      readiness: {
        reviewed: 10,
        total: 12,
        ready: false,
        code: 'not_enough_masks',
        reason: null,
        warnings: [],
        train: 0,
        val: 0,
        test: 0,
        photosPerClass: { 얼룩: 0 },
      },
    };
    expect(synthesisEntry(project, ds)).toBe('available');
    expect(synthesisEntry(project, { ...ds, classes: [] })).toBe('needClass');
    expect(synthesisEntry(project, { ...ds, classes: ['background'] })).toBe('needClass');
    for (const changes of [
      { reviewed: 9 },
      { photosPerClass: { 얼룩: 1 } },
      { code: 'reserved_mask_class' },
    ]) {
      expect(
        synthesisEntry(project, { ...ds, readiness: { ...ds.readiness, ...changes } }),
      ).toBeNull();
    }
  });
});

describe('학습 전에 양품 이름표 묻기', () => {
  const project = { task: 'goodbad' as const, normalLabel: null };
  const fresh = { declined: false };
  it('이름표가 두 개 이상이면 양품처럼 보이는 이름이 있어도 묻는다', () => {
    expect(asksNormalLabel(project, ['원형', '긁힘'], fresh)).toBe(true);
    expect(asksNormalLabel(project, ['양품', 'OK', '긁힘'], fresh)).toBe(true);
    expect(asksNormalLabel(project, ['원형'], fresh)).toBe(false);
    expect(asksNormalLabel(project, ['양품', '긁힘'], fresh)).toBe(true);
  });
  it('답했거나 종류 분류이거나 이미 학습했으면 묻지 않는다', () => {
    const labels = ['원형', '긁힘'];
    expect(asksNormalLabel(project, labels, { declined: true })).toBe(false);
    for (const change of [
      { normalLabel: '원형' },
      { task: 'kinds' as const },
      { latestModelId: 'm1' },
      { activeModelId: 'm1' },
      { normalLabelRequired: true },
      { legacyNormalLabels: [] },
    ])
      expect(asksNormalLabel({ ...project, ...change }, labels, fresh)).toBe(false);
  });
});

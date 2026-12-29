import { describe, expect, it } from 'vitest';
import {
  boxFromDrag,
  cleanRule,
  confidenceLevel,
  draftProblems,
  emptyDraft,
  growBox,
  loadDraft,
  loadUnsent,
  matchesPattern,
  moveBox,
  resizeBox,
  satisfies,
  saveDraft,
  scoreFloor,
  sortReadingOrder,
  weakestIndex,
} from './reading';

describe('상자 편집', () => {
  it('거꾸로 끌어도 같은 상자이고 사진 밖은 잘라내며 너무 작으면 만들지 않는다', () => {
    expect(boxFromDrag([50, 40], [10, 8], 100, 100)).toEqual([10, 8, 50, 40]);
    expect(boxFromDrag([-20, -5], [30, 130], 100, 100)).toEqual([0, 0, 30, 100]);
    expect(boxFromDrag([10, 10], [12, 40], 100, 100)).toBeNull();
  });

  it('옮기면 크기를 지키고 사진 밖으로 나가지 않는다', () => {
    expect(moveBox([10, 10, 30, 20], 100, -50, 120, 80)).toEqual([100, 0, 120, 10]);
  });

  it('모서리를 끌면 반대 모서리는 그대로이고 최소 크기를 지킨다', () => {
    expect(resizeBox([10, 10, 50, 30], 'se', [80, 60], 100, 100)).toEqual([10, 10, 80, 60]);
    expect(resizeBox([10, 10, 50, 30], 'nw', [49, 29], 100, 100)).toEqual([46, 26, 50, 30]);
    expect(growBox([10, 10, 50, 30], -100, 5, 60, 40)).toEqual([10, 10, 14, 35]);
  });

  it('읽는 순서는 위쪽 다음 왼쪽이다', () => {
    const items = [
      { id: 'b', box: [50, 10, 90, 20] as [number, number, number, number] },
      { id: 'c', box: [5, 40, 30, 50] as [number, number, number, number] },
      { id: 'a', box: [5, 10, 40, 20] as [number, number, number, number] },
    ];
    expect(sortReadingOrder(items).map((i) => i.id)).toEqual(['a', 'b', 'c']);
  });
});

describe('규칙', () => {
  it('@는 영문 대문자, #은 숫자, 나머지는 그대로다', () => {
    expect(matchesPattern('KA-######', 'KA-387614')).toBe(true);
    expect(matchesPattern('KA-######', 'KA-38761O')).toBe(false);
    expect(matchesPattern('@@-##', 'ab-12')).toBe(false);
  });

  it('규칙이 없으면 판단하지 않고, 있으면 모든 조건을 지켜야 한다', () => {
    expect(satisfies('x', {})).toBeNull();
    expect(satisfies('4539578763621486', { checksum: 'luhn' })).toBe(true);
    expect(satisfies('4539578763621487', { checksum: 'luhn' })).toBe(false);
    expect(satisfies('AB12', { allowed: 'AB1', length: 4 })).toBe(false);
    expect(satisfies('AB12', { allowed: 'AB12', length: 4 })).toBe(true);
  });

  it('빈 칸은 서버에 보내지 않고 규칙 종류별 점수 하한을 말한다', () => {
    expect(cleanRule({ expected: '', length: 0, pattern: 'A#', checksum: null })).toEqual({
      pattern: 'A#',
    });
    expect(scoreFloor({ expected: 'A' })).toBe(0.5);
    expect(scoreFloor({ pattern: '#' })).toBe(0.65);
    expect(scoreFloor({ length: 4 })).toBe(0.95);
    expect(scoreFloor({})).toBe(0.98);
  });
});

describe('결과', () => {
  it('가장 낮은 문자와 기준 대비 신뢰 수준을 말한다', () => {
    expect(weakestIndex([0.99, 0.62, 0.97])).toBe(1);
    expect(weakestIndex([])).toBe(-1);
    expect(confidenceLevel(0.96, 0.9)).toBe('high');
    expect(confidenceLevel(0.96, null)).toBe('mid');
    expect(confidenceLevel(0.3, 0.9)).toBe('low');
  });
});

describe('초안', () => {
  const store = () => {
    const m = new Map<string, string>();
    return {
      getItem: (k: string) => m.get(k) ?? null,
      setItem: (k: string, v: string) => void m.set(k, v),
    };
  };

  it('저장하고 다시 읽으며 깨진 값은 빈 초안으로 읽는다', () => {
    const s = store();
    const d = {
      ...emptyDraft(),
      referencePhotoId: 'p1',
      regions: [{ id: 'r1', box: [0, 0, 10, 10] as [number, number, number, number], rule: {} }],
    };
    saveDraft('a', d, s);
    expect(loadDraft('a', s).regions).toHaveLength(1);
    s.setItem('mv-reading-draft:b', '{깨짐');
    expect(loadDraft('b', s)).toEqual(emptyDraft());
    expect(loadDraft('c', null)).toEqual(emptyDraft());
  });

  it('팀에서는 계정마다 따로 두고, 작성자가 없는 이전 초안은 보이지도 지워지지도 않는다', () => {
    const s = store();
    const mine = { ...emptyDraft(), referencePhotoId: 'p1' };
    saveDraft('a', mine, s, 'one');
    expect(loadDraft('a', s, 'one').referencePhotoId).toBe('p1');
    expect(loadDraft('a', s, 'two')).toEqual(emptyDraft());
    expect(loadDraft('a', s)).toEqual(emptyDraft());
    // 이전 버전과 로그인 없는 설치의 키
    saveDraft('a', { ...mine, referencePhotoId: 'old' }, s);
    expect(s.getItem('mv-reading-draft:a')).toContain('old');
    expect(loadDraft('a', s, 'two')).toEqual(emptyDraft());
    expect(loadDraft('a', s, 'one').referencePhotoId).toBe('p1');
    expect(loadDraft('a', s).referencePhotoId).toBe('old');
  });

  it('서버에 저장하지 못한 사본은 시작한 서버 초안과 함께 남고, 초안의 내용에는 섞이지 않는다', () => {
    const s = store();
    const mine = { ...emptyDraft(), referencePhotoId: 'p1' };
    saveDraft('a', mine, s, 'one', { revision: 'r1' });
    expect(loadDraft('a', s, 'one')).toEqual(mine);
    expect(loadUnsent('a', s, 'one')).toEqual({ draft: mine, revision: 'r1' });
    expect(loadUnsent('a', s, 'two')).toBeNull();
    // 서버가 받았으면 표시가 없다
    saveDraft('a', mine, s, 'one');
    expect(loadUnsent('a', s, 'one')).toBeNull();
    saveDraft('a', mine, s, 'one', { revision: null });
    expect(loadUnsent('a', s, 'one')).toEqual({ draft: mine, revision: null });
    expect(loadUnsent('a', null, 'one')).toBeNull();
  });

  it('리더를 만들기 전에 서버가 거절할 이유를 먼저 찾는다', () => {
    const size = { width: 100, height: 50 };
    const base = {
      ...emptyDraft(),
      referencePhotoId: 'p',
      regions: [{ id: 'r', box: [0, 0, 20, 10] as [number, number, number, number], rule: {} }],
    };
    expect(draftProblems(emptyDraft(), size, { transcriptModelId: null })).toEqual([
      'no_reference',
      'no_regions',
      'no_calibration',
    ]);
    expect(draftProblems(base, size, { transcriptModelId: null })).toEqual(['no_calibration']);
    expect(
      draftProblems({ ...base, calibration: [{ photoId: 'p', texts: [''] }] }, size, {
        transcriptModelId: null,
      }),
    ).toEqual(['calibration_incomplete']);
    expect(
      draftProblems({ ...base, regions: [{ id: 'r', box: [0, 0, 200, 10], rule: {} }] }, size, {
        transcriptModelId: 'm',
      }),
    ).toEqual(['box_outside']);
    expect(draftProblems(base, size, { transcriptModelId: 'm' })).toEqual([]);
  });
});

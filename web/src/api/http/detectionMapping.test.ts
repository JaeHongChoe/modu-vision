import { expect, it } from 'vitest';
import type { DetectionDataset } from '../types';
import { rotated } from '../../messages.rotated';
import { inspectionBlock } from '../../domain/nextStep';
import type { DetectionEvaluation } from './serverTypes';
import { detectionFacts, detectionJudgment, detectionResults } from './detectionMapping';

it('회전 후보의 축 정렬 확신도도 끝값으로 올리거나 내리지 않는다', () => {
  expect(rotated.alignFacts(3.08, 0.99996)).toBe('축 각도 3.08° · 확신도 99.99% 초과');
  expect(rotated.alignFacts(null, 0.9094)).toBe('확신도 90.94%');
  expect(rotated.alignFacts(null, null)).toBe('');
});

it('축 정렬이 거절되면 후보가 없을 때와 여러 개일 때를 구분합니다', () => {
  expect(rotated.onePartRequired(0)).toContain('검출 후보가 없습니다');
  expect(rotated.onePartRequired(1)).toContain('사진 전체를 확인');
  expect(rotated.onePartRequired(3)).toContain(
    '검출 후보가 3개입니다. 같은 부품에 박스가 겹쳤는지',
  );
});

it.each([{ truncated: true }, { reason: 'box_limit' }])(
  '후보 수 한도를 넘으면 표시한 수와 전체 수를 구분하고 축 정렬 거절 이유도 알립니다 %j',
  (partial) => {
    const result = detectionJudgment(
      {
        ...partial,
        name: 'photo.png',
        width: 300,
        height: 100,
        boxes: [{ cls: '긁힘', x: 10, y: 10, w: 50, h: 10, confidence: 0.96 }],
        verdict: 'REVIEW',
        alignment: { verdict: 'REVIEW', reason: 'one_part_required' },
      },
      { id: 'a', file: 'photo.png', url: '/thumbnail' },
      0.1,
    );
    expect(result.tone).toBe('recheck');
    expect(result.reason).toContain('후보 중 1곳만 표시합니다. 박스 수가 표시 한도를 넘었습니다.');
    expect(result.oriented?.limitReached).toBe(true);
    expect(rotated.onePartRequired(result.marks.length, result.oriented?.limitReached)).toContain(
      '검출 후보 수가 한도를 넘어',
    );
  },
);

it('states server object counts, including zero, for each class', () => {
  expect(
    detectionFacts({
      긁힘: { found: 4, missed: 2, false: 3 },
      찍힘: { found: 0, missed: 0, false: 0 },
    }),
  ).toEqual([
    { tone: 'bad', text: "'긁힘': 검출 4곳 · 놓침 2곳 · 잘못 검출 3곳" },
    { tone: 'ok', text: "'찍힘': 검출 0곳 · 놓침 0곳 · 잘못 검출 0곳" },
  ]);
});

it.each([{ countsComplete: false }, { truncatedPhotos: 2 }])(
  '박스 수 한도를 넘으면 일부만 맞은 성적을 통과로 읽지 않는다 %j',
  (partial) => {
    const result = detectionResults(
      {
        ...partial,
        split: 'val',
        totalPhotos: 30,
        usedForSelection: true,
        perClass: { 긁힘: { found: 30, missed: 0, false: 0 } },
        mistakes: [],
        defectivePhotos: 30,
        photosWithMatchedDefect: 30,
        validationRecall: {
          object: { hit: 30, total: 30, rate: 1 },
          photo: { hit: 30, total: 30, rate: 1 },
        },
        recallFirstSorting: { defects: 30, good: 5, goodSaved: 5, threshold: 0.5 },
        pretrainedWeights: { used: true, reason: null },
      },
      null,
    );
    expect(result.headline.before).toContain('박스 수가 한도를 넘어 평가를 마치지 못했습니다');
    expect(result.dense).toMatchObject({
      weak: true,
      photo: null,
      object: null,
      next: 'boxLimit',
      reliable: [],
    });
    expect(inspectionBlock(result.dense)).toBe('recall');
    expect(result.detection?.sortingSummary).toBe('');
    expect(result.facts).toEqual([
      { tone: 'bad', text: "남은 박스만 집계 · '긁힘': 검출 30곳 · 놓침 0곳 · 잘못 검출 0곳" },
    ]);
  },
);

it('shows a false detection once and omits changed ground truth for a stale evaluation', () => {
  const mark = { cls: '긁힘', x: 30, y: 20, w: 40, h: 10, confidence: null };
  const photo = { id: 'a', file: 'part.png', url: '/thumbnail' };
  const ds: DetectionDataset = {
    kind: 'detection',
    photos: [photo],
    classes: ['긁힘'],
    annotations: {
      a: { reviewed: true, boxes: [{ id: 't', cls: '긁힘', x: 20, y: 20, w: 10, h: 10 }] },
    },
  };
  const ev: DetectionEvaluation = {
    split: 'val',
    totalPhotos: 1,
    usedForSelection: true,
    perClass: {},
    mistakes: [
      {
        photoId: 'a',
        name: photo.file,
        width: 300,
        height: 100,
        missed: [mark],
        false: [{ ...mark, confidence: 0.67 }],
      },
    ],
  };

  const live = detectionResults(ev, ds);
  expect(live.detection?.mistakes[0]?.marks.map((m) => m.tone)).toEqual(['bad', 'accent', 'warn']);
  // 결과 화면의 불량 종류 거르기: 놓친 박스와 잘못 그린 박스의 종류
  expect(live.detection?.mistakes[0]?.classes).toEqual([mark.cls]);
  expect(live.advice).toContain('모델을 고르는 데도 사용했습니다');
  const saved = (truthBoxes?: DetectionEvaluation['mistakes'][number]['truthBoxes']) =>
    detectionResults(
      {
        ...ev,
        manifestDigest: 'saved',
        mistakes: [{ ...ev.mistakes[0]!, ...(truthBoxes === undefined ? {} : { truthBoxes }) }],
      },
      ds,
      undefined,
      () => ({ ...photo, url: '/evidence' }),
    ).detection!.mistakes[0]!;
  const atTraining = saved([{ id: 'b', cls: '긁힘', x: 150, y: 0, w: 60, h: 20 }]);
  expect(atTraining.photo.url).toBe('/evidence');
  expect(atTraining.marks[1]).toMatchObject({ x: 50, y: 0, w: 20, h: 20, tone: 'accent' });
  expect(saved([]).marks.map((m) => m.tone)).toEqual(['bad', 'warn']);
  expect(saved([]).truthUnavailable).toBeUndefined();
  expect(saved(null).truthUnavailable).toBe(true);
  expect(saved().marks.map((m) => m.tone)).toEqual(['bad', 'warn']);
  const stale = detectionResults({ ...ev, stale: true }, ds);
  expect(stale.detection?.mistakes[0]?.marks.map((m) => m.tone)).toEqual(['bad', 'warn']);
  expect(stale.advice).toContain('학습 후 사진이나 박스가 바뀌었습니다');
});

it.each([
  ['OK', '합격'],
  ['NG', '불합격'],
  ['REVIEW', '재검'],
] as const)(
  'uses the server verdict %s and labels predicted boxes with confidence',
  (verdict, label) => {
    const result = detectionJudgment(
      {
        name: 'photo.png',
        width: 300,
        height: 100,
        verdict,
        boxes:
          verdict === 'OK' ? [] : [{ cls: '긁힘', x: 30, y: 20, w: 60, h: 30, confidence: 0.64 }],
      },
      { id: 'new', file: 'photo.png', url: 'blob:photo' },
      0.4,
    );
    expect(result.verdict).toBe(label);
    if (verdict === 'REVIEW') expect(result.reason).toContain('사진 전체를 확인');
    else expect(result.reason).not.toContain('사진 전체를 확인');
    if (verdict === 'OK') expect(result.marks).toHaveLength(0);
    else
      expect(result.marks[0]).toMatchObject({
        x: 10,
        y: 20,
        w: 20,
        h: 30,
        label: '긁힘 · 확신도 64%',
      });
  },
);

it('겹친 후보의 순서와 끝값에 가까운 확신도를 보존한다', () => {
  const values = [0.999999, 0.9984, 0.000001, null];
  const result = detectionJudgment(
    {
      name: 'photo.png',
      width: 300,
      height: 100,
      verdict: 'NG',
      boxes: values.map((confidence) => ({ cls: '긁힘', x: 30, y: 20, w: 60, h: 30, confidence })),
    },
    { id: 'new', file: 'photo.png', url: 'blob:photo' },
    0.4,
  );
  expect(result.marks.map((m) => m.label)).toEqual([
    '긁힘 · 확신도 99.99% 초과',
    '긁힘 · 확신도 99.84%',
    '긁힘 · 확신도 0.01% 미만',
    '긁힘 · 확신도 없음',
  ]);
});

it.each(['val', 'test'] as const)(
  '회전 박스 지표와 불량 위치 제목에 같은 %s 묶음을 씁니다',
  (split) => {
    const result = detectionResults(
      {
        split,
        totalPhotos: 1,
        usedForSelection: split === 'val',
        perClass: { 긁힘: { found: 0, missed: 1, false: 0 } },
        mistakes: [],
        orientedMetrics: { photos: 1, truthBoxes: 1, budgets: [] },
      },
      null,
    );
    expect(result.headline.before).toContain(split === 'test' ? '시험 사진' : '검증 사진');
    expect(result.detection?.split).toBe(split);
  },
);

it('이름표마다 센 수를 서버가 읽을 수 없어도 나머지 평가를 보여 줍니다', () => {
  const shown = detectionResults(
    { split: 'val', totalPhotos: 36, usedForSelection: true, mistakes: [] },
    null,
  );
  expect(shown.headline.before).toContain('36장');
  expect(shown.facts).toEqual([]);
});

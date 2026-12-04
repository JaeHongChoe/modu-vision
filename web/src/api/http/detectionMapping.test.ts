import { expect, it } from 'vitest';
import type { DetectionDataset } from '../types';
import type { DetectionEvaluation } from './serverTypes';
import { detectionFacts, detectionJudgment, detectionResults } from './detectionMapping';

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
  expect(live.advice).toContain('모델을 고르는 데도 사용했습니다');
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
    if (verdict === 'OK') expect(result.marks).toHaveLength(0);
    else expect(result.marks[0]).toMatchObject({ x: 10, y: 20, w: 20, h: 30, label: '긁힘 64%' });
  },
);

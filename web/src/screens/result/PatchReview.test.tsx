import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import type { PatchResults } from '../../api';
import { PatchSummary } from './PatchReview';

const result: PatchResults = {
  modelId: 'patch',
  task: 'segmentation',
  split: 'val',
  usedForSelection: true,
  stale: false,
  threshold: 0.5,
  total: 2,
  missed: 0,
  falseRejects: 1,
  review: 0,
  photos: [
    { name: '가', split: 'val', defective: true, score: 0.8, verdict: 'NG' },
    { name: '나', split: 'val', defective: false, score: 0.6, verdict: 'NG' },
  ],
};
const show = (change: Partial<PatchResults>) =>
  renderToStaticMarkup(
    <PatchSummary
      project={{ task: 'segmentation', name: '영역' }}
      facts={{ ...result, ...change }}
      embedded
    />,
  ).split('<div class="score">')[1]!;

it('재검이 없어도 양품을 모두 불합격으로 판정했으면 재검 수 옆에 알립니다', () => {
  const text = show({});
  expect(text).toContain('재검 0장');
  expect(text).toContain('검증에 쓴 양품 1장을 모두 불합격으로 판정했습니다');
  expect(text).toContain('과검출한 양품은 재검 수에 포함되지 않습니다.');
  expect(show({ split: 'test', usedForSelection: false })).toContain('시험에 쓴 양품');
});

it('양품이 없거나 일부만 과검출하거나 전체를 확인하지 못하면 전부라고 하지 않습니다', () => {
  expect(show({ total: 1, falseRejects: 0, photos: result.photos.slice(0, 1) })).not.toContain(
    '모두 불합격',
  );
  expect(show({ total: 3 })).not.toContain('모두 불합격');
  expect(
    show({
      total: 3,
      review: 1,
      photos: [
        ...result.photos,
        { name: '다', split: 'val', defective: false, score: 0.4, verdict: 'REVIEW' },
      ],
    }),
  ).not.toContain('모두 불합격');
});

import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import type { Results } from '../api/types';
import { ConfusionCell, ScoreBlock } from './ScoreBlock';

it('사진이 없는 칸은 대각선이라도 0만 보이고 정답 강조나 사진 열기가 없습니다', () => {
  const open = { label: '사진 열기', onClick: vi.fn() };
  for (const hit of [true, false]) {
    expect(renderToStaticMarkup(<ConfusionCell count={0} hit={hit} open={open} />)).toBe(
      '<td>0</td>',
    );
  }
  expect(renderToStaticMarkup(<ConfusionCell count={1} hit />)).toContain(
    '1<small class="cm-tag">정답',
  );
  expect(renderToStaticMarkup(<ConfusionCell count={1} hit={false} open={open} />)).toContain(
    'aria-label="사진 열기">1<small class="cm-tag">오판정',
  );
});

const shown = (over: Partial<Results>) =>
  renderToStaticMarkup(
    <ScoreBlock
      results={{
        score: '95%',
        cohort: 'test',
        tally: { correct: 95, total: 100 },
        headline: { before: '', highlight: '', after: '' },
        facts: [],
        advice: '',
        wrong: [],
        metrics: [],
        ...over,
      }}
    />,
  );
const big = (html: string) => /class="num">([^<]*)</.exec(html)?.[1];

it('오분류가 없으면 놓친 불량을 크게 표시하고 정확도는 작게 표시합니다', () => {
  const outcome = { defects: 5, missed: 5, errors: null, goods: 95, overcalls: 0 };
  const judged = shown({ outcome });
  expect(big(judged)).toBe('놓침 5 / 5');
  expect(judged).toContain('놓친 불량 / 불량 사진');
  expect(judged).toContain('양품 95장 중 0장 과검출 · 정답 95 / 100 · 정확도 95%');
  expect(big(shown({ outcome: { ...outcome, defects: 0, missed: 0 } }))).toBe('미측정');
  const wrong = shown({ outcome: { ...outcome, errors: 3, missed: 0 } });
  expect(big(wrong)).toBe('오분류 3 / 5');
  expect(wrong).toContain('불량을 양품으로 오분류');
  expect(wrong).toContain('저장한 판정 기준에서 놓친 불량 0장');
  const sorted = shown({});
  expect(big(sorted)).toBe('정답 95 / 100');
  expect(sorted).toContain('시험 사진 정답');
  expect(shown({ score: null, cohort: 'val' })).toContain('검증 사진 정답');
  expect(shown({ score: null })).not.toContain('%');
});

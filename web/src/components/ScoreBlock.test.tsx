import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import { ConfusionCell } from './ScoreBlock';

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

import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import type { InspectionRow } from '../../api';
import { reviewFlow } from '../../messages.review';
import { SecondCheckState } from './SecondCheckNotice';

const line = (outcome: InspectionRow['secondCheck'], own: boolean) =>
  renderToStaticMarkup(
    <SecondCheckState outcome={outcome} basis={undefined} own={own} me="이민수 (minsu)" />,
  ).replace(/<[^>]+>/g, '');

it('동의한 본인에게는 본인의 이름으로, 첫 사람과 다른 사람에게는 이름 없이 말한다', () => {
  expect(line('agreed', true)).toBe('두 사람 확인 동의 · 이 판정에 동의했습니다 · 이민수 (minsu)');
  expect(line('agreed', false)).toBe('두 사람 확인 동의 · 다른 사람이 이 판정에 동의했습니다.');
});

it('두 사람 확인을 쓰지 않으면 저장한 사실만 말한다', () => {
  expect(line(null, false)).not.toMatch(/두 사람|다른 사람|동의/);
  expect(line(undefined, false)).toBe(line(null, false));
});

it('판정한 줄은 사람이 한 일과 지금 상태를 차례로 말하고, 재검을 확정한 판정이라고 하지 않는다', () => {
  const said = (waits: Parameters<typeof reviewFlow.decidedLine>[3]) =>
    reviewFlow.decidedLine(waits ? '재검' : '합격', '이민수', '14:05', waits);
  expect(said('pending')).toBe(
    '합격 의견을 냈습니다 · 두 번째 확인을 기다립니다 · 이민수 · 14:05',
  );
  expect(said('disagreed')).toBe('합격 의견을 냈습니다 · 의견이 갈려 재검입니다 · 이민수 · 14:05');
  for (const waits of ['agreed', 'unmatched', 'other'] as const)
    expect(said(waits)).toMatch(/^합격 의견을 냈습니다 · .*재검입니다 · 이민수 · 14:05$/);
  // 두 사람 확인을 쓰지 않거나 확인이 끝난 확정은 전과 같다.
  expect(said(null)).toBe('확정함: 합격 · 이민수 · 14:05');
});

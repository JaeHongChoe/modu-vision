import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { changedDecisions, CorrectionList } from './CorrectionList';

it('삭제 뒤 전체 목록과 확인하지 못한 판정은 따로 읽고 모두 저장할 수 있다', () => {
  const correctionIds = Array.from({ length: 200 }, (_, i) => `photo-${i + 1}`);
  const removal = { correctionIds, unverifiedDecisionIds: ['unreadable'] };
  const html = renderToStaticMarkup(<CorrectionList removal={removal} receipt />);
  expect(html).toContain('photo-200');
  expect(html.split('</details>')[0]).not.toContain('unreadable');
  expect(html.split('</details>')[1]).toContain('unreadable');
  for (const text of ['잘못된 합격', '전체 복사', '텍스트 파일로 저장', 'deleted-projects.jsonl'])
    expect(html).toContain(text);
});

it('확인 창 뒤 추가된 판정은 보이는 다섯 건 밖의 교체도 센다', () => {
  const correctionIds = ['1', '2', '3', '4', '5'];
  const before = { correctionIds, allCorrectionIds: [...correctionIds, '6'] };
  expect(changedDecisions(before, before)).toBe('');
  expect(
    changedDecisions(before, {
      correctionIds,
      allCorrectionIds: [...correctionIds, '7'],
      unverifiedDecisionIds: ['8'],
    }),
  ).toContain('2건 추가');
});

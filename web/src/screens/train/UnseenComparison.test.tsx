import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { Workload } from './UnseenComparison';

it('공통 사진 열 장에서 모델 재검이 없어도 보류한 다섯 장을 먼저 보입니다', () => {
  const a = { missed: 0, rejected: 0, review: 0, passed: 5, failed: 5, bound: null };
  const counts = { a: { ...a, held: true, toPerson: 5 }, b: { ...a, held: false, toPerson: 0 } };
  const html = renderToStaticMarkup(
    <Workload models={['a', 'b']} result={{ counts, differences: [] }} />,
  );
  expect(html).toMatch(
    /사람이 확인할 사진.*5장.*합격 후보 전부 보류.*0장.*모델 판정.*5 \/ 5 \/ 0장/,
  );
  expect(html.match(/전부 보류/g)).toHaveLength(1);
});

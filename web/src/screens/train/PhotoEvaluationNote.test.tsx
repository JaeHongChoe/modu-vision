import { renderToStaticMarkup } from 'react-dom/server';
import { it, expect } from 'vitest';
import { EvaluationNote } from './StartChecks';

it('다시 세는 동안 지난 평가 수와 추가 권고를 함께 내립니다', () => {
  const sample = { good: 3, defects: 3, minimum: 5, split: 'test' as const, passMinimum: 30 };
  const html = renderToStaticMarkup(<EvaluationNote sample={sample} counting />);
  expect(html).toContain('다시 세고 있습니다');
  expect(html).not.toMatch(/3장|추가하십시오/);
});

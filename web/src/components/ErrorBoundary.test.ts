import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ErrorBoundary } from './ErrorBoundary';

it('화면 오류는 복구 방법과 이동 단추를 먼저 보이고 기술 정보는 접어 둔다', () => {
  const boundary = new ErrorBoundary({ children: null });
  boundary.state = ErrorBoundary.getDerivedStateFromError(new Error('sample <failure>'));
  const html = renderToStaticMarkup(boundary.render());
  expect(html).toContain('마지막 작업이 저장됐는지 확인하십시오');
  expect(html).toMatch(
    /다시 불러오기.*오늘로.*<details[^>]*><summary>오류 상세 정보<\/summary>.*sample &lt;failure&gt;/,
  );
  expect(html).not.toMatch(/<details[^>]*\bopen/);
});

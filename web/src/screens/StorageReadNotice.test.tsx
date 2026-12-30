import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiError } from '../api';
import { ReadFailure } from './StorageReadNotice';

const sentence = '이번 버전은 라인 연동을 제공하지 않습니다.';
const shown = (error: unknown, block = false) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ReadFailure
          error={error}
          message="읽지 못했습니다."
          onRetry={() => undefined}
          block={block}
          standalone
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );

it.each([false, true])(
  '제공하지 않는 라인 기능은 오류와 다시 시도 대신 서버의 문장만 보인다 (%s)',
  (block) => {
    const html = shown(new ApiError('line_not_offered', sentence), block);
    expect(html).toContain(sentence);
    expect(html).toContain('role="status"');
    expect(html).not.toContain('읽지 못했습니다');
    expect(html).not.toContain('<button');
    expect(shown(new ApiError('internal', '오류'), block)).toContain('읽지 못했습니다');
  },
);

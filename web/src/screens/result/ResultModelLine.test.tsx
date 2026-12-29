import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ApiProvider } from '../../api/context';
import { createFakeApi } from '../../api/fake';
import { routingForecastKey } from '../../api/routingForecast';
import { ResultRegion } from './ResultModelLine';

const line = (forecast?: object) => {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  if (forecast) client.setQueryData(routingForecastKey('p', 'm'), forecast);
  return renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <ApiProvider api={createFakeApi()}>
        <ResultRegion compact projectId="p" modelId="m" />
      </ApiProvider>
    </QueryClientProvider>,
  );
};

describe('결과 화면 맨 위의 검사 영역 줄', () => {
  it('확인하는 동안의 문장을, 확인한 뒤에는 보이지 않는 같은 자리로 남긴다', () => {
    const text = '검사 영역을 확인하고 있습니다.';
    expect(line()).toContain('role="status"');
    expect(line()).toContain(text);
    const kept = line({});
    expect(kept).toContain('result-region-kept');
    expect(kept).toContain('aria-hidden="true"');
    expect(kept).toContain(text);
    expect(kept).not.toContain('role="status"');
    expect(kept).not.toContain('data-testid="result-region"');
  });

  it('검사 영역이 다르면 빈자리 대신 안내를 보인다', () => {
    const changed = line({ regionMismatch: true });
    expect(changed).not.toContain('result-region-kept');
    expect(changed).toContain('이전 검사 영역');
  });
});

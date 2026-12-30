import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ApiProvider, type Api } from '../../api';
import { ReportButton } from './ReportButton';

function show(floating: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(['report', 'p', 'none'], {
    id: 'report-1',
    state: 'completed',
    createdAt: '2026-12-30T00:00:00Z',
    downloadUrls: {},
  });
  return renderToStaticMarkup(
    <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
      <QueryClientProvider client={client}>
        <ReportButton
          compact
          floating={floating}
          projectId="p"
          target={{ kind: 'model', modelId: 'm' }}
        />
      </QueryClientProvider>
    </ApiProvider>,
  );
}

it('결과 화면에서 만든 보고서는 단추 아래의 창에 있어 판단과 표를 밀지 않는다', () => {
  const html = show(true);
  const [button, panel] = html.split('report-panel');
  expect(button).toContain('모델 결과 보고서');
  expect(button).not.toContain('HTML로 내려받기');
  for (const text of ['HTML로 내려받기', 'XLSX로 내려받기', '인쇄·PDF로 저장', '닫기'])
    expect(panel).toContain(text);
  const css = readFileSync(resolve(import.meta.dirname, '../../styles/result.css'), 'utf8');
  expect(css.match(/\.report-panel \{[^}]*\}/)?.[0]).toContain('position: absolute');
  // 검사 화면의 보고서는 지금처럼 단추 아래에 이어진다
  expect(show(false)).not.toContain('report-panel');
});

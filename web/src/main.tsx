import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createBrowserRouter, RouterProvider } from 'react-router-dom';
import { ErrorBoundary } from './components/ErrorBoundary';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { App } from './App';
import { ApiProvider } from './api';
// 어댑터를 연결하는 곳은 여기 한 군데다. 기본은 가짜 어댑터, VITE_API=http 이면 /api/v2 에 연결한다.
import { createFakeApi, parseFakeOptions } from './api/fake';
import { createHttpApi } from './api/http';
import { trackReads } from './api/readOrder';
import { queryDefaults } from './api/queryDefaults';
import { ownFetch } from './api/ownSignIn';
import { ThemeProvider } from './theme';
import { AssistantProvider } from './assistant/context';
import { createFakeAssistant, parseFakeAssistantOptions } from './assistant/fake';
import { createHttpAssistant } from './assistant/http';
import './styles/index.css';

const api =
  import.meta.env.VITE_API === 'http'
    ? createHttpApi({
        fetch: ownFetch,
        // 시험 빌드만 작은 묶음으로 여러 번 보내게 한다 (e2e-http/global-setup.ts).
        ...(import.meta.env.VITE_UPLOAD_BATCH_FILES
          ? { uploadBatch: { files: Number(import.meta.env.VITE_UPLOAD_BATCH_FILES) } }
          : {}),
      })
    : createFakeApi(parseFakeOptions(window.location.search));
// 도우미는 팀 서버(로그인 세션)에만 있다. 가짜 어댑터 화면에서는 장면을 흘리는 가짜 도우미를 쓰고,
// 로그인 없는 실제 백엔드 연결(개발용 프록시)에는 도우미가 없다.
const assistant =
  import.meta.env.VITE_TEAM_AUTH === '1'
    ? createHttpAssistant({ fetch: ownFetch })
    : import.meta.env.VITE_API === 'http'
      ? null
      : createFakeAssistant(parseFakeAssistantOptions(window.location.search), api);
const queryClient = new QueryClient({ defaultOptions: queryDefaults });
trackReads(queryClient.getQueryCache());

// 저장되지 않은 변경이 있으면 화면 안의 링크와 브라우저의 뒤로 가기를 함께 보호한다.
const router = createBrowserRouter([
  {
    path: '*',
    element: (
      <ErrorBoundary>
        <App />
      </ErrorBoundary>
    ),
  },
]);

createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    <ApiProvider api={api}>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <AssistantProvider api={assistant}>
            <RouterProvider router={router} />
          </AssistantProvider>
        </ThemeProvider>
      </QueryClientProvider>
    </ApiProvider>
  </StrictMode>,
);

import { useCallback, useEffect, useState } from 'react';
import {
  Link,
  Navigate,
  Route,
  Routes,
  useLocation,
  useMatch,
  useNavigate,
} from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useProject, type Step } from './api';
import { BrandMark, ThemeIcon } from './components/icons';
import { ErrorBoundary } from './components/ErrorBoundary';
import { JourneyHeader } from './components/JourneyHeader';
import { PageHeading } from './components/PageHeading';
import { DataScreen } from './screens/data/DataScreen';
import { ResultScreen } from './screens/result/ResultScreen';
import { StartScreen } from './screens/StartScreen';
import { TrainScreen } from './screens/TrainScreen';
import { AdvancedScreen } from './screens/train/AdvancedScreen';
import { EnhancementRoute } from './screens/enhancement/EnhancementRoute';
import { app as M, common } from './messages';
import { ProjectRoute } from './screens/access/ProjectRoute';
import { ProjectSettings } from './screens/access/ProjectSettings';
import { AdminScreen } from './screens/admin/AdminScreen';
import { TeamSession, AccountHeader, useAccount } from './screens/TeamSession';
import {
  AssistantDock,
  AssistantToggle,
  useDockOpen,
  type Attention,
} from './assistant/AssistantDock';
import { useMaybeAssistant } from './assistant/context';
import { useTheme } from './theme';
import { usePageTitle } from './usePageTitle';

function stepFromPath(pathname: string): Step {
  const m = /^\/p\/[^/]+\/(data|train|result)/.exec(pathname);
  return (m?.[1] as Step | undefined) ?? 'start';
}

function Shell() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { mode, cycle } = useTheme();
  const assistant = useMaybeAssistant();
  const user = useAccount();
  const isAdmin = user ? !!user.administrator : (assistant?.demoAdministrator ?? false);
  const dock = useDockOpen();
  const [attention, setAttention] = useState<Attention>('none');
  const onAttention = useCallback((a: Attention) => setAttention(a), []);
  const match = useMatch('/p/:projectId/*');
  const projectId = match?.params.projectId;
  const project = useProject(projectId).data;
  const current = stepFromPath(pathname);
  const running = project?.status === 'training';
  // 프로젝트 설정·관리·사용자·도우미 설정은 네 단계 밖의 화면이다. 여정 막대를 그리지 않는다.
  // 고급 학습의 /train/advanced/settings는 학습 단계 안이므로 막대를 그린다.
  const outsideJourney =
    /^\/p\/[^/]+\/settings$/.test(pathname) || /^\/(admin|users|assistant)(\/|$)/.test(pathname);
  // 도우미는 회사 키가 연결되었을 때만 머리글에 둔다. 연결 전에는 관리의 도우미 설정에서 연결한다.
  const assistantStatus = useQuery({
    queryKey: ['assistant', 'status'],
    queryFn: () => (assistant as NonNullable<typeof assistant>).status(),
    enabled: assistant !== null,
    staleTime: 60_000,
  });
  const assistantOn = assistant !== null && assistantStatus.data?.configured === true;

  // 칸 밖에 파일을 떨어뜨려도 브라우저가 그 파일을 열어 버리지 않게 한다.
  useEffect(() => {
    const stop = (e: DragEvent) => e.preventDefault();
    window.addEventListener('dragover', stop);
    window.addEventListener('drop', stop);
    return () => {
      window.removeEventListener('dragover', stop);
      window.removeEventListener('drop', stop);
    };
  }, []);

  const reached = new Set<Step>(['start', ...(project?.reached ?? [])]);
  if (project?.access && !project.access.actions.includes('operate')) reached.delete('train');
  const go = (step: Step) => navigate(step === 'start' ? '/' : `/p/${projectId}/${step}`);
  const label = M.themeLabel[mode];

  return (
    <>
      <a className="sr" href="#main">
        {M.skipToMain}
      </a>
      <header className="top">
        <div className="top-in">
          <Link className="brand" to="/" aria-label={M.brandLink}>
            <BrandMark />
            <span>{M.brandName}</span>
            <span className="proj">{current === 'start' ? '' : (project?.name ?? '')}</span>
          </Link>
          {!projectId || outsideJourney ? (
            <span />
          ) : (
            <JourneyHeader
              current={current}
              reached={reached}
              trainingRunning={running}
              hasProject={projectId !== undefined}
              onNavigate={go}
            />
          )}
          <div className="top-tools">
            {assistantOn && (
              <AssistantToggle
                open={dock.open}
                onToggle={() => dock.setOpen(!dock.open)}
                attention={attention}
                compact={projectId === undefined}
              />
            )}
            <button
              type="button"
              className="btn theme-btn"
              onClick={cycle}
              aria-label={M.themeButton(label)}
              title={M.themeButton(label)}
            >
              <ThemeIcon mode={mode} />
            </button>
            <AccountHeader />
          </div>
        </div>
      </header>
      <div className={`shell${assistantOn && dock.open ? ' dock-open' : ''}`}>
        <main id="main">
          <ErrorBoundary key={pathname}>
            <Routes>
              <Route path="/p/:projectId/settings" element={<ProjectSettings />} />
              <Route path="/admin/*" element={<AdminScreen />} />
              <Route path="/users" element={<Navigate to="/admin/users" replace />} />
              <Route
                path="/assistant/settings"
                element={<Navigate to="/admin/assistant" replace />}
              />
              <Route path="/" element={<StartScreen />} />
              <Route
                path="/p/:projectId/data"
                element={
                  <ProjectRoute>
                    <DataScreen />
                  </ProjectRoute>
                }
              />
              <Route
                path="/p/:projectId/train"
                element={
                  <ProjectRoute>
                    <TrainScreen />
                  </ProjectRoute>
                }
              />
              <Route
                path="/p/:projectId/train/advanced/*"
                element={
                  <ProjectRoute>
                    <AdvancedScreen />
                  </ProjectRoute>
                }
              />
              <Route
                path="/p/:projectId/train/enhancement"
                element={
                  <ProjectRoute>
                    <EnhancementRoute />
                  </ProjectRoute>
                }
              />
              <Route
                path="/p/:projectId/result/*"
                element={
                  <ProjectRoute>
                    <ResultScreen />
                  </ProjectRoute>
                }
              />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </ErrorBoundary>
        </main>
        {assistantOn && (
          <AssistantDock
            open={dock.open}
            onClose={() => dock.setOpen(false)}
            onAttention={onAttention}
            isAdmin={isAdmin}
          />
        )}
      </div>
    </>
  );
}

function NotFound() {
  usePageTitle(M.notFoundTitle);
  return (
    <section className="screen notfound">
      <div>
        <p className="eyebrow">{M.notFoundCode}</p>
        <PageHeading>{M.notFoundTitle}</PageHeading>
        <p className="lead">{M.notFoundLead}</p>
      </div>
      <div>
        <Link className="btn primary" to="/">
          {common.home}
        </Link>
      </div>
    </section>
  );
}

export function App() {
  return import.meta.env.VITE_TEAM_AUTH === '1' ? (
    <TeamSession>
      <Shell />
    </TeamSession>
  ) : (
    <Shell />
  );
}

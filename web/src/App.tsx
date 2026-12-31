import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Link,
  Navigate,
  Route,
  Routes,
  useLocation,
  useMatch,
  useNavigate,
} from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { openPage, useQuery } from './api/cacheWrite';
import { retainedProject } from './api/projectFile';
import { RetryNotice } from './components/StateMessage';
import { ToastProvider } from './components/Toast';
import { keys, ReleaseProvider, useCanAdminister, useProject, type ProjectSummary } from './api';
import { headerFacts, headerOf, keepHeader } from './lastProject';
import { useNarrow } from './useNarrow';
import { admin as adminMessages } from './messages.admin';
import { BrandMark, ThemeIcon } from './components/icons';
import { ErrorBoundary } from './components/ErrorBoundary';
import { JourneyHeader, type JourneyStep } from './components/JourneyHeader';
import { TrainingLinkContext, type TrainingLink } from './components/NextTrainingButton';
import { PageHead } from './components/PageHeading';
import { DataScreen } from './screens/data/DataScreen';
import { ResultScreen } from './screens/result/ResultScreen';
import { OperationScreen } from './screens/operation/OperationScreen';
import { ProjectWarnings } from './screens/ProjectWarnings';
import { missingRun } from './screens/inspection/keepRead';
import { StartScreen } from './screens/StartScreen';
import { TrainScreen } from './screens/TrainScreen';
import { AdvancedScreen } from './screens/train/AdvancedScreen';
import { EnhancementRoute } from './screens/enhancement/EnhancementRoute';
import { app as M, common } from './messages';
import { ProjectRoute } from './screens/access/ProjectRoute';
import { LabelQualityScreen } from './screens/access/LabelQuality';
import { ProjectSettings } from './screens/access/ProjectSettings';
import { RegionSetup } from './screens/data/RegionSetup';
import { AdminScreen } from './screens/admin/AdminScreen';
import { useUnsentDrafts } from './screens/reading/useDraft';
import { TeamSession, AccountHeader, AccountNotices, useAccount } from './screens/TeamSession';
import { UpgradeCheckNotice } from './components/UpgradeCheckNotice';
import { AccountPasswordScreen } from './screens/AccountPage';
import { projectHeader as PH } from './messages.team';
import {
  AssistantDock,
  AssistantToggle,
  useDockOpen,
  type Attention,
} from './assistant/AssistantDock';
import { useMaybeAssistant } from './assistant/context';
import { storageWarning } from './api/storageWarning';
import { useTheme } from './theme';
import { HelpButton } from './screens/help/HelpButton';
import { ShortcutButton } from './components/ShortcutSheet';
import { HelpScreen } from './screens/help/HelpScreen';
import { FirstGuide } from './screens/help/FirstGuide';
import { usePageTitle } from './usePageTitle';

function stepFromPath(pathname: string): JourneyStep {
  const m = /^\/p\/[^/]+\/(data|train|result|operate)/.exec(pathname);
  return (m?.[1] as JourneyStep | undefined) ?? 'start';
}

function Shell() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const pages = useQueryClient();
  // 새 화면의 자리들이 그려지기 전에 정한다: 그 자리들은 이보다 먼저 시작한 요청의 빈 답으로 없다고 말하지 않는다.
  openPage(pages, pathname);
  const { mode, cycle } = useTheme();
  const assistant = useMaybeAssistant();
  const user = useAccount();
  useUnsentDrafts();
  const isAdmin = user ? !!user.administrator : (assistant?.demoAdministrator ?? false);
  // 로그인 없는 설치에서는 계정 메뉴가 없으므로 관리 화면(서버 폴더·GPU·저장 공간)으로 가는 길을 머리글에 둔다.
  const localAdmin = useCanAdminister() && !user;
  const dock = useDockOpen();
  const compactHeader = useNarrow(900);
  const [attention, setAttention] = useState<Attention>('none');
  const onAttention = useCallback((a: Attention) => setAttention(a), []);
  const match = useMatch('/p/:projectId/*');
  const projectId = match?.params.projectId;
  const reading = useProject(projectId);
  const { data: project, isError: projectUnavailable } = reading;
  // 프로젝트를 읽지 못해도 마지막으로 읽은 이름과 마친 단계는 머리글에 남긴다.
  const person = user?.id ?? '';
  const header = headerOf(person, projectId, reading);
  useEffect(() => {
    if (projectId && project?.id === projectId) keepHeader(person, projectId, headerFacts(project));
  }, [person, projectId, project]);
  const current = stepFromPath(pathname);
  const [trainingLink, shareTrainingLink] = useState<TrainingLink>(null);
  const [dataReady, setDataReady] = useState(true);
  const currentTrainingLink = current === 'data' ? trainingLink : null;
  const running = project?.status === 'training';
  // 프로젝트 설정, 검사 영역, 이름표 품질에서는 단계를 선택하지 않고 돌아갈 길만 보인다.
  // 고급 학습의 /train/advanced/settings는 학습 단계 안이므로 막대를 그린다.
  const projectSettings = /^\/p\/[^/]+\/(?:settings(?:\/region)?|label-quality)\/?$/.test(pathname);
  const outsideJourney = /^\/(admin|users|assistant|account|help)(\/|$)/.test(pathname);
  // 처음에는 공급자를 연결한 뒤에만 도우미를 연다. 연결 전에는 관리의 도우미 설정에서 연결한다.
  const assistantStatus = useQuery({
    queryKey: ['assistant', 'status'],
    queryFn: () => (assistant as NonNullable<typeof assistant>).status(),
    enabled: assistant !== null,
    refetchInterval: (query) => (storageWarning(query.state.error) ? 10_000 : false),
    staleTime: 60_000,
  });
  // 재조회에서 연결이 사라져도 작성 중인 요청이나 실행 중인 작업의 멈춤 단추는 남긴다.
  const [keepAssistant, setKeepAssistant] = useState(false);
  const assistantOn =
    assistant !== null && (assistantStatus.data?.configured === true || keepAssistant);
  useEffect(() => {
    setKeepAssistant(assistantOn && (dock.open || attention !== 'none'));
  }, [assistantOn, dock.open, attention]);

  // 붙어 있는 머리글의 높이를 CSS 변수로 둔다: 그 아래에 붙는 막대(운영의 묶음 줄)가 머리글에 가려지지 않게 한다.
  const bar = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = bar.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const set = () =>
      document.documentElement.style.setProperty(
        '--top-h',
        `${el.getBoundingClientRect().height}px`,
      );
    set();
    const ro = new ResizeObserver(set);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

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

  const reached = new Set<JourneyStep>(['start', ...(header?.reached ?? [])]);
  if (currentTrainingLink === 'blocked') reached.delete('train');
  else if (currentTrainingLink) reached.add('train');
  const noTrain = header?.noTrain ?? false;
  if (noTrain) reached.delete('train');
  // 운영은 결과 확인까지 온 프로젝트에서 열린다. 운영 모델이 없으면 운영 현황이 다음 할 일을 알린다.
  const noOperate = header?.noOperate ?? false;
  if (reached.has('result') && !noOperate) reached.add('operate');
  const go = (step: JourneyStep) => {
    if (step === 'train' && currentTrainingLink) {
      if (currentTrainingLink !== 'blocked') currentTrainingLink.click();
      return;
    }
    navigate(step === 'start' ? '/' : `/p/${projectId}/${step}`);
  };
  // 프로젝트 설정의 입구: 담당자·관리자(단일 사용자 설치 포함)에게 프로젝트 머리글에 늘 보인다.
  const settingsPath = projectId ? `/p/${projectId}/settings` : '';
  const canManage =
    !!project &&
    project.id === projectId &&
    (!project.access || project.access.actions.includes('manage'));
  const onSettings = !!settingsPath && projectSettings;
  const label = M.themeLabel[mode];
  // 프로젝트를 읽지 못했어도 앞서 읽은 목록에 있던 이름은 남겨 어느 프로젝트에 있는지 알게 한다.
  const client = useQueryClient();
  const shownName = !projectId
    ? ''
    : (header?.name ??
      client.getQueryData<ProjectSummary[]>(keys.projects)?.find((item) => item.id === projectId)
        ?.name ??
      '');

  return (
    <>
      <a className="sr" href="#main">
        {M.skipToMain}
      </a>
      <header className="top" ref={bar}>
        <div className="top-in">
          {/* 설정 입구는 프로젝트 이름 옆에 둔다. 도구 칸을 넓히지 않아 진행 단계가 가운데에 남는다. */}
          <div className="top-left">
            {/* 줄여 보이는 프로젝트 이름은 포인터를 올리거나 키보드로 초점을 옮기면 전체가 보이고, 링크 이름에도 들어 있다. */}
            <Link
              className="brand"
              to="/"
              aria-label={shownName ? M.brandLinkProject(shownName) : M.brandLink}
            >
              <BrandMark />
              <span className="brand-name">{M.brandName}</span>
              <span className="proj">{shownName}</span>
              {shownName && (
                <span className="proj-full" aria-hidden="true">
                  {shownName}
                </span>
              )}
            </Link>
            {canManage && (
              <Link
                className={`btn project-settings-link${onSettings ? ' is-current' : ''}`}
                to={settingsPath}
                aria-label={PH.settingsAria(project.name)}
                aria-current={onSettings ? 'page' : undefined}
                title={PH.settingsAria(project.name)}
              >
                <svg
                  viewBox="0 0 24 24"
                  width="16"
                  height="16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <circle cx="12" cy="12" r="3" />
                  <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
                </svg>
              </Link>
            )}
          </div>
          {projectId && !outsideJourney && (
            <JourneyHeader
              current={projectSettings ? null : current}
              insideOperation={current === 'operate' && pathname !== `/p/${projectId}/operate`}
              reached={reached}
              trainingRunning={running}
              dataReady={current !== 'train' || dataReady}
              photoCount={header?.photoCount}
              trained={header?.trained ?? false}
              hasProject={projectId !== undefined}
              unread={!header}
              noOperate={noOperate}
              noTrain={noTrain}
              onNavigate={go}
            />
          )}
          <div className="top-tools">
            <ShortcutButton />
            <HelpButton project={project} projectUnavailable={projectUnavailable} />
            {assistantOn && (
              <AssistantToggle
                open={dock.open}
                onToggle={() => dock.setOpen(!dock.open)}
                attention={attention}
                compact={projectId === undefined || compactHeader}
              />
            )}
            {localAdmin && (
              <Link className="btn sm" to="/admin">
                {adminMessages.link}
              </Link>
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
        <AccountNotices />
        <UpgradeCheckNotice />
      </header>
      <div className={`shell${assistantOn && dock.open ? ' dock-open' : ''}`}>
        <main id="main">
          {project && project.id === projectId && !missingRun(reading.error) && (
            <ProjectWarnings key={projectId} projectId={projectId} page={pathname} />
          )}
          <FirstGuide />
          {retainedProject(reading) && reading.error && (
            <RetryNotice message={reading.error.message} onRetry={() => void reading.refetch()} />
          )}
          <ErrorBoundary key={pathname}>
            <Routes>
              <Route path="/help/:page?" element={<HelpScreen />} />
              <Route path="/p/:projectId/settings" element={<ProjectSettings />} />
              <Route path="/p/:projectId/label-quality" element={<LabelQualityScreen />} />
              <Route path="/p/:projectId/settings/region" element={<RegionSetup />} />
              <Route path="/admin/*" element={<AdminScreen />} />
              <Route path="/account/password" element={<AccountPasswordScreen />} />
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
                    <TrainingLinkContext.Provider value={shareTrainingLink}>
                      <DataScreen />
                    </TrainingLinkContext.Provider>
                  </ProjectRoute>
                }
              />
              <Route
                path="/p/:projectId/train"
                element={
                  <ProjectRoute>
                    <TrainScreen onDataReady={setDataReady} />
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
              <Route
                path="/p/:projectId/operate/*"
                element={
                  <ProjectRoute>
                    <OperationScreen />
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
            onStepAside={dock.stepAside}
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
      <PageHead title={M.notFoundTitle} lead={M.notFoundLead} />
      <div>
        <Link className="btn primary" to="/">
          {common.home}
        </Link>
      </div>
    </section>
  );
}

export function App() {
  // 로그인이 끝나면 알림과 되돌리기도 작업 화면과 함께 닫는다.
  const workspace = (
    <ToastProvider>
      <ReleaseProvider>
        <Shell />
      </ReleaseProvider>
    </ToastProvider>
  );
  return import.meta.env.VITE_TEAM_AUTH === '1' ? (
    <TeamSession>{workspace}</TeamSession>
  ) : (
    workspace
  );
}

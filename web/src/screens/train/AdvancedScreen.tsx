import { NavLink, Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom';
import {
  isActiveSearch,
  useCapabilities,
  useModels,
  useProject,
  useSearch,
  useStartTraining,
  useTrainingCatalogue,
  useTrainingJob,
  useTrainingPlan,
  useApi,
  type AdvancedOptions,
  type Speed,
} from '../../api';
import { LinkButton } from '../../components/Button';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { TASKS } from '../../domain/tasks';
import { train as TR, training as M } from '../../messages';
import { usePageTitle } from '../../usePageTitle';
import { ModelsPanel } from './ModelsPanel';
import { SearchPanel } from './SearchPanel';
import { SettingsView, useSettingsDraft } from './SettingsView';

const TABS = [
  { to: 'settings', label: M.tabSettings },
  { to: 'models', label: M.tabModels },
  { to: 'search', label: M.tabSearch },
] as const;

/**
 * 고급 학습: 만들기 화면에서 따로 떼어 낸 자리. 구역마다 주소가 있어(`/train/advanced/settings|models|search`)
 * 뒤로 가기·새로 고침·링크가 구역을 그대로 가리킨다. 학습을 시작하면 만들기 화면의 진행으로 돌아간다.
 */
export function AdvancedScreen() {
  const { projectId = '' } = useParams();
  const navigate = useNavigate();
  const project = useProject(projectId);
  usePageTitle(M.advancedTitle, project.data?.name);
  const caps = useCapabilities();
  const hasSite = Boolean(useApi().site);
  const speed: Speed = caps.speeds.includes('보통') ? '보통' : (caps.speeds[0] ?? '보통');
  const plan = useTrainingPlan(projectId, speed);
  const start = useStartTraining(projectId);
  const catalogue = useTrainingCatalogue(projectId, true);
  const models = useModels(projectId, true);
  const [draft, setDraft] = useSettingsDraft(projectId);
  const search = useSearch(projectId, project.data?.latestSearchId);
  const searchActive = search.data ? isActiveSearch(search.data.state) : false;
  const job = useTrainingJob(project.data?.jobId).data;
  const trainingBusy = job?.status === 'running' || job?.status === 'stopping';

  if (project.isError) return <ErrorBlock message={TR.loadFailed} />;
  if (!project.data) return <LoadingBlock />;
  const p = project.data;
  const info = TASKS[p.task];
  const base = `/p/${projectId}/train/advanced`;
  // 화질 개선은 고급의 한 구역으로 들어간다 (주소는 /train/enhancement 그대로).
  const enhanceable =
    hasSite &&
    (p.task === 'goodbad' ||
      p.task === 'kinds' ||
      p.task === 'location' ||
      p.task === 'segmentation');
  const begin = (advanced: AdvancedOptions) =>
    start.mutate(
      { speed, imageSize: '', device: '', advanced },
      {
        onSuccess: (j) => navigate(`/p/${projectId}/train`, { state: { jobId: j.id } }),
      },
    );

  return (
    <section className="screen s3 adv-screen">
      <div>
        <p className="eyebrow">{info.title}</p>
        <PageHeading>{M.advancedTitle}</PageHeading>
        <p className="lead">{M.advancedLead}</p>
        <LinkButton onClick={() => navigate(`/p/${projectId}/train`)}>← {M.backToTrain}</LinkButton>
      </div>
      <nav className="subnav" aria-label={M.tabsLabel}>
        {TABS.map((t) => (
          // React Router 7은 `*` 경로 안의 상대 주소를 지금 주소 뒤에 붙인다: 구역 주소는 절대 경로로 쓴다.
          <NavLink key={t.to} to={`${base}/${t.to}`}>
            {t.label}
            {t.to === 'search' && searchActive && <span className="dot" aria-hidden="true" />}
          </NavLink>
        ))}
        {enhanceable && (
          <NavLink to={`/p/${projectId}/train/enhancement`}>{M.tabEnhancement}</NavLink>
        )}
      </nav>
      <Routes>
        <Route index element={<Navigate to={`${base}/settings`} replace />} />
        <Route
          path="settings"
          element={
            <SettingsView
              project={p}
              draft={draft}
              onDraft={setDraft}
              initializationWarning={plan.data?.initializationWarning ?? undefined}
              speed={speed}
              onStart={begin}
              starting={start.isPending}
              startError={start.error}
              busy={searchActive || trainingBusy}
            />
          }
        />
        <Route
          path="models"
          element={<ModelsPanel project={p} models={models} catalogue={catalogue.data?.models} />}
        />
        <Route
          path="search"
          element={
            <SearchPanel
              project={p}
              catalogue={catalogue.data?.models ?? []}
              estimatedMinutes={plan.data?.estimatedMinutes}
              busy={searchActive || trainingBusy}
            />
          }
        />
        <Route path="*" element={<Navigate to={`${base}/settings`} replace />} />
      </Routes>
    </section>
  );
}

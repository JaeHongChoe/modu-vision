import { retainedProject } from '../../api/projectFile';
import { storageWarning } from '../../api/errors';
import { useState } from 'react';
import {
  NavLink,
  Navigate,
  Route,
  Routes,
  useMatch,
  useNavigate,
  useParams,
} from 'react-router-dom';
import {
  isActiveSearch,
  useCapabilities,
  useProject,
  useSearch,
  useStartTraining,
  useTrainingJob,
  useTrainingPlan,
  useApi,
  type AdvancedOptions,
  type Speed,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { DeviceProblemNote } from '../../components/TrainingNotices';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { trainingEstimateSeconds } from '../../domain/training';
import { PendingLabelChecks } from './PendingLabelChecks';
import { TASKS, trainingTask } from '../../domain/tasks';
import { train as TR, training as M } from '../../messages';
import { usePageTitle } from '../../usePageTitle';
import { MovedTo } from '../../components/MovedTo';
import { operatePath } from '../operation/paths';
import { SearchPanel } from './SearchPanel';
import { SettingsView, useSettingsDraft } from './SettingsView';
import {
  DesignationBlockerNote,
  DuplicateConflictNote,
  EvaluationNote,
  StartConfirmation,
} from './StartChecks';
import { useRefusedStart } from './useRefusedStart';

// 모델 목록(비교·운영 모델 지정·지정 이력)은 운영 → 모델로 옮겼다. 이 구역 줄의 그 칸은 운영 → 모델로 간다.
// 이전 주소(/train/advanced/models)도 그쪽으로 넘긴다.
const TABS = [
  { to: 'settings', label: M.tabSettings },
  { to: 'models', label: M.tabModels },
  { to: 'search', label: M.tabSearch },
] as const;

/**
 * 고급 학습: 만들기 화면에서 따로 떼어 낸 자리. 구역마다 주소가 있어(`/train/advanced/settings|search`)
 * 뒤로 가기·새로 고침·링크가 구역을 그대로 가리킨다. 학습을 시작하면 만들기 화면의 진행으로 돌아간다.
 */
export function AdvancedScreen() {
  const { projectId = '' } = useParams();
  const settings = useMatch('/p/:projectId/train/advanced/settings');
  const navigate = useNavigate();
  const project = useProject(projectId);
  usePageTitle(M.advancedTitle, project.data?.name);
  const caps = useCapabilities();
  const hasSite = Boolean(useApi().site);
  const speed: Speed = caps.speeds.includes('보통') ? '보통' : (caps.speeds[0] ?? '보통');
  const plan = useTrainingPlan(projectId, speed);
  const start = useStartTraining(projectId);
  const [confirmed, setConfirmed] = useState(false);
  // 시작 전 점검은 기본 모델만 본다. 고른 설정에 확인이 필요하면 서버가 시작을 거절하며 알린다.
  const refused = useRefusedStart(start.error);
  const [draft, setDraft] = useSettingsDraft(projectId);
  const search = useSearch(projectId, project.data?.latestSearchId);
  const searchActive = search.data ? isActiveSearch(search.data.state) : false;
  const training = useTrainingJob(project.data?.jobId);
  const job = training.data;
  const progressError =
    storageWarning(training.error) ?? storageWarning(search.error) ?? storageWarning(plan.error);
  const trainingBusy = job?.status === 'running' || job?.status === 'stopping';

  if (project.isError && !retainedProject(project))
    return (
      <ErrorBlock
        message={storageWarning(project.error) ?? TR.loadFailed}
        onRetry={() => void project.refetch()}
      />
    );
  if (!project.data) return <LoadingBlock />;
  const p = project.data;
  const info = TASKS[trainingTask(p)];
  const base = `/p/${projectId}/train/advanced`;
  // 화질 개선은 고급의 한 구역으로 들어간다 (주소는 /train/enhancement 그대로).
  const enhanceable =
    hasSite &&
    (p.task === 'goodbad' ||
      p.task === 'kinds' ||
      p.task === 'location' ||
      p.task === 'segmentation');
  // 승인된 사전 학습 파일이 없으면 운영에 지정할 수 없는 모델이 된다: 확인해야만 시작한다.
  const blocker = plan.data?.designationBlocker;
  const unavailable = !plan.data || !!plan.data.deviceProblem || !!plan.data.conflictingDuplicates;
  const needConfirm = Boolean(blocker) && !confirmed;
  const confirmations =
    blocker && confirmed ? ([blocker.code] as 'pretrained_required'[]) : undefined;
  const sent = confirmations ?? refused.confirmations;
  const begin = (advanced: AdvancedOptions) =>
    start.mutate(
      { speed, imageSize: '', device: '', advanced, ...(sent ? { confirmations: sent } : {}) },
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
          <NavLink
            key={t.to}
            to={t.to === 'models' ? operatePath(projectId, 'model') : `${base}/${t.to}`}
          >
            {t.label}
            {t.to === 'search' && !progressError && searchActive && (
              <span className="dot" aria-hidden="true" />
            )}
          </NavLink>
        ))}
        {enhanceable && (
          <NavLink to={`/p/${projectId}/train/enhancement`}>{M.tabEnhancement}</NavLink>
        )}
      </nav>
      {progressError && (
        <ErrorBlock
          message={progressError}
          onRetry={() => {
            if (training.error) void training.refetch();
            if (search.error) void search.refetch();
            if (plan.error) void plan.refetch();
          }}
        />
      )}
      {plan.isError && !progressError && (
        <ErrorBlock
          message={storageWarning(plan.error) ?? TR.planFailed}
          onRetry={() => void plan.refetch()}
        />
      )}
      {blocker && (
        <DesignationBlockerNote blocker={blocker}>
          <StartConfirmation titled confirmed={confirmed} onConfirm={setConfirmed} />
        </DesignationBlockerNote>
      )}
      {plan.data?.deviceProblem && <DeviceProblemNote device={plan.data.deviceProblem} />}
      {plan.data?.conflictingDuplicates && (
        <DuplicateConflictNote conflicts={plan.data.conflictingDuplicates} />
      )}
      {plan.data && (unavailable || plan.data.blockedReason) && (
        <div>
          <Button size="sm" onClick={() => void plan.refetch()}>
            {TR.recheckPlan}
          </Button>
        </div>
      )}
      {!progressError && !plan.data && !plan.isError && (
        <p role="status" className="muted">
          {TR.checkingPlan}
        </p>
      )}
      {!progressError && settings && (trainingBusy || searchActive) && (
        <p role="status">{M.budgetBlocked}</p>
      )}
      {!progressError && !trainingBusy && !searchActive && (
        <>
          <EvaluationNote sample={plan.data?.evaluationSample} />
          <PendingLabelChecks
            counts={plan.data?.labelChecks}
            onRefresh={() => void plan.refetch()}
          />
        </>
      )}
      {start.checking && <p role="status">{start.checking}</p>}
      {!progressError && (
        <Routes>
          <Route index element={<Navigate to={`${base}/settings`} replace />} />
          <Route
            path="settings"
            element={
              <SettingsView
                heldOutOutlook={plan.data?.heldOutOutlook}
                blockedReason={plan.data?.blockedReason}
                project={p}
                draft={draft}
                onDraft={setDraft}
                initializationWarning={plan.data?.initializationWarning ?? undefined}
                speed={speed}
                onStart={begin}
                starting={start.isPending}
                startError={start.error}
                refused={refused.note}
                busy={searchActive || trainingBusy || unavailable || plan.isError}
                confirmNeeded={needConfirm}
              />
            }
          />
          <Route path="models" element={<MovedTo to={operatePath(projectId, 'model')} />} />
          <Route
            path="search"
            element={
              <SearchPanel
                blockedReason={plan.data?.blockedReason}
                project={p}
                estimatedSeconds={trainingEstimateSeconds(plan.data)}
                labels={plan.data?.classCount ?? 0}
                busy={searchActive || trainingBusy || plan.isError}
                ready={!unavailable && !plan.data?.blockedReason && !needConfirm}
                confirmations={confirmations}
              />
            }
          />
          <Route path="*" element={<Navigate to={`${base}/settings`} replace />} />
        </Routes>
      )}
    </section>
  );
}

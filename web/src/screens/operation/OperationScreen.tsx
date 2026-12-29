import { retainedProject } from '../../api/projectFile';
import { keepsPage, missingRun } from '../inspection/keepRead';
import { Card } from '../../components/Card';
import { sbStart } from '../../messages.sbStart';
import { permission } from '../../messages.access';
import { Link, useLocation, useParams } from 'react-router-dom';
import {
  useApi,
  useOperatingModels,
  useProject,
  useTrainingCatalogue,
  type Project,
} from '../../api';
import { MovedTo } from '../../components/MovedTo';
import { PageHeading } from '../../components/PageHeading';
import { hasTrainedModel, modelInputBlocked } from '../../domain/tasks';
import { NoInspectionModel } from './BeforeDesignation';
import { lastDeletedModel } from '../result/DeletedModel';
import { ModelInputHold } from '../result/ModelInputHold';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { area as A, operatingModel as OM, records as R } from '../../messages.operation';
import { usePageTitle } from '../../usePageTitle';
import { DecisionRecords } from '../admin/DecisionsPanel';
import { InspectionDetail, LimitedRuns } from '../access/ProjectRoute';
import { DriftScreen } from '../field/DriftScreen';
import { FieldScreen } from '../field/FieldScreen';
import { InspectionHistoryWarning } from '../inspection/InspectionHistoryWarning';
import { InspectionScreen } from '../inspection/InspectionScreen';
import { PackageScreen } from '../result/PackageScreen';
import { AccelerationScreen } from './AccelerationScreen';
import { CalibrationPanel } from './CalibrationPanel';
import { EvaluationSheets } from './EvaluationSheets';
import { calibration as C } from '../../messages.calibration';
import { evaluation as E } from '../../messages.evaluation';
import { acceleration as X } from '../../messages.acceleration';
import { ModelsPanel } from '../train/ModelsPanel';
import { FilesChangedNotice } from './FilesChangedNotice';
import { DesignationHistory } from './DesignationHistory';
import { OperationOverview } from './OperationOverview';
import { TrendsScreen } from './TrendsScreen';
import { LineResponseScreen } from './LineResponseScreen';
import { judgesQuality, supportsCalibration } from '../../domain/tasks';
import { operatePath } from './paths';

type Tab = 'overview' | 'inspect' | 'model' | 'records';
const TABS: Tab[] = ['overview', 'inspect', 'model', 'records'];
const PART: Record<Tab, string> = {
  overview: '',
  inspect: 'inspect',
  model: 'model',
  records: 'records',
};

/** 주소 → 묶음. 변화 감지는 현황, 현장에서 배운 것·모델 패키지는 모델에 속한다. */
function tabOf(sub: string): Tab | null {
  if (sub === '' || sub === 'drift' || sub === 'trends' || sub === 'line-response')
    return 'overview';
  if (sub === 'inspect' || sub.startsWith('inspect/')) return 'inspect';
  if (
    sub === 'model' ||
    sub === 'model/field' ||
    sub === 'model/package' ||
    sub === 'model/acceleration' ||
    sub === 'model/calibration' ||
    sub === 'model/evaluation' ||
    sub.startsWith('model/evaluation/')
  )
    return 'model';
  if (sub === 'records') return 'records';
  return null;
}

/**
 * 5. 운영 — 지정한 운영 모델로 날마다 검사하고 사람이 확인하는 곳. 만드는 단계가 아니라 머무는 곳이다.
 * 네 묶음: 현황(첫 화면, 할 일 먼저) · 검사(폴더 검사·실시간 검사·검사 기록) · 모델(운영 모델·후보 비교·지정 이력·
 * 현장에서 배운 것·모델 패키지) · 기록(이 프로젝트의 결정 기록). 화면은 기존 화면을 옮겨 왔다.
 * 운영 모델을 바꾸는 일과 검사를 시작하는 일은 작업하는 역할(operate)만 한다. 다른 역할은 읽기 화면을 본다.
 */
export function OperationScreen() {
  const { projectId = '', '*': sub = '' } = useParams();
  const { search } = useLocation();
  const project = useProject(projectId, { watchModels: sub === 'model' });
  const field = useApi().field;
  const tab = tabOf(sub);
  const keptRun = sub.startsWith('inspect/') && sub !== 'inspect/watch';
  if (
    project.error &&
    !retainedProject(project) &&
    !(keptRun && project.data && keepsPage(project.error))
  )
    return (
      <ErrorBlock
        message={project.error.message}
        onRetry={missingRun(project.error) ? undefined : () => void project.refetch()}
      />
    );
  if (!project.data) return <LoadingBlock />;
  const p = project.data;
  const operate = p.access?.actions.includes('operate') ?? true;
  if (!tab) return <MovedTo to={operatePath(projectId)} />;
  // 작업하는 역할만 여는 화면: 실시간 검사 시작, 현장에서 배운 것, 모델 패키지 만들기
  const watchDenied = sub === 'inspect/watch' && p.access && !p.access.actions.includes('manage');
  if ((!operate || !field) && sub === 'model/field')
    return <MovedTo to={operatePath(projectId, 'model')} />;
  if (!field && sub === 'drift') return <MovedTo to={operatePath(projectId)} />;

  const runId = sub.startsWith('inspect/') ? sub.slice('inspect/'.length) : undefined;
  const sheetId = sub.slice('model/evaluation/'.length);
  const body =
    sub === 'drift' ? (
      <DriftScreen key={projectId} id={projectId} />
    ) : sub === 'trends' ? (
      <TrendsScreen key={projectId} project={p} />
    ) : sub === 'line-response' ? (
      <LineResponseScreen key={projectId} project={p} />
    ) : tab === 'overview' ? (
      <OperationOverview project={p} />
    ) : watchDenied ? (
      <WatchRefused project={p} />
    ) : tab === 'inspect' ? (
      operate ? (
        <InspectionScreen project={p} {...(runId ? { runId } : {})} />
      ) : runId && runId !== 'watch' ? (
        <InspectionDetail key={runId} project={p} runId={runId} />
      ) : (
        <LimitedRuns project={p} />
      )
    ) : sub === 'model/field' ? (
      <FieldScreen key={projectId} id={projectId} />
    ) : sub === 'model/package' ? (
      <PackageScreen project={p} />
    ) : sub === 'model/acceleration' ? (
      <AccelerationScreen project={p} />
    ) : sub === 'model/calibration' ? (
      <CalibrationPanel key={projectId} project={p} />
    ) : sub.startsWith('model/evaluation') ? (
      <EvaluationSheets key={projectId + sub} project={p} {...(sheetId ? { sheetId } : {})} />
    ) : tab === 'model' ? (
      <ModelView project={p} operate={operate} />
    ) : (
      <RecordsView key={p.id + search} project={p} />
    );
  return (
    <div className="op-area">
      <nav className="subnav op-tabs" aria-label={A.tabsLabel}>
        {TABS.map((t) => (
          <Link
            key={t}
            to={operatePath(projectId, PART[t])}
            aria-current={t === tab ? 'page' : undefined}
          >
            {A.tabs[t]}
          </Link>
        ))}
      </nav>
      <InspectionHistoryWarning project={p} />
      {body}
    </div>
  );
}

function WatchRefused({ project }: { project: Project }) {
  usePageTitle(sbStart.watch, project.name);
  return (
    <section className="screen page-md">
      <div className="page-head">
        <p className="eyebrow">{A.eyebrow(project.name)}</p>
        <PageHeading>{sbStart.watch}</PageHeading>
      </div>
      <Card pad className="notice" role="alert">
        <h2 className="h3">{sbStart.watchDenied}</h2>
        <p>{permission.manage}</p>
        <div className="acts">
          <Link className="btn" to={operatePath(project.id, 'inspect')}>
            {A.tabs.inspect}
          </Link>
        </div>
      </Card>
    </section>
  );
}

/**
 * 운영 → 모델: 운영 모델, 후보와 그 검증 비교, 지정(확인 창), 지정 이력. 고급 학습에 있던 모델 목록을 옮겨 왔다.
 * 운영 권한이 있어도 지정 권한이 없으면 비교까지만 할 수 있다.
 */
function ModelView({ project, operate }: { project: Project; operate: boolean }) {
  usePageTitle(OM.title, project.name);
  const models = useOperatingModels(project, operate);
  const catalogue = useTrainingCatalogue(project.id, operate);
  const canDesignate = operate && (!project.access || !!project.access.canDesignate);
  const lead = canDesignate ? OM.lead : operate ? OM.compareLead : OM.historyLead;
  const field = useApi().field;
  const sheets = useApi().evaluationSheets && judgesQuality(project);
  const sheet = sheets && (
    <Link className="btn" to={operatePath(project.id, 'model/evaluation')}>
      {E.open}
    </Link>
  );
  const inList = models.data?.items.some((item) => item.id === models.data?.activeModelId);
  const held = modelInputBlocked(project);
  const hasModel = hasTrainedModel(project) || !!models.data?.items.length;
  return (
    <section className="screen s3 adv-screen">
      <div className="page-head">
        <p className="eyebrow">{A.eyebrow(project.name)}</p>
        <PageHeading>{OM.title}</PageHeading>
        {!held && !lastDeletedModel(project) && <p className="lead">{lead}</p>}
        {!canDesignate && <p className="small muted">{OM.readOnly}</p>}
      </div>
      {operate ? (
        <>
          <FilesChangedNotice project={project} />
          <ModelsPanel
            key={project.id}
            project={project}
            models={models}
            sheet={sheet}
            catalogue={catalogue.data?.models}
          />
          <section className="stack" aria-labelledby="op-model-others">
            <h2 id="op-model-others">{OM.others}</h2>
            <div className="row">
              {field && (
                <Link className="btn" to={operatePath(project.id, 'model/field')}>
                  {OM.field}
                </Link>
              )}
              <Link className="btn" to={operatePath(project.id, 'model/acceleration')}>
                {X.open}
              </Link>
              {supportsCalibration(project) && (
                <Link className="btn" to={operatePath(project.id, 'model/calibration')}>
                  {C.open}
                </Link>
              )}
              {!inList && sheet}
            </div>
          </section>
        </>
      ) : (
        <>
          {held && <ModelInputHold project={project} list={false} />}
          {!held && !hasModel && <NoInspectionModel project={project} />}
          <DesignationHistory projectId={project.id} canDesignate={false} />
          {supportsCalibration(project) && (
            <p>
              <Link to={operatePath(project.id, 'model/calibration')}>{C.open}</Link>
            </p>
          )}
          {sheets && (
            <p>
              <Link to={operatePath(project.id, 'model/evaluation')}>{E.open}</Link>
            </p>
          )}
        </>
      )}
      {!project.access || project.access.actions.includes('export') ? (
        <div className="row">
          <Link className="btn" to={operatePath(project.id, 'model/package')}>
            {OM.package}
          </Link>
        </div>
      ) : (
        <p className="small muted">{permission.export}</p>
      )}
    </section>
  );
}

/** 운영 → 기록: 이 프로젝트의 결정 기록 조회와 내려받기. 관리자의 여러 프로젝트 조회는 관리에 그대로 있다. */
function RecordsView({ project }: { project: Project }) {
  usePageTitle(R.title, project.name);
  const site = useApi().site;
  return (
    <section className="screen">
      <div className="page-head">
        <p className="eyebrow">{A.eyebrow(project.name)}</p>
        <PageHeading>{R.title}</PageHeading>
        <p className="lead">{R.lead}</p>
        {project.access?.role === 'admin' && <p className="small muted">{R.adminNote}</p>}
      </div>
      {site ? (
        <div className="stack">
          <DecisionRecords projectId={project.id} />
        </div>
      ) : (
        <p className="muted">{R.unavailable}</p>
      )}
    </section>
  );
}

import { useRelease } from '../../api/release';
import { region } from '../../messages.region';
import { permission } from '../../messages.access';
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useResultModel } from './useResultModel';
import {
  ApiError,
  sameInspectionChoice,
  useBuildModelPackage,
  type ModelPackage,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { ProgressBar } from '../../components/ProgressBar';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { PageHead } from '../../components/PageHeading';
import { WarningBox } from '../../components/Warning';
import { anomaly, modelPackage as M, training as T } from '../../messages';
import { hasTrainedModel, modelInputBlocked } from '../../domain/tasks';
import { ModelInputHold } from './ModelInputHold';
import { ruleLimit } from '../../domain/thresholdText';
import { modelNumber, recordedModelName } from '../../domain/modelNames';
import { SupportIds, seesSupportIds } from '../../components/SupportIds';
import { usePageTitle } from '../../usePageTitle';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { formatUnix } from '../../domain/format';
import { enhancement as E } from '../../messages.enhancement';
import { useRestorationChoice } from '../enhancement/useRestorationChoice';
import { ReportButton } from './ReportButton';
import { ModelNote } from './ModelNote';
import { NoInspectionModel } from '../operation/BeforeDesignation';
import { ModelTimingDetails } from '../train/ModelTimingView';
import { timing as TM } from '../../messages.timing';
import { operation } from '../../messages.operation';

/** 현장 적용 — 모델 패키지: 만들기(서버) → 내용·입력 규격·이용 안내 확인 → zip 내려받기 */
export function PackageScreen({ project }: { project: Project }) {
  const navigate = useNavigate();
  const enhancement = project.task === 'enhancement';
  const sorting = project.classificationMode === 'sorting';
  const canExport = !project.access || project.access.actions.includes('export');
  const { model, models, missing, state } = useRestorationChoice(
    project.id,
    enhancement && canExport,
  );
  const { choice, models: inspectionModels } = useResultModel(project, !enhancement && canExport);
  const build = useBuildModelPackage(project.id);
  const changed =
    build.data &&
    (enhancement
      ? build.data.modelId !== model?.id
      : build.variables.expected && !sameInspectionChoice(build.variables.expected, choice));
  const [cancelled, setCancelled] = useState(false);
  const controller = useRef<AbortController | null>(null);
  usePageTitle(M.title, project.name);
  // 사진 복원은 운영이 없어 패키지가 결과 아래에 있다. 그 밖에는 운영 → 모델로 돌아간다.
  const back = () =>
    enhancement
      ? navigate(`/p/${project.id}/result`, { state })
      : navigate(`/p/${project.id}/operate/model`);
  const hasModel = enhancement ? Boolean(model) : hasTrainedModel(project);
  const blocked = !enhancement && modelInputBlocked(project);

  const run = () => {
    setCancelled(false);
    controller.current = new AbortController();
    build.mutate({
      signal: controller.current.signal,
      restorationId: model?.id,
      expected: enhancement ? undefined : choice,
    });
  };
  const abort = () => {
    controller.current?.abort();
    setCancelled(true);
    build.reset();
  };
  // 화면을 벗어나면 서버에 기다리지 않는다 (서버는 만들던 것을 마친 뒤 버린다).
  useEffect(() => () => controller.current?.abort(), []);

  const error = build.error instanceof ApiError ? build.error : null;
  return (
    <section className="screen package">
      <PageHead
        back={{ onClick: back, label: enhancement ? M.backResult : M.back }}
        above={enhancement ? project.name : M.eyebrow(project.name)}
        title={M.title}
        lead={!blocked && (enhancement ? E.packageLead : sorting ? M.sortingLead : M.lead)}
      >
        {enhancement ? (
          model && (
            <div className="stack">
              <strong>
                {E.modelLabel(formatUnix(model.createdAt) ?? '', modelNumber(model.id))}
              </strong>
              <ReportButton
                key={model.id}
                projectId={project.id}
                target={{ kind: 'model', modelId: model.id }}
                taskSummary
              />
            </div>
          )
        ) : blocked || !hasModel ? null : (
          <ModelNote project={project} part="name" />
        )}
      </PageHead>

      {!canExport ? (
        <p role="status">{permission.export}</p>
      ) : blocked ? (
        <ModelInputHold project={project} />
      ) : !enhancement && !hasModel ? (
        <NoInspectionModel project={project} />
      ) : !enhancement && inspectionModels.isError ? null : !enhancement &&
        inspectionModels.isLoading ? (
        <LoadingBlock />
      ) : enhancement && models.isError ? (
        <ErrorBlock message={E.modelsFailed} onRetry={() => void models.refetch()} />
      ) : enhancement && models.isLoading ? (
        <LoadingBlock />
      ) : missing ? (
        <p role="alert">{E.modelMissing}</p>
      ) : !hasModel ? (
        <NoInspectionModel project={project} />
      ) : (
        <>
          {build.isIdle && (
            <Card pad className="stack">
              <h2>{M.idleTitle}</h2>
              <p>{enhancement ? E.packageBody : sorting ? M.sortingBody : M.idleBody}</p>
              {cancelled && (
                <p role="status" className="small">
                  {M.buildCancelled}
                </p>
              )}
              <div>
                <Button variant="primary" size="big" onClick={run}>
                  {M.build}
                </Button>
              </div>
            </Card>
          )}

          {build.isPending && !build.isError && (
            <Card pad className="stack" aria-busy="true">
              <div role="status" aria-live="polite" className="stack">
                <h2>{M.building}</h2>
                <ProgressBar label={M.building} className="loading-bar" />
                <p className="small muted">{M.buildingNote}</p>
              </div>
              <div>
                <Button onClick={abort}>{M.cancelBuild}</Button>
              </div>
            </Card>
          )}

          {build.isError && (
            <div role="alert" className="stack">
              <WarningBox tone="warn" title={M.failedTitle} body={error?.message ?? M.failedTitle}>
                <Button size="sm" disabled={build.isPending} onClick={run}>
                  {M.retry}
                </Button>
              </WarningBox>
            </div>
          )}

          {changed && (
            <div role="alert">
              <WarningBox tone="warn" title={M.changedTitle} body={M.changed}>
                <Button size="sm" onClick={run}>
                  {M.rebuild}
                </Button>
              </WarningBox>
            </div>
          )}
          {build.data && !changed && (
            <Ready
              pkg={build.data}
              onRebuild={run}
              rebuilding={build.isPending}
              support={seesSupportIds(project)}
              project={project}
            />
          )}
        </>
      )}
    </section>
  );
}

export function Ready({
  pkg,
  onRebuild,
  rebuilding,
  support,
  project,
}: {
  project: Project;
  pkg: ModelPackage;
  onRebuild: () => void;
  rebuilding: boolean;
  /** 관리자: 학습 엔진과 모델 식별자를 지원 문의용 접힘으로 본다 */
  support: boolean;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [requested, setRequested] = useState(false);
  useEffect(() => {
    const u = URL.createObjectURL(pkg.blob);
    setUrl(u);
    setRequested(false);
    return () => URL.revokeObjectURL(u);
  }, [pkg]);
  const c = pkg.contract;
  const restoration = project.task === 'enhancement';
  const reading = project.task === 'reading';
  const sorting = c.sorting ?? project.classificationMode === 'sorting';
  const normalChanged =
    !sorting && c.region?.approvalBlockedBy === 'inspection_region_normal_changed';
  const { automaticPass } = useRelease();
  const hidden = !sorting && c.region?.approvalBlockedBy === 'inspection_region_hidden';
  const role = (file: string) =>
    ((restoration || sorting) && M.otherRoles[file]) || M.roles[file] || M.roleOther;
  return (
    <>
      <Card pad className="stack package-ready">
        <h2>{M.readyTitle}</h2>
        <p className="mono">{M.readyLead(pkg.filename, M.size(pkg.size))}</p>
        {!restoration && <p className="small">{M.savedPolicy(c.normal)}</p>}
        {c.trial && <WarningBox tone="warn" title={operation.trial.tag} body={M.trialBody} />}
        {c.region && !c.region.evaluated && !normalChanged && (
          <WarningBox
            tone="warn"
            title={M.regionMissing}
            body={c.region.masked && !hidden ? M.regionMask + ' ' + M.regionCheck : M.regionCheck}
          />
        )}
        {!sorting &&
          (c.region?.evaluated || normalChanged || hidden) &&
          c.region?.approvalBlockedBy && (
            <WarningBox
              tone="warn"
              title={M.regionHeld}
              body={
                (c.region.masked && (normalChanged || (hidden && automaticPass))
                  ? M.regionMask + ' '
                  : '') +
                region.status.hold[c.region.approvalBlockedBy]
              }
            />
          )}
        {c.automaticRejectHeld && (
          <WarningBox tone="warn" title={M.rejectHeld} body={M.rejectHeldBody} />
        )}
        <div className="row">
          {url && (
            <a
              className="btn primary big"
              href={url}
              download={pkg.filename}
              onClick={() => setRequested(true)}
            >
              {M.download}
            </a>
          )}
          <Button disabled={rebuilding} onClick={onRebuild}>
            {M.rebuild}
          </Button>
        </div>
        {requested && (
          <p role="status" className="small">
            {M.downloadRequested}
          </p>
        )}
      </Card>

      {pkg.files.length === 0 ? (
        <div role="status">
          <WarningBox tone="info" title={M.contentsTitle} body={M.parseFailed} />
        </div>
      ) : (
        <div className="package-grid">
          <Card pad className="stack">
            <h2>{M.contentsTitle}</h2>
            <p className="small muted">{M.contentsLead}</p>
            <div className="table-scroll">
              <table className="data-table">
                <caption className="sr">{M.fileCaption}</caption>
                <thead>
                  <tr>
                    <th scope="col">{M.colFile}</th>
                    <th scope="col">{M.colRole}</th>
                    <th scope="col" className="num">
                      {M.colSize}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {pkg.files.map((f) => (
                    <tr key={f.name}>
                      <th scope="row" className="mono">
                        {f.name}
                      </th>
                      <td>{role(f.name)}</td>
                      <td className="num">{M.size(f.size)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card pad className="stack">
            <h2>{M.contractTitle}</h2>
            <p className="small muted">{reading ? M.readingContract : M.contractLead}</p>
            <dl className="facts-list" data-testid="package-contract">
              <dt>{M.contractModel}</dt>
              <dd>
                {recordedModelName(c.modelDisplayName, pkg.modelId)}
                <span className="muted small"> · {T.modelNumber(modelNumber(pkg.modelId))}</span>
              </dd>
              {reading ? (
                <>
                  <dt>{M.contractSuspend}</dt>
                  <dd>{c.suspendOK ? M.contractSuspendYes : M.contractUnknown}</dd>
                </>
              ) : restoration ? (
                <>
                  <dt>{M.restoreInput}</dt>
                  <dd>{M.restoreInputValue}</dd>
                  <dt>{M.restoreOutput}</dt>
                  <dd>{M.restoreOutputValue}</dd>
                </>
              ) : (
                <InspectionContract
                  project={project}
                  contract={c}
                  sorting={sorting}
                  normalChanged={normalChanged}
                />
              )}
              {Object.keys(c.trainingPhotosBySplit).length > 0 && (
                <>
                  <dt>{M.contractSplits}</dt>
                  <dd>
                    {Object.entries(c.trainingPhotosBySplit)
                      .map(([k, n]) => M.contractSplitValue(M.splitWord[k] ?? k, n))
                      .join(' · ')}
                  </dd>
                </>
              )}
              {Object.keys(c.runtimeVersions).length > 0 && (
                <>
                  <dt>{M.contractRuntime}</dt>
                  <dd className="mono">
                    {Object.entries(c.runtimeVersions)
                      .map(([k, v]) => `${k} ${v}`)
                      .join(', ')}
                  </dd>
                </>
              )}
            </dl>
            <SupportIds
              show={support}
              items={[
                [T.supportModelId, pkg.modelId],
                [M.contractEngine, c.engine],
              ]}
            />
          </Card>

          {!restoration && (
            <Card pad className="stack">
              <ModelTimingDetails
                project={project}
                modelId={pkg.modelId}
                lead={TM.packageLead}
                level={2}
              />
            </Card>
          )}

          <Card pad className="stack package-steps">
            <h2>{M.runTitle}</h2>
            <ol className="keylist">
              <li className="small">
                {M.runSetup}
                <code>{M.runInstall}</code>
              </li>
              <li className="small">
                {M.runInput}
                <code>{restoration ? M.runCommandRestoration : M.runCommand}</code>
              </li>
            </ol>
            <p className="small">
              {restoration
                ? M.runRestore
                : reading
                  ? M.runReading
                  : sorting
                    ? M.runSort
                    : c.automaticRejectHeld
                      ? M.runHeld
                      : M.runInspect}
            </p>
          </Card>

          <Card pad className="stack">
            <h2>{reading ? M.readingLicence : M.licenceTitle}</h2>
            <p className="small">{M.licenceNotice}</p>
            <p className="small muted">
              {c.pretrained === null
                ? ''
                : c.pretrained
                  ? `${M.pretrained}${c.pretrainedSource ? ` ${M.pretrainedSource(c.pretrainedSource)}` : ''}`
                  : M.pretrainedNo}
            </p>
            {pkg.licence ? (
              <>
                <p className="small muted">{M.licenceLead}</p>
                <pre
                  className="licence"
                  tabIndex={0}
                  aria-label={reading ? M.readingLicence : M.licenceTitle}
                >
                  {pkg.licence}
                </pre>
              </>
            ) : null}
          </Card>
        </div>
      )}
    </>
  );
}

function PackageCriteria({
  project,
  contract: c,
}: {
  project: Project;
  contract: ModelPackage['contract'];
}) {
  const value = c.threshold;
  if (project.task === 'anomaly') {
    const fail = c.failThreshold === undefined ? value : c.failThreshold;
    const describe = (format: (n: number) => string) =>
      value === null
        ? M.contractUnknown
        : fail === value
          ? anomaly.equalBand(format(value))
          : anomaly.band(format(value), fail === null ? null : format(fail));
    const pass = value === null ? null : ruleLimit(value, '미만');
    const reject = fail === null ? null : ruleLimit(fail, '이상');
    const rounded = pass !== value || reject !== fail;
    return (
      <>
        <dt>{M.contractScore}</dt>
        <dd>
          {rounded && pass !== null ? M.anomalyLimits(pass, reject) : describe(String)}
          {value !== null && ` ${M.metadataLimits}`}
          {rounded && (
            <Fold summary={M.exactScore}>
              <p className="small">{describe(String)}</p>
            </Fold>
          )}
        </dd>
      </>
    );
  }
  if (c.engine === 'patch') {
    return (
      <>
        <dt>{M.contractPatch}</dt>
        <dd>
          {value === null ? M.contractUnknown : M.contractPatchValue(ruleLimit(value, '이상'))}
        </dd>
      </>
    );
  }
  if (project.task === 'location' || project.task === 'segmentation') {
    return (
      <>
        <dt>{M.contractConfidence}</dt>
        <dd>
          {value === null
            ? M.contractUnknown
            : M.contractLocation(
                ruleLimit(value, '이상', true),
                ruleLimit(Math.min(value, Math.max(0.3, value - 0.2)), '미만', true),
              )}
          {value !== null && ` ${M.metadataLimits}`}
        </dd>
      </>
    );
  }
  return (
    <>
      <dt>{M.contractPass}</dt>
      <dd>
        {value === null
          ? M.contractUnknown
          : M.contractThresholdValue(ruleLimit(value, '이상', true))}
      </dd>
      <dt>{M.contractReject}</dt>
      <dd>
        {c.defectThreshold === null
          ? M.contractUnknown
          : M.contractDefectValue(ruleLimit(c.defectThreshold, '이상', true))}
        <p className="small muted">
          {M.contractPassNote} {M.metadataLimits}
        </p>
      </dd>
    </>
  );
}

function InspectionContract({
  project,
  contract: c,
  sorting,
  normalChanged,
}: {
  project: Project;
  contract: ModelPackage['contract'];
  sorting: boolean;
  normalChanged: boolean;
}) {
  const unknown = M.contractUnknown;
  return (
    <>
      <dt>{M.contractInput}</dt>
      <dd>{c.inputSize ? M.contractInputValue(c.inputSize[0], c.inputSize[1]) : unknown}</dd>
      <dt>{M.contractMean}</dt>
      <dd className="mono">{c.mean ? c.mean.join(', ') : unknown}</dd>
      <dt>{M.contractStd}</dt>
      <dd className="mono">{c.std ? c.std.join(', ') : unknown}</dd>
      {project.task !== 'anomaly' && (
        <>
          <dt>{M.contractClasses}</dt>
          <dd>{c.classes.length ? c.classes.map((n, i) => `${i}: ${n}`).join(' · ') : unknown}</dd>
        </>
      )}
      {c.normal.length > 0 && !sorting && (
        <>
          <dt>{M.contractNormal}</dt>
          <dd>{c.normal.join(', ')}</dd>
        </>
      )}
      {c.region && (
        <>
          <dt>{M.contractRegion}</dt>
          <dd>
            {M.regionRevision(c.region.revision, c.region.evaluated, normalChanged)}
            {c.region.latestEvaluation && (
              <p className="small">{region.status.evaluation(c.region.latestEvaluation)}</p>
            )}
            {c.region.masked && <p className="small">{M.regionMask}</p>}
          </dd>
        </>
      )}
      {sorting ? (
        <>
          <dt>{M.contractSorting}</dt>
          <dd>{M.sortingBody}</dd>
        </>
      ) : (
        <>
          <PackageCriteria project={project} contract={c} />
          <dt>{M.contractSuspend}</dt>
          <dd>
            {c.suspendOK === null
              ? unknown
              : c.suspendOK
                ? M.contractSuspendYes
                : M.contractSuspendNo}
          </dd>
          {c.automaticRejectHeld && (
            <>
              <dt>{M.contractAutoReject}</dt>
              <dd>{M.contractRejectHeld}</dd>
            </>
          )}
        </>
      )}
    </>
  );
}

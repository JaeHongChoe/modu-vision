import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ApiError, useBuildModelPackage, type ModelPackage, type Project } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { PageHeading } from '../../components/PageHeading';
import { WarningBox } from '../../components/Warning';
import { modelPackage as M } from '../../messages';
import { usePageTitle } from '../../usePageTitle';
import { ModelNote } from './ModelNote';

/** 현장 적용 — 모델 패키지: 만들기(서버) → 내용·입력 규격·이용 안내 확인 → zip 내려받기 */
export function PackageScreen({ project }: { project: Project }) {
  const navigate = useNavigate();
  const build = useBuildModelPackage(project.id);
  const [cancelled, setCancelled] = useState(false);
  const controller = useRef<AbortController | null>(null);
  usePageTitle(M.title, project.name);
  const back = () => navigate(`/p/${project.id}/result`);
  const hasModel = project.status === 'trained';

  const run = () => {
    setCancelled(false);
    controller.current = new AbortController();
    build.mutate(controller.current.signal);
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
      <div>
        <LinkButton onClick={back}>{M.back}</LinkButton>
        <p className="eyebrow field-control">{M.eyebrow(project.name)}</p>
        <PageHeading>{M.title}</PageHeading>
        <p className="lead">{M.lead}</p>
        <ModelNote project={project} />
      </div>

      {!hasModel ? (
        <div role="status">
          <WarningBox tone="warn" title={M.noModelTitle} body={M.noModelBody}>
            <Button size="sm" onClick={() => navigate(`/p/${project.id}/train`)}>
              {M.toTrain}
            </Button>
          </WarningBox>
        </div>
      ) : (
        <>
          {build.isIdle && (
            <Card pad className="stack">
              <h2>{M.idleTitle}</h2>
              <p>{M.idleBody}</p>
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

          {build.isPending && (
            <Card pad className="stack" aria-busy="true">
              <div role="status" aria-live="polite" className="stack">
                <h2>{M.building}</h2>
                <div className="loading-bar" aria-hidden="true">
                  <i style={{ width: '40%' }} />
                </div>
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
                <Button size="sm" onClick={run}>
                  {M.retry}
                </Button>
              </WarningBox>
            </div>
          )}

          {build.data && <Ready pkg={build.data} onRebuild={run} rebuilding={build.isPending} />}
        </>
      )}
    </section>
  );
}

function Ready({
  pkg,
  onRebuild,
  rebuilding,
}: {
  pkg: ModelPackage;
  onRebuild: () => void;
  rebuilding: boolean;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    const u = URL.createObjectURL(pkg.blob);
    setUrl(u);
    setSaved(false);
    return () => URL.revokeObjectURL(u);
  }, [pkg]);
  const c = pkg.contract;
  const unknown = M.contractUnknown;
  return (
    <>
      <Card pad className="stack package-ready">
        <h2>{M.readyTitle}</h2>
        <p className="mono">{M.readyLead(pkg.filename, M.size(pkg.size))}</p>
        <div className="row">
          {url && (
            <a
              className="btn primary big"
              href={url}
              download={pkg.filename}
              onClick={() => setSaved(true)}
            >
              {M.download}
            </a>
          )}
          <Button disabled={rebuilding} onClick={onRebuild}>
            {M.rebuild}
          </Button>
        </div>
        {saved && (
          <p role="status" className="small">
            {M.downloaded}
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
                      <td>{M.roles[f.name] ?? M.roleOther}</td>
                      <td className="num">{M.size(f.size)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card pad className="stack">
            <h2>{M.contractTitle}</h2>
            <p className="small muted">{M.contractLead}</p>
            <dl className="facts-list">
              <dt>{M.contractEngine}</dt>
              <dd>{c.engine ?? unknown}</dd>
              <dt>{M.contractInput}</dt>
              <dd>
                {c.inputSize ? M.contractInputValue(c.inputSize[0], c.inputSize[1]) : unknown}
              </dd>
              <dt>{M.contractMean}</dt>
              <dd className="mono">{c.mean ? c.mean.join(', ') : unknown}</dd>
              <dt>{M.contractStd}</dt>
              <dd className="mono">{c.std ? c.std.join(', ') : unknown}</dd>
              <dt>{M.contractClasses}</dt>
              <dd>
                {c.classes.length ? c.classes.map((n, i) => `${i}: ${n}`).join(' · ') : unknown}
              </dd>
              {c.normal.length > 0 && (
                <>
                  <dt>{M.contractNormal}</dt>
                  <dd>{c.normal.join(', ')}</dd>
                </>
              )}
              <dt>{M.contractThreshold}</dt>
              <dd>
                {c.threshold === null
                  ? unknown
                  : M.contractThresholdValue(Math.round(c.threshold * 100))}
              </dd>
              <dt>{M.contractSuspend}</dt>
              <dd>
                {c.suspendOK === null
                  ? unknown
                  : c.suspendOK
                    ? M.contractSuspendYes
                    : M.contractSuspendNo}
              </dd>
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
          </Card>

          <Card pad className="stack">
            <h2>{M.runTitle}</h2>
            <ol className="keylist">
              {M.runSteps.map((s) => (
                <li key={s} className="small">
                  {s}
                </li>
              ))}
            </ol>
          </Card>

          <Card pad className="stack">
            <h2>{M.licenceTitle}</h2>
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
                <pre className="licence" tabIndex={0} aria-label={M.licenceTitle}>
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

import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { type Project, useApi, type DeletedModelSummary } from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { PageHeading } from '../../components/PageHeading';
import { WarningBox } from '../../components/Warning';
import { formatDateTime } from '../../domain/format';
import { numberedModelTitle } from '../../domain/modelNames';
import { canTrain } from '../../domain/resumeStep';
import { app, result } from '../../messages';
import { usePageTitle } from '../../usePageTitle';
import { PendingModelCleanup } from '../train/ModelDelete';
import { ReportButton } from './ReportButton';

const M = result.deletedModel;
type Target = { projectId: string; modelId: string };

export function lastDeletedModel(p: Project) {
  return !p.latestModelId &&
    !p.activeModelId &&
    p.status === 'draft' &&
    p.lastTraining?.state === 'done'
    ? p.lastTraining.deletedModelId
    : null;
}

export function DeletedModelNotice({ project, link = true }: { project: Project; link?: boolean }) {
  const allowed = canTrain(project);
  return (
    <div role="status">
      <WarningBox tone="info" title={M.title} body={allowed ? M.lead : M.restricted}>
        {allowed && (
          <Link className="btn primary sm" to={`/p/${project.id}/train`}>
            {result.beforeTraining.goToTraining}
          </Link>
        )}
        {link && (
          <Link className="link" to={`/p/${project.id}/result`}>
            {M.history}
          </Link>
        )}
      </WarningBox>
    </div>
  );
}

function count(n: unknown): n is number {
  return typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;
}

function Figures({ record }: { record: DeletedModelSummary }) {
  const f = record.evaluationFacts;
  const total = f?.total ?? record.total;
  const split = f?.split ?? record.split;
  const correct = record.correct;
  const comparable =
    (!f?.split || !record.split || f.split === record.split) && record.total === total;
  const defects = f?.defects;
  const known = count(defects) && (total == null || (count(total) && defects <= total));
  const matched = count(total) && total > 0 && comparable && count(correct) && correct <= total;
  const missed = known && defects > 0 && count(f?.missed) && f.missed <= defects;
  const missedLocations = f?.missedLocations;
  const locations = known && defects > 0 && count(missedLocations) && missedLocations <= defects;
  return (
    <div className="stack-sm">
      <p>
        <b>{numberedModelTitle({ id: record.modelId, displayName: record.modelDisplayName })}</b> ·{' '}
        {M.when(formatDateTime(record.deletedAt) ?? '')}
      </p>
      {count(total) && (
        <p>
          {result.inputHold.scope(split, total)}
          {matched && ` · ${M.matched(correct)}`}
        </p>
      )}
      {missed && <p>{result.inputHold.missed(defects, f.missed)}</p>}
      {locations && <p>{result.inputHold.location(missedLocations)}</p>}
      {!missed && !locations && (!matched || f) && (
        <p>{known && defects === 0 ? M.noDefects : result.inputHold.noCounts}</p>
      )}
      <p className="small muted">{M.caution}</p>
    </div>
  );
}

export function SavedEvaluation({ projectId, modelId }: Target) {
  const read = useApi().getDeletedModelSummary;
  const summary = useQuery({
    queryKey: ['deleted-model', projectId, modelId],
    queryFn: () => read!(projectId, modelId),
    enabled: !!read,
  });
  if (!read || summary.isError)
    return (
      <div role="alert" className="row">
        <p>{M.failed}</p>
        {read && (
          <Button size="sm" onClick={() => void summary.refetch()}>
            {M.retry}
          </Button>
        )}
      </div>
    );
  if (!summary.data) return <p role="status">{result.loading}</p>;
  return (
    <div className="stack">
      {summary.data.cleanupPending && (
        <PendingModelCleanup
          key={modelId + summary.data.deletedAt}
          projectId={projectId}
          modelId={modelId}
          deletedAt={summary.data.deletedAt}
        />
      )}
      <Figures record={summary.data} />
      <ReportButton projectId={projectId} target={{ kind: 'model', modelId }} taskSummary />
    </div>
  );
}

export function DeletedResult({ project, modelId }: { project: Project; modelId: string }) {
  usePageTitle(app.steps.result, project.name);
  return (
    <section className="screen">
      <div>
        <p className="eyebrow">{project.name}</p>
        <PageHeading>{app.steps.result}</PageHeading>
      </div>
      <DeletedModelNotice project={project} link={false} />
      <Card pad className="stack">
        <h2>{M.history}</h2>
        <SavedEvaluation projectId={project.id} modelId={modelId} />
      </Card>
    </section>
  );
}

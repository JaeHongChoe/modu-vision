import { Link } from 'react-router-dom';
import type { Project, Results } from '../../api';
import { PageHeading } from '../../components/PageHeading';
import { WarningBox } from '../../components/Warning';
import { canTrain } from '../../domain/resumeStep';
import { recordedModelName } from '../../domain/modelNames';
import { app, result } from '../../messages';
import { usePageTitle } from '../../usePageTitle';

const M = result.inputHold;

export function ModelInputHold({
  project,
  list = true,
  retirement,
  hideTitle = false,
}: {
  project: Project;
  list?: boolean;
  hideTitle?: boolean;
  retirement?: string | null;
}) {
  const operate = canTrain(project);
  return (
    <div role="status">
      <WarningBox
        tone="warn"
        title={hideTitle ? '' : M.title}
        body={
          retirement && operate ? retirement : `${M.reason} ${operate ? M.remedy : M.restricted}`
        }
      >
        {operate && (
          <Link className="btn primary sm" to={`/p/${project.id}/data`}>
            {M.data}
          </Link>
        )}
        {operate && list && (
          <Link className="btn sm" to={`/p/${project.id}/operate/model`}>
            {M.list}
          </Link>
        )}
      </WarningBox>
    </div>
  );
}

/** 이전 평가 수치는 그대로 보존하고, 새 판정·지정·재평가 작업과 분리한다. */
export function HeldResult({
  project,
  facts,
  name,
}: {
  project: Project;
  facts?: Results['evaluationFacts'];
  name?: string | null;
}) {
  usePageTitle(app.steps.result, project.name);
  const dense = project.task === 'location' || project.task === 'segmentation';
  const id = project.activeModelId ?? project.latestModelId;
  return (
    <section className="screen">
      <div>
        <p className="eyebrow">{project.name}</p>
        <PageHeading>{app.steps.result}</PageHeading>
      </div>
      <ModelInputHold project={project} />
      <details>
        <summary>{M.history}</summary>
        {id && (
          <p>
            <b>{recordedModelName(name, id)}</b>
          </p>
        )}
        <p className="muted small">{M.note}</p>
        <p>
          {facts?.total != null && `${M.scope(facts.split, facts.total)} · `}
          {dense && facts?.missedLocations != null
            ? M.location(facts.missedLocations)
            : facts
              ? M.missed(facts.defects, facts.missed)
              : M.noCounts}
        </p>
      </details>
    </section>
  );
}

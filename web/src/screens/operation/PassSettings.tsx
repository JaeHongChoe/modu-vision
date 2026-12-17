import { Link } from 'react-router-dom';
import type { ReactNode } from 'react';
import type { Project } from '../../api';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { operation as O } from '../../messages.operation';

export function NormalLabelLink({ project }: { project: Project }) {
  if (
    project.access &&
    (!project.access.actions.includes('manage') || !project.access.actions.includes('operate'))
  )
    return <span className="small muted">{O.sorting.manageNormal}</span>;
  return (
    <Link className="link small" to={`/p/${project.id}/data#normal-label`}>
      {O.sorting.normalLink}
    </Link>
  );
}

/** 종류 분류에서는 후속 양불 모델을 위한 기준을 현재의 판정 규칙과 구별한다. */
export function PassSettings({
  project,
  children,
  open,
  overview = false,
}: {
  project: Project;
  children: ReactNode;
  open?: boolean;
  overview?: boolean;
}) {
  if (
    project.classificationMode !== 'sorting' &&
    !(
      project.task === 'kinds' &&
      !project.normalLabel &&
      !project.legacyNormalLabels?.length &&
      !project.classificationMode
    )
  )
    return children;
  const content = (
    <>
      <b>{O.sorting.title}</b>
      <p>
        {O.sorting.scope} {O.sorting.noPass}
        {project.normalLabel && <> {O.sorting.unmatched}</>}
      </p>
      <Fold summary={O.sorting.prepare} open={open}>
        <p className="small">{O.sorting.prepareNote}</p>
        <NormalLabelLink project={project} />
        {children}
      </Fold>
    </>
  );
  return overview ? (
    <section className="stack">{content}</section>
  ) : (
    <Card pad className="stack">
      {content}
    </Card>
  );
}

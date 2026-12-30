import { Link } from 'react-router-dom';
import type { ReactNode } from 'react';
import type { Project } from '../../api';
import { useRelease } from '../../api/release';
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

/** 합격과 불합격을 판정하지 않는 종류 분류인가. 그 기준은 나중의 양불 모델을 위한 것이다. */
export const forLater = (project: Project) =>
  project.classificationMode === 'sorting' ||
  (project.task === 'kinds' &&
    !project.normalLabel &&
    !project.legacyNormalLabels?.length &&
    !project.classificationMode);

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
  const { automaticPass } = useRelease();
  if (!forLater(project)) return children;
  // 자동 합격을 열지 않는 버전의 현황에는 미리 정할 기준이 없다: 접힌 칸 없이 양품 이름표로 가는 길만 둔다.
  const empty = overview && !automaticPass;
  const content = (
    <>
      <b>{O.sorting.title}</b>
      <p>
        {O.sorting.scope} {O.sorting.noPass}
        {project.normalLabel && <> {O.sorting.unmatched}</>}
      </p>
      {empty ? (
        <NormalLabelLink project={project} />
      ) : (
        <Fold summary={O.sorting.prepare} open={open}>
          <p className="small">{O.sorting.prepareNote}</p>
          <NormalLabelLink project={project} />
          {children}
        </Fold>
      )}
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

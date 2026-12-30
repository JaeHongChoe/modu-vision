import { useProject } from '../../api';
import { inspectionTask } from '../../domain/tasks';
import { Link } from 'react-router-dom';
import { useInspectionRegion } from '../../api/regionHooks';
import { Card } from '../../components/Card';
import { useRelease } from '../../api/release';
import { formatShortId } from '../../domain/format';
import { region as M } from '../../messages.region';
import { release } from '../../messages.release';

/** 프로젝트 설정의 검사 영역 카드: 지금 판과 운영 모델의 평가 상태를 보이고 검사 영역 화면을 연다. */
export function RegionCard({ projectId }: { projectId: string }) {
  const project = useProject(projectId);
  const sorting = project.data && inspectionTask(project.data) === 'kinds';
  const state = useInspectionRegion(projectId);
  const { automaticPass } = useRelease();
  const data = state.data;
  if (!data?.supported) return null;
  const r = data.region;
  const model = data.activeModel;
  const hidden = r.masked && !sorting;
  const name = model ? (model.modelDisplayName ?? formatShortId(model.modelId)) : '';
  return (
    <Card pad className="stack" aria-labelledby="region-card-title">
      <h2 className="h3" id="region-card-title">
        {M.card.title}
      </h2>
      <p>
        {r.whole
          ? M.card.whole
          : M.card.summary(r.revision, r.include.length, r.exclude.length, r.masked)}
      </p>
      {hidden ? (
        <p className="small" role="status">
          {automaticPass ? (
            <>
              <b>{M.status.hiddenTitle}.</b> {M.status.hold.inspection_region_hidden}
            </>
          ) : (
            <>
              <b>{M.status.maskedTitle}.</b> {M.status.masked} {release.automaticPass}
            </>
          )}
        </p>
      ) : sorting && model ? (
        <p className="small" role="status">
          <b>{M.status.sortingScope}</b>{' '}
          {model.latestEvaluation
            ? M.status.sortingAssessment(model.latestEvaluation)
            : !model.evaluated && M.status.sortingMissing}
        </p>
      ) : model?.approvalBlockedBy === 'inspection_region_normal_changed' ? (
        <p className="small" role="status">
          {M.status.hold[model.approvalBlockedBy]}
        </p>
      ) : model?.approvalBlockedBy === 'inspection_region_incomplete' ? (
        <p className="small" role="status">
          <b className="note-line">{M.status.incompleteTitle}</b>{' '}
          {M.status.incomplete(model.canReevaluate, model.latestEvaluation)}
        </p>
      ) : (
        model &&
        !model.evaluated && (
          <p className="small" role="status">
            <b>{M.status.heldTitle}</b> {M.status.held(name)}
          </p>
        )
      )}
      {!sorting && model?.latestEvaluation && (
        <p className="small" role="status">
          {M.status.evaluation(model.latestEvaluation)}
          {model.approvalBlockedBy &&
            !hidden &&
            model.approvalBlockedBy !== 'inspection_region_incomplete' && (
              <>
                {' '}
                · <b>{M.status.hold[model.approvalBlockedBy]}</b>
              </>
            )}
        </p>
      )}
      <div className="row acts">
        <Link className="btn" to={`/p/${projectId}/settings/region`}>
          {data.canEdit ? M.card.open : M.card.view}
        </Link>
      </div>
    </Card>
  );
}

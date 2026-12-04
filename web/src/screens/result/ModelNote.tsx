import type { ReactNode } from 'react';
import { formatUnix } from '../../domain/format';
import { useNavigate } from 'react-router-dom';
import { useModels, useTrainingCatalogue, type Project } from '../../api';
import { LinkButton } from '../../components/Button';
import { ReportButton } from './ReportButton';
import { SynthesisRecordView } from './SynthesisRecord';
import { ModelRecord } from './ModelRecord';
import { Pill } from '../../components/Tag';
import { modelName } from '../../domain/modelNames';
import { activeModel as M } from '../../messages';
import { applyBar as AB } from '../../messages.review';

/** 결과·검사·패키지가 쓰는 모델을 알린다: 사용자가 지정한 모델, 없으면 가장 최근에 학습한 모델. 바꾸는 곳은 만들기의 모델 목록이다. */
export function ModelNote({
  project,
  foldedActions,
  record,
}: {
  project: Project;
  /** 결과 화면: 숫자가 학습 때 고정한 자료의 값이라는 것과 다시 평가를 함께 보인다 */
  record?: boolean;
  /** 있으면 보고서와 함께 `다른 작업` 접힘 안에 둔다 */
  foldedActions?: ReactNode;
}) {
  const navigate = useNavigate();
  const models = useModels(project.id);
  const catalogue = useTrainingCatalogue(project.id).data?.models;
  const items = models.data?.items ?? [];
  const activeId = models.data?.activeModelId ?? null;
  const usedId = activeId ?? project.latestModelId ?? items[0]?.id ?? null;
  const used = items.find((i) => i.id === usedId);
  if (models.isLoading) return null;
  if (!usedId)
    return (
      <p className="model-note small muted" role="status">
        {M.none}
      </p>
    );
  return (
    <>
      <p className="model-note small" role="status">
        <b>{M.label}</b> {used?.name ?? modelName(used?.model, catalogue).primary}
        {used && <span className="muted"> · {formatUnix(used.createdAt)}</span>}{' '}
        <Pill tone={activeId ? 'ok' : undefined}>{activeId ? M.chosen : M.latest}</Pill>
        {items.length > 1 && (
          <>
            {' '}
            <LinkButton onClick={() => navigate(`/p/${project.id}/train/advanced/models`)}>
              {M.change}
            </LinkButton>
          </>
        )}
      </p>
      {record && used && <ModelRecord projectId={project.id} model={used} />}
      {used?.trainingOptions?.synthesis != null && (
        <SynthesisRecordView projectId={project.id} modelId={usedId} />
      )}
      {foldedActions !== undefined ? (
        <details className="adv other-actions">
          <summary>{AB.otherActions}</summary>
          <div className="body stack">
            <ReportButton projectId={project.id} target={{ kind: 'model', modelId: usedId }} />
            <div className="row">{foldedActions}</div>
          </div>
        </details>
      ) : (
        <ReportButton projectId={project.id} target={{ kind: 'model', modelId: usedId }} />
      )}
    </>
  );
}

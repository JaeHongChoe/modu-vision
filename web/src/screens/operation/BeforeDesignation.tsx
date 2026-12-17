import { useQueryClient } from '@tanstack/react-query';
import { useEffect, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Project } from '../../api';
import { enhancementKeys } from '../../api/enhancementHooks';
import { keys } from '../../api/hooks';
import { Button } from '../../components/Button';
import { WarningBox } from '../../components/Warning';
import { canTrain } from '../../domain/resumeStep';
import { hasTrainedModel, trainingInProgress } from '../../domain/tasks';
import { result } from '../../messages';
import { operatingModel, overview } from '../../messages.operation';
import { DeletedModelNotice, lastDeletedModel } from '../result/DeletedModel';

/** 첫 학습 중인 빈 화면에서만 진행을 확인합니다. 종료된 뒤에 목록을 한 번 갱신합니다. */
function useFirstTraining(projectId: string, waiting: boolean) {
  const client = useQueryClient();
  useEffect(() => {
    if (!waiting) return;
    const queryKey = keys.project(projectId);
    const timer = window.setInterval(async () => {
      if (client.isFetching({ queryKey, exact: true })) return;
      await client.refetchQueries(
        { queryKey, exact: true, type: 'active' },
        { cancelRefetch: false },
      );
      const current = client.getQueryData<Project>(queryKey);
      if (!current || trainingInProgress(current)) return;
      window.clearInterval(timer);
      for (const key of [
        keys.models(projectId),
        keys.designations(projectId),
        enhancementKeys.models(projectId),
      ])
        void client.invalidateQueries({ queryKey: key });
    }, 3000);
    return () => window.clearInterval(timer);
  }, [client, projectId, waiting]);
}

/** 검사·모델·운영 화면에서 준비 단계와 권한에 맞는 한 가지 경로를 안내합니다. */
export function NoInspectionModel({ project }: { project: Project }) {
  const navigate = useNavigate();
  const running = trainingInProgress(project);
  useFirstTraining(project.id, running);
  if (lastDeletedModel(project)) return <DeletedModelNotice project={project} />;
  const allowed = canTrain(project);
  const empty = project.photoCount === 0 && !running;
  const m = overview.noModel;
  const text = result.beforeTraining;
  const state = project.lastTraining?.state;
  const progress = state === 'queued' ? m.queued : state === 'stopping' ? m.stopping : m.running;
  const body = running
    ? `${progress} ${m.watching}`
    : !allowed
      ? m.requestTraining
      : empty
        ? m.prepare
        : m.train;
  return (
    <div role="status">
      <WarningBox tone="info" title={m.title} body={body}>
        {allowed && (
          <Button
            variant="primary"
            size="sm"
            onClick={() => navigate(`/p/${project.id}/${empty ? 'data' : 'train'}`)}
          >
            {running ? text.goToProgress : empty ? text.goToData : text.goToTraining}
          </Button>
        )}
      </WarningBox>
    </div>
  );
}

/** 지정 가능한 모델이 없거나 권한이 없는 사람에게 지정을 권하지 않습니다. */
export function BeforeDesignation({
  project,
  children,
}: {
  project: Project;
  children: ReactNode;
}) {
  if (!hasTrainedModel(project)) return <NoInspectionModel project={project} />;
  if (project.access && !project.access.canDesignate) {
    return (
      <p role="status" className="muted">
        {operatingModel.readOnly}
      </p>
    );
  }
  return children;
}

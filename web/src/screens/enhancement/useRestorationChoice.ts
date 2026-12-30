import { useLocation, useNavigate } from 'react-router-dom';
import { useRestorationModels } from '../../api';

/** 선택은 프로젝트 안에서만 이어 간다. 사라진 모델을 최근 모델로 조용히 바꾸지 않는다. */
export function useRestorationChoice(projectId: string, enabled = true, requestedId?: string) {
  const location = useLocation();
  const navigate = useNavigate();
  const models = useRestorationModels(projectId, enabled);
  const prior = location.state as { projectId?: string; restorationId?: string } | null;
  const requested = requestedId ?? (prior?.projectId === projectId ? prior.restorationId : null);
  const model = enabled
    ? requested
      ? models.data?.find((m) => m.id === requested)
      : models.data?.[0]
    : undefined;
  const missing = Boolean(enabled && requested && models.isSuccess && !model);
  const choose = (restorationId: string | null) => {
    void navigate(
      {
        pathname: requestedId ? `/p/${projectId}/result` : location.pathname,
        search: location.search,
        hash: location.hash,
      },
      {
        state: { ...location.state, projectId, restorationId },
        replace: true,
        preventScrollReset: true,
      },
    );
  };
  const state = { projectId, restorationId: model?.id };
  return { models, model, choose, missing, state };
}

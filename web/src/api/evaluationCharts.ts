import { useQuery } from '@tanstack/react-query';
import { useApi } from './context';
import type { EvaluationCharts } from './generated';

/**
 * 결과 확인의 그래프 자료: 검증 사진의 점수 분포, 기준값마다의 판정 수(서버 verdict.py로 계산),
 * 혼동 행렬 칸마다의 사진. 서버 계약: GET /projects/{id}/models/{modelId}/evaluation-charts.
 * 기준값 저장은 여기서 하지 않고 프로젝트 설정(PATCH /projects/{id}, If-Match)으로 보낸다.
 */
export type {
  ConfusionCell,
  ConfusionPhotos,
  EvaluationCharts,
  OutcomeCounts,
  PhotoRef,
  PreviewPhoto,
  SweepPoint,
  ThresholdPreview,
} from './generated';

export const evaluationChartsKey = (projectId: string) => ['evaluationCharts', projectId] as const;

/** 결과 화면이 보여 주는 모델(운영 모델, 없으면 최근 모델)의 그래프 자료. 서버가 제공하지 않으면 읽지 않는다. */
export function useEvaluationCharts(projectId: string, modelId?: string | null) {
  const api = useApi();
  return useQuery<EvaluationCharts>({
    queryKey: [...evaluationChartsKey(projectId), modelId],
    queryFn: () => api.evaluationCharts!(projectId, modelId ?? undefined),
    enabled: Boolean(api.evaluationCharts),
    retry: false,
  });
}

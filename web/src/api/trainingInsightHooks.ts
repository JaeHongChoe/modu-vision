import { useQuery, useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation } from './cacheWrite';
import { useApi } from './context';
import { keys } from './hooks';
import type { ModelTimingStatus, TrainingCurves } from './trainingInsight';

const insightKeys = {
  measured: (projectId: string) => ['measuredTimes', projectId] as const,
  curves: (projectId: string, runId: string) => ['trainingCurves', projectId, runId] as const,
};

/** 서버가 학습 곡선을 줄 수 있는지 */
export function useHasTrainingInsight(): boolean {
  return Boolean(useApi().trainingInsight);
}

const settled = (c: TrainingCurves | undefined) =>
  Boolean(c) &&
  (c as TrainingCurves).series.length > 0 &&
  (c as TrainingCurves).series.every(
    (s) => s.state !== 'running' && s.state !== 'queued' && s.state !== 'stopping',
  );

/**
 * 곡선을 다시 읽을 간격(ms). 진행 중(live)이 아니면 다시 읽지 않는다. 한 번의 학습은 끝나면 멈추지만,
 * 자동 학습(search)은 앞 설정이 끝난 뒤에 다음 설정이 더해지므로 화면이 진행 중이라고 하는 동안 계속 읽는다.
 */
export function curvesRefetchInterval(
  live: boolean,
  data: TrainingCurves | undefined,
): number | false {
  if (!live) return false;
  if (data?.kind === 'training' && settled(data)) return false;
  return 4000;
}

/**
 * 학습 한 번의 회차 기록. live이면 진행 중인 동안 4초마다 다시 읽고, 끝난 기록은 다시 읽지 않는다.
 */
export function useTrainingCurves(
  projectId: string,
  runId: string | null | undefined,
  live = false,
) {
  const insight = useApi().trainingInsight;
  return useQuery({
    // 마지막 진행 조회에 대기·학습 중인 후보가 남을 수 있어 종료 기록은 즉시 별도로 읽는다.
    queryKey: [...insightKeys.curves(projectId, runId ?? ''), live],
    queryFn: () =>
      (insight as NonNullable<typeof insight>).getTrainingCurves(projectId, runId as string),
    enabled: Boolean(insight && projectId && runId),
    refetchInterval: (q) => curvesRefetchInterval(live, q.state.data),
    staleTime: live ? 0 : 30_000,
  });
}

/** 모델에 기록된 한 장 처리 시간. 측정 중이면 3초마다 다시 읽는다. */
export function useModelTiming(projectId: string, modelId: string | null | undefined) {
  const insight = useApi().trainingInsight;
  return useQuery({
    queryKey: keys.modelTiming(projectId, modelId ?? ''),
    queryFn: () =>
      (insight as NonNullable<typeof insight>).getModelTiming(projectId, modelId as string),
    enabled: Boolean(insight && projectId && modelId),
    refetchInterval: (q) => (q.state.data?.measuring ? 3000 : false),
  });
}

/** 모델 종류마다 이 서버에서 잰 처리 시간. 읽지 못해도 학습 설정은 그대로 쓸 수 있으므로 오류를 알리지 않는다. */
export function useMeasuredTimes(projectId: string) {
  const insight = useApi().trainingInsight;
  return useQuery({
    queryKey: insightKeys.measured(projectId),
    queryFn: () => (insight as NonNullable<typeof insight>).getMeasuredTimes(projectId),
    enabled: Boolean(insight && projectId),
  });
}

export function useMeasureModelTiming(projectId: string) {
  const insight = useApi().trainingInsight;
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (modelId: string): Promise<ModelTimingStatus> =>
      (insight as NonNullable<typeof insight>).measureModelTiming(projectId, modelId),
    onSuccess: (status) => {
      storeWrite(qc, keys.modelTiming(projectId, status.modelId), status);
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      void qc.invalidateQueries({ queryKey: insightKeys.measured(projectId) });
    },
  });
}

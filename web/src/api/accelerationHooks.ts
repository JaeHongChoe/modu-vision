import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import type { AccelerationApi, AccelerationRuntime, AccelerationView } from './acceleration';

const key = (projectId: string, modelId: string) => ['acceleration', projectId, modelId] as const;

function useService(): AccelerationApi {
  const service = useApi().acceleration;
  if (!service) throw new Error('이 서버는 가속 실행을 제공하지 않습니다.');
  return service;
}

/** 가속 실행 상태. 확인이 진행 중이면 1초마다, 아니면 15초마다 다시 읽는다(적용 상태·사용 횟수). */
export function useAcceleration(projectId: string, modelId: string | null) {
  const service = useApi().acceleration;
  return useQuery({
    queryKey: key(projectId, modelId ?? ''),
    queryFn: () => (service as AccelerationApi).status(projectId, modelId as string),
    enabled: Boolean(service && modelId),
    refetchInterval: (query) => (query.state.data?.running ? 1000 : 15000),
  });
}

function useAccelerationMutation<T>(
  projectId: string,
  modelId: string,
  run: (service: AccelerationApi, input: T) => Promise<unknown>,
) {
  const service = useService();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: T) => run(service, input),
    onSuccess: (data) => {
      if (data && typeof data === 'object' && 'runtimes' in data)
        qc.setQueryData(key(projectId, modelId), data as AccelerationView);
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: key(projectId, modelId) }),
  });
}

export const useStartAccelerationCheck = (projectId: string, modelId: string) =>
  useAccelerationMutation(projectId, modelId, (s, runtime: AccelerationRuntime) =>
    s.startCheck(projectId, modelId, runtime),
  );

export const useCancelAccelerationCheck = (projectId: string, modelId: string) =>
  useAccelerationMutation(projectId, modelId, (s, checkId: string) =>
    s.cancelCheck(projectId, modelId, checkId),
  );

export const useApplyAcceleration = (projectId: string, modelId: string) =>
  useAccelerationMutation(
    projectId,
    modelId,
    (s, v: { runtime: AccelerationRuntime; checkId: string }) =>
      s.apply(projectId, modelId, v.runtime, v.checkId),
  );

export const useReleaseAcceleration = (projectId: string, modelId: string) =>
  useAccelerationMutation(projectId, modelId, (s) => s.release(projectId, modelId));

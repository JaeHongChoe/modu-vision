import { useQuery, useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation } from './cacheWrite';
import { useApi } from './context';
import type {
  Calibration,
  CalibrationApply,
  CalibrationRollback,
  CalibrationEntry,
  CalibrationRouted,
  CalibrationSetting,
  RejectSafety,
  RejectSafetyList,
} from './generated';
import type { Http } from './http/client';
import { dropRoutingForecast } from './routingForecast';

/**
 * 첫날 기준 맞춤과 자동 불합격 중지. 서버 계약: backend/api/v2/calibration.py
 * GET/POST /projects/{id}/models/{modelId}/calibration, POST …/calibration/rollback, GET /projects/{id}/reject-safety.
 */
export type {
  Calibration,
  CalibrationEntry,
  CalibrationRouted,
  CalibrationSetting,
  RejectSafety,
  RejectSafetyList,
};

export interface CalibrationApi {
  calibration(projectId: string, modelId: string): Promise<Calibration>;
  applyCalibration(
    projectId: string,
    modelId: string,
    input: CalibrationApply,
  ): Promise<Calibration>;
  rollbackCalibration(
    projectId: string,
    modelId: string,
    input: CalibrationRollback,
  ): Promise<Calibration>;
  rejectSafety(projectId: string): Promise<RejectSafetyList>;
}

const model = (projectId: string, modelId: string) =>
  `/projects/${encodeURIComponent(projectId)}/models/${encodeURIComponent(modelId)}/calibration`;

export function createHttpCalibration(http: Http): CalibrationApi {
  const post = (path: string, body: unknown) =>
    http.json<Calibration>(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  return {
    calibration: (projectId, modelId) => http.get<Calibration>(model(projectId, modelId)),
    applyCalibration: (projectId, modelId, input) => post(model(projectId, modelId), input),
    rollbackCalibration: (projectId, modelId, input) =>
      post(`${model(projectId, modelId)}/rollback`, input),
    rejectSafety: (projectId) =>
      http.get<RejectSafetyList>(`/projects/${encodeURIComponent(projectId)}/reject-safety`),
  };
}

export const calibrationKey = (projectId: string, modelId: string) =>
  ['calibration', projectId, modelId] as const;
export const rejectSafetyKey = (projectId: string) => ['rejectSafety', projectId] as const;

export function useCalibration(projectId: string, modelId: string | null | undefined) {
  const api = useApi().calibration;
  return useQuery<Calibration>({
    queryKey: calibrationKey(projectId, modelId ?? 'none'),
    queryFn: () => api!.calibration(projectId, modelId as string),
    enabled: Boolean(api && modelId),
    retry: false,
  });
}

export function useRejectSafety(projectId: string) {
  const api = useApi().calibration;
  return useQuery<RejectSafetyList>({
    queryKey: rejectSafetyKey(projectId),
    queryFn: () => api!.rejectSafety(projectId),
    enabled: Boolean(api),
    retry: false,
    refetchInterval: 60_000,
  });
}

/** 적용·되돌리기 뒤에는 이 화면, 지정 이력, 결과 화면의 예측, 자동 불합격 상태를 다시 읽는다. */
function useRefresh(projectId: string) {
  const qc = useQueryClient();
  return (fresh: Calibration) => {
    storeWrite(qc, calibrationKey(projectId, fresh.modelId), fresh);
    void qc.invalidateQueries({ queryKey: ['calibration', projectId] });
    void qc.invalidateQueries({ queryKey: rejectSafetyKey(projectId) });
    dropRoutingForecast(qc, projectId);
    void qc.invalidateQueries({ queryKey: ['results', projectId] });
    void qc.invalidateQueries({ queryKey: ['evaluationCharts', projectId] });
    void qc.invalidateQueries({ queryKey: ['designations', projectId] });
    void qc.invalidateQueries({ queryKey: ['home'] });
    void qc.invalidateQueries({ queryKey: ['project', projectId] });
  };
}

export function useApplyCalibration(projectId: string, modelId: string) {
  const api = useApi().calibration;
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (input: CalibrationApply) => api!.applyCalibration(projectId, modelId, input),
    onSuccess: refresh,
  });
}

export function useRollbackCalibration(projectId: string, modelId: string) {
  const api = useApi().calibration;
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (input: CalibrationRollback) => api!.rollbackCalibration(projectId, modelId, input),
    onSuccess: refresh,
  });
}

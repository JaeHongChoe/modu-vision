import type { Http } from './http/client';
import type {
  AccelerationEvent,
  AccelerationView,
  CheckCounts,
  CheckExample,
  CheckReport,
  EarlierApproval,
  RuntimeOption,
  Timing,
} from './generated';

/**
 * 가속 실행(TensorRT·OpenVINO)의 측정. 판정에는 쓰지 않는다.
 * 서버 계약: docs/rebuild/api-v2.md "가속 실행" (GET·PUT …/models/{id}/acceleration, POST …/acceleration/checks).
 */
export type {
  AccelerationEvent,
  AccelerationView,
  CheckCounts,
  CheckExample,
  CheckReport,
  EarlierApproval,
  RuntimeOption,
  Timing,
};

export type AccelerationRuntime = RuntimeOption['id'];

export interface AccelerationApi {
  /** 기준 실행, 이 서버가 측정할 수 있는 가속 실행, 이전 버전의 적용 기록, 최근 확인 기록 */
  status(projectId: string, modelId: string): Promise<AccelerationView>;
  /** 평가 사진으로 기준 실행과 비교한다. 다른 확인이 진행 중이면 409 acceleration_check_busy */
  startCheck(
    projectId: string,
    modelId: string,
    runtime: AccelerationRuntime,
  ): Promise<CheckReport>;
  cancelCheck(projectId: string, modelId: string, checkId: string): Promise<CheckReport>;
  /** 이전 버전이 남긴 적용 기록을 지운다. 판정 방식은 바뀌지 않는다 */
  release(projectId: string, modelId: string, seen?: EarlierApproval): Promise<AccelerationView>;
}

export function accelerationService(http: Http): AccelerationApi {
  const base = (p: string, m: string) =>
    `/projects/${encodeURIComponent(p)}/models/${encodeURIComponent(m)}/acceleration`;
  return {
    status: (p, m) => http.get<AccelerationView>(base(p, m)),
    startCheck: (p, m, runtime) =>
      http.create<CheckReport>('동등성 확인이', `${base(p, m)}/checks`, { runtime }),
    cancelCheck: (p, m, id) =>
      http.post<CheckReport>(`${base(p, m)}/checks/${encodeURIComponent(id)}/cancel`),
    release: (p, m, seen) =>
      http.json<AccelerationView>(base(p, m), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          runtime: null,
          expectedRuntime: seen?.runtime,
          expectedCheckId: seen ? (seen.checkId ?? null) : undefined,
        }),
      }),
  };
}

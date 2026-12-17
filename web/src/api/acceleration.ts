import type { Http } from './http/client';
import type {
  AccelerationEvent,
  AccelerationView,
  AppliedRuntime,
  CheckCounts,
  CheckExample,
  CheckReport,
  RuntimeOption,
  Timing,
} from './generated';

/**
 * 가속 실행(TensorRT·OpenVINO)과 모델별 동등성 확인.
 * 서버 계약: docs/rebuild/api-v2.md "가속 실행" (GET·PUT …/models/{id}/acceleration, POST …/acceleration/checks).
 */
export type {
  AccelerationEvent,
  AccelerationView,
  AppliedRuntime,
  CheckCounts,
  CheckExample,
  CheckReport,
  RuntimeOption,
  Timing,
};

export type AccelerationRuntime = RuntimeOption['id'];

export interface AccelerationApi {
  /** 기준 실행, 이 서버가 쓸 수 있는 가속 실행, 적용 상태, 최근 확인 기록 */
  status(projectId: string, modelId: string): Promise<AccelerationView>;
  /** 평가 사진으로 기준 실행과 비교한다. 다른 확인이 진행 중이면 409 acceleration_check_busy */
  startCheck(
    projectId: string,
    modelId: string,
    runtime: AccelerationRuntime,
  ): Promise<CheckReport>;
  cancelCheck(projectId: string, modelId: string, checkId: string): Promise<CheckReport>;
  /** 통과한 확인을 적용한다. 확인 뒤 모델·실행 환경·판정 기준이 바뀌었으면 409 check_outdated */
  apply(
    projectId: string,
    modelId: string,
    runtime: AccelerationRuntime,
    checkId: string,
  ): Promise<AccelerationView>;
  /** 기준 실행으로 되돌린다 */
  release(projectId: string, modelId: string): Promise<AccelerationView>;
}

export function accelerationService(http: Http): AccelerationApi {
  const base = (p: string, m: string) =>
    `/projects/${encodeURIComponent(p)}/models/${encodeURIComponent(m)}/acceleration`;
  const put = (p: string, m: string, body: unknown) =>
    http.json<AccelerationView>(base(p, m), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  return {
    status: (p, m) => http.get<AccelerationView>(base(p, m)),
    startCheck: (p, m, runtime) => http.post<CheckReport>(`${base(p, m)}/checks`, { runtime }),
    cancelCheck: (p, m, id) =>
      http.post<CheckReport>(`${base(p, m)}/checks/${encodeURIComponent(id)}/cancel`),
    apply: (p, m, runtime, checkId) => put(p, m, { runtime, checkId }),
    release: (p, m) => put(p, m, { runtime: null }),
  };
}

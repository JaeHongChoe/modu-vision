import { useOperationDay } from './operationDay';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation } from './cacheWrite';
import { ApiError } from './types';
import { useApi } from './context';
import type {
  JobResponse,
  EvaluationPending,
  EvaluationSheet,
  EvaluationSheetList,
  Restore,
  RestoreConfirmation,
  ReviewCapacity,
  ReviewCapacityChange,
  SheetFigures,
  SheetHold,
  SheetRequest,
  UnnumberedParts,
  UnnumberedPartsChange,
} from './generated';
import type { Http } from './http/client';

/**
 * 품목 평가표: 고정한 모델과 기준을 새 부품으로 평가한 기록. 서버 계약: backend/api/v2/evaluation_sheets.py
 * 평가표는 만든 뒤 바뀌지 않는다. 미리 보기만 지금 기록으로 다시 계산한다.
 */
export type {
  EvaluationSheet,
  EvaluationSheetList,
  Restore,
  ReviewCapacity,
  SheetFigures,
  SheetHold,
  UnnumberedParts,
};

export interface SheetPeriod {
  firstDay: string;
  lastDay: string;
}

export interface EvaluationSheetsApi {
  sheets(projectId: string): Promise<EvaluationSheetList>;
  sheet(projectId: string, sheetId: string): Promise<EvaluationSheet>;
  previewSheet(
    projectId: string,
    period: SheetPeriod | null,
  ): Promise<SheetFigures | EvaluationPending>;
  sheetJob(projectId: string, jobId: string): Promise<JobResponse>;
  createSheet(projectId: string, input: SheetRequest): Promise<EvaluationSheet>;
  setReviewCapacity(projectId: string, input: ReviewCapacityChange): Promise<ReviewCapacity>;
  /** 번호 없이 찍은 사진이 부품 하나에 한 장인지는 프로젝트에 한 번 정한다 (unnumbered_parts.py). */
  setUnnumberedParts(projectId: string, input: UnnumberedPartsChange): Promise<UnnumberedParts>;
  /** 백업에서 복원한 상태를 담당자가 한 번 확인한다 (restored_state.py). */
  confirmRestore(projectId: string, input: RestoreConfirmation): Promise<Restore>;
}

export function createHttpEvaluationSheets(http: Http): EvaluationSheetsApi {
  const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
  const send = <T>(path: string, method: 'POST' | 'PUT', body: unknown) =>
    http.json<T>(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  return {
    sheets: (p) => http.get<EvaluationSheetList>(`${base(p)}/evaluation-sheets`),
    sheet: (p, id) =>
      http.get<EvaluationSheet>(`${base(p)}/evaluation-sheets/${encodeURIComponent(id)}`),
    previewSheet: (p, period) =>
      http.getOnce<SheetFigures | EvaluationPending>(
        `${base(p)}/evaluation-sheet-preview${period ? `?${new URLSearchParams({ ...period })}` : ''}`,
      ),
    sheetJob: (p, id) => http.jobs(`${base(p)}/jobs/${encodeURIComponent(id)}`),
    createSheet: (p, input) =>
      http.create('평가표 만들기가', `${base(p)}/evaluation-sheets`, input),
    setReviewCapacity: (p, input) => send(`${base(p)}/evaluation-sheet-capacity`, 'PUT', input),
    setUnnumberedParts: (p, input) => send(`${base(p)}/unnumbered-parts`, 'PUT', input),
    confirmRestore: (p, input) => send(`${base(p)}/restored-state`, 'PUT', input),
  };
}

const listKey = (projectId: string) => ['evaluationSheets', projectId, 'list'] as const;
const previewKey = (projectId: string) => ['evaluationSheets', projectId, 'preview'] as const;
const sheetKey = (projectId: string, id: string) =>
  ['evaluationSheets', projectId, 'sheet', id] as const;

export function useEvaluationSheets(projectId: string) {
  const api = useApi().evaluationSheets;
  return useQuery<EvaluationSheetList>({
    queryKey: listKey(projectId),
    queryFn: () => api!.sheets(projectId),
    enabled: Boolean(api),
    retry: false,
  });
}

const jobKey = (projectId: string, id: string | undefined) => ['sheetJob', projectId, id] as const;

/** 같은 프로젝트의 더 새로운 요청에 순서를 내준 작업이다. 실패가 아니며, 보고 있는 화면이 다시 요청한다. */
export const gaveWay = (error: unknown) =>
  error instanceof ApiError && error.code === 'evaluation_sheet_replaced';

/** 다시 요청할 때까지의 시간. 다른 상태에서는 스스로 다시 요청하지 않는다. */
export const askAgain = (
  state: { status: string; data?: SheetFigures | EvaluationPending },
  jobError: (id: string) => unknown,
) =>
  state.status === 'success' &&
  state.data &&
  'stage' in state.data &&
  gaveWay(jobError(state.data.id))
    ? 3000
    : false;

export function useSheetPreview(projectId: string, period: SheetPeriod | null, enabled: boolean) {
  const api = useApi().evaluationSheets;
  const qc = useQueryClient();
  const calendar = useOperationDay(projectId, Boolean(api && enabled && !period));
  const question = useQuery({
    queryKey: [
      ...previewKey(projectId),
      period?.firstDay ?? null,
      period?.lastDay ?? null,
      period ? null : calendar.data?.day,
    ],
    queryFn: () => api!.previewSheet(projectId, period),
    enabled: Boolean(api && enabled && (period || !calendar.isLoading)),
    refetchInterval: ({ state }) =>
      askAgain(state, (id) => qc.getQueryState(jobKey(projectId, id))?.error),
    refetchOnWindowFocus: false,
    retry: false,
  });
  const pending = question.data && 'stage' in question.data ? question.data : null;
  const job = useQuery({
    queryKey: jobKey(projectId, pending?.id),
    queryFn: async () => {
      const answer = await api!.sheetJob(projectId, pending!.id);
      if (answer.state === 'failed' || answer.state === 'stopped') {
        throw new ApiError(answer.code ?? 'evaluation_failed', answer.error ?? '');
      }
      return answer;
    },
    enabled: Boolean(api && enabled && pending && !question.isFetching && !question.isError),
    refetchInterval: ({ state }) =>
      state.status === 'error' || state.data?.state === 'done' ? false : 1000,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const error =
    question.error ?? (pending && !question.isFetching && !gaveWay(job.error) ? job.error : null);
  const data =
    question.isFetching || error
      ? undefined
      : question.data && 'basis' in question.data
        ? question.data
        : pending && job.data?.state === 'done'
          ? (job.data.result as unknown as SheetFigures)
          : undefined;
  const read = job.data?.progress?.read ?? pending?.progress?.read;
  return {
    data,
    error,
    isError: Boolean(error),
    refetch: question.refetch,
    read: pending && !question.isFetching && typeof read === 'number' ? read : null,
  };
}

export function useEvaluationSheet(projectId: string, sheetId: string) {
  const api = useApi().evaluationSheets;
  return useQuery<EvaluationSheet>({
    queryKey: sheetKey(projectId, sheetId),
    queryFn: () => api!.sheet(projectId, sheetId),
    enabled: Boolean(api),
    retry: false,
  });
}

export function useCreateSheet(projectId: string) {
  const api = useApi().evaluationSheets;
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: SheetRequest) => api!.createSheet(projectId, input),
    onSuccess: (made) => storeWrite(qc, sheetKey(projectId, made.id), made),
    // 저장한 뒤에는 목록만 갱신한다. 거절된 경우에만 새로운 결론이 필요하다.
    onSettled: (_, error) => {
      void qc.invalidateQueries({ queryKey: listKey(projectId) });
      if (error) void qc.invalidateQueries({ queryKey: previewKey(projectId) });
    },
  });
}

/** 결론을 바꾸는 프로젝트 설정. 거절되어도 새 값과 새 결론을 다시 읽는다. */
function useSheetSetting<Input, Saved>(
  projectId: string,
  save: (api: EvaluationSheetsApi, input: Input) => Promise<Saved>,
) {
  const api = useApi().evaluationSheets;
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: Input) => save(api!, input),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: listKey(projectId) });
      void qc.invalidateQueries({ queryKey: previewKey(projectId) });
    },
  });
}

export const useSetReviewCapacity = (projectId: string) =>
  useSheetSetting(projectId, (api, input: ReviewCapacityChange) =>
    api.setReviewCapacity(projectId, input),
  );

export const useSetUnnumberedParts = (projectId: string) =>
  useSheetSetting(projectId, (api, input: UnnumberedPartsChange) =>
    api.setUnnumberedParts(projectId, input),
  );

export const useConfirmRestore = (projectId: string) =>
  useSheetSetting(projectId, (api, input: RestoreConfirmation) =>
    api.confirmRestore(projectId, input),
  );

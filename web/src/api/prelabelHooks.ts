import { useEffect, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation, useQuery } from './cacheWrite';
import { useApi } from './context';
import { keys, newerPhoto } from './hooks';
import {
  isActivePrelabel,
  type PhotoPrelabel,
  type PrelabelBudget,
  type ReviewInput,
} from './prelabel';
import { ApiError, type Dataset } from './types';
import { detectionAnnotation } from './http/detectionMapping';
import type { DetectionPhoto } from './http/serverTypes';

export const prelabelKeys = {
  calibration: (p: string, m: string) => ['prelabelCalibration', p, m] as const,
  job: (p: string, j: string) => ['prelabelJob', p, j] as const,
  photo: (p: string, photo: string) => ['prelabelPhoto', p, photo] as const,
};

function usePrelabelApi() {
  const prelabel = useApi().prelabel;
  if (!prelabel) throw new ApiError('unsupported', '이 서버는 사전 박스를 제공하지 않습니다.');
  return prelabel;
}

export function usePrelabelCalibration(projectId: string, modelId: string | null | undefined) {
  const api = useApi().prelabel;
  return useQuery({
    queryKey: prelabelKeys.calibration(projectId, modelId ?? 'none'),
    queryFn: () => (api as NonNullable<typeof api>).getCalibration(projectId, modelId as string),
    enabled: Boolean(api && modelId),
  });
}

export function usePrelabelJob(projectId: string, jobId: string | null | undefined) {
  const api = useApi().prelabel;
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: prelabelKeys.job(projectId, jobId ?? 'none'),
    queryFn: () => (api as NonNullable<typeof api>).getPrelabelJob(projectId, jobId as string),
    enabled: Boolean(api && jobId),
    refetchInterval: (q) => (q.state.data && isActivePrelabel(q.state.data.state) ? 1000 : false),
  });
  // 작업이 끝나면 예산표·사진별 제안·프로젝트를 다시 읽는다.
  const state = query.data?.state;
  const previous = useRef(state);
  useEffect(() => {
    const was = previous.current;
    previous.current = state;
    if (was && isActivePrelabel(was) && state && !isActivePrelabel(state)) {
      void qc.invalidateQueries({ queryKey: ['prelabelCalibration', projectId] });
      void qc.invalidateQueries({ queryKey: ['prelabelPhoto', projectId] });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    }
  }, [state, qc, projectId]);
  return query;
}

export function useStartPrelabel(projectId: string) {
  const api = usePrelabelApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: { modelId: string; budget?: PrelabelBudget }) =>
      api.startPrelabel(projectId, input),
    onSuccess: (job) => {
      storeWrite(qc, prelabelKeys.job(projectId, job.id), job);
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    },
  });
}

export function useCancelPrelabel(projectId: string) {
  const api = usePrelabelApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api.cancelPrelabelJob(projectId, jobId),
    onSuccess: (job) => storeWrite(qc, prelabelKeys.job(projectId, job.id), job),
  });
}

/** 사진 한 장의 사전 박스. 제안이 없는 프로젝트(서버가 지원하지 않음)에서는 끈다. */
export function usePhotoPrelabel(projectId: string, photoId: string | undefined, enabled: boolean) {
  const api = useApi().prelabel;
  return useQuery({
    queryKey: prelabelKeys.photo(projectId, photoId ?? 'none'),
    queryFn: () => (api as NonNullable<typeof api>).getPhotoPrelabel(projectId, photoId as string),
    enabled: Boolean(api && photoId && enabled),
    staleTime: 0,
  });
}

interface ReviewRequest {
  projectId: string;
  photoId: string;
  jobId: string;
  input: ReviewInput;
}

export function useReviewPrelabel() {
  const api = usePrelabelApi();
  const qc = useQueryClient();
  return useMutation({
    // 응답을 기다리다 사진을 넘겨도 요청한 사진의 기록만 갱신한다.
    mutationFn: async ({ projectId, photoId, jobId, input }: ReviewRequest) => {
      try {
        return await api.reviewPrelabel(projectId, photoId, jobId, input);
      } catch (e) {
        // 오래된 화면: 최신 사진·제안을 다시 읽고 이유는 호출한 쪽이 알린다.
        if (
          e instanceof ApiError &&
          (e.code === 'prelabel_stale' || e.code === 'proposal_decided')
        ) {
          await qc.invalidateQueries({ queryKey: prelabelKeys.photo(projectId, photoId) });
          await qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
        }
        throw e;
      }
    },
    onSuccess: (view: PhotoPrelabel, { projectId, photoId, input }) => {
      if (view.photo.id !== photoId) return;
      storeWrite(qc, prelabelKeys.photo(projectId, photoId), view);
      if (input.action === 'shown') return;
      if (input.action === 'confirm')
        void qc.invalidateQueries({ queryKey: keys.labelClaim(projectId) });
      // 채택한 박스는 사람의 이름표가 된다. 그 사진의 박스·리비전은 응답으로 바로 바꾸고(편집기가 다음 저장에 새
      // 리비전을 쓴다), 박스 수·준비 상태는 목록을 다시 읽어 맞춘다.
      const annotation = detectionAnnotation(view.photo as unknown as DetectionPhoto);
      storeWrite<Dataset>(
        qc,
        keys.dataset(projectId),
        (d) =>
          d?.kind === 'detection'
            ? {
                ...d,
                annotations: {
                  ...d.annotations,
                  [photoId]: annotation,
                },
              }
            : d,
        { newer: newerPhoto(photoId, annotation.revision) },
      );
      void qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
    },
  });
}

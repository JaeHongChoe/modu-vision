import { useCallback, useSyncExternalStore } from 'react';
import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { useSiteApi } from './siteHooks';
import type { ReaderRequest, Transcript } from './reading';
import { keys } from './hooks';

const rk = {
  photos: (p: string) => ['readingPhotos', p] as const,
  readers: (p: string) => ['readers', p] as const,
  reader: (p: string, m: string) => ['reader', p, m] as const,
  catalogue: (p: string) => ['readerCatalogue', p] as const,
  transcript: (p: string, m: string, ph: string) => ['transcript', p, m, ph] as const,
  tune: (p: string, j: string) => ['tune', p, j] as const,
};
export const readingKeys = rk;

export function useReadingPhotos(projectId: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: rk.photos(projectId),
    queryFn: async () => {
      const photos = await (site as NonNullable<typeof site>).listPhotos(projectId);
      return [...photos].sort((a, b) =>
        a.name.localeCompare(b.name, 'ko', { numeric: true, sensitivity: 'base' }),
      );
    },
    enabled: Boolean(site),
  });
}

export function useReaders(projectId: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: rk.readers(projectId),
    queryFn: () => (site as NonNullable<typeof site>).listReaders(projectId),
    enabled: Boolean(site),
  });
}

export function useReader(projectId: string, modelId: string | null | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: rk.reader(projectId, modelId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getReader(projectId, modelId as string),
    enabled: Boolean(site && modelId),
  });
}

export function useReaderCatalogue(projectId: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: rk.catalogue(projectId),
    queryFn: () => (site as NonNullable<typeof site>).getCatalogue(projectId),
    enabled: Boolean(site),
  });
}

export function useProposals(projectId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: (v: {
      photoId: string;
      detector: 'mobile' | 'server';
      recognizer: 'mobile' | 'server';
    }) => site.getProposals(projectId, v.photoId, v.detector, v.recognizer),
  });
}

export function useCreateReader(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ReaderRequest) => site.createReader(projectId, body),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: rk.readers(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      void qc.invalidateQueries({ queryKey: keys.models(projectId) });
      void qc.invalidateQueries({ queryKey: keys.designations(projectId) });
    },
  });
}

export function useSetActiveReader(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (modelId: string) => site.setActiveReader(projectId, modelId),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: rk.readers(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
    },
  });
}

export function useReadPhoto(projectId: string, modelId: string) {
  const site = useSiteApi();
  return useMutation({ mutationFn: (file: File) => site.readPhoto(projectId, modelId, file) });
}

export function useTranscript(projectId: string, modelId: string, photoId: string | null) {
  const site = useApi().site;
  return useQuery({
    queryKey: rk.transcript(projectId, modelId, photoId ?? 'none'),
    queryFn: () =>
      (site as NonNullable<typeof site>).getTranscript(projectId, modelId, photoId as string),
    enabled: Boolean(site && photoId),
  });
}

type Edit = { texts: string[]; revision: number };

export function afterTranscriptSave(edit: Edit | null, sent: Edit, revision: number) {
  if (!edit || edit.revision !== sent.revision) return edit;
  return edit.texts.every((v, i) => v === sent.texts[i]) ? null : { ...edit, revision };
}

export function useTranscriptActions(
  projectId: string,
  modelId: string,
  photoId: string,
  owner?: string,
) {
  const site = useSiteApi();
  const qc = useQueryClient();
  const key = rk.transcript(projectId, modelId, photoId);
  // 프로젝트 안에서 화면을 떠나도 로그인 세션의 조회 저장소에 남긴다.
  const mutationKey = ['transcriptEdit', owner, projectId, modelId, photoId];
  const busy = useIsMutating({ mutationKey }) > 0;
  useQuery<Edit | null>({
    subscribed: false,
    queryKey: mutationKey,
    enabled: false,
    initialData: null,
    gcTime: Infinity,
  });
  // 일반 조회 알림은 다음 작업까지 묶인다. 입력 칸은 키를 누른 그 순간의 값을 읽어야 한다.
  const subscribe = useCallback((notify: () => void) => qc.getQueryCache().subscribe(notify), [qc]);
  const currentEdit = () => qc.getQueryData<Edit | null>(mutationKey) ?? null;
  const edit = useSyncExternalStore(subscribe, currentEdit, currentEdit);
  const setEdit = (next: Edit | null) => qc.setQueryData(mutationKey, next);
  const set = (t: Transcript) => {
    void qc.cancelQueries({ queryKey: key });
    qc.setQueryData<Transcript>(key, (old) => (old && old.revision > t.revision ? old : t));
  };
  const stale = () => qc.invalidateQueries({ queryKey: key });
  return {
    edit,
    setEdit,
    busy,
    save: useMutation({
      mutationKey,
      mutationFn: (v: Edit) =>
        site.saveTranscript(projectId, modelId, photoId, v.texts, v.revision),
      onSuccess: (t, sent) => {
        set(t);
        qc.setQueryData<Edit | null>(
          mutationKey,
          (current) => current && afterTranscriptSave(current, sent, t.revision),
        );
      },
      onError: stale,
    }),
    accept: useMutation({
      mutationKey,
      mutationFn: (revision: number) =>
        site.acceptTranscript(projectId, modelId, photoId, revision),
      onSuccess: (t, revision) => {
        set(t);
        qc.setQueryData<Edit | null>(mutationKey, (current) =>
          current?.revision === revision ? { ...current, revision: t.revision } : current,
        );
      },
      onError: stale,
    }),
  };
}

export function useImportTranscripts(projectId: string, modelId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (csv: string) => site.importTranscripts(projectId, modelId, csv),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['transcript', projectId, modelId] }),
  });
}

export function useStartTune(projectId: string, modelId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: (epochs: number) => site.startTune(projectId, modelId, epochs),
  });
}

export function useTune(projectId: string, jobId: string | null) {
  const site = useApi().site;
  return useQuery({
    queryKey: rk.tune(projectId, jobId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getTune(projectId, jobId as string),
    enabled: Boolean(site && jobId),
    refetchInterval: (q) =>
      q.state.data && !['queued', 'running', 'stopping'].includes(q.state.data.state)
        ? false
        : 1500,
  });
}

export function useCancelTune(projectId: string) {
  const site = useSiteApi();
  return useMutation({ mutationFn: (jobId: string) => site.cancelTune(projectId, jobId) });
}

export function useCompareReaders(projectId: string) {
  const site = useSiteApi();
  return useMutation({ mutationFn: (models: string[]) => site.compareReaders(projectId, models) });
}

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { useSiteApi } from './siteHooks';
import type { EnhancementRecipe, RestorationSettings } from './enhancement';

const ek = {
  catalogue: (p: string) => ['enhancementCatalogue', p] as const,
  photos: (p: string) => ['enhancementPhotos', p] as const,
  recipe: (p: string) => ['enhancementRecipe', p] as const,
  job: (p: string, j: string) => ['restorationJob', p, j] as const,
  models: (p: string) => ['restorationModels', p] as const,
  results: (p: string, m: string) => ['restorationResults', p, m] as const,
};
export const enhancementKeys = ek;

export function useEnhancementCatalogue(projectId: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: ek.catalogue(projectId),
    queryFn: () => (site as NonNullable<typeof site>).getEnhancementCatalogue(projectId),
    enabled: Boolean(site),
  });
}

export function useEnhancementPhotos(projectId: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: ek.photos(projectId),
    queryFn: () => (site as NonNullable<typeof site>).listEnhancementPhotos(projectId),
    enabled: Boolean(site),
  });
}

export function useEnhancementRecipe(projectId: string, enabled = true) {
  const site = useApi().site;
  return useQuery({
    queryKey: ek.recipe(projectId),
    queryFn: () => (site as NonNullable<typeof site>).getEnhancementRecipe(projectId),
    enabled: Boolean(site) && enabled,
  });
}

export function useSetEnhancementRecipe(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (recipe: EnhancementRecipe | null) => site.setEnhancementRecipe(projectId, recipe),
    onSuccess: (r) => qc.setQueryData(ek.recipe(projectId), r),
  });
}

export function usePreviewEnhancement(projectId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: (v: { photoId: string; recipe: EnhancementRecipe }) =>
      site.previewEnhancement(projectId, v.photoId, v.recipe),
  });
}

export function useStartRestoration(projectId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: (settings: RestorationSettings) => site.startRestoration(projectId, settings),
  });
}

/** 복원 학습 작업. 끝나기 전에는 1초마다 다시 읽는다. */
export function useRestorationJob(projectId: string, jobId: string | null | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: ek.job(projectId, jobId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getRestorationJob(projectId, jobId as string),
    enabled: Boolean(site && jobId),
    refetchInterval: (q) => {
      const s = q.state.data?.state;
      return s === 'queued' || s === 'running' || s === 'stopping' ? 1000 : false;
    },
  });
}

export function useCancelRestoration(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => site.cancelRestorationJob(projectId, jobId),
    onSuccess: (j) => qc.setQueryData(ek.job(projectId, j.id), j),
  });
}

export function useRestorationModels(projectId: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: ek.models(projectId),
    queryFn: () => (site as NonNullable<typeof site>).listRestorationModels(projectId),
    enabled: Boolean(site),
  });
}

export function useRestorationResults(projectId: string, modelId: string | null | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: ek.results(projectId, modelId ?? 'none'),
    queryFn: () =>
      (site as NonNullable<typeof site>).getRestorationResults(projectId, modelId as string),
    enabled: Boolean(site && modelId),
    staleTime: Infinity,
  });
}

export function useAuditEnhancement(projectId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: (v: { modelId: string; recipe: EnhancementRecipe }) =>
      site.auditEnhancement(projectId, v.modelId, v.recipe),
  });
}

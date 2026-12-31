import { useQuery } from '@tanstack/react-query';
import { useMutation } from './cacheWrite';
import { useApi } from './context';
import { useSiteApi } from './siteHooks';
import type { SyntheticRequest } from './synthetic';

export function useSyntheticSources(projectId: string, name: string, offset: number) {
  const site = useSiteApi();
  return useQuery({
    queryKey: ['syntheticSources', projectId, name, offset],
    queryFn: ({ signal }) => site.syntheticSources(projectId, name, offset, signal),
    gcTime: 0,
  });
}

export function useCreateSyntheticPreview(projectId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: (request: SyntheticRequest) => site.createSyntheticPreview(projectId, request),
  });
}

/** 모델이 기록한 결함 생성 설정과 사진 수 (패치·분할 모델의 결과에 있다) */
export function useSynthesisRecord(
  projectId: string | undefined,
  modelId: string | undefined,
  enabled: boolean,
) {
  const site = useApi().site;
  return useQuery({
    queryKey: ['synthesisRecord', projectId ?? 'none', modelId ?? 'none'],
    queryFn: () =>
      (site as NonNullable<typeof site>).getSynthesisRecord(projectId as string, modelId as string),
    enabled: Boolean(site && projectId && modelId && enabled),
    staleTime: Infinity,
  });
}

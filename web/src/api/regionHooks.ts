import { useQuery, useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation } from './cacheWrite';
import { useApi } from './context';
import { useSiteApi } from './siteHooks';
import type { RegionBody } from './region';
import { dropRoutingForecast } from './routingForecast';

export const regionKey = (projectId: string) => ['inspectionRegion', projectId];

/** 검사 영역과 운영 모델의 평가 상태 (서버가 제공할 때만) */
export function useInspectionRegion(projectId: string | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: regionKey(projectId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getInspectionRegion(projectId as string),
    enabled: Boolean(site && projectId),
  });
}

export function useSetInspectionRegion(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: RegionBody) => site.setInspectionRegion(projectId, body),
    onSuccess: (state) => {
      storeWrite(qc, regionKey(projectId), state);
      dropRoutingForecast(qc, projectId);
      void qc.invalidateQueries({ queryKey: ['results', projectId] });
      void qc.invalidateQueries({ queryKey: ['evaluationCharts', projectId] });
      void qc.invalidateQueries({ queryKey: ['project', projectId] });
      void qc.invalidateQueries({ queryKey: ['operations-status', projectId] });
      void qc.invalidateQueries({ queryKey: ['designations', projectId] });
      void qc.invalidateQueries({ queryKey: ['calibration', projectId] });
      void qc.invalidateQueries({ queryKey: ['home'] });
    },
  });
}

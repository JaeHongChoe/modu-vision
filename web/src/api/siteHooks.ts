import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { keys } from './hooks';
import type { LabelExportFormat, LabelImportOptions, LabelSource } from './exchange';
import { ApiError } from './types';
import type { SiteApi } from './site';

/** 서버가 제공하지 않으면 던진다. 화면은 먼저 `useApi().site`로 있는지 본다. */
export function useSiteApi(): SiteApi {
  const site = useApi().site;
  if (!site) throw new ApiError('unsupported', '이 서버는 이 기능을 제공하지 않습니다.');
  return site;
}

export function usePreviewLabels(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      source: LabelSource;
      options: LabelImportOptions;
      signal?: AbortSignal;
    }) => site.previewLabels(projectId, input.source, input.options, input.signal),
    onSettled: (_data, _error, input) => {
      if (input.source.kind === 'upload') void qc.invalidateQueries({ queryKey: ['allowances'] });
    },
  });
}

export function useImportLabels(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      source: LabelSource;
      options: LabelImportOptions;
      previewToken: string;
      onJob: (jobId: string) => void;
      signal?: AbortSignal;
    }) =>
      site.importLabels(
        projectId,
        input.source,
        input.options,
        input.previewToken,
        input.onJob,
        input.signal,
      ),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
      void qc.invalidateQueries({ queryKey: keys.project(projectId) });
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
    },
  });
}

export function useCancelLabelImport(projectId: string) {
  const site = useSiteApi();
  return useMutation({ mutationFn: (jobId: string) => site.cancelLabelImport(projectId, jobId) });
}

export function useExportLabels(projectId: string) {
  const site = useSiteApi();
  return useMutation({
    mutationFn: (format: LabelExportFormat) => site.exportLabels(projectId, format),
  });
}

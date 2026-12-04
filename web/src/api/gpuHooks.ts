import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { useSiteApi } from './siteHooks';
import type { GPUSettings } from './gpu';

const gpuKey = ['gpus'] as const;

/** 서버 GPU 상태. 5초마다 다시 읽는다. */
export function useGpus() {
  const site = useApi().site;
  return useQuery({
    queryKey: gpuKey,
    queryFn: () => (site as NonNullable<typeof site>).getGpus(),
    enabled: Boolean(site),
    refetchInterval: 5000,
  });
}

/** 프로젝트를 가로지르는 학습 대기열. 5초마다 다시 읽는다. */
export function useServerQueue() {
  const site = useApi().site;
  return useQuery({
    queryKey: ['serverQueue'],
    queryFn: () => (site as NonNullable<typeof site>).getServerQueue(),
    enabled: Boolean(site),
    refetchInterval: 5000,
  });
}

export function useSetGpuSettings() {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (settings: GPUSettings) => site.setGpuSettings(settings),
    onSuccess: () => void qc.invalidateQueries({ queryKey: gpuKey }),
  });
}

const foldersKey = ['serverFolders'] as const;

/** 관리자: 서버 등록 폴더 목록과 등록할 수 있는 경로의 뿌리 */
export function useServerFolders() {
  const site = useApi().site;
  return useQuery({
    queryKey: foldersKey,
    queryFn: () => (site as NonNullable<typeof site>).listServerFolders(),
    enabled: Boolean(site),
  });
}

/** 등록을 바꾸면 프로젝트의 검사 폴더 목록도 다시 읽는다. */
function useFolderMutation<T, R>(
  run: (site: ReturnType<typeof useSiteApi>, input: T) => Promise<R>,
) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: T) => run(site, input),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: foldersKey });
      void qc.invalidateQueries({ queryKey: ['inspectionFolders'] });
    },
  });
}

export const useAddServerFolder = () =>
  useFolderMutation((site, body: { name: string; input: string; output?: string | null }) =>
    site.addServerFolder(body),
  );
export const useRenameServerFolder = () =>
  useFolderMutation((site, v: { id: string; name: string }) =>
    site.renameServerFolder(v.id, v.name),
  );
export const useRemoveServerFolder = () =>
  useFolderMutation((site, id: string) => site.removeServerFolder(id));

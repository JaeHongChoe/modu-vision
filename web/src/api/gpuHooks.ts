import { useSaveMutation } from './saveMutation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { useSiteApi } from './siteHooks';
import type { GPUInventory, GPUSettings, QueueReservation } from './gpu';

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

export function useReleaseReservation() {
  const site = useSiteApi();
  const cache = useQueryClient();
  return useSaveMutation({
    retry: false,
    mutationFn: ({ item, reason }: { item: QueueReservation; reason: string }) =>
      site.releaseReservation(item, reason),
    onSettled: async () => {
      await Promise.all([
        cache.invalidateQueries({ queryKey: ['serverQueue'] }),
        cache.invalidateQueries({ queryKey: gpuKey }),
      ]);
    },
  });
}

export function useSetGpuSettings() {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: ({ settings, previous }: { settings: GPUSettings; previous: GPUSettings }) =>
      site.setGpuSettings(settings, previous),
    onSuccess: async (settings) => {
      await qc.cancelQueries({ queryKey: gpuKey });
      qc.setQueryData<GPUInventory>(gpuKey, (old) =>
        old ? { ...old, settings: { ...old.settings, ...settings } } : old,
      );
      void qc.invalidateQueries({ queryKey: gpuKey });
    },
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
  return useSaveMutation({
    mutationFn: (input: T) => run(site, input),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: foldersKey }),
        qc.invalidateQueries({ queryKey: ['inspectionFolders'] }),
      ]);
    },
  });
}

export const useAddServerFolder = () =>
  useFolderMutation(
    (
      site,
      body: { name: string; input: string; output?: string | null; outputName?: string | null },
    ) => site.addServerFolder(body),
  );
type FolderTarget = { id: string; revision?: string | null };
export const useRenameServerFolder = () =>
  useFolderMutation((site, v: FolderTarget & { name: string; outputName?: string | null }) =>
    site.renameServerFolder(v.id, v.name, v.outputName, v.revision),
  );
export const useConfirmServerFolder = () =>
  useFolderMutation((site, { id, revision, directory }: FolderTarget & { directory?: string }) =>
    site.confirmServerFolder(id, revision, directory),
  );
/** 허용 경로가 바뀌면 등록 폴더의 상태(허용 경로 밖)도 바뀌므로 같은 목록을 다시 읽는다. */
export const useAddAllowedFolder = () =>
  useFolderMutation(
    (site, body: { path: string; password: string; orderRevision: string; pendingId?: string }) =>
      site.addAllowedFolder(body),
  );
export const useRemoveAllowedFolder = () =>
  useFolderMutation((site, id: string) => site.removeAllowedFolder(id));
export const useReleaseServerFolder = () =>
  useFolderMutation(
    (site, v: FolderTarget & { password: string; statement: string; copies: string }) =>
      site.releaseServerFolder(
        v.id,
        { password: v.password, statement: v.statement, copies: v.copies },
        v.revision,
      ),
  );
export const useRemoveServerFolder = () =>
  useFolderMutation((site, { id, revision }: FolderTarget) =>
    site.removeServerFolder(id, revision),
  );

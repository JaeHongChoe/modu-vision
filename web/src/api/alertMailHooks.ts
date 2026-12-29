import { useSaveMutation } from './saveMutation';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { useSiteApi } from './siteHooks';

const key = (projectId: string) => ['alertMail', projectId];

/** 메일 알림 설정과 전송 상태. 전송 시도가 쌓이므로 5초마다 다시 읽는다. */
export function useAlertMail(projectId: string | undefined) {
  const site = useApi().site;
  return useQuery({
    queryKey: key(projectId ?? 'none'),
    queryFn: () => (site as NonNullable<typeof site>).getAlertMail(projectId as string),
    enabled: Boolean(site && projectId),
    refetchInterval: 5000,
  });
}

export function useSetAlertMail(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: ({
      recipients,
      revision,
      queueRevision,
    }: {
      recipients: string[];
      revision: string;
      queueRevision?: string;
    }) => site.setAlertMail(projectId, recipients, revision, queueRevision),
    onError: () => qc.invalidateQueries({ queryKey: key(projectId) }),
    onSuccess: async (state) => {
      await qc.cancelQueries({ queryKey: key(projectId) });
      qc.setQueryData(key(projectId), state);
      void qc.invalidateQueries({ queryKey: ['alertMailFailures', projectId] });
    },
  });
}

export function useTestAlertMail(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (revision: string) => site.testAlertMail(projectId, revision),
    onSuccess: () => {
      for (const ms of [800, 3000, 8000])
        setTimeout(() => void qc.invalidateQueries({ queryKey: key(projectId) }), ms);
    },
  });
}

/** 운영 현황의 메일 알림과 전송 상태 (읽기 권한) */
export function useFailedAlertMail(projectId: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: ['alertMailFailures', projectId],
    queryFn: () => (site as NonNullable<typeof site>).failedAlertMail(projectId),
    enabled: Boolean(site),
    refetchInterval: 15_000,
  });
}

export function useRetryAlertMail(projectId: string) {
  const site = useSiteApi();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (deliveryId: number) => site.retryAlertMail(projectId, deliveryId),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['alertMailFailures', projectId] });
      void qc.invalidateQueries({ queryKey: key(projectId) });
    },
  });
}

import { useSaveMutation } from './saveMutation';
import { useQueryClient } from '@tanstack/react-query';
import { useApi } from './context';
import { isRevisionConflict } from './errors';
import { keys } from './hooks';
import type { Http } from './http/client';
import type { ServerPhoto } from './http/serverTypes';

/** 되돌린 결과. 그 뒤에 바뀐 사진은 지금 이름표를 유지하고 changed에 남는다. */
export interface LabelUndone {
  /** 되돌린 사진과 그 사진의 새 판 */
  restored: Record<string, number>;
  changed: string[];
}

/**
 * 방금 붙인 이름표를 되돌린다. 서버가 옮기기 전의 이름표, 확인 상태, 가져온 이름표를 기억해 두었다가
 * 요청 하나로 모두 되돌린다. 이동으로 되돌리면 확인하지 않은 사진이 확인한 사진이 된다.
 */
export interface LabelUndoApi {
  /** 사진 번호 → 옮긴 뒤의 판 (옮길 때 보낸 판보다 하나 크다) */
  undo(projectId: string, revisions: Record<string, number>): Promise<LabelUndone>;
}

export function labelUndoHttp(http: Http): LabelUndoApi {
  return {
    async undo(projectId, revisions) {
      const done = await http.post<{ items: ServerPhoto[]; changedSince: string[] }>(
        `/projects/${encodeURIComponent(projectId)}/photos/move/undo`,
        { revisions },
      );
      return {
        restored: Object.fromEntries(done.items.map((p) => [p.id, p.revision ?? 0])),
        changed: done.changedSince,
      };
    },
  };
}

export function useUndoLabels(projectId: string) {
  const api = useApi();
  const qc = useQueryClient();
  return useSaveMutation({
    mutationFn: (revisions: Record<string, number>) => api.labelUndo!.undo(projectId, revisions),
    // 답을 받지 못했어도 서버에서는 끝났을 수 있으므로 알린 뒤에도 새 목록이 올 때까지 잠근다.
    onSettled: async (_, error) => {
      void qc.invalidateQueries({ queryKey: keys.labelClaim(projectId) });
      void qc.invalidateQueries({ queryKey: ['plan', projectId] });
      await Promise.all([
        qc.invalidateQueries({ queryKey: keys.dataset(projectId) }),
        ...(!error || isRevisionConflict(error)
          ? [qc.invalidateQueries({ queryKey: keys.photoMatches(projectId) })]
          : []),
      ]);
    },
  });
}

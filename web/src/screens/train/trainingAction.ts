import { usableModel } from '../../domain/training';
import { useQuery } from '@tanstack/react-query';
import {
  useApi,
  useModels,
  useDesignations,
  type ModelListItem,
  type Project,
  type InputChange,
} from '../../api';

export function trainingAction(
  changes: Pick<InputChange, 'count' | 'added'> | undefined,
  newer: boolean,
  designated: boolean,
) {
  if (changes?.count) return { primary: 'retrain', added: changes.added } as const;
  return { primary: newer && !designated ? 'new' : 'result', added: 0 } as const;
}

export function trainingPhotos(split: ModelListItem['splitCounts']) {
  return split ? split.train + split.val + split.test : null;
}

export function useTrainingAction(project?: Project) {
  const api = useApi();
  const id = project?.id ?? '';
  const latest = project?.latestModelId;
  const active = project?.activeModelId;
  const different = !!latest && !!active && latest !== active;
  const models = useModels(id, !!latest);
  const history = useDesignations(id, different);
  // 프로젝트의 기본 비교 대상은 운영 모델이다. 학습 화면에서만 최근 학습 자료와 대조한다.
  const inputs = useQuery({
    queryKey: ['inputChanges', id, 'latest', latest, project?.settingsRevision],
    queryFn: () => api.getInputChanges!(id, true),
    enabled: different && !!api.getInputChanges,
    staleTime: 0,
  });
  const change = (different ? inputs.data : project?.inputChanges)?.find(
    (c) => !c.running && c.modelId === latest,
  );
  const byId = (modelId: string) => models.data?.items.find((m) => m.id === modelId);
  const time = (modelId?: string | null) =>
    models.data?.items.find((m) => m.id === modelId)?.createdAt;
  const a = time(active);
  const b = time(latest);
  const newer = different && (a == null || b == null || b > a);
  const designated = !!history.data?.items.some(
    (h) => h.modelId === latest || h.previousModelId === latest,
  );
  const spatial = project?.task === 'location' || project?.task === 'segmentation';
  const previous = !active && spatial ? onlyPeer(models.data?.items, latest) : active;
  return {
    ...trainingAction(change, newer, designated),
    previousPhotos: trainingPhotos(
      models.data?.items.find((m) => m.id === latest)?.splitCounts ?? null,
    ),
    newResult: newer && !designated,
    unseen:
      previous && latest && previous !== latest && byId(previous) && byId(latest) &&
      (spatial || !byId(previous)?.splitDigest || byId(previous)?.splitDigest !== byId(latest)?.splitDigest)
        ? [previous, latest]
        : null,
    compare: different || (models.data?.items.length ?? 0) > 1,
  };
}

/** 운영 모델이 없으면 비교 대상이 하나로 정해질 때만 제안한다. */
export function onlyPeer(items: ModelListItem[] | undefined, id?: string | null) {
  const peers = items?.filter(item => item.id !== id && usableModel(item));
  return peers?.length === 1 ? peers[0]!.id : null;
}

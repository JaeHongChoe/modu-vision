import { useEffect, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useApi } from '../../api/context';
import type { Dataset, DetectionDataset, SegmentationDataset } from '../../api/types';
import { atNumber, insertWindow, positionOf, totalPhotos } from '../../domain/datasetPages';
import { strip } from '../../messages.editor';

type Paged = DetectionDataset | SegmentationDataset;

export function usePhotoJump(
  projectId: string,
  dataset: Paged,
  index: number,
  filtered: boolean,
  open: (id: string) => void,
  clearFilter: () => void,
  say: (message: string) => void,
  afterSave?: (id: string) => void,
) {
  const api = useApi();
  const qc = useQueryClient();
  const token = useRef(0);
  const current = dataset.photos[index]?.id;
  const latest = useRef(open);
  latest.current = open;
  useEffect(
    () => () => {
      token.current++;
    },
    [projectId, current, filtered],
  );

  // 번호 입력은 전체 목록 기준이다. 앞뒤 이동과 확인 뒤 이동은 필터를 유지한다.
  async function seek(n: number, direction = 0, skipIssues = false) {
    const request = ++token.current;
    let d = dataset;
    try {
      while (n >= 1 && n <= totalPhotos(d)) {
        let p = atNumber(d, n);
        if (!p) {
          const offset = Math.max(0, n - (direction < 0 ? 500 : direction ? 1 : 250));
          const page = await api.getDatasetMore!(projectId, String(offset));
          if (request !== token.current) return;
          const merged = qc.setQueryData<Dataset>(
            ['dataset', projectId],
            (old) => old && insertWindow(old, offset, page),
          );
          if (merged?.kind !== 'detection' && merged?.kind !== 'segmentation') return;
          d = merged;
          p = atNumber(d, n);
          if (!p) return say(strip.jumpChanged);
        }
        const reviewed =
          d.kind === 'detection' ? d.annotations[p.id]?.reviewed : d.masks[p.id]?.reviewed;
        if (!direction || ((!skipIssues || !p.inputIssue) && (!filtered || !reviewed))) {
          if (!direction) clearFilter();
          if (skipIssues && afterSave) afterSave(p.id);
          else latest.current(p.id);
          return;
        }
        n += direction;
      }
    } catch {
      if (request === token.current) say(strip.jumpFailed);
    }
  }

  const position = positionOf(dataset, index);
  // 열린 쪽과 앞쪽 사이가 비었으면 그 너머 사진으로 건너뛰지 않는다.
  const canStep = (direction: number, hasNeighbour: boolean) => {
    if (hasNeighbour || !dataset.more) return hasNeighbour;
    if (direction > 0)
      return position < totalPhotos(dataset) && dataset.more.fresh < totalPhotos(dataset);
    return position > dataset.more.fresh + 1;
  };
  return {
    jump: (n: number) => void seek(n),
    step: (direction: number, skipIssues = false) =>
      void seek(position + direction, direction, skipIssues),
    canStep,
  };
}

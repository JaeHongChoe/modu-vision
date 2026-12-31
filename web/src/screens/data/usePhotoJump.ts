import { useEffect, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { beginRequest, storeRead } from '../../api/cacheWrite';
import { useApi } from '../../api/context';
import type { Dataset, DetectionDataset, SegmentationDataset } from '../../api/types';
import { atNumber, insertWindow, positionOf, totalPhotos } from '../../domain/datasetPages';
import { photoRenditions } from '../../domain/photoRenditions';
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

  // 앞에서 지운 사진만큼 번호가 당겨졌을 수 있다. 보고 있던 사진은 번호 대신 ID로 찾는다.
  const prior =
    current && dataset.more && index >= dataset.more.fresh && !dataset.more.ahead?.[current]
      ? dataset.more.previous?.[current]
      : undefined;
  const total = totalPhotos(dataset);
  useEffect(() => {
    if (!prior || !current || !api.getDatasetMore) return;
    let cancelled = false;
    const offset = Math.max(0, Math.min(total, prior) - 250);
    const since = beginRequest();
    void api
      .getDatasetMore(projectId, String(offset))
      .then((page) => {
        if (cancelled || !page.dataset.photos.some((p) => p.id === current)) return;
        storeRead<Dataset>(
          qc,
          ['dataset', projectId],
          since,
          (old) => old && insertWindow(old, offset, page),
        );
      })
      .catch(() => {
        /* 배경 이어 받기도 같은 사진을 확인한다. */
      });
    return () => {
      cancelled = true;
    };
  }, [prior, current, total, api, projectId, qc]);

  // 번호 입력은 전체 목록 기준이다. 앞뒤 이동과 확인 뒤 이동은 필터를 유지한다.
  async function seek(n: number, direction = 0, skipIssues = false) {
    const request = ++token.current;
    let d = dataset;
    try {
      while (n >= 1 && n <= totalPhotos(d)) {
        let p = atNumber(d, n);
        if (!p) {
          const offset = Math.max(0, n - (direction < 0 ? 500 : direction ? 1 : 25));
          const since = beginRequest();
          const page = await api.getDatasetMore!(projectId, String(offset), direction ? 500 : 51);
          if (request !== token.current) return;
          const merged = storeRead<Dataset>(
            qc,
            ['dataset', projectId],
            since,
            (old) => old && insertWindow(old, offset, page),
          );
          // 읽는 동안 저장이 끝났으면 저장 전의 쪽이다. 그 쪽을 다시 읽는다.
          if (!merged && qc.getQueryData(['dataset', projectId])) continue;
          if (merged?.kind !== 'detection' && merged?.kind !== 'segmentation') return;
          d = merged;
          p = atNumber(d, n);
          if (!p) return say(strip.jumpChanged);
        }
        const reviewed =
          d.kind === 'detection' ? d.annotations[p.id]?.reviewed : d.masks[p.id]?.reviewed;
        if (!direction || ((!skipIssues || !p.inputIssue) && (!filtered || !reviewed))) {
          // 사진이 바뀌면 프로젝트·초안도 다시 읽는다. 같은 프로젝트 잠금을 기다리기 전에
          // 편집기가 곧 쓸 그림부터 요청한다. 오류 처리는 편집기가 맡는다.
          if (!direction && dataset.more && !p.inputIssue) {
            const image = new Image();
            image.fetchPriority = 'high';
            image.src = photoRenditions(p).base;
            await new Promise(requestAnimationFrame);
            if (request !== token.current) return;
          }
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

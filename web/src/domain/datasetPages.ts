import type {
  Dataset,
  DatasetPage,
  DetectionDataset,
  Photo,
  SegmentationDataset,
} from '../api/types';

/**
 * 검출·분할 편집기의 사진 목록을 쪽으로 이어 받는 계산.
 * 서버는 사진을 추가한 순서로 500장씩 준다. 편집기는 첫 쪽을 받으면 바로 열리고 나머지는 배경에서 받는다.
 * 목록을 다시 읽을 때(사전 박스 채택, 충돌 뒤 다시 읽기 등) 첫 쪽만 새로 오므로, 그 뒤의 사진은 직전 목록에서
 * 이어 붙여 두었다가 이어 받는 쪽으로 차례로 바꾼다. 그래서 보던 사진이 목록에서 잠시 사라지지 않는다.
 */

type Paged = DetectionDataset | SegmentationDataset;

const isPaged = (d: Dataset | undefined): d is Paged =>
  d?.kind === 'detection' || d?.kind === 'segmentation';

/**
 * 직전 목록(old)에서 새로 받은 앞쪽(head) 뒤에 이어 둘 사진. 앞쪽의 사진 중 직전 목록에서 가장 뒤에 있던 것보다
 * 뒤에 있던 사진만 남긴다. 앞쪽 범위 안에서 지워진 사진은 남기지 않는다.
 */
export function keepTail(old: readonly Photo[], head: readonly Photo[]): Photo[] {
  const ids = new Set(head.map((p) => p.id));
  let last = -1;
  old.forEach((p, i) => {
    if (ids.has(p.id)) last = i;
  });
  return old.filter((p, i) => i > last && !ids.has(p.id));
}

function withPhotos<T extends Paged>(
  base: T,
  photos: Photo[],
  extra: Partial<Pick<DetectionDataset, 'annotations'>> &
    Partial<Pick<SegmentationDataset, 'masks'>>,
  more: Paged['more'],
): T {
  const next = { ...base, photos, ...extra } as T;
  if (more) next.more = more;
  else delete next.more;
  return next;
}

/** 이어 받은 한 쪽을 지금의 목록에 붙인다. 같은 커서의 쪽을 두 번 붙이지 않는다(그대로 돌려준다). */
export function appendPage<T extends Dataset>(current: T, cursor: string, page: DatasetPage): T {
  if (!isPaged(current) || current.more?.cursor !== cursor || page.dataset.kind !== current.kind)
    return current;
  const fresh = current.photos.slice(0, current.more.fresh);
  const seen = new Set(fresh.map((p) => p.id));
  const head = [...fresh, ...page.dataset.photos.filter((p) => !seen.has(p.id))];
  const photos = page.next ? [...head, ...keepTail(current.photos, head)] : head;
  const more = page.next
    ? { cursor: page.next, total: current.more.total, fresh: head.length }
    : undefined;
  const merged =
    current.kind === 'detection'
      ? withPhotos(
          {
            ...current,
            readiness: (page.dataset as DetectionDataset).readiness ?? current.readiness,
          },
          photos,
          {
            annotations: {
              ...current.annotations,
              ...(page.dataset as DetectionDataset).annotations,
            },
          },
          more,
        )
      : withPhotos(
          { ...current, readiness: (page.dataset as SegmentationDataset).readiness },
          photos,
          { masks: { ...current.masks, ...(page.dataset as SegmentationDataset).masks } },
          more,
        );
  return merged as T;
}

/**
 * 목록을 다시 읽어 첫 쪽만 새로 왔을 때: 직전 목록의 뒤쪽 사진을 이어 둔다(이어 받기가 차례로 바꾼다).
 * 새 값이 쪽으로 나뉘지 않았거나 종류가 다르면 새 값을 그대로 쓴다.
 */
export function keepLoaded(old: Dataset | undefined, fresh: Dataset): Dataset {
  if (!isPaged(old) || !isPaged(fresh) || !fresh.more || old.kind !== fresh.kind) return fresh;
  const tail = keepTail(old.photos, fresh.photos);
  if (tail.length === 0) return fresh;
  const photos = [...fresh.photos, ...tail];
  const more = { ...fresh.more, fresh: fresh.photos.length };
  return fresh.kind === 'detection'
    ? withPhotos(
        fresh,
        photos,
        { annotations: { ...(old as DetectionDataset).annotations, ...fresh.annotations } },
        more,
      )
    : withPhotos(
        fresh,
        photos,
        { masks: { ...(old as SegmentationDataset).masks, ...fresh.masks } },
        more,
      );
}

/** 서버가 센 전체 사진 수 (이어 받는 중이면 아직 받지 않은 사진 포함) */
export const totalPhotos = (d: Paged): number => d.more?.total ?? d.photos.length;

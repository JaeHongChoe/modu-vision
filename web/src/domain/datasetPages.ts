import type {
  Dataset,
  DatasetPage,
  DetectionDataset,
  Photo,
  SegmentationDataset,
} from '../api/types';

/**
 * 검출·분할 편집기의 사진 목록을 쪽으로 이어 받는 계산.
 * 편집기는 서버의 파일 이름순 목록을 500장씩 받는다. 편집기는 첫 쪽을 받으면 바로 열리고 나머지는 배경에서 받는다.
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

// 저장 응답보다 늦게 도착한 쪽에 예전 박스나 마스크가 들어 있을 수 있다.
function mergeLabels<T extends { revision?: number }>(
  old: Record<string, T>,
  page: Record<string, T>,
) {
  const merged = { ...old };
  for (const [id, label] of Object.entries(page)) {
    if ((old[id]?.revision ?? -1) <= (label.revision ?? -1)) merged[id] = label;
  }
  return merged;
}

function withDuplicateCount<T extends Dataset>(dataset: T, page: DatasetPage): T {
  const count = page.dataset.duplicateCount;
  return count === undefined ? dataset : { ...dataset, duplicateCount: count };
}

/**
 * 이어 받은 한 쪽을 지금의 목록에 붙인다. 같은 커서의 쪽을 두 번 붙이지 않는다(그대로 돌려준다). latest가 거짓이면 쪽을 물은 뒤에
 * 저장이 있었으므로 쪽에 실려 온 전체 집계(readiness)는 쓰지 않는다.
 */
export function appendPage<T extends Dataset>(
  current: T,
  cursor: string,
  page: DatasetPage,
  latest = true,
): T {
  if (!isPaged(current) || current.more?.cursor !== cursor || page.dataset.kind !== current.kind)
    return current;
  const fresh = current.photos.slice(0, page.restarted ? 0 : current.more.fresh);
  const seen = new Set(fresh.map((p) => p.id));
  const head = [...fresh, ...page.dataset.photos.filter((p) => !seen.has(p.id))];
  // 앞에서 사진을 추가하거나 지우면 이어 받기 기준의 순번이 달라진다.
  if (
    !page.restarted &&
    cursor !== '0' &&
    page.total !== undefined &&
    (page.total !== current.more.total || (!page.next && head.length !== page.total))
  ) {
    return {
      ...withDuplicateCount(current, page),
      more: {
        cursor: '0',
        total: page.total,
        fresh: 0,
        previous: current.more.ahead ?? current.more.previous,
      },
    };
  }
  const prior = page.restarted
    ? current.photos.filter((p) => 'name:' + p.id !== cursor)
    : current.photos;
  const photos = page.next ? [...head, ...keepTail(prior, head)] : head;
  const more: Paged['more'] = page.next
    ? { cursor: page.next, total: page.total ?? current.more.total, fresh: head.length }
    : undefined;
  if (more) {
    if (page.restarted) {
      more.restarted = true;
      more.previous = current.more.ahead ?? current.more.previous;
    } else retainNumbers(current, photos, more);
  }
  const merged =
    current.kind === 'detection'
      ? withPhotos(
          {
            ...current,
            readiness:
              (latest && (page.dataset as DetectionDataset).readiness) || current.readiness,
          },
          photos,
          {
            annotations: mergeLabels(
              current.annotations,
              (page.dataset as DetectionDataset).annotations,
            ),
          },
          more,
        )
      : withPhotos(
          {
            ...current,
            readiness: latest ? (page.dataset as SegmentationDataset).readiness : current.readiness,
          },
          photos,
          { masks: mergeLabels(current.masks, (page.dataset as SegmentationDataset).masks) },
          more,
        );
  return withDuplicateCount(merged, page) as T;
}

/**
 * 목록을 다시 읽어 첫 쪽만 새로 왔을 때: 직전 목록의 뒤쪽 사진을 이어 둔다(이어 받기가 차례로 바꾼다).
 * 새 값이 쪽으로 나뉘지 않았거나 종류가 다르면 새 값을 그대로 쓴다.
 */
export function keepLoaded(old: Dataset | undefined, fresh: Dataset): Dataset {
  if (!isPaged(old) || !isPaged(fresh) || !fresh.more || old.kind !== fresh.kind) return fresh;
  // setQueryData로 붙인 쪽도 structuralSharing을 거친다. 새 첫 쪽만 합친다.
  if (fresh.more.restarted || fresh.more.fresh !== fresh.photos.length) return fresh;
  const tail = keepTail(old.photos, fresh.photos);
  if (tail.length === 0) return fresh;
  const photos = [...fresh.photos, ...tail];
  const more = { ...fresh.more, fresh: fresh.photos.length };
  retainNumbers(old, photos, more);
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

function retainNumbers(old: Paged, photos: Photo[], more: NonNullable<Paged['more']>) {
  if (!old.more) return;
  if (old.more.total !== more.total) {
    if (old.more.ahead) more.previous = old.more.ahead;
    return;
  }
  if (old.more.previous) more.previous = old.more.previous;
  if (!old.more.ahead) return;
  const ahead: Record<string, number> = {};
  for (const p of photos.slice(more.fresh)) {
    const n = old.more.ahead[p.id];
    if (n && n > more.fresh) ahead[p.id] = n;
  }
  if (Object.keys(ahead).length) more.ahead = ahead;
}

export function positionOf(d: Paged, i: number) {
  const id = d.photos[i]?.id;
  if (!id || !d.more || i < d.more.fresh) return i + 1;
  return d.more.ahead?.[id] ?? d.more.previous?.[id] ?? i + 1;
}

export const receivedCount = (d: Paged) =>
  d.more
    ? Math.min(d.more.total, d.more.fresh + Object.keys(d.more.ahead ?? {}).length)
    : d.photos.length;

export function atNumber(d: Paged, n: number) {
  if (!d.more || n <= d.more.fresh) return d.photos[n - 1];
  const ahead = d.more.ahead;
  if (!ahead) return undefined;
  // 미확인만으로 이동할 때 앞쪽 수만 장을 사진마다 다시 찾지 않는다.
  for (let i = d.more.fresh; i < d.photos.length; i++) {
    const p = d.photos[i];
    if (p && ahead[p.id] === n) return p;
  }
  return undefined;
}

/** 앞쪽과 겹치면 앞쪽을 한 번만 센다. 뒤에서 먼저 읽은 쪽이 이어 받기 커서를 바꾸지 않는다. */
export function insertWindow(current: Dataset, offset: number, page: DatasetPage): Dataset {
  if (!isPaged(current) || !current.more || current.kind !== page.dataset.kind) return current;
  const total = page.total ?? current.more.total;
  // 한 장을 빼고 한 장을 더하면 장수가 그대로여도 순번이 달라진다.
  const reset =
    current.more.total !== total ||
    page.dataset.photos.some(
      (p, i) => offset + i < current.more!.fresh && current.photos[offset + i]?.id !== p.id,
    );
  const fresh = reset ? 0 : current.more.fresh;
  const ahead: Record<string, number> = {};
  const photos = current.photos.slice(0, fresh);
  const seen = new Set(photos.map((p) => p.id));
  const tail = new Map<number, Photo>();
  current.photos.slice(fresh).forEach((p, i) => {
    const n = !reset && current.more?.ahead?.[p.id];
    if (n) {
      tail.set(n, p);
      ahead[p.id] = n;
    } else tail.set(fresh + i + 1, p);
  });
  page.dataset.photos.forEach((p, i) => {
    const n = offset + i + 1;
    if (n <= fresh || seen.has(p.id)) return;
    const old = tail.get(n);
    if (old) delete ahead[old.id];
    tail.set(n, p);
    ahead[p.id] = n;
  });
  for (const [n, p] of [...tail].sort(([a], [b]) => a - b)) {
    if (seen.has(p.id) || (ahead[p.id] && ahead[p.id] !== n)) continue;
    photos.push(p);
    seen.add(p.id);
  }
  const more = {
    cursor: reset ? '0' : current.more.cursor,
    fresh,
    total,
    ahead,
    previous: reset ? current.more.ahead : current.more.previous,
  };
  const merged =
    current.kind === 'detection'
      ? withPhotos(
          current,
          photos,
          {
            annotations: mergeLabels(
              current.annotations,
              (page.dataset as DetectionDataset).annotations,
            ),
          },
          more,
        )
      : withPhotos(
          current,
          photos,
          { masks: mergeLabels(current.masks, (page.dataset as SegmentationDataset).masks) },
          more,
        );
  return withDuplicateCount(merged, page);
}

import { useRef, useState } from 'react';
import type { Photo } from '../../api';
import {
  given,
  holdKeys,
  keyOf,
  nextToLabel,
  takenBack,
  viewOrder,
  type Given,
  type Kind,
} from '../../domain/labelWalk';

/** 한 번 연 크게 보기가 기억하는 것. 닫으면 버린다. */
interface Walk {
  bin: string;
  order: readonly string[];
  keys: readonly Kind[];
  /** 보기를 열었을 때 있던 종류의 수 */
  opened: number;
  /** 이 보기에서 이름표를 붙이거나 되돌린 사진의 마지막 모습. 칸에서 빠져도 보여 준다 */
  own: Map<string, { photo: Photo; bin: string }>;
}

/**
 * 크게 보기에서 이름표를 붙이며 오가는 길. 숫자 키의 뜻, 이전·다음의 순서, 되돌릴 이름표를 한곳에 둔다.
 * 규칙은 domain/labelWalk.ts에 있고 여기서는 그 결과를 들고 있기만 한다.
 */
export function useLabelWalk(
  bin: string | null,
  binIds: readonly string[],
  kinds: readonly Kind[],
  photoOf: (id: string) => Photo | undefined,
  binOf: ReadonlyMap<string, string>,
) {
  const walk = useRef<Walk | null>(null);
  const [history, setHistory] = useState<readonly Given[]>([]);
  if (bin === null) walk.current = null;
  else {
    const now =
      walk.current?.bin === bin
        ? walk.current
        : { bin, order: [], keys: [], opened: kinds.length, own: new Map() };
    now.order = viewOrder(now.order, binIds, new Set(now.own.keys()));
    now.keys = holdKeys(now.keys, kinds);
    walk.current = now;
  }
  const now = walk.current;
  if (!now && history.length) setHistory([]);

  /** 서버에서 읽은 사진. 읽은 목록에 없거나 이 보기에서 저장한 것보다 오래되었으면 저장한 모습 */
  const current = (id: string): Photo | undefined => {
    const read = photoOf(id);
    const mine = now?.own.get(id)?.photo;
    return mine && (!read || (read.revision ?? 0) < (mine.revision ?? 0)) ? mine : read;
  };
  const place = (id: string) => {
    const read = photoOf(id);
    const mine = now?.own.get(id);
    const newer = mine && (!read || (read.revision ?? 0) < (mine.photo.revision ?? 0));
    return newer ? mine.bin : (binOf.get(id) ?? mine?.bin);
  };
  const photos = (now?.order ?? []).map(current).filter((p): p is Photo => Boolean(p));
  const inBin = new Set(binIds);
  return {
    photos,
    /** 칸에서는 빠졌지만 이 보기에 남아 있는 사진 수 */
    stayed: photos.filter((p) => !inBin.has(p.id)).length,
    current,
    place,
    savedHere: (id: string) => {
      const own = now?.own.get(id);
      return own && own.bin === place(id) && own.photo.revision === current(id)?.revision;
    },
    keyOf: (id: string) => (now ? keyOf(now.keys, id) : null),
    /** 보기를 연 뒤에 생긴 종류 가운데 마지막 */
    newKind: now?.keys.slice(now.opened).at(-1) ?? null,
    /** 키의 순서대로 늘어놓은 종류 (보기를 연 뒤 없어진 종류도 자리를 지킨다) */
    keys: now?.keys ?? [],
    next: (from: string) =>
      now ? nextToLabel(now.order, from, new Set(history.map((g) => g.photo.id))) : null,
    last: history.at(-1) ?? null,
    lastOf: (id: string) => history.findLast((g) => g.photo.id === id) ?? null,
    /** 저장을 시작한 사진은 답보다 목록이 먼저 바뀌어도 제자리에 남긴다 */
    hold(photo: Photo, from: string) {
      walk.current?.own.set(photo.id, { photo, bin: from });
    },
    give(photo: Photo, from: string, to: string) {
      const entry = given(photo, from, to);
      const labelled: Photo = { ...photo, revision: entry.after };
      delete labelled.importedLabel;
      walk.current?.own.set(photo.id, { photo: labelled, bin: to });
      setHistory((h) => [...h, entry]);
    },
    takeBack(entry: Given, revision: number) {
      walk.current?.own.set(entry.photo.id, {
        photo: { ...entry.photo, revision },
        bin: entry.from,
      });
      setHistory((h) => takenBack(h, entry, revision));
    },
    forget: (entry: Given) => setHistory((h) => h.filter((g) => g !== entry)),
  };
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { useAccount } from '../TeamSession';
import type { MaskStroke } from '../../api/segmentation';
import {
  browserRecovery,
  recoveryKey,
  openingCopy,
  recoveryWriter,
  type MaskRecovery,
  type RecoveryStore,
} from '../../domain/maskRecovery';

/** 획을 놓은 뒤 이만큼 지나면 복구본을 남긴다 */
export const RECOVERY_DELAY_MS = 150;

/**
 * 마스크 편집기의 저장하지 않은 획 복구.
 * - 획이 있으면 잠시 뒤 이 사진의 복구본을 남기고, 획이 없어지면(되돌리기) 지운다.
 * - 사진을 열 때 복구본이 있으면 offer로 알린다. 고를 때까지(복원·버리기) 복구본을 덮어쓰지 않는다.
 * - 저장이 끝나면(saved) 지운다.
 */
export function useMaskRecovery({
  project,
  photo,
  revision,
  count,
  read,
  store = browserRecovery,
}: {
  project: string;
  photo: string | undefined;
  /** 지금 서버 마스크의 리비전 (획의 바탕) */
  revision: number | undefined;
  /** 저장하지 않은 획 수 */
  count: number;
  /** 저장하지 않은 획 (지금 값) */
  read: () => MaskStroke[];
  store?: RecoveryStore;
}) {
  const owner = useAccount()?.id;
  type Copy = MaskRecovery & { key: string; base: string };
  const [offer, setOffer] = useState<Copy | null>(null);
  const restored = useRef<Copy | null>(null);
  const [pass, recheck] = useState(0);
  const [checked, setChecked] = useState<string | null>(null);
  const [discarding, setDiscarding] = useState(false);
  const readRef = useRef(read);
  readRef.current = read;
  const base = photo ? recoveryKey(project, photo, owner) : null;
  // 같은 사진의 복구본을 다시 찾는 동안에는 되돌리기·다시 실행을 계속 받는다.
  // 다시 찾을 때마다 새 키를 쓰므로 먼저 그린 획의 복구본은 그대로 남는다.
  const checking = !base || checked !== base;
  const [key, setKey] = useState<string | null>(null);

  useEffect(() => {
    setOffer(null);
    restored.current = null;
    setChecked((last) => (last === base ? last : null));
    setKey(null);
    if (!base) return;
    // A restored foreign copy must not overwrite an older draft by this tab.
    setKey(base + '/' + recoveryWriter() + '/' + Date.now());
    let live = true;
    void openingCopy(store, base).then((v) => {
      if (!live) return;
      setOffer(v);
      setChecked(base);
    });
    return () => {
      live = false;
    };
  }, [base, store, pass]);

  const pendingOffer = offer !== null && offer.base === base;
  const write = useCallback(
    async (written: string, snapshot: MaskRecovery) => {
      const copy = restored.current;
      await store.put(written, snapshot);
      if (copy && (await store.get(written))?.at === snapshot.at) {
        await store.delete(copy.key, copy);
      }
    },
    [store],
  );
  const remove = useCallback(
    async (written: string) => {
      const copy = restored.current;
      restored.current = null;
      await store.delete(written);
      if (copy) await store.delete(copy.key, copy);
      if (copy) recheck((n) => n + 1);
    },
    [store],
  );
  const scheduled = useRef<ReturnType<typeof setTimeout> | undefined>();
  const previous = useRef({ key, count: 0, revision });
  useEffect(() => {
    const undone = previous.current.key === key && previous.current.count > 0 && count === 0;
    const changed = previous.current.revision !== revision;
    previous.current = { key, count, revision };
    if (!key || checking || pendingOffer || revision === undefined) return;
    // 마지막 획을 취소한 직후 다른 화면을 열어도 이전 복구본을 제안하지 않는다.
    if (undone && changed) return; // 새 판을 불러온 것은 사람이 획을 지운 동작이 아니다.
    if (undone) {
      void remove(key);
      return;
    }
    if (!count) return;
    scheduled.current = setTimeout(() => {
      const strokes = readRef.current();
      if (strokes.length > 0) void write(key, { strokes, revision, at: Date.now() });
    }, RECOVERY_DELAY_MS);
    return () => clearTimeout(scheduled.current);
  }, [key, checking, pendingOffer, count, revision, write, remove]);

  const discard = useCallback(async () => {
    if (!key || !offer || discarding) return false;
    setDiscarding(true);
    try {
      // 완료 표시 직후 새로 고쳐도 같은 획이 다시 나오지 않도록 트랜잭션을 기다린다.
      await store.delete(offer.key, offer);
      recheck((n) => n + 1);
      if (await store.get(offer.key)) return false;
      return true;
    } finally {
      setDiscarding(false);
    }
  }, [key, store, offer, discarding]);

  return {
    /** 화면을 옮길 때는 예약된 기록을 기다리지 않고, 지금 보이는 획이 남았는지 확인한다. */
    // 이 창이 앞서 보낸 그림을 서버에서 확인했으면 그 판 위에 복원한다.
    keep: async (confirmedRevision = revision) => {
      if (!key || checking || pendingOffer || confirmedRevision === undefined) return false;
      const strokes = readRef.current();
      if (!strokes.length) return false;
      clearTimeout(scheduled.current);
      const snapshot = { strokes, revision: confirmedRevision, at: Date.now() };
      await write(key, snapshot);
      const recorded = await store.get(key);
      return (
        readRef.current() === strokes &&
        recorded?.at === snapshot.at &&
        recorded.revision === confirmedRevision &&
        JSON.stringify(recorded.strokes) === JSON.stringify(strokes)
      );
    },
    // 충돌 직후 새 획이 이전 복구본을 덮기 전에 다시 묻는다.
    checkAgain: () => recheck((n) => n + 1),
    /** 이 사진에 남은 복구본 (고르기 전) */
    offer: pendingOffer ? offer : null,
    /** 복구본을 그린 뒤 서버 마스크가 바뀌었는가 */
    changed: pendingOffer && revision !== undefined && offer.revision !== revision,
    checking,
    discarding,
    /** 편집기에 획을 모두 올린 뒤에만 고르기를 끝낸다. */
    restored: () => {
      restored.current = offer;
      setOffer(null);
    },
    discard,
    /** 저장이 끝났다: 그 사진의 복구본을 지운다 (고르기 전인 복구본은 남긴다) */
    saved: (id: string) => {
      if (!key || offer || base !== recoveryKey(project, id, owner)) return;
      clearTimeout(scheduled.current);
      void remove(key);
    },
  };
}

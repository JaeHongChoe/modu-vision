import { useCallback, useEffect, useRef, useState } from 'react';
import { useAccount } from '../TeamSession';
import type { MaskStroke } from '../../api/segmentation';
import {
  browserRecovery,
  recoveryKey,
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
  const [offer, setOffer] = useState<(MaskRecovery & { key: string }) | null>(null);
  const [checking, setChecking] = useState(true);
  const [discarding, setDiscarding] = useState(false);
  const readRef = useRef(read);
  readRef.current = read;
  const key = photo ? recoveryKey(project, photo, owner) : null;

  useEffect(() => {
    setOffer(null);
    if (!key || !photo) return;
    let live = true;
    setChecking(true);
    void store.get(key).then((v) => {
      if (!live) return;
      setOffer(v ? { ...v, key } : null);
      setChecking(false);
    });
    return () => {
      live = false;
    };
  }, [key, photo, store]);

  const pendingOffer = offer !== null && offer.key === key;
  const scheduled = useRef<ReturnType<typeof setTimeout> | undefined>();
  const previous = useRef({ key, count: 0 });
  useEffect(() => {
    const undone = previous.current.key === key && previous.current.count > 0 && count === 0;
    previous.current = { key, count };
    if (!key || checking || pendingOffer || revision === undefined) return;
    // 마지막 획을 취소한 직후 다른 화면을 열어도 이전 복구본을 제안하지 않는다.
    if (undone) {
      void store.delete(key);
      return;
    }
    if (!count) return;
    scheduled.current = setTimeout(() => {
      const strokes = readRef.current();
      if (strokes.length > 0) void store.put(key, { strokes, revision, at: Date.now() });
    }, RECOVERY_DELAY_MS);
    return () => clearTimeout(scheduled.current);
  }, [key, checking, pendingOffer, count, revision, store]);

  const discard = useCallback(async () => {
    if (!key || !offer || discarding) return false;
    setDiscarding(true);
    try {
      // 완료 표시 직후 새로 고쳐도 같은 획이 다시 나오지 않도록 트랜잭션을 기다린다.
      await store.delete(key);
      if (await store.get(key)) return false;
      setOffer((current) => (current === offer ? null : current));
      return true;
    } finally {
      setDiscarding(false);
    }
  }, [key, store, offer, discarding]);

  return {
    /** 화면을 옮길 때는 예약된 기록을 기다리지 않고, 지금 보이는 획이 남았는지 확인한다. */
    keep: async () => {
      if (!key || checking || pendingOffer || revision === undefined) return false;
      const strokes = readRef.current();
      if (!strokes.length) return false;
      clearTimeout(scheduled.current);
      const snapshot = { strokes, revision, at: Date.now() };
      await store.put(key, snapshot);
      const recorded = await store.get(key);
      return (
        readRef.current() === strokes &&
        recorded?.at === snapshot.at &&
        recorded.revision === revision &&
        JSON.stringify(recorded.strokes) === JSON.stringify(strokes)
      );
    },
    /** 이 사진에 남은 복구본 (고르기 전) */
    offer: pendingOffer ? offer : null,
    /** 복구본을 그린 뒤 서버 마스크가 바뀌었는가 */
    changed: pendingOffer && revision !== undefined && offer.revision !== revision,
    checking,
    discarding,
    /** 편집기에 획을 모두 올린 뒤에만 고르기를 끝낸다. */
    restored: () => setOffer(null),
    discard,
    /** 저장이 끝났다: 그 사진의 복구본을 지운다 (고르기 전인 복구본은 남긴다) */
    saved: (id: string) => {
      if (offer && offer.key === recoveryKey(project, id, owner)) return;
      clearTimeout(scheduled.current);
      void store.delete(recoveryKey(project, id, owner));
    },
  };
}

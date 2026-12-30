import { useCallback, useEffect, useRef, useState } from 'react';
import type { Annotation, Photo } from '../../api';
import { sameDrawing } from '../../domain/boxKinds';
import { restoreKept, type KeptBoxes } from '../../domain/boxKeep';
import { newestCopy, recoveryKey, recoveryStore, recoveryWriter } from '../../domain/maskRecovery';
import { useAccount } from '../TeamSession';

type Draft = KeptBoxes & { at: number; sent?: Annotation };
export type BoxCopy = Draft & { key: string; base: string };
const store = recoveryStore((v): v is Draft => {
  const d = v as Partial<Draft> | null;
  return (
    !!d &&
    Array.isArray(d.boxes) &&
    Array.isArray(d.stored) &&
    typeof d.at === 'number' &&
    typeof d.reviewed === 'boolean'
  );
});
const prefix = (project: string, id: string, owner?: string) =>
  'boxes/' + recoveryKey(project, id, owner);

/** Separate writers even when two tabs edit the same photo. A late success removes only its own copy. */
export function useBoxRecovery(project: string, owner?: string) {
  const [writer] = useState(() => recoveryWriter() + '/' + Date.now());
  const restored = useRef(new Map<string, BoxCopy>());
  const record = useCallback(
    (id: string, draft?: Omit<Draft, 'at'>) => {
      const key = prefix(project, id, owner) + '/' + writer;
      const copy = restored.current.get(id);
      if (!draft) {
        restored.current.delete(id);
        void store.delete(key);
        if (copy) void store.delete(copy.key, copy);
        return;
      }
      const value = { ...draft, at: Date.now() };
      void store.put(key, value).then(async () => {
        if (copy && (await store.get(key))?.at === value.at) await store.delete(copy.key, copy);
      });
    },
    [project, owner, writer],
  );
  return { record, restored };
}

export function useBoxOffer(
  project: string,
  photo: Photo | undefined,
  saved: Annotation | undefined,
  dirty: boolean,
) {
  const owner = useAccount()?.id;
  const base = photo && prefix(project, photo.id, owner);
  const [copy, setCopy] = useState<BoxCopy | null>(null);
  const [preview, setPreview] = useState<BoxCopy | null>(null);
  const [pass, check] = useState(0);
  const current = useRef({ saved, size: photo?.original });
  current.current = { saved, size: photo?.original };
  const revision = saved ? (saved.revision ?? 0) : null;
  useEffect(() => {
    setCopy(null);
    setPreview(null);
    const { saved: stored, size } = current.current;
    if (!base || dirty || !stored) return;
    let live = true;
    void newestCopy(store, base).then(async (v) => {
      if (!live || !v) return;
      if (sameDrawing(v, stored, size)) {
        await store.delete(v.key, v);
        if (live && !(await store.get(v.key))) check((n) => n + 1);
      } else setCopy(v);
    });
    return () => {
      live = false;
    };
  }, [base, dirty, revision, pass]);
  if (!copy || copy.base !== base || !saved || dirty) return null;
  const sameBase =
    copy.revision === (saved.revision ?? null) ||
    (copy.sent && sameDrawing(copy.sent, saved, photo?.original));
  const back = sameBase ? { ...copy, added: true } : restoreKept(copy, saved);
  return {
    copy,
    changed: !sameBase,
    canSave: back.added,
    boxes: preview === copy ? back.boxes : null,
    show: () => setPreview(copy),
    discard: async () => {
      await store.delete(copy.key, copy);
      check((n) => n + 1);
    },
  };
}

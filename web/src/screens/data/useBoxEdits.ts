import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  keys,
  useSaveAnnotation,
  type Annotation,
  type Box,
  type Dataset,
  type DetectionDataset,
  type Photo,
} from '../../api';
import { withoutDirection } from '../../domain/boxEdit';
import { emptyHistory, record, redo, undo, type History } from '../../domain/editHistory';
import { saveState as S } from '../../messages.editor';

/** 마지막 변경 뒤 이만큼 조용하면 저장한다 */
export const SAVE_DELAY_MS = 400;

export type SaveStatus =
  | { kind: 'idle' }
  | { kind: 'pending' }
  | { kind: 'saving' }
  | { kind: 'saved'; at: Date }
  | { kind: 'error'; photoId: string; file: string; message: string; code: string | null };

const sameBoxes = (a: readonly Box[], b: readonly Box[]) =>
  a.length === b.length && a.every((x, i) => JSON.stringify(x) === JSON.stringify(b[i]));

export const clockText = (d: Date) =>
  d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });

/**
 * 박스 편집기의 입력 모델. 편집은 화면 상태에 바로 반영하고, 저장은 마지막 변경 뒤 SAVE_DELAY_MS 또는 사진을 넘길 때
 * 한 번 보낸다. 저장 중에도 입력을 받고, 저장이 끝나면 그 사이의 변경을 이어 보낸다(사진마다 한 번에 한 요청, 서버의
 * 최신 리비전으로). 사진마다 되돌리기 이력(최대 50단계)이 있다.
 */
export function useBoxEdits({
  projectId,
  dataset,
  stripDirection,
}: {
  projectId: string;
  dataset: DetectionDataset;
  /** 방향 있음이 꺼진 프로젝트: 서버가 머리 방향을 받지 않으므로 빼고 보낸다(422 direction_disabled) */
  stripDirection: boolean;
}) {
  const qc = useQueryClient();
  const save = useSaveAnnotation(projectId);
  const [edits, setEdits] = useState<Record<string, Box[]>>({});
  const editsRef = useRef(edits);
  const histories = useRef(new Map<string, History<Box[]>>());
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const inflight = useRef(new Map<string, Promise<boolean>>());
  const [status, setStatus] = useState<SaveStatus>({ kind: 'idle' });
  const [, bump] = useReducer((n: number) => n + 1, 0);
  const datasetRef = useRef(dataset);
  datasetRef.current = dataset;
  const stripRef = useRef(stripDirection);
  stripRef.current = stripDirection;
  const mutateRef = useRef(save.mutateAsync);
  mutateRef.current = save.mutateAsync;

  const setLocal = useCallback((photoId: string, boxes: Box[] | undefined) => {
    const next = { ...editsRef.current };
    if (boxes) next[photoId] = boxes;
    else delete next[photoId];
    editsRef.current = next;
    setEdits(next);
  }, []);

  const latest = useCallback(
    (photoId: string): { photo: Photo | undefined; annotation: Annotation } => {
      const cached = qc.getQueryData<Dataset>(keys.dataset(projectId));
      const d = cached?.kind === 'detection' ? cached : datasetRef.current;
      return {
        photo: d.photos.find((p) => p.id === photoId),
        annotation: d.annotations[photoId] ?? { reviewed: false, boxes: [] },
      };
    },
    [qc, projectId],
  );

  const serverBoxes = (photoId: string) => dataset.annotations[photoId]?.boxes ?? [];

  const sendOnce = useCallback(
    async (photoId: string, boxes: Box[]): Promise<boolean> => {
      const { photo, annotation } = latest(photoId);
      if (!photo) {
        setLocal(photoId, undefined);
        return true;
      }
      setStatus({ kind: 'saving' });
      try {
        await mutateRef.current({
          photo,
          annotation: {
            ...annotation,
            reviewed: true,
            boxes: stripRef.current ? boxes.map(withoutDirection) : boxes,
          },
        });
        // 저장하는 동안 바뀌지 않았으면 서버의 값(같은 박스, 새 리비전)을 쓴다.
        if (editsRef.current[photoId] === boxes) setLocal(photoId, undefined);
        setStatus({ kind: 'saved', at: new Date() });
        return true;
      } catch (e) {
        const code = e instanceof ApiError ? e.code : null;
        // 다른 곳에서 먼저 고쳤다: 훅이 최신 박스를 다시 읽어 두었으므로 이 사진의 화면 변경과 이력은 버린다.
        if (code === 'revision_conflict') {
          setLocal(photoId, undefined);
          histories.current.delete(photoId);
        }
        setStatus({
          kind: 'error',
          photoId,
          file: photo.file,
          message: e instanceof Error ? e.message : String(e),
          code,
        });
        return false;
      }
    },
    [latest, setLocal],
  );

  /** 이 사진의 변경을 지금 보낸다. 남은 변경이 없으면(또는 모두 저장되면) true. */
  const flush = useCallback(
    async (photoId: string): Promise<boolean> => {
      const t = timers.current.get(photoId);
      if (t) clearTimeout(t);
      timers.current.delete(photoId);
      for (;;) {
        const running = inflight.current.get(photoId);
        if (running) {
          if (!(await running)) return false;
          continue;
        }
        const boxes = editsRef.current[photoId];
        if (!boxes) return true;
        const p = sendOnce(photoId, boxes);
        inflight.current.set(photoId, p);
        const ok = await p;
        inflight.current.delete(photoId);
        bump();
        if (!ok) return false;
      }
    },
    [sendOnce],
  );

  const schedule = useCallback(
    (photoId: string) => {
      const t = timers.current.get(photoId);
      if (t) clearTimeout(t);
      timers.current.set(
        photoId,
        setTimeout(() => void flush(photoId), SAVE_DELAY_MS),
      );
      setStatus((s) => (s.kind === 'saving' ? s : { kind: 'pending' }));
    },
    [flush],
  );

  const current = (photoId: string) => editsRef.current[photoId] ?? serverBoxes(photoId);

  /** 화면 상태를 바꾸고 저장을 예약한다. group이 같은 연속 동작(화살표 여러 번)은 되돌리기 한 단계다. */
  const change = (photoId: string, next: Box[], group?: string) => {
    const before = current(photoId);
    if (sameBoxes(before, next)) return;
    histories.current.set(
      photoId,
      record(histories.current.get(photoId) ?? emptyHistory<Box[]>(), before, group),
    );
    setLocal(photoId, next);
    schedule(photoId);
  };

  /** 박스가 그대로여도 확인한 사진으로 저장한다 (불량 없음: 박스 없는 사진을 확인) */
  const confirm = (photoId: string, next: Box[]) => {
    const before = current(photoId);
    if (!sameBoxes(before, next))
      histories.current.set(
        photoId,
        record(histories.current.get(photoId) ?? emptyHistory<Box[]>(), before),
      );
    setLocal(photoId, [...next]);
    return flush(photoId);
  };

  const step = (photoId: string, dir: 'undo' | 'redo'): boolean => {
    const h = histories.current.get(photoId);
    if (!h) return false;
    const res = (dir === 'undo' ? undo : redo)(h, current(photoId));
    if (!res) return false;
    histories.current.set(photoId, res.history);
    setLocal(photoId, res.value);
    schedule(photoId);
    return true;
  };

  // 떠나기 전에 남은 변경을 보낸다. 탭을 닫으려 하면 브라우저가 확인한다.
  const pending = Object.keys(edits).length > 0 || inflight.current.size > 0;
  useEffect(() => {
    if (!pending) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = S.leaveWarning;
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [pending]);
  useEffect(
    () => () => {
      for (const id of Object.keys(editsRef.current)) void flush(id);
    },
    [flush],
  );

  return {
    recordAccepted: (photoId: string, before: Box[]) => {
      histories.current.set(
        photoId,
        record(histories.current.get(photoId) ?? emptyHistory<Box[]>(), before),
      );
    },
    boxesOf: (photoId: string): Box[] => edits[photoId] ?? serverBoxes(photoId),
    change,
    confirm,
    undo: (photoId: string) => step(photoId, 'undo'),
    redo: (photoId: string) => step(photoId, 'redo'),
    canUndo: (photoId: string) => (histories.current.get(photoId)?.past.length ?? 0) > 0,
    canRedo: (photoId: string) => (histories.current.get(photoId)?.future.length ?? 0) > 0,
    flush,
    flushAll: async () => {
      const results = await Promise.all(Object.keys(editsRef.current).map((id) => flush(id)));
      return results.every(Boolean);
    },
    hasChanges: (photoId: string) => photoId in edits,
    pending,
    status,
    clearError: () => setStatus((s) => (s.kind === 'error' ? { kind: 'idle' } : s)),
  };
}

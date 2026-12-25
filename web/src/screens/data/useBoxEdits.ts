import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  keys,
  prelabelKeys,
  type PhotoPrelabel,
  useSaveAnnotation,
  type Annotation,
  type Box,
  type Dataset,
  type DetectionDataset,
} from '../../api';
import { withoutDirection } from '../../domain/boxEdit';
import { emptyHistory, record, redo, undo, type History } from '../../domain/editHistory';
import { detection as M } from '../../messages';
import { saveState as S } from '../../messages.editor';

/** 마지막 변경 뒤 이만큼 조용하면 저장한다 */
export const SAVE_DELAY_MS = 400;

// 마지막 박스를 삭제하거나 되돌린 상태와 직접 '불량 없음'으로 확인한 상태를 구분한다.
type BoxEdit = { boxes: Box[]; confirmedEmpty: boolean };

export type SaveStatus =
  | { kind: 'idle' }
  | { kind: 'pending' }
  | { kind: 'saving' }
  | { kind: 'saved'; at: Date; revision: number | undefined }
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
  const [edits, setEdits] = useState<Record<string, BoxEdit>>({});
  const editsRef = useRef(edits);
  const histories = useRef(new Map<string, History<Box[]>>());
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const inflight = useRef(new Map<string, Promise<boolean>>());
  // 저장할 때 다시 읽은 리비전을 쓰면 다른 사진의 충돌로 갱신된 뒤 남아 있던 편집이 남의 박스를 덮어쓴다.
  const bases = useRef(new Map<string, Annotation>());
  const historyRevisions = useRef(new Map<string, number | undefined>());
  const [states, setStates] = useState(() => new Map<string, SaveStatus>());
  const setStatus = useCallback((photoId: string, status: SaveStatus) => {
    setStates((previous) => {
      const next = new Map(previous);
      if (status.kind === 'idle') next.delete(photoId);
      else next.set(photoId, status);
      return next;
    });
  }, []);
  const [, bump] = useReducer((n: number) => n + 1, 0);
  const datasetRef = useRef(dataset);
  datasetRef.current = dataset;
  const stripRef = useRef(stripDirection);
  stripRef.current = stripDirection;
  const mutateRef = useRef(save.mutateAsync);
  mutateRef.current = save.mutateAsync;

  const setLocal = useCallback(
    (photoId: string, boxes: Box[] | undefined, confirmedEmpty = false) => {
      const next = { ...editsRef.current };
      if (boxes) {
        if (!bases.current.has(photoId))
          bases.current.set(
            photoId,
            datasetRef.current.annotations[photoId] ?? { reviewed: false, boxes: [] },
          );
        next[photoId] = { boxes, confirmedEmpty };
      } else {
        bases.current.delete(photoId);
        delete next[photoId];
      }
      editsRef.current = next;
      setEdits(next);
    },
    [],
  );

  const forget = useCallback(
    (photoId: string) => {
      setLocal(photoId, undefined);
      histories.current.delete(photoId);
      historyRevisions.current.delete(photoId);
    },
    [setLocal],
  );

  // 다른 사진의 충돌로 목록까지 새로 읽었다면 실패한 초안으로 새 박스를 가리지 않는다.
  useEffect(() => {
    for (const [photoId, base] of bases.current) {
      const revision = dataset.annotations[photoId]?.revision;
      if (
        base.revision === undefined ||
        revision === undefined ||
        revision <= base.revision ||
        inflight.current.has(photoId)
      )
        continue;
      const photo = dataset.photos.find((p) => p.id === photoId);
      if (!photo) continue;
      forget(photoId);
      setStatus(photoId, {
        kind: 'error',
        photoId,
        file: photo.file,
        message: M.conflict,
        code: 'revision_conflict',
      });
    }
  }, [dataset.annotations, dataset.photos, forget, setStatus]);

  const historyFor = (photoId: string) =>
    bases.current.has(photoId) ||
    historyRevisions.current.get(photoId) === dataset.annotations[photoId]?.revision
      ? histories.current.get(photoId)
      : undefined;

  const serverBoxes = (photoId: string) => dataset.annotations[photoId]?.boxes ?? [];

  const sendOnce = useCallback(
    async (photoId: string, edit: BoxEdit): Promise<boolean> => {
      const { boxes, confirmedEmpty } = edit;
      const cached = qc.getQueryData<Dataset>(keys.dataset(projectId));
      const data = cached?.kind === 'detection' ? cached : datasetRef.current;
      const photo = data.photos.find((p) => p.id === photoId);
      const annotation = bases.current.get(photoId);
      if (!photo) {
        setLocal(photoId, undefined);
        setStatus(photoId, { kind: 'idle' });
        return true;
      }
      setStatus(photoId, { kind: 'saving' });
      try {
        const { annotation: saved } = await mutateRef.current({
          photo,
          annotation: {
            ...annotation,
            // 사전 박스 사진은 박스를 옮겨도 검수 중이다. 확인은 제안 검수의 confirm만 맡는다.
            reviewed:
              (boxes.length > 0 || confirmedEmpty) &&
              !qc.getQueryData<PhotoPrelabel>(prelabelKeys.photo(projectId, photoId))?.batch,
            boxes: stripRef.current ? boxes.map(withoutDirection) : boxes,
          },
        });
        // 저장하는 동안 바뀌지 않았으면 서버의 값(같은 박스, 새 리비전)을 쓴다.
        if (editsRef.current[photoId] === edit) setLocal(photoId, undefined);
        else if (editsRef.current[photoId]) bases.current.set(photoId, saved);
        historyRevisions.current.set(photoId, saved.revision);
        setStatus(photoId, { kind: 'saved', at: new Date(), revision: saved.revision });
        return true;
      } catch (e) {
        const code = e instanceof ApiError ? e.code : null;
        // 충돌한 변경은 다시 보내지 않는다. 최신 박스까지 읽지 못했으면 다시 불러올 때까지 편집을 막는다.
        if (code === 'revision_conflict' || code === 'annotation_reload_failed') {
          forget(photoId);
        }
        setStatus(photoId, {
          kind: 'error',
          photoId,
          file: photo.file,
          message: e instanceof Error ? e.message : String(e),
          code,
        });
        return false;
      }
    },
    [setStatus, setLocal, projectId, qc, forget],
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
        const edit = editsRef.current[photoId];
        if (!edit) return true;
        const p = sendOnce(photoId, edit);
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
      if (!inflight.current.has(photoId)) setStatus(photoId, { kind: 'pending' });
    },
    [flush, setStatus],
  );

  const current = (photoId: string) => editsRef.current[photoId]?.boxes ?? serverBoxes(photoId);

  /** 화면 상태를 바꾸고 저장을 예약한다. group이 같은 연속 동작(화살표 여러 번)은 되돌리기 한 단계다. */
  const change = (photoId: string, next: Box[], group?: string) => {
    const before = current(photoId);
    if (sameBoxes(before, next)) return;
    histories.current.set(
      photoId,
      record(historyFor(photoId) ?? emptyHistory<Box[]>(), before, group),
    );
    setLocal(photoId, next);
    schedule(photoId);
  };

  /** 박스가 그대로여도 확인한 사진으로 저장한다 (불량 없음: 박스 없는 사진을 확인) */
  const confirm = (photoId: string, next: Box[]) => {
    const before = current(photoId);
    if (!sameBoxes(before, next))
      histories.current.set(photoId, record(historyFor(photoId) ?? emptyHistory<Box[]>(), before));
    setLocal(photoId, [...next], next.length === 0);
    return flush(photoId);
  };

  const step = (photoId: string, dir: 'undo' | 'redo'): boolean => {
    const h = historyFor(photoId);
    if (!h) return false;
    const res = (dir === 'undo' ? undo : redo)(h, current(photoId));
    if (!res) return false;
    histories.current.set(photoId, res.history);
    const refused = states.get(photoId);
    if (
      refused?.kind === 'error' &&
      refused.code === 'label_request_open' &&
      sameBoxes(res.value, serverBoxes(photoId))
    ) {
      // 요청이 열려 거절된 변경을 모두 되돌렸다. 저장된 박스와 같으므로 다시 보내지 않는다.
      setLocal(photoId, undefined);
      setStatus(photoId, { kind: 'idle' });
      return true;
    }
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

  const hasUnsaved = useCallback(() => Object.keys(editsRef.current).length > 0, []);
  const flushAll = useCallback(async () => {
    const results = await Promise.all(Object.keys(editsRef.current).map((id) => flush(id)));
    return results.every(Boolean) && !hasUnsaved();
  }, [flush, hasUnsaved]);

  return {
    recordAccepted: (photoId: string, before: Box[], revision: number) => {
      histories.current.set(photoId, record(historyFor(photoId) ?? emptyHistory<Box[]>(), before));
      historyRevisions.current.set(photoId, revision);
    },
    boxesOf: (photoId: string): Box[] => edits[photoId]?.boxes ?? serverBoxes(photoId),
    change,
    confirm,
    undo: (photoId: string) => step(photoId, 'undo'),
    redo: (photoId: string) => step(photoId, 'redo'),
    canUndo: (photoId: string) => (historyFor(photoId)?.past.length ?? 0) > 0,
    canRedo: (photoId: string) => (historyFor(photoId)?.future.length ?? 0) > 0,
    undoSteps: (photoId: string) => historyFor(photoId)?.past.length ?? 0,
    redoSteps: (photoId: string) => historyFor(photoId)?.future.length ?? 0,
    flush,
    flushAll,
    hasUnsaved,
    discardUnsaved: () => {
      for (const timer of timers.current.values()) clearTimeout(timer);
      timers.current.clear();
      bases.current.clear();
      editsRef.current = {};
      setEdits({});
    },
    hasChanges: (photoId: string) => photoId in edits,
    onlyEmpty: Object.values(edits).every((edit) => edit.confirmedEmpty),
    pending,
    statusFor: (photoId: string): SaveStatus => {
      const here = states.get(photoId);
      const errors = [...states.values()].filter((s) => s.kind === 'error');
      const failure =
        errors.find((e) => e.code === 'annotation_reload_failed') ??
        (here?.kind === 'error' ? here : undefined) ??
        errors.find((e) => e.code !== 'revision_conflict') ??
        errors[0];
      if (failure) return failure;
      if (
        !here ||
        (here.kind === 'saved' && here.revision !== dataset.annotations[photoId]?.revision)
      )
        return { kind: 'idle' };
      return here;
    },
    clearError: (id: string) => setStatus(id, { kind: 'idle' }),
  };
}

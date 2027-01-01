import { useBoxRecovery, type BoxCopy } from './useBoxRecovery';
import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  keys,
  prelabelKeys,
  resendLimit,
  type PhotoPrelabel,
  useApi,
  useFoundAnnotation,
  useReadPhotoInTime,
  useSaveAnnotation,
  type Annotation,
  type Box,
  type Dataset,
  type DetectionDataset,
  type Photo,
} from '../../api';
import { isUnknownOutcome } from '../../api/unknownOutcome';
import { withoutDirection } from '../../domain/boxEdit';
import { dropKept, keepBoxes, keptBoxes, restoreKept } from '../../domain/boxKeep';
import {
  followRename,
  goneKinds,
  KIND_GONE,
  likelyRename,
  renamedKinds,
  sameDrawing,
  sameExceptRenames,
} from '../../domain/boxKinds';
import { emptyHistory, record, redo, undo, type History } from '../../domain/editHistory';
import { reviewedAfter, reviewedToSend } from '../../domain/reviewedState';
import { detection as M } from '../../messages';
import { saveState as S } from '../../messages.editor';
import { labelEdit as L } from '../../messages.labeledit';
import { useAccount } from '../TeamSession';
import { siteText } from '../../domain/siteTime';

/** 마지막 변경 뒤 이만큼 조용하면 저장한다 */
export const SAVE_DELAY_MS = 400;

/** 사진 한 장의 박스와 확인 상태. 되돌리기 이력도 이 둘을 함께 남긴다. */
export type PhotoState = { boxes: Box[]; reviewed: boolean };
/**
 * 아직 저장하지 않은 상태. confirming은 확인을 누르기 전의 확인 상태다: 확인이 저장되기 전에 박스를 또 바꾸면
 * 그 변경까지 확인한 것으로 보지 않는다.
 */
type BoxEdit = PhotoState & { confirming?: boolean };
/** 답을 잃어 저장되었는지 모르는 요청 */
type Attempt = { edit: BoxEdit; sent: Annotation };

export type SaveStatus =
  | { kind: 'idle' }
  | { kind: 'pending' }
  | { kind: 'saving' }
  | { kind: 'saved'; at: Date; revision: number | undefined }
  | {
      kind: 'error';
      photoId: string;
      file: string;
      message: string;
      code: string | null;
      /** 저장하지 못한 것이 아니라, 저장되었는지 확인하지 못했다 */
      unconfirmed?: boolean;
      /** 나중에 보낸 저장이 거절된 까닭. 앞의 저장은 다시 읽어야 안다. 읽어서 서버에 없으면 이 말만 남는다. */
      refusal?: string;
      /** 앞의 저장이 서버에 있는지 다시 읽는 중이다 */
      checking?: boolean;
    };

const sameBoxes = (a: readonly Box[], b: readonly Box[]) =>
  a.length === b.length && a.every((x, i) => JSON.stringify(x) === JSON.stringify(b[i]));

/** 저장한 뒤의 읽기에 실패했다 */
const UNREAD = 'annotation_reload_failed';

export const clockText = (d: Date) => siteText(d).slice(11);

/**
 * 박스 편집기의 입력 모델. 편집은 화면 상태에 바로 반영하고, 저장은 마지막 변경 뒤 SAVE_DELAY_MS 또는 사진을 넘길 때
 * 한 번 보낸다. 저장 중에도 입력을 받고, 저장이 끝나면 그 사이의 변경을 이어 보낸다(사진마다 한 번에 한 요청, 서버의
 * 최신 리비전으로). 사진마다 되돌리기 이력(최대 50단계)이 있다.
 */
export function useBoxEdits({
  projectId,
  dataset,
  stripDirection,
  say,
}: {
  projectId: string;
  dataset: DetectionDataset;
  /** 방향 있음이 꺼진 프로젝트: 서버가 머리 방향을 받지 않으므로 빼고 보낸다(422 direction_disabled) */
  stripDirection: boolean;
  /** 화면 아래 한 줄 알림 */
  say: (message: string) => void;
}) {
  const api = useApi();
  const qc = useQueryClient();
  const owner = useAccount()?.id;
  const { record: recover, restored } = useBoxRecovery(projectId, owner);
  const save = useSaveAnnotation(projectId);
  const readPhoto = useReadPhotoInTime(projectId);
  const putFound = useFoundAnnotation(projectId);
  const [edits, setEdits] = useState<Record<string, BoxEdit>>({});
  const editsRef = useRef(edits);
  const histories = useRef(new Map<string, History<PhotoState>>());
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const inflight = useRef(new Map<string, Promise<boolean>>());
  // 저장할 때 다시 읽은 리비전을 쓰면 다른 사진의 충돌로 갱신된 뒤 남아 있던 편집이 남의 박스를 덮어쓴다.
  const bases = useRef(new Map<string, Annotation>());
  // 같은 리비전으로 보낸 것을 새것부터 모두 둔다. 마지막 것만 두면 앞서 저장된 내 박스가 남의 변경으로 보인다.
  const unanswered = useRef(new Map<string, Attempt[]>());
  const historyRevisions = useRef(new Map<string, number | undefined>());
  /** 사진마다의 저장 상태. 나중에 바뀐 것이 뒤에 있다. */
  const [states, setStates] = useState(() => new Map<string, SaveStatus>());
  const statesRef = useRef(states);
  const setStatus = useCallback((photoId: string, status: SaveStatus) => {
    const next = new Map(statesRef.current);
    next.delete(photoId);
    if (status.kind !== 'idle') next.set(photoId, status);
    statesRef.current = next;
    setStates(next);
  }, []);
  /** 저장하려던 변경 대신 다른 사람이 바꾼 박스가 화면에 나온 횟수 */
  const renewals = useRef(new Map<string, number>());
  const renewed = useCallback((photoId: string) => {
    renewals.current.set(photoId, (renewals.current.get(photoId) ?? 0) + 1);
  }, []);
  const [, bump] = useReducer((n: number) => n + 1, 0);
  const datasetRef = useRef(dataset);
  datasetRef.current = dataset;
  const stripRef = useRef(stripDirection);
  stripRef.current = stripDirection;
  const mutateRef = useRef(save.mutateAsync);
  mutateRef.current = save.mutateAsync;
  const sayRef = useRef(say);
  sayRef.current = say;
  /** 이름이 바뀐 것을 아는 종류와, 이름이 바뀐 것으로 보이는 종류 (옛 이름 → 새 이름) */
  const renames = useRef(new Map<string, string>());
  const guesses = useRef(new Map<string, string>());
  /** 종류가 없어 저장하지 못했고 이 브라우저에 남긴 사진 */
  const kept = useRef(new Set<string>());
  /**
   * 다른 사람이 바꾼 사진에서 저장된 박스를 고친 내용을 버렸다. 그 사진이 열려 있는 동안 화면이 말하고, 사람이 확인을
   * 누를 때까지 이 브라우저에도 적어 둔다. 저장할 변경은 아니다.
   */
  const lost = useRef(new Set<string>());

  /**
   * 서버에서 받은 이 사진의 박스와 확인 상태. 저장 응답은 다음 그리기 전에도 여기에 있다. 화면에도 이것을 쓴다: 저장이 끝나
   * 편집을 지운 그리기에서 `dataset`은 아직 저장 전의 목록일 수 있어, 그것을 그리면 방금 저장한 박스가 잠깐 사라지고 남이
   * 바꾼 것처럼 보인다.
   */
  const stored = useCallback(
    (photoId: string): Annotation => {
      const cached = qc.getQueryData<Dataset>(keys.dataset(projectId));
      const data = cached?.kind === 'detection' ? cached : datasetRef.current;
      return data.annotations[photoId] ?? { reviewed: false, boxes: [] };
    },
    [qc, projectId],
  );

  /**
   * 내 저장의 답이 다른 사람의 더 새로운 저장보다 늦게 왔다. 목록에는 새것이 남고, 화면은 내가 그린 박스를 그대로 둔다: 바뀌었다고
   * 말하기 전에 화면의 박스를 바꾸지 않는다 (R822). 목록이 그보다 더 새로워지면(than) 다른 새 저장처럼 목록을 따른다.
   */
  const held = useRef(new Map<string, { saved: Annotation; than: number | undefined }>());
  const behind = useCallback(
    (photoId: string) => {
      const own = held.current.get(photoId);
      return own !== undefined && own.than === stored(photoId).revision;
    },
    [stored],
  );
  /** 화면에 있는, 서버가 저장했다고 답한 박스 */
  const shown = useCallback(
    (photoId: string): Annotation =>
      behind(photoId) ? held.current.get(photoId)!.saved : stored(photoId),
    [behind, stored],
  );

  /** 이 사진의 박스를, 지금 바탕과 함께 이 브라우저에 남긴다 */
  const keep = useCallback(
    (photoId: string, { boxes, reviewed }: PhotoState): boolean => {
      const base = bases.current.get(photoId) ?? stored(photoId);
      const value = {
        boxes,
        reviewed,
        revision: base.revision ?? null,
        stored: base.boxes,
        lost: lost.current.has(photoId),
      };
      return keepBoxes(projectId, photoId, value, owner);
    },
    [stored, projectId, owner],
  );

  const setLocal = useCallback(
    (photoId: string, edit: BoxEdit | undefined) => {
      const next = { ...editsRef.current };
      if (edit) {
        if (!bases.current.has(photoId)) bases.current.set(photoId, shown(photoId));
        next[photoId] = edit;
        const base = bases.current.get(photoId)!;
        recover(photoId, {
          boxes: edit.boxes,
          reviewed: edit.confirming ?? edit.reviewed,
          stored: base.boxes,
          revision: base.revision ?? null,
          sent: unanswered.current.get(photoId)?.[0]?.sent,
        });
        // 남긴 박스는 이 변경 전의 것이다. 다시 남길 때까지 떠나기 전에 묻는다.
        kept.current.delete(photoId);
      } else {
        recover(photoId);
        unanswered.current.delete(photoId);
        bases.current.delete(photoId);
        delete next[photoId];
        // 사람이 아직 확인하지 않은 문장은, 남은 변경이 없어져도 서버의 박스와 함께 남긴다.
        if (lost.current.has(photoId)) keep(photoId, stored(photoId));
        else dropKept(projectId, photoId, owner);
        kept.current.delete(photoId);
      }
      editsRef.current = next;
      setEdits(next);
    },
    [stored, shown, keep, projectId, owner, recover],
  );

  /** 화면의 박스와 되돌리기 이력에서 종류의 이름을 바꾼다. 바꾼 박스 수를 돌려준다. */
  const mapKinds = useCallback(
    (photoId: string, to: (cls: string) => string, change?: Partial<BoxEdit>): number => {
      const edit = editsRef.current[photoId];
      const map = (boxes: Box[]) =>
        boxes.some((b) => to(b.cls) !== b.cls)
          ? boxes.map((b) => (to(b.cls) === b.cls ? b : { ...b, cls: to(b.cls) }))
          : boxes;
      const past = (states: PhotoState[]) => states.map((s) => ({ ...s, boxes: map(s.boxes) }));
      const h = histories.current.get(photoId);
      if (h) histories.current.set(photoId, { ...h, past: past(h.past), future: past(h.future) });
      if (!edit) return 0;
      const boxes = map(edit.boxes);
      if (boxes !== edit.boxes) setLocal(photoId, { ...edit, ...change, boxes });
      return edit.boxes.filter((b) => to(b.cls) !== b.cls).length;
    },
    [setLocal],
  );

  /** 종류를 다시 읽었다. 이름이 바뀐 것을 알면 저장하지 않은 박스도 새 이름으로 옮기고 한 줄로 알린다. */
  const learnKinds = useCallback(
    (before: DetectionDataset, after: DetectionDataset) => {
      if (before.classes.join('\u0001') === after.classes.join('\u0001')) return;
      const known = renamedKinds(before, after);
      for (const cls of before.classes) {
        const next = known.get(cls) ?? likelyRename(before.classes, after.classes, cls);
        if (next) (known.has(cls) ? renames : guesses).current.set(cls, next);
      }
      const to = (cls: string) =>
        after.classes.includes(cls) ? cls : followRename(renames.current, cls);
      for (const [cls, next] of known) {
        const moved = Object.keys(editsRef.current).reduce(
          (n, id) => n + mapKinds(id, (c) => (c === cls ? to(c) : c)),
          0,
        );
        if (moved) sayRef.current(L.kindRenamed(cls, next, moved));
      }
    },
    [mapKinds],
  );

  /** 다시 읽은 사진이 종류 이름만 바뀌었으면 저장하지 않은 박스를 그 위에 그대로 둔다. */
  const rebase = useCallback((photoId: string, fresh: Annotation | undefined): boolean => {
    const base = bases.current.get(photoId);
    if (
      !base ||
      !fresh ||
      !editsRef.current[photoId] ||
      base.reviewed !== fresh.reviewed ||
      base.boxes.every((b, i) => b.cls === fresh.boxes[i]?.cls) ||
      !sameExceptRenames(base.boxes, fresh.boxes, renames.current)
    )
      return false;
    bases.current.set(photoId, fresh);
    return true;
  }, []);

  /**
   * 다른 사람이 사진을 바꿨어도 종류가 없는 박스는 남긴다: 서버의 박스 위에 저장하지 못한 박스를 더한다. 더할 박스가
   * 없으면 false다: 보낼 것이 없으므로 다른 충돌처럼 알리고, 다른 사람의 확인도 그대로 둔다.
   */
  const carryOver = useCallback(
    (photoId: string, fresh: Annotation | undefined, classes: readonly string[]): boolean => {
      const edit = editsRef.current[photoId];
      if (!edit || !fresh || !goneKinds(edit.boxes, classes).length) return false;
      const stored = bases.current.get(photoId)?.boxes ?? [];
      const back = restoreKept({ boxes: edit.boxes, reviewed: false, revision: -1, stored }, fresh);
      if (!back.added) return false;
      if (back.lost) lost.current.add(photoId);
      held.current.delete(photoId);
      bases.current.set(photoId, fresh);
      setLocal(photoId, { boxes: back.boxes, reviewed: back.reviewed });
      histories.current.delete(photoId);
      renewed(photoId);
      return true;
    },
    [setLocal, renewed],
  );

  const forget = useCallback(
    (photoId: string) => {
      held.current.delete(photoId);
      setLocal(photoId, undefined);
      histories.current.delete(photoId);
      historyRevisions.current.delete(photoId);
    },
    [setLocal],
  );

  const acknowledge = useCallback(
    (id: string, edit: BoxEdit, saved: Annotation) => {
      unanswered.current.delete(id);
      const now = stored(id);
      // 저장된 뒤 다른 사람이 바꿨다. 지금 서버에 있는 것이 아니므로 확인한 사진으로 보이지 않는다.
      if ((now.revision ?? 0) > (saved.revision ?? Infinity) && !sameBoxes(now.boxes, saved.boxes))
        held.current.set(id, { saved: { ...saved, reviewed: false }, than: now.revision });
      else held.current.delete(id);
      if (editsRef.current[id] === edit) setLocal(id, undefined);
      else if (editsRef.current[id]) bases.current.set(id, saved);
      historyRevisions.current.set(id, saved.revision);
      setStatus(id, { kind: 'saved', at: new Date(), revision: saved.revision });
    },
    [stored, setLocal, setStatus],
  );

  /** 답을 잃은 저장 가운데 서버의 박스와 같은 것 */
  const arrived = useCallback(
    (photoId: string, fresh: Annotation, size: Photo['original']): Attempt | undefined =>
      unanswered.current
        .get(photoId)
        ?.find(({ sent }) => sameDrawing(sent, fresh, size, renames.current)),
    [],
  );

  // 다른 사진의 충돌로 목록까지 새로 읽었다면 실패한 초안으로 새 박스를 가리지 않는다.
  const lastRead = useRef(dataset);
  const flushRef = useRef<(photoId: string) => Promise<boolean>>(async () => false);
  useEffect(() => {
    learnKinds(lastRead.current, dataset);
    lastRead.current = dataset;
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
      const fresh = dataset.annotations[photoId];
      const asked = Boolean(unanswered.current.get(photoId)?.length);
      const found = fresh && arrived(photoId, fresh, photo.original);
      if (found) {
        acknowledge(photoId, found.edit, fresh);
        void flushRef.current(photoId);
        continue;
      }
      if (rebase(photoId, fresh) || carryOver(photoId, fresh, dataset.classes)) {
        void flushRef.current(photoId);
        continue;
      }
      forget(photoId);
      renewed(photoId);
      // 충돌 안내에서 사람이 다시 불러오기를 눌러 이미 확인한 오류는 되살리지 않는다.
      if (asked && !statesRef.current.has(photoId)) continue;
      setStatus(photoId, {
        kind: 'error',
        photoId,
        file: photo.file,
        message: M.conflict,
        code: 'revision_conflict',
      });
    }
  }, [dataset, arrived, acknowledge, forget, renewed, setStatus, learnKinds, rebase, carryOver]);

  const historyFor = (photoId: string) =>
    bases.current.has(photoId) || historyRevisions.current.get(photoId) === shown(photoId).revision
      ? histories.current.get(photoId)
      : undefined;

  const serverBoxes = (photoId: string) => shown(photoId).boxes;

  /**
   * 기다림이 끝난 뒤에 온 답. 답을 잃은 저장이 그대로 저장되어 있을 때만 그 사진의 박스를 목록에 넣고, 목록이 바뀐 것을
   * 본 위의 효과가 저장됨으로 맺는다. 그 밖에는 아무것도 바꾸지 않는다: 다른 사진의 더 새로운 저장을 덮을 수 있고,
   * 다시 보내는 중이면 그 답이 정한다.
   */
  const readLate = useCallback(
    (photoId: string, latest: Dataset) => {
      const base = bases.current.get(photoId);
      if (latest.kind !== 'detection' || !base || inflight.current.has(photoId)) return;
      const fresh = latest.annotations[photoId];
      const size = latest.photos.find((p) => p.id === photoId)?.original;
      if (fresh && (fresh.revision ?? 0) > (base.revision ?? 0) && arrived(photoId, fresh, size))
        void putFound(photoId, fresh);
    },
    [arrived, putFound],
  );

  const sendOnce = useCallback(
    async (photoId: string, edit: BoxEdit): Promise<boolean> => {
      const { boxes, reviewed } = edit;
      const cached = qc.getQueryData<Dataset>(keys.dataset(projectId));
      const data = cached?.kind === 'detection' ? cached : datasetRef.current;
      const photo = data.photos.find((p) => p.id === photoId);
      const annotation = bases.current.get(photoId);
      if (!photo) {
        lost.current.delete(photoId);
        setLocal(photoId, undefined);
        setStatus(photoId, { kind: 'idle' });
        return true;
      }
      /** 종류가 없는 박스가 있으면 보내지 않고 이 브라우저에 남긴다. 화면이 종류를 묻는다. */
      const askKind = (now: BoxEdit, classes: readonly string[]): boolean => {
        const gone = goneKinds(now.boxes, classes);
        if (!gone.length) return false;
        if (keep(photoId, { boxes: now.boxes, reviewed: now.confirming ?? now.reviewed })) {
          kept.current.add(photoId);
          recover(photoId);
        } else kept.current.delete(photoId);
        setStatus(photoId, {
          kind: 'error',
          photoId,
          file: photo.file,
          message: L.kindGone(gone),
          code: KIND_GONE,
        });
        return true;
      };
      if (askKind(edit, data.classes)) return false;
      setStatus(photoId, { kind: 'saving' });
      const sent = {
        ...annotation,
        reviewed: reviewedToSend(
          reviewed,
          Boolean(qc.getQueryData<PhotoPrelabel>(prelabelKeys.photo(projectId, photoId))?.batch),
        ),
        boxes: stripRef.current ? boxes.map(withoutDirection) : boxes,
      };
      const prior = unanswered.current.get(photoId) ?? [];
      const attempts = [{ edit, sent }, ...prior];
      // 앞의 저장이 답을 잃었으면 다시 보낸 것이다. 처음 저장처럼 끝없이 기다리지 않는다.
      const until = prior.length ? resendLimit() : undefined;
      unanswered.current.set(photoId, attempts);
      const onLate = (latest: Dataset) => readLate(photoId, latest);
      recover(photoId, {
        boxes,
        reviewed: sent.reviewed,
        stored: annotation?.boxes ?? [],
        revision: annotation?.revision ?? null,
        sent,
      });
      try {
        const { annotation: saved } = await mutateRef.current({
          photo,
          annotation: sent,
          onLate,
          until,
        });
        acknowledge(photoId, edit, saved);
        return true;
      } catch (e) {
        let code = e instanceof ApiError ? e.code : null;
        let message = e instanceof Error ? e.message : String(e);
        const unknown = isUnknownOutcome(e);
        let unconfirmed = code === UNREAD && prior.length > 0;
        if (code === UNREAD && !unconfirmed) message = M.refusedReload;
        // 거절된 요청은 저장되지 않았다. 그 앞에 답을 잃은 것은 아직 모른다.
        if (code === 'revision_conflict') unanswered.current.delete(photoId);
        else if (!unknown) unanswered.current.set(photoId, prior);
        if (unknown || code === 'revision_conflict') {
          const found = !unknown || (await readPhoto(photoId, onLate, until));
          const fresh = stored(photoId);
          // 읽지 못했어도, 기다리는 동안 앞서 보낸 저장의 늦은 답이 목록에 들어왔을 수 있다.
          const newer = (fresh.revision ?? 0) > (annotation?.revision ?? 0);
          if (found || newer) {
            if (newer) {
              const after = qc.getQueryData<Dataset>(keys.dataset(projectId));
              if (after?.kind === 'detection') learnKinds(data, after);
              for (const attempt of attempts) {
                if (sameDrawing(attempt.sent, fresh, photo.original, renames.current)) {
                  acknowledge(photoId, attempt.edit, fresh);
                  return true;
                }
              }
              code = 'revision_conflict';
              message = M.conflict;
            }
          } else {
            message = S.unknown;
            unconfirmed = true;
          }
        }
        // 거절은 이번에 보낸 것의 일이다. 그 앞에 답을 잃은 저장이 있으면 다시 읽어야 안다.
        let refusal: string | undefined;
        if (!unknown && prior.length && code !== 'revision_conflict' && code !== UNREAD) {
          const found = await readPhoto(photoId, onLate, until);
          const fresh = stored(photoId);
          if ((fresh.revision ?? 0) > (annotation?.revision ?? 0)) {
            const after = qc.getQueryData<Dataset>(keys.dataset(projectId));
            if (after?.kind === 'detection') learnKinds(data, after);
            const same = arrived(photoId, fresh, photo.original);
            if (same) {
              acknowledge(photoId, same.edit, fresh);
              // 거절된 것이 더 있으면 flush가 저장된 것 위에 다시 보내고, 그 답이 정한다.
              return true;
            }
            code = 'revision_conflict';
            message = M.conflict;
          } else if (!found) {
            refusal = message;
            message = S.refusedUnknown(refusal);
            unconfirmed = true;
          }
        }
        // 서버가 종류를 거절했거나 사진이 바뀌었다: 종류를 다시 읽어, 이름만 바뀌었으면 박스를 두고 새 이름으로 다시 보낸다.
        if (refusal === undefined && (code === 'invalid_box' || code === 'revision_conflict')) {
          if (code === 'invalid_box') await readPhoto(photoId, onLate, until);
          const after = qc.getQueryData<Dataset>(keys.dataset(projectId));
          if (after?.kind === 'detection') {
            learnKinds(data, after);
            const fresh = after.annotations[photoId];
            if (
              (code === 'invalid_box' && fresh?.revision === annotation?.revision) ||
              rebase(photoId, fresh)
            ) {
              const now = editsRef.current[photoId];
              if (now && askKind(now, after.classes)) return false;
              // 이름만 바뀌었다: 남은 변경으로 보고 flush가 이어서 보낸다.
              if (now && (now !== edit || code === 'revision_conflict')) return true;
            } else if (carryOver(photoId, fresh, after.classes)) return true;
            else if (goneKinds(editsRef.current[photoId]?.boxes ?? [], after.classes).length) {
              code = 'revision_conflict';
              message = M.conflict;
            }
          }
        }
        // 충돌한 변경은 다시 보내지 않는다. 최신 박스까지 읽지 못했으면 다시 불러올 때까지 편집을 막는다.
        if (code === 'revision_conflict') {
          forget(photoId);
        }
        if (code === 'revision_conflict') renewed(photoId);
        setStatus(photoId, {
          kind: 'error',
          photoId,
          file: photo.file,
          message,
          code,
          ...(unconfirmed ? { unconfirmed } : {}),
          ...(refusal === undefined ? {} : { refusal }),
        });
        return false;
      }
    },
    [
      recover,
      acknowledge,
      readPhoto,
      readLate,
      stored,
      setStatus,
      setLocal,
      keep,
      projectId,
      qc,
      forget,
      renewed,
      learnKinds,
      rebase,
      carryOver,
      arrived,
    ],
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

  flushRef.current = flush;

  /** 답을 잃은 앞의 저장이 서버에 있는지 다시 읽는다. 아무것도 보내지 않는다. */
  const settle = async (photoId: string) => {
    const was = statesRef.current.get(photoId);
    if (was?.kind !== 'error' || !was.unconfirmed || was.checking) return;
    const checking = { ...was, checking: true };
    setStatus(photoId, checking);
    const from = bases.current.get(photoId)?.revision ?? 0;
    const found = await readPhoto(photoId, (latest) => readLate(photoId, latest));
    // 읽는 동안 사람이 더 고쳤으면 그 저장이 정한다. 읽은 목록에 새 박스가 있으면 위의 효과가 먼저 맺었을 수 있다.
    if (statesRef.current.get(photoId) !== checking) return;
    const fresh = stored(photoId);
    if ((fresh.revision ?? 0) > from) {
      const size = datasetRef.current.photos.find((p) => p.id === photoId)?.original;
      const same = arrived(photoId, fresh, size);
      if (same) {
        acknowledge(photoId, same.edit, fresh);
        void flush(photoId);
        return;
      }
      forget(photoId);
      renewed(photoId);
      setStatus(photoId, {
        kind: 'error',
        photoId,
        file: was.file,
        message: M.conflict,
        code: 'revision_conflict',
      });
    } else if (!found) setStatus(photoId, was);
    // 서버의 박스가 그대로다: 앞의 저장도 되지 않았다. 거절된 까닭만 남는다.
    else {
      const { file, code, message, refusal } = was;
      setStatus(photoId, { kind: 'error', photoId, file, code, message: refusal ?? message });
    }
  };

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

  // 지난번에 종류가 없어 저장하지 못한 박스를 그 사진에 다시 놓는다 (사진 목록은 나누어 올 수 있다).
  const waiting = useRef<ReturnType<typeof keptBoxes>>();
  useEffect(() => {
    waiting.current ??= keptBoxes(projectId, owner);
    for (const [photoId, value] of [...waiting.current]) {
      if (!dataset.photos.some((p) => p.id === photoId)) continue;
      waiting.current.delete(photoId);
      if (editsRef.current[photoId]) continue;
      const back = restoreKept(value, stored(photoId));
      if (back.lost) lost.current.add(photoId);
      if (sameBoxes(back.boxes, stored(photoId).boxes)) {
        setLocal(photoId, undefined);
        continue;
      }
      setLocal(photoId, { boxes: back.boxes, reviewed: back.reviewed });
      if (back.lost) keep(photoId, back);
      schedule(photoId);
    }
  }, [dataset.photos, projectId, owner, setLocal, keep, stored, schedule]);

  // 사진 목록을 다 받았는데 남긴 박스의 사진이 없으면 서버에 다시 묻고, 정말 없으면 그 박스를 지운다. 화면의 목록은
  // 전에 받은 것일 수 있어 그것만 보고 지우지 않는다.
  const askedGone = useRef(false);
  useEffect(() => {
    const missing = [...(waiting.current?.keys() ?? [])];
    if (dataset.more || !missing.length || askedGone.current) return;
    askedGone.current = true;
    void api
      .getDataset(projectId, missing[0])
      .then((now) => {
        if (now.kind !== 'detection' || now.more) return;
        const there = new Set(now.photos.map((p) => p.id));
        for (const photoId of missing)
          if (!there.has(photoId)) {
            waiting.current?.delete(photoId);
            dropKept(projectId, photoId, owner);
          }
      })
      .catch(() => undefined); // 읽지 못했으면 다음에 열 때 다시 묻는다
  }, [api, dataset.photos, dataset.more, projectId, owner]);

  /** 지금 화면의 박스와, 다음 편집이 이어받을 확인 상태 */
  const current = (photoId: string): PhotoState => {
    const edit = editsRef.current[photoId];
    const { boxes, reviewed } = edit ?? shown(photoId);
    return { boxes, reviewed: edit?.confirming ?? reviewed };
  };
  const remember = (photoId: string, before: PhotoState, group?: string) =>
    histories.current.set(
      photoId,
      record(historyFor(photoId) ?? emptyHistory<PhotoState>(), before, group),
    );

  /** 화면 상태를 바꾸고 저장을 예약한다. group이 같은 연속 동작(화살표 여러 번)은 되돌리기 한 단계다. */
  const change = (photoId: string, next: Box[], group?: string) => {
    const before = current(photoId);
    if (sameBoxes(before.boxes, next)) return;
    remember(photoId, before, group);
    setLocal(photoId, {
      boxes: next,
      reviewed: reviewedAfter(before.reviewed, { kind: 'edit', marks: next.length }),
    });
    schedule(photoId);
  };

  /**
   * 사람이 이 사진을 확인했다: `사진 확인 완료`는 지금 박스 그대로('boxes'), `불량 없음`은 박스 없이('none').
   * 화면의 박스가 부른 쪽의 뜻과 다르면 아무것도 하지 않는다.
   */
  const confirm = (photoId: string, as: 'boxes' | 'none'): Promise<boolean> => {
    const { boxes, reviewed } = current(photoId);
    if (boxes.length > 0 !== (as === 'boxes')) return Promise.resolve(false);
    setLocal(photoId, {
      boxes,
      reviewed: reviewedAfter(reviewed, { kind: 'confirm' }),
      confirming: reviewed,
    });
    return flush(photoId);
  };

  const step = (photoId: string, dir: 'undo' | 'redo'): boolean => {
    const h = historyFor(photoId);
    if (!h) return false;
    const now = current(photoId);
    const res = (dir === 'undo' ? undo : redo)(h, now);
    if (!res) return false;
    histories.current.set(photoId, res.history);
    const refused = states.get(photoId);
    if (
      refused?.kind === 'error' &&
      !refused.unconfirmed &&
      refused.code === 'label_request_open' &&
      sameBoxes(res.value.boxes, serverBoxes(photoId))
    ) {
      // 요청이 열려 거절된 변경을 모두 되돌렸다. 저장된 박스와 같으므로 다시 보내지 않는다.
      setLocal(photoId, undefined);
      setStatus(photoId, { kind: 'idle' });
      return true;
    }
    setLocal(photoId, {
      boxes: res.value.boxes,
      reviewed: reviewedAfter(now.reviewed, { kind: 'restore', reviewed: res.value.reviewed }),
    });
    schedule(photoId);
    return true;
  };

  // 떠나기 전에 남은 변경을 보낸다. 탭을 닫으려 하면 브라우저가 확인한다.
  const pending = Object.keys(edits).length > 0 || inflight.current.size > 0;
  useEffect(() => {
    if (!pending) return;
    // 이 브라우저에 남긴 박스는 창을 닫아도 남는다.
    if (Object.keys(edits).every((id) => kept.current.has(id)) && inflight.current.size === 0)
      return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = S.leaveWarning;
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  });
  useEffect(
    () => () => {
      for (const id of Object.keys(editsRef.current)) void flush(id);
    },
    [flush],
  );

  const hasUnsaved = useCallback(() => Object.keys(editsRef.current).length > 0, []);
  const flushAll = useCallback(async () => {
    const results = await Promise.all(
      Object.keys(editsRef.current).map((id) => {
        const state = statesRef.current.get(id);
        // 충돌한 판을 읽기 전에는 이동으로 같은 저장을 다시 보내지 않는다.
        return state?.kind === 'error' && state.code === UNREAD ? false : flush(id);
      }),
    );
    return results.every(Boolean) && !hasUnsaved();
  }, [flush, hasUnsaved]);

  return {
    restore: (photoId: string, boxes: Box[], copy: BoxCopy) => {
      restored.current.set(photoId, copy);
      remember(photoId, current(photoId));
      setLocal(photoId, { boxes, reviewed: false });
      void flush(photoId);
    },
    recordAccepted: (photoId: string, before: PhotoState, revision: number) => {
      remember(photoId, before);
      historyRevisions.current.set(photoId, revision);
    },
    ownBoxes: (photoId: string) =>
      Boolean(edits[photoId]) ||
      (historyRevisions.current.has(photoId) &&
        historyRevisions.current.get(photoId) === shown(photoId).revision),
    boxesOf: (photoId: string): Box[] => edits[photoId]?.boxes ?? serverBoxes(photoId),
    /** 화면의 박스가 나온 서버의 리비전 */
    revisionOf: (photoId: string) => shown(photoId).revision,
    /** 화면의 박스는 내가 저장한 것이고, 서버에는 다른 사람이 그 뒤에 바꾼 박스가 있다 */
    behind,
    /** 서버의 박스를 화면에 보인다. 부른 쪽이 바뀌었다고 말한다. */
    showStored: (photoId: string) => {
      if (held.current.delete(photoId)) bump();
    },
    /** 화면의 박스에 대한 확인 상태. 저장하지 못한 확인은 아직 확인이 아니다. */
    reviewedOf: (photoId: string): boolean => {
      const edit = edits[photoId];
      return edit ? (edit.confirming ?? edit.reviewed) : shown(photoId).reviewed;
    },
    /** 지금 화면의 확인 상태 (방금 부른 change·undo까지 반영한다) */
    reviewedNow: (photoId: string) => current(photoId).reviewed,
    /** 사람이 없어진 종류의 박스에 종류를 정했다. 되돌려도 없어진 이름으로 돌아가지 않는다. */
    replaceKind: (photoId: string, from: string, to: string) => {
      const edit = editsRef.current[photoId];
      if (!edit) return;
      mapKinds(photoId, (c) => (c === from ? to : c), {
        // 확인을 누른 뒤 종류를 새로 정했으면 그 박스를 보고 다시 확인해야 한다.
        reviewed: edit.confirming ?? edit.reviewed,
        confirming: undefined,
      });
      schedule(photoId);
    },
    /** 이 사진에서 저장된 박스를 고친 내용을 버렸고, 사람이 아직 확인을 누르지 않았다 */
    lostIn: (photoId: string) => lost.current.has(photoId),
    /** 사람이 그 문장의 확인을 눌렀다. 남긴 박스가 있으면 박스만 남긴다. */
    seenLost: (photoId: string) => {
      lost.current.delete(photoId);
      const value = keptBoxes(projectId, owner).get(photoId);
      // 이 창에 변경이 없어도, 같은 사진을 연 다른 창이 종류를 정하지 못해 남긴 박스일 수 있다.
      if (value && !sameBoxes(value.boxes, value.stored))
        keepBoxes(projectId, photoId, { ...value, lost: false }, owner);
      else dropKept(projectId, photoId, owner);
      bump();
    },
    /** 이름이 바뀐 것으로 보이는 종류의 새 이름 */
    likelyKind: (cls: string) => guesses.current.get(cls) ?? null,
    /** 저장하지 못한 변경이 모두 이 브라우저에 남아 있다 (떠나도 잃지 않는다) */
    allKept: () => Object.keys(editsRef.current).every((id) => kept.current.has(id)),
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
      // 이 브라우저에 남긴 박스는 버리지 않는다. 사진을 다시 열면 이어서 종류를 정한다.
      for (const id of Object.keys(editsRef.current)) recover(id);
      bases.current.clear();
      editsRef.current = {};
      setEdits({});
    },
    hasChanges: (photoId: string) => photoId in edits,
    onlyEmpty: Object.values(edits).every((edit) => edit.reviewed && !edit.boxes.length),
    /** 저장되었는지 확인하지 못한 변경이 있다. 저장하지 못했다고 말하지 않는다. */
    unconfirmed: Object.keys(edits).some((id) => {
      const s = states.get(id);
      return s?.kind === 'error' && Boolean(s.unconfirmed);
    }),
    /** 그 가운데 확인하는 단추가 `다시 저장`이 아니라 `다시 불러오기`인 것이 있다 */
    unread: Object.keys(edits).some((id) => {
      const s = states.get(id);
      return (
        s?.kind === 'error' && (s.refusal !== undefined || (s.code === UNREAD && !!s.unconfirmed))
      );
    }),
    settle,
    pending,
    statusFor: (photoId: string): SaveStatus => {
      const here = states.get(photoId);
      // 나중에 난 오류가 먼저다: 앞 사진의 오류가 남아 있어도 방금 거절된 사진을 곧바로 말한다.
      const errors = [...states.values()].filter((s) => s.kind === 'error').reverse();
      const failure =
        errors.find((e) => e.code === 'annotation_reload_failed') ??
        (here?.kind === 'error' ? here : undefined) ??
        errors.find((e) => e.code !== 'revision_conflict') ??
        errors[0];
      if (failure) return failure;
      if (!here || (here.kind === 'saved' && here.revision !== shown(photoId).revision))
        return { kind: 'idle' };
      return here;
    },
    /** 이 사진의 마지막 저장이 다른 사람의 변경 때문에 거절되었다 (방금 끝난 저장까지) */
    conflicted: (photoId: string) => {
      const status = statesRef.current.get(photoId);
      return status?.kind === 'error' && status.code === 'revision_conflict';
    },
    /** 저장하려던 변경 대신 다른 사람이 바꾼 박스가 이 사진에 나온 횟수. 늘었으면 그 박스를 본 뒤의 확인만 센다. */
    renewals: (photoId: string) => renewals.current.get(photoId) ?? 0,
    /** 사람이 누른 `다시 불러오기`의 늦은 답 */
    readLate,
    // 다시 읽은 목록에서 이미 저장됨으로 맺었으면 그대로 둔다.
    clearError: (id: string) => {
      if (statesRef.current.get(id)?.kind === 'error') setStatus(id, { kind: 'idle' });
    },
  };
}

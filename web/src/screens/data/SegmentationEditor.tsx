import { own } from '../../domain/own';
import { shortLabel } from '../../domain/exchange';
import { editorKeysBlocked } from '../../domain/reviewKeys';
import { PhotoEvaluationNote } from '../train/StartChecks';
import { AllowanceLine } from '../../components/AllowanceLine';
import { labelEdit as L, type EarlyCause } from '../../messages.labeledit';
import { reviewedAfter } from '../../domain/reviewedState';
import { useOneConfirmPerAct, useReducedPhoto } from '../../components/useReducedPhoto';
import { useLeftUnconfirmed } from './useLeftUnconfirmed';
import { useQueryClient } from '@tanstack/react-query';
import { storeWrite } from '../../api/cacheWrite';
import { synthetic as SY } from '../../messages.synthetic';
import { editorDuplicateWarning, synthesisEntry } from '../../domain/checks';
import { keys, newerPhoto, type Dataset } from '../../api';
import { useMaskProposalHistory, type Snapshot as MaskSnapshot } from './useMaskProposalHistory';
import { useMaskTools } from './useMaskTools';
import { useEditorPhoto } from './openPhoto';
import { AssistEditor } from './AssistEditor';
import { useAssistLeave } from './useAssistLeave';
import { useDrawnEarly } from './useDrawnEarly';
import { photoWork as W } from '../../messages.photowork';
import {
  DraftBar,
  DraftShortcut,
  DraftOverlay,
  draftKeyRows,
  useLabelDrafts,
  type DraftHost,
} from './LabelDrafts';
import { drafts as DM } from '../../messages.assist';
import {
  isMaskStep,
  MaskStoredBefore,
  resendLimit,
  useEditorDataset,
  useReloadInTime,
  type MaskAttempt,
  type SavedMask,
} from '../../api';
import { ExpertFlag } from '../access/ExpertFlag';
import { useAwaitsAnswer } from '../access/useQuestions';
import { question as Q } from '../../messages.secondlabel';
import { useLocation } from 'react-router-dom';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ApiError,
  useProject,
  useExportMask,
  useSaveMask,
  type MaskExportFormat,
  hasAreas,
  type MaskInfo,
  type SegmentationDataset,
} from '../../api';
import { Button } from '../../components/Button';
import { dataTraining } from '../../domain/dataTraining';
import { NextTrainingButton } from '../../components/NextTrainingButton';
import { Card } from '../../components/Card';
import { CheckIcon } from '../../components/icons';
import { usePageToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { saveBlob, stemOf } from '../../domain/download';
import { firstEditorPhoto } from '../../domain/editorPhotos';
import { classColor } from '../../domain/mask';
import { board, segmentation as M, lightbox } from '../../messages';
import { DetectionClasses } from './DetectionClasses';
import { MaskCanvas, type MaskCanvasHandle, type MaskCanvasState } from './MaskCanvas';
import { EditorStrip } from './EditorStrip';
import { FOOTBAR_RESERVE, useFitHeight } from './useFitHeight';
import { KeyHelp, maskKeyRows } from './KeyHelp';
import { formatDay } from '../../domain/format';
import { clockText } from './useBoxEdits';
import { usePhotoJump } from './usePhotoJump';
import { totalPhotos, positionOf, receivedCount } from '../../domain/datasetPages';
import { saveState as S, strip as STRIP } from '../../messages.editor';
import type { Photo } from '../../api';
import { useEditorPanels } from './useEditorPanels';
import { CollapseButton, EditorFile, SideRail, StripRail, UndoRedo } from './EditorFrame';
import { useMaskRecovery } from './useMaskRecovery';
import { MaskRecoveryNotice } from './MaskRecoveryNotice';
import { MaskExitGuard } from './MaskExitGuard';
import { maskProblem } from './SaveLine';
import { useHoldEditor } from './useOrganize';
import { useClaimedPhoto } from '../access/ExpertSlot';
import { useMarksHeld } from '../access/useOpenRequest';
import { openRequest as OM } from '../../messages.secondlabel';
import { maskRecovery as R } from '../../messages.editorFrame';

interface Props {
  projectId: string;
  dataset: SegmentationDataset;
  onPick: () => void;
  /** 사진을 올리는 중이면 사진 더 넣기를 막는다 */
  uploading?: boolean;
  fileSlot: HTMLDivElement | null;
}

const sameStrokes = (a: readonly unknown[], b: readonly unknown[]) =>
  a.length === b.length && a.every((stroke, i) => stroke === b[i]);

/** 지금 획에서 먼저 보낸 획을 뺀 나머지. 보낸 획을 되돌렸거나, 획이 아니라 영역 전체를 보낸 저장이면 null */
const strokesAfter = (attempt: MaskAttempt, now: MaskAttempt['edit']['strokes']) => {
  const stored = attempt.edit.strokes;
  return !isMaskStep(attempt) && sameStrokes(now.slice(0, stored.length), stored)
    ? now.slice(stored.length)
    : null;
};

const idle: MaskCanvasState = {
  photoId: '',
  revision: -1,
  ready: false,
  failed: false,
  restored: false,
  count: 0,
  drawing: false,
  dropped: false,
  canUndo: false,
  canRedo: false,
  redoCount: 0,
  painted: false,
  classes: [],
};

const paintedKinds = (mask: MaskInfo): string[] =>
  mask.classes.filter((c) => !mask.defectPixels || (own(mask.defectPixels, c) ?? 0) > 0);

/** 영역 분할: 사진 목록 + 큰 사진 위에서 결함 영역 칠하기 (마우스·터치·키보드). */
export function SegmentationEditor({
  projectId,
  dataset,
  onPick,
  uploading = false,
  fileSlot,
}: Props) {
  const project = useProject(projectId).data;
  const navigate = useNavigate();
  const toast = usePageToast();
  const lateSave = useRef<Parameters<typeof useSaveMask>[1]>(undefined);
  const storedBefore = useRef<(error: MaskStoredBefore) => void>(() => undefined);
  const save = useSaveMask(projectId, (attempt, found) => lateSave.current?.(attempt, found));
  const exportMask = useExportMask(projectId);
  const { photos, classes, masks } = dataset;
  const experiment = synthesisEntry(project, dataset);
  const trySynthesis = experiment === 'available';
  const training = dataTraining(project, trySynthesis);
  const { operate } = training;
  const readiness = dataset.inputIssues
    ? { ...dataset.readiness, ready: false, reason: W.format.blocked(dataset.inputIssues.total) }
    : dataset.readiness;
  const opened = useLocation().state as { photoId?: string; assignment?: unknown } | null;
  const requested = opened?.photoId;
  const [photoId, setPhotoId] = useState(
    () => requested ?? firstEditorPhoto(photos, (id) => Boolean(masks[id]?.reviewed)),
  );
  const [pickedClass, setPickedClass] = useState('');
  const [lastCanvas, setCanvasState] = useState<MaskCanvasState>(idle);
  const [managingClasses, setManagingClasses] = useState(false);
  const [showMask, setShowMask] = useState(true);
  const [unreviewedOnly, setUnreviewedOnly] = useState(false);
  const [lastSave, setLastSave] = useState<{ id: string; revision: number; at: Date }>();
  const [submitting, setSubmitting] = useState(false);
  const canvas = useRef<MaskCanvasHandle>(null);
  const tools = useMaskTools(projectId);
  const toTraining = useRef(false);
  const saving = useRef(false);
  /** 마지막으로 보낸 저장: 저장 전 마스크와 저장한 뒤에 할 일 */
  const sent = useRef<{
    strokes: MaskAttempt['edit']['strokes'];
    /** 보낼 때 서버 마스크의 리비전 */
    revision: number;
    photoId: string;
    before: MaskSnapshot | null;
    done: (mask: MaskInfo) => void;
  }>();
  // 편집 칸(사진 띠, 사진, 옆 막대)은 남은 화면 높이를 채운다. 아래 `다음` 막대 자리는 남긴다.
  const fit = useRef<HTMLDivElement>(null);
  useFitHeight(fit, { reserve: FOOTBAR_RESERVE });
  const panels = useEditorPanels(fit);

  const cur = Math.max(
    0,
    photos.findIndex((p) => p.id === photoId),
  );
  const photo = photos[cur];
  const newest = photo ? masks[photo.id] : undefined;
  /**
   * 획을 그리거나 저장하는 동안의 바탕. 그 사이에 목록이 다른 사람의 새 마스크를 받아도, 저장이 거절되어 그렇다고 말하기 전에는
   * 화면의 마스크와 획을 바꾸지 않는다 (R822). 새것이 내 저장이거나, 거절을 말했으면 새것을 보인다.
   */
  const [ground, setGround] = useState<{ id: string; info: MaskInfo } | null>(null);
  const said = save.variables?.photoId === photo?.id && !save.isPending;
  const held =
    ground &&
    newest &&
    ground.id === photo?.id &&
    newest.revision > ground.info.revision &&
    !(said && save.data?.mask.revision === newest.revision) &&
    !(
      said &&
      save.error instanceof ApiError &&
      save.error.code === 'revision_conflict' &&
      save.variables?.edit.revision === ground.info.revision
    );
  const info = held ? ground.info : newest;
  const activeClass = classes.includes(pickedClass) ? pickedClass : (classes[0] ?? '');
  const conflictUnread =
    save.error instanceof ApiError && save.error.code === 'mask_conflict_unread';
  const reloadFailed =
    conflictUnread || (save.error instanceof ApiError && save.error.code === 'mask_reload_failed');
  const unknown =
    save.error instanceof ApiError &&
    (save.error.code === 'mask_unknown' || save.error.code === 'mask_refused_unknown');
  /** 되돌리기·다시 실행의 저장에는 다시 보낼 획이 없으므로 서버의 마스크를 다시 읽어 확인한다. */
  const problem = save.error
    ? maskProblem(save.error, !save.variables || isMaskStep(save.variables))
    : null;
  /** 이 사진의 저장이 답을 잃었다. 저장 줄 밖에서도 저장하지 않았다고 말하지 않는다. */
  const unconfirmed =
    (unknown || (reloadFailed && !conflictUnread)) &&
    !save.isPending &&
    save.variables?.photoId === photo?.id;
  /** 보낸 저장이 서버에 있는지 다시 읽는 중이다 */
  const [settling, setSettling] = useState(false);
  const { query, more } = useEditorDataset(projectId, photo?.id);
  const received = receivedCount(dataset);
  const stalePhoto =
    !!dataset.more && cur >= dataset.more.fresh && !dataset.more.ahead?.[photo?.id ?? ''];
  const retryList =
    dataset.more && more.isError && !more.isFetching ? () => void more.refetch() : undefined;
  const reload = useReloadInTime(projectId, save.readLate);
  const cache = useQueryClient();
  const [armed, setArmed] = useState(false);
  const assist = useAssistLeave();
  const canLabel = Boolean(project && (project.access?.actions.includes('label') ?? true));
  const assisting = armed && canLabel;
  const [assistBusy, setAssistBusy] = useState(false);
  const number = positionOf(dataset, cur);
  const history = useMaskProposalHistory(
    photo?.id,
    info,
    save,
    toast,
    setAssistBusy,
    () => toast(L.reopened(number)),
    (id, revision) => setLastSave({ id, revision, at: new Date() }),
  );
  const reopenedByDraft = useRef(false);
  // 되돌리기용 원본을 받아 오는 동안에도 추가 편집이 저장 응답으로 지워지지 않게 잠근다.
  const busySaving = submitting || save.isPending;
  const exportChanged =
    exportMask.error instanceof ApiError &&
    exportMask.error.code === 'revision_conflict' &&
    exportMask.variables?.photoId === photo?.id &&
    exportMask.variables?.expectedRevision === info?.revision;
  const navigationLocked =
    assistBusy ||
    busySaving ||
    settling ||
    stalePhoto ||
    reloadFailed ||
    managingClasses ||
    exportMask.isPending ||
    exportChanged;
  const locked = !!photo?.inputIssue || navigationLocked;
  const canvasState =
    lastCanvas.photoId === photo?.id && lastCanvas.revision === info?.revision && !assisting
      ? lastCanvas
      : idle;
  const dirty = canvasState.count > 0;
  const working = dirty || canvasState.drawing || busySaving;
  const workingId = photo?.id;
  useLayoutEffect(() => {
    setGround((last) => {
      if (!working || !workingId || !info) return null;
      return last?.id === workingId && last.info.revision === info.revision
        ? last
        : { id: workingId, info };
    });
  }, [working, workingId, info]);

  useClaimedPhoto(photo?.id, {
    shown: canvasState.ready,
    unsaved: dirty || canvasState.drawing || busySaving,
    revision: info?.revision ?? 0,
  });
  const pendingHidden = dirty && !showMask;
  // 저장하지 않은 획의 복구본 (새로 고치거나 창이 닫혀도 이 브라우저에서 다시 물어본다)
  const recovery = useMaskRecovery({
    project: projectId,
    photo: info && !photo?.inputIssue ? photo?.id : undefined,
    revision: info?.revision,
    count: canvasState.count,
    read: () => canvas.current?.strokes() ?? [],
  });

  useHoldEditor(dirty || canvasState.drawing || busySaving || assistBusy || !!recovery.offer);
  const waiting = !canvasState.ready || recovery.checking;
  /** 사진이나 마스크를 아직 받는 중이다. 받지 못했으면 그 이유와 다시 불러오는 단추가 사진 자리에 있다. */
  const loading =
    Boolean(info) && !photo?.inputIssue && waiting && !canvasState.failed && !assisting;
  const editBlocked = locked || waiting || Boolean(recovery.offer) || !showMask;
  /** 지금 그린 것을 받지 않지만 기다리면 풀리는 이유. 나머지는 그리지 못하는 까닭이 화면에 있다. */
  const settled = Boolean(
    photo?.inputIssue || stalePhoto || reloadFailed || managingClasses || exportChanged,
  );
  const early: EarlyCause | null =
    settled || recovery.offer || !showMask || (canvasState.failed && !assisting)
      ? null
      : busySaving || assistBusy
        ? 'saving'
        : exportMask.isPending
          ? 'export'
          : loading
            ? 'photo'
            : null;
  const drawnEarly = useDrawnEarly();

  // 저장하지 않은 획이 있으면 탭을 닫기 전에 브라우저가 확인한다.
  useEffect(() => {
    if (!dirty && !canvasState.drawing) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty, canvasState.drawing]);

  const onState = useCallback((st: MaskCanvasState) => setCanvasState(st), []);
  // 편집 영역 밖에 초점이 있어도 같은 키가 동작한다 ([ ] 사진, 1–9 종류, Shift+N 결함 없음).
  // 편집 영역 안의 키와, 밖에서 누른 도구·표시·브러시 크기·저장 키는 MaskCanvas가 맡는다.
  const pageKey = useRef<(e: KeyboardEvent) => void>(() => undefined);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target;
      if (
        e.defaultPrevented ||
        editorKeysBlocked(t) ||
        (t instanceof Element && t.closest('.maskedit'))
      )
        return;
      pageKey.current(e);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  const onProblem = useCallback((message: string) => toast(message), [toast]);

  const openRef = useRef<(id: string) => void>(() => undefined);
  const draftHost: DraftHost = {
    projectId,
    task: 'segmentation',
    photo: info ? photo : undefined,
    size: info ? { width: info.width, height: info.height } : null,
    classes,
    activeClass,
    canLabel,
    blocked: Boolean(editBlocked || assisting),
    blockedReason: !dirty
      ? null
      : !unconfirmed
        ? DM.unsaved
        : problem?.act === 'reload'
          ? DM.unreadSave
          : DM.unknownSave,
    upcoming: () => {
      const l = unreviewedOnly
        ? photos.filter((p) => !masks[p.id]?.reviewed || p.id === photo?.id)
        : photos;
      const i = l.findIndex((p) => p.id === photo?.id);
      return l.slice(i + 1).filter((p) => !p.inputIssue && !masks[p.id]?.reviewed);
    },
    hasLabels: Boolean(canvasState.painted || info?.classes.length),
    savedLabels: (id, revision) => {
      const saved = masks[id];
      if (saved?.revision !== revision) return 'unknown';
      if (saved.defectPixels)
        return Object.values(saved.defectPixels).some((n) => n > 0) ? 'mask' : 0;
      return saved.classes.length ? 'unknown' : 0;
    },
    reviewed: Boolean(info?.reviewed),
    settle: async () => (dirty || !info || editBlocked ? null : info.revision),
    before: history.before,
    accepted: async (revision, accepted) => {
      if (!photo || !info) return;
      reopenedByDraft.current = info.reviewed;
      history.accepted(revision);
      if (!info.maskUrl.startsWith('data:'))
        storeWrite<Dataset>(
          cache,
          keys.dataset(projectId),
          (d) =>
            d?.kind === 'segmentation'
              ? {
                  ...d,
                  masks: {
                    ...d.masks,
                    [photo.id]: {
                      ...info,
                      revision,
                      reviewed: false,
                      // 새 마스크를 다시 읽기 전에는 이전 버전의 픽셀 수를 쓰지 않는다.
                      defectPixels: undefined,
                      classes: [...new Set([...info.classes, ...accepted.map((a) => a.cls)])],
                    },
                  },
                }
              : d,
          { newer: newerPhoto(photo.id, revision) },
        );
      await query.refetch();
    },
    photoById: (id) => photos.find((p) => p.id === id),
    openPhoto: (id) => openRef.current(id),
    notify: (message) => {
      toast(reopenedByDraft.current ? L.reopenedByDraft(number) : message);
      reopenedByDraft.current = false;
    },
    keysPaused: assisting || assistBusy || !showMask,
  };
  const drafts = useLabelDrafts(draftHost);
  const [shownId, setShownId] = useState<string | null>(null);
  const reduced = useReducedPhoto({
    projectId,
    photoId: photo?.id,
    ready: Boolean(photo) && shownId === photo?.id && !assisting,
  });
  const act = useOneConfirmPerAct({
    photoId: photo?.id,
    ready: !waiting,
    marks: 'areas',
    say: toast,
  });
  // 저장이 거절되어 다른 사람이 바꾼 영역을 다시 읽으면, 이어 누른 C가 보지 않은 그 영역을 확인하지 않게 다시 센다.
  // 마스크는 목록보다 늦게 오므로 화면에 나온 때부터 센다.
  const { changed } = act;
  const refused =
    save.error instanceof ApiError &&
    (save.error.code === 'revision_conflict' || reloadFailed) &&
    save.variables?.photoId === photo?.id
      ? save.error
      : null;
  const unseen = useRef<string | undefined>(undefined);
  useLayoutEffect(() => {
    if (refused) unseen.current = photo?.id;
  }, [refused, photo?.id]);
  useLayoutEffect(() => {
    if (waiting || reloadFailed || !unseen.current || unseen.current !== photo?.id) return;
    unseen.current = undefined;
    changed(photo.id);
  }, [changed, refused, waiting, reloadFailed, photo?.id]);
  const saveError = save.error;
  useEffect(() => {
    if (saveError instanceof MaskStoredBefore) storedBefore.current(saveError);
  }, [saveError]);
  const left = useLeftUnconfirmed({
    projectId,
    current: photo?.id,
    settle: async () => true,
    describe: (id) => {
      const data = cache.getQueryData<Dataset>(keys.dataset(projectId));
      const saved = data?.kind === 'segmentation' ? data.masks[id] : undefined;
      const number = positionOf(
        dataset,
        photos.findIndex((p) => p.id === id),
      );
      if (!canLabel || !number || !saved || saved.reviewed || !hasAreas(saved)) return null;
      return { number, content: String(saved.revision), message: L.leftAreas(number) };
    },
    open: (id) => openRef.current(id),
  });

  const travel = usePhotoJump(
    projectId,
    dataset,
    cur,
    unreviewedOnly,
    (id) => openRef.current(id),
    () => setUnreviewedOnly(false),
    toast,
    setPhotoId,
  );
  useEditorPhoto(photo?.id, (id) => openRef.current(id));
  const marksHeld = useMarksHeld(photo?.id);
  const awaits = useAwaitsAnswer(projectId, photo?.id);

  if (!photo || !info) return null;

  const savedAt =
    lastSave?.id === photo.id && lastSave.revision === info.revision ? lastSave.at : null;
  const drawing = () => {
    if (!canvas.current?.drawing()) return false;
    toast(S.drawing);
    return true;
  };

  /** 확인 상태와 함께 서버에 보낸다. 성공하면 done을 부른다. 충돌이면 훅이 최신 마스크를 다시 받아 둔다. */
  const send = (reviewed: boolean, done: (mask: MaskInfo) => void) => {
    if (saving.current || editBlocked || !canvas.current || drawing()) return;
    saving.current = true;
    setSubmitting(true);
    // 획은 지금 읽는다 (획을 놓자마자 넘겨도 빠지지 않게). 영역이 바뀌는 저장은 저장 전 마스크를 되돌리기 한 단계로 남긴다.
    // 방금 그린 획이 있는데도 직전 화면의 '사진 확인 완료' 동작이 불릴 수 있다.
    const strokes = canvas.current.strokes();
    const drawingSent = canvas.current.snapshot();
    const changes = strokes.length > 0;
    const id = photo.id;
    const from = info.revision;
    // 복구본 저장이 멈춰도 서버에는 보낸다.
    const backup = changes
      ? Promise.race([recovery.keep(), new Promise((resolve) => setTimeout(resolve, 1000))])
      : null;
    // 앞의 답을 잃은 뒤에 보내는 것은 저장을 누른 때부터 정한 시간 안에 끝난다. 저장 전 마스크를 읽는 데 그 시간을 다 쓰지 않는다.
    const again = save.awaiting(id);
    const until = again ? resendLimit() : undefined;
    const was = sent.current;
    const kept = was?.photoId === id && was.revision === from ? was.before : null;
    const soon = <T,>(work: Promise<T>) =>
      Promise.race([work, new Promise<null>((resolve) => setTimeout(resolve, 1000, null))]);
    const captured = !changes
      ? null
      : (kept ?? (again ? soon(history.capture()) : history.capture()));
    void Promise.all([captured, backup]).then(([before]) => {
      sent.current = { photoId: id, revision: from, strokes, before, done };
      save.mutate(
        {
          photoId: id,
          drawing: drawingSent,
          // 불량 없음은 빈 마스크를 확인하는 동작이다. 서버의 기존 마스크를 지우지 않는다.
          edit: { revision: from, reviewed, base: 'current', strokes },
          ...(until === undefined ? {} : { until }),
        },
        {
          onError: (error) => {
            if (changes && error instanceof ApiError && error.code === 'revision_conflict')
              recovery.checkAgain();
          },
          onSuccess: (result) => {
            history.saved(id, before, from, result.mask.revision);
            recovery.saved(id);
            setLastSave({ id, revision: result.mask.revision, at: new Date() });
            done(result.mask);
          },
          onSettled: () => {
            saving.current = false;
            setSubmitting(false);
          },
        },
      );
    });
  };

  /**
   * 답을 잃었던 저장이 서버에 그대로 있다. 바뀌는 것은 편집의 바탕이 되는 리비전뿐이다: 그 뒤에 더 그린 획과 다시 실행할
   * 획은 새 바탕 위에 그대로 둔다. 다음 사진으로 옮기지는 않는다: 저장을 누른 때에서 한참 지났고 사람이 다른 것을 보고
   * 있을 수 있다.
   */
  const acceptStored = async (attempt: MaskAttempt, found: SavedMask, keepError = false) => {
    const from = attempt.edit.revision;
    const to = found.mask.revision;
    const now = canvas.current?.strokes() ?? [];
    const rest = strokesAfter(attempt, now);
    // 보낸 획을 되돌린 뒤에 그린 획은 저장된 마스크 위에 저절로 놓지 않는다. 복구본으로 남겨 사람이 고르게 한다.
    if (!rest && now.length && !(await recovery.keep(to))) return toast(R.keepFailed);
    if (rest) canvas.current?.rebase(to, rest);
    if (isMaskStep(attempt)) history.stepSaved(attempt.photoId, from, found.mask);
    else {
      const was = sent.current;
      const before = was?.photoId === photo.id && was.revision === from ? was.before : null;
      history.saved(photo.id, before, from, to);
    }
    setLastSave({ id: photo.id, revision: to, at: new Date() });
    save.keepLate(photo.id, found, keepError);
    // 저장된 것은 내 마스크다. 붙잡아 둔 바탕을 놓아 새 리비전을 보인다 (R822).
    setGround(null);
    // 되돌린 획의 영역이 다시 나온다. 이어 누른 C가 보지 않은 그 영역을 확인하지 않게 한다.
    if (!rest && !isMaskStep(attempt)) unseen.current = photo.id;
    if (rest || !now.length) return recovery.saved(photo.id);
    recovery.checkAgain();
    if (!keepError) toast(M.storedBefore);
  };
  storedBefore.current = ({ attempt, found }) => void acceptStored(attempt, found, true);

  // 늦게 온 답에 그 저장이 그대로 있다. 사람이 누른 것이 아니므로, 보낸 획을 되돌렸거나 그 사이에 다른 것을 그렸으면
  // 모르는 채로 두고 아무것도 바꾸지 않는다.
  lateSave.current = (attempt, found) => {
    const now = canvas.current?.strokes() ?? [];
    if (saving.current || assistBusy || attempt.photoId !== photo.id) return;
    if (canvas.current?.drawing() || info.revision !== attempt.edit.revision) return;
    if (isMaskStep(attempt) ? now.length : !strokesAfter(attempt, now)) return;
    // 그 뒤에 다른 사람이 또 바꿨다. 다시 저장할 때 거절되어 그렇다고 말한다.
    if (newerPhoto(photo.id, found.mask.revision)(dataset)) return;
    void acceptStored(attempt, found);
  };

  /** 답을 잃은 저장이 서버에 있는지 다시 읽는다. 아무것도 보내지 않는다. */
  const settleSave = async () => {
    const id = save.variables?.photoId ?? photo.id;
    if (settling || saving.current || drawing()) return;
    setSettling(true);
    try {
      const end = await save.settle(id);
      if (end?.is === 'stored') {
        if (!canvas.current?.strokes().length && end.attempt.edit.strokes.length)
          toast(M.storedShown);
        await acceptStored(end.attempt, end.found);
      } else if (end?.is === 'absent') {
        save.reset();
        toast(M.notStored);
      } else if (end?.is === 'other') {
        if (canvas.current?.strokes().length) recovery.checkAgain();
        save.reset();
        toast(M.reloaded);
      }
    } finally {
      setSettling(false);
    }
  };

  /**
   * 저장 여부를 모르는 것을 다시 보낸다. 그 뒤로 더 그렸으면 그때의 확인은 새 획까지 본 것이 아니다. 보낸 획을 모두 되돌려
   * 보낼 것이 없으면 다시 읽어 확인한다.
   */
  const sendAgain = () => {
    const was = sent.current;
    const edit = save.variables?.edit;
    const now = canvas.current?.strokes() ?? [];
    if (was && edit && sameStrokes(now, was.strokes)) send(edit.reviewed, was.done);
    else if (now.length) saveStrokes();
    else void settleSave();
  };

  const saveStrokes = (done?: () => void, beforeTraining = false) => {
    // 획을 놓은 직후 [ ]를 누르면 화면 상태(dirty)가 아직 바뀌기 전일 수 있다. 캔버스의 획을 직접 본다.
    if (saving.current || drawing()) return;
    const pending = canvas.current?.strokes().length ?? 0;
    if (!dirty && pending === 0) return done?.();
    // 저장은 확인 상태를 바꾸지 않는다. 이 획으로 영역이 모두 지워졌는지는 서버가 세어 확인을 푼다.
    send(reviewedAfter(info.reviewed, { kind: 'edit', marks: pending }), (mask) => {
      const painted = hasAreas(mask);
      toast(
        !painted
          ? S.emptyMask(positionOf(dataset, cur))
          : info.reviewed && !mask.reviewed
            ? L.reopened(positionOf(dataset, cur))
            : M.saved,
      );
      if (painted || !beforeTraining) done?.();
    });
  };

  const reviewed = (id: string) => Boolean(masks[id]?.reviewed);
  const list = unreviewedOnly ? photos.filter((p) => !reviewed(p.id) || p.id === photo.id) : photos;
  const listIndex = list.findIndex((p) => p.id === photo.id);
  const goToId = async (id: string | undefined) => {
    if (saving.current || assistBusy || !id || id === photo.id) return;
    // 저장하지 않은 변경이 있으면 저장한 뒤에 옮긴다. 저장하지 못하면 이 사진에 머문다.
    if (assisting && !(await assist.leave(photo.file))) return;
    saveStrokes(() => {
      setPhotoId(id);
      void left(photo.id);
    });
  };
  openRef.current = (id) => void goToId(id);
  /** 띠에 보이는 목록에서 앞뒤로 */
  const goTo = (d: number) => travel.step(d);

  const markNoDefect = () => {
    if (marksHeld) return toast(OM.decideFirst);
    if (!showMask) return;
    if (loading) return toast(L.loading);
    if (waiting) return toast(S.noEmptySave(positionOf(dataset, cur)));
    if (recovery.offer) return toast(S.recoveryPending);
    if (locked || drawing()) return;
    const areas = canvas.current?.areas() ?? 0;
    if (areas) return toast(L.hasAreas(areas));
    if (dirty || canvasState.painted || canvas.current?.strokes().length)
      return toast(S.maskPaintedNoDefect);
    if (act.refused() || !reduced.pass()) return;
    act.spend();
    send(reviewedAfter(info.reviewed, { kind: 'confirm' }), (mask) => {
      if (!mask.reviewed) return;
      toast(board.markedNone(positionOf(dataset, cur)));
      travel.step(1, true);
    });
  };

  // 확인한 사진에서는 저장하지 않은 획이 있을 때만 한다 (획을 저장하고 다음 사진으로).
  const reviewable = canvasState.painted && (!info.reviewed || dirty);
  const confirmPhoto = () => {
    if (marksHeld) return toast(OM.decideFirst);
    // 방금 마친 획은 아직 화면 상태(reviewable)에 없을 수 있다. 편집 영역에 직접 묻는다.
    const pending = canvas.current?.strokes().length ?? 0;
    if (showMask && loading) return toast(L.loading);
    if (!showMask || waiting || (!reviewable && pending === 0)) return;
    if (recovery.offer) return toast(S.recoveryPending);
    if (act.refused()) return;
    act.spend();
    send(reviewedAfter(info.reviewed, { kind: 'confirm' }), (mask) => {
      if (!hasAreas(mask)) return toast(S.emptyMask(positionOf(dataset, cur)));
      if (!mask.reviewed)
        return toast(
          awaits ? Q.savedOpen(positionOf(dataset, cur)) : S.emptyMask(positionOf(dataset, cur)),
        );
      toast(L.confirmedAreas(positionOf(dataset, cur), paintedKinds(mask)));
      travel.step(1, true);
    });
  };
  pageKey.current = (e: KeyboardEvent) => {
    if (!editBlocked && (e.ctrlKey || e.metaKey) && !e.altKey && !e.repeat) {
      const k = e.key.toLowerCase();
      if (k === 'z' || k === 'y') {
        e.preventDefault();
        if (k === 'y' || e.shiftKey) canvas.current?.redo();
        else canvas.current?.undo();
        return;
      }
    }
    if (
      (assisting && e.key === 'N') ||
      assistBusy ||
      e.ctrlKey ||
      e.metaKey ||
      e.altKey ||
      e.repeat
    )
      return;
    if (e.key === '[' || e.key === ']') {
      e.preventDefault();
      goTo(e.key === ']' ? 1 : -1);
    } else if (/^[1-9]$/.test(e.key) && !locked) {
      const c = classes[Number(e.key) - 1];
      if (c) {
        e.preventDefault();
        setPickedClass(c);
      }
    } else if (e.key === 'N' && e.shiftKey && !locked) {
      e.preventDefault();
      markNoDefect();
    } else if (e.key.toLowerCase() === 'c' && !assisting) {
      e.preventDefault();
      confirmPhoto();
    }
  };

  const done = dataset.more
    ? readiness.reviewed
    : dataset.photos.filter((p) => reviewed(p.id)).length;
  const duplicate = editorDuplicateWarning(dataset);
  const warnings = readiness.warnings.map(({ cls, count }) => ({
    id: cls,
    title: cls,
    body: M.fewer(cls, count),
  }));
  // 지금 그은 획이 있으면 위의 확인 상태는 저장된 이전 상태다. 지금 획의 저장 여부는 저장 단추 앞에 따로 보인다.
  const savedLabel = info.reviewed ? L.stateConfirmed : L.stateOpen;
  const statusLabel = dirty ? M.previousState(savedLabel) : savedLabel;
  const download = (format: MaskExportFormat) =>
    exportMask.mutate(
      { photoId: photo.id, format, expectedRevision: info.revision },
      {
        onSuccess: ({ blob }) => {
          const name = `${stemOf(photo.file)}${format === 'png' ? '.mask.png' : '.json'}`;
          saveBlob(blob, name);
          toast(M.exportDone(name));
        },
        onError: (e) => {
          if (!(e instanceof ApiError && e.code === 'revision_conflict'))
            toast(e instanceof ApiError ? e.message : M.exportFailed);
        },
      },
    );
  const exportBlocked =
    dirty || recovery.offer ? M.exportDirty : !info.reviewed ? L.exportUnreviewed : null;
  const exportDisabled = exportBlocked !== null || locked || waiting;

  const keyRows = [...maskKeyRows, ...(drafts.enabled ? draftKeyRows('segmentation') : [])];
  const restore = () => {
    if (!waiting && recovery.offer && canvas.current?.restore(recovery.offer.strokes))
      recovery.restored();
  };

  // 거절된 저장은 그 사진에서만 말한다. 다시 불러오지 못한 저장은 어느 사진에서나 편집을 막으므로 어디서나 보인다.
  const saveLine =
    save.isError && !busySaving && (reloadFailed || save.variables?.photoId === photo.id) ? (
      <div className="save-line error" role="alert">
        <span>{problem?.text}</span>
        {problem?.act === 'resend' && (
          <Button size="sm" disabled={editBlocked || settling} onClick={sendAgain}>
            {M.retrySave}
          </Button>
        )}
        {problem?.act === 'reload' && (
          <Button
            size="sm"
            disabled={reload.isPending || settling}
            onClick={() => {
              const id = save.variables?.photoId ?? photo.id;
              if (save.awaiting(id)) return void settleSave();
              reload.mutate(id, {
                onSuccess: (found) => {
                  if (found && save.variables?.edit.strokes.length) recovery.checkAgain();
                  save.reset();
                  setGround(null);
                  if (found) toast(M.reloaded);
                },
              });
            }}
          >
            {M.retryLoad}
          </Button>
        )}
      </div>
    ) : (
      <p className="save-line small muted" role="status">
        {photo.inputIssue
          ? W.format.thumbnail
          : busySaving
            ? S.saving
            : waiting
              ? S.checkPending
              : recovery.offer
                ? S.recoveryPending
                : pendingHidden
                  ? M.hiddenSave
                  : canvasState.restored
                    ? R.restored(canvasState.count)
                    : dirty
                      ? M.unsavedMove
                      : savedAt
                        ? S.saved(clockText(savedAt))
                        : S.maskIdle}
      </p>
    );

  return (
    <>
      <MaskExitGuard
        canvas={canvas}
        toTraining={toTraining}
        busy={busySaving}
        unconfirmed={unconfirmed}
        unread={problem?.act === 'reload'}
        keep={recovery.keep}
      />
      {!recovery.offer && !assisting && (
        <MaskRecoveryNotice
          projectId={projectId}
          dataset={dataset}
          current={photo.id}
          open={goToId}
          disabled={navigationLocked || waiting || dirty || canvasState.drawing}
        />
      )}
      {recovery.offer && (
        <div className="mask-recovery" role="alert">
          <div>
            <b>{R.title}</b>
            <p className="small">
              {R.body(
                recovery.offer.strokes.length,
                `${formatDay(new Date(recovery.offer.at))} ${clockText(new Date(recovery.offer.at))}`,
              )}
              {recovery.changed && ` ${R.changed}`}
            </p>
          </div>
          <div className="row">
            <Button
              size="sm"
              variant="primary"
              disabled={locked || waiting || dirty || recovery.discarding}
              onClick={restore}
            >
              {R.restore}
            </Button>
            <Button
              size="sm"
              disabled={recovery.discarding}
              onClick={async () => {
                toast((await recovery.discard()) ? R.discarded : R.discardFailed);
              }}
            >
              {recovery.discarding ? R.discarding : R.discard}
            </Button>
          </div>
        </div>
      )}
      <EditorFile target={fileSlot} file={photo.file} />
      <div className="det" ref={fit} data-strip={panels.strip} data-side={panels.side}>
        {panels.strip === 'closed' ? (
          <StripRail
            position={lightbox.position(positionOf(dataset, cur), totalPhotos(dataset))}
            onExpand={panels.toggleStrip}
          />
        ) : (
          <EditorStrip
            onCollapse={panels.collapsible ? panels.toggleStrip : undefined}
            list={list}
            allCount={received}
            retry={retryList}
            total={totalPhotos(dataset)}
            loaded={!dataset.more}
            currentId={photo.id}
            changing={dirty || busySaving}
            unreviewedOnly={unreviewedOnly}
            reviewed={reviewed}
            onFilter={setUnreviewedOnly}
            onPick={goToId}
            onJump={travel.jump}
            flag={(p: Photo) =>
              reviewed(p.id) ? (
                <CheckIcon size={10} />
              ) : hasAreas(masks[p.id]) ? (
                <span className="unconfirmed">{L.areaFlag}</span>
              ) : undefined
            }
            ariaLabel={(p: Photo) =>
              `${p.file}${reviewed(p.id) ? L.confirmedAria : hasAreas(masks[p.id]) ? L.openAreasAria : ''}${p.duplicateOf ? board.duplicateAria : ''}`
            }
            label={M.photoList}
          />
        )}

        <div className="det-main">
          {/* 사진 위 한 줄: 사진 추가 · 되돌리기 · 보조 도구 · (넓으면) 마스크 도구 ……… 이전 · 다음 (editor-frame.css) */}
          <div className="navrow det-add">
            <Button
              onClick={onPick}
              disabled={navigationLocked || uploading || dirty}
              title={M.importNote}
            >
              {M.addPhotos}
            </Button>
          </div>
          <UndoRedo
            undo={() => canvas.current?.undo()}
            redo={() => canvas.current?.redo()}
            canUndo={canvasState.canUndo || Boolean(history.undo)}
            canRedo={canvasState.canRedo || (!dirty && Boolean(history.redo))}
            undoSteps={canvasState.count + Number(canvasState.dropped) + history.undoSteps}
            redoSteps={canvasState.redoCount + (dirty ? 0 : history.redoSteps)}
            disabled={editBlocked}
          />
          <AssistEditor
            key={photo.id}
            project={projectId}
            photo={photo}
            viewKey={tools.viewKey({ width: info.width, height: info.height })}
            label={activeClass}
            classes={classes}
            mask
            disabled={locked || dirty || (!assisting && editBlocked)}
            allowed={canLabel}
            active={assisting}
            acceptPending={assist.pending}
            note={assist.note}
            onMode={setArmed}
            onBusy={setAssistBusy}
            beforeAccept={history.before}
            revision={info.revision}
            onRefused={(cause) => {
              if (!settled) drawnEarly.tell(number, exportMask.isPending ? 'export' : cause);
            }}
            onAccepted={async (_, revision) => {
              history.accepted(revision);
              if (info.reviewed) toast(L.reopenedByAssist(number));
              if (!info.maskUrl.startsWith('data:'))
                storeWrite<Dataset>(
                  cache,
                  keys.dataset(projectId),
                  (d) =>
                    d?.kind === 'segmentation'
                      ? {
                          ...d,
                          masks: {
                            ...d.masks,
                            [photo.id]: {
                              ...info,
                              revision,
                              reviewed: false,
                              defectPixels: undefined,
                              classes: info.classes.includes(activeClass)
                                ? info.classes
                                : [...info.classes, activeClass],
                            },
                          },
                        }
                      : d,
                  { newer: newerPhoto(photo.id, revision) },
                );
              await query.refetch();
            }}
          >
            <MaskCanvas
              stageProps={reduced.stageProps}
              undoAccepted={history.undo}
              redoAccepted={dirty ? undefined : history.redo}
              ref={canvas}
              photo={photo}
              info={info}
              tools={tools}
              classes={classes}
              activeClass={activeClass}
              disabled={editBlocked}
              showMask={showMask}
              onShowMask={setShowMask}
              onNewAreas={(id, revision) => {
                if (!history.savedHere(id, revision)) changed(id);
              }}
              onState={onState}
              onSave={() => saveStrokes()}
              onMaskChanged={() => void query.refetch()}
              onPickClass={(i) => classes[i] && setPickedClass(classes[i] as string)}
              onNavigate={(d) => goTo(d)}
              onNoDefect={markNoDefect}
              onConfirm={confirmPhoto}
              onShown={setShownId}
              warning={canvasState.painted || dirty ? null : reduced.notice}
              onProblem={onProblem}
              onRefused={() => early && drawnEarly.tell(number, early, 'area')}
              overlay={<DraftOverlay state={drafts} size={draftHost.size} classes={classes} />}
              pick={
                drafts.pick === 'similar'
                  ? { kind: 'point', onPick: drafts.pickPoint }
                  : drafts.pick === 'convert'
                    ? { kind: 'box', onPick: (b) => void drafts.convert(b) }
                    : null
              }
            />
          </AssistEditor>
          <div className="navrow">
            {/* 편집 칸을 접으면 저장 상태를 이동 줄 앞에 둔다 (저장 여부가 늘 보이게) */}
            {panels.strip === 'closed' && retryList && (
              <Button size="sm" onClick={retryList}>
                {STRIP.retryList}
              </Button>
            )}
            {panels.side === 'closed' && saveLine}
            <Button
              disabled={!travel.canStep(-1, listIndex > 0) || navigationLocked || pendingHidden}
              onClick={() => goTo(-1)}
            >
              {M.prev} <kbd aria-hidden="true">[</kbd>
            </Button>
            <span className="muted self-center nav-pos">
              {opened?.assignment
                ? lightbox.inData(lightbox.position(positionOf(dataset, cur), totalPhotos(dataset)))
                : lightbox.position(positionOf(dataset, cur), totalPhotos(dataset))}
            </span>
            <Button
              disabled={
                !travel.canStep(1, listIndex < list.length - 1) || navigationLocked || pendingHidden
              }
              onClick={() => goTo(1)}
            >
              {M.next} <kbd aria-hidden="true">]</kbd>
            </Button>
          </div>
          {panels.side === 'closed' && drawnEarly.line}
        </div>

        {panels.side === 'closed' ? (
          <SideRail
            classes={classes}
            active={activeClass}
            disabled={locked}
            onPick={setPickedClass}
            onExpand={panels.toggleSide}
          />
        ) : (
          <div className="detside side">
            {panels.collapsible && <CollapseButton which="side" onClick={panels.toggleSide} />}
            <Card pad className="stack">
              {!assisting && <DraftShortcut state={drafts} host={draftHost} />}
              <div>
                <span className="flabel" id="seg-class-label">
                  {M.classPick}
                </span>
                {classes.length === 0 ? (
                  <p className="small muted field-control">{M.classNone}</p>
                ) : (
                  <div
                    className="chips field-control"
                    role="group"
                    aria-labelledby="seg-class-label"
                  >
                    {classes.map((c, i) => (
                      <button
                        key={c}
                        type="button"
                        className="chip class-chip"
                        aria-pressed={activeClass === c}
                        aria-label={M.classKey(i + 1, c)}
                        title={c}
                        disabled={locked}
                        onClick={() => setPickedClass(c)}
                      >
                        <i style={{ background: classColor(classes, c) }} aria-hidden="true" />
                        {shortLabel(c, classes)}
                      </button>
                    ))}
                  </div>
                )}
                <DetectionClasses
                  projectId={projectId}
                  cls={activeClass}
                  canDelete={
                    Boolean(activeClass) &&
                    !Object.values(masks).some((m) => m.classes.includes(activeClass))
                  }
                  disabled={busySaving || reloadFailed || dirty}
                  onBusy={setManagingClasses}
                />
              </div>
              {assisting ? (
                <>
                  <p>{statusLabel}</p>
                  {drawnEarly.line}
                </>
              ) : (
                <>
                  <div>
                    <p>
                      <b>{statusLabel}</b>
                      {canvasState.ready && canvasState.classes.length > 0 && (
                        <span className="small muted">
                          {' '}
                          · {M.paintedClasses(canvasState.classes.join(', '))}
                        </span>
                      )}
                    </p>
                    {canvasState.ready && !canvasState.painted && (
                      <p className="small muted">{M.nothingPainted}</p>
                    )}
                  </div>
                  <div className="row">
                    {dirty && (
                      <span className="small">
                        {unconfirmed || (save.isPending && save.awaiting(photo.id))
                          ? M.strokesUnknown(canvasState.count)
                          : M.strokeCount(canvasState.count)}
                      </span>
                    )}
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={marksHeld || (!loading && (editBlocked || !reviewable))}
                      aria-disabled={loading || undefined}
                      onClick={confirmPhoto}
                    >
                      {L.confirm} <kbd aria-hidden="true">C</kbd>
                    </Button>
                    <Button
                      size="sm"
                      disabled={editBlocked || !dirty}
                      onClick={() => saveStrokes()}
                    >
                      {busySaving ? M.saving : M.save}
                    </Button>
                    <Button
                      size="sm"
                      disabled={
                        marksHeld || (!loading && (editBlocked || dirty || canvasState.painted))
                      }
                      aria-disabled={loading || undefined}
                      title={canvasState.painted ? M.noDefect : undefined}
                      onClick={markNoDefect}
                    >
                      {M.noDefect} <kbd aria-hidden="true">Shift+N</kbd>
                    </Button>
                  </div>
                  {saveLine}
                  {drawnEarly.line}
                  <div className="stack">
                    <span className="flabel" id="seg-export-label">
                      {M.exportTitle}
                    </span>
                    <div className="row" role="group" aria-labelledby="seg-export-label">
                      <Button size="sm" disabled={exportDisabled} onClick={() => download('png')}>
                        {exportMask.isPending && exportMask.variables.format === 'png'
                          ? M.exporting
                          : M.exportPng}
                      </Button>
                      <Button
                        size="sm"
                        disabled={exportDisabled}
                        onClick={() => download('labelme')}
                      >
                        {exportMask.isPending && exportMask.variables.format === 'labelme'
                          ? M.exporting
                          : M.exportLabelMe}
                      </Button>
                    </div>
                    {exportChanged ? (
                      <div className="save-line error" role="alert">
                        <span>{M.maskChanged}</span>
                        <Button
                          size="sm"
                          disabled={query.isFetching}
                          onClick={() => void query.refetch()}
                        >
                          {M.maskRetry}
                        </Button>
                      </div>
                    ) : (
                      <p className="small muted">{exportBlocked ?? M.exportNote}</p>
                    )}
                    {!exportChanged && exportBlocked === null && (
                      <p className="small muted">
                        {M.exportClasses(info.classes.join(', ') || classes.join(', '))}{' '}
                        {M.exportLabelMeNote}
                      </p>
                    )}
                  </div>
                  <KeyHelp screen="maskEditor" viewer="editor" rows={keyRows} />
                  <div>
                    <span className="small muted">
                      {M.reviewedCount(done, totalPhotos(dataset))}
                    </span>
                    <div className="meter field-control">
                      <i
                        style={{ width: `${(done / Math.max(1, totalPhotos(dataset))) * 100}%` }}
                      />
                    </div>
                  </div>
                </>
              )}
              {photoId && <ExpertFlag key={photoId} projectId={projectId} photoId={photoId} />}
              <p className="small muted">{M.importNote}</p>
            </Card>
            {/* 라벨 초안은 옆 칸에 둔다. 사진 칸은 남은 화면 높이를 채우므로 그 아래에 두면 사진이 줄어든다. */}
            {!assisting && <DraftBar state={drafts} host={draftHost} />}
            <div className="warns" hidden={assisting}>
              {duplicate && (
                <WarningBox tone="warn" title={duplicate.title} body={duplicate.body} />
              )}
              {warnings.map((w) => (
                <WarningBox key={w.id} tone="warn" title={w.title} body={w.body} />
              ))}
            </div>
            {!uploading && <AllowanceLine kind="uploads" />}
          </div>
        )}
      </div>
      {panels.side === 'closed' && !assisting && (
        <KeyHelp hidden screen="maskEditor" viewer="editor" rows={keyRows} />
      )}
      <div className="footbar">
        <div className="why">
          {(unconfirmed || conflictUnread) && problem?.beforeTrain
            ? problem.beforeTrain
            : pendingHidden
              ? M.hiddenSave
              : dirty && (readiness.ready || trySynthesis)
                ? M.unsavedNext
                : (readiness.ready || trySynthesis) && training.readyNote
                  ? training.readyNote
                  : experiment
                    ? trySynthesis
                      ? SY.onlyGood
                      : SY.needClass
                    : (readiness.reason ?? M.ready(readiness.reviewed))}
          {readiness.ready && training.operate && !training.active && (
            <PhotoEvaluationNote brief projectId={projectId} dataset={dataset} />
          )}
        </div>
        <NextTrainingButton
          variant={training.operate && !training.settings ? 'primary' : 'default'}
          disabled={
            !operate || uploading || locked || pendingHidden || (!readiness.ready && !trySynthesis)
          }
          title={operate ? undefined : '이 작업에 필요한 권한이 없습니다.'}
          onClick={() =>
            saveStrokes(() => {
              toTraining.current = true;
              navigate(`/p/${projectId}/train${training.settings ? '/advanced/settings' : ''}`);
              toTraining.current = false;
            }, true)
          }
        >
          {training.label}
        </NextTrainingButton>
      </div>
    </>
  );
}

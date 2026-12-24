import { prelabel as PM } from '../../messages.site';
import { useQueryClient } from '@tanstack/react-query';
import { synthetic as SY } from '../../messages.synthetic';
import { synthesisEntry } from '../../domain/checks';
import { keys, type Dataset } from '../../api';
import { useMaskProposalHistory } from './useMaskProposalHistory';
import { AssistEditor } from './AssistEditor';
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
import { useEditorDataset, useReloadEditedPhoto } from '../../api';
import { ExpertFlag } from '../access/ExpertFlag';
import { useAwaitsAnswer } from '../access/useQuestions';
import { question as Q } from '../../messages.secondlabel';
import { useLocation } from 'react-router-dom';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ApiError,
  useProject,
  useExportMask,
  useSaveMask,
  type MaskExportFormat,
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
import { firstEditorPhoto, nextEditorPhoto } from '../../domain/editorPhotos';
import { classColor } from '../../domain/mask';
import { board, segmentation as M, lightbox } from '../../messages';
import { DetectionClasses } from './DetectionClasses';
import { MaskCanvas, type MaskCanvasHandle, type MaskCanvasState } from './MaskCanvas';
import { EditorStrip } from './EditorStrip';
import { FOOTBAR_RESERVE, useFitHeight } from './useFitHeight';
import { KeyHelp, maskKeyRows } from './KeyHelp';
import { isTyping } from './DetectionEditor';
import { formatDay } from '../../domain/format';
import { clockText } from './useBoxEdits';
import { totalPhotos } from '../../domain/datasetPages';
import { saveState as S, strip as STRIP } from '../../messages.editor';
import type { Photo } from '../../api';
import { useEditorPanels } from './useEditorPanels';
import { CollapseButton, EditorFile, SideRail, StripRail, UndoRedo } from './EditorFrame';
import { useMaskRecovery } from './useMaskRecovery';
import { MaskRecoveryNotice } from './MaskRecoveryNotice';
import { MaskExitGuard } from './MaskExitGuard';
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

const idle: MaskCanvasState = {
  photoId: '',
  revision: -1,
  ready: false,
  restored: false,
  count: 0,
  drawing: false,
  canUndo: false,
  canRedo: false,
  redoCount: 0,
  painted: false,
  classes: [],
};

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
  const save = useSaveMask(projectId);
  const exportMask = useExportMask(projectId);
  const { photos, classes, masks } = dataset;
  const experiment = synthesisEntry(project, dataset);
  const trySynthesis = experiment === 'available';
  const training = dataTraining(project, trySynthesis);
  const { operate } = training;
  const readiness = dataset.inputIssues
    ? { ...dataset.readiness, ready: false, reason: W.format.blocked(dataset.inputIssues.total) }
    : dataset.readiness;
  const requested = (useLocation().state as { photoId?: string } | null)?.photoId;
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
  const toTraining = useRef(false);
  const saving = useRef(false);
  // 편집 칸(사진 띠, 사진, 옆 막대)은 남은 화면 높이를 채운다. 아래 `다음` 막대 자리는 남긴다.
  const fit = useRef<HTMLDivElement>(null);
  useFitHeight(fit, { reserve: FOOTBAR_RESERVE });
  const panels = useEditorPanels(fit);

  const cur = Math.max(
    0,
    photos.findIndex((p) => p.id === photoId),
  );
  const photo = photos[cur];
  const info = photo ? masks[photo.id] : undefined;
  const activeClass = classes.includes(pickedClass) ? pickedClass : (classes[0] ?? '');
  const reloadFailed = save.error instanceof ApiError && save.error.code === 'mask_reload_failed';
  const { query, more } = useEditorDataset(projectId, photo?.id);
  const received = dataset.more?.fresh ?? photos.length;
  const stalePhoto = cur >= received;
  const retryList =
    dataset.more && more.isError && !more.isFetching ? () => void more.refetch() : undefined;
  const reload = useReloadEditedPhoto(projectId);
  const cache = useQueryClient();
  const [armed, setArmed] = useState(false);
  const acceptPending = useRef<() => Promise<boolean>>(null);
  const canLabel = Boolean(project && (project.access?.actions.includes('label') ?? true));
  const assisting = armed && canLabel;
  const [assistBusy, setAssistBusy] = useState(false);
  const history = useMaskProposalHistory(photo?.id, info, save, toast, setAssistBusy);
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
  useHoldEditor(dirty || canvasState.drawing || busySaving || assistBusy);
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

  const waiting = !canvasState.ready || recovery.checking;
  const editBlocked = locked || waiting || Boolean(recovery.offer) || !showMask;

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
      if (e.defaultPrevented || isTyping(t) || (t instanceof Element && t.closest('.maskedit')))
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
    blockedReason: dirty ? DM.unsaved : null,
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
      history.accepted(revision);
      if (!info.maskUrl.startsWith('data:'))
        cache.setQueryData<Dataset>(keys.dataset(projectId), (d) =>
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
        );
      await query.refetch();
    },
    photoById: (id) => photos.find((p) => p.id === id),
    openPhoto: (id) => openRef.current(id),
    notify: toast,
    keysPaused: assisting || assistBusy || !showMask,
  };
  const drafts = useLabelDrafts(draftHost);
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

  /** 서버에 보낸다. 성공하면 done을 부른다. 충돌이면 훅이 최신 마스크를 다시 받아 둔다. */
  const send = (done?: (reviewed: boolean) => void) => {
    if (saving.current || editBlocked || !canvas.current || drawing()) return;
    saving.current = true;
    setSubmitting(true);
    // 획은 지금 읽는다 (획을 놓자마자 넘겨도 빠지지 않게). 영역이 바뀌는 저장은 저장 전 마스크를 되돌리기 한 단계로 남긴다.
    // 방금 그린 획이 있는데도 직전 화면의 '사진 확인 완료' 동작이 불릴 수 있다.
    const strokes = canvas.current.strokes();
    const changes = strokes.length > 0;
    const id = photo.id;
    const from = info.revision;
    void (changes ? history.capture() : Promise.resolve(null)).then((before) =>
      save.mutate(
        {
          photoId: id,
          // 불량 없음은 빈 마스크를 확인하는 동작이다. 서버의 기존 마스크를 지우지 않는다.
          edit: { revision: from, reviewed: true, base: 'current', strokes },
        },
        {
          onSuccess: (result) => {
            history.saved(id, before, from, result.mask.revision);
            recovery.saved(id);
            setLastSave({ id, revision: result.mask.revision, at: new Date() });
            done?.(result.mask.reviewed);
          },
          onSettled: () => {
            saving.current = false;
            setSubmitting(false);
          },
        },
      ),
    );
  };

  const saveStrokes = (done?: () => void, beforeTraining = false) => {
    // 획을 놓은 직후 [ ]를 누르면 화면 상태(dirty)가 아직 바뀌기 전일 수 있다. 캔버스의 획을 직접 본다.
    if (saving.current || drawing()) return;
    const pending = canvas.current?.strokes().length ?? 0;
    if (!dirty && pending === 0) return done?.();
    send((checked) => {
      toast(checked ? M.saved : awaits ? Q.savedOpen(cur + 1) : S.emptyMask(cur + 1));
      if (checked || !beforeTraining) done?.();
    });
  };

  const reviewed = (id: string) => Boolean(masks[id]?.reviewed);
  const list = unreviewedOnly ? photos.filter((p) => !reviewed(p.id) || p.id === photo.id) : photos;
  const listIndex = list.findIndex((p) => p.id === photo.id);
  const goToId = async (id: string | undefined) => {
    if (saving.current || assistBusy || !id || id === photo.id) return;
    // 저장하지 않은 변경이 있으면 저장한 뒤에 옮긴다. 저장하지 못하면 이 사진에 머문다.
    if (assisting && acceptPending.current && !(await acceptPending.current())) return;
    saveStrokes(() => {
      setPhotoId(id);
    });
  };
  openRef.current = (id) => void goToId(id);
  /** 띠에 보이는 목록에서 앞뒤로 */
  const goTo = (d: number) =>
    goToId(list[Math.max(0, Math.min(list.length - 1, listIndex + d))]?.id);

  const markNoDefect = () => {
    if (marksHeld) return toast(OM.decideFirst);
    if (!showMask) return;
    if (waiting) return toast(S.noEmptySave(cur + 1));
    if (recovery.offer) return toast(S.recoveryPending);
    if (dirty || canvasState.painted || canvas.current?.strokes().length)
      return toast(S.maskPaintedNoDefect);
    send((checked) => {
      if (!checked) return;
      toast(board.markedNone(cur + 1));
      const next = nextEditorPhoto(photos, cur, unreviewedOnly ? reviewed : undefined);
      if (next) setPhotoId(next);
    });
  };

  const reviewable = !info.reviewed && !dirty && canvasState.painted;
  const confirmPhoto = () => (marksHeld ? toast(OM.decideFirst) : send());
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
    }
  };

  const done = readiness.reviewed;
  const warnings = readiness.warnings.map(({ cls, count }) => ({
    id: cls,
    title: cls,
    body: M.fewer(cls, count),
  }));
  // 지금 그은 획이 있으면 위의 확인 상태는 저장된 이전 상태다. 지금 획의 저장 여부는 저장 단추 앞에 따로 보인다.
  const savedLabel = info.reviewed ? M.reviewedYes : M.reviewedNo;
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
    dirty || recovery.offer ? M.exportDirty : !info.reviewed ? M.exportUnreviewed : null;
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
        <span>
          {M.saveFailed} {save.error.message}
        </span>
        {reloadFailed && (
          <Button
            size="sm"
            disabled={reload.isPending}
            onClick={() =>
              reload.mutate(save.variables?.photoId ?? photo.id, {
                onSuccess: (found) => {
                  save.reset();
                  if (found) toast(M.conflict);
                },
              })
            }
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
            position={lightbox.position(cur + 1, totalPhotos(dataset))}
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
            onJump={(n) => {
              const target = photos[n - 1];
              if (!target || n > received) return STRIP.jumpNotLoaded(n, received);
              setUnreviewedOnly(false);
              goToId(target.id);
              return null;
            }}
            flag={(p: Photo) => (reviewed(p.id) ? <CheckIcon size={10} /> : undefined)}
            ariaLabel={(p: Photo) => `${p.file}${reviewed(p.id) ? M.reviewedAria : ''}`}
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
            undoSteps={canvasState.count + history.undoSteps}
            redoSteps={canvasState.redoCount + (dirty ? 0 : history.redoSteps)}
            disabled={editBlocked}
          />
          <AssistEditor
            key={photo.id}
            project={projectId}
            photo={photo}
            label={activeClass}
            classes={classes}
            mask
            disabled={locked || dirty || (!assisting && editBlocked)}
            allowed={canLabel}
            active={assisting}
            acceptPending={acceptPending}
            onMode={setArmed}
            onBusy={setAssistBusy}
            beforeAccept={history.before}
            revision={info.revision}
            onAccepted={async (_, revision) => {
              history.accepted(revision);
              if (!info.maskUrl.startsWith('data:'))
                cache.setQueryData<Dataset>(keys.dataset(projectId), (d) =>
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
                );
              await query.refetch();
            }}
          >
            <MaskCanvas
              undoAccepted={history.undo}
              redoAccepted={dirty ? undefined : history.redo}
              ref={canvas}
              photo={photo}
              info={info}
              classes={classes}
              activeClass={activeClass}
              disabled={editBlocked}
              showMask={showMask}
              onShowMask={setShowMask}
              onState={onState}
              onSave={() => (reviewable ? confirmPhoto() : saveStrokes())}
              onMaskChanged={() => void query.refetch()}
              onPickClass={(i) => classes[i] && setPickedClass(classes[i] as string)}
              onNavigate={(d) => goTo(d)}
              onNoDefect={markNoDefect}
              onProblem={onProblem}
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
              disabled={listIndex <= 0 || navigationLocked || pendingHidden}
              onClick={() => goTo(-1)}
            >
              {M.prev} <kbd aria-hidden="true">[</kbd>
            </Button>
            <span className="muted self-center nav-pos">
              {lightbox.position(cur + 1, totalPhotos(dataset))}
            </span>
            <Button
              disabled={listIndex >= list.length - 1 || navigationLocked || pendingHidden}
              onClick={() => goTo(1)}
            >
              {M.next} <kbd aria-hidden="true">]</kbd>
            </Button>
          </div>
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
              {!assisting && <DraftShortcut state={drafts} />}
              <div>
                <span className="flabel" id="seg-class-label">
                  {M.classPick}
                </span>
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
                        disabled={locked}
                        onClick={() => setPickedClass(c)}
                      >
                        <i style={{ background: classColor(classes, c) }} aria-hidden="true" />
                        {c}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              {assisting ? (
                <p>{statusLabel}</p>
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
                    {dirty && <span className="small">{M.strokeCount(canvasState.count)}</span>}
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={editBlocked || (!dirty && !reviewable)}
                      onClick={() => (reviewable ? confirmPhoto() : saveStrokes())}
                    >
                      {busySaving ? M.saving : reviewable ? PM.confirmPhoto : M.save}
                    </Button>
                    <Button
                      size="sm"
                      disabled={editBlocked || dirty || canvasState.painted}
                      title={canvasState.painted ? M.noDefect : undefined}
                      onClick={markNoDefect}
                    >
                      {M.noDefect} <kbd aria-hidden="true">Shift+N</kbd>
                    </Button>
                  </div>
                  {saveLine}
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
              {warnings.map((w) => (
                <WarningBox key={w.id} tone="warn" title={w.title} body={w.body} />
              ))}
            </div>
          </div>
        )}
      </div>
      {panels.side === 'closed' && !assisting && (
        <KeyHelp hidden screen="maskEditor" viewer="editor" rows={keyRows} />
      )}
      <div className="footbar">
        <span className="why">
          {pendingHidden
            ? M.hiddenSave
            : dirty && (readiness.ready || trySynthesis)
              ? M.unsavedNext
              : (readiness.ready || trySynthesis) && training.readyNote
                ? training.readyNote
                : experiment
                  ? trySynthesis
                    ? SY.onlyGood
                    : SY.needClass
                  : (readiness.reason ?? M.ready(done))}
        </span>
        <NextTrainingButton
          variant={training.operate ? 'primary' : 'default'}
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

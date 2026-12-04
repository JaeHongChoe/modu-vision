import { prelabel as PM } from '../../messages.site';
import { useQueryClient } from '@tanstack/react-query';
import { keys, type Dataset } from '../../api';
import { useMaskProposalHistory } from './useMaskProposalHistory';
import { AssistEditor } from './AssistEditor';
import { useDataset } from '../../api';
import { ExpertFlag } from '../access/ExpertFlag';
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
import { Card } from '../../components/Card';
import { CheckIcon } from '../../components/icons';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { saveBlob, stemOf } from '../../domain/download';
import { classColor } from '../../domain/mask';
import { board, segmentation as M } from '../../messages';
import { DetectionClasses } from './DetectionClasses';
import { MaskCanvas, type MaskCanvasHandle, type MaskCanvasState } from './MaskCanvas';
import { EditorStrip } from './EditorStrip';
import { KeyHelp, maskKeyRows } from './KeyHelp';
import { isTyping } from './DetectionEditor';
import { clockText } from './useBoxEdits';
import { totalPhotos } from '../../domain/datasetPages';
import { saveState as S, strip as STRIP } from '../../messages.editor';
import type { Photo } from '../../api';

interface Props {
  projectId: string;
  dataset: SegmentationDataset;
  onPick: () => void;
  /** 사진을 올리는 중이면 사진 더 넣기를 막는다 */
  uploading?: boolean;
}

const idle: MaskCanvasState = {
  count: 0,
  canUndo: false,
  canRedo: false,
  painted: false,
  classes: [],
};

/** 영역 분할: 사진 목록 + 큰 사진 위에서 결함 영역 칠하기 (마우스·터치·키보드). */
export function SegmentationEditor({ projectId, dataset, onPick, uploading = false }: Props) {
  const project = useProject(projectId).data;
  const operate = project?.access?.actions.includes('operate') ?? true;
  const navigate = useNavigate();
  const toast = useToast();
  const save = useSaveMask(projectId);
  const exportMask = useExportMask(projectId);
  const { photos, classes, masks, readiness } = dataset;
  const requested = (useLocation().state as { photoId?: string } | null)?.photoId;
  const [photoId, setPhotoId] = useState(
    () => requested ?? photos.find((p) => !masks[p.id]?.reviewed)?.id ?? photos[0]?.id,
  );
  const [pickedClass, setPickedClass] = useState('');
  const [canvasState, setCanvasState] = useState<MaskCanvasState>(idle);
  const [managingClasses, setManagingClasses] = useState(false);
  const [unreviewedOnly, setUnreviewedOnly] = useState(false);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const canvas = useRef<MaskCanvasHandle>(null);
  const saving = useRef(false);

  const cur = Math.max(
    0,
    photos.findIndex((p) => p.id === photoId),
  );
  const photo = photos[cur];
  const info = photo ? masks[photo.id] : undefined;
  const activeClass = classes.includes(pickedClass) ? pickedClass : (classes[0] ?? '');
  const reloadFailed = save.error instanceof ApiError && save.error.code === 'mask_reload_failed';
  const query = useDataset(projectId);
  const cache = useQueryClient();
  const [armed, setArmed] = useState(false);
  const acceptPending = useRef<() => Promise<boolean>>(null);
  const canLabel = Boolean(project && (project.access?.actions.includes('label') ?? true));
  const assisting = armed && canLabel;
  const [assistBusy, setAssistBusy] = useState(false);
  const history = useMaskProposalHistory(photo?.id, info, save, toast, setAssistBusy);
  const locked = assistBusy || save.isPending || reloadFailed || managingClasses;
  const dirty = canvasState.count > 0;

  // 저장하지 않은 획이 있으면 탭을 닫기 전에 브라우저가 확인한다.
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const onState = useCallback((st: MaskCanvasState) => setCanvasState(st), []);
  // 편집 영역 밖에 초점이 있어도 같은 키가 동작한다 ([ ] 사진, 1–9 종류, Shift+N 결함 없음).
  // 편집 영역 안의 키는 MaskCanvas가 맡는다.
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

  if (!photo || !info) return null;

  /** 서버에 보낸다. 성공하면 done을 부른다. 충돌이면 훅이 최신 마스크를 다시 받아 둔다. */
  const send = (
    edit: { reviewed: boolean; base: 'empty' | 'current'; strokes: boolean },
    done?: () => void,
  ) => {
    if (saving.current || locked) return;
    saving.current = true;
    save.mutate(
      {
        photoId: photo.id,
        edit: {
          revision: info.revision,
          reviewed: edit.reviewed,
          base: edit.base,
          strokes: edit.strokes ? (canvas.current?.strokes() ?? []) : [],
        },
      },
      {
        onSuccess: () => {
          setSavedAt(new Date());
          done?.();
        },
        onSettled: () => {
          saving.current = false;
        },
      },
    );
  };

  const saveStrokes = (done?: () => void) => {
    if (!dirty) return done?.();
    send({ reviewed: true, base: 'current', strokes: true }, () => {
      toast(M.saved);
      done?.();
    });
  };

  const reviewed = (id: string) => Boolean(masks[id]?.reviewed);
  const list = unreviewedOnly ? photos.filter((p) => !reviewed(p.id) || p.id === photo.id) : photos;
  const listIndex = list.findIndex((p) => p.id === photo.id);
  const goToId = async (id: string | undefined) => {
    if (assistBusy || !id || id === photo.id) return;
    // 저장하지 않은 변경이 있으면 저장한 뒤에 옮긴다. 저장하지 못하면 이 사진에 머문다.
    if (assisting && acceptPending.current && !(await acceptPending.current())) return;
    saveStrokes(() => {
      setPhotoId(id);
    });
  };
  /** 띠에 보이는 목록에서 앞뒤로 */
  const goTo = (d: number) =>
    goToId(list[Math.max(0, Math.min(list.length - 1, listIndex + d))]?.id);

  const markNoDefect = () => {
    if (dirty || canvasState.painted) return toast(S.maskPaintedNoDefect);
    send({ reviewed: true, base: 'empty', strokes: false }, () => {
      toast(M.noDefectSaved);
      const next = photos.slice(cur + 1).find((p) => !unreviewedOnly || !reviewed(p.id));
      if (next) setPhotoId(next.id);
    });
  };

  const reviewable = !info.reviewed && !dirty && canvasState.painted;
  const confirmPhoto = () => send({ reviewed: true, base: 'current', strokes: false });
  pageKey.current = (e: KeyboardEvent) => {
    if (!locked && !dirty && !assisting && (e.ctrlKey || e.metaKey) && !e.altKey && !e.repeat) {
      const k = e.key.toLowerCase();
      const step =
        k === 'y' || (k === 'z' && e.shiftKey)
          ? history.redo
          : k === 'z'
            ? history.undo
            : undefined;
      if (step) {
        e.preventDefault();
        step();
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
  const statusLabel = info.reviewed ? M.reviewedYes : M.reviewedNo;
  const download = (format: MaskExportFormat) =>
    exportMask.mutate(
      { photoId: photo.id, format },
      {
        onSuccess: ({ blob }) => {
          const name = `${stemOf(photo.file)}${format === 'png' ? '.mask.png' : '.json'}`;
          saveBlob(blob, name);
          toast(M.exportDone(name));
        },
        onError: (e) => toast(e instanceof ApiError ? e.message : M.exportFailed),
      },
    );
  const exportBlocked = !info.reviewed ? M.exportUnreviewed : dirty ? M.exportDirty : null;

  return (
    <>
      <div className="navrow">
        <Button onClick={onPick} disabled={locked || uploading || dirty}>
          {M.addPhotos}
        </Button>
        <span className="small muted self-center">{M.importNote}</span>
      </div>
      <div className="det">
        <EditorStrip
          list={list}
          allCount={photos.length}
          total={totalPhotos(dataset)}
          loaded={!dataset.more}
          currentId={photo.id}
          unreviewedOnly={unreviewedOnly}
          onFilter={setUnreviewedOnly}
          onPick={goToId}
          onJump={(n) => {
            const target = photos[n - 1];
            if (!target) return STRIP.jumpNotLoaded(n, photos.length);
            setUnreviewedOnly(false);
            goToId(target.id);
            return null;
          }}
          flag={(p: Photo) => (reviewed(p.id) ? <CheckIcon size={10} /> : undefined)}
          ariaLabel={(p: Photo) => `${p.file}${reviewed(p.id) ? M.reviewedAria : ''}`}
          label={M.photoList}
        />

        <div className="det-main">
          <AssistEditor
            key={photo.id}
            project={projectId}
            photo={photo}
            label={activeClass}
            classes={classes}
            mask
            disabled={locked || dirty}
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
              redoAccepted={history.redo}
              ref={canvas}
              photo={photo}
              info={info}
              classes={classes}
              activeClass={activeClass}
              disabled={locked}
              onState={onState}
              onSave={() => (reviewable ? confirmPhoto() : saveStrokes())}
              onPickClass={(i) => classes[i] && setPickedClass(classes[i] as string)}
              onNavigate={(d) => goTo(d)}
              onNoDefect={markNoDefect}
              onProblem={onProblem}
            />
          </AssistEditor>
          <div className="navrow">
            <Button disabled={listIndex <= 0 || locked} onClick={() => goTo(-1)}>
              {M.prev} <kbd aria-hidden="true">[</kbd>
            </Button>
            <span className="muted self-center">
              {cur + 1} / {totalPhotos(dataset)}
            </span>
            <Button disabled={listIndex >= list.length - 1 || locked} onClick={() => goTo(1)}>
              {M.next} <kbd aria-hidden="true">]</kbd>
            </Button>
          </div>
        </div>

        <div className="detside side">
          <Card pad className="stack">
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
                disabled={save.isPending || reloadFailed || dirty}
                onBusy={setManagingClasses}
              />
              {classes.length === 0 ? (
                <p className="small muted field-control">{M.classNone}</p>
              ) : (
                <div className="chips field-control" role="group" aria-labelledby="seg-class-label">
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
                    {canvasState.classes.length > 0 && (
                      <span className="small muted">
                        {' '}
                        · {M.paintedClasses(canvasState.classes.join(', '))}
                      </span>
                    )}
                  </p>
                  {!canvasState.painted && <p className="small muted">{M.nothingPainted}</p>}
                </div>
                <div className="row">
                  <Button
                    variant="primary"
                    size="sm"
                    disabled={locked || (!dirty && !reviewable)}
                    onClick={() => (reviewable ? confirmPhoto() : saveStrokes())}
                  >
                    {save.isPending ? M.saving : reviewable ? PM.confirmPhoto : M.save}
                  </Button>
                  <Button
                    size="sm"
                    disabled={locked || dirty || canvasState.painted}
                    title={canvasState.painted ? M.noDefect : undefined}
                    onClick={markNoDefect}
                  >
                    {M.noDefect} <kbd aria-hidden="true">Shift+N</kbd>
                  </Button>
                </div>
                {save.isError ? (
                  <div className="save-line error" role="alert">
                    <span>
                      {M.saveFailed} {save.error.message}
                    </span>
                    {reloadFailed && (
                      <Button
                        size="sm"
                        onClick={() => {
                          save.reset();
                          window.location.reload();
                        }}
                      >
                        {M.retryLoad}
                      </Button>
                    )}
                  </div>
                ) : (
                  <p className="save-line small muted" role="status">
                    {save.isPending
                      ? S.saving
                      : dirty
                        ? `${M.strokeCount(canvasState.count)} · ${M.unsavedMove}`
                        : savedAt
                          ? S.saved(clockText(savedAt))
                          : S.maskIdle}
                  </p>
                )}
                <div className="stack">
                  <span className="flabel" id="seg-export-label">
                    {M.exportTitle}
                  </span>
                  <div className="row" role="group" aria-labelledby="seg-export-label">
                    <Button
                      size="sm"
                      disabled={exportBlocked !== null || exportMask.isPending}
                      onClick={() => download('png')}
                    >
                      {exportMask.isPending ? M.exporting : M.exportPng}
                    </Button>
                    <Button
                      size="sm"
                      disabled={exportBlocked !== null || exportMask.isPending}
                      onClick={() => download('labelme')}
                    >
                      {M.exportLabelMe}
                    </Button>
                  </div>
                  <p className="small muted">{exportBlocked ?? M.exportNote}</p>
                  {exportBlocked === null && (
                    <p className="small muted">
                      {M.exportClasses(info.classes.join(', ') || classes.join(', '))}{' '}
                      {M.exportLabelMeNote}
                    </p>
                  )}
                </div>
                <KeyHelp rows={maskKeyRows} />
                <div>
                  <span className="small muted">{M.reviewedCount(done, totalPhotos(dataset))}</span>
                  <div className="meter field-control">
                    <i style={{ width: `${(done / Math.max(1, totalPhotos(dataset))) * 100}%` }} />
                  </div>
                </div>
              </>
            )}
            {photoId && <ExpertFlag key={photoId} projectId={projectId} photoId={photoId} />}
          </Card>
          <div className="warns" hidden={assisting}>
            {warnings.map((w) => (
              <WarningBox key={w.id} tone="warn" title={w.title} body={w.body} />
            ))}
          </div>
        </div>
      </div>
      <div className="footbar">
        <span className="why">
          {dirty && readiness.ready ? M.unsavedNext : (readiness.reason ?? M.ready(done))}
        </span>
        <Button
          variant="primary"
          disabled={!operate || locked || !readiness.ready}
          title={operate ? undefined : '이 작업에 필요한 권한이 없습니다.'}
          onClick={() => saveStrokes(() => navigate(`/p/${projectId}/train`))}
        >
          {board.next}
        </Button>
      </div>
    </>
  );
}

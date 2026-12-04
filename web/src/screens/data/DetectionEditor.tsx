import { prelabel as PM } from '../../messages.site';
import { useQueryClient } from '@tanstack/react-query';
import { keys, type Dataset } from '../../api';
import { AssistEditor } from './AssistEditor';
import { useLabelOrder } from './useLabelOrder';
import { ExpertFlag } from '../access/ExpertFlag';
import { useLocation } from 'react-router-dom';
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useDataset, useProject, type Box, type DetectionDataset, type Photo } from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { CheckIcon } from '../../components/icons';
import { PhotoView } from '../../components/PhotoView';
import { displayPoint } from '../../domain/detectionGeometry';
import { DetectionClasses } from './DetectionClasses';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { detectionReadiness, detectionWarnings } from '../../domain/checks';
import {
  clamp,
  KEYBOARD_BOX,
  rectFromDrag,
  type Corner,
  type Point,
  type Rect,
} from '../../domain/boxes';
import {
  boxCss,
  grabOffset,
  isArrowKey,
  moveBox,
  nudgeByScreen,
  resizeBox,
  rotateBoxTo,
  toRotatedBox,
  turnKey,
} from '../../domain/boxEdit';
import { boxColorStyle } from '../../domain/boxColors';
import { classColor } from '../../domain/mask';
import type { Rotated } from '../../domain/rotated';
import { totalPhotos } from '../../domain/datasetPages';
import { proposalBox } from '../../domain/prelabel';
import { RotatedControls, ShapePicker } from './RotatedControls';
import { AngleBadge, CornerHandles, HeadArrow, RotateHandle } from './RotatedParts';
import { rotated as RM } from '../../messages.rotated';
import { ProposalLayer, ProposalSide } from '../prelabel/ProposalViews';
import { useProposalReview } from '../prelabel/useProposalReview';
import { reviewedCount } from '../../domain/dataset';
import { board, detection as M } from '../../messages';
import { boxEditor as E, saveState as S, strip as STRIP } from '../../messages.editor';
import { EditorStrip } from './EditorStrip';
import { KeyHelp, boxKeyRows } from './KeyHelp';
import { clockText, useBoxEdits, type SaveStatus } from './useBoxEdits';
import { useStageSize } from './useStageSize';

/** 끄는 중인 모양. 새로 그리는 박스는 Rect, 옮기거나 돌리는 박스는 회전 정보를 가진다. */
type Draft = Rect & { rotated?: Rotated };

interface EditorProps {
  projectId: string;
  dataset: DetectionDataset;
  onPick: () => void;
  /** 사진을 올리는 중이면 사진 더 넣기를 막는다 */
  uploading?: boolean;
}

/** 이름표 높이(px). 박스 위쪽이 사진 위쪽 끝에서 이보다 가까우면 이름표를 박스 안에 넣는다. */
const LABEL_PX = 22;

export const isTyping = (t: EventTarget | null) =>
  t instanceof HTMLElement &&
  (t.isContentEditable ||
    /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) ||
    t.closest('[role="dialog"]') !== null);

/**
 * 위치 찾기: 사진 띠 + 큰 사진 위에서 박스 그리기 (마우스·터치·키보드).
 * 편집은 화면 상태에 바로 반영하고 저장은 묶어서 보낸다(useBoxEdits). 키는 모든 사진 편집 화면과 같다(KeyHelp).
 */
export function DetectionEditor({ projectId, dataset, onPick, uploading = false }: EditorProps) {
  const navigate = useNavigate();
  const toast = useToast();
  const query = useDataset(projectId);
  const cache = useQueryClient();
  const { photos, classes, annotations } = dataset;
  const projectQuery = useProject(projectId);
  const queue = useLabelOrder(projectQuery.data);
  const directionEnabled = Boolean(projectQuery.data?.directionEnabled);
  const edits = useBoxEdits({
    projectId,
    dataset,
    stripDirection: projectQuery.isSuccess && !directionEnabled,
  });

  const requested = (useLocation().state as { photoId?: string } | null)?.photoId;
  const [photoId, setPhotoId] = useState(
    () => requested ?? photos.find((p) => !annotations[p.id]?.reviewed)?.id ?? photos[0]?.id,
  );
  const [unreviewedOnly, setUnreviewedOnly] = useState(false);
  const [hideBoxes, setHideBoxes] = useState(false);
  const found = photos.findIndex((p) => p.id === photoId);
  const cur = Math.max(0, found);
  const [pickedClass, setCls] = useState('');
  const [sel, setSel] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [shape, setShape] = useState<'axis' | 'rotated'>(() =>
    Object.values(annotations).some((a) => a.boxes.some((b) => b.rotated)) ? 'rotated' : 'axis',
  );
  const gesture = useRef<{
    start: Point;
    box?: Box;
    corner: Corner | null;
    proposal?: boolean;
    rotate?: boolean;
    grab: { x: number; y: number };
  } | null>(null);
  const adding = useRef(false);
  const [managingClasses, setManagingClasses] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const stageSize = useStageSize(stage);
  const pendingFocus = useRef<string | null>(null);
  const hasPrelabel = Boolean(projectQuery.data?.latestPrelabelJobId);

  const photo = photos[cur];
  /** 회전 박스는 원본 픽셀 크기를 알아야 계산한다 */
  const pixelSize = photo?.original
    ? { width: photo.original.width, height: photo.original.height }
    : null;
  const review = useProposalReview({
    projectId,
    photoId: photo?.id,
    enabled: hasPrelabel,
    directionEnabled,
    notify: toast,
    // 사전 박스 검수를 보내기 전에 이 사진의 박스 변경을 저장한다 (같은 리비전으로 보내게).
    settle: async () => {
      if (!photo) return { ok: true, saved: false };
      const had = edits.hasChanges(photo.id);
      const ok = await edits.flush(photo.id);
      return { ok, saved: had && ok };
    },
    stagePx: stageSize.read,
  });
  const boxes = photo ? edits.boxesOf(photo.id) : [];
  const selectedBox = boxes.find((b) => b.id === sel) ?? null;
  const cls =
    selectedBox?.cls ?? (classes.includes(pickedClass) ? pickedClass : (classes[0] ?? ''));
  const status = edits.status;
  const reloadFailed = status.kind === 'error' && status.code === 'annotation_reload_failed';
  const [armed, setArmed] = useState(false);
  const acceptPending = useRef<() => Promise<boolean>>(null);
  const canLabel = Boolean(
    projectQuery.data && (projectQuery.data.access?.actions.includes('label') ?? true),
  );
  const assisting = armed && canLabel;
  const [assistBusy, setAssistBusy] = useState(false);
  const locked = assistBusy || reloadFailed || managingClasses || review.busy;

  const reviewed = (id: string) => Boolean(annotations[id]?.reviewed);
  const list = queue.order(
    unreviewedOnly ? photos.filter((p) => !reviewed(p.id) || p.id === photo?.id) : photos,
    (p) => p.id,
  );
  const listIndex = list.findIndex((p) => p.id === photo?.id);

  // 방금 만든 박스나 선택한 박스로 키보드 포커스를 옮긴다.
  useEffect(() => {
    if (pendingFocus.current) {
      document
        .querySelector<HTMLElement>(`[data-key="bx-${pendingFocus.current}"]`)
        ?.focus({ preventScroll: true });
      pendingFocus.current = null;
    }
  });

  const goToId = async (id: string | undefined) => {
    if (assistBusy || !id || !photo || id === photo.id) return;
    // 이 사진의 남은 변경은 지금 보낸다 (기다리지 않고 넘긴다. 저장은 사진마다 이어진다).
    if (assisting && acceptPending.current && !(await acceptPending.current())) return;
    void edits.flush(photo.id);
    gesture.current = null;
    setDraft(null);
    setPhotoId(id);
    setSel(null);
  };
  /** 띠에 보이는 목록에서 앞뒤로 */
  const step = (d: 1 | -1) => goToId(list[clamp(listIndex + d, 0, list.length - 1)]?.id);

  const setBoxes = (next: Box[], group?: string) => {
    if (photo) edits.change(photo.id, next, group);
  };

  const addBox = (r: Rect) => {
    if (!cls || !photo || adding.current) return;
    const plain: Box = { id: crypto.randomUUID(), cls, ...r };
    const b: Box = shape === 'rotated' && pixelSize ? toRotatedBox(plain, pixelSize) : plain;
    if (review.batch && !locked) {
      // 사전 박스가 있는 사진은 직접 그린 박스도 검수 기록(직접 추가 수)에 남긴다.
      adding.current = true;
      void review.addBox(b).then((ok) => {
        adding.current = false;
        if (ok) {
          pendingFocus.current = b.id;
          setSel(b.id);
        }
      });
      return;
    }
    setBoxes([...boxes, b]);
    pendingFocus.current = b.id;
    setSel(b.id);
  };

  const point = (e: PointerEvent): Point =>
    displayPoint(e.clientX, e.clientY, e.currentTarget.getBoundingClientRect());

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (locked || !cls || !e.isPrimary || e.button !== 0) return;
    const target =
      e.target instanceof HTMLElement ? e.target.closest<HTMLButtonElement>('button.box') : null;
    const proposalId = target?.dataset.proposalId;
    const size = review.size;
    const proposal = proposalId ? review.ordered.find((p) => p.id === proposalId) : undefined;
    const box =
      proposal && size
        ? review.editBox?.id === proposal.id
          ? review.editBox
          : proposalBox(proposal, size)
        : boxes.find((b) => b.id === target?.dataset.boxId);
    const handle = e.target instanceof HTMLElement ? e.target : null;
    const rotate = Boolean(handle?.classList.contains('rotate-handle')) && Boolean(box?.rotated);
    const corner: Corner | null = handle?.classList.contains('resize-handle')
      ? 'se'
      : ((handle?.dataset.corner as Corner | undefined) ?? null);
    setSel(proposal ? null : (box?.id ?? null));
    target?.focus({ preventScroll: true });
    const start = point(e);
    gesture.current = {
      start,
      box,
      corner,
      proposal: Boolean(proposal),
      rotate,
      grab: box && corner ? grabOffset(box, corner, start, pixelSize) : { x: 0, y: 0 },
    };
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const changedBox = (e: PointerEvent<HTMLDivElement>) => {
    const action = gesture.current;
    if (!action) return null;
    const p = point(e);
    const dx = p.x - action.start.x;
    const dy = p.y - action.start.y;
    const { box } = action;
    if (!box) return rectFromDrag(action.start, p, 0);
    // 회전 손잡이: Shift를 누르면 15° 단위로 맞춘다
    if (action.rotate && pixelSize)
      return rotateBoxTo(box, p, pixelSize, e.shiftKey ? 15 : undefined);
    if (action.corner)
      return resizeBox(box, action.corner, { dx, dy, pointer: p, grab: action.grab }, pixelSize);
    return moveBox(box, dx, dy, pixelSize);
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (e.isPrimary && gesture.current) setDraft(changedBox(e));
  };
  const clearGesture = () => {
    gesture.current = null;
    setDraft(null);
  };
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    if (!e.isPrimary || !gesture.current) return;
    const { box, start, proposal } = gesture.current;
    const rect = changedBox(e);
    const bounds = e.currentTarget.getBoundingClientRect();
    const end = point(e);
    const dx = (Math.abs(end.x - start.x) * bounds.width) / 100;
    const dy = (Math.abs(end.y - start.y) * bounds.height) / 100;
    clearGesture();
    if (!rect) return;
    if (box && proposal) {
      // 사전 박스를 끌거나 크기를 바꾸면 수정 중이 되고, Enter 또는 단추로 채택한다.
      if (dx || dy) review.editProposal(box.id, { ...box, ...rect });
      else review.select(box.id);
    } else if (box) {
      if (dx || dy) setBoxes(boxes.map((b) => (b.id === box.id ? { ...b, ...rect } : b)));
    } else if (dx >= 3 && dy >= 3) addBox(rect);
  };

  const removeBox = (id: string) => {
    setBoxes(boxes.filter((b) => b.id !== id));
    setSel(null);
    toast(M.boxDeleted);
  };

  /** 고른 박스: 화살표 1 px(Shift 10 px), Ctrl·Alt+화살표 크기, 쉼표·마침표 회전, Delete 삭제, Esc 선택 해제 */
  const onBoxKey = (e: KeyboardEvent, id: string) => {
    const b = boxes.find((x) => x.id === id);
    if (!b || locked || e.metaKey) return;
    const px = stageSize.read();
    const moved = isArrowKey(e.key)
      ? px &&
        nudgeByScreen(b, e.key, { shift: e.shiftKey, resize: e.ctrlKey || e.altKey }, pixelSize, px)
      : !e.ctrlKey && !e.altKey
        ? turnKey(b, e.key, e.shiftKey, pixelSize, directionEnabled)
        : null;
    if (moved) {
      e.preventDefault();
      setBoxes(
        boxes.map((x) => (x.id === b.id ? moved : x)),
        `${isArrowKey(e.key) ? 'nudge' : 'turn'}:${b.id}`,
      );
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      removeBox(b.id);
    }
  };

  const pickClass = (c: string) => {
    setCls(c);
    if (selectedBox && selectedBox.cls !== c)
      setBoxes(boxes.map((x) => (x.id === selectedBox.id ? { ...x, cls: c } : x)));
  };

  const markNoDefect = () => {
    if (!photo) return;
    if (review.ordered.length > 0) return toast(E.noDefectBlocked);
    const id = photo.id;
    setSel(null);
    void edits.confirm(id, []).then((ok) => ok && toast(M.markedNone));
    const next = photos.slice(cur + 1).find((p) => !unreviewedOnly || !reviewed(p.id));
    if (next) goToId(next.id);
  };

  // 모든 사진 편집 화면에 같은 키 (검토 4장 4번): [ ] 사진, 1–9 종류, Ctrl+Z 되돌리기, Shift+N 불량 없음, Esc, O
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (assistBusy || e.defaultPrevented || isTyping(e.target) || !photo) return;
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();
      if (mod && !e.altKey && (key === 'z' || key === 'y')) {
        e.preventDefault();
        const redo = key === 'y' || e.shiftKey;
        const done = redo ? edits.redo(photo.id) : edits.undo(photo.id);
        if (done) setSel((s) => (edits.boxesOf(photo.id).some((b) => b.id === s) ? s : null));
        return;
      }
      if (mod || e.altKey || e.repeat || (assisting && e.key === 'N')) return;
      if (e.key === '[' || e.key === ']') {
        e.preventDefault();
        step(e.key === ']' ? 1 : -1);
      } else if (/^[1-9]$/.test(e.key) && !locked) {
        const c = classes[Number(e.key) - 1];
        if (c) {
          e.preventDefault();
          pickClass(c);
        }
      } else if (e.key === 'N' && e.shiftKey && !locked) {
        e.preventDefault();
        markNoDefect();
      } else if (
        key === 'c' &&
        !assisting &&
        !locked &&
        !review.batch &&
        !reviewed(photo.id) &&
        boxes.length &&
        !edits.pending
      ) {
        e.preventDefault();
        void edits.confirm(photo.id, boxes);
      } else if (key === 'o' && !e.shiftKey) {
        e.preventDefault();
        setHideBoxes((v) => !v);
      } else if (e.key === 'Escape' && sel) {
        e.preventDefault();
        setSel(null);
        (document.activeElement as HTMLElement | null)?.blur?.();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  if (!photo) return null;

  const server = dataset.readiness;
  const doneN = server?.reviewed ?? reviewedCount(dataset);
  const total = totalPhotos(dataset);
  const readiness = server ?? detectionReadiness(dataset);
  const warnings = server
    ? server.warnings.map(({ cls: c, count }) => ({
        id: c,
        tone: 'warn' as const,
        title: c,
        body: M.fewerBoxes(c, count),
      }))
    : detectionWarnings(dataset);
  const stageH = stageSize.size?.height ?? 0;
  const labelInside = (b: Pick<Box, 'y'>) => stageH > 0 && (b.y / 100) * stageH < LABEL_PX;

  const chips = (
    <div className="chips field-control" role="group" aria-label={M.classLabel}>
      {classes.map((c, i) => (
        <button
          key={c}
          type="button"
          className="chip class-chip"
          aria-pressed={cls === c}
          title={`${c} (${i + 1})`}
          disabled={Boolean(locked)}
          onClick={() => pickClass(c)}
        >
          <i style={{ background: classColor(classes, c) }} aria-hidden="true" />
          {c}
        </button>
      ))}
    </div>
  );

  return (
    <>
      {server && (
        <div className="navrow">
          <Button onClick={onPick} disabled={Boolean(locked) || uploading}>
            {M.addPhotos}
          </Button>
        </div>
      )}
      <div className="det">
        <EditorStrip
          orderControl={queue.control}
          list={list}
          allCount={photos.length}
          total={total}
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
          flag={(p: Photo) => {
            const a = annotations[p.id];
            return a?.reviewed ? (
              <>
                <CheckIcon size={10} /> {(p.id === photo.id ? boxes : a.boxes).length}
              </>
            ) : undefined;
          }}
          ariaLabel={(p: Photo) => `${p.file}${reviewed(p.id) ? M.reviewedAria : ''}`}
          label={M.photoList}
        />

        <div className="det-main">
          {/* 좁은 화면: 종류 선택만 사진 위에 고정하고 나머지 편집 막대는 사진 아래로 내린다 */}
          <div className="det-toolbar">{chips}</div>
          <AssistEditor
            key={photo.id}
            project={projectId}
            photo={photo}
            classes={classes}
            revision={annotations[photo.id]?.revision ?? 0}
            label={cls}
            allowed={canLabel}
            active={assisting}
            acceptPending={acceptPending}
            onMode={setArmed}
            onBusy={setAssistBusy}
            disabled={Boolean(locked || edits.pending || review.batch)}
            onAccepted={async (proposal, revision) => {
              const [x, y, w, h] = proposal.tightBox;
              const size = photo.original!;
              const accepted = {
                id: proposal.id,
                cls,
                x: (100 * x) / size.width,
                y: (100 * y) / size.height,
                w: (100 * w) / size.width,
                h: (100 * h) / size.height,
              };
              edits.recordAccepted(photo.id, boxes);
              cache.setQueryData<Dataset>(keys.dataset(projectId), (d) =>
                d?.kind === 'detection'
                  ? {
                      ...d,
                      annotations: {
                        ...d.annotations,
                        [photo.id]: { revision, reviewed: false, boxes: [...boxes, accepted] },
                      },
                    }
                  : d,
              );
              await query.refetch();
            }}
          >
            <div
              className={`stage${hideBoxes ? ' boxes-hidden' : ''}`}
              style={
                photo.original
                  ? {
                      aspectRatio: photo.original.width / photo.original.height,
                      width: `min(100%, ${(620 * photo.original.width) / photo.original.height}px)`,
                    }
                  : undefined
              }
              ref={stage}
              role="group"
              aria-label={M.stageAria(photo.file)}
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={onPointerUp}
              onPointerCancel={clearGesture}
              onLostPointerCapture={clearGesture}
            >
              <PhotoView photo={photo} fullImage />
              <div className="layer">
                <ProposalLayer review={review} classes={classes} labelInside={labelInside} />
                {boxes.map((b) => {
                  const selected = sel === b.id;
                  const shown: Draft = draft && gesture.current?.box?.id === b.id ? draft : b;
                  return (
                    <button
                      key={b.id}
                      type="button"
                      className={[
                        'box',
                        shown.rotated && 'rotated',
                        selected && 'sel',
                        labelInside(shown) && 'label-in',
                      ]
                        .filter(Boolean)
                        .join(' ')}
                      data-key={`bx-${b.id}`}
                      data-box-id={b.id}
                      data-angle={shown.rotated?.angle}
                      style={{ ...boxCss(shown, pixelSize), ...boxColorStyle(classes, b.cls) }}
                      aria-label={
                        M.boxAria(b.cls, selected) +
                        (shown.rotated ? `, ${RM.boxTag(shown.rotated.angle)}` : '')
                      }
                      onClick={() => setSel(b.id)}
                      onFocus={() => setSel(b.id)}
                      onKeyDown={(e) => onBoxKey(e, b.id)}
                    >
                      <span className="bl">{b.cls}</span>
                      {shown.rotated && <HeadArrow rotated={shown.rotated} />}
                      {selected && (
                        <>
                          {shown.rotated && <RotateHandle />}
                          {shown.rotated && <AngleBadge angle={shown.rotated.angle} />}
                          <CornerHandles />
                        </>
                      )}
                    </button>
                  );
                })}
                {draft && !gesture.current?.box && (
                  <div
                    className="box draft"
                    style={{ ...boxCss(draft, null), ...boxColorStyle(classes, cls) }}
                  />
                )}
              </div>
            </div>
          </AssistEditor>
          {queue.reason(photo.id) && <p className="small muted">{queue.reason(photo.id)}</p>}
          {hideBoxes && (
            <p className="small muted" role="status">
              {E.hidden}
            </p>
          )}
          <div className="navrow">
            <Button disabled={listIndex <= 0} onClick={() => step(-1)}>
              {M.prev} <kbd aria-hidden="true">[</kbd>
            </Button>
            <span className="muted self-center">
              {cur + 1} / {total}
            </span>
            <Button disabled={listIndex >= list.length - 1} onClick={() => step(1)}>
              {M.next} <kbd aria-hidden="true">]</kbd>
            </Button>
          </div>
        </div>

        <div className="detside side">
          <Card pad className="stack">
            <div className="det-side-classes">
              <span className="flabel">{M.classPick}</span>
              {server && (
                <DetectionClasses
                  projectId={projectId}
                  cls={cls}
                  canDelete={
                    Boolean(cls) &&
                    !Object.values(annotations).some((a) => a.boxes.some((b) => b.cls === cls))
                  }
                  // 저장하지 않은 박스가 있으면 종류 이름을 바꾸지 않는다 (옛 이름으로 저장되지 않게)
                  disabled={Boolean(reloadFailed) || edits.pending}
                  onBusy={setManagingClasses}
                />
              )}
              {chips}
            </div>
            {assisting ? (
              <p className="small muted">{M.boxesOfPhoto(boxes.length)}</p>
            ) : (
              <>
                <ProposalSide review={review} />
                <ShapePicker shape={shape} onShape={setShape} />
                <div className="row">
                  <Button
                    size="sm"
                    disabled={Boolean(locked || !cls)}
                    onClick={() => addBox(KEYBOARD_BOX)}
                  >
                    {M.addBox}
                  </Button>
                  {!review.batch && !reviewed(photo.id) && boxes.length > 0 && !edits.pending ? (
                    <Button
                      size="sm"
                      disabled={Boolean(locked)}
                      onClick={() => void edits.confirm(photo.id, boxes)}
                    >
                      {PM.confirmPhoto} <kbd>C</kbd>
                    </Button>
                  ) : (
                    <Button size="sm" disabled={Boolean(locked)} onClick={markNoDefect}>
                      {M.none} <kbd aria-hidden="true">Shift+N</kbd>
                    </Button>
                  )}
                </div>
                <div>
                  <div className="boxlist-head">
                    <span className="flabel">{M.boxesOfPhoto(boxes.length)}</span>
                    <div className="row">
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={!edits.canUndo(photo.id)}
                        onClick={() => edits.undo(photo.id)}
                        title="Ctrl+Z"
                      >
                        {S.undo}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={!edits.canRedo(photo.id)}
                        onClick={() => edits.redo(photo.id)}
                        title="Ctrl+Shift+Z"
                      >
                        {S.redo}
                      </Button>
                    </div>
                  </div>
                  <ul className="boxlist">
                    {boxes.length ? (
                      boxes.map((b, i) => (
                        <li key={b.id} className={sel === b.id ? 'sel' : ''}>
                          <button
                            type="button"
                            data-key={`bs-${b.id}`}
                            onClick={() => {
                              pendingFocus.current = b.id;
                              setSel(b.id);
                            }}
                          >
                            <i
                              className="dot"
                              style={{ background: classColor(classes, b.cls) }}
                              aria-hidden="true"
                            />
                            {i + 1}. {b.cls}
                            {b.rotated && (
                              <span className="small muted"> · {RM.boxTag(b.rotated.angle)}</span>
                            )}
                          </button>
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={M.deleteBoxAria(i + 1)}
                            disabled={Boolean(locked)}
                            onClick={() => removeBox(b.id)}
                          >
                            {M.delete}
                          </Button>
                        </li>
                      ))
                    ) : (
                      <li className="muted small dashed">{E.empty}</li>
                    )}
                  </ul>
                </div>
                <div>
                  <span className="small muted">{M.reviewedCount(doneN, total)}</span>
                  <div className="meter field-control">
                    <i style={{ width: `${(doneN / Math.max(1, total)) * 100}%` }} />
                  </div>
                </div>
                <SaveLine
                  status={status}
                  onRetry={() => {
                    if (status.kind !== 'error') return;
                    if (reloadFailed)
                      void query.refetch().then((r) => {
                        if (r.isSuccess) edits.clearError();
                      });
                    else void edits.flush(status.photoId);
                  }}
                />
                <p className="small muted">{E.help}</p>
                <RotatedControls
                  projectId={projectId}
                  shape={shape}
                  box={selectedBox}
                  size={pixelSize}
                  directionEnabled={directionEnabled}
                  annotations={annotations}
                  disabled={Boolean(locked)}
                  onChange={(next) => setBoxes(boxes.map((b) => (b.id === next.id ? next : b)))}
                  summary={E.rotatedTools}
                />
                <KeyHelp
                  rows={boxKeyRows({
                    rotated: shape === 'rotated' || boxes.some((b) => b.rotated),
                    direction: directionEnabled,
                    proposals: Boolean(review.batch),
                  })}
                />
              </>
            )}
            {photoId && <ExpertFlag key={photoId} projectId={projectId} photoId={photoId} />}
          </Card>
          <div className="warns" hidden={assisting}>
            {warnings.map((w) => (
              <WarningBox key={w.id} tone={w.tone} title={w.title} body={w.body} />
            ))}
          </div>
        </div>
      </div>
      <div className="footbar">
        <span className="why">{readiness.reason ?? M.ready(doneN)}</span>
        <Button
          variant="primary"
          disabled={Boolean(
            locked ||
            !readiness.ready ||
            (projectQuery.data?.access && !projectQuery.data.access.actions.includes('operate')),
          )}
          title={
            projectQuery.data?.access && !projectQuery.data.access.actions.includes('operate')
              ? '이 작업에 필요한 권한이 없습니다.'
              : undefined
          }
          onClick={() =>
            void edits.flushAll().then((ok) => ok && navigate(`/p/${projectId}/train`))
          }
        >
          {board.next}
        </Button>
      </div>
    </>
  );
}

/**
 * 저장 상태 한 줄. 높이가 고정되어 있어 상태가 바뀌어도 편집기가 움직이지 않는다(검토 4장 8번).
 * 실패하면 이유와 `다시 저장`(다시 읽기 실패면 `다시 불러오기`)을 보인다.
 */
export function SaveLine({ status, onRetry }: { status: SaveStatus; onRetry: () => void }) {
  if (status.kind === 'error')
    return (
      <div className="save-line error" role="alert">
        <span>{S.failed(status.file, status.message)}</span>
        <Button size="sm" onClick={onRetry}>
          {status.code === 'annotation_reload_failed' ? M.retryLoad : S.retry}
        </Button>
      </div>
    );
  return (
    <p className="save-line small muted" role="status">
      {status.kind === 'saving'
        ? S.saving
        : status.kind === 'pending'
          ? S.pending
          : status.kind === 'saved'
            ? S.saved(clockText(status.at))
            : S.idle}
    </p>
  );
}

import { arrangeCaptions } from './arrangeCaptions';
import { useBoxOffer } from './useBoxRecovery';
import { boxRecovery as BR } from '../../messages.editor';
import { shortLabel } from '../../domain/exchange';
import { editorKeysBlocked } from '../../domain/reviewKeys';
import { PhotoEvaluationNote } from '../train/StartChecks';
import { AllowanceLine } from '../../components/AllowanceLine';
import { labelEdit as L, type EarlyCause, type FoldedCause } from '../../messages.labeledit';
import { useOneConfirmPerAct, useReducedPhoto } from '../../components/useReducedPhoto';
import { useLeftUnconfirmed } from './useLeftUnconfirmed';
import { useQueryClient } from '@tanstack/react-query';
import { storeWrite } from '../../api/cacheWrite';
import { keys, newerPhoto, type Dataset } from '../../api';
import { AssistEditor } from './AssistEditor';
import { useAssistLeave } from './useAssistLeave';
import { useDrawnEarly, useRefusedDrag } from './useDrawnEarly';
import { photoWork as W } from '../../messages.photowork';
import { DraftBar, DraftShortcut, DraftOverlay, draftKeyRows, useLabelDrafts } from './LabelDrafts';
import type { LabelDraft } from '../../api/labelDrafts';
import { useStagePhoto } from '../../components/useStagePhoto';
import { useLabelOrder } from './useLabelOrder';
import { ExpertFlag } from '../access/ExpertFlag';
import { useLocation } from 'react-router-dom';
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react';
import { useNavigate } from 'react-router-dom';
import {
  useEditorDataset,
  useReloadInTime,
  useProject,
  type Box,
  type DetectionDataset,
  type Photo,
} from '../../api';
import { Button } from '../../components/Button';
import { dataTraining } from '../../domain/dataTraining';
import { NextTrainingButton } from '../../components/NextTrainingButton';
import { Card } from '../../components/Card';
import { CheckIcon } from '../../components/icons';
import { ZoomStage } from '../../components/ZoomStage';
import { photoRenditions } from '../../domain/photoRenditions';
import { firstEditorPhoto, nextEditorPhoto } from '../../domain/editorPhotos';
import { photoPixels } from '../../domain/pixels';
import { displayPoint } from '../../domain/detectionGeometry';
import { DetectionClasses } from './DetectionClasses';
import { KindGone } from './KindGone';
import { useEditorPhoto } from './openPhoto';
import { usePersonChoice } from './personChoice';
import { goneKinds, KIND_GONE } from '../../domain/boxKinds';
import { usualShape } from '../../domain/boxShape';
import { usePageToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { detectionReadiness, detectionWarnings } from '../../domain/checks';
import { KEYBOARD_BOX, rectFromDrag, type Corner, type Point, type Rect } from '../../domain/boxes';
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
import { usePhotoJump } from './usePhotoJump';
import { totalPhotos, positionOf, receivedCount } from '../../domain/datasetPages';
import { proposalBox } from '../../domain/prelabel';
import { RotatedControls, ShapePicker } from './RotatedControls';
import { BoxCaption, CornerHandles, HeadArrow } from './RotatedParts';
import { rotated as RM } from '../../messages.rotated';
import { ProposalLayer, ProposalSide } from '../prelabel/ProposalViews';
import {
  useProposalReview,
  type Confirmed,
  type ConfirmRules,
} from '../prelabel/useProposalReview';
import { reviewedCount } from '../../domain/dataset';
import { board, detection as M, lightbox } from '../../messages';
import { boxEditor as E, saveState as S, strip as STRIP } from '../../messages.editor';
import { EditorStrip } from './EditorStrip';
import { KeyHelp, boxKeyRows } from './KeyHelp';
import { BoxExitGuard } from './BoxExitGuard';
import { useHoldEditor } from './useOrganize';
import { useClaimedPhoto } from '../access/ExpertSlot';
import { useRemovedMarks } from '../access/removedMarks';
import { clockText, useBoxEdits, type SaveStatus } from './useBoxEdits';
import { FOOTBAR_RESERVE, useFitHeight } from './useFitHeight';
import { useStageSize } from './useStageSize';
import { useEditorPanels } from './useEditorPanels';
import { CollapseButton, EditorFile, SideRail, StripRail, UndoRedo } from './EditorFrame';

/** 끄는 중인 모양. 새로 그리는 박스는 Rect, 옮기거나 돌리는 박스는 회전 정보를 가진다. */
type Draft = Rect & { rotated?: Rotated };

/** 가로와 세로를 화면에서 이만큼은 끌어야 박스가 된다. 그보다 짧으면 누른 것으로 본다. */
const DRAG_PX = 3;

interface EditorProps {
  projectId: string;
  dataset: DetectionDataset;
  onPick: () => void;
  /** 사진을 올리는 중이면 사진 더 넣기를 막는다 */
  uploading?: boolean;
  fileSlot: HTMLDivElement | null;
}

/**
 * 위치 찾기: 사진 띠 + 큰 사진 위에서 박스 그리기 (마우스·터치·키보드).
 * 편집은 화면 상태에 바로 반영하고 저장은 묶어서 보낸다(useBoxEdits). 키는 모든 사진 편집 화면과 같다(KeyHelp).
 */
export function DetectionEditor({
  projectId,
  dataset,
  onPick,
  uploading = false,
  fileSlot,
}: EditorProps) {
  const navigate = useNavigate();
  const toast = usePageToast();
  const cache = useQueryClient();
  const { photos, classes, annotations } = dataset;
  const projectQuery = useProject(projectId);
  const training = dataTraining(projectQuery.data);
  const queue = useLabelOrder(projectQuery.data);
  const directionEnabled = Boolean(projectQuery.data?.directionEnabled);
  const edits = useBoxEdits({
    projectId,
    dataset,
    stripDirection: projectQuery.isSuccess && !directionEnabled,
    say: toast,
  });
  const reload = useReloadInTime(projectId, edits.readLate);

  const opened = useLocation().state as { photoId?: string; assignment?: unknown } | null;
  const requested = opened?.photoId;
  const [photoId, setPhotoId] = useState(
    () => requested ?? firstEditorPhoto(photos, (id) => Boolean(annotations[id]?.reviewed)),
  );
  const [unreviewedOnly, setUnreviewedOnly] = useState(false);
  const [hideBoxes, setHideBoxes] = useState(false);
  const found = photos.findIndex((p) => p.id === photoId);
  const cur = Math.max(0, found);
  const [pickedClass, setCls] = useState('');
  const [hover, setHover] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  // 고른 박스를 사람이 직접 골랐는가(hand), 방금 그려서 골라졌는가(drawn). 키는 직접 고른 박스만 바꾼다.
  const [held, setHeld] = useState<{ id: string; by: 'hand' | 'drawn' } | null>(null);
  /** `+ 박스 추가`로 놓았지만 아직 저장하지 않은 박스 */
  const [added, showAdded] = useState<{ photoId: string; box: Box } | null>(null);
  const addedOpen = useRef(false);
  const setAdded = (next: typeof added) => {
    addedOpen.current = next !== null;
    showAdded(next);
  };
  const [draft, setDraft] = useState<Draft | null>(null);
  // 새 박스의 모양은 이 사람이 이 프로젝트에서 고른 것이다. 고르지 않았으면 확인한 박스 대부분의 모양을 따른다.
  const shapeChoice = usePersonChoice('box-shape', projectId);
  const [pickedShape, setPickedShape] = useState(shapeChoice.read);
  const shape =
    pickedShape === 'axis' || pickedShape === 'rotated' ? pickedShape : usualShape(annotations);
  const setShape = (next: 'axis' | 'rotated') => {
    setPickedShape(next);
    shapeChoice.save(next);
  };
  /** 한 번만 하는 안내: 박스 안에서 끌기 시작한 때(편집기를 연 뒤 한 번), 너무 짧게 끈 때(사진마다 한 번) */
  const saidOver = useRef(false);
  const saidSmall = useRef<string | null>(null);
  const reopenedByDraft = useRef(false);
  const gesture = useRef<{
    start: Point;
    box?: Box;
    corner: Corner | null;
    proposal?: boolean;
    rotate?: boolean;
    opposite?: boolean;
    grab: { x: number; y: number };
  } | null>(null);
  const [managingClasses, setManagingClasses] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const stageSize = useStageSize(stage);
  // 편집 칸(사진 띠, 사진, 옆 막대)은 남은 화면 높이를 채운다. 아래 `다음` 막대 자리는 남긴다.
  const fit = useRef<HTMLDivElement>(null);
  useFitHeight(fit, { reserve: FOOTBAR_RESERVE });
  // 양옆 칸은 사진 칸이 창 폭의 55%보다 좁아지면 접힌다 (도우미 창을 연 1366 폭 등)
  const panels = useEditorPanels(fit);
  const pendingFocus = useRef<string | null>(null);
  const hasPrelabel = Boolean(projectQuery.data?.latestPrelabelJobId);

  const photo = photos[cur];
  const { query, more } = useEditorDataset(projectId, photo?.id);
  const received = receivedCount(dataset);
  const stalePhoto =
    !!dataset.more && cur >= dataset.more.fresh && !dataset.more.ahead?.[photo?.id ?? ''];
  const retryList =
    dataset.more && more.isError && !more.isFetching ? () => void more.refetch() : undefined;
  const currentPhoto = useRef(photo?.id);
  currentPhoto.current = photo?.id;
  /** 회전 박스는 원본 픽셀 크기를 알아야 계산한다 */
  const pixelSize = useMemo(
    () => (photo?.original ? { width: photo.original.width, height: photo.original.height } : null),
    [photo?.original],
  );
  /** 먼저 보일 줄인 사진과 확대하면 받을 원본 해상도 */
  const renditions = useMemo(() => (photo ? photoRenditions(photo) : { base: '' }), [photo]);
  const [armed, setArmed] = useState(false);
  const assist = useAssistLeave();
  const canLabel = Boolean(
    projectQuery.data && (projectQuery.data.access?.actions.includes('label') ?? true),
  );
  const assisting = armed && canLabel;
  const [assistBusy, setAssistBusy] = useState(false);
  const image = useStagePhoto(photo?.id, renditions.base, !assisting && !photo?.inputIssue);
  const [draftPhoto, setDraftPhoto] = useState<string | null>(null);
  const separateDrafts = !!photo && draftPhoto === photo.id && panels.side !== 'closed';
  const confirmRules = useRef<ConfirmRules>(null!);
  const review = useProposalReview({
    projectId,
    photoId: photo?.id,
    enabled: hasPrelabel && !assisting && image.ready,
    paused: hideBoxes || separateDrafts,
    directionEnabled,
    notify: (reason) =>
      toast(
        currentPhoto.current === photo?.id
          ? reason
          : E.previousReview(positionOf(dataset, cur), reason),
      ),
    // 사전 박스 검수를 보내기 전에 이 사진의 박스 변경을 저장한다 (같은 리비전으로 보내게).
    settle: async () => {
      if (!photo) return { ok: false };
      // 화면에 보이는 박스가 아직 저장되지 않았거나 그리는 중이면 제안 검수로도 사진을 확인하지 않는다.
      if (unfinished()) return { ok: false };
      const had = edits.hasChanges(photo.id);
      const ok = await edits.flush(photo.id);
      if (!had || !ok) return { ok };
      // 사진 이동 후에도 저장한 사진의 리비전을 쓴다. 화면의 refetch는 다음 사진을 가리킬 수 있다.
      const data = cache.getQueryData<Dataset>(keys.dataset(projectId));
      return {
        ok,
        revision: data?.kind === 'detection' ? data.annotations[photo.id]?.revision : undefined,
      };
    },
    rules: confirmRules,
    stagePx: stageSize.read,
  });
  const offer = useBoxOffer(
    projectId,
    photo,
    photo && annotations[photo.id],
    !!photo && edits.hasChanges(photo.id),
  );
  const boxes = offer?.boxes ?? (photo ? edits.boxesOf(photo.id) : []);
  // 이 사진의 불량 표시를 지우는 요청을 맡았으면 지울 표시로 확대하고 윤곽을 표시 바깥에 그린다.
  const removed = useRemovedMarks(
    photo?.id,
    pixelSize &&
      boxes.map((b) => ({
        x: (b.x * pixelSize.width) / 100,
        y: (b.y * pixelSize.height) / 100,
        width: (b.w * pixelSize.width) / 100,
        height: (b.h * pixelSize.height) / 100,
      })),
  );
  const selectedBox = boxes.find((b) => b.id === sel) ?? null;
  const addedBox = added && added.photoId === photo?.id ? added.box : null;
  const handPicked = held?.by === 'hand' && held.id === sel ? selectedBox : null;
  const justDrawn = held?.by === 'drawn' && held.id === sel ? selectedBox : null;
  const cls = handPicked?.cls ?? (classes.includes(pickedClass) ? pickedClass : (classes[0] ?? ''));
  const reduced = useReducedPhoto({ projectId, photoId: photo?.id, ready: image.ready });
  const status = edits.statusFor(photo?.id ?? '');
  const conflict = status.kind === 'error' && status.code === 'revision_conflict';
  const reloadFailed = status.kind === 'error' && status.code === 'annotation_reload_failed';
  /** 종류 목록에서 없어진 종류의 박스. 저장하지 못했고, 화면이 종류를 묻는다. */
  const gone = photo && edits.hasChanges(photo.id) ? goneKinds(boxes, classes) : [];
  /** 사진을 아직 받는 중이다 (받지 못했으면 사진 자리에 그 이유와 다시 불러오는 단추가 있다) */
  const loading =
    Boolean(photo) && !photo?.inputIssue && !assisting && !image.ready && !image.failed;
  const act = useOneConfirmPerAct({
    photoId: photo?.id,
    ready: image.ready,
    marks: 'boxes',
    say: toast,
  });
  // 저장이 거절되어 다른 사람이 바꾼 박스가 나오면, 이어 누른 C가 보지 않은 그 박스를 확인하지 않게 다시 센다.
  const { changed } = act;
  const renewals = photo ? edits.renewals(photo.id) : 0;
  useLayoutEffect(() => {
    if (photo?.id && renewals) changed(photo.id);
  }, [changed, photo?.id, renewals]);
  const shownBoxes = useRef<{ id: string; boxes: Box[] } | null>(null);
  useLayoutEffect(() => {
    const before = shownBoxes.current;
    shownBoxes.current = photo ? { id: photo.id, boxes } : null;
    if (!photo || before?.id !== photo.id || before.boxes === boxes || edits.ownBoxes(photo.id))
      return;
    const own = review.ownBoxes.current;
    if (own?.id === photo.id && own.revision === edits.revisionOf(photo.id)) return;
    const marks = (list: Box[]) =>
      JSON.stringify(list.map(({ cls, x, y, w, h, rotated }) => [cls, x, y, w, h, rotated]));
    if (marks(before.boxes) !== marks(boxes)) changed(photo.id);
  });
  confirmRules.current = {
    boxes: () => (photo ? edits.boxesOf(photo.id).length : 0),
    refused: act.refused,
    noDefect: reduced.pass,
    spend: act.spend,
    changed: act.changed,
  };
  const outdated = stalePhoto || (reloadFailed && status.photoId === photo?.id);
  const awaitingProposals =
    hasPrelabel && (!review.view || review.query.isError || review.query.isFetching);
  const busy =
    assistBusy ||
    stalePhoto ||
    reloadFailed ||
    managingClasses ||
    review.busy ||
    (!photo?.inputIssue && !assisting && !image.ready);
  const missingReview = hasPrelabel && (!review.view || review.query.isError);
  const unavailable = !!photo?.inputIssue || busy || hideBoxes || (!assisting && missingReview);
  const stageLocked = unavailable || separateDrafts || removed.locked || !!offer;
  const editingProposal = Boolean(review.editBox);
  /** 그리지 못하는 다른 까닭이 있다. 여기서 따로 말하지 않는다. */
  const saidElsewhere = Boolean(
    photo?.inputIssue || outdated || managingClasses || hideBoxes || separateDrafts || !cls,
  );
  /** 지금 끈 것을 받지 않지만 기다리면 풀리는 이유 */
  const early: EarlyCause | null = saidElsewhere
    ? null
    : loading
      ? 'photo'
      : review.busy
        ? 'saving'
        : missingReview && !assisting && !review.query.isError
          ? 'prelabel'
          : null;
  /** 아래의 문장 옆에, 다른 사람이 바꾼 사진에서 저장된 박스를 고친 내용을 버렸다는 문장: 이 사진이 열려 있는 동안만 보인다. */
  const lostHere = photo && edits.lostIn(photo.id) ? photo.id : null;
  const drawnEarly = useDrawnEarly(
    photo?.id,
    lostHere
      ? {
          photoId: lostHere,
          text: L.storedDropped,
          seen: () => edits.seenLost(lostHere),
        }
      : null,
  );
  const droppedLine = drawnEarly.line;
  /** 옆 칸이 말하는 이유. 접으면 말하는 곳이 없어, 끈 때 알림으로 말한다. */
  const foldedCause: FoldedCause | null =
    panels.side !== 'closed' || saidElsewhere || early || assisting
      ? null
      : editingProposal
        ? 'editing'
        : missingReview && review.query.isError
          ? 'failed'
          : null;
  const refusedDrag = useRefusedDrag<EarlyCause | FoldedCause>((cause) => {
    if (cause === 'editing' || cause === 'failed') toast(L.foldedDrag[cause]);
    else drawnEarly.tell(positionOf(dataset, cur), cause);
  });
  useHoldEditor(
    edits.pending ||
      editingProposal ||
      assistBusy ||
      review.busy ||
      !!draft ||
      !!addedBox ||
      !!offer,
  );
  useClaimedPhoto(photo?.id, {
    shown: image.ready,
    unsaved: edits.pending || editingProposal,
    revision: (photo && annotations[photo.id]?.revision) ?? 0,
  });
  const locked = stageLocked || editingProposal;
  // 그리는 사이에 이름표 확인 요청이 열려 저장이 거절되면, 고칠 수는 없어도 거절된 변경은 되돌릴 수 있다.
  const undoLocked =
    locked &&
    !(
      photo &&
      status.kind === 'error' &&
      status.code === 'label_request_open' &&
      status.photoId === photo.id &&
      edits.hasChanges(photo.id) &&
      !unavailable &&
      !separateDrafts &&
      !editingProposal
    );
  useEffect(() => {
    if (!editingProposal) return;
    // E로 제안 수정을 시작할 때 이전에 고른 사람 박스로 키 입력이 가지 않게 한다.
    setSel(null);
    stage.current
      ?.querySelector<HTMLButtonElement>('.proposal.editing')
      ?.focus({ preventScroll: true });
  }, [editingProposal]);

  const reviewed = (id: string) => Boolean(annotations[id]?.reviewed);
  const list = queue.order(
    unreviewedOnly ? photos.filter((p) => !reviewed(p.id) || p.id === photo?.id) : photos,
    (p) => p.id,
  );
  const listIndex = list.findIndex((p) => p.id === photo?.id);
  const draftHost = {
    projectId,
    task: 'detection' as const,
    turned: usualShape(annotations) === 'rotated',
    photo,
    size: pixelSize,
    classes,
    activeClass: cls,
    canLabel,
    blocked: Boolean(unavailable || assisting || editingProposal || removed.locked),
    selectedBoxId: selectedBox?.id ?? null,
    upcoming: () => list.slice(listIndex + 1).filter((p) => !p.inputIssue && !reviewed(p.id)),
    hasLabels: boxes.length > 0,
    savedLabels: (id: string, revision: number) => {
      const saved = annotations[id];
      return saved?.revision === revision ? saved.boxes.length : ('unknown' as const);
    },
    reviewed: photo ? reviewed(photo.id) : false,
    settle: async () => {
      if (!photo || !(await edits.flush(photo.id))) return null;
      const d = cache.getQueryData<Dataset>(keys.dataset(projectId));
      return d?.kind === 'detection' ? (d.annotations[photo.id]?.revision ?? 0) : null;
    },
    accepted: async (revision: number, accepted: LabelDraft[]) => {
      if (!photo?.original) return;
      const size = photo.original;
      const before = edits.boxesOf(photo.id);
      reopenedByDraft.current = reviewed(photo.id);
      edits.recordAccepted(photo.id, { boxes: before, reviewed: reviewed(photo.id) }, revision);
      const added = accepted.map((d) => ({
        id: d.id,
        cls: d.cls,
        x: (100 * d.x) / size.width,
        y: (100 * d.y) / size.height,
        w: (100 * d.w) / size.width,
        h: (100 * d.h) / size.height,
      }));
      storeWrite<Dataset>(
        cache,
        keys.dataset(projectId),
        (d) =>
          d?.kind === 'detection'
            ? {
                ...d,
                annotations: {
                  ...d.annotations,
                  [photo.id]: { revision, reviewed: false, boxes: [...before, ...added] },
                },
              }
            : d,
        { newer: newerPhoto(photo.id, revision) },
      );
      await query.refetch();
      if (review.batch) await review.query.refetch();
    },
    photoById: (id: string) => photos.find((p) => p.id === id),
    openPhoto: (id: string) => void goToId(id),
    notify: (message: string) => {
      toast(reopenedByDraft.current ? L.reopenedByDraft(positionOf(dataset, cur)) : message);
      reopenedByDraft.current = false;
    },
    keysPaused:
      assisting ||
      assistBusy ||
      outdated ||
      hideBoxes ||
      awaitingProposals ||
      Boolean(review.batch),
  };
  const drafts = useLabelDrafts(draftHost);

  useEffect(() => {
    if (sel === null) setHeld(null);
  }, [sel]);
  const pickBox = (id: string, by: 'hand' | 'drawn') => {
    setSel(id);
    setHeld({ id, by });
  };
  const boxNumber = (id: string) => boxes.findIndex((b) => b.id === id) + 1;

  const left = useLeftUnconfirmed({
    projectId,
    current: photo?.id,
    settle: async (id) => {
      await edits.flush(id);
      return !edits.conflicted(id);
    },
    describe: (id) => {
      const data = cache.getQueryData<Dataset>(keys.dataset(projectId));
      const saved = data?.kind === 'detection' ? data.annotations[id] : undefined;
      const number = positionOf(
        dataset,
        photos.findIndex((p) => p.id === id),
      );
      if (!canLabel || !number || !saved?.boxes.length || saved.reviewed) return null;
      return {
        number,
        content: JSON.stringify(saved.boxes),
        message: L.leftBoxes(number, saved.boxes.length),
      };
    },
    open: (id) => void goToId(id),
  });

  const focusBox = (id: string) => {
    stage.current
      ?.querySelector<HTMLButtonElement>(`[data-key="bx-${CSS.escape(id)}"]`)
      ?.focus({ preventScroll: true });
  };

  // 그린 직후에는 박스를 화면에 추가한 뒤에야 초점을 줄 수 있다.
  useEffect(() => {
    if (pendingFocus.current) {
      focusBox(pendingFocus.current);
      pendingFocus.current = null;
    }
  });

  const goToId = async (id: string | undefined) => {
    if (assistBusy || !id || !photo || id === photo.id) return;
    // 이 사진의 남은 변경은 지금 보낸다 (기다리지 않고 넘긴다. 저장은 사진마다 이어진다).
    if (assisting && !(await assist.leave(photo.file))) return;
    void left(photo.id);
    if (addedBox) toast(L.addedDropped);
    setAdded(null);
    gesture.current = null;
    setDraft(null);
    setDraftPhoto(null);
    setPhotoId(id);
    setSel(null);
  };
  const travel = usePhotoJump(
    projectId,
    dataset,
    cur,
    unreviewedOnly,
    (id) => void goToId(id),
    () => setUnreviewedOnly(false),
    toast,
  );
  useEditorPhoto(photo?.id, (id) => void goToId(id));
  /** 띠에 보이는 목록에서 앞뒤로 */
  const step = (d: 1 | -1) =>
    queue.recommended ? goToId(list[listIndex + d]?.id) : travel.step(d);

  /**
   * 이 동작으로 확인한 사진이 확인 전이 되면 한 줄로 알린다. 사전 박스가 있는 사진은 박스를 저장하면 언제나 확인
   * 전이 되고(reviewedToSend), 확인됨이던 단계로 되돌려도 그렇다. 그 밖의 되돌리기는 그 단계의 확인 상태를 따른다.
   */
  const sayReopened = (was: boolean) => {
    if (!photo) return;
    const now = edits.reviewedNow(photo.id);
    if (review.batch ? was || now : was && !now) toast(L.reopened(positionOf(dataset, cur)));
  };
  const setBoxes = (next: Box[], group?: string) => {
    if (!photo) return;
    const was = edits.reviewedNow(photo.id);
    edits.change(photo.id, next, group);
    sayReopened(was);
  };

  const newBox = (r: Rect): Box => {
    const plain: Box = { id: crypto.randomUUID(), cls, ...r };
    return shape === 'rotated' && pixelSize ? toRotatedBox(plain, pixelSize) : plain;
  };

  /** 새 박스를 저장한다. by가 hand면(놓은 박스를 직접 옮긴 때) 이어서 누르는 키도 그 박스를 바꾼다. */
  const storeBox = (b: Box, by: 'hand' | 'drawn', group?: string) => {
    if (!photo) return;
    if (review.batch && !locked) {
      // 사전 박스가 있는 사진은 직접 그린 박스도 검수 기록(직접 추가 수)에 남긴다.
      const was = edits.reviewedNow(photo.id);
      void review.addBox(b).then((ok) => {
        // 검수 기록이 받지 않은 박스도 화면에서 없애지 않는다: 이 사진의 변경으로 저장하고, 안 되면 그 이유를 보인다.
        if (!ok) edits.change(photo.id, [...edits.boxesOf(photo.id), b]);
        if (currentPhoto.current !== photo.id) return;
        sayReopened(was);
        pendingFocus.current = b.id;
        pickBox(b.id, by);
      });
      return;
    }
    setBoxes([...boxes, b], group);
    pendingFocus.current = b.id;
    pickBox(b.id, by);
  };

  const addBox = (r: Rect) => {
    if (locked || !cls || !photo) return;
    storeBox(newBox(r), 'drawn');
  };

  /** `+ 박스 추가`: 화면에만 놓는다. 옮기거나 크기를 바꾸거나 Enter를 눌러야 저장한다. */
  const placeBox = () => {
    if (locked || !cls || !photo) return;
    const box = addedBox ?? newBox(KEYBOARD_BOX);
    setAdded({ photoId: photo.id, box });
    pendingFocus.current = box.id;
    pickBox(box.id, 'hand');
  };
  const storeAdded = (box: Box, by: 'hand' | 'drawn', group?: string) => {
    setAdded(null);
    storeBox(box, by, group);
  };
  const dropAdded = () => {
    setAdded(null);
    setSel(null);
  };

  const point = (e: PointerEvent): Point =>
    displayPoint(e.clientX, e.clientY, e.currentTarget.getBoundingClientRect());

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    const pressed =
      e.target instanceof HTMLElement ? e.target.closest<HTMLButtonElement>('button.box') : null;
    const own = Boolean(review.editBox) && pressed?.dataset.proposalId === review.editBox?.id;
    refusedDrag.press(e, early ?? (own ? null : foldedCause));
    if (stageLocked || !cls || !e.isPrimary || e.button !== 0) return;
    // Shift를 누른 채 끌면 다른 박스 안에서도 새 박스를 그린다. 회전 손잡이에서는 15° 단위로 맞추는 키다.
    const over =
      e.shiftKey &&
      !review.editBox &&
      !(e.target instanceof HTMLElement && e.target.classList.contains('rotate-handle'));
    const target = over ? null : pressed;
    const proposalId = target?.dataset.proposalId;
    if (review.editBox && proposalId !== review.editBox.id) return;
    const size = review.size;
    const proposal = proposalId ? review.ordered.find((p) => p.id === proposalId) : undefined;
    const box =
      proposal && size
        ? review.editBox?.id === proposal.id
          ? review.editBox
          : proposalBox(proposal, size)
        : [...boxes, ...(addedBox ? [addedBox] : [])].find((b) => b.id === target?.dataset.boxId);
    const handle = !over && e.target instanceof HTMLElement ? e.target : null;
    const rotate = Boolean(handle?.classList.contains('rotate-handle')) && Boolean(box?.rotated);
    const corner: Corner | null = handle?.classList.contains('resize-handle')
      ? 'se'
      : ((handle?.dataset.corner as Corner | undefined) ?? null);
    if (box && !proposal) pickBox(box.id, 'hand');
    else setSel(null);
    target?.focus({ preventScroll: true });
    const start = point(e);
    gesture.current = {
      start,
      box,
      corner,
      proposal: Boolean(proposal),
      rotate,
      opposite: handle?.dataset.side === 'bottom',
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
      return rotateBoxTo(box, p, pixelSize, e.shiftKey ? 15 : undefined, action.opposite);
    if (action.corner)
      return resizeBox(box, action.corner, { dx, dy, pointer: p, grab: action.grab }, pixelSize);
    return moveBox(box, dx, dy, pixelSize);
  };

  /** 누른 자리에서 화면의 몇 px을 옮겼는가 */
  const travelled = (e: PointerEvent<HTMLDivElement>, start: Point) => {
    const bounds = e.currentTarget.getBoundingClientRect();
    const end = point(e);
    return {
      dx: (Math.abs(end.x - start.x) * bounds.width) / 100,
      dy: (Math.abs(end.y - start.y) * bounds.height) / 100,
    };
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const action = gesture.current;
    if (!e.isPrimary || !action) return;
    setDraft(changedBox(e));
    if (saidOver.current || !action.box || action.proposal || action.corner || action.rotate)
      return;
    const { dx, dy } = travelled(e, action.start);
    if (Math.max(dx, dy) < DRAG_PX) return;
    saidOver.current = true;
    toast(L.drawOver);
  };
  const clearGesture = () => {
    refusedDrag.cancel();
    gesture.current = null;
    setDraft(null);
  };
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    refusedDrag.release(e, gesture.current ? early : null);
    if (!e.isPrimary || !gesture.current) return;
    if (stageLocked || (editingProposal && !gesture.current.proposal)) return clearGesture();
    const { box, start, proposal } = gesture.current;
    const rect = changedBox(e);
    const { dx, dy } = travelled(e, start);
    clearGesture();
    if (!rect) return;
    if (box && proposal) {
      // 사전 박스를 끌거나 크기를 바꾸면 수정 중이 되고, Enter 또는 단추로 채택한다.
      if (dx || dy) review.editProposal(box.id, { ...box, ...rect });
      else review.select(box.id);
    } else if (box) {
      if ((dx || dy) && box.id === addedBox?.id) storeAdded({ ...box, ...rect }, 'hand');
      else if (dx || dy) setBoxes(boxes.map((b) => (b.id === box.id ? { ...b, ...rect } : b)));
    } else if (dx >= DRAG_PX && dy >= DRAG_PX) addBox(rect);
    else if (Math.max(dx, dy) >= 1 && saidSmall.current !== photo?.id) {
      saidSmall.current = photo?.id ?? null;
      toast(L.tooSmallBox);
    }
  };

  const removeBox = (id: string) => {
    const confirmed = !!photo && edits.reviewedOf(photo.id);
    setBoxes(boxes.filter((b) => b.id !== id));
    setSel(null);
    toast(
      boxes.length > 1
        ? M.boxDeleted
        : confirmed
          ? L.emptiedConfirmed(positionOf(dataset, cur))
          : S.emptyBoxes(positionOf(dataset, cur)),
    );
  };

  /**
   * 직접 고른 박스: 화살표 1 px(Shift 10 px), Ctrl·Alt+화살표 크기, 쉼표·마침표 회전, Delete 삭제, Esc 선택 해제.
   * 방금 그렸거나 Tab으로 지나가는 박스는 바꾸지 않고, 바꾸려면 먼저 고르라고 알린다.
   */
  const onBoxKey = (e: KeyboardEvent, id: string) => {
    const placed = addedBox?.id === id ? addedBox : null;
    const b = placed ?? boxes.find((x) => x.id === id);
    if (!b || locked || e.metaKey) return;
    if (placed && e.key === 'Enter') {
      e.preventDefault();
      // `+ 박스 추가`를 누른 Enter를 떼지 않은 채로는 저장하지 않는다.
      if (!e.repeat) storeAdded(placed, 'drawn');
      return;
    }
    const px = stageSize.read();
    const moved = isArrowKey(e.key)
      ? px &&
        nudgeByScreen(b, e.key, { shift: e.shiftKey, resize: e.ctrlKey || e.altKey }, pixelSize, px)
      : !e.ctrlKey && !e.altKey
        ? turnKey(b, e.key, e.shiftKey, pixelSize, directionEnabled)
        : null;
    const remove = e.key === 'Delete' || e.key === 'Backspace';
    if (!moved && !remove) return;
    e.preventDefault();
    const group = `${isArrowKey(e.key) ? 'nudge' : 'turn'}:${b.id}`;
    if (placed) {
      if (moved) storeAdded(moved, 'hand', group);
      else dropAdded();
    } else if (handPicked?.id !== b.id) {
      if (!e.repeat) toast(L.pickFirst(boxNumber(b.id)));
    } else if (moved)
      setBoxes(
        boxes.map((x) => (x.id === b.id ? moved : x)),
        group,
      );
    else removeBox(b.id);
  };

  const pickClass = (c: string, target: Box | null = selectedBox) => {
    setCls(c);
    if (added && addedBox && !target) setAdded({ ...added, box: { ...addedBox, cls: c } });
    if (!target || target.cls === c) return;
    toast(L.classChanged(boxNumber(target.id), c));
    setBoxes(boxes.map((x) => (x.id === target.id ? { ...x, cls: c } : x)));
  };
  /** 번호 키: 직접 고른 박스가 있으면 그 박스를, 아니면 다음에 그릴 박스의 종류만 바꾼다. */
  const classKey = (c: string) => {
    pickClass(c, handPicked);
    if (justDrawn) toast(L.classNext(c, boxNumber(justDrawn.id), justDrawn.cls));
  };

  const undoStep = (redo: boolean) => {
    if (!photo) return;
    if (addedBox && !redo) return dropAdded();
    const was = edits.reviewedNow(photo.id);
    const done = redo ? edits.redo(photo.id) : edits.undo(photo.id);
    if (done) sayReopened(was);
    if (done) setSel((s) => (edits.boxesOf(photo.id).some((b) => b.id === s) ? s : null));
  };

  /** 그리는 중이거나 놓아 둔 박스가 있으면 확인하지 않는다: 화면에 보이는 박스가 빠진 채 확인된다. */
  const unfinished = () => {
    const reason = gesture.current ? S.drawing : addedOpen.current ? L.addedFirst : null;
    if (reason) toast(reason);
    return reason !== null;
  };

  /** 사전 박스가 있는 사진의 확인 (C와 옆 칸의 단추). 세지 않는 누름과 줄여 본 사진의 물음은 저장하는 쪽이 묻는다. */
  const confirmProposals = (store: () => Promise<Confirmed | null>) => {
    if (!photo || locked || !review.batch || review.ordered.length || unfinished()) return;
    const id = photo.id;
    const number = positionOf(dataset, cur);
    const say = (n: number) => toast(n ? L.confirmedBoxes(number, n) : board.markedNone(number));
    // 이미 확인한 사진은 다시 보내지 않는다. 옆 칸을 접었으면 그 상태를 말하는 곳이 없어 한 줄로 답한다.
    if (review.view?.photo.reviewed && review.batch.confirmedAt && !edits.hasChanges(id)) {
      if (panels.side === 'closed') say(review.view.photo.boxes.length);
      return;
    }
    const next = nextEditorPhoto(list, listIndex, unreviewedOnly ? reviewed : undefined);
    void store().then((saved) => {
      if (!saved || currentPhoto.current !== id) return;
      say(saved.boxes);
      if (!queue.recommended) travel.step(1, true);
      else if (next) void goToId(next);
    });
  };

  const confirmBoxes = () => {
    if (loading) return toast(L.loading);
    if (gone.length) return toast(L.kindFirst);
    if (!photo || locked) return;
    if (review.batch) return confirmProposals(review.confirmByKey);
    if (awaitingProposals) return;
    if (edits.reviewedOf(photo.id) || !edits.boxesOf(photo.id).length || unfinished()) return;
    if (act.refused()) return;
    act.spend();
    const id = photo.id;
    const next = nextEditorPhoto(list, listIndex, unreviewedOnly ? reviewed : undefined);
    void edits.confirm(id, 'boxes').then((ok) => {
      if (!ok || currentPhoto.current !== id) return;
      const data = cache.getQueryData<Dataset>(keys.dataset(projectId));
      const saved = data?.kind === 'detection' ? data.annotations[id] : undefined;
      // 저장하는 동안 박스를 또 바꿨으면 아직 확인 전이다. 이 사진에 머문다.
      if (!saved?.reviewed || !saved.boxes.length) return;
      toast(L.confirmedBoxes(positionOf(dataset, cur), saved.boxes.length));
      if (!queue.recommended) travel.step(1, true);
      else if (next) void goToId(next);
    });
  };

  const markNoDefect = () => {
    if (loading) return toast(L.loading);
    if (!photo || locked) return;
    if (unfinished()) return;
    if (awaitingProposals || review.ordered.length > 0) return toast(E.noDefectBlocked);
    if (edits.boxesOf(photo.id).length > 0) return toast(E.hasBoxes);
    // 사전 박스가 있는 사진에서는 저장하는 쪽(review.confirm)이 같은 것을 묻는다.
    if (!review.batch) {
      if (act.refused() || !reduced.pass()) return;
      act.spend();
    }
    const id = photo.id;
    setSel(null);
    const next = nextEditorPhoto(list, listIndex, unreviewedOnly ? reviewed : undefined);
    // 제안 유무와 관계없이 확인을 저장한 뒤에만 다음 사진으로 이동한다.
    const save = review.batch ? review.confirm() : edits.confirm(id, 'none');
    void save.then((ok) => {
      if (!ok || currentPhoto.current !== id) return;
      const saved = cache.getQueryData<Dataset>(keys.dataset(projectId));
      if (
        !review.batch &&
        (saved?.kind !== 'detection' ||
          !saved.annotations[id]?.reviewed ||
          saved.annotations[id]?.boxes.length)
      )
        return;
      toast(board.markedNone(positionOf(dataset, cur)));
      if (!queue.recommended) travel.step(1, true);
      else if (next) void goToId(next);
    });
  };

  // 모든 사진 편집 화면에 같은 키 (검토 4장 4번): [ ] 사진, 1–9 종류, Ctrl+Z 되돌리기, Shift+N 불량 없음, Esc, O
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (assistBusy || e.defaultPrevented || editorKeysBlocked(e.target) || !photo) return;
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();
      if (mod && !e.altKey && (key === 'z' || key === 'y')) {
        e.preventDefault();
        if (!undoLocked) undoStep(key === 'y' || e.shiftKey);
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
          classKey(c);
        }
      } else if (e.key === 'N' && e.shiftKey && (!locked || loading)) {
        e.preventDefault();
        markNoDefect();
      } else if (key === 'c' && !assisting) {
        e.preventDefault();
        confirmBoxes();
      } else if (key === 'o' && !e.shiftKey && !assisting) {
        e.preventDefault();
        clearGesture();
        setHideBoxes((v) => !v);
      } else if (e.key === 'Escape' && (addedBox || sel)) {
        e.preventDefault();
        dropAdded();
        (document.activeElement as HTMLElement | null)?.blur?.();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  useLayoutEffect(() => {
    if (stage.current) arrangeCaptions(stage.current, sel, hover);
  });
  if (!photo) return null;

  const server = dataset.readiness;
  const doneN = dataset.more
    ? (server?.reviewed ?? reviewedCount(dataset))
    : dataset.photos.filter((p) => reviewed(p.id)).length;
  const total = totalPhotos(dataset);
  const readiness = dataset.inputIssues
    ? { ready: false, reason: W.format.blocked(dataset.inputIssues.total) }
    : (server ?? detectionReadiness(dataset));
  const warnings = server
    ? server.warnings.map(({ cls: c, count }) => ({
        id: c,
        tone: 'warn' as const,
        title: c,
        body: M.fewerBoxes(c, count),
      }))
    : detectionWarnings(dataset);
  const keyRows = [
    ...boxKeyRows({
      rotated: shape === 'rotated' || boxes.some((b) => b.rotated),
      direction: directionEnabled,
      proposals: Boolean(review.batch),
      viewOnly: separateDrafts,
    }),
    ...(drafts.enabled && !review.batch && !missingReview ? draftKeyRows('detection') : []),
  ];

  const chips = (
    <div className="chips field-control" role="group" aria-label={M.classLabel}>
      {classes.map((c, i) => (
        <button
          key={c}
          type="button"
          className="chip class-chip"
          aria-pressed={cls === c}
          title={`${c} (${i + 1})`}
          aria-label={c}
          disabled={Boolean(locked)}
          onClick={() => pickClass(c)}
        >
          <i style={{ background: classColor(classes, c) }} aria-hidden="true" />
          {shortLabel(c, classes)}
        </button>
      ))}
    </div>
  );

  const saveLine = (
    <SaveLine
      status={status}
      currentId={photo.id}
      pending={reload.isPending}
      kindAction={
        status.kind !== 'error' || status.code !== KIND_GONE
          ? null
          : status.photoId !== photo.id
            ? L.openPhoto(
                positionOf(
                  dataset,
                  photos.findIndex((p) => p.id === status.photoId),
                ),
              )
            : panels.side === 'closed'
              ? L.kindChoose
              : null
      }
      onRetry={() => {
        if (status.kind !== 'error') return;
        if (status.code === KIND_GONE) {
          if (photo.id !== status.photoId) void goToId(status.photoId);
          else if (panels.side === 'closed') panels.toggleSide();
        } else if (conflict) {
          if (photo.id !== status.photoId && photos.some((p) => p.id === status.photoId))
            void goToId(status.photoId);
          else edits.clearError(status.photoId);
        } else if (reloadFailed)
          reload.mutate(status.photoId, {
            onSuccess: () => {
              act.changed(status.photoId);
              edits.clearError(status.photoId);
            },
          });
        else void edits.flush(status.photoId);
      }}
    />
  );
  return (
    <>
      <BoxExitGuard edits={edits} />
      {offer && (
        <div className="mask-recovery" role="alert">
          <p>{offer.changed ? BR.changed : offer.boxes ? BR.preview : BR.title}</p>
          <div className="row">
            {offer.canSave && (
              <Button
                size="sm"
                variant="primary"
                disabled={unavailable || separateDrafts || removed.locked}
                onClick={() =>
                  offer.boxes ? edits.restore(photo.id, offer.boxes, offer.copy) : offer.show()
                }
              >
                {offer.boxes ? BR.save : BR.restore}
              </Button>
            )}
            <Button size="sm" onClick={() => void offer.discard()}>
              {BR.discard}
            </Button>
          </div>
        </div>
      )}
      <EditorFile target={fileSlot} file={photo.file} />
      <div className="det" ref={fit} data-strip={panels.strip} data-side={panels.side}>
        {panels.strip === 'closed' ? (
          <StripRail
            position={lightbox.position(positionOf(dataset, cur), total)}
            onExpand={panels.toggleStrip}
          />
        ) : (
          <EditorStrip
            onCollapse={panels.collapsible ? panels.toggleStrip : undefined}
            orderControl={queue.control}
            list={list}
            allCount={received}
            retry={retryList}
            total={total}
            loaded={!dataset.more}
            currentId={photo.id}
            changing={edits.hasChanges(photo.id)}
            unreviewedOnly={unreviewedOnly}
            reviewed={reviewed}
            onFilter={setUnreviewedOnly}
            onPick={goToId}
            onJump={travel.jump}
            flag={(p: Photo) => {
              const a = annotations[p.id];
              if (a?.reviewed)
                return (
                  <>
                    <CheckIcon size={10} /> {a.boxes.length}
                  </>
                );
              return a?.boxes.length ? (
                <span className="unconfirmed">{a.boxes.length}</span>
              ) : undefined;
            }}
            ariaLabel={(p: Photo) => {
              const n = annotations[p.id]?.boxes.length;
              return `${p.file}${reviewed(p.id) ? M.reviewedAria : n ? L.openBoxesAria(n) : ''}`;
            }}
            label={M.photoList}
          />
        )}

        <div className="det-main">
          {/* 사진 위 한 줄: 사진 추가 · 되돌리기 · 보조 도구 ……… 이전 · 다음 (editor-frame.css) */}
          {server && (
            <div className="navrow det-add">
              <Button onClick={onPick} disabled={Boolean(busy) || uploading}>
                {M.addPhotos}
              </Button>
            </div>
          )}
          <UndoRedo
            undo={() => undoStep(false)}
            redo={() => undoStep(true)}
            canUndo={edits.canUndo(photo.id) || addedBox !== null}
            canRedo={edits.canRedo(photo.id)}
            undoSteps={edits.undoSteps(photo.id)}
            redoSteps={edits.redoSteps(photo.id)}
            disabled={Boolean(undoLocked)}
          />
          {/* 좁은 화면: 종류 선택만 사진 위에 고정하고 나머지 편집 막대는 사진 아래로 내린다 */}
          <div className="det-toolbar">{chips}</div>
          <AssistEditor
            key={photo.id}
            project={projectId}
            photo={photo}
            viewKey={'detection-editor:' + photo.id}
            classes={classes}
            revision={annotations[photo.id]?.revision ?? 0}
            label={cls}
            allowed={canLabel}
            active={assisting}
            acceptPending={assist.pending}
            note={assist.note}
            changed={edits.hasChanges(photo.id)}
            onMode={setArmed}
            onBusy={setAssistBusy}
            disabled={Boolean(locked || edits.pending || review.batch)}
            onRefused={(cause) => {
              if (!(
                outdated ||
                hideBoxes ||
                separateDrafts ||
                editingProposal ||
                review.batch ||
                removed.locked
              ))
                drawnEarly.tell(positionOf(dataset, cur), cause);
            }}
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
              edits.recordAccepted(photo.id, { boxes, reviewed: reviewed(photo.id) }, revision);
              if (reviewed(photo.id)) toast(L.reopenedByAssist(positionOf(dataset, cur)));
              storeWrite<Dataset>(
                cache,
                keys.dataset(projectId),
                (d) =>
                  d?.kind === 'detection'
                    ? {
                        ...d,
                        annotations: {
                          ...d.annotations,
                          [photo.id]: { revision, reviewed: false, boxes: [...boxes, accepted] },
                        },
                      }
                    : d,
                { newer: newerPhoto(photo.id, revision) },
              );
              await query.refetch();
            }}
          >
            <ZoomStage
              {...reduced.stageProps}
              key={removed.stageKey}
              initialFrame={removed.frame}
              toolbarEnd={removed.steps}
              image={pixelSize}
              src={renditions.base}
              baseLongSide={renditions.baseLongSide}
              detailSrc={renditions.detail}
              pixels={photoPixels(photo)}
              alt={photo.file}
              name={photo.file}
              mode="editor"
              stable
              notice={
                image.notice ??
                (queue.reason(photo.id) || hideBoxes || (reduced.notice && !boxes.length) ? (
                  <>
                    {!boxes.length && reduced.notice}
                    {queue.reason(photo.id) && <p>{queue.reason(photo.id)}</p>}
                    {hideBoxes && <p role="status">{E.hidden}</p>}
                  </>
                ) : null)
              }
              {...image.stage}
              rememberKey={removed.framed ? undefined : 'detection-editor:' + photo.id}
              adjustScope="detection-editor"
              onGestureStart={clearGesture}
            >
              <div
                className={`stage${hideBoxes ? ' boxes-hidden' : ''}${removed.on ? ' marks-outside' : ''}`}
                ref={stage}
                role="group"
                aria-label={M.stageAria(photo.file)}
                aria-busy={(!image.ready && !image.failed) || early !== null}
                onPointerDown={onPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={onPointerUp}
                onPointerCancel={clearGesture}
                onLostPointerCapture={clearGesture}
              >
                <div className="layer">
                  {!missingReview && (!review.batch || separateDrafts) && (
                    <DraftOverlay state={drafts} size={pixelSize} classes={classes} />
                  )}
                  {!separateDrafts && (
                    <ProposalLayer review={review} classes={classes} stage={stageSize.size} />
                  )}
                  {!outdated &&
                    [...boxes, ...(addedBox ? [addedBox] : [])].map((b) => {
                      const selected = sel === b.id;
                      const placed = b.id === addedBox?.id;
                      const shown: Draft = draft && gesture.current?.box?.id === b.id ? draft : b;
                      return (
                        <button
                          key={b.id}
                          type="button"
                          className={[
                            'box',
                            shown.rotated && 'rotated',
                            selected && 'sel',
                            placed && 'placed',
                          ]
                            .filter(Boolean)
                            .join(' ')}
                          data-key={`bx-${b.id}`}
                          data-box-id={b.id}
                          onPointerEnter={() => {
                            if (!gesture.current) setHover(b.id);
                          }}
                          onPointerLeave={() => setHover(null)}
                          title={b.cls}
                          disabled={editingProposal || !image.ready}
                          data-angle={shown.rotated?.angle}
                          style={{ ...boxCss(shown, pixelSize), ...boxColorStyle(classes, b.cls) }}
                          aria-label={
                            (placed
                              ? L.addedAria(b.cls)
                              : selected && handPicked?.id !== b.id
                                ? L.unpickedAria(b.cls)
                                : M.boxAria(b.cls, selected)) +
                            (shown.rotated ? `, ${RM.boxTag(shown.rotated.angle)}` : '')
                          }
                          onClick={() => pickBox(b.id, 'hand')}
                          onFocus={() => {
                            // 이 박스 위에서 새 박스를 그리는 중이다. 고른 것이 아니다.
                            if (gesture.current && !gesture.current.box) return;
                            // Tab으로 지나가는 것은 고른 것이 아니다. 누르거나 Enter로 골라야 키가 박스를 바꾼다.
                            setSel(b.id);
                            setHeld((h) => (h?.id === b.id ? h : null));
                          }}
                          onKeyDown={(e) => onBoxKey(e, b.id)}
                        >
                          <BoxCaption
                            box={shown}
                            name={b.cls}
                            brief={selected || hover === b.id ? b.cls : shortLabel(b.cls, classes)}
                            selected={selected}
                            stage={stageSize.size}
                            size={pixelSize}
                          />
                          {shown.rotated && <HeadArrow rotated={shown.rotated} />}
                          {selected && <CornerHandles />}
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
            </ZoomStage>
          </AssistEditor>
          <div className="navrow">
            {/* 편집 칸을 접으면 저장 상태를 이동 줄 앞에 둔다 (저장 여부가 늘 보이게) */}
            {panels.strip === 'closed' && retryList && (
              <Button size="sm" onClick={retryList}>
                {STRIP.retryList}
              </Button>
            )}
            {panels.side === 'closed' && saveLine}
            <Button disabled={!travel.canStep(-1, listIndex > 0)} onClick={() => step(-1)}>
              {L.prev} <kbd aria-hidden="true">[</kbd>
            </Button>
            <span className="muted self-center nav-pos">
              {opened?.assignment
                ? lightbox.inData(lightbox.position(positionOf(dataset, cur), total))
                : lightbox.position(positionOf(dataset, cur), total)}
            </span>
            <Button
              disabled={!travel.canStep(1, listIndex < list.length - 1)}
              onClick={() => step(1)}
            >
              {L.next} <kbd aria-hidden="true">]</kbd>
            </Button>
          </div>
          {panels.side === 'closed' && droppedLine}
        </div>

        {panels.side === 'closed' ? (
          <SideRail
            classes={classes}
            active={cls}
            disabled={Boolean(locked)}
            onPick={pickClass}
            onExpand={panels.toggleSide}
          />
        ) : (
          <div className="detside side">
            {panels.collapsible && <CollapseButton which="side" onClick={panels.toggleSide} />}
            <Card pad className="stack">
              <KindGone
                gone={gone}
                classes={classes}
                likely={edits.likelyKind}
                onPick={(from, to) => edits.replaceKind(photo.id, from, to)}
              />
              {!assisting && !missingReview && !review.batch && (
                <DraftShortcut state={drafts} host={draftHost} />
              )}
              <div className="det-side-classes">
                <span className="flabel">{M.classPick}</span>
                {chips}
                {server && (
                  <DetectionClasses
                    projectId={projectId}
                    cls={cls}
                    canDelete={
                      Boolean(cls) &&
                      !Object.values(annotations).some((a) => a.boxes.some((b) => b.cls === cls))
                    }
                    // 저장하지 않은 박스가 있으면 종류 이름을 바꾸지 않는다 (옛 이름으로 저장되지 않게)
                    disabled={
                      hideBoxes ||
                      editingProposal ||
                      separateDrafts ||
                      Boolean(reloadFailed) ||
                      edits.pending
                    }
                    onBusy={setManagingClasses}
                  />
                )}
              </div>
              {assisting ? (
                <>
                  <p className="small muted">{M.boxesOfPhoto(boxes.length)}</p>
                  {droppedLine}
                </>
              ) : (
                <>
                  {awaitingProposals &&
                    image.ready &&
                    (review.query.isError ? (
                      <div role="alert" className="small stack">
                        <span>{E.proposalFailure}</span>
                        <Button size="sm" onClick={() => void review.query.refetch()}>
                          {E.retryProposals}
                        </Button>
                      </div>
                    ) : (
                      <p role="status" className="small">
                        {E.loadingProposals}
                      </p>
                    ))}
                  {!separateDrafts && (
                    <ProposalSide
                      review={review}
                      boxes={boxes}
                      onConfirm={() => confirmProposals(review.confirm)}
                      line={droppedLine && drawnEarly.turn}
                    />
                  )}
                  {review.batch && drafts.enabled && (
                    <>
                      <Button
                        size="sm"
                        aria-expanded={separateDrafts}
                        disabled={Boolean(editingProposal || (!separateDrafts && unavailable))}
                        onClick={() => setDraftPhoto(separateDrafts ? null : photo.id)}
                      >
                        {separateDrafts ? E.returnToProposals : E.otherDrafts(drafts.drafts.length)}
                      </Button>
                      {separateDrafts && (
                        <>
                          <p className="small" role="status">
                            {E.draftsOnly}
                          </p>
                          <DraftBar state={drafts} host={draftHost} decisions />
                        </>
                      )}
                    </>
                  )}
                  <ShapePicker shape={shape} onShape={setShape} annotations={annotations} />
                  <div className="row">
                    <Button size="sm" disabled={Boolean(locked || !cls)} onClick={placeBox}>
                      {M.addBox}
                    </Button>
                    {!review.batch && !edits.reviewedOf(photo.id) && boxes.length > 0 ? (
                      <Button
                        size="sm"
                        disabled={!loading && Boolean(locked || awaitingProposals)}
                        aria-disabled={loading || undefined}
                        onClick={confirmBoxes}
                      >
                        {L.confirm} <kbd aria-hidden="true">C</kbd>
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        aria-disabled={loading || undefined}
                        disabled={
                          !loading &&
                          Boolean(
                            locked || boxes.length || awaitingProposals || review.ordered.length,
                          )
                        }
                        title={
                          boxes.length
                            ? E.hasBoxes
                            : review.ordered.length
                              ? E.noDefectBlocked
                              : undefined
                        }
                        onClick={markNoDefect}
                      >
                        {M.none} <kbd aria-hidden="true">Shift+N</kbd>
                      </Button>
                    )}
                  </div>
                  {/* 저장하지 못한 이유와 단추는 박스가 많아도 보이는 자리에 둔다 */}
                  {saveLine}
                  {addedBox && (
                    <p className="small" role="status">
                      {L.addedOpen}
                    </p>
                  )}
                  {!outdated && (
                    <div>
                      <div className="boxlist-head">
                        <span className="flabel">{M.boxesOfPhoto(boxes.length)}</span>
                        <span className="small muted">
                          {edits.reviewedOf(photo.id) ? L.stateConfirmed : L.stateOpen}
                        </span>
                      </div>
                      <ul className="boxlist">
                        {boxes.length ? (
                          boxes.map((b, i) => (
                            <li key={b.id} className={sel === b.id ? 'sel' : ''}>
                              <button
                                type="button"
                                disabled={hideBoxes || editingProposal || !image.ready}
                                data-key={`bs-${b.id}`}
                                onClick={() => {
                                  // 이미 고른 박스에는 상태 변경이 없다. 다음 키를 받도록 지금 초점을 옮긴다.
                                  pickBox(b.id, 'hand');
                                  focusBox(b.id);
                                }}
                              >
                                <i
                                  className="dot"
                                  style={{ background: classColor(classes, b.cls) }}
                                  aria-hidden="true"
                                />
                                {i + 1}. <span title={b.cls}>{shortLabel(b.cls, classes)}</span>
                                {b.rotated && (
                                  <span className="small muted">
                                    {' '}
                                    · {RM.boxTag(b.rotated.angle)}
                                  </span>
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
                          // 불량 종류가 없으면 끌어도 박스가 생기지 않는다: 먼저 할 일을 말한다.
                          <li className="muted small dashed">
                            {reviewed(photo.id) && edits.reviewedOf(photo.id)
                              ? L.confirmedNone
                              : classes.length === 0
                                ? E.emptyNoClass
                                : E.empty}
                          </li>
                        )}
                      </ul>
                    </div>
                  )}
                  <div>
                    <span className="small muted">{M.reviewedCount(doneN, total)}</span>
                    <div className="meter field-control">
                      <i style={{ width: `${(doneN / Math.max(1, total)) * 100}%` }} />
                    </div>
                  </div>
                  {droppedLine}
                  {!outdated && <p className="small muted">{E.help}</p>}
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
                  <KeyHelp screen="boxEditor" viewer="editor" rows={keyRows} />
                </>
              )}
              {photoId && <ExpertFlag key={photoId} projectId={projectId} photoId={photoId} />}
            </Card>
            {/* 라벨 초안은 옆 칸에 둔다. 사진 칸은 남은 화면 높이를 채우므로 그 아래에 두면 사진이 줄어든다. */}
            {!assisting && !missingReview && !review.batch && (
              <DraftBar state={drafts} host={draftHost} />
            )}
            <div className="warns" hidden={assisting}>
              {warnings.map((w) => (
                <WarningBox key={w.id} tone={w.tone} title={w.title} body={w.body} />
              ))}
            </div>
            {!uploading && <AllowanceLine kind="uploads" />}
          </div>
        )}
      </div>
      {panels.side === 'closed' && !assisting && (
        <KeyHelp hidden screen="boxEditor" viewer="editor" rows={keyRows} />
      )}
      <div className="footbar">
        <div className="why">
          {status.kind === 'error' && status.code === KIND_GONE
            ? L.kindBeforeTrain
            : status.kind === 'error' && edits.pending && !reloadFailed && !conflict
              ? edits.onlyEmpty
                ? S.retryEmptyBeforeTrain
                : S.retryBeforeTrain
              : readiness.ready && training.readyNote
                ? training.readyNote
                : (readiness.reason ?? M.ready(server?.reviewed ?? reviewedCount(dataset)))}
          {readiness.ready && training.operate && !training.active && (
            <PhotoEvaluationNote brief projectId={projectId} dataset={dataset} />
          )}
        </div>
        <NextTrainingButton
          variant={training.operate ? 'primary' : 'default'}
          disabled={Boolean(busy || uploading || !readiness.ready || !training.operate)}
          title={!training.operate ? '이 작업에 필요한 권한이 없습니다.' : undefined}
          onClick={() =>
            void edits.flushAll().then((ok) => ok && navigate(`/p/${projectId}/train`))
          }
        >
          {training.label}
        </NextTrainingButton>
      </div>
    </>
  );
}

/**
 * 저장 상태 한 줄. 높이가 고정되어 있어 상태가 바뀌어도 편집기가 움직이지 않는다(검토 4장 8번).
 * 실패하면 이유와 `다시 저장`(다시 읽기 실패면 `다시 불러오기`)을 보인다.
 */
function SaveLine({
  status,
  currentId,
  pending,
  kindAction,
  onRetry,
}: {
  status: SaveStatus;
  currentId: string;
  pending: boolean;
  /** 종류가 없는 박스: 그 사진을 열거나 종류를 고르는 칸을 펼치는 단추. 칸이 보이면 단추가 없다. */
  kindAction: string | null;
  onRetry: () => void;
}) {
  if (status.kind === 'error')
    return (
      <div className="save-line error" role="alert">
        <span>{S.failed(status.file, status.message)}</span>
        {(status.code !== KIND_GONE || kindAction) && (
          <Button size="sm" disabled={pending} onClick={onRetry}>
            {kindAction ??
              (status.code === 'annotation_reload_failed'
                ? M.retryLoad
                : status.code === 'revision_conflict'
                  ? currentId === status.photoId
                    ? S.dismissConflict
                    : S.openConflict
                  : S.retry)}
          </Button>
        )}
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

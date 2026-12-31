import { labelLimit, labelTooLong, shortLabel } from '../../domain/exchange';
import { pageCovered } from '../../domain/reviewKeys';
import { GoodLabelWaitingNote } from '../access/GoodLabelWaitingNote';
import { AskLabelDialog, type AskBatch } from '../access/LabelRequest';
import { isRevisionConflict } from '../../api/errors';
import { permission } from '../../messages.access';
import { useOneConfirmPerAct } from '../../components/useReducedPhoto';
import { AllowanceLine } from '../../components/AllowanceLine';
import { useLabelOrder } from './useLabelOrder';
import { useLabelWalk } from './useLabelWalk';
import { useUndoLabels } from '../../api/labelUndo';
import {
  ASK_ABOVE,
  afterGiving,
  differsFromImported,
  moveQuestion,
  pressDuringSave,
  refusedAtStay,
  stayReason,
} from '../../domain/labelWalk';
import type { MoveQuestion, View } from '../../domain/labelWalk';
import { changedSince, NAMED, unknownCount, type SentPhoto } from '../../domain/moveConflict';
import { classBoard as K } from '../../messages.classboard';
import { ExpertFlag, PhotoClaimSlot } from '../access/ExpertFlag';
import { useLocation } from 'react-router-dom';
import {
  Fragment,
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
  type ReactNode,
} from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  GoodLabelWaiting,
  useAddLabel,
  useAnomalyGroup,
  useApi,
  useDeleteLabel,
  useRenameLabel,
  useCapabilities,
  useLoadBin,
  useMovePhotos,
  useRemovePhotos,
  saidInOutcome,
  type ClassificationDataset,
  keys,
  type Dataset,
  type Label,
  type Photo,
  type Project,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { dataTraining } from '../../domain/dataTraining';
import { NextTrainingButton } from '../../components/NextTrainingButton';
import { useNarrow } from '../../useNarrow';
import { ConfirmDialog, Drawer } from '../../components/Dialogs';
import { DropZone } from '../../components/DropZone';
import { collectDropped } from '../../components/files';
import { PhotoLightbox, type LightboxAction, type PressedBy } from '../../components/PhotoLightbox';
import { PhotoThumb } from '../../components/PhotoThumb';
import { ProgressBar } from '../../components/ProgressBar';
import { Tag } from '../../components/Tag';
import { usePageToast, useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import {
  asksNormalLabel,
  classificationReadiness,
  classificationWarnings,
  synthesisEntry,
  type WarningAction,
} from '../../domain/checks';
import {
  UNLABELED,
  duplicatePairCount,
  duplicatePairs,
  labelKey,
  labelSize,
  labelTone,
  totalPhotoCount,
  unlabeledSize,
} from '../../domain/dataset';
import {
  BIN_FIRST_PAGE,
  nextVisible,
  pruneSelection,
  reconcileSelection,
  selectRange,
  toggleOne,
} from '../../domain/selection';
import { anomaly as A, board as M, common, data, lightbox as LB } from '../../messages';
import { DuplicatePairs, DuplicateReviewDrawer } from './DuplicatePairs';
import { synthetic as SY } from '../../messages.synthetic';
import { organize as O } from '../../messages.organize';
import { photoWork as W } from '../../messages.photowork';
import { BIN_PAGE } from '../../domain/selection';
import type { useNormalLabel } from './useNormalLabel';
import { NormalQuestion } from './NormalQuestion';
import { useOrganizeContext } from './useOrganize';

// 이름표가 많아도 자주 쓰는 정리 단추는 한 줄에서 바로 누를 수 있어야 한다.
// 아주 좁은 화면은 이동과 나머지 동작을 같은 서랍에 둔다.
function SelectionActions({
  count,
  labelCount,
  targets,
  children,
}: {
  count: number;
  labelCount: number;
  targets: ReactNode;
  children: ReactNode;
}) {
  const compact = useNarrow(1023);
  const [open, setOpen] = useState(false);
  const foldTargets = compact || labelCount > 3;
  const title = compact ? M.organizeSelected(count) : M.chooseTarget(count);
  return (
    <>
      {!compact && <b>{M.selectedCount(count)}</b>}
      {foldTargets || open ? (
        <>
          <Button className="to" size="sm" aria-haspopup="dialog" onClick={() => setOpen(true)}>
            {compact ? M.organizeSelected(count) : M.allTargets(labelCount)}
          </Button>
          <Drawer title={title} closeLabel={common.close} open={open} onOpenChange={setOpen}>
            <div
              className="selection-sheet stack"
              onClick={(event) => {
                if (event.target instanceof Element && event.target.closest('button:enabled'))
                  setOpen(false);
              }}
            >
              <div className="stack-sm">{targets}</div>
              {compact && <div className="row">{children}</div>}
            </div>
          </Drawer>
        </>
      ) : (
        targets
      )}
      {!compact && children}
    </>
  );
}

interface BoardProps {
  normal: ReturnType<typeof useNormalLabel>;
  projectId: string;
  project: Project;
  dataset: ClassificationDataset;
  /** 자료 정리 조건이 있을 때 조건 없는 전체 데이터 (준비 상태·점검은 전체로 판단한다) */
  base?: ClassificationDataset | undefined;
  uploading: boolean;
  /** 판정 기준을 평가할 사진이 모자라는지 (자동 점검 칸에 둔다) */
  evaluation?: ReactNode;
  /** 폴더 고르기 창을 열어 올린다 (이름표를 주면 그 이름표로) */
  onImport: (files: File[], labelId?: string) => void;
  onReadError: () => void;
  onPick: (labelId?: string) => void;
}

interface ThumbHandlers {
  click: (bin: string, id: string, shift: boolean) => void;
  zoom: (bin: string, id: string) => void;
  dragStart: (id: string, e: DragEvent<HTMLButtonElement>) => void;
  dragEnd: () => void;
}

/** 칸 안의 섬네일 한 장. 바뀐 사진만 다시 그린다. */
const BoardThumb = memo(function BoardThumb({
  photo,
  bin,
  pressed,
  draggable,
  handlers,
  reason,
  current,
}: {
  photo: Photo;
  bin: string;
  pressed: boolean;
  draggable: boolean;
  handlers: { current: ThumbHandlers };
  reason?: string | undefined;
  current: boolean;
}) {
  const thumbnail = (
    <PhotoThumb
      photo={photo}
      pressed={pressed}
      onToggle={(e) => handlers.current.click(bin, photo.id, e.shiftKey)}
      onZoom={() => handlers.current.zoom(bin, photo.id)}
      flag={photo.duplicateOf ? M.duplicateFlag : undefined}
      ariaLabel={`${photo.file}${photo.duplicateOf ? M.duplicateAria : ''}${photo.importedLabel ? `, ${K.imported(photo.importedLabel)}` : ''}`}
      draggable={draggable}
      onDragStart={(e) => handlers.current.dragStart(photo.id, e)}
      onDragEnd={() => handlers.current.dragEnd()}
      current={current}
      arrowKeys
    />
  );
  return reason ? (
    <div>
      {thumbnail}
      <span className="small muted">{reason}</span>
    </div>
  ) : (
    thumbnail
  );
});

const NO_IDS: readonly string[] = [];
/** 크게 보기에서 저장하는 사진(보던 모습 그대로)과 저장한 뒤 열 사진 */
type Advance = { from: Photo; to: string | null };
/** 앞 사진을 저장하는 동안 누른 키 하나 */
type Waiting = { photo: Photo; label: Label };
/** 여러 장을 옮긴 뒤의 알림. left가 있으면 되돌릴 수 있다 */
type Taken = { text: string; left?: Record<string, number>; partial?: boolean };

/** 서버가 까닭을 말하고 거절했다. 답을 받지 못했거나 서버 오류이면 저장되었는지 알 수 없다 */
const refusedByServer = (err: unknown): err is ApiError =>
  err instanceof ApiError && err.code !== 'unreachable' && !err.code.startsWith('http-5');

interface Bin {
  key: string;
  label?: Label;
  /** 받아 둔 사진 */
  ids: string[];
  /** 서버가 센 전체 사진 수 (받아 둔 것보다 많을 수 있다) */
  total: number;
}

/** 이름표 칸 방식: 사진을 골라 옮기거나 칸 사이로 끌어 옮긴다. 사진을 크게 보고 그 자리에서 옮길 수도 있다. */
export function ClassificationBoard({
  normal,
  projectId,
  project,
  dataset,
  base,
  uploading,
  onPick,
  onImport,
  onReadError,
  evaluation,
}: BoardProps) {
  /** 학습 준비·점검·양품 이름표 자동 지정은 조건과 관계없이 전체 사진으로 본다 */
  const full = base ?? dataset;
  const organize = useOrganizeContext();
  const navigate = useNavigate();
  const toast = usePageToast();
  const qc = useQueryClient();
  const { setNormal, saveNormal, revision, declined } = normal;
  const [readingEvaluations, setReadingEvaluations] = useState(false);
  useEffect(() => {
    if (!setNormal.isPending) return;
    const timer = window.setTimeout(() => setReadingEvaluations(true), 1000);
    return () => {
      window.clearTimeout(timer);
      setReadingEvaluations(false);
    };
  }, [setNormal.isPending]);
  /** 이 화면에서 양품을 답했으면 고른 뜻을 학습 단추 옆에 다시 보인다 */
  const [answeredNormal, setAnsweredNormal] = useState(false);
  const wantedNormal = setNormal.variables?.label;
  const group = useAnomalyGroup(projectId);
  const experiment = synthesisEntry(project, full);
  const trySynthesis = experiment === 'available';
  const training = dataTraining(project, trySynthesis);
  const { operate } = training;
  const manage = project.access?.actions.includes('manage') ?? true;
  const fixedRoles = dataset.anomaly !== undefined;
  const move = useMovePhotos(projectId);
  const undo = useUndoLabels(projectId);
  /**
   * 크게 보기에서 되돌린 답이 왔다. 그 뒤로 남은 것은 목록을 다시 읽는 일뿐이다. 크게 보기는 되돌린 사진의 새 판을 이미 알고
   * 되돌렸다고 말했으므로, 읽기가 끝나지 않았어도 다음 Z와 숫자 키를 받는다. 답을 모르면 목록이 올 때까지 잠근다.
   */
  const [undoAnswered, setUndoAnswered] = useState(false);
  const undoing = undo.isPending && !undoAnswered;
  const api = useApi();
  const { labelUndo } = api;
  const lastingToast = useToast();
  /** 저장하고 있는 사진 (크게 보기가 아니면 빈 글자). 다시 그리기 전에 누른 키도 이것으로 가린다 */
  const inFlight = useRef<string | null>(null);
  const [waiting, setWaiting] = useState<Waiting | null>(null);
  const [notApplied, setNotApplied] = useState<{
    file: string;
    text: string;
    /** 머문 사진에 누른 숫자 키. 머문 사진의 줄이 이 말을 함께 한다 */
    stayed?: boolean;
  } | null>(null);
  const [taken, setTaken] = useState<Taken | null>(null);
  const [question, setQuestion] = useState<
    (MoveQuestion & { label: Label | undefined; file: string; go: () => void }) | null
  >(null);
  /** 이 화면에 한 번이라도 표시한 사진 */
  const seen = useRef(new Set<string>());
  const location = useLocation();
  const request = location.state as { photoId?: string; linked?: boolean } | null;
  const requested = request?.photoId;
  const [firstPhoto] = useState(requested);
  const loadBin = useLoadBin(projectId, firstPhoto);
  /** 조건이 있으면 칸의 사진은 정리 상태가 서버에서 쪽마다 받는다 (useOrganize) */
  const filtered = Boolean(organize?.active && organize.loadBin);
  const binLoading = filtered ? Boolean(organize?.loadingBins) : loadBin.isPending;
  const work = organize?.work ?? null;
  const remove = useRemovePhotos(projectId);
  // 학습 시작 전 점검이 이름표가 다른 중복 사진을 알리면 이 화면으로 와서 정리 창을 바로 연다 (?duplicates=1).
  const openedWithDuplicates = new URLSearchParams(location.search).get('duplicates') === '1';
  const [reviewDuplicates, setReviewDuplicates] = useState(openedWithDuplicates);
  const addLabel = useAddLabel(projectId);
  const renameLabel = useRenameLabel(projectId);
  const deleteLabel = useDeleteLabel(projectId);
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null);
  const caps = useCapabilities();

  const conflictNotice = useRef<HTMLDivElement>(null);
  const [retryMove, setRetryMove] = useState<{
    reason: string;
    changed: boolean;
    ids: string[];
    target: string;
    label?: Label;
    sent: SentPhoto[];
  } | null>(null);
  /** 충돌한 뒤에 읽은 목록. listed가 아니면 화면의 목록은 충돌 전의 것이다. 읽는 동안에는 null */
  const [conflictReads, setConflictReads] = useState<{
    listed: boolean;
    extra: ClassificationDataset[];
  } | null>(null);
  const conflictOf = useRef<readonly SentPhoto[] | null>(null);
  useEffect(() => {
    if (!retryMove) return;
    // 크게 보기가 닫히면서 초점을 섬네일로 돌려놓은 다음에 옮긴다. 먼저 옮기면 스크롤한 화면 밖에 남는다.
    // 위에 붙어 있는 머리글에 가리지 않게 화면 가운데로 가져온다.
    const timer = setTimeout(() => {
      conflictNotice.current?.focus({ preventScroll: true });
      conflictNotice.current?.scrollIntoView({ block: 'center' });
    }, 0);
    return () => clearTimeout(timer);
  }, [retryMove]);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const anchor = useRef<string | null>(null);
  /** 마지막으로 누른 섬네일. 골라져 있으면 aria-current로 알린다 */
  const [current, setCurrent] = useState<string | null>(null);
  const [visible, setVisible] = useState<Record<string, number>>({});
  const needsLabels = !fixedRoles && caps.emptyLabels && full.labels.length < 2;
  const [newLabel, setNewLabel] = useState(false);
  const [labelName, setLabelName] = useState('');
  const [overBin, setOverBin] = useState<string | null>(null);
  const [moving, setMoving] = useState<{ done: number; total: number; advance?: Advance } | null>(
    null,
  );
  const requestedRole = location.hash === '#normal-label';
  const normalControl = useRef<HTMLSelectElement>(null);
  const legacy = project.legacyNormalLabels;
  const toneOf = (name: string) => labelTone(project.normalLabel, name, legacy);
  const showNormal =
    legacy != null ||
    (operate &&
      (project.task === 'goodbad' ||
        (project.task === 'kinds' &&
          (requestedRole || !!project.normalLabelRequired || !!project.normalLabel))));
  const answered = !legacy && !!project.normalLabel;
  useEffect(() => {
    if (!requestedRole || !showNormal) return;
    normalControl.current?.scrollIntoView({ block: 'nearest' });
    normalControl.current?.focus({ preventScroll: true });
  }, [requestedRole, showNormal]);
  const [zoom, setZoom] = useState<View | null>(() =>
    requested
      ? {
          id: requested,
          bin: dataset.labels.find((l) => l.photoIds.includes(requested))?.id ?? UNLABELED,
        }
      : null,
  );
  const [zoomMessage, setZoomMessage] = useState<{
    file: string;
    text: string;
    failed: boolean;
  } | null>(null);
  const zoomOpen = useRef(false);
  useLayoutEffect(() => {
    zoomOpen.current = Boolean(zoom);
    if (!zoom) {
      setZoomMessage(null);
      setNotApplied(null);
    }
  }, [zoom]);
  const notifyPhoto = (id: string, text: string, failed = false) => {
    const file = walk.current(id)?.file ?? '';
    if (zoomOpen.current) setZoomMessage({ file, text, failed });
    else toast(text);
  };
  const [confirmRemove, setConfirmRemove] = useState<Record<string, number> | null>(null);
  const chosenRevisions = () =>
    Object.fromEntries([...selected].map((id) => [id, walk.current(id)?.revision ?? 0]));
  // 직접 연 사진은 한 번만 찾는다. 이름표를 옮겨 첫 쪽에서 사라져도 보드로 돌아갈 수 있다.
  useEffect(() => {
    if (requested && request?.linked && zoom?.id === requested)
      void navigate(location, { replace: true, state: null });
  }, [requested, request?.linked, zoom?.id, navigate, location]);
  const [pendingRole, setPendingRole] = useState<{ value: string; seen: string | null }>();
  const trained = Boolean(project.activeModelId || project.latestModelId);
  const dragIds = useRef<string[] | null>(null);
  const labelInput = useRef<HTMLInputElement>(null);

  const { order, reason, control, recommended } = useLabelOrder(project);
  const bins: Bin[] = useMemo(() => {
    const labeled = dataset.labels.map((l) => ({
      key: l.id,
      label: l,
      ids: l.photoIds,
      total: labelSize(l),
    }));
    const waiting = {
      key: UNLABELED,
      ids: order(dataset.unlabeled, (id) => id),
      total: unlabeledSize(dataset),
    };
    return recommended ? [waiting, ...labeled] : [...labeled, waiting];
  }, [dataset, order, recommended]);
  const binOf = useMemo(() => {
    const m = new Map<string, string>();
    for (const b of bins) for (const id of b.ids) m.set(id, b.key);
    return m;
  }, [bins]);
  const walk = useLabelWalk(
    zoom?.bin ?? null,
    bins.find((b) => b.key === zoom?.bin)?.ids ?? NO_IDS,
    dataset.labels,
    (id) => dataset.photos[id],
    binOf,
  );

  // 도우미의 `화면에서 보기`: 주소의 show=사진번호,… 를 선택 상태로 보이고 첫 사진으로 스크롤한다. 아직 받지 않은
  // 사진이 있으면 덜 받은 칸을 하나씩 모두 받은 뒤에 고른다.
  const [search, setSearch] = useSearchParams();
  const showParam = search.get('show');
  const showDone = useRef(false);
  const showLoaded = useRef(new Set<string>());
  useEffect(() => {
    if (!showParam || showDone.current || loadBin.isPending) return;
    const asked = showParam.split(',');
    const part = asked.every((id) => id in dataset.photos)
      ? undefined
      : bins.find((b) => b.ids.length < b.total && !showLoaded.current.has(b.key));
    if (part) {
      showLoaded.current.add(part.key);
      loadBin.mutate({ bin: part.key, count: 'all' });
      return;
    }
    showDone.current = true;
    const want = asked.filter((id) => id in dataset.photos);
    setSelected(new Set(want));
    const first = want[0];
    if (first) {
      const key = binOf.get(first);
      const at = bins.find((b) => b.key === key)?.ids.indexOf(first) ?? -1;
      if (key && at >= BIN_FIRST_PAGE)
        setVisible((v) => ({ ...v, [key]: Math.max(v[key] ?? BIN_FIRST_PAGE, at + 1) }));
      requestAnimationFrame(() =>
        document
          .querySelector(`[data-photo="${CSS.escape(first)}"]`)
          ?.scrollIntoView({ block: 'center' }),
      );
    }
    setSearch(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete('show');
        return next;
      },
      { replace: true },
    );
  }, [showParam, dataset.photos, bins, binOf, setSearch, loadBin]);

  const missingSelection = [...selected].some((id) => !binOf.has(id));

  useEffect(() => {
    if (!newLabel) return;
    labelInput.current?.scrollIntoView({ block: 'center' });
    labelInput.current?.focus({ preventScroll: true });
  }, [newLabel]);

  // Esc: 선택 해제 (대화상자가 열려 있을 때는 대화상자가 먼저 닫힌다)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        e.key === 'Escape' &&
        selected.size &&
        !moving &&
        !zoom &&
        !e.defaultPrevented &&
        !pageCovered()
      )
        setSelected(new Set());
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [selected, moving, zoom]);

  // 섬네일 수백 장이 같은 함수를 받게 해서 고를 때 다시 그리지 않는다.
  const binsRef = useRef(bins);
  binsRef.current = bins;
  const onThumbClick = useCallback((bin: string, id: string, shift: boolean) => {
    const order = binsRef.current.find((b) => b.key === bin)?.ids ?? [];
    // 상태 갱신 함수는 나중에 실행될 수 있으므로 기준은 지금 값을 잡아 둔다.
    const from = anchor.current;
    setSelected((s) => (shift ? selectRange(s, order, from, id) : toggleOne(s, id)));
    anchor.current = id;
    setCurrent(id);
  }, []);

  // 섬네일에 넘기는 함수는 언제나 같은 객체를 거친다. 그래야 한 장을 고를 때 나머지 수백 장이 다시 그려지지 않는다.
  const handlers = useRef<ThumbHandlers>(null as unknown as ThumbHandlers);
  handlers.current = {
    click: onThumbClick,
    zoom: (bin, id) => setZoom({ bin, id }),
    dragStart: (id, e) => {
      dragIds.current = selected.has(id) ? [...selected] : [id];
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', id);
    },
    dragEnd: () => {
      dragIds.current = null;
      setOverBin(null);
    },
  };

  /** 놓친 불량을 양품으로 옮기려다 거절된 사진: 확인을 요청하고, 나머지는 그다음에 옮긴다 */
  const [asking, setAsking] = useState<(AskBatch & { moveRest: () => void }) | null>(null);
  const moveTo = (
    ids: string[],
    target: string,
    label?: Label,
    advance?: Advance,
    confirmed = false,
  ) => {
    if (inFlight.current !== null || moving || binLoading || work?.busy) return;
    if (!advance && ids.some((id) => !binOf.has(id))) return;
    // 크게 보기는 키를 누를 때 보던 사진과 그 판을 그대로 쓴다. 그사이 바뀌었으면 서버가 거절한다.
    const photoOf = (id: string) => (advance?.from.id === id ? advance.from : walk.current(id));
    const real = ids.filter((id) => walk.place(id) !== target);
    const question = !confirmed && moveQuestion(real, photoOf, seen.current, label?.name);
    if (question) {
      const go = () => moveTo(ids, target, label, advance, true);
      setQuestion({ ...question, label, file: photoOf(real[0]!)?.file ?? '', go });
      return;
    }
    setRetryMove(null);
    setZoomMessage(null);
    setTaken(null);
    if (real.length === 0) return;
    const revisions = Object.fromEntries(
      real.flatMap((id) => {
        const revision = photoOf(id)?.revision;
        return revision === undefined ? [] : [[id, revision]];
      }),
    );
    const sent = real.map((id): SentPhoto => {
      const place = walk.place(id);
      const label = dataset.labels.find((l) => l.id === place)?.name ?? null;
      return { id, file: photoOf(id)?.file ?? '', revision: revisions[id], label };
    });
    inFlight.current = advance?.from.id ?? '';
    const from = advance ? (walk.place(advance.from.id) ?? UNLABELED) : UNLABELED;
    if (advance) walk.hold(advance.from, from);
    setMoving({ done: 0, total: real.length, advance });
    move.mutate(
      {
        ids: real,
        target,
        expectedNormal: label && !fixedRoles ? project.normalLabel === label.name : undefined,
        revisions: revisions && Object.keys(revisions).length ? revisions : undefined,
        onProgress: (done, total) => setMoving({ done, total, advance }),
      },
      {
        onSuccess: () => {
          setSelected((s) => new Set([...s].filter((id) => !real.includes(id))));
          const message = label ? M.moved(real.length, label.name) : M.movedUnlabeled(real.length);
          // 되돌릴 때 보낼 판: 서버는 옮길 때마다 판을 하나 올린다.
          const left = Object.fromEntries(real.map((id) => [id, (revisions[id] ?? 0) + 1]));
          const canUndo = Boolean(labelUndo) && Object.keys(revisions).length === real.length;
          if (advance) {
            walk.give(advance.from, from, target);
            notifyPhoto(advance.from.id, message);
            setZoom((z) => afterGiving(z, advance.from.id, target, advance.to));
          } else if (canUndo && real.length > ASK_ABOVE) setTaken({ text: message, left });
          else toast(message, canUndo ? { label: K.undo, run: () => undoMove(left) } : undefined);
        },
        onError: (err) => {
          if (stillWaiting.current) refuseWaiting(stillWaiting.current, isRevisionConflict(err));
          const missed =
            err instanceof ApiError && err.code === 'label_confirmation_required'
              ? real.filter((id) => err.details?.includes(id) && revisions[id] !== undefined)
              : [];
          if (missed.length && label) {
            const rest = real.filter((id) => !missed.includes(id));
            setAsking({
              photos: missed.map((photoId) => ({ photoId, revision: revisions[photoId]! })),
              label: label.name,
              rest: rest.length,
              pictures: missed.flatMap((id) => {
                const p = photoOf(id);
                return p ? [{ id, file: p.file, url: p.preview ?? p.original?.url ?? p.url }] : [];
              }),
              moveRest: () => rest.length > 0 && moveTo(rest, target, label, undefined, true),
            });
          } else if (isRevisionConflict(err)) {
            setZoom(null);
            setRetryMove({
              ids: real,
              target,
              label,
              reason: err.message,
              changed: err.code === 'revision_conflict',
              sent,
            });
            readConflict(sent);
          } else if (zoomOpen.current || !saidInOutcome(err))
            notifyPhoto(real[0]!, err instanceof ApiError ? err.message : M.moveFailed, true);
        },
        onSettled: () => {
          inFlight.current = null;
          setMoving(null);
        },
      },
    );
  };

  /** 충돌한 뒤 다시 읽은 목록에 없는 사진은 한 장씩 읽어 지금 이름표를 말한다 */
  const readConflict = (sent: readonly SentPhoto[]) => {
    setConflictReads(null);
    conflictOf.current = sent;
    const key = keys.dataset(projectId);
    const fresh = qc.getQueryData<Dataset>(key);
    // 다시 읽지 못했으면 가진 목록은 충돌 전의 것이다.
    const listed = !qc.getQueryState(key)?.isInvalidated;
    const photos = listed && fresh?.kind === 'classification' ? fresh.photos : {};
    const unread = sent.filter(({ id }) => !(id in photos)).slice(0, NAMED);
    void Promise.allSettled(unread.map(({ id }) => api.getDataset(projectId, id))).then((found) => {
      if (conflictOf.current !== sent) return;
      const extra = found.flatMap((r) =>
        r.status === 'fulfilled' && r.value.kind === 'classification' ? [r.value] : [],
      );
      setConflictReads({ listed, extra });
    });
  };

  /** 여러 장을 한 요청으로 되돌린다. 서버는 되돌릴 수 있는 사진을 모두 되돌리거나 한 장도 되돌리지 않는다. */
  const undoMove = (left: Record<string, number>) => {
    if (inFlight.current !== null || undo.isPending) return;
    const all = Object.keys(left).length;
    setTaken({ text: K.undoing });
    setUndoAnswered(false);
    undo.mutate(left, {
      onSuccess: ({ restored, changed }) => {
        const done = Object.keys(restored).length;
        setTaken({
          text: changed.length ? K.undonePart(all, done, changed.length) : K.undone(done),
          partial: changed.length > 0,
        });
      },
      onError: (err) =>
        setTaken(
          refusedByServer(err)
            ? { text: K.undoRefused(all, err.message), partial: true, left }
            : { text: K.undoUnknown, partial: true },
        ),
    });
  };

  /** 크게 보기의 Z: 이 보기에서 마지막에 붙인 이름표를 되돌리고 그 사진을 연다 */
  const undoLast = (photo: Photo, by: PressedBy) => {
    if (by === 'stray') {
      setNotApplied({ file: photo.file, text: K.strayUndo });
      return;
    }
    const entry = walk.last;
    if (!entry || inFlight.current !== null || undoing) return;
    const { id } = entry.photo;
    setNotApplied(null);
    setUndoAnswered(false);
    undo.mutate(
      { [id]: entry.after },
      {
        onSuccess: ({ restored }) => {
          const revision = restored[id];
          setUndoAnswered(true);
          if (revision === undefined) walk.forget(entry);
          else walk.takeBack(entry, revision);
          setZoom((z) => z && { bin: z.bin, id });
          const label = dataset.labels.find((l) => l.id === entry.from)?.name ?? M.unlabeled;
          notifyPhoto(id, revision === undefined ? K.undoChanged : K.undoneOne(label), !revision);
        },
        onError: (err) => notifyPhoto(id, refusedByServer(err) ? err.message : K.undoUnknown, true),
      },
    );
  };

  /** 크게 보기의 키를 막는 일 */
  const viewBlocked =
    uploading ||
    group.isPending ||
    binLoading ||
    setNormal.isPending ||
    remove.isPending ||
    undoing ||
    Boolean(work?.busy);
  const blocked = viewBlocked || undo.isPending;

  /* 저장하는 동안 크게 보기에서 누른 키 하나: 앞 저장이 끝나면 그때 보던 사진에 쓴다. */
  const refuseWaiting = ({ photo, label }: Waiting, closing: boolean) => {
    setWaiting(null);
    setNotApplied({ file: photo.file, text: K.notStored(label.name) });
    if (closing || !zoomOpen.current) lastingToast(`${photo.file} · ${K.notStored(label.name)}`);
  };
  const stillWaiting = useRef<Waiting | null>(null);
  stillWaiting.current = waiting;
  const giveWaiting = () => {
    if (!waiting) return;
    setWaiting(null);
    moveTo([waiting.photo.id], waiting.label.id, waiting.label, {
      from: waiting.photo,
      to: walk.next(waiting.photo.id),
    });
  };
  const applyWaiting = useRef(giveWaiting);
  applyWaiting.current = giveWaiting;
  const turn = waiting !== null && !moving && !viewBlocked;
  useEffect(() => {
    if (turn) applyWaiting.current();
  }, [turn]);
  // 다른 화면으로 떠나면 기다리던 키는 저장되지 않는다. 다음 화면에서도 보이는 알림으로 말한다.
  useEffect(
    () => () => {
      const left = stillWaiting.current;
      if (left) lastingToast(`${left.photo.file} · ${K.notStored(left.label.name)}`);
    },
    [lastingToast],
  );
  const labelAct = useOneConfirmPerAct({
    photoId: zoom?.id,
    ready: Boolean(zoom),
    marks: 'label',
    say: (text) => setNotApplied({ file: (zoom && walk.current(zoom.id))?.file ?? '', text }),
  });
  const pressLabel = (photo: Photo, label: Label, by: PressedBy) => {
    if (by === 'stray') {
      setNotApplied({ file: photo.file, text: K.strayClick });
      return;
    }
    if (refusedAtStay(zoom, photo.id, by) && zoom?.stayed === walk.place(photo.id)) {
      setNotApplied({ file: photo.file, text: K.keyRefused, stayed: true });
      return;
    }
    if (labelAct.refused()) return;
    const saving = inFlight.current;
    const answer = pressDuringSave({
      photo: photo.id,
      saving: saving || null,
      waiting: waiting !== null,
      blocked: viewBlocked || saving === '',
      question: differsFromImported(photo, label.name),
    });
    setNotApplied(answer === 'refuse' ? { file: photo.file, text: refusal('disabled') } : null);
    if (answer === 'keep') setWaiting({ photo, label });
    if (answer === 'give')
      moveTo([photo.id], label.id, label, { from: photo, to: walk.next(photo.id) });
  };
  const refusal = (why: 'disabled' | 'loading') =>
    inFlight.current !== null || undoing ? K.saving : why === 'loading' ? K.loading : K.working;

  /** 칸 전체 선택: 서버가 칸을 나눠 주었다면 나머지 사진을 먼저 받는다. */
  const selectWholeBin = (key: string, select: boolean) => {
    const bin = bins.find((b) => b.key === key);
    if (!bin) return;
    const apply = (ids: readonly string[]) =>
      setSelected((s) => {
        const next = new Set(s);
        for (const id of ids)
          if (select) next.add(id);
          else next.delete(id);
        return next;
      });
    if (!select || bin.ids.length >= bin.total) {
      apply(bin.ids);
      return;
    }
    // 조건이 있으면 칸에서 맞는 사진 번호를 서버에서 받고, 사진도 모두 받게 한다.
    if (filtered && organize?.binIds && organize.loadBin) {
      organize.loadBin(key, 'all');
      organize
        .binIds(key)
        .then(apply, (err: unknown) =>
          toast(err instanceof ApiError ? err.message : common.loadFailedTitle),
        );
      return;
    }
    loadBin.mutate(
      { bin: key, count: 'all' },
      {
        onSuccess: (d) => {
          if (d?.kind !== 'classification') return;
          apply(
            key === UNLABELED ? d.unlabeled : (d.labels.find((l) => l.id === key)?.photoIds ?? []),
          );
        },
        onError: (err) => toast(err instanceof ApiError ? err.message : common.loadFailedTitle),
      },
    );
  };

  /** 칸에서 n장까지 보이게 한다. 받아 둔 것보다 많으면 서버에서 더 받는다. */
  const readBin = loadBin.mutate;
  const filteredRead = filtered ? organize?.loadBin : undefined;
  const showUpTo = useCallback(
    (key: string, count: number | 'all', loaded: number, total: number) => {
      const want = count === 'all' ? total : count;
      if (want > loaded && filteredRead) {
        filteredRead(key, count);
        setVisible((v) => ({ ...v, [key]: want }));
      } else if (want > loaded)
        readBin(
          { bin: key, count },
          {
            onSuccess: () => setVisible((v) => ({ ...v, [key]: want })),
            onError: (err) => toast(err instanceof ApiError ? err.message : common.loadFailedTitle),
          },
        );
      else setVisible((v) => ({ ...v, [key]: want }));
    },
    [filteredRead, readBin, toast],
  );

  const selectedBins = useRef<ReadonlyMap<string, string>>(new Map());
  const checking = useRef<string | null>(null);
  const reading = binLoading || moving !== null;
  useEffect(() => {
    // 더 읽기나 칸 전체 선택이 끝나도 부모 화면은 한 번 더 이전 쪽을 그릴 수 있다. 새 사진을 받은 뒤 판단한다.
    if (!filtered && !reading) {
      const latest = qc.getQueryData<Dataset>(keys.dataset(projectId));
      if (latest?.kind === 'classification' && latest.photos !== dataset.photos) return;
    }
    const next = reconcileSelection(
      selected,
      selectedBins.current,
      binOf,
      bins,
      reading ? 'loading' : { checked: checking.current },
    );
    selectedBins.current = next.places;
    if (!reading) checking.current = null;
    if (next.selected !== selected) {
      setSelected(next.selected);
      return;
    }
    const bin = next.read && bins.find((b) => b.key === next.read);
    if (bin) {
      checking.current = bin.key;
      showUpTo(bin.key, nextVisible(bin.ids.length, bin.total), bin.ids.length, bin.total);
    }
  }, [
    selected,
    binOf,
    bins,
    reading,
    showUpTo,
    filtered,
    qc,
    projectId,
    dataset.photos,
    loadBin.submittedAt,
  ]);

  const onWarningAction = (a: WarningAction) => {
    if (a.kind === 'dedupe') setReviewDuplicates(true);
    else if (a.kind === 'selectUnlabeled') selectWholeBin(UNLABELED, true);
    else onPick(a.labelId);
  };

  const submitLabel = (e: FormEvent) => {
    e.preventDefault();
    const name = labelName.trim();
    if (!name || labelTooLong(name)) return;
    addLabel.mutate(name, {
      onSuccess: (result) => {
        const stored =
          result.kind === 'classification' && result.labels.find((l) => l.name === name);
        if (!stored) return toast(M.labelCreateFailed);
        setNewLabel(false);
        setLabelName('');
        toast(M.labelCreated(stored.name));
      },
      onError: (err) => toast(err instanceof ApiError ? err.message : M.labelCreateFailed),
    });
  };

  const readiness = full.inputIssues
    ? { ready: false, reason: W.format.blocked(full.inputIssues.total) }
    : (full.anomaly ?? classificationReadiness(full));
  // 샘플은 일부러 작은 연습용 자료(양품 12 · 불량 12)라 사진 수 권고로 시작하지 않는다.
  const warnings = classificationWarnings(full, project.normalLabel).filter(
    (w) =>
      (!fixedRoles || w.action?.kind === 'dedupe' || w.action?.kind === 'selectUnlabeled') &&
      !(project.sample && w.id.startsWith('few-')),
  );
  const total = totalPhotoCount(dataset);
  const duplicates = warnings.find((w) => w.action?.kind === 'dedupe');
  const ambiguous = warnings.some((w) => w.id === 'ambiguous');
  const busy = moving !== null || waiting !== null || blocked || missingSelection;

  /** 남의 사진은 관리 권한이 있어야 제외할 수 있다 (서버 access.can_delete_photo와 같다) */
  const excludable = manage || [...selected].every((id) => dataset.photos[id]?.canDelete);

  /* ---------- 크게 보기 ---------- */
  const zoomBin = zoom ? bins.find((b) => b.key === zoom.bin) : undefined;
  const zoomPhotos = walk.photos;
  const zoomIndex = zoom ? zoomPhotos.findIndex((p) => p.id === zoom.id) : -1;
  // 다른 창에서 옮기거나 제외한 사진을 첫 번째 사진으로 바꾸어 보여 주지 않는다.
  useEffect(() => {
    if (zoom && zoomIndex < 0 && !moving) setZoom((z) => (z === zoom ? null : z));
  }, [zoom, zoomIndex, moving]);
  /** 크게 보기가 받아 둔 사진의 끝에 가까우면 같은 칸의 다음 쪽을 받는다 (칸과 같은 순서) */
  const [failedPage, setFailedPage] = useState<string>();
  useLayoutEffect(() => setFailedPage(undefined), [zoom?.id]);
  const pageFailed = Boolean(
    zoom && failedPage === zoom.id && zoomBin && zoomBin.ids.length < zoomBin.total,
  );
  const zoomMore = (retry = false) => {
    if (pageFailed && !retry) return;
    if (!zoomBin || zoomBin.ids.length >= zoomBin.total || binLoading) return;
    setFailedPage(undefined);
    const next = Math.min(zoomBin.total, zoomBin.ids.length + BIN_PAGE);
    if (filtered && organize?.loadBin) organize.loadBin(zoomBin.key, next);
    else
      loadBin.mutate(
        { bin: zoomBin.key, count: next },
        {
          onError: () => setFailedPage(zoom?.id),
        },
      );
  };
  const changedPhotos = retryMove
    ? changedSince(retryMove.sent, [dataset, full, ...(conflictReads?.extra ?? [])])
    : [];
  const unknownPhotos =
    retryMove && conflictReads
      ? unknownCount(retryMove.sent, [
          ...(conflictReads.listed ? [dataset, full] : []),
          ...conflictReads.extra,
        ])
      : 0;
  const lostMove =
    retryMove &&
    (retryMove.ids.some((id) => !binOf.has(id)) ||
      !bins.some((bin) => bin.key === retryMove.target));
  const lightboxActions = (p: Photo): LightboxAction[] => [
    {
      key: 'select',
      label: LB.select,
      shortcut: 's',
      pressed: selected.has(p.id),
      onAction: () => setSelected((s) => toggleOne(s, p.id)),
    },
    ...walk.keys.flatMap((kind) => {
      const l = dataset.labels.find((x) => x.id === kind.id);
      const shortcut = walk.keyOf(kind.id);
      if (!l || !shortcut) return [];
      const same = walk.place(p.id) === l.id;
      // 다른 사진을 저장하는 동안에는 한 번 더 받아 둔다 (pressDuringSave).
      const free =
        !viewBlocked && !waiting && (!moving || (moving.advance?.from.id ?? p.id) !== p.id);
      return {
        key: l.id,
        label: LB.moveTo(l.name),
        brief: LB.moveTo(shortLabel(l.name, labelNames)),
        shortcut,
        disabled: same || !free,
        onAction: (by: PressedBy) => pressLabel(p, l, by),
        onRefused: (why: 'disabled' | 'loading') => {
          if (!same || !free) setNotApplied({ file: p.file, text: refusal(why) });
        },
      };
    }),
    ...(labelUndo && walk.last
      ? [
          {
            key: 'undo',
            label: K.undo,
            shortcut: 'z',
            anytime: true,
            disabled: moving !== null || waiting !== null || viewBlocked || missingSelection,
            aim: `${walk.last.photo.id}:${walk.last.after}`,
            onAction: (by: PressedBy) => undoLast(p, by),
            onRefused: () => setNotApplied({ file: p.file, text: refusal('disabled') }),
          },
        ]
      : []),
  ];

  const zoomed = zoom && zoomPhotos[zoomIndex];
  const shownLabel = useRef<{ id: string; name: string | undefined } | null>(null);
  useLayoutEffect(() => {
    const before = shownLabel.current;
    const name = zoomed
      ? (dataset.labels.find((l) => l.id === walk.place(zoomed.id))?.name ?? zoomed.importedLabel)
      : undefined;
    shownLabel.current = zoomed ? { id: zoomed.id, name } : null;
    if (zoomed && before?.id === zoomed.id && before.name !== name && !walk.savedHere(zoomed.id)) {
      labelAct.changed(zoomed.id);
      setZoomMessage(null);
      setNotApplied(null);
    }
  }, [zoomed, dataset.labels, walk, labelAct]);
  if (zoomed) seen.current.add(zoomed.id);
  const mine = zoomed && walk.savedHere(zoomed.id) && walk.lastOf(zoomed.id);
  /** 이 보기에서 이름표를 붙인 사진을 다시 열었을 때의 줄 */
  const stored = mine && {
    file: zoomed.file,
    text: K.given(dataset.labels.find((l) => l.id === walk.place(zoomed.id))?.name ?? M.unlabeled),
  };
  /** Z가 되돌릴 사진. 보고 있는 사진과 다를 수 있으므로 이름을 말한다 */
  const undoHint = labelUndo && mine && walk.last && K.undoHint(walk.last.photo.file);
  const complete = (zoomBin?.ids.length ?? 0) >= (zoomBin?.total ?? 0);
  const atEnd = mine && zoomIndex === zoomPhotos.length - 1 && complete;
  /** 이름표를 붙인 뒤 머문 사진의 줄. 머문 순간부터 보이고, 다른 숫자 키를 누르면 거절한 까닭이 된다 */
  const stayedLine =
    zoomed && zoom.stayed !== undefined && zoom.stayed === walk.place(zoomed.id)
      ? K.stayed(
          stayReason({
            next: walk.next(zoomed.id),
            complete,
            atEnd: zoomIndex === zoomPhotos.length - 1,
          }),
          dataset.labels.find((l) => l.id === zoom.stayed)?.name ?? M.unlabeled,
          Boolean(labelUndo),
        )
      : null;
  const refusedHere = stayedLine !== null && notApplied?.stayed === true;

  /** 가져온 이름표(미확인)의 이름마다의 사진 수와, 그 가운데 아직 만들지 않은 이름 */
  const imported = Object.entries(full.importedLabels ?? {});
  const known = new Set(full.labels.map((l) => labelKey(l.name)));
  const missing = imported.map(([name]) => name).filter((name) => !known.has(labelKey(name)));

  /** 많은 사진을 옮긴 알림. 스크롤한 자리에서도 보이게 선택 막대의 자리에 두고, 사진을 고르는 동안에는 비켜 준다 */
  const notice = selected.size === 0 ? taken : null;

  const onlyLabel = full.labels.length === 1 ? full.labels[0] : undefined;
  const needsTarget =
    needsLabels && (!onlyLabel || [...selected].every((id) => binOf.get(id) === onlyLabel.id));
  const labelControls =
    !fixedRoles &&
    (newLabel ? (
      <form className="addlabel" onSubmit={submitLabel}>
        <label className="sr" htmlFor="newlabel">
          {M.newLabelName}
        </label>
        <input
          ref={labelInput}
          className="input"
          id="newlabel"
          placeholder={
            project.task === 'goodbad' && !full.labels.length
              ? M.firstGoodLabel
              : M.newLabelPlaceholder
          }
          aria-invalid={labelTooLong(labelName)}
          required
          value={labelName}
          onChange={(e) => setLabelName(e.target.value)}
        />
        {labelTooLong(labelName) && <span role="alert">{labelLimit}</span>}
        <Button
          type="submit"
          disabled={addLabel.isPending || !labelName.trim() || labelTooLong(labelName)}
        >
          {M.add}
        </Button>
        <Button variant="ghost" onClick={() => setNewLabel(false)}>
          {M.cancel}
        </Button>
      </form>
    ) : (
      <div>
        {caps.emptyLabels ? (
          needsLabels ? (
            <Button size="sm" variant="primary" onClick={() => setNewLabel(true)}>
              {M.addLabel}
            </Button>
          ) : (
            <LinkButton onClick={() => setNewLabel(true)}>{M.addLabel}</LinkButton>
          )
        ) : (
          <span className="small muted">{M.addLabelSoon}</span>
        )}
      </div>
    ));

  const labelNames = full.labels.map((l) => l.name);
  const asksNormal =
    operate &&
    !fixedRoles &&
    !training.active &&
    readiness.ready &&
    asksNormalLabel(project, labelNames, { declined });
  const askHere = asksNormal && manage;
  /** 아래 띠가 양품을 묻는 동안 오른쪽 칸은 같은 물음을 두지 않는다. 링크로 이 칸을 찾아온 사람과 저장 전의 확인은 남긴다. */
  const askedBelow =
    asksNormal && !legacy && !requestedRole && !(setNormal.error instanceof GoodLabelWaiting);
  const refused = setNormal.isError
    ? !(setNormal.error instanceof ApiError)
      ? M.normalFailed
      : setNormal.error.code !== 'policy_changed'
        ? setNormal.error.message
        : askHere
          ? M.normalAskChanged
          : M.normalConflict
    : null;
  const readinessNote = (
    <span className="why">
      {work?.progress ? (
        <b>{work.progress}</b>
      ) : setNormal.isPending ? (
        <span role="status">
          {askedBelow && readingEvaluations ? M.normalReading : M.normalSaving}
        </span>
      ) : asksNormal ? (
        manage ? (
          <b>{M.normalAsk}</b>
        ) : (
          M.normalAskManager
        )
      ) : answeredNormal && readiness.ready && project.normalLabel && !training.readyNote ? (
        <span role="status">
          {M.normalAsked(
            project.normalLabel,
            labelNames.filter((name) => name !== project.normalLabel),
          )}
        </span>
      ) : (readiness.ready || trySynthesis) && training.readyNote ? (
        training.readyNote
      ) : experiment ? (
        trySynthesis ? (
          SY.onlyGood
        ) : (
          SY.needNormal
        )
      ) : (
        <>
          {!readiness.ready && <b className="why-label">{M.notYet}</b>}
          {readiness.reason ?? (fixedRoles ? A.ready : '')}
        </>
      )}
    </span>
  );

  return (
    <>
      {asking && (
        <AskLabelDialog
          projectId={project.id}
          batch={asking}
          onClose={() => setAsking(null)}
          onSent={asking.moveRest}
        />
      )}
      {retryMove && (
        <div className="upload warn" role="alert" tabIndex={-1} ref={conflictNotice}>
          <p>
            {data.classificationConflict(
              retryMove.ids.length,
              retryMove.changed,
              retryMove.label?.name,
            )}
          </p>
          {changedPhotos.slice(0, NAMED).map(({ id, file, before, label }) => (
            <p key={id}>
              <bdi>{file}</bdi> · {K.changedSince(before, label)}
            </p>
          ))}
          {changedPhotos.length > NAMED && <p>{K.changedMore(changedPhotos.length - NAMED)}</p>}
          {unknownPhotos > 0 && <p>{K.unknownNow(unknownPhotos, changedPhotos.length > 0)}</p>}
          <p>{retryMove.reason}</p>
          {lostMove && <p>{data.reselectLabelMove}</p>}
          <div className="acts">
            <Button
              size="sm"
              disabled={busy || move.isPending || Boolean(lostMove)}
              onClick={() => moveTo(retryMove.ids, retryMove.target, retryMove.label)}
            >
              {data.retryLabelMove}
            </Button>
            <Button size="sm" onClick={() => setRetryMove(null)}>
              {data.dismissLabelMove}
            </Button>
          </div>
        </div>
      )}
      {imported.length > 0 && (
        <p className="small" role="note">
          <b>{K.importedCount(imported)}</b>{' '}
          {missing.length ? K.importedMissing(missing) : K.importedHow}
        </p>
      )}
      {/* 사진을 넣는 곳, 장수, 정렬을 한 줄에 둔다. 폴더는 이 줄 어디에나 놓을 수 있다. */}
      <DropZone
        compact
        className="board-summary"
        {...(!uploading && { id: 'dropzone' })}
        disabled={uploading}
        onFiles={onImport}
        onReadError={onReadError}
      >
        {!uploading && (
          <span className="drop-row" title={fixedRoles ? A.folderHint : M.addMoreHint}>
            <b>{M.addMoreTitle}</b>
            <Button size="sm" disabled={busy} onClick={() => onPick()}>
              {M.pickFolder}
            </Button>
          </span>
        )}
        <div className="summary" aria-label={M.summaryLabel}>
          <span>
            <b>{organize?.active ? M.summaryFiltered(total) : M.summaryTotal(total)}</b>
          </span>
          {bins.map((b) =>
            b.key === UNLABELED && b.total === 0 ? null : (
              <a key={b.key} href={`#bin-${b.key}`} className="summary-item" title={b.label?.name}>
                {b.label ? shortLabel(b.label.name, labelNames) : M.unlabeled}{' '}
                <b>{b.total.toLocaleString('ko-KR')}</b>
              </a>
            ),
          )}
        </div>

        {control}
      </DropZone>
      <div className="s2-grid">
        <div className="bins">
          {needsLabels && labelControls}
          {bins.map(({ key, label, ids, total: binTotal }) => {
            const unl = key === UNLABELED;
            const shownCount = Math.min(
              ids.length,
              visible[key] ?? (recommended ? 6 : BIN_FIRST_PAGE),
            );
            const shown = ids.slice(0, shownCount);
            const inBin = ids.reduce((n, id) => n + (selected.has(id) ? 1 : 0), 0);
            const allIn = binTotal > 0 && inBin === binTotal;
            const name = label?.name ?? M.unlabeled;
            return (
              <section
                key={key}
                className={['bin', unl && 'unl', overBin === key && 'over']
                  .filter(Boolean)
                  .join(' ')}
                id={`bin-${key}`}
                aria-label={M.binAria(name, binTotal)}
                onDragOver={(e) => {
                  if (!dragIds.current && !(label && e.dataTransfer.types.includes('Files')))
                    return;
                  e.preventDefault();
                  setOverBin(key);
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOverBin(null);
                }}
                onDrop={(e) => {
                  const dragged = dragIds.current;
                  if (!dragged && label && e.dataTransfer.types.includes('Files')) {
                    e.preventDefault();
                    setOverBin(null);
                    if (!busy)
                      void collectDropped(e.dataTransfer).then(
                        (files) => onImport(files, label.id),
                        onReadError,
                      );
                    return;
                  }
                  if (!dragged) return;
                  e.preventDefault();
                  dragIds.current = null;
                  setOverBin(null);
                  moveTo(dragged, key, label);
                }}
              >
                <div className="bin-head">
                  {label && renaming?.id === key ? (
                    <form
                      className="inline-form"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const next = renaming.name.trim();
                        if (!next || labelTooLong(next)) return;
                        renameLabel.mutate(
                          { labelId: key, name: next },
                          {
                            onSuccess: () => {
                              setRenaming(null);
                              void qc.invalidateQueries({ queryKey: keys.project(projectId) });
                              toast(M.labelRenamed(label.name, next));
                            },
                            onError: (err) =>
                              toast(err instanceof ApiError ? err.message : M.labelRenameFailed),
                          },
                        );
                      }}
                    >
                      <input
                        className="input"
                        aria-label={M.renameInputAria(label.name)}
                        aria-invalid={labelTooLong(renaming.name)}
                        required
                        autoFocus
                        value={renaming.name}
                        onChange={(e) => setRenaming({ id: key, name: e.target.value })}
                      />
                      {labelTooLong(renaming.name) && <span role="alert">{labelLimit}</span>}
                      <Button
                        size="sm"
                        type="submit"
                        disabled={renameLabel.isPending || labelTooLong(renaming.name)}
                      >
                        {M.save}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setRenaming(null)}>
                        {M.cancel}
                      </Button>
                    </form>
                  ) : (
                    <Tag tone={label?.tone ?? (unl || !label ? undefined : toneOf(label.name))}>
                      {fixedRoles && label ? (
                        label.id === 'good' ? (
                          A.goodRequired
                        ) : (
                          A.defectOptional
                        )
                      ) : (
                        <span title={name}>{shortLabel(name, labelNames)}</span>
                      )}
                    </Tag>
                  )}
                  <span className="count">
                    {common.photoCount(binTotal)}
                    {inBin > 0 && <span className="count-sel"> · {M.selectedIn(inBin)}</span>}
                  </span>
                  {!fixedRoles && caps.emptyLabels && label && renaming?.id !== key && (
                    <>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={M.renameAria(label.name)}
                        onClick={() => setRenaming({ id: key, name: label.name })}
                      >
                        {M.rename}
                      </Button>
                      {operate &&
                        binTotal === 0 &&
                        (manage || project.normalLabel !== label.name) && (
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={M.deleteAria(label.name)}
                            onClick={() =>
                              deleteLabel.mutate(key, {
                                onSuccess: () => {
                                  void qc.invalidateQueries({ queryKey: keys.project(projectId) });
                                  toast(M.labelDeleted(label.name));
                                },
                                onError: (err) =>
                                  toast(
                                    err instanceof ApiError ? err.message : M.labelDeleteFailed,
                                  ),
                              })
                            }
                          >
                            {M.delete}
                          </Button>
                        )}
                    </>
                  )}
                  <span className="sp" />
                  {fixedRoles && label && (
                    <Button size="sm" disabled={busy} onClick={() => onPick(key)}>
                      {M.add}
                    </Button>
                  )}
                  {binTotal > 0 && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={binLoading}
                      aria-label={allIn ? M.unselectBinAria(name) : M.selectBinAria(name)}
                      onClick={() => selectWholeBin(key, !allIn)}
                    >
                      {allIn ? M.unselectBin : M.selectBin}
                    </Button>
                  )}
                  {selected.size > inBin && !unl && label && (
                    <Button
                      size="sm"
                      disabled={busy}
                      aria-label={K.moveSelectedAria(selected.size - inBin, label.name)}
                      onClick={() => moveTo([...selected], key, label)}
                    >
                      {M.moveSelected(selected.size - inBin)}
                    </Button>
                  )}
                </div>
                {binTotal ? (
                  <>
                    <div className="grid">
                      {shown.map((id) => {
                        const p = dataset.photos[id];
                        if (!p) return null;
                        seen.current.add(id);
                        return (
                          <BoardThumb
                            key={id}
                            photo={p}
                            bin={key}
                            pressed={selected.has(id)}
                            current={current === id && selected.has(id)}
                            draggable={!busy}
                            reason={
                              [p.importedLabel && K.imported(p.importedLabel), unl && reason(id)]
                                .filter(Boolean)
                                .join(' · ') || undefined
                            }
                            handlers={handlers}
                          />
                        );
                      })}
                    </div>
                    {shownCount < binTotal && (
                      <div className="bin-more">
                        <span className="small muted">{M.shownOf(shownCount, binTotal)}</span>
                        <Button
                          size="sm"
                          disabled={binLoading}
                          onClick={() =>
                            showUpTo(key, nextVisible(shownCount, binTotal), ids.length, binTotal)
                          }
                        >
                          {M.showMore(
                            Math.min(
                              binTotal - shownCount,
                              nextVisible(shownCount, binTotal) - shownCount,
                            ),
                          )}
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={binLoading}
                          onClick={() => showUpTo(key, 'all', ids.length, binTotal)}
                        >
                          {M.showAll(binTotal)}
                        </Button>
                      </div>
                    )}
                  </>
                ) : (
                  <div className="empty-bin">{unl ? M.allLabeled : M.dropHint}</div>
                )}
              </section>
            );
          })}

          {!needsLabels && labelControls}
        </div>

        <aside className="side" aria-label={M.checks}>
          {askedBelow
            ? askHere && (
                // 물음은 아래 띠에 한 번만 있다. 답 대신 종류 분류로 바꾸는 길만 여기에 둔다.
                <div>
                  <Button
                    size="sm"
                    disabled={busy}
                    onClick={() => setPendingRole({ value: '', seen: revision })}
                  >
                    {M.normalAskKinds}
                  </Button>
                </div>
              )
            : showNormal && (
                // 정한 뒤에는 한 줄만 남긴다. 이 이름표를 다시 바꾸는 곳도 여기이다.
                <div className={answered ? 'normalbox answered' : 'warn info normalbox stack-sm'}>
                  <b>
                    <label htmlFor="normal-label">{M.normalTitle}</label>
                  </b>
                  {!answered && (
                    <p>
                      {legacy
                        ? M.normalLegacyHint
                        : !full.labels.length
                          ? M.normalNeedsLabels
                          : M.normalBody}
                    </p>
                  )}
                  {!manage && <p className="small muted">{permission.manage}</p>}
                  <select
                    ref={normalControl}
                    id="normal-label"
                    className="select"
                    value={project.normalLabel ?? ''}
                    disabled={!operate || !manage || setNormal.isPending || !full.labels.length}
                    onChange={(e) => {
                      const value = e.currentTarget.value;
                      if (legacy || trained || project.task === 'kinds')
                        setPendingRole({ value, seen: revision });
                      else saveNormal(value);
                    }}
                  >
                    <option value="">{legacy ? M.normalLegacy : M.normalNone}</option>
                    {full.labels.map((l) => (
                      <option key={l.id} value={l.name} title={l.name} disabled={ambiguous}>
                        {shortLabel(l.name, labelNames)}
                      </option>
                    ))}
                  </select>
                  {setNormal.isPending && readingEvaluations && (
                    <p className="small" role="status">
                      {M.normalReading}
                    </p>
                  )}
                  {!answered && (
                    <p className="small muted">
                      {legacy
                        ? legacy.length
                          ? M.normalLegacyNames(legacy)
                          : M.normalLegacyEmpty
                        : project.normalLabelRequired
                          ? M.normalRequired
                          : M.normalUnset}
                    </p>
                  )}
                  {askHere && (
                    <Button
                      size="sm"
                      disabled={busy}
                      onClick={() => setPendingRole({ value: '', seen: revision })}
                    >
                      {M.normalAskKinds}
                    </Button>
                  )}
                  {legacy && operate && manage && (
                    <Button
                      size="sm"
                      disabled={setNormal.isPending}
                      onClick={() => setPendingRole({ value: '', seen: revision })}
                    >
                      {M.normalLegacyStop}
                    </Button>
                  )}
                  {setNormal.error instanceof GoodLabelWaiting && wantedNormal ? (
                    <GoodLabelWaitingNote
                      waiting={setNormal.error}
                      label={wantedNormal}
                      onConfirm={(misses) =>
                        saveNormal(wantedNormal, setNormal.variables?.revision, misses)
                      }
                    />
                  ) : (
                    refused &&
                    !askHere && (
                      <p className="small" role="alert">
                        {refused}
                      </p>
                    )
                  )}
                </div>
              )}
          <h2>{M.checks}</h2>
          <div className="warns" aria-live="polite">
            {!busy && !warnings.length && !full.anomaly?.warnings.length && (
              <p className="small muted">
                {readiness.ready ? M.checksClear : (readiness.reason ?? M.notYet)}
              </p>
            )}
            {warnings.map((w) => (
              <Fragment key={w.id}>
                <WarningBox tone={w.tone} title={w.title} body={w.body}>
                  {w.action && (w.action.kind !== 'dedupe' || selected.size > 0) && (
                    <Button
                      size="sm"
                      disabled={
                        busy ||
                        (!operate && w.action.kind !== 'selectUnlabeled') ||
                        (w.action.kind === 'dedupe' && (!caps.removeDuplicates || !manage))
                      }
                      onClick={() => onWarningAction(w.action as WarningAction)}
                    >
                      {w.action.kind === 'dedupe' && !caps.removeDuplicates
                        ? common.buttonSoon(w.action.label)
                        : w.action.label}
                    </Button>
                  )}
                </WarningBox>
                {w.id === 'dups' && !manage && <p className="small muted">{permission.manage}</p>}
                {w.id === 'dups' && (
                  <DuplicatePairs pairs={duplicatePairs(full)} total={duplicatePairCount(full)} />
                )}
              </Fragment>
            ))}
          </div>
          {/* 위의 '자동 점검'은 학습할 수 있는가, 이것은 실제 불량으로 판정 기준을 확인할 수 있는가이다. */}
          {dataset.anomaly?.warnings.map((warning) => (
            <WarningBox key={warning} tone="warn" title={M.criteriaCheck} body={warning} />
          ))}
          {evaluation}
          {!fixedRoles && <p className="small muted">{M.splitNote}</p>}
          <p className="small muted">{M.selectHelp}</p>
          {!uploading && <AllowanceLine kind="uploads" />}
          {(selected.size > 0 || notice) && <div className="small">{readinessNote}</div>}
        </aside>
      </div>

      {/* 사진을 고른 동안 학습 안내는 자동 점검에 두고 그 자리에 선택 동작을 보인다. */}
      <div className="footdock">
        {notice && (
          <div className="selbar undobar" role={notice.partial ? 'alert' : 'status'}>
            <b>{notice.text}</b>
            {notice.left && (
              <Button
                size="sm"
                className="to"
                disabled={busy}
                onClick={() => undoMove(notice.left!)}
              >
                {K.undo}
              </Button>
            )}
            {notice.text !== K.undoing && (
              <Button size="sm" onClick={() => setTaken(null)}>
                {K.close}
              </Button>
            )}
          </div>
        )}
        {selected.size > 0 && (
          <div className="selbar" role="region" aria-label={M.selectedBar}>
            {moving ? (
              <>
                <b aria-live="polite">{M.moving(moving.done, moving.total)}</b>
                <ProgressBar
                  value={moving.total ? moving.done / moving.total : null}
                  label={M.movingAria}
                  className="loading-bar"
                />
              </>
            ) : (
              <SelectionActions
                count={selected.size}
                labelCount={dataset.labels.length}
                targets={
                  <>
                    {needsTarget && !newLabel ? (
                      <Button size="sm" className="to" onClick={() => setNewLabel(true)}>
                        {onlyLabel ? M.secondLabelAction : M.firstLabelAction}
                      </Button>
                    ) : (
                      <span className="selbar-hint">
                        {newLabel
                          ? M.enterLabel
                          : dataset.labels.length
                            ? M.selectedHint
                            : M.addLabelSoon}
                      </span>
                    )}
                    {!needsTarget &&
                      dataset.labels.map((l) => (
                        <Button
                          key={l.id}
                          size="sm"
                          className="to"
                          title={l.name}
                          aria-label={M.moveTo(l.name)}
                          disabled={busy || [...selected].every((id) => binOf.get(id) === l.id)}
                          onClick={() => moveTo([...selected], l.id, l)}
                        >
                          {M.moveTo(shortLabel(l.name, labelNames))}
                        </Button>
                      ))}
                  </>
                }
              >
                {work?.canExclude && excludable && (
                  <Button
                    size="sm"
                    aria-label={W.bulk.excludeAria(selected.size)}
                    disabled={busy}
                    onClick={() => {
                      const ids = [...selected];
                      work.exclude(ids, chosenRevisions(), () =>
                        setSelected((s) => new Set([...s].filter((id) => !ids.includes(id)))),
                      );
                    }}
                  >
                    {W.bulk.exclude}
                  </Button>
                )}
                {caps.removePhotos &&
                  (manage ||
                    (selected.size === 1 &&
                      [...selected].every((id) => dataset.photos[id]?.canDelete))) && (
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={busy}
                      onClick={() => setConfirmRemove(chosenRevisions())}
                    >
                      {M.remove}
                    </Button>
                  )}
                {caps.removePhotos && !manage && (
                  <span className="small">{permission.ownPhoto}</span>
                )}
                {work?.canAssign && (
                  <Button
                    size="sm"
                    aria-label={W.bulk.assignAria(selected.size)}
                    disabled={busy}
                    onClick={() => work.assign({ ids: [...selected] }, selected.size)}
                  >
                    {W.bulk.assign}
                  </Button>
                )}
                {organize?.canEdit && (
                  <Button
                    size="sm"
                    disabled={busy}
                    aria-label={O.info.openAria(selected.size)}
                    onClick={() =>
                      organize.editInfo({ selection: { ids: [...selected] }, kind: 'selected' })
                    }
                  >
                    {O.info.open}
                  </Button>
                )}
                <Button size="sm" onClick={() => setSelected(new Set())}>
                  {M.clearSelection}
                </Button>
              </SelectionActions>
            )}
          </div>
        )}
        <div className="footbar sticky">
          {duplicates && selected.size === 0 && (
            <div className="row">
              <b>{M.duplicateCount(duplicatePairCount(full))}</b>
              <Button
                size="sm"
                disabled={busy || !operate || !manage || !caps.removeDuplicates}
                onClick={() => setReviewDuplicates(true)}
              >
                {M.checkDuplicates}
              </Button>
            </div>
          )}
          {askHere && selected.size === 0 && !setNormal.isPending ? (
            <NormalQuestion
              key={revision}
              labels={full.labels}
              disabled={busy}
              error={refused}
              onAnswer={(name) => {
                setAnsweredNormal(true);
                saveNormal(name);
              }}
            />
          ) : (
            <>
              {selected.size === 0 && readinessNote}
              <NextTrainingButton
                variant={
                  training.operate && !training.settings && !selected.size ? 'primary' : 'default'
                }
                title={operate ? undefined : '이 작업에 필요한 권한이 없습니다.'}
                disabled={!operate || (!readiness.ready && !trySynthesis) || busy || askHere}
                onClick={() =>
                  navigate(`/p/${projectId}/train${training.settings ? '/advanced/settings' : ''}`)
                }
              >
                {training.label}
              </NextTrainingButton>
            </>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={question !== null}
        onOpenChange={(open) => {
          if (!open) setQuestion(null);
        }}
        title={
          !question
            ? ''
            : question.imported && question.differing && question.label
              ? K.replaceImported(question.imported, question.label.name)
              : K.moveTitle(question.count, question.label?.name)
        }
        body={
          !question
            ? ''
            : question.imported
              ? K.replaceBody(question.file)
              : [
                  K.unseen(question.unseen),
                  question.differing > 0 && K.differing(question.differing),
                  question.label && K.confirms,
                ]
                  .filter(Boolean)
                  .join(' ')
        }
        keepLabel={common.cancel}
        confirmLabel={question?.imported ? K.replace : K.move}
        onConfirm={() => question?.go()}
      />
      {reviewDuplicates && (
        <DuplicateReviewDrawer
          key={projectId}
          projectId={projectId}
          disabled={!manage || busy}
          onClose={() => setReviewDuplicates(false)}
        />
      )}
      <ConfirmDialog
        open={pendingRole !== undefined}
        onOpenChange={(open) => {
          if (!open) setPendingRole(undefined);
        }}
        title={M.normalConfirm}
        body={
          askHere && pendingRole?.value === ''
            ? M.changeToKinds
            : M.normalChange(project.normalLabel, pendingRole?.value || null, legacy != null)
        }
        keepLabel={common.cancel}
        confirmLabel={M.normalSave}
        onConfirm={() => {
          if (pendingRole) saveNormal(pendingRole.value, pendingRole.seen);
        }}
      />
      <ConfirmDialog
        open={!!confirmRemove}
        onOpenChange={(open) => !open && setConfirmRemove(null)}
        title={M.removeTitle(Object.keys(confirmRemove ?? {}).length)}
        body={`${M.removeBody} ${work?.canExclude ? W.bulk.removeHint : ''}`.trim()}
        keepLabel={common.cancel}
        confirmLabel={M.removeConfirm}
        onConfirm={() => {
          if (!confirmRemove) return;
          const n = Object.keys(confirmRemove).length;
          remove.mutate(confirmRemove, {
            onSuccess: () => {
              setSelected((s) => pruneSelection(s, (id) => !Object.hasOwn(confirmRemove, id)));
              toast(M.removed(n));
            },
            onError: (err) => {
              if (!saidInOutcome(err))
                toast(err instanceof ApiError ? err.message : M.removeFailed);
            },
          });
        }}
      />

      {zoom && zoomIndex >= 0 && (
        <PhotoLightbox
          photos={zoomPhotos}
          index={zoomIndex}
          total={zoomBin && zoomBin.total + walk.stayed}
          onNearEnd={() => zoomMore()}
          loadingMore={binLoading}
          onIndex={(i) => {
            const p = zoomPhotos[i];
            // 끝 사진에서 누른 End, 첫 사진에서 누른 Home은 사진을 떠나지 않는다. 머문 사진의 줄과 규칙을 그대로 둔다.
            if (!p || p.id === zoom.id) return;
            setZoomMessage(null);
            setNotApplied(null);
            setZoom({ bin: zoom.bin, id: p.id });
          }}
          onClose={() => setZoom(null)}
          feedback={
            (pageFailed || zoomMessage || notApplied || waiting || walk.newKind || stored) && (
              <>
                {pageFailed && (
                  <div className="row" role="alert">
                    <span className="form-error small">{K.pageFailed}</span>
                    <Button size="sm" onClick={() => zoomMore(true)}>
                      {K.retryPage}
                    </Button>
                  </div>
                )}
                {stored && !zoomMessage && (
                  <p className="small">
                    <bdi>{stored.file}</bdi> · <span>{stored.text}</span>
                  </p>
                )}
                {zoomMessage && (
                  <p
                    className={zoomMessage.failed ? 'form-error small' : 'small'}
                    role={zoomMessage.failed ? 'alert' : 'status'}
                  >
                    <bdi>{zoomMessage.file}</bdi> · <span>{zoomMessage.text}</span>
                  </p>
                )}
                {stayedLine && (
                  <p
                    key={refusedHere ? 'refused' : 'stayed'}
                    className={refusedHere ? 'form-error lb-stayed' : 'lb-stayed'}
                    role={refusedHere ? 'alert' : 'status'}
                  >
                    <bdi>{zoomed?.file}</bdi> ·{' '}
                    <span>
                      {refusedHere && `${K.keyRefused} `}
                      {stayedLine}
                    </span>
                  </p>
                )}
                {!stayedLine && (undoHint || atEnd) && (
                  <p className="small muted">
                    {[undoHint, atEnd && K.lastPhoto].filter(Boolean).join(' ')}
                  </p>
                )}
                {waiting && (
                  <p className="small" role="status">
                    <bdi>{waiting.photo.file}</bdi> · <span>{K.waiting(waiting.label.name)}</span>
                  </p>
                )}
                {notApplied && !notApplied.stayed && (
                  <p className="form-error small" role="alert">
                    <bdi>{notApplied.file}</bdi> · <span>{notApplied.text}</span>
                  </p>
                )}
                {walk.newKind && (
                  <p className="small" role="status">
                    {K.newKind(walk.newKind.name, walk.keyOf(walk.newKind.id))}
                  </p>
                )}
              </>
            )
          }
          caption={(p) => {
            const l = dataset.labels.find((x) => x.id === walk.place(p.id));
            return (
              <span className="vs">
                <Tag small tone={l?.tone ?? (l ? toneOf(l.name) : undefined)}>
                  {l ? <span title={l.name}>{shortLabel(l.name, labelNames)}</span> : M.unlabeled}
                </Tag>
                {p.importedLabel && !l && <b className="small">{K.imported(p.importedLabel)}</b>}
                {setNormal.isPending && (
                  <span className="small" role="status">
                    {M.normalSaving}
                  </span>
                )}
              </span>
            );
          }}
          actions={lightboxActions}
          controls={(p, ready) => (
            <>
              <PhotoClaimSlot photoId={p.id} ready={ready} />
              {fixedRoles ? (
                <form
                  key={JSON.stringify([p.id, p.groupKey])}
                  className="inline-form"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setZoomMessage(null);
                    const value = new FormData(e.currentTarget).get('groupKey');
                    if (typeof value === 'string')
                      group.mutate(
                        {
                          photoId: p.id,
                          groupKey: value.trim() || null,
                          expectedGroupKey: p.groupKey ?? null,
                        },
                        {
                          onSuccess: () => notifyPhoto(p.id, A.saved),
                          onError: (err) =>
                            notifyPhoto(
                              p.id,
                              err instanceof ApiError ? err.message : A.saveFailed,
                              true,
                            ),
                        },
                      );
                  }}
                >
                  <label>
                    {A.group}{' '}
                    <input
                      className="input"
                      name="groupKey"
                      defaultValue={p.groupKey ?? ''}
                      maxLength={128}
                      aria-describedby="group-hint"
                    />
                  </label>
                  <Button size="sm" type="submit" disabled={busy}>
                    {M.save}
                  </Button>
                  <span id="group-hint" className="small muted">
                    {A.groupHint}
                  </span>
                </form>
              ) : (
                <ExpertFlag
                  key={p.id}
                  projectId={projectId}
                  photoId={p.id}
                  inViewer
                  ready={ready}
                />
              )}
            </>
          )}
        />
      )}
    </>
  );
}

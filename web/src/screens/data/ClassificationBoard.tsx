import { AskLabelDialog, type AskBatch } from '../access/LabelRequest';
import { isRevisionConflict } from '../../api/errors';
import { permission } from '../../messages.access';
import { AllowanceLine } from '../../components/AllowanceLine';
import { useLabelOrder } from './useLabelOrder';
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
  useAddLabel,
  useAnomalyGroup,
  useDeleteLabel,
  useRenameLabel,
  useCapabilities,
  useLoadBin,
  useMovePhotos,
  useRemovePhotos,
  type ClassificationDataset,
  keys,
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
import { FolderIcon, LockIcon } from '../../components/icons';
import { PhotoLightbox, type LightboxAction } from '../../components/PhotoLightbox';
import { PhotoThumb } from '../../components/PhotoThumb';
import { ProgressBar } from '../../components/ProgressBar';
import { Tag } from '../../components/Tag';
import { usePageToast } from '../../components/Toast';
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
  labelSize,
  labelTone,
  totalPhotoCount,
  unlabeledSize,
} from '../../domain/dataset';
import {
  BIN_FIRST_PAGE,
  nextVisible,
  pruneSelection,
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
  /** 폴더 고르기 창을 열어 올린다 (이름표를 주면 그 이름표로) */
  onImport: (files: File[]) => void;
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
      ariaLabel={`${photo.file}${photo.duplicateOf ? M.duplicateAria : ''}`}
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

type ZoomTarget = { bin: string; id: string };
type Advance = { from: ZoomTarget; to: ZoomTarget | null };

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
}: BoardProps) {
  /** 학습 준비·점검·양품 이름표 자동 지정은 조건과 관계없이 전체 사진으로 본다 */
  const full = base ?? dataset;
  const organize = useOrganizeContext();
  const navigate = useNavigate();
  const toast = usePageToast();
  const qc = useQueryClient();
  const { setNormal, saveNormal, revision, declined } = normal;
  /** 이 화면에서 양품을 답했으면 고른 뜻을 학습 단추 옆에 다시 보인다 */
  const [answeredNormal, setAnsweredNormal] = useState(false);
  const group = useAnomalyGroup(projectId);
  const experiment = synthesisEntry(project, full);
  const trySynthesis = experiment === 'available';
  const training = dataTraining(project, trySynthesis);
  const { operate } = training;
  const manage = project.access?.actions.includes('manage') ?? true;
  const fixedRoles = dataset.anomaly !== undefined;
  const move = useMovePhotos(projectId);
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
  } | null>(null);
  useEffect(() => {
    if (retryMove) conflictNotice.current?.focus();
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
        (project.task === 'kinds' && (requestedRole || !!project.normalLabel))));
  useEffect(() => {
    if (!requestedRole || !showNormal) return;
    normalControl.current?.scrollIntoView({ block: 'nearest' });
    normalControl.current?.focus({ preventScroll: true });
  }, [requestedRole, showNormal]);
  const [zoom, setZoom] = useState<ZoomTarget | null>(() =>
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
    if (!zoom) setZoomMessage(null);
  }, [zoom]);
  const notifyPhoto = (id: string, text: string, failed = false) => {
    if (zoomOpen.current) setZoomMessage({ file: dataset.photos[id]?.file ?? '', text, failed });
    else toast(text);
  };
  const [confirmRemove, setConfirmRemove] = useState(false);
  // 직접 연 사진은 한 번만 찾는다. 이름표를 옮겨 첫 쪽에서 사라져도 보드로 돌아갈 수 있다.
  useEffect(() => {
    if (requested && request?.linked && zoom?.id === requested)
      void navigate(location, { replace: true, state: null });
  }, [requested, request?.linked, zoom?.id, navigate, location]);
  const [pendingRole, setPendingRole] = useState<{ value: string; seen: string | undefined }>();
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

  // 도우미 승인 카드의 `화면에서 보기`: 주소의 show=사진번호,… 를 선택 상태로 보이고 첫 사진으로 스크롤한다.
  const [search, setSearch] = useSearchParams();
  const showParam = search.get('show');
  const showDone = useRef(false);
  useEffect(() => {
    if (!showParam || showDone.current) return;
    showDone.current = true;
    const want = showParam.split(',').filter((id) => id in dataset.photos);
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
  }, [showParam, dataset.photos, bins, binOf, setSearch]);

  // 옮기거나 뺀 뒤 사라진 사진은 선택에서 뺀다. 조건이 있는 칸 전체 선택은 사진보다 번호가 먼저 올 수 있으므로
  // 아직 받지 않은 사진이 아니라, 받아 두었다가 없어진 사진만 뺀다.
  const seenPhotos = useRef(dataset.photos);
  useEffect(() => {
    const before = seenPhotos.current;
    seenPhotos.current = dataset.photos;
    setSelected((s) => pruneSelection(s, (id) => id in dataset.photos || !(id in before)));
  }, [dataset.photos]);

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
        !document.querySelector('[role="dialog"],[role="alertdialog"]')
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
  const moveTo = (ids: string[], target: string, label?: Label, advance?: Advance) => {
    if (moving || binLoading || work?.busy) return;
    const real = ids.filter((id) => binOf.get(id) !== target);
    setRetryMove(null);
    setZoomMessage(null);
    if (real.length === 0) return;
    const revisions = Object.fromEntries(
      real.flatMap((id) => {
        const revision = dataset.photos[id]?.revision;
        return revision === undefined ? [] : [[id, revision]];
      }),
    );
    setMoving({ done: 0, total: real.length, advance });
    move.mutate(
      {
        ids: real,
        target,
        revisions: revisions && Object.keys(revisions).length ? revisions : undefined,
        onProgress: (done, total) => setMoving({ done, total, advance }),
      },
      {
        onSuccess: () => {
          setSelected((s) => new Set([...s].filter((id) => !real.includes(id))));
          const message = label ? M.moved(real.length, label.name) : M.movedUnlabeled(real.length);
          if (advance?.to) notifyPhoto(advance.from.id, message);
          else toast(message);
          if (advance) setZoom((z) => (z === advance.from ? advance.to : z));
        },
        onError: (err) => {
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
              moveRest: () => rest.length > 0 && moveTo(rest, target, label),
            });
          } else if (isRevisionConflict(err)) {
            setZoom(null);
            setRetryMove({
              ids: real,
              target,
              label,
              reason: err.message,
              changed: err.code === 'revision_conflict',
            });
          } else notifyPhoto(real[0]!, err instanceof ApiError ? err.message : M.moveFailed, true);
        },
        onSettled: () => setMoving(null),
      },
    );
  };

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
  const showUpTo = (key: string, count: number | 'all', loaded: number, total: number) => {
    const want = count === 'all' ? total : count;
    if (want > loaded && filtered && organize?.loadBin) {
      organize.loadBin(key, count);
      setVisible((v) => ({ ...v, [key]: want }));
    } else if (want > loaded)
      loadBin.mutate(
        { bin: key, count },
        {
          onSuccess: () => setVisible((v) => ({ ...v, [key]: want })),
          onError: (err) => toast(err instanceof ApiError ? err.message : common.loadFailedTitle),
        },
      );
    else setVisible((v) => ({ ...v, [key]: want }));
  };

  const onWarningAction = (a: WarningAction) => {
    if (a.kind === 'dedupe') setReviewDuplicates(true);
    else if (a.kind === 'selectUnlabeled') selectWholeBin(UNLABELED, true);
    else onPick(a.labelId);
  };

  const submitLabel = (e: FormEvent) => {
    e.preventDefault();
    const name = labelName.trim();
    if (!name) return;
    addLabel.mutate(name, {
      onSuccess: () => {
        setNewLabel(false);
        setLabelName('');
        toast(M.labelCreated(name));
      },
      onError: (err) => toast(err instanceof ApiError ? err.message : M.labelCreateFailed),
    });
  };

  const readiness = full.inputIssues
    ? { ready: false, reason: W.format.blocked(full.inputIssues.total) }
    : (full.anomaly ?? classificationReadiness(full));
  // 샘플은 일부러 작은 연습용 자료(양품 12 · 불량 12)라 "이름표당 20장 이상" 권고로 시작하지 않는다.
  const warnings = classificationWarnings(full, project.normalLabel).filter(
    (w) =>
      (!fixedRoles || w.action?.kind === 'dedupe' || w.action?.kind === 'selectUnlabeled') &&
      !(project.sample && w.id.startsWith('few-')),
  );
  const total = totalPhotoCount(dataset);
  const ambiguous = warnings.some((w) => w.id === 'ambiguous');
  const busy =
    moving !== null ||
    uploading ||
    group.isPending ||
    binLoading ||
    setNormal.isPending ||
    remove.isPending ||
    Boolean(work?.busy);

  /** 남의 사진은 관리 권한이 있어야 제외할 수 있다 (서버 access.can_delete_photo와 같다) */
  const excludable = manage || [...selected].every((id) => dataset.photos[id]?.canDelete);

  /* ---------- 크게 보기 ---------- */
  const zoomBin = zoom ? bins.find((b) => b.key === zoom.bin) : undefined;
  const zoomPhotos: Photo[] = useMemo(
    () =>
      (zoomBin?.ids ?? []).map((id) => dataset.photos[id]).filter((p): p is Photo => Boolean(p)),
    [zoomBin, dataset.photos],
  );
  // 서버에서 갱신한 칸이 로컬 이동 완료보다 먼저 그려질 수 있다. 직접 옮긴 사진을
  // 계속 보고 있을 때만 같은 칸의 다음 사진으로 창과 키보드 초점을 유지한다.
  const advance = moving?.advance;
  const viewing =
    advance && moving.done === moving.total && zoom === advance.from && move.isSuccess
      ? advance.to
      : zoom;
  const zoomIndex = viewing ? zoomPhotos.findIndex((p) => p.id === viewing.id) : -1;
  // 다른 창에서 옮기거나 제외한 사진을 첫 번째 사진으로 바꾸어 보여 주지 않는다.
  useEffect(() => {
    if (zoom && zoomIndex < 0 && !moving) setZoom((z) => (z === zoom ? null : z));
  }, [zoom, zoomIndex, moving]);
  /** 크게 보기가 받아 둔 사진의 끝에 가까우면 같은 칸의 다음 쪽을 받는다 (칸과 같은 순서) */
  const zoomMore = () => {
    if (!zoomBin || zoomBin.ids.length >= zoomBin.total || binLoading) return;
    const next = Math.min(zoomBin.total, zoomBin.ids.length + BIN_PAGE);
    if (filtered && organize?.loadBin) organize.loadBin(zoomBin.key, next);
    else
      loadBin.mutate(
        { bin: zoomBin.key, count: next },
        {
          onError: (err) => toast(err instanceof ApiError ? err.message : common.loadFailedTitle),
        },
      );
  };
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
    ...dataset.labels.slice(0, 9).map((l, i) => ({
      key: l.id,
      label: LB.moveTo(l.name),
      shortcut: String(i + 1),
      disabled: busy || binOf.get(p.id) === l.id,
      onAction: () => {
        // 옮기면 이 칸에서 빠지므로 같은 자리의 다음 사진을 보여 준다.
        const nextId = zoomPhotos[zoomIndex + 1]?.id ?? zoomPhotos[zoomIndex - 1]?.id ?? null;
        if (zoom)
          moveTo([p.id], l.id, l, { from: zoom, to: nextId ? { ...zoom, id: nextId } : null });
      },
    })),
  ];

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
          maxLength={12}
          required
          value={labelName}
          onChange={(e) => setLabelName(e.target.value)}
        />
        <Button type="submit" disabled={addLabel.isPending || !labelName.trim()}>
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
        <span role="status">{M.normalSaving}</span>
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
      {!uploading && (
        <DropZone compact id="dropzone" onFiles={onImport} onReadError={onReadError}>
          <span className="drop-row">
            <FolderIcon />
            <span>
              <b>{M.addMoreTitle}</b>{' '}
              <span className="muted small">{fixedRoles ? A.folderHint : M.addMoreHint}</span>
              <AllowanceLine kind="uploads" inline />
            </span>
            <Button size="sm" disabled={busy} onClick={() => onPick()}>
              {M.pickFolder}
            </Button>
          </span>
          <span className="privacy">
            <LockIcon /> {data.privacyShort}
          </span>
        </DropZone>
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
      <div className="board-summary">
        <div className="summary" aria-label={M.summaryLabel}>
          <span>
            <b>{organize?.active ? M.summaryFiltered(total) : M.summaryTotal(total)}</b>
          </span>
          {bins.map((b) =>
            b.key === UNLABELED && b.total === 0 ? null : (
              <a key={b.key} href={`#bin-${b.key}`} className="summary-item">
                {b.label?.name ?? M.unlabeled} <b>{b.total.toLocaleString('ko-KR')}</b>
              </a>
            ),
          )}
        </div>

        {control}
      </div>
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
                  if (!dragIds.current) return;
                  e.preventDefault();
                  setOverBin(key);
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOverBin(null);
                }}
                onDrop={(e) => {
                  const dragged = dragIds.current;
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
                        if (!next) return;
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
                        maxLength={12}
                        required
                        autoFocus
                        value={renaming.name}
                        onChange={(e) => setRenaming({ id: key, name: e.target.value })}
                      />
                      <Button size="sm" type="submit" disabled={renameLabel.isPending}>
                        {M.save}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setRenaming(null)}>
                        {M.cancel}
                      </Button>
                    </form>
                  ) : (
                    <Tag tone={label?.tone ?? (unl || !label ? undefined : toneOf(label.name))}>
                      {fixedRoles && label
                        ? label.id === 'good'
                          ? A.goodRequired
                          : A.defectOptional
                        : name}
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
                        return (
                          <BoardThumb
                            key={id}
                            photo={p}
                            bin={key}
                            pressed={selected.has(id)}
                            current={current === id && selected.has(id)}
                            draggable={!busy}
                            reason={unl ? reason(id) : undefined}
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
          {showNormal && (
            <div className="warn info normalbox stack-sm">
              <b>
                <label htmlFor="normal-label">{M.normalTitle}</label>
              </b>
              <p>
                {legacy
                  ? M.normalLegacyHint
                  : !full.labels.length
                    ? M.normalNeedsLabels
                    : M.normalBody}
              </p>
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
                    setPendingRole({ value, seen: revision as never });
                  else saveNormal(value);
                }}
              >
                <option value="">{legacy ? M.normalLegacy : M.normalNone}</option>
                {full.labels.map((l) => (
                  <option key={l.id} value={l.name} disabled={ambiguous}>
                    {l.name}
                  </option>
                ))}
              </select>
              <p className="small muted">
                {legacy
                  ? legacy.length
                    ? M.normalLegacyNames(legacy)
                    : M.normalLegacyEmpty
                  : project.normalLabel
                    ? M.normalSet(project.normalLabel)
                    : project.normalLabelRequired
                      ? M.normalRequired
                      : M.normalUnset}
              </p>
              {legacy && operate && manage && (
                <Button
                  size="sm"
                  disabled={setNormal.isPending}
                  onClick={() => setPendingRole({ value: '', seen: revision as never })}
                >
                  {M.normalLegacyStop}
                </Button>
              )}
              {refused && !askHere && (
                <p className="small" role="alert">
                  {refused}
                </p>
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
                  {w.action && (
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
          {!fixedRoles && <p className="small muted">{M.splitNote}</p>}
          <p className="small muted">{M.selectHelp}</p>
          {selected.size > 0 && <div className="small">{readinessNote}</div>}
        </aside>
      </div>

      {/* 사진을 고른 동안 학습 안내는 자동 점검에 두고 그 자리에 선택 동작을 보인다. */}
      <div className="footdock">
        {selected.size > 0 && (
          <div className="selbar" role="region" aria-label={M.selectedBar}>
            {moving ? (
              <>
                <b aria-live="polite">{M.moving(moving.done, moving.total)}</b>
                <ProgressBar
                  value={moving.total ? moving.done / moving.total : 0}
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
                          disabled={busy || [...selected].every((id) => binOf.get(id) === l.id)}
                          onClick={() => moveTo([...selected], l.id, l)}
                        >
                          {M.moveTo(l.name)}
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
                      work.exclude(ids, () =>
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
                      onClick={() => setConfirmRemove(true)}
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
                variant={training.operate && !training.settings ? 'primary' : 'default'}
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
        body={M.normalChange(project.normalLabel, pendingRole?.value || null, legacy != null)}
        keepLabel={common.cancel}
        confirmLabel={M.normalSave}
        onConfirm={() => {
          if (pendingRole) saveNormal(pendingRole.value, pendingRole.seen);
        }}
      />
      <ConfirmDialog
        open={confirmRemove}
        onOpenChange={setConfirmRemove}
        title={M.removeTitle(selected.size)}
        body={`${M.removeBody} ${work?.canExclude ? W.bulk.removeHint : ''}`.trim()}
        keepLabel={common.cancel}
        confirmLabel={M.removeConfirm}
        onConfirm={() => {
          const n = selected.size;
          remove.mutate([...selected], {
            onSuccess: () => {
              setSelected(new Set());
              toast(M.removed(n));
            },
            onError: (err) => toast(err instanceof ApiError ? err.message : M.removeFailed),
          });
        }}
      />

      {zoom && zoomIndex >= 0 && (
        <PhotoLightbox
          photos={zoomPhotos}
          index={zoomIndex}
          total={zoomBin?.total}
          onNearEnd={zoomMore}
          loadingMore={binLoading}
          onIndex={(i) => {
            const p = zoomPhotos[i];
            if (p) {
              setZoomMessage(null);
              setZoom({ bin: zoom.bin, id: p.id });
            }
          }}
          onClose={() => setZoom(null)}
          feedback={
            zoomMessage && (
              <p
                className={zoomMessage.failed ? 'form-error small' : 'small'}
                role={zoomMessage.failed ? 'alert' : 'status'}
              >
                <bdi>{zoomMessage.file}</bdi> · <span>{zoomMessage.text}</span>
              </p>
            )
          }
          caption={(p) => {
            const l = dataset.labels.find((x) => x.id === binOf.get(p.id));
            return (
              <span className="vs">
                <Tag small tone={l?.tone ?? (l ? toneOf(l.name) : undefined)}>
                  {l?.name ?? M.unlabeled}
                </Tag>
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
                  key={p.id}
                  className="inline-form"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setZoomMessage(null);
                    const value = new FormData(e.currentTarget).get('groupKey');
                    if (typeof value === 'string')
                      group.mutate(
                        { photoId: p.id, groupKey: value.trim() || null },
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

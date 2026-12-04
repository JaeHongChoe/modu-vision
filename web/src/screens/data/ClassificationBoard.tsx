import { AllowanceLine } from '../../components/AllowanceLine';
import { useLabelOrder } from './useLabelOrder';
import { ExpertFlag } from '../access/ExpertFlag';
import { useLocation } from 'react-router-dom';
import {
  Fragment,
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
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
  useRemoveDuplicates,
  useRemovePhotos,
  type ClassificationDataset,
  keys,
  useSetNormalLabel,
  type Label,
  type Photo,
  type Project,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { ConfirmDialog } from '../../components/Dialogs';
import { DropZone } from '../../components/DropZone';
import { FolderIcon, LockIcon } from '../../components/icons';
import { PhotoLightbox, type LightboxAction } from '../../components/PhotoLightbox';
import { PhotoThumb } from '../../components/PhotoThumb';
import { ProgressBar } from '../../components/ProgressBar';
import { Tag } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import {
  classificationReadiness,
  classificationWarnings,
  type WarningAction,
} from '../../domain/checks';
import {
  UNLABELED,
  duplicatePairCount,
  duplicatePairs,
  labelSize,
  labelTone,
  recognisedNormalLabel,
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
import {
  anomaly as A,
  board as M,
  checks as checksText,
  common,
  data,
  lightbox as LB,
} from '../../messages';
import { DuplicatePairs } from './DuplicatePairs';
import { UploadPanel } from './UploadPanel';
import type { Uploader } from './useUpload';

/** 사용자가 '지정 안 함'을 골랐다면 이름으로 알아본 이름표를 다시 자동 지정하지 않는다 (이 브라우저에만 기억). */
const declinedKey = (projectId: string) => `mv-normal-declined:${projectId}`;
function declinedNormal(projectId: string): boolean {
  try {
    return localStorage.getItem(declinedKey(projectId)) === '1';
  } catch {
    return false;
  }
}
function declineNormal(projectId: string, declined: boolean): void {
  try {
    if (declined) localStorage.setItem(declinedKey(projectId), '1');
    else localStorage.removeItem(declinedKey(projectId));
  } catch {
    /* 저장소를 못 쓰면 기억하지 않는다 */
  }
}

interface BoardProps {
  projectId: string;
  project: Project;
  dataset: ClassificationDataset;
  uploader: Uploader;
  /** 폴더 고르기 창을 열어 올린다 (이름표를 주면 그 이름표로) */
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
}: {
  photo: Photo;
  bin: string;
  pressed: boolean;
  draggable: boolean;
  handlers: { current: ThumbHandlers };
  reason?: string | undefined;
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

interface Bin {
  key: string;
  label?: Label;
  /** 받아 둔 사진 */
  ids: string[];
  /** 서버가 센 전체 사진 수 (받아 둔 것보다 많을 수 있다) */
  total: number;
}

/** 이름표 칸 방식: 사진을 골라 옮기거나 칸 사이로 끌어 옮긴다. 사진을 크게 보고 그 자리에서 옮길 수도 있다. */
export function ClassificationBoard({ projectId, project, dataset, uploader, onPick }: BoardProps) {
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const setNormal = useSetNormalLabel(projectId);
  const group = useAnomalyGroup(projectId);
  const operate = project.access?.actions.includes('operate') ?? true;
  const fixedRoles = dataset.anomaly !== undefined;
  const move = useMovePhotos(projectId);
  const loadBin = useLoadBin(projectId);
  const remove = useRemovePhotos(projectId);
  const dedupe = useRemoveDuplicates(projectId);
  const addLabel = useAddLabel(projectId);
  const renameLabel = useRenameLabel(projectId);
  const deleteLabel = useDeleteLabel(projectId);
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null);
  const caps = useCapabilities();

  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const anchor = useRef<string | null>(null);
  const [visible, setVisible] = useState<Record<string, number>>({});
  const [newLabel, setNewLabel] = useState(false);
  const [labelName, setLabelName] = useState('');
  const [overBin, setOverBin] = useState<string | null>(null);
  const [moving, setMoving] = useState<{ done: number; total: number } | null>(null);
  const requested = (useLocation().state as { photoId?: string } | null)?.photoId;
  const [zoom, setZoom] = useState<{ bin: string; id: string } | null>(() =>
    requested
      ? {
          id: requested,
          bin: dataset.labels.find((l) => l.photoIds.includes(requested))?.id ?? UNLABELED,
        }
      : null,
  );
  const [confirmRemove, setConfirmRemove] = useState(false);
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

  // 옮기거나 뺀 뒤 사라진 사진은 선택에서 뺀다.
  useEffect(() => {
    setSelected((s) => pruneSelection(s, (id) => id in dataset.photos));
  }, [dataset.photos]);

  useEffect(() => {
    if (newLabel) labelInput.current?.focus();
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

  const moveTo = (ids: string[], target: string, label?: Label, after?: () => void) => {
    if (moving) return;
    const real = ids.filter((id) => binOf.get(id) !== target);
    if (real.length === 0) return;
    setMoving({ done: 0, total: real.length });
    move.mutate(
      { ids: real, target, onProgress: (done, total) => setMoving({ done, total }) },
      {
        onSuccess: () => {
          setSelected((s) => new Set([...s].filter((id) => !real.includes(id))));
          toast(label ? M.moved(real.length, label.name) : M.movedUnlabeled(real.length));
          after?.();
        },
        onError: (err) => toast(err instanceof ApiError ? err.message : M.moveFailed),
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
    if (want > loaded)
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
    if (a.kind === 'dedupe')
      dedupe.mutate(undefined, {
        onSuccess: (r) => toast(M.dedupeDone(r.removed)),
        onError: (err) => toast(err instanceof ApiError ? err.message : M.dedupeFailed),
      });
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

  // 이름으로 정상을 알아볼 수 있으면 사용자가 묻기 전에 그 이름표를 정상으로 지정한다 (바꿀 수 있다).
  const autoNormal = useRef(false);
  useEffect(() => {
    if (!operate || autoNormal.current || project.task !== 'goodbad' || project.normalLabel) return;
    if (declinedNormal(projectId)) return;
    const names = dataset.labels.filter((l) => labelSize(l) > 0).map((l) => l.name);
    const found = names.length >= 2 ? recognisedNormalLabel(names) : null;
    if (!found) return;
    autoNormal.current = true;
    setNormal.mutate(found);
  }, [operate, dataset.labels, project.task, project.normalLabel, projectId, setNormal]);

  const readiness = dataset.anomaly ?? classificationReadiness(dataset);
  // 샘플은 일부러 작은 연습용 자료(양품 12 · 불량 12)라 "이름표당 20장 이상" 권고로 시작하지 않는다.
  const warnings = classificationWarnings(dataset, project.normalLabel).filter(
    (w) =>
      (!fixedRoles || w.action?.kind === 'dedupe' || w.action?.kind === 'selectUnlabeled') &&
      !(project.sample && w.id.startsWith('few-')),
  );
  const total = totalPhotoCount(dataset);
  const busy = moving !== null || uploader.busy || group.isPending || loadBin.isPending;

  /* ---------- 크게 보기 ---------- */
  const zoomBin = zoom ? bins.find((b) => b.key === zoom.bin) : undefined;
  const zoomPhotos: Photo[] = useMemo(
    () =>
      (zoomBin?.ids ?? []).map((id) => dataset.photos[id]).filter((p): p is Photo => Boolean(p)),
    [zoomBin, dataset.photos],
  );
  const zoomIndex = zoom
    ? Math.max(
        0,
        zoomPhotos.findIndex((p) => p.id === zoom.id),
      )
    : 0;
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
        moveTo([p.id], l.id, l, () => setZoom((z) => (z && nextId ? { ...z, id: nextId } : null)));
      },
    })),
  ];

  return (
    <>
      {/* 올리는 중·끝난 뒤에는 진행과 요약. 남은 허용량 줄은 아래 사진 추가 칸 안에 둔다 */}
      <UploadPanel uploader={uploader} allowance={false} />
      {uploader.state.phase !== 'running' && (
        <DropZone compact id="dropzone" onFiles={(files) => uploader.start(files)}>
          <span className="drop-row">
            <FolderIcon />
            <span>
              <b>{M.addMoreTitle}</b>
              <br />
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

      <div className="summary" aria-label={M.summaryLabel}>
        <span>
          <b>{M.summaryTotal(total)}</b>
        </span>
        {bins.map((b) =>
          b.key === UNLABELED && b.total === 0 ? null : (
            <a key={b.key} href={`#bin-${b.key}`} className="summary-item">
              {b.label?.name ?? M.unlabeled} <b>{b.total}</b>
            </a>
          ),
        )}
      </div>

      {control}
      <div className="s2-grid">
        <div className="bins">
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
                    <Tag
                      tone={
                        label?.tone ??
                        (unl || !label ? undefined : labelTone(project.normalLabel, label.name))
                      }
                    >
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
                      {operate && binTotal === 0 && (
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
                                toast(err instanceof ApiError ? err.message : M.labelDeleteFailed),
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
                      disabled={loadBin.isPending}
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
                          disabled={loadBin.isPending}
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
                          disabled={loadBin.isPending}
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

          {!fixedRoles &&
            (newLabel ? (
              <form className="addlabel" onSubmit={submitLabel}>
                <label className="sr" htmlFor="newlabel">
                  {M.newLabelName}
                </label>
                <input
                  ref={labelInput}
                  className="input"
                  id="newlabel"
                  placeholder={M.newLabelPlaceholder}
                  maxLength={12}
                  required
                  value={labelName}
                  onChange={(e) => setLabelName(e.target.value)}
                />
                <Button type="submit" disabled={addLabel.isPending}>
                  {M.add}
                </Button>
                <Button variant="ghost" onClick={() => setNewLabel(false)}>
                  {M.cancel}
                </Button>
              </form>
            ) : (
              <div>
                {caps.emptyLabels ? (
                  <LinkButton onClick={() => setNewLabel(true)}>{M.addLabel}</LinkButton>
                ) : (
                  <span className="small muted">{M.addLabelSoon}</span>
                )}
              </div>
            ))}
        </div>

        <aside className="side" aria-label={M.checks}>
          {operate && project.task === 'goodbad' && (
            <div className="warn info normalbox">
              <b>
                <label htmlFor="normal-label">{M.normalTitle}</label>
              </b>
              <p>{M.normalBody}</p>
              <select
                id="normal-label"
                className="select"
                value={project.normalLabel ?? ''}
                disabled={setNormal.isPending}
                onChange={(e) => {
                  declineNormal(projectId, e.target.value === '');
                  setNormal.mutate(e.target.value || null, {
                    onError: (err) => toast(err instanceof ApiError ? err.message : M.normalFailed),
                  });
                }}
              >
                <option value="">{M.normalNone}</option>
                {dataset.labels.map((l) => (
                  <option key={l.id} value={l.name}>
                    {l.name}
                  </option>
                ))}
              </select>
              <p className="small muted">
                {project.normalLabel ? M.normalSet(project.normalLabel) : M.normalUnset}
              </p>
            </div>
          )}
          <h2>{M.checks}</h2>
          <div className="warns" aria-live="polite">
            {warnings.map((w) => (
              <Fragment key={w.id}>
                <WarningBox tone={w.tone} title={w.title} body={w.body}>
                  {w.action && (
                    <Button
                      size="sm"
                      disabled={
                        busy ||
                        (!operate && w.action.kind !== 'selectUnlabeled') ||
                        (w.action.kind === 'dedupe' && !caps.removeDuplicates) ||
                        dedupe.isPending
                      }
                      onClick={() => onWarningAction(w.action as WarningAction)}
                    >
                      {w.action.kind === 'dedupe' && !caps.removeDuplicates
                        ? common.buttonSoon(w.action.label)
                        : w.action.label}
                    </Button>
                  )}
                </WarningBox>
                {w.id === 'dups' && (
                  <DuplicatePairs
                    pairs={duplicatePairs(dataset)}
                    total={duplicatePairCount(dataset)}
                    disabled={!operate || busy}
                    onKeep={(keep, dropId) =>
                      remove.mutate([dropId], {
                        onSuccess: () => toast(checksText.keepDone(keep)),
                        onError: (err) =>
                          toast(err instanceof ApiError ? err.message : M.removeFailed),
                      })
                    }
                  />
                )}
              </Fragment>
            ))}
          </div>
          {dataset.anomaly?.warnings.map((warning) => (
            <WarningBox key={warning} tone="warn" title={M.checks} body={warning} />
          ))}
          {!fixedRoles && <p className="small muted">{M.splitNote}</p>}
          <p className="small muted">{M.selectHelp}</p>
        </aside>
      </div>

      <div className="footbar sticky">
        <span className="why">
          {!readiness.ready && <b className="why-label">{M.notYet}</b>}
          {readiness.reason ?? (fixedRoles ? A.ready : '')}
        </span>
        <Button
          variant="primary"
          title={operate ? undefined : '이 작업에 필요한 권한이 없습니다.'}
          disabled={!operate || !readiness.ready || busy}
          onClick={() => navigate(`/p/${projectId}/train`)}
        >
          {M.next}
        </Button>
      </div>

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
            <>
              <b>{M.selectedCount(selected.size)}</b>
              {dataset.labels.map((l) => (
                <Button
                  key={l.id}
                  size="sm"
                  className="to"
                  disabled={uploader.busy || [...selected].every((id) => binOf.get(id) === l.id)}
                  onClick={() => moveTo([...selected], l.id, l)}
                >
                  {M.moveTo(l.name)}
                </Button>
              ))}
              {operate && caps.removePhotos && (
                <Button
                  size="sm"
                  variant="danger"
                  disabled={remove.isPending || uploader.busy}
                  onClick={() => setConfirmRemove(true)}
                >
                  {M.remove}
                </Button>
              )}
              <Button size="sm" onClick={() => setSelected(new Set())}>
                {M.clearSelection}
              </Button>
            </>
          )}
        </div>
      )}

      <ConfirmDialog
        open={confirmRemove}
        onOpenChange={setConfirmRemove}
        title={M.removeTitle(selected.size)}
        body={M.removeBody}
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

      {zoom && zoomPhotos.length > 0 && (
        <PhotoLightbox
          photos={zoomPhotos}
          index={zoomIndex}
          onIndex={(i) => {
            const p = zoomPhotos[i];
            if (p) setZoom({ bin: zoom.bin, id: p.id });
          }}
          onClose={() => setZoom(null)}
          caption={(p) => {
            const l = dataset.labels.find((x) => x.id === binOf.get(p.id));
            return (
              <Tag small tone={l?.tone ?? (l ? labelTone(project.normalLabel, l.name) : undefined)}>
                {l?.name ?? M.unlabeled}
              </Tag>
            );
          }}
          actions={lightboxActions}
          controls={
            fixedRoles
              ? (p) => (
                  <form
                    key={p.id}
                    className="inline-form"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const value = new FormData(e.currentTarget).get('groupKey');
                      if (typeof value === 'string')
                        group.mutate(
                          { photoId: p.id, groupKey: value.trim() || null },
                          {
                            onSuccess: () => toast(A.saved),
                            onError: (err) =>
                              toast(err instanceof ApiError ? err.message : A.saveFailed),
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
                )
              : (p) => <ExpertFlag key={p.id} projectId={projectId} photoId={p.id} />
          }
        />
      )}
    </>
  );
}

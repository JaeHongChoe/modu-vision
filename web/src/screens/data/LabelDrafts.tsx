import { editorKeysBlocked } from '../../domain/reviewKeys';
import { useChangedSuggestions } from '../../components/useChangedSuggestions';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { beginRequest, storeWrite, useQuery } from '../../api/cacheWrite';
import { ApiError, keys, useApi, type Dataset, type Photo } from '../../api';
import type {
  DraftJob,
  DraftPhoto,
  ExampleStatus,
  LabelDraft,
  SimilarRequest,
} from '../../api/labelDrafts';
import { Button } from '../../components/Button';
import { ConfirmDialog, Drawer } from '../../components/Dialogs';
import { classColor } from '../../domain/mask';
import { MIN_DWELL_MS } from '../inspection/confirmGate';
import { inkOn } from '../../domain/boxColors';
import { drafts as M } from '../../messages.assist';
import { draftDecisions as D, draftReview as R } from '../../messages.proposals';
import type { KeyRow } from '../../messages.editor';
import '../../styles/drafts.css';

type Size = { width: number; height: number };
type Sensitivity = NonNullable<SimilarRequest['sensitivity']>;
const NEXT_PHOTOS = 10;
const NO_PHOTO = { id: '', file: '', url: '' } as Photo;

/** 편집기가 초안에 알려 주는 것 */
export interface DraftHost {
  projectId: string;
  task: 'detection' | 'segmentation';
  /** 지금 사진. 사진이 없으면 초안도 없다. */
  photo: Photo | undefined;
  size: Size | null;
  classes: string[];
  activeClass: string;
  canLabel: boolean;
  /** 편집기가 다른 일을 하는 중 (저장·보조 도구 등) */
  blocked: boolean;
  /** 채택하기 전에 해야 할 일이 있으면 그 이유 (예: 저장하지 않은 획) */
  blockedReason?: string | null;
  /** 검출: 고른 박스 (비슷한 곳 찾기의 예시) */
  selectedBoxId?: string | null;
  /** 지금 사진 다음에 올 사진들 (목록 순서) */
  upcoming: () => Photo[];
  /** 이 사진에 이미 라벨이 있다 */
  hasLabels: boolean;
  /** 초안 목록과 같은 버전의 저장된 이름표만 안내한다. */
  savedLabels: (id: string, revision: number) => number | 'mask' | 'unknown';
  reviewed: boolean;
  /** 남은 편집을 저장하고 서버의 지금 리비전을 돌려준다. 실패하면 null. */
  settle: () => Promise<number | null>;
  /** 채택 직전 (되돌리기 기록) */
  before?: () => Promise<void>;
  /** 채택한 뒤 편집기 상태를 맞춘다 */
  accepted: (revision: number, drafts: LabelDraft[]) => Promise<void>;
  photoById: (id: string) => Photo | undefined;
  openPhoto: (id: string) => void;
  notify: (message: string) => void;
  /** 다른 편집 키(보조 도구, 사전 박스 검수)가 쓰는 중이면 초안 키를 쉰다 */
  keysPaused: boolean;
  /** 회전 박스를 쓰는 프로젝트. 똑바로 선 초안은 부품을 자르므로 사람이 켜야만 만든다. */
  turned?: boolean;
}

const draftMarks = (drafts: LabelDraft[]) =>
  drafts.length
    ? JSON.stringify(drafts.map(({ cls, x, y, w, h, polygons }) => [cls, x, y, w, h, polygons]))
    : '';

const AUTO_KEY = (p: string) => `mv.drafts.auto.${p}`;
/** 이 브라우저에서 고른 값. 고른 적이 없으면 null */
function readAuto(p: string): boolean | null {
  try {
    const value = window.localStorage.getItem(AUTO_KEY(p));
    return value === null ? null : value !== 'off';
  } catch {
    return null;
  }
}
function writeAuto(p: string, on: boolean) {
  try {
    window.localStorage.setItem(AUTO_KEY(p), on ? 'on' : 'off');
  } catch {
    /* 저장할 수 없으면 이번 화면에서만 기억한다 */
  }
}

/** 사진 한 장의 초안과 그 위의 동작: 채택·제외, 비슷한 곳 찾기, 박스를 영역으로, 확인한 사진으로 만든 초안 */
export function useLabelDrafts(host: DraftHost) {
  const api = useApi().drafts;
  const cache = useQueryClient();
  const { projectId } = host;
  const photo = host.photo ?? NO_PHOTO;
  const enabled = Boolean(api && host.canLabel && host.photo);
  const photoKey = ['label-drafts', projectId, photo.id];
  const listKey = ['label-drafts', projectId, 'list'];
  const current = useQuery({
    queryKey: photoKey,
    queryFn: () => api!.photo(projectId, photo.id),
    retry: false,
    enabled,
    staleTime: 0,
    refetchOnWindowFocus: false,
  });
  const list = useQuery({
    queryKey: listKey,
    queryFn: () => api!.list(projectId),
    retry: false,
    enabled,
    refetchOnWindowFocus: false,
  });
  const engines = useQuery({
    queryKey: ['label-drafts', projectId, 'engines'],
    queryFn: () => api!.engines(projectId),
    enabled,
    staleTime: 60_000,
  });
  const examples = useQuery({
    queryKey: keys.draftExamples(projectId),
    queryFn: () => api!.examples(projectId),
    enabled,
    refetchOnWindowFocus: false,
  });
  const view: DraftPhoto | null =
    current.isSuccess && current.data.photoId === photo.id ? current.data : null;
  const drafts = useMemo(() => view?.drafts ?? [], [view]);
  const marks = useMemo(() => view && draftMarks(view.drafts), [view]);
  const suggestion = useChangedSuggestions(photo.id, marks ?? undefined, host.notify);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [job, setJob] = useState<DraftJob | null>(null);
  const [pick, setPick] = useState<'similar' | 'convert' | null>(null);
  const [conversion, setConversion] = useState<{ photoId: string; text: string } | null>(null);
  const [scope, setScope] = useState<'photo' | 'next'>('photo');
  const [sensitivity, setSensitivity] = useState<Sensitivity>('normal');
  const [turns, setTurns] = useState(false);
  const [chosenAuto, setAutoState] = useState(() => readAuto(projectId));
  const auto = chosenAuto ?? !host.turned;
  const asked = useRef(new Set<string>());
  const panel = useRef<HTMLElement>(null);

  useEffect(() => {
    setSelected(null);
    setPick(null);
    // 사진을 넘기는 사이에 확인한 사진이 늘었을 수 있다: 시험 상태와 초안 목록을 다시 읽는다
    void cache.invalidateQueries({ queryKey: keys.draftExamples(projectId) });
    void cache.invalidateQueries({ queryKey: ['label-drafts', projectId, 'list'] });
  }, [photo.id, projectId, cache]);

  const photoId = photo.id;
  const refresh = useCallback(
    async (keepExamples = false) => {
      const queryKey = ['label-drafts', projectId];
      // 원본 누락으로 중단한 시험은 서버에 저장하지 않는다. 이번 시험의 읽기 오류는 재시도 전까지 보여 준다.
      const wanted = (query: { queryKey: readonly unknown[] }) =>
        !keepExamples || query.queryKey[2] !== 'examples';
      // 이 사진의 초안만 기다린다. 목록·예시 상태·엔진 조회가 늦어도 초안이 보이는 순간부터 키를 받는다
      // (다른 조회까지 기다리면 초안이 보이는데도 busy가 남아 누른 키가 조용히 버려진다).
      void cache.invalidateQueries({
        queryKey,
        predicate: (query) => wanted(query) && query.queryKey[2] !== photoId,
      });
      await cache.invalidateQueries({
        queryKey,
        predicate: (query) => wanted(query) && query.queryKey[2] === photoId,
      });
    },
    [cache, projectId, photoId],
  );

  // 이 사진의 저장된 이름표가 바뀌면 초안 목록을 다시 읽는다. 서버는 저장된 이름표와 겹치는 초안을 빼는데, 화면이
  // 이전 목록을 보이고 있으면 `모두 채택`이 없는 초안까지 보내 하나도 저장되지 않는다.
  const labels = cache.getQueryData<Dataset>(keys.dataset(projectId));
  const labelRevision =
    labels?.kind === 'detection'
      ? labels.annotations[photoId]?.revision
      : labels?.kind === 'segmentation'
        ? labels.masks[photoId]?.revision
        : undefined;
  const draftRevision = view?.revision;
  useEffect(() => {
    if (labelRevision === undefined || draftRevision === undefined) return;
    if (labelRevision !== draftRevision)
      void cache.invalidateQueries({ queryKey: ['label-drafts', projectId, photoId], exact: true });
  }, [cache, projectId, photoId, labelRevision, draftRevision]);
  const shownPhoto = useRef(photoId);
  shownPhoto.current = photoId;

  const fail = (e: unknown) =>
    setMessage(e instanceof ApiError || e instanceof Error ? e.message : M.found(0));

  /* ---------- 작업 진행 ---------- */
  useEffect(() => {
    if (!api || !job || job.state !== 'running') return;
    const t = window.setTimeout(async () => {
      try {
        const since = beginRequest();
        const next = await api.job(projectId, job.id);
        setJob(next);
        if (next.state !== 'running') {
          if (next.kind === 'examples' && next.examples)
            storeWrite(cache, keys.draftExamples(projectId), next.examples, { since });
          if (next.state === 'failed') setMessage(next.error ?? M.found(0));
          else if (next.state === 'stopped') setMessage(M.stopped);
          else if (next.kind === 'similar') setMessage(M.foundMany(next.made, next.total));
          else if (next.examples?.state === 'on') setMessage(M.examplesMade(next.made, next.total));
          else setMessage('');
          await refresh(Boolean(next.examples?.unreadablePhotos));
        }
      } catch (e) {
        fail(e);
        setJob(null);
      }
    }, 400);
    return () => window.clearTimeout(t);
  }, [api, job, projectId, refresh, cache]);
  const running = job?.state === 'running';

  // 다시 불러온 화면·다른 기기: 서버가 알려 주는 이 프로젝트의 최근 작업을 이어서 본다.
  // 돌고 있으면 진행을 다시 따라가고, 서버가 다시 시작되어 멈춘 작업이면 그 사실을 한 번 알린다.
  const seenJobs = useRef(new Set<string>());
  const serverJob = list.data?.job ?? null;
  useEffect(() => {
    if (job) seenJobs.current.add(job.id);
  }, [job]);
  useEffect(() => {
    if (!serverJob || job || seenJobs.current.has(serverJob.id)) return;
    seenJobs.current.add(serverJob.id);
    if (serverJob.state === 'running') setJob(serverJob);
    else if (serverJob.state === 'failed' && serverJob.error) setMessage(serverJob.error);
  }, [serverJob, job]);

  /* ---------- 채택·제외 ---------- */
  const decide = useCallback(
    async (accept: LabelDraft[], reject: LabelDraft[]) => {
      if (!api || busy || host.blocked || (!accept.length && !reject.length)) return;
      // 별도 초안 창에서는 사전 박스가 키를 맡는다. 직접 누른 초안 단추에는 기존 목록 확인 절차를 쓴다.
      if (!host.keysPaused && suggestion.refused()) return;
      if (accept.length && host.blockedReason) return setMessage(host.blockedReason);
      setBusy(true);
      setMessage('');
      try {
        const revision = await host.settle();
        if (revision === null) return;
        if (accept.length) await host.before?.();
        const result = await api.decide(projectId, {
          items: [
            {
              photoId: photo.id,
              revision,
              accept: accept.map((d) => d.id),
              reject: reject.map((d) => d.id),
            },
          ],
        });
        const done = result.photos[0];
        if (!done) {
          await refresh();
          const conflict = result.conflicts[0];
          const left = cache.getQueryData<DraftPhoto>(['label-drafts', projectId, photo.id]);
          const sent = [...accept, ...reject];
          const gone = sent.filter((d) => !left?.drafts.some((l) => l.id === d.id)).length;
          const why =
            conflict?.code === 'draft_missing' && left && gone
              ? D.changed(gone, left.drafts.length)
              : D.refused(conflict?.message ?? M.reviewConflicts(1));
          if (shownPhoto.current === photo.id) setMessage(why);
          host.notify(D.otherPhoto(photo.file, why));
          return;
        }
        // 이전 방문에서 만든 초안도 한 번 처리하면 이 편집 중에는 자동으로 다시 제안하지 않는다.
        asked.current.add(photo.id);
        const sent = new Set([...accept, ...reject].map((d) => d.id));
        suggestion.expectLocal(draftMarks(drafts.filter((d) => !sent.has(d.id))));
        // 저장된 결과를 먼저 알리고, 사진의 표시는 그 뒤에 다시 읽는다
        const reading = done.accepted ? host.accepted(done.revision, accept) : null;
        host.notify(done.accepted ? M.acceptedSome(done.accepted) : M.rejectedSome(done.rejected));
        setSelected(null);
        await reading;
        await refresh();
      } catch (e) {
        fail(e);
      } finally {
        setBusy(false);
      }
    },
    [api, busy, cache, host, photo.id, photo.file, projectId, refresh, drafts, suggestion],
  );

  /* ---------- 비슷한 곳 찾기 ---------- */
  const targets = () =>
    scope === 'photo'
      ? [photo.id]
      : [
          photo.id,
          ...host
            .upcoming()
            .slice(0, NEXT_PHOTOS)
            .map((p) => p.id),
        ];
  const runSimilar = async (region: Pick<SimilarRequest, 'box' | 'boxId' | 'point' | 'label'>) => {
    if (!api || busy || running) return;
    setBusy(true);
    setPick(null);
    setMessage(M.finding);
    try {
      if (host.task === 'detection') {
        const revision = await host.settle();
        if (revision === null) return;
      }
      const run = await api.similar(projectId, {
        photoId: photo.id,
        photoIds: targets(),
        sensitivity,
        turns,
        ...region,
      });
      if (run.job) setJob(run.job);
      else {
        const made = (run.photos[0]?.drafts.length ?? 0) - drafts.length;
        setMessage(M.found(Math.max(0, made)));
        await refresh();
      }
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  const similar = () => {
    if (host.task === 'detection') {
      if (!host.selectedBoxId) return setMessage(M.similarNeedBox);
      return void runSimilar({ boxId: host.selectedBoxId });
    }
    setPick((p) => (p === 'similar' ? null : 'similar'));
    setMessage('');
  };
  const pickPoint = (p: [number, number]) => void runSimilar({ point: p });

  /* ---------- 박스를 영역으로 ---------- */
  useEffect(() => {
    setConversion(null);
  }, [pick, photo.id, projectId]);
  const convert = async (box: [number, number, number, number]) => {
    if (!api) return;
    if (busy) return host.notify(M.convertWait);
    setBusy(true);
    setMessage('');
    setConversion({ photoId: photo.id, text: M.converting });
    const notice = (text: string) => {
      setConversion({ photoId: photo.id, text });
      host.notify(`${photo.file} · ${text}`);
    };
    try {
      const result = await api.convert(projectId, {
        photoId: photo.id,
        label: host.activeClass,
        boxes: [box],
      });
      // 응답은 이번 박스의 결과만이 아니라 이 사진에 남아 있는 모든 초안이다.
      const prior = new Set(drafts.map((d) => d.id));
      if (result.photoId !== photo.id) notice(M.convertUnknown);
      else if (
        !result.drafts.some(
          (d) => d.source === 'convert' && d.cls === host.activeClass && !prior.has(d.id),
        )
      )
        notice(M.convertEmpty);
      else setConversion(null);
    } catch (e) {
      notice(e instanceof ApiError ? `${M.convertUnknown} ${e.message}` : M.convertUnknown);
    } finally {
      await refresh();
      setBusy(false);
    }
  };

  /* ---------- 확인한 사진으로 만든 초안 (기본 동선) ---------- */
  const startExamples = useCallback(
    async (automatic = false) => {
      if (!api || running) return;
      const ids = [photo, ...host.upcoming()]
        .slice(0, NEXT_PHOTOS + 1)
        .map((p) => p.id)
        .filter((id) => !automatic || !asked.current.has(id));
      if (!ids.length) return;
      for (const id of ids) asked.current.add(id);
      try {
        setJob(await api.startExamples(projectId, ids));
      } catch (e) {
        if (!(e instanceof ApiError && e.code === 'job_active')) fail(e);
      }
    },
    [api, running, photo, host, projectId],
  );
  const status: ExampleStatus | undefined = examples.isSuccess ? examples.data : undefined;
  useEffect(() => {
    // 확인한 사진이 충분하고 자동이 켜져 있으면, 라벨도 초안도 없는 확인 전 사진을 열 때 다음 사진들의 초안을 만든다.
    if (
      !enabled ||
      !auto ||
      running ||
      busy ||
      host.keysPaused ||
      host.blocked ||
      !list.isSuccess ||
      !current.isSuccess ||
      current.isFetching ||
      !status
    )
      return;
    if (host.reviewed || host.hasLabels || drafts.length || asked.current.has(photo.id)) return;
    if (status.state !== 'unchecked' && status.state !== 'on') return;
    void startExamples(true);
  }, [
    enabled,
    auto,
    running,
    busy,
    current.isSuccess,
    list.isSuccess,
    current.isFetching,
    status,
    host,
    drafts.length,
    photo.id,
    startExamples,
  ]);
  const setAuto = (on: boolean) => {
    setAutoState(on);
    writeAuto(projectId, on);
  };

  /* ---------- 키 ---------- */
  const chosen = drafts.find((d) => d.id === selected) ?? null;
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
      if (host.keysPaused || editorKeysBlocked(e.target)) return;
      const key = e.key.toLowerCase();
      if (key === 'escape' && pick) {
        e.preventDefault();
        setPick(null);
        return;
      }
      if (current.isError && (key === 'f' || key === 'g')) return;
      if (key === 'f') {
        e.preventDefault();
        similar();
      } else if (key === 'g' && host.task === 'segmentation') {
        e.preventDefault();
        setPick((p) => (p === 'convert' ? null : 'convert'));
      } else if (key === 'a' && drafts.length) {
        e.preventDefault();
        if (e.shiftKey) void decide(drafts, []);
        else void decide([chosen ?? drafts[0]!], []);
      } else if (key === 'x' && drafts.length && !e.shiftKey) {
        e.preventDefault();
        void decide([], [chosen ?? drafts[0]!]);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  return {
    enabled,
    drafts,
    selected,
    setSelected,
    chosen,
    busy: busy || running,
    message,
    job,
    cancel: async () => {
      if (api && job) setJob(await api.cancel(projectId, job.id).catch(() => job));
    },
    decide,
    similar,
    pick,
    conversion: conversion?.photoId === photo.id ? conversion.text : '',
    setPick,
    pickPoint,
    convert,
    scope,
    setScope,
    sensitivity,
    setSensitivity,
    turns,
    setTurns,
    auto,
    setAuto,
    status,
    startExamples,
    engines: engines.data,
    listCount: list.isSuccess ? list.data.photoCount : null,
    listError: list.isError,
    currentError: current.isError,
    currentLoading: current.isPending,
    retryList: list.refetch,
    retryCurrent: current.refetch,
    panel,
    reviewed: async (ids: string[]) => {
      for (const id of ids) asked.current.add(id);
      await refresh();
    },
  };
}

export type DraftsState = ReturnType<typeof useLabelDrafts>;

/** 이 사진에 남은 초안의 수. useLabelDrafts가 읽어 둔 목록만 보고 따로 요청하지 않는다. */
export function useDraftCount(projectId: string, photoId: string | undefined): number {
  const api = useApi().drafts;
  const known = useQuery({
    queryKey: ['label-drafts', projectId, photoId ?? ''],
    queryFn: () => api!.photo(projectId, photoId!),
    enabled: false,
  });
  return known.data?.drafts.length ?? 0;
}

/** 이 사진의 초안을 모두 채택하거나 제외하는 단추 */
function DraftDecisions({ state, host }: { state: DraftsState; host: DraftHost }) {
  const { drafts } = state;
  const disabled = state.busy || host.blocked || state.currentError;
  if (!drafts.length) return null;
  return (
    <>
      <Button size="sm" disabled={disabled} onClick={() => void state.decide(drafts, [])}>
        {M.acceptAll} {!host.keysPaused && <kbd>Shift+A</kbd>}
      </Button>
      <Button size="sm" disabled={disabled} onClick={() => void state.decide([], drafts)}>
        {M.rejectAll}
      </Button>
    </>
  );
}

/** 초안이 있는 사진에서만 옆 칸 맨 위에 두는 줄: 아래 목록으로 가는 입구와 모두 채택·모두 제외 */
export function DraftShortcut({ state, host }: { state: DraftsState; host: DraftHost }) {
  const error = state.listError || state.currentError;
  if (!state.enabled || (!state.drafts.length && !error)) return null;
  return (
    <div className="row">
      <DraftJump state={state} error={error} />
      <DraftDecisions state={state} host={host} />
    </div>
  );
}

function DraftJump({ state, error }: { state: DraftsState; error: boolean }) {
  return (
    <Button
      size="sm"
      onClick={() => {
        state.panel.current?.scrollIntoView({ block: 'nearest' });
        state.panel.current?.focus({ preventScroll: true });
      }}
    >
      {error ? M.retryLink : M.jump(state.drafts.length)}
    </Button>
  );
}

/** 편집기 키표에 더할 초안 키 */
export function draftKeyRows(task: DraftHost['task']): readonly KeyRow[] {
  const k = M.keys;
  const rows: KeyRow[] = [k.accept, k.acceptAll, k.reject, k.similar];
  return task === 'segmentation' ? [...rows, k.convert] : rows;
}

/** 사진 위의 초안: 점선 테두리와 번호. 누를 수 없고(그리기를 막지 않는다), 고르기는 아래 목록에서 한다. */
export function DraftOverlay({
  state,
  size,
  classes,
}: {
  state: DraftsState;
  size: Size | null;
  classes: string[];
}) {
  if (!size || !state.drafts.length) return null;
  const { width, height } = size;
  return (
    <div className="draft-layer" aria-hidden="true">
      <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none">
        {state.drafts.map((d) => {
          const colour = classColor(classes, d.cls);
          const on = d.id === state.selected;
          const shapes = d.polygons?.length
            ? d.polygons.map((p, i) => (
                <polygon key={i} points={p.map((v) => v.join(',')).join(' ')} />
              ))
            : [<rect key="r" x={d.x} y={d.y} width={d.w} height={d.h} />];
          return (
            <g
              key={d.id}
              className={on ? 'draft-shape on' : 'draft-shape'}
              style={{ color: colour }}
              data-draft-id={d.id}
            >
              {shapes}
            </g>
          );
        })}
      </svg>
      {state.drafts.map((d, i) => (
        <span
          key={d.id}
          className={d.id === state.selected ? 'draft-tag on' : 'draft-tag'}
          style={{
            left: `clamp(1px, ${(100 * d.x) / width}%, 100% - 4.5rem)`,
            top: `max(17px, ${(100 * d.y) / height}%)`,
            color: inkOn(classColor(classes, d.cls)),
            background: classColor(classes, d.cls),
          }}
        >
          {M.tag} {i + 1}
        </span>
      ))}
    </div>
  );
}

/** 사진 아래의 초안 막대: 이 사진의 초안 목록과 채택·제외, 비슷한 곳·박스→영역, 확인한 사진으로 만든 초안 */
export function DraftBar({
  state,
  host,
  decisions = false,
}: {
  state: DraftsState;
  host: DraftHost;
  /** 옆 칸 맨 위에 결정 단추가 없는 자리(별도 초안 보기)에서는 이 막대가 단추를 가진다 */
  decisions?: boolean;
}) {
  const [reviewOpen, setReviewOpen] = useState(false);
  if (!state.enabled) return null;
  const { drafts } = state;
  const disabled = state.busy || host.blocked || state.currentError;
  const status = state.status;
  const chosenCheck = status?.checks?.find((c) => c.sensitivity === status.sensitivity);
  const best = status?.checks?.length
    ? [...status.checks].sort((a, b) => b.correct - a.correct)[0]
    : undefined;
  const source = host.task === 'detection' ? '박스' : '마스크';
  const check = status?.state === 'on' ? chosenCheck : best;
  const examplesLine = !status
    ? null
    : status.state === 'too_few'
      ? M.examplesTooFew(status.confirmedPhotos, status.minimumPhotos, source)
      : status.state === 'unchecked'
        ? M.examplesUnchecked(status.confirmedPhotos, source)
        : status.unreadablePhotos
          ? M.examplesUnavailable(status.checkedPhotos ?? 0, status.unreadablePhotos)
          : check
            ? M.examplesResult(
                status.checkedPhotos,
                check.correct,
                check.drafts,
                check.found,
                check.labels,
              ) +
              ' ' +
              (status.state === 'on'
                ? state.auto
                  ? M.examplesOn
                  : M.examplesPaused
                : M.examplesOff)
            : null;
  const job = state.job;
  const progress =
    job?.state === 'running'
      ? job.stage === 'checking'
        ? M.examplesChecking(job.completed, job.total)
        : M.progress(job.completed, job.total)
      : '';
  return (
    <section ref={state.panel} tabIndex={-1} className="draft-bar" aria-label={M.title}>
      <div className="draft-row">
        <strong className="draft-count">
          {state.currentError ? (
            <span role="alert" className="warn-text">
              {M.currentFailed}
            </span>
          ) : state.currentLoading ? (
            M.reviewLoading
          ) : drafts.length ? (
            M.onPhoto(drafts.length)
          ) : (
            M.noneOnPhoto
          )}
        </strong>
        {state.currentError && (
          <Button size="sm" onClick={() => void state.retryCurrent()}>
            {M.retryCurrent}
          </Button>
        )}
        {decisions && <DraftDecisions state={state} host={host} />}
        <Button
          size="sm"
          aria-pressed={state.pick === 'similar'}
          disabled={disabled}
          title={host.task === 'detection' ? M.similarTitleBox : M.similarTitleArea}
          onClick={state.similar}
        >
          {M.similar} {!host.keysPaused && <kbd>F</kbd>}
        </Button>
        {host.task === 'segmentation' && (
          <Button
            size="sm"
            aria-pressed={state.pick === 'convert'}
            disabled={disabled || !host.activeClass}
            title={M.convertTitle}
            onClick={() => state.setPick(state.pick === 'convert' ? null : 'convert')}
          >
            {M.convert} {!host.keysPaused && <kbd>G</kbd>}
          </Button>
        )}
        <details className="draft-options">
          <summary>{M.scope}</summary>
          <div className="draft-options-body">
            <fieldset>
              <legend>{M.scope}</legend>
              <label>
                <input
                  type="radio"
                  name="draft-scope"
                  checked={state.scope === 'photo'}
                  onChange={() => state.setScope('photo')}
                />{' '}
                {M.scopePhoto}
              </label>
              <label>
                <input
                  type="radio"
                  name="draft-scope"
                  checked={state.scope === 'next'}
                  onChange={() => state.setScope('next')}
                />{' '}
                {M.scopeNext(NEXT_PHOTOS)}
              </label>
            </fieldset>
            <fieldset>
              <legend>{M.sensitivity}</legend>
              {(['low', 'normal', 'high'] as const).map((s) => (
                <label key={s}>
                  <input
                    type="radio"
                    name="draft-sensitivity"
                    checked={state.sensitivity === s}
                    onChange={() => state.setSensitivity(s)}
                  />{' '}
                  {M.sensitivityOptions[s]}
                </label>
              ))}
            </fieldset>
            <label>
              <input
                type="checkbox"
                checked={state.turns}
                onChange={(e) => state.setTurns(e.target.checked)}
              />{' '}
              {M.turns}
            </label>
            <p className="small muted">{M.similarNote}</p>
            {state.engines && (
              <p className="small muted">
                {M.engineSimilar(state.engines.similar.name, state.engines.similar.licence)}
                {host.task === 'segmentation' && (
                  <>
                    <br />
                    {M.engineOutline(state.engines.outline.name, state.engines.outline.licence)}
                  </>
                )}
              </p>
            )}
          </div>
        </details>
        <span className="draft-spacer" />
        {state.listError ? (
          <>
            <span className="small warn-text" role="alert">
              {M.listFailed}
            </span>
            <Button size="sm" onClick={() => void state.retryList()}>
              {M.retryList}
            </Button>
          </>
        ) : (
          <Button size="sm" disabled={!state.listCount} onClick={() => setReviewOpen(true)}>
            {state.listCount === null ? M.reviewTitle : M.review(state.listCount)}
          </Button>
        )}
      </div>
      {drafts.length > 0 && (
        <ul className="draft-list" aria-label={M.onPhoto(drafts.length)}>
          {drafts.map((d, i) => (
            <li key={d.id} className={d.id === state.selected ? 'on' : undefined}>
              <button
                type="button"
                className="draft-pick"
                aria-pressed={d.id === state.selected}
                aria-label={M.draftAria(d.cls, i + 1, drafts.length)}
                onClick={() => state.setSelected(d.id === state.selected ? null : d.id)}
                onFocus={() => state.setSelected(d.id)}
              >
                <i style={{ background: classColor(host.classes, d.cls) }} aria-hidden="true" />
                {i + 1}. {d.cls}
                <span className="muted small">{M.sourceName[d.source]}</span>
              </button>
              <Button
                size="sm"
                variant="ghost"
                disabled={disabled}
                onClick={() => void state.decide([d], [])}
              >
                {M.acceptOne}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={disabled}
                onClick={() => void state.decide([], [d])}
              >
                {M.rejectOne}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {drafts.length > 0 && <p className="small muted">{M.notLabels}</p>}
      <p className="small muted draft-status" role="status">
        {state.pick === 'similar'
          ? M.similarPickArea
          : state.pick === 'convert'
            ? state.conversion
              ? M.convertStatus(state.conversion)
              : M.convertPick
            : progress || state.message}
        {job?.state === 'running' && (
          <>
            {' '}
            <Button size="sm" variant="ghost" onClick={() => void state.cancel()}>
              {M.stop}
            </Button>
          </>
        )}
      </p>
      {examplesLine && (
        <div className="draft-examples">
          <p className="small">{examplesLine}</p>
          {status && (status.state === 'on' || status.state === 'off') && (
            <p className="small muted">
              {M.examplesRule(status.minimumPrecision ?? 0.5, status.minimumRecall ?? 0.3)}
            </p>
          )}
          <div className="row">
            {(status?.state === 'unchecked' || !!status?.unreadablePhotos) && (
              <Button size="sm" disabled={state.busy} onClick={() => void state.startExamples()}>
                {M.examplesRun}
              </Button>
            )}
            {status && status.state !== 'too_few' && (
              <label className="small">
                <input
                  type="checkbox"
                  checked={state.auto}
                  onChange={(e) => state.setAuto(e.target.checked)}
                />{' '}
                {status.state === 'on' ? M.examplesAuto : M.examplesAutoWhenReady}
              </label>
            )}
          </div>
        </div>
      )}
      <DraftReview
        open={reviewOpen}
        onOpenChange={setReviewOpen}
        host={host}
        onChanged={state.reviewed}
      />
    </section>
  );
}

/** 이보다 많은 사진의 초안을 한 번에 채택하면 먼저 묻는다 */
const ASK_ABOVE_PHOTOS = 10;

/** 초안 한꺼번에 확인: 초안이 있는 사진을 모아 고른 초안을 한 번에 채택하거나 제외한다. */
function DraftReview({
  open,
  onOpenChange,
  host,
  onChanged,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  host: DraftHost;
  onChanged: (ids: string[]) => Promise<void>;
}) {
  const api = useApi().drafts;
  const list = useQuery({
    queryKey: ['label-drafts', host.projectId, 'list'],
    queryFn: () => api!.list(host.projectId),
    retry: false,
    enabled: open && Boolean(api),
  });
  // 처음 연 목록에서만 전체를 선택합니다. 처리 후 이어지는 사진은 사용자가 직접 고릅니다.
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [asking, setAsking] = useState(false);
  /** 이 목록을 연 동안 그림이 화면에 나온 사진 */
  const [seen, setSeen] = useState<ReadonlySet<string>>(new Set());
  const onSeen = useCallback(
    (id: string) => setSeen((s) => (s.has(id) ? s : new Set(s).add(id))),
    [],
  );
  useEffect(() => {
    if (!open) {
      setPicked(null);
      setAsking(false);
      setSeen(new Set());
      setNote('');
    } else if (list.isSuccess && !list.isFetching) {
      setPicked(
        (prev) => prev ?? new Set(list.data.photos.flatMap((p) => p.drafts.map((d) => d.id))),
      );
    }
  }, [open, list.data, list.isSuccess, list.isFetching]);
  const photos = list.isSuccess ? list.data.photos : [];
  const all = photos.flatMap((p) => p.drafts);
  const chosen = all.filter((d) => picked?.has(d.id));
  const from = photos.filter((p) => p.drafts.some((d) => picked?.has(d.id)));
  const chosenPhotos = from.length;
  const unseen = from.filter((p) => !seen.has(p.photoId)).length;
  const run = async (accept: boolean) => {
    if (!api || busy) return;
    setBusy(true);
    setNote('');
    try {
      // 지금 편집기의 사진은 남은 편집을 먼저 저장한다.
      const here = host.photo?.id;
      const settled = photos.some((p) => p.photoId === here) ? await host.settle() : null;
      const items = photos
        .map((p) => {
          const ids = p.drafts.filter((d) => picked?.has(d.id)).map((d) => d.id);
          return {
            photoId: p.photoId,
            revision: p.photoId === here && settled !== null ? settled : p.revision,
            accept: accept ? ids : [],
            reject: accept ? [] : ids,
          };
        })
        .filter((i) => i.accept.length || i.reject.length);
      if (!items.length) return;
      if (accept && items.some((i) => i.photoId === here)) await host.before?.();
      const result = await api.decide(host.projectId, { items });
      const accepted = result.photos.reduce((n, p) => n + p.accepted, 0);
      const rejected = result.photos.reduce((n, p) => n + p.rejected, 0);
      const mine = result.photos.find((p) => p.photoId === here);
      const ids = new Set(items.find((i) => i.photoId === here)?.accept);
      const reading = mine?.accepted
        ? host.accepted(
            mine.revision,
            all.filter((d) => ids.has(d.id)),
          )
        : null;
      const done = M.reviewDone(accepted, rejected);
      const stored = result.photos.filter((p) => p.accepted).length;
      const answer =
        (accepted ? R.stored(done, stored) : rejected ? done : R.nothing) +
        (result.conflicts.length ? ' ' + M.reviewConflicts(result.conflicts.length) : '');
      setNote(answer);
      host.notify(answer);
      setPicked(new Set());
      await reading;
      await onChanged(result.photos.map((p) => p.photoId));
    } catch (e) {
      setNote(e instanceof Error ? e.message : M.reviewConflicts(1));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer open={open} onOpenChange={onOpenChange} title={M.reviewTitle} closeLabel={M.close} wide>
      <div className="stack">
        <p className="small muted">
          {M.reviewLead} {host.task === 'detection' ? M.reviewBoxes : M.reviewMasks}
        </p>
        <div className="row draft-review-acts">
          <span className="small">{M.reviewSelected(chosen.length, chosenPhotos)}</span>
          <Button
            size="sm"
            variant="ghost"
            disabled={busy || !all.length}
            onClick={() => setPicked(new Set(all.map((d) => d.id)))}
          >
            {M.reviewSelectAll}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={busy || !chosen.length}
            onClick={() => setPicked(new Set())}
          >
            {M.reviewSelectNone}
          </Button>
          <div className="draft-review-decide">
            <Button size="sm" disabled={busy || !chosen.length} onClick={() => void run(false)}>
              {M.reviewRejectSelected}
            </Button>
            <Button
              size="sm"
              disabled={busy || !chosen.length || Boolean(host.blockedReason)}
              onClick={() => (chosenPhotos > ASK_ABOVE_PHOTOS ? setAsking(true) : void run(true))}
            >
              {R.accept(M.reviewAcceptSelected, chosen.length, chosenPhotos)}
            </Button>
          </div>
        </div>
        <ConfirmDialog
          open={asking}
          onOpenChange={setAsking}
          title={R.askTitle(chosen.length, chosenPhotos)}
          body={R.askBody(unseen)}
          keepLabel={R.back}
          confirmLabel={R.confirm(chosen.length)}
          onConfirm={() => void run(true)}
        />
        {host.blockedReason && <p className="small warn-text">{host.blockedReason}</p>}
        <p className="small" role="status">
          {list.isPending ? M.reviewLoading : note}
        </p>
        {list.isError && (
          <div className="row">
            <span role="alert" className="warn-text">
              {M.listFailed}
            </span>
            <Button size="sm" onClick={() => void list.refetch()}>
              {M.retryList}
            </Button>
          </div>
        )}
        {list.isSuccess && !photos.length && <p className="muted">{M.reviewEmpty}</p>}
        {list.isSuccess && list.data.photoCount > photos.length && (
          <p className="small muted">{M.reviewMore(photos.length, list.data.photoCount)}</p>
        )}
        <ul className="draft-grid">
          {photos.map((p) => (
            <ReviewCard
              key={p.photoId}
              view={p}
              photo={host.photoById(p.photoId)}
              saved={host.savedLabels(p.photoId, p.revision)}
              classes={host.classes}
              picked={picked}
              onSeen={onSeen}
              onToggle={(id) =>
                setPicked((s) => {
                  const n = new Set(s);
                  if (n.has(id)) n.delete(id);
                  else n.add(id);
                  return n;
                })
              }
              onTogglePhoto={(on) =>
                setPicked((s) => {
                  const n = new Set(s);
                  p.drafts.forEach((d) => (on ? n.add(d.id) : n.delete(d.id)));
                  return n;
                })
              }
              onOpen={() => {
                onOpenChange(false);
                host.openPhoto(p.photoId);
              }}
            />
          ))}
        </ul>
      </div>
    </Drawer>
  );
}

function ReviewCard({
  view,
  photo,
  saved,
  classes,
  picked,
  onSeen,
  onToggle,
  onTogglePhoto,
  onOpen,
}: {
  view: DraftPhoto;
  photo: Photo | undefined;
  saved: ReturnType<DraftHost['savedLabels']>;
  classes: string[];
  picked: Set<string> | null;
  /** 그림을 받았고 그 절반 이상이 잠시 화면에 머물렀다 */
  onSeen: (photoId: string) => void;
  onToggle: (id: string) => void;
  onTogglePhoto: (on: boolean) => void;
  onOpen: () => void;
}) {
  const on = view.drafts.filter((d) => picked?.has(d.id)).length;
  const src = photo ? (photo.preview ?? photo.url) : undefined;
  const thumb = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState(false);
  const { photoId } = view;
  useEffect(() => {
    if (!loaded || !thumb.current) return;
    let stay: ReturnType<typeof setTimeout> | undefined;
    const watch = new IntersectionObserver(
      (entries) => {
        clearTimeout(stay);
        if (entries.at(-1)!.intersectionRatio >= 0.5)
          // 목록이 자리를 잡거나 빨리 넘기는 사이의 순간은 세지 않는다. 편집기가 확인을 받기 전에 사진을 보이는 시간과 같다.
          stay = setTimeout(() => onSeen(photoId), MIN_DWELL_MS);
      },
      { threshold: 0.5 },
    );
    watch.observe(thumb.current);
    return () => {
      clearTimeout(stay);
      watch.disconnect();
    };
  }, [loaded, photoId, onSeen]);
  return (
    <li className="draft-card">
      <label className="draft-card-head">
        <input
          type="checkbox"
          checked={on === view.drafts.length}
          ref={(el) => {
            if (el) el.indeterminate = on > 0 && on < view.drafts.length;
          }}
          onChange={(e) => onTogglePhoto(e.target.checked)}
        />
        <span className="draft-card-name">{M.reviewPhoto(view.file, view.drafts.length)}</span>
      </label>
      {saved !== 0 && (
        <span className="small warn-text">
          {saved === 'unknown'
            ? M.reviewUnknown
            : saved === 'mask'
              ? M.reviewSavedMask
              : M.reviewSavedBoxes(saved)}
        </span>
      )}
      <div
        className="draft-thumb"
        ref={thumb}
        style={{ aspectRatio: `${view.width} / ${view.height}` }}
      >
        {src && (
          <img
            src={src}
            alt={view.file}
            loading="lazy"
            draggable={false}
            onLoad={() => setLoaded(true)}
          />
        )}
        <svg
          viewBox={`0 0 ${view.width} ${view.height}`}
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          {view.drafts.map((d) => (
            <g
              key={d.id}
              className={picked?.has(d.id) ? 'draft-shape' : 'draft-shape off'}
              style={{ color: classColor(classes, d.cls) }}
            >
              {d.polygons?.length ? (
                d.polygons.map((pts, i) => (
                  <polygon key={i} points={pts.map((v) => v.join(',')).join(' ')} />
                ))
              ) : (
                <rect x={d.x} y={d.y} width={d.w} height={d.h} />
              )}
            </g>
          ))}
        </svg>
        {/* 점선 박스의 번호는 아래 목록의 번호와 같다 */}
        {view.drafts.map((d, i) => (
          <span
            key={d.id}
            aria-hidden="true"
            data-draft-id={d.id}
            className={picked?.has(d.id) ? 'draft-tag' : 'draft-tag off'}
            style={{
              left: `clamp(1px, ${(100 * d.x) / view.width}%, 100% - 1.75rem)`,
              top: `max(17px, ${(100 * d.y) / view.height}%)`,
              color: inkOn(classColor(classes, d.cls)),
              background: classColor(classes, d.cls),
            }}
          >
            {i + 1}
          </span>
        ))}
      </div>
      <div className="draft-card-list">
        {view.drafts.map((d, i) => (
          <label key={d.id} className="small">
            <input type="checkbox" checked={!!picked?.has(d.id)} onChange={() => onToggle(d.id)} />{' '}
            <i style={{ background: classColor(classes, d.cls) }} aria-hidden="true" />
            {i + 1}. {d.cls}
          </label>
        ))}
      </div>
      <Button size="sm" variant="ghost" onClick={onOpen}>
        {M.reviewOpen}
      </Button>
    </li>
  );
}

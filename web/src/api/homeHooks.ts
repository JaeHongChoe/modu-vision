import { useEffect, useRef } from 'react';
import { queryOptions, useQueryClient } from '@tanstack/react-query';
import { useQueries, useQuery } from './cacheWrite';
import { useApi, useCapabilities } from './context';
import { keys } from './hooks';
import { askAgainIn, isOver, useKeptBounds } from './keptFigures';
import { notInTime, preparingRecords, waitForRecords } from './recordPreparation';
import { useRelease } from './release';
import { isOpenRun, type InspectionRun } from './inspection';
import type { HomeOverview, HomeProject } from './gpu';
import type { TrainingDeviceState } from './generated';
import { type Api, ApiError, type ProjectSummary } from './types';
import { fieldLimit } from '../messages.evidence';
import { home } from '../messages.home';
import { overview } from '../messages.operation';
import { reviewQueue, waitsToStore } from '../domain/inspection';
import { fieldNotice, type FieldNotice } from '../domain/fieldNotice';

/** 서버 요약이 없을 때 첫 화면이 재검을 묻는 프로젝트 수의 상한. 최근 프로젝트부터 본다. */
const LIMIT = 8;

export interface ReviewEntry {
  project: ProjectSummary;
  /** 현장 검사를 우선한 뒤 가장 최근에 접수한 검사. 첫 화면의 "확인 시작"이 연다. */
  runId: string;
  /** 확인 시작으로 여는 검사에 남은 재검 수. 이전 서버는 알려주지 않는다. */
  runCount: number | null;
  /** 서버가 지은 검사 이름(방식·폴더·시각). 없으면 접수 시각 */
  runName: string | null;
  runCreatedAt: string | null;
  /** 이 프로젝트의 모든 검사에 남은 재검 수 */
  total: number;
  trialCount: number;
  /** 재검이 남은 검사 수. 서버 요약에서는 알 수 없어 null */
  runs: number | null;
  /** 지금의 수가 아니면 읽은 시각 */
  readAt?: string;
}

/** 서버 요약의 다음 할 일 (이어하기 줄의 문장과 여는 곳) */
export type NextAction = HomeProject['nextAction'];

function heldReason(item: HomeProject, automaticPass: boolean) {
  if (item.automaticPassHeld && item.access?.actions.includes('manage') && item.trainingHold)
    return fieldLimit(item.trainingHold, automaticPass);
  const rule = item.passCriterion;
  if (!item.automaticPassHeld || !item.access?.actions.includes('manage') || rule?.rule !== 'held')
    return null;
  if (rule.reason) return rule.reason;
  if (rule.regionHold) return overview.passCriterion.differentArea;
  const facts = rule.facts;
  // 운영 현황의 상태 줄과 같은 말을 쓴다
  if (!facts) return overview.state.notEvaluated;
  if (facts.missed) return overview.passCriterion.measured(facts.defects, facts.missed);
  if (facts.missedLocations) return home.heldLocations(facts.missedLocations);
  if (
    (facts.units ?? facts.defects) < rule.minimumDefects &&
    Number.isSafeInteger(rule.minimumDefects)
  )
    return facts.units == null
      ? home.heldMinimum(facts.defects, rule.minimumDefects)
      : home.heldUnits(facts.units, rule.minimumDefects);
  return null;
}

/**
 * 프로젝트별 자동 합격 보류 여부 (요약의 automaticPassHeld). null은 평가 중이라 아직 모르는 상태다.
 * 근거가 없는 프로젝트와 이전 서버의 프로젝트는 없다.
 */
export type PassHolds = ReadonlyMap<string, boolean | null>;

/** 한 프로젝트의 보류 여부. 모르는 상태(null)를 보류가 아닌 것으로 바꾸지 않는다. */
export const passHold = (held: PassHolds, projectId: string): boolean | null =>
  held.has(projectId) ? held.get(projectId)! : false;

export interface HomeState {
  entries: ReviewEntry[];
  /** 프로젝트별 다음 할 일. 서버 요약이 있을 때만 있다 */
  next: Map<
    string,
    {
      action: NextAction;
      latestRunId: string | null;
      /** 가장 최근 검사를 접수한 시각 (이어하기의 순서) */
      latestRunAt?: string | null;
      trial?: boolean;
      currentEvaluation?: HomeProject['currentEvaluation'];
    }
  >;
  held: PassHolds;
  rejectStops: Pick<HomeProject, 'projectId' | 'name'>[];
  losses: HomeProject[];
  /** 판정별 복사 폴더가 확인되지 않아 사본이 기다리는 프로젝트 (담당자와 관리자에게만) */
  copyHolds: {
    projectId: string;
    name: string;
    reason: NonNullable<HomeProject['copyFolderHold']>;
  }[];
  /** 서버가 이번에 세지 못한 프로젝트. 남은 일과 자동 합격 상태를 모른다 (없음이 아니다) */
  uncounted: Pick<HomeProject, 'projectId' | 'name'>[];
  passAuthority: Map<string, NonNullable<HomeProject['passAuthority']>>;
  passReasons: Map<string, string>;
  /** 결과를 지금 저장할 수 없어 기다리는 검사가 있는 프로젝트 */
  waiting: Set<string>;
  /** 검사가 파일을 쓰고 있어 조금 전에 읽은 내용을 받은 프로젝트와 그 시각 */
  readAt: Map<string, string>;
  /** 프로젝트별 마지막 현장 알림 (요약의 latestFieldNotice)과 그 프로젝트를 관리하는가 */
  notices: { projectId: string; notice: FieldNotice; manager: boolean }[];
  /** 설정된 GPU를 쓸 수 없어 학습을 시작할 수 없다 (서버 요약이 있을 때만) */
  trainingDevice: TrainingDeviceState | null;
  storageWarning?: HomeOverview['storageWarning'];
  /** 서버가 시작하지 못했거나 읽을 수 없는 프로젝트 (서버 요약이 있을 때만) */
  stoppedProjects?: HomeOverview['stoppedProjects'];
  /** 서버 요약을 읽었다 (held에 없는 프로젝트는 보류가 아니다) */
  summarized: boolean;
  loading: boolean;
  preparing?: boolean;
  /** 기다리는 까닭이 기록 정리가 아니라 모자란 시간이다 */
  late?: boolean;
  failed: boolean;
  unreachable: boolean;
  retry: () => void;
}

/**
 * 첫 화면(오늘)의 재검 대기와 프로젝트별 다음 할 일.
 * 서버가 `GET /home` 요약을 주면 그것 하나로 읽고, 없으면(가짜 어댑터·이전 서버) 모델이 있는 최근 프로젝트의
 * 검사 목록을 읽어 재검이 남은 검사를 고른다. 검사 목록은 검사 화면과 같은 캐시 키를 쓴다.
 */
/** 서버의 첫 화면 요약 (`GET /home`). 서버가 주지 않으면 읽지 않는다. */
export function useHomeSummary() {
  return useQuery(homeQuery(useApi().site));
}

/** 답이 15초보다 오래 걸리면 그 답을 기다린다. 간격이 지나도 같은 화면이 두 번째 조회를 겹쳐 보내지 않는다. */
export function homeQuery(site: Api['site']) {
  return queryOptions({
    ...waitForRecords,
    queryKey: ['home'],
    queryFn: ({ signal }) => site!.getHome!(signal),
    enabled: Boolean(site?.getHome),
    staleTime: 0,
    // 브라우저가 오프라인이어도 구내 서버와 실제로 통신할 수 있는지 확인한다.
    // 조회를 일시 중지하면 마지막으로 본 자동 합격 표시가 그대로 남는다.
    networkMode: 'always',
    refetchInterval: ({ state }) =>
      askAgainIn(15_000, state.data?.items.map((item) => item.readAt) ?? [], state.dataUpdatedAt),
    refetchOnWindowFocus: true,
  });
}

/** 한 프로젝트의 마지막 현장 알림 (자동 합격이 다시 닫힌 날짜와 사진). 요약이 없거나 알림이 없으면 null */
export function useFieldNotice(projectId: string): FieldNotice | null {
  const summary = useHomeSummary();
  const item = summary.data?.items.find((p) => p.projectId === projectId);
  return item ? fieldNotice(item.latestFieldNotice) : null;
}

/**
 * 마지막으로 검사한 프로젝트. 프로젝트를 고르지 않고 연 화면이 이 프로젝트로 시작한다.
 * 요약을 읽는 동안은 undefined, 검사가 없거나 읽지 못하면 null이다.
 */
export function useLastInspected(wanted: boolean): string | null | undefined {
  const site = useApi().site;
  const summary = useQuery({
    queryKey: ['home'],
    queryFn: ({ signal }) => site!.getHome!(signal),
    enabled: wanted && Boolean(site?.getHome),
  });
  if (!site?.getHome || summary.isError) return null;
  return summary.data && lastInspected(summary.data.items);
}

export function lastInspected(
  items: { projectId: string; latestRun: { createdAt: string | null } | null }[],
) {
  let last: { id: string; at: number } | null = null;
  for (const { projectId, latestRun } of items) {
    const at = Date.parse(latestRun?.createdAt ?? '');
    if (at > (last?.at ?? -Infinity)) last = { id: projectId, at };
  }
  return last?.id ?? null;
}

export function summaryProjectCount(current: {
  items: { projectId: string }[];
  uncounted?: { projectId: string }[];
  stoppedProjects?: { projectId: string | null }[];
}) {
  const ids = new Set(current.items.map((item) => item.projectId));
  for (const item of current.uncounted ?? []) ids.add(item.projectId);
  for (const item of current.stoppedProjects ?? []) if (item.projectId) ids.add(item.projectId);
  return ids.size;
}

// 오늘 요약은 15초마다 오지만 프로젝트 목록은 모든 사진의 상태를 읽으므로 매번 다시 받지 않는다.
// 요약의 프로젝트·이름·역할·단계가 달라졌거나 진행 중인 학습을 표시할 때만 함께 갱신한다.
function useProjectChanges(current: HomeOverview | undefined, updatedAt: number) {
  const client = useQueryClient();
  const last = useRef<HomeOverview>();
  useEffect(() => {
    if (!current) return;
    const previous = last.current;
    last.current = current;
    const projects = client.getQueryData<ProjectSummary[]>(keys.projects);
    if (!projects) return;
    const byId = new Map(projects.map((p) => [p.id, p]));
    const earlier = new Map(previous?.items.map((p) => [p.projectId, p]));
    const changed =
      summaryProjectCount(current) !== projects.length ||
      current.items.some((item) => {
        const row = byId.get(item.projectId);
        if (!row || row.name !== item.name) return true;
        const access = row.access;
        if (
          access &&
          (access.role !== item.access.role ||
            access.canDesignate !== item.access.canDesignate ||
            access.canSetTeamDefault !== item.access.canSetTeamDefault ||
            access.teamDefaultRole !== item.access.teamDefaultRole ||
            access.actions.length !== item.access.actions.length ||
            access.actions.some((action) => !item.access.actions.includes(action)))
        )
          return true;
        const before = earlier.get(item.projectId);
        if (before && (before.stage !== item.stage || before.nextAction !== item.nextAction))
          return true;
        const state = row.lastTraining?.state;
        return state === 'queued' || state === 'running' || state === 'stopping';
      });
    if (changed)
      void client.invalidateQueries(
        { queryKey: keys.projects, exact: true },
        { cancelRefetch: false },
      );
  }, [client, current, updatedAt]);
}

export function useHome(projects: ProjectSummary[] | undefined): HomeState {
  const api = useApi();
  const caps = useCapabilities();
  const site = api.site;
  const { automaticPass } = useRelease();
  const summary = useHomeSummary();
  const preparing = summary.isFetching && preparingRecords(summary.failureReason);
  const current =
    !preparing && summary.isFetchedAfterMount && summary.isSuccess ? summary.data : undefined;
  const receivedAt = summary.dataUpdatedAt;
  useProjectChanges(current, receivedAt);
  useKeptBounds(current?.items.map((item) => item.readAt) ?? [], receivedAt);
  const fallback = !site?.getHome;
  const refresh = summary.refetch;
  useEffect(() => {
    if (fallback) return;
    const check = () => void refresh({ cancelRefetch: false });
    window.addEventListener('offline', check);
    window.addEventListener('online', check);
    return () => {
      window.removeEventListener('offline', check);
      window.removeEventListener('online', check);
    };
  }, [fallback, refresh]);
  const targets =
    fallback && caps.inspection
      ? (projects ?? [])
          .filter((p) => p.resumeAt === 'result' && p.task !== 'enhancement')
          .slice(0, LIMIT)
      : [];
  const results = useQueries({
    queries: targets.map((p) => ({
      queryKey: [...keys.inspections(p.id), 'available'],
      queryFn: () => api.listInspections(p.id, 'available'),
      // 첫 화면을 열 때마다 새로 읽는다 (검사 화면이 진행 중에 받아 둔 목록에는 재검 수가 아직 없다).
      staleTime: 0,
      refetchInterval: (q: { state: { data?: InspectionRun[] } }) =>
        q.state.data?.some(isOpenRun) ? 5000 : false,
    })),
  });

  const byId = new Map((projects ?? []).map((p) => [p.id, p]));
  const entries: ReviewEntry[] = [];
  const next: HomeState['next'] = new Map();
  const passAuthority: HomeState['passAuthority'] = new Map();
  const passReasons: HomeState['passReasons'] = new Map();
  const held = new Map<string, boolean | null>();
  const rejectStops: HomeState['rejectStops'] = [];
  const losses: HomeProject[] = [];
  const copyHolds: HomeState['copyHolds'] = [];
  const notices: HomeState['notices'] = [];
  const waiting: HomeState['waiting'] = new Set();
  const readAt: HomeState['readAt'] = new Map();
  if (!fallback) {
    // 재시도 중에는 이전 장수를 쓰지 않는다. 이 화면에서 받은 미집계 표시는 새 답까지 남긴다.
    // 쪽 사이에서 앞의 프로젝트가 사라지면 경계의 한 곳은 어느 쪽에도 오지 않는다.
    // 최신 요약과 별도로 읽은 프로젝트 목록을 대조한다. 중단 안내가 있는 곳은 되풀이하지 않는다.
    const last = summary.isFetchedAfterMount ? summary.data : undefined;
    const uncounted = [...(last?.uncounted ?? [])];
    if (last) {
      const named = new Set(last.items.map((p) => p.projectId));
      for (const p of last.stoppedProjects ?? []) if (p.projectId) named.add(p.projectId);
      for (const p of uncounted) named.add(p.projectId);
      for (const p of projects ?? []) {
        if (!named.has(p.id)) uncounted.push({ projectId: p.id, name: p.name });
      }
    }
    // 조금 전에 읽은 수는 기한이 지나면 세지 못한 것으로 본다.
    for (const item of current?.items ?? [])
      if (isOver(item.readAt, receivedAt))
        uncounted.push({ projectId: item.projectId, name: item.name });
    const unknown = new Set(uncounted.map((p) => p.projectId));
    for (const item of current?.items ?? []) {
      if (unknown.has(item.projectId)) continue;
      const review =
        item.reviewRun ?? (item.latestRun?.id === item.reviewRunId ? item.latestRun : null);
      const nextRun = item.nextAction === 'review_inspection' ? review : item.latestRun;
      next.set(item.projectId, {
        action: item.nextAction,
        ...(item.currentEvaluation && { currentEvaluation: item.currentEvaluation }),
        latestRunId: nextRun?.id ?? item.reviewRunId ?? null,
        latestRunAt: item.latestRun?.createdAt ?? null,
        trial: Boolean(nextRun?.trial),
      });
      // 보류 표지가 이미 "자동 합격 보류"라고 말하므로 보류 규칙의 이름은 되풀이하지 않는다
      const passBasis = [
        item.automaticPassHeld !== true && item.passCriterion && item.passCriterion.rule !== 'held'
          ? overview.passCriterion[item.passCriterion.rule]
          : null,
        item.passReason ? `사유 ${item.passReason}` : null,
        heldReason(item, automaticPass),
      ]
        .filter(Boolean)
        .join(' · ');
      if (passBasis) passReasons.set(item.projectId, passBasis);
      if (item.waitsToStore) waiting.add(item.projectId);
      if (item.readAt) readAt.set(item.projectId, item.readAt);
      if (item.passAuthority) passAuthority.set(item.projectId, item.passAuthority);
      if (item.automaticPassUnknown) held.set(item.projectId, null);
      else if (typeof item.automaticPassHeld === 'boolean')
        held.set(item.projectId, item.automaticPassHeld);
      if (item.automaticRejectHeld) rejectStops.push(item);
      if (item.ledgerLoss) losses.push(item);
      if (item.copyFolderHold)
        copyHolds.push({
          projectId: item.projectId,
          name: item.name,
          reason: item.copyFolderHold,
        });
      const notice = fieldNotice(item.latestFieldNotice);
      if (notice)
        notices.push({
          projectId: item.projectId,
          notice,
          manager: item.access.actions.includes('manage'),
        });
      const project = byId.get(item.projectId);
      if (!project || !item.reviewRunId || item.awaitingReviewCount <= 0) continue;
      entries.push({
        project,
        runId: item.reviewRunId,
        runCount: review?.reviewCount ?? null,
        runName: review?.displayName ?? null,
        runCreatedAt: review?.createdAt ?? null,
        total: item.awaitingReviewCount,
        trialCount: item.trialReviewCount ?? 0,
        runs: null,
        ...(item.readAt && { readAt: item.readAt }),
      });
    }
    const order = new Map((projects ?? []).map((p, i) => [p.id, i]));
    entries.sort((a, b) => (order.get(a.project.id) ?? 0) - (order.get(b.project.id) ?? 0));
    return {
      entries,
      next,
      held,
      rejectStops,
      losses,
      copyHolds,
      uncounted,
      passAuthority,
      passReasons,
      waiting,
      readAt,
      notices,
      trainingDevice: current?.trainingDevice ?? null,
      storageWarning: current?.storageWarning,
      stoppedProjects: current?.stoppedProjects,
      summarized: Boolean(current),
      loading: !summary.isFetchedAfterMount || summary.isPending,
      preparing,
      late: notInTime(summary.failureReason),
      failed: !preparing && summary.isFetchedAfterMount && summary.isError,
      unreachable: summary.error instanceof ApiError && summary.error.code === 'unreachable',
      retry: () => void summary.refetch({ cancelRefetch: false }),
    };
  }
  targets.forEach((project, i) => {
    const result = results[i];
    if (!result?.isFetchedAfterMount || !result.isSuccess) return;
    if (result.data.some(waitsToStore)) waiting.add(project.id);
    const { first: latest, total, trialCount, runs } = reviewQueue(result.data);
    if (latest)
      entries.push({
        project,
        runId: latest.id,
        runCount: latest.reviewCount,
        runName: null,
        runCreatedAt: latest.createdAt,
        total,
        trialCount,
        runs,
      });
  });
  return {
    entries,
    next,
    held,
    rejectStops,
    losses,
    copyHolds,
    uncounted: [],
    passAuthority,
    passReasons,
    waiting,
    readAt,
    notices,
    trainingDevice: null,
    summarized: false,
    loading: results.some((r) => !r.isFetchedAfterMount || r.isPending),
    failed: results.some((r) => r.isFetchedAfterMount && r.isError),
    unreachable: false,
    retry: () => {
      for (const result of results) if (result.isError) void result.refetch();
    },
  };
}

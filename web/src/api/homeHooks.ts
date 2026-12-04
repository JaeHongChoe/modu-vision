import { useQueries, useQuery } from '@tanstack/react-query';
import { useApi, useCapabilities } from './context';
import { keys } from './hooks';
import { isActiveRun, type InspectionRun } from './inspection';
import type { HomeProject } from './gpu';
import type { ProjectSummary } from './types';
import { fieldNotice, type FieldNotice } from '../domain/fieldNotice';

/** 서버 요약이 없을 때 첫 화면이 재검을 묻는 프로젝트 수의 상한. 최근 프로젝트부터 본다. */
const LIMIT = 8;

export interface ReviewEntry {
  project: ProjectSummary;
  /** 확인할 사진이 남은 검사 중 가장 최근 것. 첫 화면의 "확인 시작"이 연다. */
  runId: string;
  /** 서버가 지은 검사 이름(방식·폴더·시각). 없으면 접수 시각 */
  runName: string | null;
  runCreatedAt: string | null;
  /** 이 프로젝트의 모든 검사에 남은 재검 수 */
  total: number;
  /** 재검이 남은 검사 수. 서버 요약에서는 알 수 없어 null */
  runs: number | null;
}

/** 서버 요약의 다음 할 일 (이어하기 줄의 문장과 여는 곳) */
export type NextAction = HomeProject['nextAction'];

export interface HomeState {
  entries: ReviewEntry[];
  /** 프로젝트별 다음 할 일. 서버 요약이 있을 때만 있다 */
  next: Map<string, { action: NextAction; latestRunId: string | null }>;
  /** 프로젝트별 자동 합격 보류 여부 (요약의 automaticPassHeld). 근거가 없는 프로젝트·이전 서버는 없다 */
  held: Map<string, boolean>;
  /** 프로젝트별 마지막 현장 알림 (요약의 latestFieldNotice)과 그 프로젝트를 관리하는가 */
  notices: { projectId: string; notice: FieldNotice; manager: boolean }[];
  /** 서버 요약을 읽었다 (held에 없는 프로젝트는 보류가 아니다) */
  summarized: boolean;
  loading: boolean;
  failed: boolean;
}

const newest = (a: InspectionRun, b: InspectionRun) =>
  (b.createdAt ?? '').localeCompare(a.createdAt ?? '');

/**
 * 첫 화면(오늘)의 재검 대기와 프로젝트별 다음 할 일.
 * 서버가 `GET /home` 요약을 주면 그것 하나로 읽고, 없으면(가짜 어댑터·이전 서버) 모델이 있는 최근 프로젝트의
 * 검사 목록을 읽어 재검이 남은 검사를 고른다. 검사 목록은 검사 화면과 같은 캐시 키를 쓴다.
 */
/** 서버의 첫 화면 요약 (`GET /home`). 서버가 주지 않으면 읽지 않는다. */
function useHomeSummary() {
  const site = useApi().site;
  return useQuery({
    queryKey: ['home'],
    queryFn: () => (site?.getHome as NonNullable<NonNullable<typeof site>['getHome']>)(),
    enabled: Boolean(site?.getHome),
    staleTime: 0,
    refetchInterval: 15_000,
  });
}

/** 한 프로젝트의 마지막 현장 알림 (자동 합격이 다시 닫힌 날짜와 사진). 요약이 없거나 알림이 없으면 null */
export function useFieldNotice(projectId: string): FieldNotice | null {
  const summary = useHomeSummary();
  const item = summary.data?.find((p) => p.projectId === projectId);
  return item ? fieldNotice(item.latestFieldNotice) : null;
}

export function useHome(projects: ProjectSummary[] | undefined): HomeState {
  const api = useApi();
  const caps = useCapabilities();
  const site = api.site;
  const summary = useHomeSummary();
  const fallback = !site?.getHome;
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
        q.state.data?.some((r) => isActiveRun(r.state)) ? 5000 : false,
    })),
  });

  const byId = new Map((projects ?? []).map((p) => [p.id, p]));
  const entries: ReviewEntry[] = [];
  const next: HomeState['next'] = new Map();
  const held: HomeState['held'] = new Map();
  const notices: HomeState['notices'] = [];
  if (!fallback) {
    for (const item of summary.data ?? []) {
      next.set(item.projectId, {
        action: item.nextAction,
        latestRunId: item.latestRun?.id ?? null,
      });
      if (typeof item.automaticPassHeld === 'boolean')
        held.set(item.projectId, item.automaticPassHeld);
      const notice = fieldNotice(item.latestFieldNotice);
      if (notice)
        notices.push({
          projectId: item.projectId,
          notice,
          manager: item.access.actions.includes('manage'),
        });
      const project = byId.get(item.projectId);
      if (!project || !item.reviewRunId || item.awaitingReviewCount <= 0) continue;
      const run = item.latestRun?.id === item.reviewRunId ? item.latestRun : null;
      entries.push({
        project,
        runId: item.reviewRunId,
        runName: run?.displayName ?? null,
        runCreatedAt: run?.createdAt ?? null,
        total: item.awaitingReviewCount,
        runs: null,
      });
    }
    const order = new Map((projects ?? []).map((p, i) => [p.id, i]));
    entries.sort((a, b) => (order.get(a.project.id) ?? 0) - (order.get(b.project.id) ?? 0));
    return {
      entries,
      next,
      held,
      notices,
      summarized: summary.isSuccess,
      loading: summary.isPending,
      failed: summary.isError,
    };
  }
  targets.forEach((project, i) => {
    const runs = (results[i]?.data ?? []).filter(
      (r) => r.reviewCount > 0 && !r.deletedAt && !r.archivedAt,
    );
    const latest = [...runs].sort(newest)[0];
    if (latest)
      entries.push({
        project,
        runId: latest.id,
        runName: null,
        runCreatedAt: latest.createdAt,
        total: runs.reduce((n, r) => n + r.reviewCount, 0),
        runs: runs.length,
      });
  });
  return {
    entries,
    next,
    held,
    notices,
    summarized: false,
    loading: results.some((r) => r.isPending),
    failed: results.some((r) => r.isError),
  };
}

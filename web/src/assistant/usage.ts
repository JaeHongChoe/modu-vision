import type { AssistantUsage, UsageRow } from './types';

export class UsagePageError extends Error {}

const counts = ['missingRuns', 'estimatedRuns', 'legacyRuns'] as const;

function consistent({
  runs,
  tokens,
  missingRuns = 0,
  estimatedRuns = 0,
  legacyRuns = 0,
}: UsageRow) {
  return (
    [missingRuns, estimatedRuns, legacyRuns].every((n) => Number.isSafeInteger(n) && n >= 0) &&
    missingRuns + estimatedRuns + legacyRuns <= runs &&
    (missingRuns < runs || tokens === 0) &&
    estimatedRuns + legacyRuns <= tokens
  );
}

function add(total: UsageRow, row: UsageRow) {
  total.runs += row.runs;
  total.tokens += row.tokens;
  for (const key of counts) {
    const count = row[key];
    if (count) total[key] = (total[key] ?? 0) + count;
  }
}

/** 서버는 사용자와 프로젝트의 조합마다 한 줄을 보낸다. 조회 중 쪽이 밀리면 부분 합계를 버린다. */
export async function readUsage(
  pageAt: (offset: number) => Promise<Pick<AssistantUsage, 'items'>>,
): Promise<AssistantUsage> {
  const items: AssistantUsage['items'] = [];
  const users = new Map<string, AssistantUsage['byUser'][number]>();
  const projects = new Map<string | null, AssistantUsage['byProject'][number]>();
  const seen = new Set<string>();
  let runs = 0,
    tokens = 0;
  for (;;) {
    const page = await pageAt(items.length);
    if (!Array.isArray(page.items) || page.items.length > 100) throw new UsagePageError();
    for (const item of page.items) {
      if (
        !item ||
        typeof item.user !== 'string' ||
        !item.user ||
        (item.project !== null && typeof item.project !== 'string') ||
        !Number.isSafeInteger(item.runs) ||
        item.runs < 1 ||
        !Number.isSafeInteger(item.tokens) ||
        item.tokens < 0 ||
        !consistent(item)
      )
        throw new UsagePageError();
      const code = JSON.stringify([item.user, item.project]);
      if (seen.has(code)) throw new UsagePageError();
      seen.add(code);
      runs += item.runs;
      tokens += item.tokens;
      if (!Number.isSafeInteger(runs) || !Number.isSafeInteger(tokens)) throw new UsagePageError();
      const user = users.get(item.user) ?? { user: item.user, runs: 0, tokens: 0 };
      add(user, item);
      users.set(item.user, user);
      const project = projects.get(item.project) ?? { project: item.project, runs: 0, tokens: 0 };
      add(project, item);
      projects.set(item.project, project);
      items.push(item);
    }
    if (page.items.length < 100) break;
  }
  return { items, byUser: [...users.values()], byProject: [...projects.values()] };
}

export type UsageTableRow = UsageRow & { key: string; name: string };

export interface UsageTable extends UsageRow {
  users: UsageTableRow[];
  projects: UsageTableRow[];
}

/**
 * 서버의 사용량 집계(GET /assistant/usage)를 표로 만든다. 사용자·프로젝트 ID는 아는 이름으로 바꾸고,
 * 토큰이 많은 순서로 놓는다. 이름을 찾지 못해도 서로 다른 사용자의 사용량을 합치지 않는다.
 */
export function usageTable(
  usage: AssistantUsage,
  names: {
    user: (id: string) => string;
    project: (id: string | null) => string;
  },
): UsageTable {
  const byTokens = <T extends { tokens: number }>(a: T, b: T) => b.tokens - a.tokens;
  const total: UsageRow = { runs: 0, tokens: 0 };
  for (const row of usage.byUser) add(total, row);
  return {
    ...total,
    users: usage.byUser
      .map(({ user, ...row }) => ({ ...row, key: user, name: names.user(user) }))
      .sort(byTokens),
    projects: usage.byProject
      .map(({ project, ...row }) => ({ ...row, key: project ?? '', name: names.project(project) }))
      .sort(byTokens),
  };
}

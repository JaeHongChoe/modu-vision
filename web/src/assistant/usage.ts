import type { AssistantUsage } from './types';

export interface UsageTable {
  runs: number;
  tokens: number;
  users: { key: string; name: string; runs: number; tokens: number }[];
  projects: { key: string; name: string; runs: number; tokens: number }[];
}

/**
 * 서버의 사용량 집계(GET /assistant/usage)를 표로 만든다. 사용자·프로젝트 ID는 아는 이름으로 바꾸고,
 * 토큰이 많은 순서로 놓는다. 이름을 모르는 프로젝트(삭제된 프로젝트)는 noName으로 보인다.
 */
export function usageTable(
  usage: AssistantUsage,
  names: {
    user: (id: string) => string;
    project: (id: string | null) => string;
  },
): UsageTable {
  const byTokens = <T extends { tokens: number }>(a: T, b: T) => b.tokens - a.tokens;
  return {
    runs: usage.byUser.reduce((n, r) => n + r.runs, 0),
    tokens: usage.byUser.reduce((n, r) => n + r.tokens, 0),
    users: usage.byUser
      .map((r) => ({ key: r.user, name: names.user(r.user), runs: r.runs, tokens: r.tokens }))
      .sort(byTokens),
    projects: usage.byProject
      .map((r) => ({
        key: r.project ?? '',
        name: names.project(r.project),
        runs: r.runs,
        tokens: r.tokens,
      }))
      .sort(byTokens),
  };
}

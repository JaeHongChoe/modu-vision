import type { RunSummary } from './types';

/** 이 브라우저가 기억하는 도우미 요청: 화면(프로젝트 id 또는 'start')마다 하나. 한 사람의 것만 기억한다. */
const KEY = 'mv-assistant-run:';
const PERSON = 'mv-assistant-person';

export function readStored(scope: string): string | null {
  try {
    return localStorage.getItem(KEY + scope);
  } catch {
    return null;
  }
}
export function writeStored(scope: string, id: string | null) {
  try {
    if (id) localStorage.setItem(KEY + scope, id);
    else localStorage.removeItem(KEY + scope);
  } catch {
    /* 저장소를 못 쓰면 기억하지 않는다 */
  }
}

/**
 * 앞서 쓰던 사람과 다른 사람이면 기억한 요청을 모두 잊고 true를 돌려준다. 그 요청은 이 사람이 열 수 없다.
 * person: 로그인한 사용자의 id. 로그인이 없는 구성은 ''이다.
 */
export function forgetOthers(person: string): boolean {
  try {
    if (localStorage.getItem(PERSON) === person) return false;
    for (const key of Object.keys(localStorage))
      if (key.startsWith(KEY)) localStorage.removeItem(key);
    localStorage.setItem(PERSON, person);
    return true;
  } catch {
    return false;
  }
}

/** 이 사람의 승인을 기다리는 요청을 화면마다 하나씩 (목록은 최근 것이 먼저다). */
export function waitingCards(runs: readonly RunSummary[]): Map<string, string> {
  const cards = new Map<string, string>();
  for (const run of runs) {
    const scope = run.project ?? 'start';
    if (run.state === 'approval' && !cards.has(scope)) cards.set(scope, run.id);
  }
  return cards;
}

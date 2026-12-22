import type { ProjectSummary } from '../../api/types';
import type { RoleKey } from '../../messages.access';

/** 여러 프로젝트에서 받은 역할 중 할 수 있는 일이 가장 넓은 것. 관리자는 관리자. */
const ORDER: RoleKey[] = ['manager', 'team', 'labeller', 'inspector', 'viewer'];

export function guideRole(
  administrator: boolean,
  projects: Pick<ProjectSummary, 'access' | 'sample'>[] | undefined,
): RoleKey | 'sample' | 'adminFirst' {
  // 목록을 읽지 못했으면 업무용 프로젝트가 없다고 단정하지 않는다.
  if (administrator)
    return projects && projects.every((project) => project.sample) ? 'adminFirst' : 'admin';
  if (!projects?.length) return 'none';
  // 연습용 샘플의 소유권은 업무용 프로젝트에 대한 권한이 아니다.
  const work = projects.filter((project) => !project.sample);
  if (!work.length) return 'sample';
  const roles = new Set<string>(work.map((p) => (p.access ? p.access.role : 'manager')));
  if (roles.has('admin')) return 'admin';
  return ORDER.find((r) => roles.has(r)) ?? 'viewer';
}

export const guideKey = (userId: string) => `mv-first-guide:v1:${userId}`;

/**
 * 첫 모델 안내를 닫은 기록은 따로 둔다. 업무용 프로젝트가 생기면 계정·폴더·백업 안내를 한 번 더 보여야 한다.
 */
export const firstModelGuide = (userId: string) => `${userId}:first-model`;

/** 저장소를 쓸 수 없는 브라우저(사생활 보호 창 등)에서는 매번 보이는 쪽을 택한다 */
export function guideSeen(userId: string): boolean {
  try {
    return window.localStorage.getItem(guideKey(userId)) === '1';
  } catch {
    return false;
  }
}

export function markGuideSeen(userId: string): void {
  try {
    window.localStorage.setItem(guideKey(userId), '1');
  } catch {
    /* 저장하지 못해도 이번 화면에서는 닫는다 */
  }
}

/** 도움말 화면의 `처음 안내 다시 보기`: 닫은 기록을 지워 오늘 화면에서 다시 보이게 한다 */
export function forgetGuideSeen(userId: string): void {
  try {
    window.localStorage.removeItem(guideKey(userId));
    window.localStorage.removeItem(guideKey(firstModelGuide(userId)));
  } catch {
    /* 저장소를 쓸 수 없으면 원래 매번 보인다 */
  }
}

/** 안내는 역할의 일이 시작되는 `오늘` 화면에만 보인다. 다른 화면 위에는 얹지 않는다. */
export const guideScreen = (pathname: string): boolean => pathname === '/';

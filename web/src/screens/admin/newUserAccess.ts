import type { ProjectSummary } from '../../api';
import { roles, type assignable } from '../../messages.access';
import { newUser as N } from '../../messages.team';

export type NewUserRole = (typeof assignable)[number];
type Project = Pick<ProjectSummary, 'id' | 'name' | 'task' | 'access'>;
const defaults = ['team', 'labeller', 'inspector', 'viewer'] as const;
type DefaultRole = (typeof defaults)[number];
type Row = Omit<Project, 'access'> & {
  mode: 'team' | 'assigned';
  defaultRole: DefaultRole;
  duplicate: boolean;
};
export type ProjectReview = { rows: Row[]; content: string; positions: Map<string, number> };

// 결합형 한글과 연속된 공백은 화면에서 같은 이름으로 보일 수 있다.
// 목록의 표시와 검색에만 적용하고 저장 전 대조에는 원문을 쓴다.
const visibleName = (name: string) => name.normalize().trim().replace(/\s+/gu, ' ');

/** 생략한 역할도 계정의 권한을 바꾼다. 관리자용 접근 정보가 불완전하면 추측하지 않는다. */
export function projectReview(projects: Project[]): ProjectReview | undefined {
  const rows: Row[] = [];
  const ids = new Set<string>();
  const names = new Set<string>();
  const repeated = new Set<string>();
  for (const { id, name, task, access } of projects) {
    const mode = access?.newUserMode;
    const defaultRole = access?.teamDefaultRole;
    if (
      !id ||
      ids.has(id) ||
      !name ||
      (mode !== 'assigned' && mode !== 'team') ||
      !defaultRole ||
      !defaults.includes(defaultRole)
    )
      return undefined;
    ids.add(id);
    const display = visibleName(name);
    if (names.has(display)) repeated.add(display);
    names.add(display);
    rows.push({ id, name, task, mode, defaultRole, duplicate: false });
  }
  for (const row of rows) row.duplicate = repeated.has(visibleName(row.name));
  // backend.api.v2.access.check_new_user_projects와 같은 순서. 프로젝트 번호는 영문자·숫자다.
  const sorted = [...rows].sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return {
    rows,
    content: JSON.stringify(sorted.map((r) => [r.id, r.name, r.mode, r.defaultRole])),
    positions: new Map(sorted.map(({ id }, i) => [id, i])),
  };
}

export async function projectDigest(content: string) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(content));
  return Array.from(new Uint8Array(bytes), (n) => n.toString(16).padStart(2, '0')).join('');
}

export const roleLimit = (count: number) =>
  count > 500 ? N.roleLimit + ' ' + N.roleLimitCheck : '';

/** 계정 요청은 8 KiB까지다. 긴 요청만 프로젝트 번호 대신 검토한 전체 목록의 순번을 보낸다.
 * 표의 정렬, 검색, 기본 역할은 순번을 바꾸지 않는다. 계정과 역할을 절대 나누어 보내지 않는다. */
export function roleRequest(
  review: ProjectReview,
  chosen: Record<string, NewUserRole>,
  account: { username: string; password: string; display_name?: string; projectReview: string },
) {
  const choices = Object.entries(chosen);
  if (!choices.length) return account;
  if (roleLimit(choices.length)) throw new Error(N.roleLimit);
  const projectRoleIndices: Partial<Record<NewUserRole, number[]>> = {};
  for (const [id, role] of choices) {
    const position = review.positions.get(id);
    if (position === undefined) throw new Error(N.unknownProject);
    (projectRoleIndices[role] ??= []).push(position);
  }
  const full = { ...account, projectRoles: chosen };
  return new TextEncoder().encode(JSON.stringify(full)).length <= 8192
    ? full
    : { ...account, projectRoleIndices };
}

export function changes(before: ProjectReview | undefined, current: ProjectReview) {
  const old = new Map((before ?? current).rows.map((r) => [r.id, r]));
  const changed = new Set<string>();
  for (const row of current.rows) {
    const prior = old.get(row.id);
    if (
      !prior ||
      prior.name !== row.name ||
      prior.mode !== row.mode ||
      prior.defaultRole !== row.defaultRole
    )
      changed.add(row.id);
    old.delete(row.id);
  }
  return { changed, deleted: old.size };
}

/** 검색은 표만 좁힌다. 접근 변경을 다시 확인하는 동안은 영향을 받는 행부터 빠짐없이 보인다. */
export function projectRoleList(
  review: ProjectReview,
  changed: ReadonlySet<string>,
  chosen: Record<string, NewUserRole>,
  query: string,
) {
  const needle = changed.size ? '' : visibleName(query).toLowerCase();
  const first: Row[] = [];
  const rest: Row[] = [];
  let hiddenChoices = 0;
  for (const row of review.rows) {
    if (changed.has(row.id)) first.push(row);
    else if (
      !needle ||
      visibleName(row.name).toLowerCase().includes(needle) ||
      row.id.toLowerCase().includes(needle)
    )
      rest.push(row);
    else if (chosen[row.id]) hiddenChoices++;
  }
  function label(row: Row) {
    const name = visibleName(row.name);
    return row.duplicate || !name.toLowerCase().includes(needle) ? name + ' · ' + row.id : name;
  }
  return { rows: first.concat(rest), hiddenChoices, label };
}

export function roleCounts(review: ProjectReview, chosen: Record<string, NewUserRole>) {
  const inherited: Record<DefaultRole, number> = { viewer: 0, inspector: 0, labeller: 0, team: 0 };
  let excluded = 0;
  for (const row of review.rows) {
    if (chosen[row.id]) continue;
    if (row.mode === 'assigned') excluded++;
    else inherited[row.defaultRole]++;
  }
  return { inherited, excluded };
}

/** 제출 전에 검토한 전체 수. 다른 사용자를 위해 초기화한 선택과 구분한다. */
export function reviewedRoles(review: ProjectReview, chosen: Record<string, NewUserRole>) {
  const { inherited, excluded } = roleCounts(review, chosen);
  const counts = { manager: 0, ...inherited };
  for (const { id } of review.rows) {
    const role = chosen[id];
    if (role) counts[role]++;
  }
  const result = (Object.keys(counts) as (keyof typeof counts)[])
    .filter((key) => counts[key])
    .map((key) => N.roleCount(roles[key].name, counts[key]));
  if (excluded) result.push(N.roleCount(N.excluded, excluded));
  return result.join(' · ');
}
